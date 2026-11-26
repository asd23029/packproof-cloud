"""Upgrade regressions: human review, official template, and user-scoped legal RAG."""
from io import BytesIO
from types import SimpleNamespace

import pytest
from docx import Document

from packproof.offline_engine import Product
from packproof.review_gate import case_fingerprint, confirm_case, review_status
from packproof.document_templates import validate_annex_vii_skeleton, manifest
from packproof.official_docs import create_document
from packproof.legal_rag import VECTOR_SIZE, embed_texts, hybrid_merge, safe_legal_hits
from packproof.cloud_backend import CloudLegalIndex


def sample():
    p = Product(sku="PP-99", name="食品包裝杯", material="PP", source="spec.pdf",
                page=2, intended_use="food contact")
    a = SimpleNamespace(sha256="a"*64, filename="spec.pdf")
    ctx = {
        "market": "EU", "target": "yes", "is_packaging": "yes",
        "market_date": "2026-11-26", "food_contact": "yes",
        "packaging_level": "sales", "actor": "manufacturer",
        "workflow": {
            "manufacturer": "Factory", "manufacturer_address": "Taiwan",
            "components": [{"name": "Cup", "material": "PP", "weight_g": "10"}],
            "evidence": [{"type": "材料規格", "document": "spec.pdf",
                          "status": "已人工核對", "reviewer": "QA"}],
        }
    }
    return p, a, ctx


def test_review_is_version_bound_and_never_conformity_approval():
    p, a, ctx = sample()
    before = case_fingerprint(p, a, ctx)
    signed = confirm_case(p, a, ctx, "QA_A", True, True)
    assert signed["fingerprint"] == before
    assert signed["scope"] == "data_review_only"
    ctx["human_review"] = signed
    assert review_status(p, a, ctx)["valid"]
    assert case_fingerprint(p, a, ctx) == before
    ctx["workflow"]["components"][0]["material"] = "PET"
    status = review_status(p, a, ctx)
    assert not status["valid"] and "重新" in status["message"]
    with pytest.raises(ValueError):
        confirm_case(p, a, ctx, "QA", True, False)


def test_annex_vii_template_is_statutorily_ordered_and_has_no_extra_appendix():
    p, _, ctx = sample()
    for lang in ("zh", "en"):
        blob = create_document(lang, p, context=ctx, part="vii")
        validate_annex_vii_skeleton(blob, lang)
        text = "\n".join(par.text for par in Document(BytesIO(blob)).paragraphs)
        assert "Appendix A" not in text and "附錄 A" not in text
        assert "2." in text and "(f)" in text
    info = manifest("zh", {"valid": True, "reviewer": "QA"})
    assert info["data_review_valid"] is True
    assert info["document_kind"].startswith("unsigned_")


def test_hybrid_results_are_source_scoped_and_page_citable():
    a = {"sha": "a"*64, "page": 4, "section": "Article 5",
         "quote": "European law text " * 10,
         "url": "https://eur-lex.europa.eu/eli/reg/2025/40/oj/eng",
         "revision": "2025/40"}
    b = dict(a, page=9, section="Annex VII")
    merged = hybrid_merge([a, b], [b, a])
    assert len(merged) == 2
    assert merged[0]["sha"] == "a"*64
    assert merged[0]["retrieval_score"] > 0
    safe = safe_legal_hits(merged, {a["url"]})
    assert safe[0]["official_url"] == a["url"]
    assert safe[0]["source_revision"] == "2025/40"
    assert safe_legal_hits([a], {"https://example.com/"}) == []


def test_embedding_requires_exact_dimensions_and_no_secret_echo(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {"data": [{"index": 0, "embedding": [0.1]*VECTOR_SIZE},
                             {"index": 1, "embedding": [0.2]*VECTOR_SIZE}]}

    def post(url, headers, json, timeout):
        assert url.startswith("https://api.openai.com/")
        assert "secret" in headers["Authorization"]
        assert json["model"] == "text-embedding-3-small"
        return Response()

    monkeypatch.setattr("packproof.legal_rag.requests.post", post)
    rows = embed_texts(["Article 5", "Article 6"], "secret")
    assert len(rows) == 2 and len(rows[0]) == VECTOR_SIZE
    with pytest.raises(ValueError):
        embed_texts(["Article 5"], "")


def test_guest_vector_lookup_falls_back_without_cloud_rpc():
    class GuestAPI:
        data = {}
    idx = CloudLegalIndex(GuestAPI(), "guest")
    assert idx.semantic_search("Article 5", "secret") == []
    with pytest.raises(ValueError):
        idx.vectorize_source("a"*64, "secret")
