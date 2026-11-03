"""Safety and output validation for AI package-document audit."""
import json
from io import BytesIO
from docx import Document
from packproof.offline_engine import Product, Analysis, Evidence
from packproof.audit_assistant import (
    prepare_case, build_audit_prompt, validate_audit_result,
    supplier_request, audit_memo_docx)


def sample(filename, value):
    quote=f'材質：{value}'
    p=Product(sku='S100',name='Cup',material=value,source=filename,page=1)
    p.fields['material']=Evidence(filename,1,quote)
    return Analysis(filename,('a' if filename=='old.pdf' else 'b')*64,1,
                    [p],[],{1:'S100\n'+quote})


def test_cross_document_risks_are_identified():
    a,b=sample('old.pdf','PP'),sample('new.pdf','PET')
    case=prepare_case(a.products[0],[a,b],'JP',{'actor':'supplier'},[])
    assert len(case['documents'])==2
    assert len(case['evidence'])==2
    assert any(x['code']=='POTENTIAL_CONFLICT' for x in case['deterministic_issues'])
    assert 'JP' in build_audit_prompt(case)


def test_unverified_quote_does_not_become_ai_citation():
    a=sample('old.pdf','PP')
    a.products[0].fields['material']=Evidence('fake.pdf',1,'材質：PP')
    case=prepare_case(a.products[0],[a],'EU')
    assert not case['evidence']
    assert any(x['code']=='MISSING_EVIDENCE' for x in case['deterministic_issues'])


def test_fake_reference_and_unsupported_statement_are_dropped():
    a=sample('old.pdf','PP')
    case=prepare_case(a.products[0],[a],'US')
    proposals={'summary':'需核對','findings':[
        {'title':'來源可查','type':'review','priority':'high','reason':'文件記載','evidence_ids':['E1'],'next_step':'核對批次'},
        {'title':'虛構','type':'review','priority':'high','reason':'錯誤','evidence_ids':['E999'],'next_step':'核對'},
        {'title':'無來源','type':'review','priority':'high','reason':'錯誤','evidence_ids':[],'next_step':'核對'}
    ],'supplier_questions':['請提供最新規格書']}
    result=validate_audit_result(json.dumps(proposals,ensure_ascii=False),case)
    assert len(result['findings'])==1
    assert result['discarded_unverified']==2
    assert result['findings'][0]['evidence_ids']==['E1']


def test_supplier_notice_and_word_export():
    a=sample('old.pdf','PP')
    case=prepare_case(a.products[0],[a],'SG')
    result={'summary':'來源材料需核對','findings':[], 'supplier_questions':['請提供測試報告']}
    letter=supplier_request(case,result)
    assert 'S100' in letter and '請提供測試報告' in letter
    blob=audit_memo_docx(case,result,letter)
    assert blob[:2]==b'PK'
    doc=Document(BytesIO(blob))
    text='\n'.join(p.text for p in doc.paragraphs)
    assert '來源材料需核對' in text and '人工' in text


def test_unrelated_sku_excluded():
    a,b=sample('old.pdf','PP'),sample('new.pdf','PET')
    b.products[0].sku='S200'
    case=prepare_case(a.products[0],[a,b],'CA')
    assert len(case['documents'])==1
    assert not any(x['code']=='POTENTIAL_CONFLICT' for x in case['deterministic_issues'])
