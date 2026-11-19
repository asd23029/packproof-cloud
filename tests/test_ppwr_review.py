"""PPWR evidence-first scope, phase-in and later-of deadlines."""
from dataclasses import replace
from packproof.legal import CaseContext, evaluate
from packproof.offline_engine import Product
from packproof.ppwr_review import classification_gaps, staged_requirements


def scope(**kwargs):
    return replace(CaseContext(target="yes",is_packaging="yes",food_contact="yes",
                               market_date="2026-11-19",actor="supplier"),**kwargs)


def test_empty_packaging_is_not_auto_excluded():
    x=scope(empty_packaging="yes",packaging_level="sales")
    codes={c["code"] for c in classification_gaps(x)}
    assert "CLASS-EMPTY" in codes
    assert "CLASS-SUPPLY" in codes


def test_empty_packaging_requires_reason_even_if_excluded():
    rows=classification_gaps(scope(is_packaging="no"))
    assert rows[0]["code"]=="CLASS-EXCLUSION"
    assert rows[0]["status"]=="仍待法律覆核"


def test_scope_has_sales_grouped_transport_and_service():
    from packproof.ppwr_review import LEVELS
    assert {"sales","grouped","transport","service"}<=set(LEVELS)


def test_phase_in_does_not_claim_2030_criteria_now():
    rows={r["code"]:r for r in staged_requirements(scope())}
    assert rows["PPWR-BASE"]["status"].startswith("已達")
    for key in ("PPWR-RECYCLE-GRADES","PPWR-PCR","PPWR-MIN"):
        assert rows[key]["status"]=="尚未到主要適用時點"


def test_later_of_deadlines_are_not_misreported_as_automatic_2030_compliance():
    rows={r["code"]:r for r in staged_requirements(scope(market_date="2032-01-01"))}
    assert rows["PPWR-RECYCLE-GRADES"]["status"]=="日期與授權／執行細則待核對"
    assert rows["PPWR-PCR"]["status"]=="日期與授權／執行細則待核對"


def test_missing_or_invalid_date_never_implies_compliance():
    for value in ("","2026-02-30","2029"):
        rows=staged_requirements(scope(market_date=value))
        assert all(r["status"]=="市場日期待確認" for r in rows)


def test_food_pfas_check_only_when_food_contact_yes():
    assert "PPWR-PFAS" in {r["code"] for r in staged_requirements(scope())}
    assert "PPWR-PFAS" not in {r["code"] for r in staged_requirements(scope(food_contact="no"))}


def test_legal_pre_review_has_classification_and_staged_findings():
    p=Product(sku="SKU-X",name="Cup",source="test.pdf",page=1,material="PP")
    findings=evaluate(p,scope(empty_packaging="yes",packaging_level="sales"))
    codes={f.code for f in findings}
    assert "CLASS-EMPTY" in codes
    assert "PPWR-RECYCLE-GRADES" in codes
    assert "PPWR-PCR" in codes
    assert all("符合法規" not in f.status for f in findings)
