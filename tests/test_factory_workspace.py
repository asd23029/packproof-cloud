"""Integration tests for the export manufacturer's workflow and documents."""
from io import BytesIO
from zipfile import ZipFile

from docx import Document
from openpyxl import load_workbook
import pytest

from packproof.case_workflow import (
    check_items, readiness, epr_rows, internal_review, customer_packet,
    signature_readiness, supplier_request, epr_workbook, deliverables,
    normalize_workspace, MAX_COMPONENTS)
from packproof.batch_export import batch_documents
from packproof.offline_engine import Analysis, Product
from packproof.legal import CaseContext
from dataclasses import asdict


def sample_case(market="EU", fcm="yes"):
    product=Product(sku="TW-PP-750",name="外帶食品容器",material="PP",
                    weight="28 g",intended_use="食品接觸",source="spec.pdf",page=2)
    analysis=Analysis(filename="spec.pdf",sha256="a"*64,page_count=2,
                      products=[product],warnings=[],pages={2:"PP 28g"})
    context=asdict(CaseContext(target="yes",is_packaging="yes",
                               food_contact=fcm,market=market,
                               eu_state="Germany",market_date="2026-12-01",
                               actor="Taiwan supplier",intended_use="Food box"))
    context["workflow"]={
      "manufacturer":"Test Packaging Ltd.","manufacturer_address":"Taiwan 1",
      "importer":"Sample GmbH","customer":"Test Buyer GmbH",
      "components":[
          {"name":"Cup","material":"PP","weight_g":"28","supplier":"Plant A"},
          {"name":"Label","material":"Paper","weight_g":"2.5","supplier":"Plant B"}],
      "evidence":[{"id":"1","type":"材料規格","document":"resin-test.pdf","status":"已人工核對",
                   "reviewer":"QA","rule_codes":["DOCS"]}],
      "tasks":[{"title":"migration test","owner":"QA","due_date":"2026-11-15",
                "status":"待處理","note":""}],
      "quantity_units":10000,"report_period":"2026-Q4","epr_role":"Importer",
      "epr_market":"Germany"}
    return product,analysis,context


def read_text(blob):
    return "\n".join(p.text for p in Document(BytesIO(blob)).paragraphs)


def test_epr_material_calculation_by_component():
    p,_,context=sample_case()
    rows=epr_rows(p,context)
    assert len(rows)==2
    assert rows[0]["total_weight_kg"]==280.0
    assert rows[1]["total_weight_kg"]==25.0
    assert sum(x["total_weight_kg"] for x in rows)==305.0


def test_eu_food_contact_checklist_and_source_are_specific():
    p,_,context=sample_case()
    checks=check_items(p,context)
    codes={r["code"] for r in checks}
    assert "FCM-PLASTIC" in codes and "PFAS" in codes
    assert "DOCS" in codes
    assert any(r["code"]=="DOCS" and "resin-test.pdf" in r["evidence"] for r in checks)
    assert readiness(p,context)["open_tasks"]==1


def test_customer_document_indicates_recipient_and_missing_evidence_attachment():
    p,_,context=sample_case()
    text=read_text(customer_packet(p,context))
    assert "Test Packaging Ltd." in text
    assert "Test Buyer GmbH" in text
    from packproof.case_workflow import customer_packet_en
    english=read_text(customer_packet_en(p,context))
    assert "Importer / Customer Quality Assurance" in english
    assert "Test Buyer GmbH" in english
    assert "Document status: pre-signature review; unsigned." in english
    assert "測試" in text or "材料規格" in text
    assert "不包含" in text


def test_internal_signoff_and_request_documents_are_distinct():
    p,_,context=sample_case()
    internal=read_text(internal_review(p,context))
    signoff=read_text(signature_readiness(p,context))
    followup=read_text(supplier_request(p,context))
    assert "內部" in internal
    assert "簽署狀態" in signoff and "尚未" in signoff
    assert "補件" in followup


def test_full_zip_contains_recipient_epr_and_eu_drafts_with_context():
    p,analysis,ctx=sample_case()
    data=deliverables(p,analysis,ctx)
    with ZipFile(BytesIO(data)) as archive:
        names=archive.namelist()
        assert len(names)==10
        assert any("customer_technical_packet.docx" in name for name in names)
        assert any("_EPR_data_prep.xlsx" in name for name in names)
        draft=read_text(archive.read(next(n for n in names if n.endswith("_EU_PPWR_unsigned_en.docx"))))
        assert "Test Packaging Ltd." in draft
        assert "Germany" in draft
        assert "Taiwan supplier" in draft


def test_non_eu_packet_does_not_contain_eu_declaration():
    p,analysis,ctx=sample_case("JP","no")
    data=deliverables(p,analysis,ctx)
    with ZipFile(BytesIO(data)) as archive:
        names=archive.namelist()
        assert len(names)==6
        assert not any("EU_PPWR" in n for n in names)


def test_batches_can_bundle_stakeholder_deliverables():
    p,a,ctx=sample_case()
    blob,rows=batch_documents([(a,p)],[a],{(a.sha256,p.sku,p.page):ctx},
                              include_delivery=True)
    assert len(rows)==1
    with ZipFile(BytesIO(blob)) as archive:
        names=archive.namelist()
        assert sum(x.endswith(".docx") for x in names)>=6
        assert any(x.endswith("EPR_data.xlsx") for x in names)


def test_no_fake_epr_weight_if_volume_unknown():
    p,_,ctx=sample_case()
    ctx["workflow"]["quantity_units"]=0
    for row in epr_rows(p,ctx):assert row["total_weight_kg"] is None


def test_invalid_bom_negative_weight_yields_gap_not_conformance():
    p,_,ctx=sample_case()
    ctx["workflow"]["components"][0]["weight_g"]="-5"
    checks=check_items(p,ctx)
    row=next(x for x in checks if x["code"]=="COMPONENTS")
    assert row["status"]=="待補資料"


def test_no_auto_legal_certification_even_with_complete_metadata():
    p,_,ctx=sample_case()
    state=readiness(p,ctx)["state"]
    assert state!="合規" and "待" in state
