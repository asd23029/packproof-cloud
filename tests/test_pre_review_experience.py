"""Beginner pre-review must stay safe and preserve the complete legal engine."""
from dataclasses import asdict
from unittest.mock import patch
from packproof.pre_review_ui import brief_findings, valid_market_date
from packproof.legal import CaseContext, evaluate
from packproof.offline_engine import Product
from test_streamlit_smoke import app_test, FakeCaseStore, FakeLegalIndex


def test_optional_date_is_safe_but_invalid_input_is_rejected():
    for value in ("", "2027-05-20", "2026-11-19"):
        assert valid_market_date(value)
    for value in ("2027-02-30", "next week", "2027-3-1", "2028-13-01"):
        assert not valid_market_date(value)


def test_summarizer_does_not_relabel_later_rules_as_compliance():
    p=Product(sku="TEST",name="Cup",material="PP",source="test.pdf",page=1)
    ctx=CaseContext(target="yes",is_packaging="yes",food_contact="yes",market_date="2026-11-19")
    result=brief_findings(evaluate(p,ctx))
    assert any(f.code=="PPWR-PCR" for f in result["later"])
    assert not any(f.code=="PPWR-PCR" for f in result["pending"])
    assert any(f.code.startswith("CLASS-") for f in result["pending"])


def test_pre_review_is_short_on_first_visit_and_extra_workbench_hidden():
    with patch("packproof.cloud_backend.CloudCaseStore",FakeCaseStore), \
         patch("packproof.cloud_backend.CloudLegalIndex",FakeLegalIndex):
        at=app_test("法規預審").run()
    assert not at.exception
    assert any(x.label=="開始預審並儲存" for x in at.button)
    assert any("3 步完成" in x.value for x in at.subheader)
    assert not [x for x in at.tabs if "包裝 BOM" in str(x.label)]
    advanced=[x for x in at.checkbox if "開啟進階工作台" in x.label]
    assert len(advanced)==1 and not advanced[0].value


def test_pre_review_does_not_assume_unknown_is_yes():
    p=Product(sku="S",name="Cup",source="spec.pdf",page=1)
    checks=evaluate(p,CaseContext(target="unknown",is_packaging="unknown"))
    assert any(f.code=="SCOPE" and "待確認" in f.status for f in checks)
