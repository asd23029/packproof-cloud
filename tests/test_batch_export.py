"""Multi-SKU document packages, partial failures and spreadsheet safety."""
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

from packproof.batch_export import batch_documents, MAX_BATCH_PRODUCTS
from packproof.offline_engine import Analysis, Product
from packproof.legal import CaseContext
from dataclasses import asdict


def _case(sku, filename, sha, market="JP"):
    product=Product(sku=sku,name="Paper packaging",material="Paper",
                    weight="12 g",intended_use="Takeaway bag",
                    source=filename,page=1)
    analysis=Analysis(filename=filename,sha256=sha,page_count=1,
                      products=[product],warnings=[],pages={1:""})
    context=asdict(CaseContext(market=market,actor="Importer",
                              market_date="2026-11-04",
                              is_packaging="yes",target="yes"))
    return analysis,product,context


def test_batch_export_two_countries_generates_two_report_pairs_and_summary():
    a,p,ca=_case("A-01","a.pdf","a"*64,"JP")
    b,q,cb=_case("B-02","b.pdf","b"*64,"US")
    contexts={(a.sha256,p.sku,p.page):ca,(b.sha256,q.sku,q.page):cb}
    blob,rows=batch_documents([(a,p),(b,q)],[a,b],contexts)
    assert len(rows)==2
    assert {row["market"] for row in rows}=={"JP","US"}
    with ZipFile(BytesIO(blob)) as archive:
        files=archive.namelist()
        assert sum(name.endswith(".docx") for name in files)==4
        assert "PackProof_批次預審總表.xlsx" in files
        summary=load_workbook(BytesIO(archive.read("PackProof_批次預審總表.xlsx")))
        sheet=summary.active
        assert sheet["B4"].value=="A-01"
        assert sheet["B5"].value=="B-02"
        assert sheet["D4"].value != sheet["D5"].value


def test_batch_partial_failure_does_not_block_others():
    a,p,ca=_case("A-01","a.pdf","a"*64)
    b,q,cb=_case("B-02","b.pdf","b"*64)
    archive,rows=batch_documents([(a,p),(b,q)],[a,b],
                                   {(a.sha256,p.sku,p.page):ca})
    assert len(rows)==2
    assert rows[1]["status"]=="待補資料"
    assert "尚未儲存" in rows[1]["error"]
    with ZipFile(BytesIO(archive)) as z:
        assert sum(name.endswith(".docx") for name in z.namelist())==2


def test_manual_provided_field_kept_as_unverified_in_batched_doc():
    a,p,ctx=_case("MANUAL-1","supplier.pdf","a"*64)
    p.material="PET（人工補充）"
    blob,rows=batch_documents([(a,p)],[a],{(a.sha256,p.sku,p.page):ctx})
    with ZipFile(BytesIO(blob)) as z:
        names=[n for n in z.namelist() if n.endswith("_zh-TW.docx")]
        assert len(names)==1
        from docx import Document
        doc=Document(BytesIO(z.read(names[0])))
        alltext="\n".join(p.text for p in doc.paragraphs)
        assert "PET" in alltext
        assert rows[0]["issues"]


def test_batch_unsafe_sku_is_safe_zip_entry_and_spreadsheet_text():
    a,p,ctx=_case("=HYPERLINK(\"evil\")/../foo","a.pdf","a"*64)
    blob,rows=batch_documents([(a,p)],[a],{(a.sha256,p.sku,p.page):ctx})
    with ZipFile(BytesIO(blob)) as z:
        names=z.namelist()
        assert not any("../" in name or "..\\" in name for name in names)
        summary=load_workbook(BytesIO(z.read("PackProof_批次預審總表.xlsx")))
        assert summary.active["B4"].data_type=="s"


def test_over_limit_blocks_batch():
    a,p,ctx=_case("A","a.pdf","a"*64)
    with pytest.raises(ValueError):
        batch_documents([(a,p)]*(MAX_BATCH_PRODUCTS+1),[a],
                        {(a.sha256,p.sku,p.page):ctx})
