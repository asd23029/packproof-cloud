"""Country selection and evidence review safety tests."""
from io import BytesIO
from types import SimpleNamespace

from docx import Document
from packproof.legal import CaseContext
from packproof.markets import (
    MARKETS, OFFICIAL_LAWS, RULES, market_from_url,
    evaluate_market, market_documents,
)


def product():
    return SimpleNamespace(
        sku="SKU-24", name="Sample packaging", source="supplier.pdf", page=3,
        material="PP", packing="100", weight="", dimensions="12 cm",
        intended_use="Food container", fields={})


def analysis():
    return SimpleNamespace(filename="supplier.pdf", sha256="a" * 64)


def test_supported_markets_and_official_law_sources():
    for market in ("EU", "US", "JP", "KR", "UK", "CA", "AU", "SG", "OTHER"):
        assert market in MARKETS
    for market in ("EU", "US", "JP", "KR", "UK", "CA", "AU", "SG"):
        assert OFFICIAL_LAWS[market]
        for title, url, note in OFFICIAL_LAWS[market]:
            assert title and url.startswith("https://")
            assert market_from_url(url) == market


def test_official_domain_allowlist_blocks_impersonation():
    assert market_from_url("https://www.gov.uk/government/collections/extended-producer-responsibility-for-packaging") == "UK"
    assert market_from_url("https://www.gov.uk.evil.com/path") is None
    assert market_from_url("http://www.gov.uk/path") is None
    assert market_from_url("https://evil.com/path") is None
    assert market_from_url("https://user:pass@www.gov.uk/path") is None


def test_country_rules_do_not_claim_compliance_or_illegality():
    for market in ("US", "JP", "KR", "UK", "CA", "AU", "SG", "OTHER"):
        checks = evaluate_market(product(), market, {})
        assert checks
        assert all(c.status != "合規" and "違法" not in c.status for c in checks)
        assert all("尚未判定" in c.conclusion for c in checks)
        assert all(c.legal_url.startswith("https://") for c in checks if market != "OTHER")


def test_export_non_eu_generates_specific_word_and_no_ppwr_annex():
    for market in ("US", "JP", "KR", "UK", "CA", "AU", "SG", "OTHER"):
        context = {"actor": "Import partner", "subregion": "California", "market_date": "2026-11-03"}
        docs = market_documents(product(), analysis(), market, context, [])
        assert len(docs) == 2
        for data in docs:
            assert data[:2] == b"PK"
            document = Document(BytesIO(data))
            body = "\n".join(p.text for p in document.paragraphs)
            assert "SKU-24" in body
            assert "Annex VII" not in body
            assert "Regulation (EU) 2025/40" not in body
            assert "https://" in body or market == "OTHER"


def test_case_context_persists_market_selection():
    context = CaseContext(market="JP", subregion="Tokyo", custom_market="")
    assert context.market == "JP"
    assert context.subregion == "Tokyo"
