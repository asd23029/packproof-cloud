"""Evidence-linked multilingual DoC generation and validation."""
from io import BytesIO
from zipfile import ZipFile
import json
from docx import Document
import pytest

from packproof.declaration_studio import inspect_case, multilingual_package
from packproof.offline_engine import Product, Analysis


def sample():
    product = Product(sku="TW-PP-12", name="食品容器", material="PP",
                      source="spec.pdf", page=2, intended_use="食品接觸")
    analysis = Analysis(filename="spec.pdf", sha256="a" * 64, page_count=2,
                        products=[product], warnings=[], pages={2: "PP"})
    ctx = {"market": "EU", "target": "yes", "is_packaging": "yes",
           "packaging_level": "sales", "eu_state": "Germany",
           "market_date": "2026-12-01", "actor": "manufacturer",
           "declaration_reference": "DRAFT-2026-12",
           "packaging_identifier": "PACK-12-V2",
           "food_contact": "yes",
           "intended_use": "food container",
           "workflow": {
               "manufacturer": "Maker Ltd",
               "manufacturer_address": "1 Example Street, Taiwan",
               "components": [{"name": "Cup", "material": "PP",
                               "weight_g": "12.0"}],
               "evidence": [
                   {"document": "lab.pdf", "status": "已人工核對",
                    "reviewer": "QC", "sku": "TW-PP-12",
                    "source_sha": "b" * 64,
                    "report_id": "LAB-12", "type": "遷移測試"},
                   {"document": "wrong.pdf", "status": "已人工核對",
                    "reviewer": "QC", "sku": "OTHER",
                    "source_sha": "c" * 64},
               ],
           }}
    return product, analysis, ctx


def body(blob):
    return "\n".join(x.text for x in Document(BytesIO(blob)).paragraphs)


def test_all_four_languages_share_exact_same_source_fingerprint():
    p,a,c = sample()
    data, manifest = multilingual_package(
        p,a,c,["zh","en","de","fr"],known_shas={"a"*64,"b"*64}
    )
    with ZipFile(BytesIO(data)) as z:
        names = z.namelist()
        assert len(names) == 5
        texts = [body(z.read(name)) for name in names if name.endswith(".docx")]
        assert len(texts) == 4
        for t in texts:
            assert "TW-PP-12" in t and "Maker Ltd" in t
            assert manifest["case_fingerprint_sha256"] in t
            assert "LAB-12" in t
            assert "DRAFT-2026-12" in t
            assert "PACK-12-V2" in t
            assert "wrong.pdf" not in t
            assert any(mark in t.lower() for mark in ("non signée", "nicht unterzeichnet", "未簽署", "unsigned"))
        assert json.loads(z.read("PackProof_case_manifest.json"))["snapshot"]["approved_signature"] is False


def test_wrong_sku_expired_unlinked_evidence_not_promoted_to_verified():
    p,a,c = sample()
    c["workflow"]["evidence"][0]["valid_until"] = "2020-01-01"
    result = inspect_case(p,a,c,{"a"*64,"b"*64})
    assert not result["linked_evidence"]
    assert "可追溯的人工核對證據" in result["pending"]


def test_missing_values_are_explicit_not_silent_defaults():
    p,a,c = sample()
    c["workflow"]["manufacturer"] = ""
    c["workflow"]["manufacturer_address"] = ""
    data, manifest = multilingual_package(p,a,c,["en"],{"a"*64,"b"*64})
    assert "法定製造商及完整地址" in manifest["snapshot"]["outstanding"]
    with ZipFile(BytesIO(data)) as z:
        text = body(z.read(next(n for n in z.namelist() if n.endswith(".docx"))))
        assert "[PENDING REVIEW]" in text and "Regulation (EU) 2025/40" in text


def test_non_eu_does_not_get_false_eu_document():
    p,a,c = sample()
    c["market"] = "JP"
    with pytest.raises(ValueError):
        multilingual_package(p,a,c,["en"])


def test_food_contact_support_requires_same_sku_and_actual_source_match():
    p,a,c = sample()
    no_match = inspect_case(p,a,c,{"a"*64})
    assert "食品接觸材料支持文件" in no_match["pending"]
    linked = inspect_case(p,a,c,{"a"*64,"b"*64})
    assert "食品接觸材料支持文件" not in linked["pending"]
    c["workflow"]["evidence"][0]["sku"] = "WRONG"
    wrong_sku = inspect_case(p,a,c,{"a"*64,"b"*64})
    assert "食品接觸材料支持文件" in wrong_sku["pending"]


def test_declaration_number_is_a_required_traceable_field():
    p,a,c = sample()
    c.pop("declaration_reference")
    review = inspect_case(p,a,c,{"a"*64,"b"*64})
    assert "符合性聲明編號" in review["pending"]
    data,_ = multilingual_package(p,a,c,["de"],{"a"*64,"b"*64})
    with ZipFile(BytesIO(data)) as z:
        t = body(z.read(next(n for n in z.namelist() if n.endswith(".docx"))))
        assert "DoC No.: [PRÜFUNG AUSSTEHEND]" in t


def test_manufacturer_packaging_identifier_is_distinct_from_supplier_sku():
    p,a,c = sample()
    c.pop("packaging_identifier")
    review = inspect_case(p,a,c,{"a"*64,"b"*64})
    assert "製造商管控的包裝唯一識別碼" in review["pending"]
    data,_ = multilingual_package(p,a,c,["en"],{"a"*64,"b"*64})
    with ZipFile(BytesIO(data)) as z:
        t = body(z.read(next(n for n in z.namelist() if n.endswith(".docx"))))
        assert "TW-PP-12" in t
        assert "1. No. (unique identification of the packaging)" in t
        assert "[PENDING REVIEW]" in t


def test_invalid_date_and_manual_corrections_are_flagged():
    p,a,c = sample()
    c["market_date"] = "2026-99-99"
    p.notes = ["material：人工修正"]
    review = inspect_case(p,a,c,{"a"*64,"b"*64})
    assert "供應市場日期、目的國與交易角色" in review["pending"]
    assert "人工修改欄位與來源核對" in review["pending"]
