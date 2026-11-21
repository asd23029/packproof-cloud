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
            assert "PackProof_case_manifest.json" in t
            assert "DRAFT-2026-12" in t
            assert "PACK-12-V2" in t
            assert "wrong.pdf" not in t
            assert any(mark in t.lower() for mark in ("non signée", "nicht unterzeichnet", "未簽署", "unsigned"))
        saved=json.loads(z.read("PackProof_case_manifest.json"))
        assert saved["snapshot"]["approved_signature"] is False
        assert saved["verified_source_references"][0]["report_id"]=="LAB-12"
        assert saved["conformity_asserted"] is False
        assert {row["article"] for row in saved["article_5_to_12_crosswalk"]} == {
            f"Article {x}" for x in range(5,13)}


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
        assert "EU-Konformitätserklärung Nr. (*) [PRÜFUNG AUSSTEHEND]" in t


def test_manufacturer_packaging_identifier_is_distinct_from_supplier_sku():
    p,a,c = sample()
    c.pop("packaging_identifier")
    review = inspect_case(p,a,c,{"a"*64,"b"*64})
    assert "製造商管控的包裝唯一識別碼" in review["pending"]
    data,_ = multilingual_package(p,a,c,["en"],{"a"*64,"b"*64})
    with ZipFile(BytesIO(data)) as z:
        t = body(z.read(next(n for n in z.namelist() if n.endswith(".docx"))))
        assert "TW-PP-12" in t
        assert "1. No … (unique identification of the packaging)" in t
        assert "[PENDING REVIEW]" in t


def test_invalid_date_and_manual_corrections_are_flagged():
    p,a,c = sample()
    c["market_date"] = "2026-99-99"
    p.notes = ["material：人工修正"]
    review = inspect_case(p,a,c,{"a"*64,"b"*64})
    assert "供應市場日期、目的國與交易角色" in review["pending"]
    assert "人工修改欄位與來源核對" in review["pending"]



def test_official_annex_viii_fixed_wording_in_each_language():
    from packproof.ppwr_official_models import ANNEX_VIII
    p,a,c=sample()
    data,_=multilingual_package(p,a,c,["en","fr","de","zh"],{"a"*64,"b"*64})
    with ZipFile(BytesIO(data)) as archive:
        for lang, model in ANNEX_VIII.items():
            raw=archive.read(next(n for n in archive.namelist()
                                  if n.endswith(f"_UNSIGNED_{lang}.docx")))
            doc=Document(BytesIO(raw))
            text="\n".join(p.text for p in doc.paragraphs)
            assert model["annex"] in text
            assert model["footnote"] in text
            assert model["unsigned"] in text
            for idx,label in enumerate(model["fields"],1):
                assert f"{idx}. {label}" in text
            for marker in model["signature"]:
                assert marker in text
            # The legal responsibility appears only as the official third label.
            assert text.count(model["fields"][2]) == 1


def test_article_crosswalk_evidence_links_only_to_correct_article_and_sku():
    p,a,c=sample()
    c["workflow"]["evidence"][0]["rule_codes"]=["PPWR-PFAS"]
    data,manifest=multilingual_package(p,a,c,["en"],{"a"*64,"b"*64})
    matrix=manifest["article_5_to_12_crosswalk"]
    art5=next(x for x in matrix if x["article"]=="Article 5")
    art10=next(x for x in matrix if x["article"]=="Article 10")
    assert art5["evidence"][0]["report_id"]=="LAB-12"
    assert not art10["evidence"]
    assert all(x["conformity_asserted"] is False for x in matrix)
    c["workflow"]["evidence"][0]["sku"]="other-SKU"
    assert not inspect_case(p,a,c,{"a"*64,"b"*64})["article_matrix"][0]["evidence"]


def test_standards_and_other_union_acts_need_documented_review_and_sha():
    p,a,c=sample()
    c["applied_standards"]=[
        {"reference":"EN 9999:2026", "reviewer":"QA",
         "status":"已人工核對","evidence_sha":"b"*64},
        {"reference":"FAKE-UNLINKED", "reviewer":"QA",
         "status":"已人工核對","evidence_sha":"c"*64},
    ]
    c["other_union_acts"]=[
        {"reference":"Regulation (EC) No 1935/2004",
         "publication_reference":"OJ L 338, 13.11.2004",
         "reviewer":"QA", "status":"已人工核對","evidence_sha":"b"*64},
    ]
    output,manifest=multilingual_package(p,a,c,["en"],{"a"*64,"b"*64})
    with ZipFile(BytesIO(output)) as archive:
        text=body(archive.read(next(n for n in archive.namelist() if n.endswith(".docx"))))
        assert "EN 9999:2026" in text
        assert "FAKE-UNLINKED" not in text
        assert "Regulation (EC) No 1935/2004" in text
    assert len(manifest["snapshot"]["applied_standards"])==1
    assert len(manifest["snapshot"]["other_union_acts"])==1


def test_unverified_notified_body_is_not_placed_in_field_seven():
    p,a,c=sample()
    c["notified_body"]={"decision":"certificate","name":"Invented Lab",
                        "certificate":"FAKE-123"}
    blob,manifest=multilingual_package(p,a,c,["en"],{"a"*64,"b"*64})
    assert manifest["snapshot"]["notified_body"]["decision"]=="pending"
    with ZipFile(BytesIO(blob)) as archive:
        text=body(archive.read(next(n for n in archive.namelist() if n.endswith(".docx"))))
        assert "Invented Lab" not in text


def test_member_state_language_is_explicitly_checked_in_zip_manifest():
    p,a,c=sample()
    blob,manifest=multilingual_package(p,a,c,["en"],{"a"*64,"b"*64})
    assert manifest["language_review"]["suggested_locale"]=="de"
    assert manifest["language_review"]["included"] is False
    assert "德文" in manifest["language_review"]["state"]
    _,manifest2=multilingual_package(p,a,c,["en","de"],{"a"*64,"b"*64})
    assert manifest2["language_review"]["included"] is True


def test_unconfirmed_fields_red_and_annex_viii_output_is_shared_across_routes():
    p,a,c=sample()
    c["packaging_identifier"]=""
    from packproof.official_docs import create_document
    official=create_document("en",p,a,c,part="viii")
    doc=Document(BytesIO(official))
    assert any(run.font.color and str(run.font.color.rgb) == "B31A21"
               for p in doc.paragraphs for run in p.runs if "[PENDING REVIEW]" in run.text)
    assert "1. No … (unique identification of the packaging)" in body(official)
    assert "ANNEX VIII" in body(official)
    assert not any(p.text.strip() == "ANNEX VII" for p in doc.paragraphs)



def test_unpublished_union_act_is_not_inserted_into_point_five():
    p,a,c=sample()
    c["other_union_acts"]=[{
        "reference":"Regulation (EU) Fake/0", "status":"已人工核對",
        "reviewer":"QA", "evidence_sha":"b"*64
    }]
    data,manifest=multilingual_package(p,a,c,["fr"],{"a"*64,"b"*64})
    assert manifest["snapshot"]["other_union_acts"]==[]
    with ZipFile(BytesIO(data)) as archive:
        t=body(archive.read(next(n for n in archive.namelist() if n.endswith(".docx"))))
        assert "Fake/0" not in t


def test_document_technical_labels_are_localized_in_german_and_french():
    p,a,c=sample()
    blob,_=multilingual_package(p,a,c,["de","fr"],{"a"*64,"b"*64})
    with ZipFile(BytesIO(blob)) as archive:
        de=body(archive.read(next(n for n in archive.namelist() if n.endswith("_de.docx"))))
        fr=body(archive.read(next(n for n in archive.namelist() if n.endswith("_fr.docx"))))
        assert "Stückgewicht" in de and "Verwendungszweck" in de
        assert "Poids unitaire" in fr and "Utilisation prévue" in fr
