"""Annex VII technical documentation and Annex VIII DoC must be distinct."""
from io import BytesIO
from docx import Document
from packproof.official_docs import create_document, split_annex_documents
from packproof.offline_engine import Product, Analysis


def case():
    p=Product(sku="SKU-12",name="Empty carton",source="sup.pdf",page=1,material="Paper")
    a=Analysis("sup.pdf","c"*64,1,[p],[],{1:"SKU-12"})
    return p,a


def body(data):
    doc=Document(BytesIO(data))
    return "\n".join([p.text for p in doc.paragraphs])


def test_separate_legal_annexes_do_not_embed_the_other_annex():
    p,a=case()
    x=split_annex_documents(p,a)
    assert set(x)=={"annex_vii_zh","annex_vii_en","unsigned_doc_zh","unsigned_doc_en"}
    for k,v in x.items():
        raw=body(v)
        headings=[p.text for p in Document(BytesIO(v)).paragraphs
                  if p.style.name.startswith("Heading")]
        if k.startswith("annex_vii"):
            assert "ANNEX VII" in headings or "附件 VII" in headings
            assert "ANNEX VIII" not in headings and "附件 VIII" not in headings
        else:
            assert "ANNEX VIII" in headings or "附件 VIII" in headings
            assert "ANNEX VII" not in headings and "附件 VII" not in headings
            assert "Signed for and on behalf of" in raw or "簽署" in raw
            assert "NOT SIGNED" in raw or "未簽署" in raw


def test_legacy_combined_document_api_kept_for_existing_integrations():
    p,a=case()
    raw=body(create_document("en",p,a))
    assert "ANNEX VII" in raw and "ANNEX VIII" in raw
