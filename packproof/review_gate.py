"""Human confirmation for a specific, immutable PackProof case evidence snapshot.

A confirmation means the user inspected the registered data. It is not a
manufacturer's statutory declaration or an automated legal-conformity finding.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json


def case_fingerprint(product, analysis, context: dict) -> str:
    """Source + selected SKU + all case facts; excludes its own approval."""
    facts = {key: value for key, value in (context or {}).items()
             if key not in ("human_review", "last_export_at")}
    fields = {
        key: str(getattr(product, key, "") or "")
        for key in ("sku", "name", "material", "dimensions", "weight",
                    "capacity", "packing", "intended_use", "properties", "source", "page")
    }
    evidence = {
        str(key): {"document": str(getattr(value, "document", "") or ""),
                   "page": str(getattr(value, "page", "") or ""),
                   "quote": str(getattr(value, "quote", "") or "")}
        for key, value in (getattr(product, "fields", {}) or {}).items()
    }
    scope = {
        "source_sha256": str(getattr(analysis, "sha256", "") or ""),
        "product": fields,
        "product_evidence": evidence,
        "case": facts,
    }
    return sha256(json.dumps(scope, ensure_ascii=False, sort_keys=True,
                             default=str, separators=(",", ":")).encode("utf-8")).hexdigest()


def confirm_case(product, analysis, context: dict, reviewer: str,
                 evidence_checked: bool, date_checked: bool) -> dict:
    """Save a traceable human *data-review* record, not a conformity approval."""
    reviewer = reviewer.strip()
    if not 2 <= len(reviewer) <= 120:
        raise ValueError("請輸入 2 至 120 字的實際覆核人員名稱或代碼。")
    if not evidence_checked or not date_checked:
        raise ValueError("請確認來源證據及目的市場／法規適用日期。")
    return {
        "fingerprint": case_fingerprint(product, analysis, context),
        "reviewer": reviewer,
        "confirmed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": "data_review_only",
    }


def review_status(product, analysis, context: dict) -> dict:
    item = (context or {}).get("human_review")
    if not isinstance(item, dict) or item.get("scope") != "data_review_only":
        return {"valid": False, "message": "尚未完成案件資料人工覆核"}
    if item.get("fingerprint") != case_fingerprint(product, analysis, context):
        return {"valid": False, "message": "商品、證據或法規情境已更新，請重新人工覆核"}
    return {"valid": True, "message": "已完成此版本的案件資料人工覆核",
            "reviewer": str(item.get("reviewer") or ""),
            "confirmed_at": str(item.get("confirmed_at") or "")}
