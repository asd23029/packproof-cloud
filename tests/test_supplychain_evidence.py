"""Component-level packaging data must remain separate and evidence traceable."""
from io import BytesIO
from openpyxl import load_workbook
from docx import Document
from packproof.offline_engine import Product, Analysis
from packproof.case_workflow import epr_rows, epr_workbook, check_items
from packproof.legal import CaseContext
from dataclasses import asdict


def example():
    p=Product(sku="SKU-500",name="Coffee cup",source="spec.pdf",page=1,
              material="PP",weight="12 g")
    ctx=asdict(CaseContext(target="yes",is_packaging="yes",market="EU",market_date="2026-12-02",
                            packaging_level="sales",actor="supplier"))
    ctx["workflow"]={
        "quantity_units":100,
        "components":[
            {"name":"Cup","material":"PP","weight_g":"12","packaging_level":"sales",
             "supplier":"Vendor A","batch":"A1","recycled_pct":"30","recycled_evidence":"PCR-01",
             "design_assessment":"DES-01"},
            {"name":"Shipping carton","material":"Paper","weight_g":"55",
             "packaging_level":"transport","supplier":"Vendor B"}],
        "evidence":[{"id":"1","document":"lab.pdf","sku":"SKU-500","batch":"A1",
                     "report_id":"LAB-12","valid_until":"2030-01-01",
                     "status":"已人工核對","reviewer":"QA","rule_codes":["DOCS"]}]
    }
    return p,ctx


def test_epr_separates_sales_and_transport_packaging():
    p,ctx=example()
    rows=epr_rows(p,ctx)
    assert [r["packaging_level"] for r in rows]==["sales","transport"]
    assert [r["total_weight_kg"] for r in rows]==[1.2,5.5]
    assert rows[0]["recycled_pct_claim"]==30
    assert rows[0]["recycled_evidence_ref"]=="PCR-01"


def test_epr_export_contains_evidence_not_fake_compliance():
    p,ctx=example()
    book=load_workbook(BytesIO(epr_workbook(p,ctx)))
    sheet=book.active
    values=list(sheet.values)
    assert "包裝層級" in values[0]
    assert "回收料佐證編號" in values[0]
    assert "transport" in values[2]


def test_wrong_sku_evidence_cannot_satisfy_another_product_rule():
    p,ctx=example()
    evidence=ctx["workflow"]["evidence"][0]
    evidence["sku"]="SKU-OTHER"
    found={x["code"]:x for x in check_items(p,ctx)}
    assert "lab.pdf" not in found["DOCS"]["evidence"]


def test_expired_evidence_does_not_count_as_reviewed():
    p,ctx=example()
    ctx["workflow"]["evidence"][0]["valid_until"]="2020-01-01"
    found={x["code"]:x for x in check_items(p,ctx)}
    assert not found["DOCS"]["evidence"]


def test_technical_annex_includes_entered_bom_as_unverified_record():
    from packproof.official_docs import create_document
    p,ctx=example()
    analysis=Analysis("spec.pdf","a"*64,1,[p],[],{1:"SKU-500"})
    doc=Document(BytesIO(create_document("en",p,analysis,context=ctx,part="vii")))
    body="\n".join(x.text for x in doc.paragraphs)
    assert "Vendor A" in body and "DES-01" in body and "LAB-12" in body
    assert "No test/declaration entries" in body
    assert "Appendix A" not in body and "Appendix B" not in body
