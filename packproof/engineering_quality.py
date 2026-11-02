"""Fail-closed upload identity and evidence quality checks for PackProof.

This is an engineering integrity layer, NOT an AI model or legal opinion.
An exact quote can still be associated with the wrong nearby SKU: it is a
source-existence check, not proof of field-to-product association.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import PurePath
from typing import Iterable
from zipfile import BadZipFile, ZipFile
import json

from .offline_engine import Analysis, DocumentReadError, Product

MAX_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 160 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 2000
ARCHIVE_EXTENSIONS = {".docx", ".xlsx"}


@dataclass(frozen=True)
class QualityIssue:
    severity: str
    issue_code: str
    document: str
    page: int | None
    sku: str | None
    field: str | None
    message: str


def validate_upload(filename: str, data: bytes) -> None:
    """Reject invalid/overlarge data before handing it to a document parser."""
    if not data:
        raise DocumentReadError("檔案為空；請重新上傳。")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentReadError("檔案超過 100 MB；請先拆分。")
    suffix = PurePath(filename).suffix.lower()
    if suffix == ".pdf" and not data.startswith(b"%PDF-"):
        raise DocumentReadError("檔案副檔名為 PDF，但不是有效的 PDF 檔頭。")
    if suffix in ARCHIVE_EXTENSIONS:
        if not data.startswith(b"PK"):
            raise DocumentReadError("檔案副檔名為 Office 文件，但內容不是 ZIP 容器。")
        try:
            with ZipFile(BytesIO(data)) as archive:
                members = archive.infolist()
                if len(members) > MAX_ARCHIVE_MEMBERS:
                    raise DocumentReadError("文件內含過多項目，拒絕處理。")
                total = sum(item.file_size for item in members)
                if total > MAX_UNCOMPRESSED_BYTES:
                    raise DocumentReadError("文件解壓後超過安全上限，請拆分。")
        except BadZipFile as exc:
            raise DocumentReadError("Office 文件壓縮結構損壞。") from exc


def upload_fingerprint(uploaded: Iterable[tuple[str, bytes]], use_ocr: bool) -> str:
    """Content address a *specific upload batch*, not filenames/sizes."""
    digest = sha256(b"PackProof-batch-v1\0" + (b"OCR1" if use_ocr else b"OCR0"))
    for name, data in uploaded:
        validate_upload(name, data)
        encoded = name.encode("utf-8", "surrogatepass")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(sha256(data).digest())
    return digest.hexdigest()


def verify_evidence(analyses: Iterable[Analysis]) -> list[QualityIssue]:
    """Check exact source hash, page existence, and supporting text presence.

    Page strings are not a reliable 2D association proof. A positive result
    verifies only that the cited literal quote occurs on the reported page.
    """
    issues: list[QualityIssue] = []
    for analysis in analyses:
        if len(analysis.sha256) != 64:
            issues.append(QualityIssue("ERROR", "INVALID_DIGEST", analysis.filename,
                                       None, None, None, "來源檔案雜湊不完整。"))
        for product in analysis.products:
            if product.source != analysis.filename:
                issues.append(QualityIssue("ERROR", "SOURCE_MISMATCH", analysis.filename,
                                           product.page, product.sku, None,
                                           "產品來源檔名與目前分析檔案不同。"))
            if not product.sku or product.sku.startswith("["):
                issues.append(QualityIssue("REVIEW", "SKU_UNVERIFIED", analysis.filename,
                                           product.page, product.sku, "sku", "商品沒有可靠識別碼。"))
            for key, evidence in product.fields.items():
                if evidence.document != analysis.filename:
                    issues.append(QualityIssue("ERROR", "EVIDENCE_FILE_MISMATCH",
                                               analysis.filename, evidence.page, product.sku, key,
                                               "證據引用了另一個檔案，需先完成明確的文件對應。"))
                    continue
                # CSV/Excel/Word parser currently does not persist searchable page text
                # in every case. Do not mislabel this as a validated quote.
                if evidence.page not in analysis.pages:
                    issues.append(QualityIssue("REVIEW", "NO_PAGE_TEXT",
                                               analysis.filename, evidence.page, product.sku, key,
                                               "來源頁無可供逐字比對的文字索引。"))
                elif not evidence.quote or evidence.quote not in analysis.pages[evidence.page]:
                    issues.append(QualityIssue("ERROR", "QUOTE_NOT_FOUND",
                                               analysis.filename, evidence.page, product.sku, key,
                                               "證據引句無法在該頁原文中找到。"))
    return issues


def find_cross_document_conflicts(analyses: Iterable[Analysis]) -> list[QualityIssue]:
    """Flag, never auto-merge, repeated SKU records with conflicting facts."""
    by_sku: dict[str, list[Product]] = {}
    for analysis in analyses:
        for product in analysis.products:
            if product.sku and not product.sku.startswith("["):
                by_sku.setdefault(product.sku.strip().upper(), []).append(product)
    issues: list[QualityIssue] = []
    for sku, products in by_sku.items():
        if len(products) < 2:
            continue
        for field_name in ("material", "dimensions", "capacity", "weight"):
            values = {str(getattr(p, field_name, "")).strip().casefold()
                      for p in products if str(getattr(p, field_name, "")).strip()}
            if len(values) > 1:
                docs = sorted({p.source for p in products})
                issues.append(QualityIssue("REVIEW", "CONFLICTING_PRODUCT_FACTS",
                                           ", ".join(docs), None, sku, field_name,
                                           "同料號在文件中出現不同數值；先確認是否同廠商品、版次或不同規格。"
                                           " 系統不得自動合併。"))
    return issues


def quality_report(analyses: Iterable[Analysis]) -> dict:
    items = list(analyses)
    issues = verify_evidence(items) + find_cross_document_conflicts(items)
    return {
        "schema_version": "1.0",
        "review_status": "REVIEW_REQUIRED" if issues else "SOURCE_QUOTE_CHECKED",
        "qualification": "Quote checks verify existence only, not 2D SKU-field mapping or legal conformity.",
        "source_documents": [{"file": a.filename, "sha256": a.sha256, "pages": a.page_count}
                             for a in items],
        "issues": [asdict(item) for item in issues],
    }


def report_as_json(analyses: Iterable[Analysis]) -> bytes:
    return json.dumps(quality_report(analyses), ensure_ascii=False, indent=2).encode("utf-8")


def export_blockers(analyses: Iterable[Analysis], product: Product) -> list[QualityIssue]:
    """Stop generating statutory-format drafts when provenance is inconsistent.

    Review flags (e.g., unknown legal role) are non-blocking because unverified
    information remains red in the unsigned draft. A demonstrably invalid
    citation or conflicting same-SKU value blocks the product export.
    """
    issues = verify_evidence(analyses) + find_cross_document_conflicts(analyses)
    return [issue for issue in issues
            if issue.sku == product.sku and
            (issue.severity == "ERROR" or issue.issue_code == "CONFLICTING_PRODUCT_FACTS")]
