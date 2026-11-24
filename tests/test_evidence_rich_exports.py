"""Regression tests for evidence-rich Word exports."""
from io import BytesIO

from docx import Document

from packproof.offline_engine import Product, Evidence
from packproof.case_workflow import customer_packet, customer_packet_en, internal_review
from packproof.official_docs import split_annex_documents


def _fixture():
    product = Product(
        sku="DEMO100", name="測試包裝杯", material="PP",
        dimensions="6 x 5 cm", weight="10 g", capacity="100 ml",
        packing="100 / carton", intended_use="食品容器",
        properties="耐熱數據待驗證", source="supplier.pdf", page=2,
        fields={"material": Evidence("supplier.pdf", 2, "Material: PP")},
    )
    context = {
        "market": "EU", "target": "yes", "is_packaging": "yes",
        "food_contact": "yes", "eu_state": "Germany",
        "market_date": "2026-11-20", "actor": "manufacturer",
        "packaging_level": "sales", "intended_use": "food container",
        "workflow": {
            "manufacturer": "Demo Manufacturer",
            "manufacturer_address": "Sample Street 1",
            "importer": "Demo Importer",
            "customer": "Demo Customer",
            "components": [{"name": "Cup body", "material": "PP",
                            "weight_g": "10", "supplier": "Vendor A",
                            "batch": "BATCH-9", "packaging_level": "sales"}],
            "evidence": [{"id": "EV-1", "type": "材料規格",
                          "document": "spec.pdf", "report_id": "R-001",
                          "sku": "DEMO100", "batch": "BATCH-9",
                          "version": "v2", "valid_until": "2027-11-20",
                          "status": "已人工核對", "reviewer": "QA",
                          "source_sha": "a" * 64, "rule_codes": ["PPWR-BASE"]}],
            "tasks": [{"title": "補充遷移測試", "owner": "QA",
                       "due_date": "2026-12-01", "status": "待處理"}],
        },
    }
    return product, context


def _text(doc):
    return "\n".join([p.text for p in doc.paragraphs] +
                     [" | ".join(c.text for c in row.cells)
                      for table in doc.tables for row in table.rows])


def test_internal_review_includes_case_evidence_and_action_tables():
    product, context = _fixture()
    doc = Document(BytesIO(internal_review(product, context)))
    text = _text(doc)
    assert len(doc.tables) >= 4
    for term in ("PP", "spec.pdf", "BATCH-9", "補充遷移測試", "查核項目"):
        assert term in text


def test_customer_packets_are_structured_and_traceable():
    product, context = _fixture()
    for generator in (customer_packet, customer_packet_en):
        doc = Document(BytesIO(generator(product, context)))
        body = _text(doc)
        assert len(doc.tables) >= 4
        for term in ("DEMO100", "spec.pdf", "BATCH-9", "Vendor A"):
            assert term in body


def test_annex_vii_has_evidence_appendices_and_annex_viii_stays_official():
    product, context = _fixture()
    docs = split_annex_documents(product, None, context)
    for name in ("annex_vii_zh", "annex_vii_en"):
        doc = Document(BytesIO(docs[name]))
        body = _text(doc)
        assert 1 <= len(doc.tables) <= 2
        assert "spec.pdf" in body
        assert "BATCH-9" in body
        assert "Appendix A" not in body and "附錄 A" not in body
        assert "Appendix B" not in body and "附錄 B" not in body
        assert "2. Technical documentation" in body or "2. 技術文件" in body
    for name in ("unsigned_doc_zh", "unsigned_doc_en"):
        doc = Document(BytesIO(docs[name]))
        body = _text(doc)
        assert "Appendix A |" not in body
        assert "附錄 A｜" not in body
