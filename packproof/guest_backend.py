"""Session-isolated PackProof workspace for full-featured guest access.

This adapter intentionally never touches Supabase, global caches, or disk.
It uses exactly the same CloudCaseStore/CloudLegalIndex workflows as accounts,
with private, ephemeral session storage and no cross-visitor data sharing.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
import re

from packproof.cloud_backend import CloudCaseStore, CloudLegalIndex, CloudError


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


class SessionAPI:
    """Small private PostgREST/Storage adapter backed only by one Streamlit session."""
    def __init__(self, data: dict, user_id: str):
        self.data = data
        self.user_id = user_id

    def _table(self, name: str):
        return self.data.setdefault("tables", {}).setdefault(name, [])

    def _match(self, row: dict, conditions: dict | None):
        for key, val in (conditions or {}).items():
            if key in {"select", "order", "limit", "on_conflict"}:
                continue
            actual = str(row.get(key, ""))
            if isinstance(val, str) and val.startswith("eq."):
                if actual != val[3:]:
                    return False
            elif isinstance(val, str) and val.startswith("in.(") and val.endswith(")"):
                if actual not in val[4:-1].split(","):
                    return False
            elif isinstance(val, str) and val.startswith("ilike.*") and val.endswith("*"):
                if val[7:-1].casefold() not in actual.casefold():
                    return False
            else:
                return False
        return True

    def rows(self, table: str, params: dict):
        matched = [deepcopy(row) for row in self._table(table)
                   if self._match(row, params) and row.get("user_id") == self.user_id]
        ordering = str(params.get("order", ""))
        if ordering:
            column = ordering.split(".")[0]
            matched.sort(key=lambda row: str(row.get(column, "")),
                         reverse=".desc" in ordering)
        matched = matched[:int(params.get("limit", 1000000))]
        if table == "pp_legal_fragments":
            sources = {row["sha"]: row for row in self._table("pp_legal_sources")
                       if row.get("user_id") == self.user_id}
            for row in matched:
                item = sources.get(row.get("source_sha"))
                row["pp_legal_sources"] = ({
                    "official_url": item["official_url"],
                    "revision": item["revision"]} if item else None)
        fields = params.get("select")
        if fields:
            cols = [c for c in str(fields).split(",") if "(" not in c]
            if table == "pp_legal_fragments":
                cols.append("pp_legal_sources")
            return [{k:v for k,v in row.items() if k in cols} for row in matched]
        return matched

    def upsert(self, table: str, data: dict | list, keys: str):
        items = data if isinstance(data, list) else [data]
        table_rows = self._table(table)
        key_names = keys.split(",")
        saved = []
        for source in items:
            row = deepcopy(source)
            if row.get("user_id") != self.user_id:
                raise CloudError("訪客工作階段資料識別不符。")
            previous = next((v for v in table_rows
                             if all(v.get(k) == row.get(k) for k in key_names)), None)
            if previous is None:
                if table == "pp_sources":
                    row.setdefault("created_at", _utc_now())
                    row.setdefault("products_count", 0)
                if table == "pp_activity":
                    row.setdefault("ts", _utc_now())
                table_rows.append(row)
            else:
                previous.update(row)
            saved.append(row)
        return saved

    def insert(self, table: str, data: dict | list):
        items = data if isinstance(data, list) else [data]
        result = []
        for row in items:
            record = deepcopy(row)
            if record.get("user_id") != self.user_id:
                raise CloudError("訪客工作階段資料識別不符。")
            if table == "pp_activity":
                record.setdefault("ts", _utc_now())
            self._table(table).append(record)
            result.append(record)
        return result

    def request(self, method: str, endpoint: str, *, params=None,
                json_body=None, content=None, headers=None, timeout=45):
        if endpoint == "/rest/v1/rpc/pp_take_ai_credit" and method == "POST":
            count = int(self.data.get("ai_calls", 0))
            if count >= 10:
                return -1
            self.data["ai_calls"] = count + 1
            return 9 - count
        if endpoint.startswith("/rest/v1/"):
            table = endpoint[len("/rest/v1/"):]
            if method == "PATCH":
                updated = []
                for row in self._table(table):
                    if row.get("user_id") == self.user_id and self._match(row, params):
                        row.update(deepcopy(json_body or {}))
                        updated.append(deepcopy(row))
                return updated
            if method == "DELETE":
                victims = [row for row in self._table(table)
                           if row.get("user_id") == self.user_id and self._match(row, params)]
                for victim in victims:
                    self._table(table).remove(victim)
                    if table == "pp_sources":
                        digest = victim["sha"]
                        for child in ("pp_results", "pp_corrections", "pp_contexts", "pp_activity"):
                            self._table(child)[:] = [v for v in self._table(child)
                                if not (v.get("user_id") == self.user_id and v.get("sha") == digest)]
                return victims
        raise CloudError("目前訪客工作階段不支援此操作。")

    def _check_path(self, path: str):
        if not path.startswith(self.user_id + "/"):
            raise CloudError("無法存取其他使用者的文件。")

    def storage_upload_document(self, path: str, data: bytes, mime: str):
        self._check_path(path)
        self.data.setdefault("storage", {})[path] = bytes(data)

    def storage_download_document(self, path: str):
        self._check_path(path)
        try:
            return self.data["storage"][path]
        except KeyError as exc:
            raise CloudError("找不到目前訪客工作階段的文件。") from exc

    def storage_remove_document(self, path: str):
        self._check_path(path)
        self.data.setdefault("storage", {}).pop(path, None)


class GuestCaseStore(CloudCaseStore):
    """Account-compatible store, but without any token, account, or cloud access."""
    def __init__(self, data: dict, user_id: str):
        self.user_id = user_id
        self.api = SessionAPI(data, user_id)


def get_guest_store():
    import streamlit as st
    user_id = st.session_state.setdefault("_guest_user_id", str(uuid4()))
    data = st.session_state.setdefault("_guest_private_data", {})
    return GuestCaseStore(data, user_id)


def get_guest_legal_index(store: GuestCaseStore):
    return CloudLegalIndex(store.api, store.user_id)
