"""Versioned PPWR official-section Word layout checks.

These checks enforce the *document skeleton*, not legal conformity of the
manufacturer's assertions. Do not add internal checklist sections to Annex VIII.
"""
from __future__ import annotations

from io import BytesIO
from docx import Document

PPWR_DOCUMENT_EDITION = "EU-2025-40-ANNEX-VII-VIII-v1"
PPWR_REFERENCE = "https://eur-lex.europa.eu/eli/reg/2025/40/oj/eng"

ANNEX_VII_SECTIONS = {
    "en": ("1. Internal production control", "2. Technical documentation",
           "(a) ", "(b) ", "(c) ", "(d) ", "(e) ", "(f) ",
           "3. Manufacturing", "4. Declaration of conformity",
           "5. Authorised representative"),
    "zh": ("1. 內部生產管制", "2. 技術文件",
           "(a) ", "(b) ", "(c) ", "(d) ", "(e) ", "(f) ",
           "3. 製造", "4. 符合性聲明", "5. 授權代表"),
}


def validate_annex_vii_skeleton(blob: bytes, language: str) -> None:
    if language not in ANNEX_VII_SECTIONS:
        raise ValueError("不支援的技術文件語言。")
    doc = Document(BytesIO(blob))
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    offset = 0
    for expected in ANNEX_VII_SECTIONS[language]:
        matching = next((i for i in range(offset, len(paragraphs))
                         if paragraphs[i].startswith(expected)), None)
        if matching is None:
            raise ValueError("Annex VII 法定章節缺少或順序錯誤：" + expected)
        offset = matching + 1


def manifest(language: str, review_status: dict | None = None) -> dict:
    state = review_status if isinstance(review_status, dict) else {}
    return {
        "official_template": PPWR_DOCUMENT_EDITION,
        "legal_reference": PPWR_REFERENCE,
        "language": language,
        "data_review_valid": bool(state.get("valid")),
        "data_reviewer": state.get("reviewer") if state.get("valid") else None,
        "document_kind": "unsigned_technical_or_declaration_draft",
    }
