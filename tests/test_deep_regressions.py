"""Regression tests for upload safety, country-flow integrity, and AI evidence."""
from dataclasses import asdict
from io import BytesIO
from unittest.mock import Mock, patch
import json
import pymupdf
import pytest
from openpyxl import Workbook

from packproof.offline_engine import (
    Analysis, Evidence, Product, DocumentReadError,
    analyze_pdf, analyze_upload)
from packproof.offline_ocr import ocr_image, ocr_pdf_page
from packproof.audit_assistant import prepare_case, validate_audit_result


def test_large_pdf_raster_is_rejected_before_allocating_pixmap():
    fake=Mock()
    fake.rect.width=12000
    fake.rect.height=16000
    with pytest.raises(DocumentReadError,match="尺寸過大"):
        ocr_pdf_page(fake,1)
    fake.get_pixmap.assert_not_called()


def test_compressed_image_with_giant_dimensions_stopped_before_decode():
    with patch('PIL.Image.open') as opener:
        opener.return_value.size=(12000,12000)
        with pytest.raises(DocumentReadError,match="解析度過大"):
            ocr_image(b"FAKE")
        opener.return_value.convert.assert_not_called()


def test_pdf_scanned_page_processing_does_not_have_arbitrary_page_cap():
    pdf=pymupdf.open()
    page_count=28
    for _ in range(page_count):
        pdf.new_page(width=595,height=842)
    blob=pdf.tobytes()
    pdf.close()
    progress_updates=[]
    with patch("packproof.offline_ocr.ocr_pdf_page",return_value=[]) as processor:
        result=analyze_pdf(blob,"scan.pdf",use_ocr=True,
                           progress=lambda n,total: progress_updates.append((n,total)))
    assert processor.call_count==page_count
    assert len(result.pages)==page_count
    assert progress_updates[-1]==(page_count,page_count)
    assert not any("尚未 OCR" in warning for warning in result.warnings)


def test_excel_sheet_limit_enforced():
    wb=Workbook()
    for index in range(50):
        wb.create_sheet("sheet"+str(index))
    stream=BytesIO()
    wb.save(stream)
    with pytest.raises(DocumentReadError,match="超過 50"):
        analyze_upload(stream.getvalue(),"many.xlsx")


def test_csv_reader_does_not_parse_unbounded_rows():
    content=("sku,name\n" + "\n".join(f"SKU{n},Item {n}" for n in range(10030))).encode()
    result=analyze_upload(content,"big.csv")
    assert len(result.products)==10000


def _paired_documents():
    a=Product(sku="SKU1",name="Cup",material="PP",source="a.pdf",page=1)
    a.fields['material']=Evidence('a.pdf',1,'材質：PP')
    b=Product(sku="SKU1",name="Cup",material="PET",source="b.pdf",page=1)
    b.fields['material']=Evidence('b.pdf',1,'材質：PET')
    a_doc=Analysis('a.pdf','a'*64,1,[a],[],{1:'材質：PP'})
    b_doc=Analysis('b.pdf','b'*64,1,[b],[],{1:'材質：PET'})
    return a,[a_doc,b_doc]


def test_ai_conflict_must_reference_both_different_values():
    product,docs=_paired_documents()
    case=prepare_case(product,docs,"JP")
    result=validate_audit_result(json.dumps({
        "summary":"待人工查核","findings":[
            {"title":"單一資料不足以支持衝突","type":"conflict",
             "evidence_ids":["E1"],"next_step":"核對"},
            {"title":"材質存在不一致","type":"conflict",
             "evidence_ids":["E1","E2"],"next_step":"請供應商確認版本"}]
    },ensure_ascii=False),case)
    assert len(result['findings'])==1
    assert result['findings'][0]['evidence_ids']==["E1","E2"]
    assert result['discarded_unverified']==1


def test_ai_claiming_formal_legal_clearance_is_suppressed():
    product,docs=_paired_documents()
    case=prepare_case(product,docs,"JP")
    result=validate_audit_result(json.dumps({
        "summary":"本商品已符合全部法規。",
        "findings":[
            {"title":"完全合規","type":"review","evidence_ids":["E1"],
             "next_step":"無需覆核"}
        ],
        "supplier_questions":[]
    },ensure_ascii=False),case)
    assert len(result['findings'])==0
    assert '已隱藏' in result['summary']


def test_country_next_button_stays_disabled_until_context_saved():
    from test_streamlit_smoke import FakeCaseStore, FakeLegalIndex, app_test
    with patch("packproof.cloud_backend.CloudCaseStore",FakeCaseStore), \
         patch("packproof.cloud_backend.CloudLegalIndex",FakeLegalIndex):
        at=app_test("法規預審").run()
        assert not at.exception
        nxt=[b for b in at.button if b.label=="下一步：產生文件"]
        assert len(nxt)==1 and not nxt[0].disabled
        selectors=[x for x in at.selectbox if x.label=="出口目的市場"]
        assert len(selectors)==1
        selectors[0].select("US").run()
        assert not at.exception
        nxt=[b for b in at.button if b.label=="下一步：產生文件"]
        assert nxt[0].disabled


def test_ai_related_document_cap_visible_in_source():
    from pathlib import Path
    page=(Path(__file__).resolve().parents[1]/"pages"/"1_AI_法遵稽核.py").read_text()
    assert "max_selections=3" in page
    assert "linked_shas={labels[label] for label in linked}|{selected_sha}" in page



def test_custom_country_law_pdf_can_be_indexed_as_unverified_source():
    from packproof.cloud_backend import CloudLegalIndex
    document=pymupdf.open()
    page=document.new_page()
    body="\n".join("Published official reference to packaging policies and other requirements."
                   for _ in range(30))
    page.insert_text((35,40),body,fontsize=10)
    pdf_blob=document.tobytes()
    document.close()

    class CaptureAPI:
        def __init__(self):
            self.tables=[]
            self.storage=[]
        def storage_upload_document(self,path,data,mime):
            self.storage.append((path,len(data),mime))
        def upsert(self,table,payload,keys):
            self.tables.append(table)
            return []
    api=CaptureAPI()
    store=CloudLegalIndex(api,"0a3d3caa-678e-4cbc-9653-0b8d3550147e")
    result=store.import_pdf(pdf_blob,"sample.pdf",
        "https://environment.gov.in/documents/packaging-rules",
        "2026-11-03",expected_market="OTHER")
    assert result["market"]=="OTHER"
    assert result["fragments"]>0
    assert "pp_legal_sources" in api.tables
    assert api.storage

    with pytest.raises(ValueError):
        store.import_pdf(pdf_blob,"fake.pdf",
            "http://example.org/fake", "2026",expected_market="OTHER")
    with pytest.raises(ValueError):
        store.import_pdf(pdf_blob,"known.pdf",
            "https://www.gov.uk/government/collections/extended-producer-responsibility-for-packaging",
            "2026",expected_market="OTHER")


def test_current_korean_government_domain_is_classified():
    from packproof.markets import market_from_url
    assert market_from_url("https://mcee.go.kr/eng/web/index.do?menuId=466")=="KR"
