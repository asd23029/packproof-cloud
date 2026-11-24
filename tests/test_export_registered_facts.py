"""Missing-data messaging must reflect recorded case facts, not fixed template text."""
from io import BytesIO

from docx import Document
from packproof.offline_engine import Product, Evidence, _field_fragments, _from_rows
from packproof.official_docs import create_document


def case_with_workflow():
    product = Product(
        sku="PACK-100", name="飲料杯", material="PP", dimensions="6 x 5 cm",
        weight="10 g", intended_use="食品接觸容器", source="catalog.pdf", page=3,
        fields={"material": Evidence("catalog.pdf", 3, "材質：PP")},
    )
    context = {
        "market": "EU", "target": "yes", "is_packaging": "yes",
        "eu_state": "Germany", "market_date": "2026-11-24",
        "actor": "manufacturer", "packaging_level": "sales",
        "workflow": {
            "manufacturer": "Example Co.",
            "manufacturer_address": "Street 1",
            "components": [{"name": "杯身", "material": "PP", "weight_g": "10",
                            "supplier": "Vendor A", "batch": "B001"}],
            "evidence": [{"type": "遷移測試", "document": "migration.pdf",
                          "report_id": "LAB-123", "sku": "PACK-100",
                          "status": "已收到待確認", "reviewer": "QA"}],
        },
    }
    return product, context


def all_document_text(blob):
    doc = Document(BytesIO(blob))
    return "\n".join(p.text for p in doc.paragraphs) + "\n" + "\n".join(
        c.text for table in doc.tables for row in table.rows for c in row.cells
    )


def test_annex_vii_uses_actual_bom_and_evidence_instead_of_static_missing():
    product, context = case_with_workflow()
    zh = all_document_text(create_document("zh", product, context=context, part="vii"))
    en = all_document_text(create_document("en", product, context=context, part="vii"))
    assert "案件工作台已登錄 1 筆包裝 BOM" in zh
    assert "案件已登錄 1 筆與檢測／聲明有關的證據" in zh
    assert "LAB-123" in zh and "Vendor A" in zh
    assert "1 component BOM row(s)" in en
    assert "1 test/declaration-related evidence" in en
    assert "migration.pdf" in en
    assert "型錄未載明" not in zh
    assert "附錄 A" not in zh and "附錄 B" not in zh


def test_empty_register_does_not_claim_original_document_lacks_data():
    product, context = case_with_workflow()
    context["workflow"]["components"] = []
    context["workflow"]["evidence"] = []
    zh = all_document_text(create_document("zh", product, context=context, part="vii"))
    assert "案件工作台尚未登錄包裝 BOM" in zh
    assert "目前案件工作台尚未登錄檢測／聲明類證據" in zh
    assert "本次上傳文件未提供" not in zh


def test_colonless_supplier_fields_and_spreadsheet_quotes():
    assert ("材質", "PP") in _field_fragments("材質 PP")
    assert ("重量", "12.5g") in _field_fragments("重量 12.5g")
    assert _field_fragments("這份材料用於包裝") == []
    result = _from_rows(
        [{"SKU": "BOX-55", "品名": "紙盒", "材質": "紙", "重量": "18g"}],
        "supplier.xlsx", "a" * 64,
    )
    p = result.products[0]
    assert p.material == "紙" and p.weight == "18g"
    assert p.fields["material"].quote == "材質：紙"
    assert p.fields["weight"].quote == "重量：18g"
