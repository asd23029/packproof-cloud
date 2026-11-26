"""Opt-in legal-text embeddings; source text stays user-scoped in Supabase.

Retrieval is supplementary. Applicability decisions always come from the
date-aware statutory rule engine and a human review, not nearest neighbours.
"""
from __future__ import annotations

import json
import math
import re
import requests

EMBED_MODEL = "text-embedding-3-small"
VECTOR_SIZE = 1536
API_URL = "https://api.openai.com/v1/embeddings"


def embed_texts(texts: list[str], api_key: str) -> list[list[float]]:
    if not api_key or not api_key.strip():
        raise ValueError("需要 OpenAI API 金鑰才能建立或使用語意檢索。")
    if not texts or len(texts) > 40:
        raise ValueError("每批須包含 1 至 40 段法規文字。")
    if any(not isinstance(t, str) or not (1 <= len(t) <= 5000) for t in texts):
        raise ValueError("法規文字段落格式錯誤。")
    try:
        response = requests.post(
            API_URL,
            headers={"Authorization": "Bearer " + api_key.strip(),
                     "Content-Type": "application/json"},
            json={"model": EMBED_MODEL, "input": texts, "dimensions": VECTOR_SIZE},
            timeout=90)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ValueError("無法取得法規文字向量。請檢查 API 金鑰及供應商服務狀態。") from exc
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list) or len(data) != len(texts):
        raise ValueError("向量服務返回的段落數量不正確。")
    vectors = []
    for index, row in enumerate(sorted(data, key=lambda r: r.get("index", -1))):
        vector = row.get("embedding")
        if (row.get("index") != index or not isinstance(vector, list)
                or len(vector) != VECTOR_SIZE
                or any(not isinstance(n, (int, float)) or
                       not math.isfinite(n) for n in vector)):
            raise ValueError("向量維度或數值不正確。")
        vectors.append(vector)
    return vectors


def vector_literal(vector: list[float]) -> str:
    if len(vector) != VECTOR_SIZE:
        raise ValueError("法規向量維度不符。")
    return json.dumps(vector, separators=(",", ":"))


def hybrid_merge(keyword_results: list[dict], semantic_results: list[dict],
                 limit: int = 8) -> list[dict]:
    """Reciprocal-rank fusion with identifiable source/page citations."""
    scores: dict[tuple[str, int, str], float] = {}
    originals: dict[tuple[str, int, str], dict] = {}
    for collection in (keyword_results, semantic_results):
        for rank, hit in enumerate(collection, 1):
            key = (str(hit.get("sha") or ""), int(hit.get("page") or 0),
                   str(hit.get("section") or ""))
            if not key[0] or not key[1]:
                continue
            scores[key] = scores.get(key, 0.0) + 1 / (20 + rank)
            prior = originals.get(key, {})
            if len(str(hit.get("quote") or "")) > len(str(prior.get("quote") or "")):
                originals[key] = hit
    ranked = sorted(scores, key=lambda key: scores[key], reverse=True)
    return [{**originals[k], "retrieval_score": round(scores[k], 6)}
            for k in ranked[:max(1, min(limit, 12))]]


def safe_legal_hits(rows: list[dict], allowed_urls: set[str], limit: int = 6) -> list[dict]:
    """Reject unsupported sources and bound text before sending to a model."""
    selected = []
    for row in rows:
        url = str(row.get("url") or "")
        if url not in allowed_urls:
            continue
        quote = str(row.get("quote") or "")[:500]
        if len(quote) < 20:
            continue
        selected.append({
            "source_sha": str(row.get("sha") or ""),
            "official_url": url,
            "source_revision": str(row.get("revision") or "待確認"),
            "page": row.get("page"),
            "section": str(row.get("section") or "待核對"),
            "verbatim_excerpt": quote,
        })
        if len(selected) >= limit:
            break
    return selected
