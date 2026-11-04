"""Integrated AI-assisted audit view; evidence and human review remain authoritative."""
from __future__ import annotations
from dataclasses import asdict
from hashlib import sha256
import json
import streamlit as st
from .audit_assistant import (
    FIELD_NAMES, prepare_case, build_audit_prompt, validate_audit_result,
    supplier_request, audit_memo_docx)
from .ai_providers import generate_json
from .ai_settings import provider_controls
from .cloud_backend import CloudError
from .file_safety import safe_download_stem
from .legal import CaseContext, evaluate
from .markets import MARKETS, evaluate_market


def render_audit_ui(store, source_sha, analysis, case_analyses, product, setting):
    st.subheader('AI 法遵稽核助手')
    st.write('將規格文件的疑點整理成「待核對事項、原始證據、補件建議」，'
             '協助完成供應鏈文件預審。')
    st.caption('請先在側邊選單「關聯文件」勾選同一案件的型錄、規格書及測試文件。'
               '相同 SKU 可能出自不同供應商；比對結果仍須人工確認。')
    if product is None:
        st.info('請先匯入文件並選擇一個商品 SKU。')
        return
    context=store.get_context(source_sha,product)
    market=context.get('market','EU')
    if market not in MARKETS: market='OTHER'
    relevant=[]
    for doc in case_analyses:
        if doc.sha256==analysis.sha256:
            relevant.append(analysis)
        elif any(str(p.sku).upper()==str(product.sku).upper() for p in doc.products):
            relevant.append(store.apply_corrections(doc))
    if market=='EU':
        allowed=set(CaseContext.__dataclass_fields__)
        ctx=CaseContext(**{k:v for k,v in context.items() if k in allowed})
        legal=evaluate(product,ctx)
    else:
        legal=evaluate_market(product,market,context)
    try:
        case=prepare_case(product,relevant,market,context,legal,
                          candidate_docs=case_analyses)
    except ValueError as exc:
        st.warning(str(exc));return
    case_fp=case['fingerprint']
    c1,c2,c3=st.columns(3)
    c1.metric('關聯文件',len(case['documents']))
    c2.metric('原文引句',len(case['evidence']))
    c3.metric('系統預警',len(case['deterministic_issues']))
    st.caption('目的市場：'+MARKETS[market]+'。以上數據由本地規則分析，不需要 AI API。')
    with st.expander('檢查原文與跨文件疑點',expanded=True):
        if case['deterministic_issues']:
            for issue in case['deterministic_issues']:
                st.markdown('**'+issue['title']+'**')
                st.caption(issue['action'])
        else:
            st.success('未發現目前規則可識別的明顯矛盾；仍需人工抽查。')
        if case['evidence']:
            st.dataframe([{'證據 ID':r['id'],'文件':r['file'],
                '頁碼':r['page'],'欄位':FIELD_NAMES.get(r['field'],r['field']),
                '資料值':r['value'],'原文引句':r['quote']}
                for r in case['evidence']],hide_index=True,width='stretch')
        else:
            st.warning('這個商品沒有可逐字核對的來源引句。AI 無法產生有來源的文件事實判斷。')
        st.caption('來源引句存在性不等於欄位與商品的二維位置配對已完成驗證。')
    if case.get('test_report_candidates'):
        with st.expander('已選文件中的檢驗／測試報告候選頁面',expanded=False):
            st.info('這些是關鍵字辨識的可能報告頁面，不代表報告正確、測試通過或適用所選 SKU。')
            for item in case['test_report_candidates']:
                st.write(f"**{item['file']}｜第 {item['page']} 頁｜{item['kind']}**")
                st.caption(item['relation'])
                st.code(item['excerpt'],language='text',wrap_lines=True)
            st.caption('如需作為正式證據，請在「法規預審」的證據登錄中填寫文件版本、負責人和對應規則。')
    st.markdown('### 使用 AI 產生可執行的稽核建議')
    st.write('**交付內容：** 可追溯的風險摘要、逐項核對方式、供應商補件問題、Word 稽核紀錄。')
    provider, model, api_key = provider_controls(setting, 'audit')
    question=st.text_input('想釐清的稽核問題（可留空）',
         placeholder='例如：同一產品的材質是否衝突？還需補哪些測試文件？',
         key='audit_question')
    request_fp=sha256((case_fp+'\0'+question.strip()+'\0'+provider+'\0'+model).encode()).hexdigest()
    consent=st.checkbox(
         '我同意將選中 SKU 的欄位、原文引句、BOM、已登錄證據摘要、缺失待辦、'
         '目的市場、預審清單與已選文件的候選測試頁文字傳送至所選 AI 供應商。'
         '不會上傳整份 PDF、其他商品或 API 金鑰；候選測試頁與本 SKU 的關聯仍需人工確認。',key='audit_consent')
    st.caption('每個帳號每日最多進行 10 次 AI 呼叫。')
    if st.button('開始 AI 案件稽核',type='primary',
                 disabled=not (api_key and consent),width='stretch'):
        try:
            prompt=build_audit_prompt(case,question)
            with st.spinner('正在整理文件疑點與補件清單…'):
                store.consume_ai_credit()
                raw=generate_json(prompt,provider,api_key,model)
                checked=validate_audit_result(raw,case)
            st.session_state['audit_result']=checked
            st.session_state['audit_scope']=request_fp
            st.success('已生成稽核建議。請核對原文，再決定是否採用。')
            try:
                store._activity(source_sha,product.sku,'AI_CASE_REVIEW',{
                     'market':market,'provider':provider,'model':model,'documents':len(case['documents']),
                     'source_quotes':len(case['evidence']),
                     'findings':len(checked['findings'])})
            except CloudError:
                st.caption('稽核結果已產生，操作紀錄暫時無法寫入。')
        except (CloudError,ValueError,RuntimeError,OSError) as exc:
            st.error(str(exc))
    current=(st.session_state.get('audit_scope')==request_fp)
    result=st.session_state.get('audit_result') if current else None
    if result:
        st.markdown('### AI 稽核結果')
        st.write(result['summary'] or 'AI 沒有產生可確認的摘要。')
        if result['discarded_unverified']:
            st.warning(f"已排除 {result['discarded_unverified']} 項無效或無法驗證引文的建議。")
        lookup={v['id']:v for v in case['evidence']}
        if not result['findings']:
            st.warning('沒有找到引用有效來源的新增問題；請依照系統預警人工覆核。')
        for n,item in enumerate(result['findings'],1):
            with st.expander(f"{n}. {item['title']}｜{item['priority']}",expanded=n==1):
                st.write(item['reason'])
                for ref in item['evidence_ids']:
                    source=lookup[ref]
                    st.caption(f"{ref}｜{source['file']}｜第 {source['page']} 頁")
                    st.code(source['quote'],language='text',wrap_lines=True)
                if not item['evidence_ids']:
                    st.caption('本項為待補證，不代表已經違反法規。')
                st.write('**下一步：** '+item['next_step'])
    else:
        st.info('目前顯示的是規則型初步檢查；選擇 AI 供應商並設定 API 金鑰後可產生進一步建議。')
    if result and result.get('findings'):
        st.markdown('### 將 AI 建議轉成待辦')
        st.caption('AI 僅提出補件建議。由你選擇要追蹤的問題，指派責任人後才寫入案件。')
        with st.form('accept_ai_tasks_'+request_fp):
            chosen={}
            for idx, finding in enumerate(result['findings'][:5]):
                chosen[idx]=st.checkbox(
                    f"新增待辦：{finding['title'][:85]}",value=False,
                    key='ai_task_'+request_fp+'_'+str(idx))
            owner=st.text_input('待辦責任人／供應商（必填）')
            due=st.text_input('預計完成日期（可留空）',placeholder='YYYY-MM-DD')
            approved=st.checkbox('我已檢查 AI 建議與原始證據，確認建立待辦')
            sent=st.form_submit_button('將勾選建議加入缺失追蹤')
        if sent:
            from datetime import date
            from .case_workflow import normalize_workspace, MAX_TASKS
            selected=[result['findings'][i] for i,v in chosen.items() if v]
            if not selected or not owner.strip() or not approved:
                st.error('請選擇至少一項、填寫負責人並確認。')
            else:
                try:
                    if due.strip():date.fromisoformat(due.strip())
                    current=store.get_context(source_sha,product)
                    workspace=normalize_workspace(current.get('workflow'))
                    if len(workspace['tasks'])+len(selected)>MAX_TASKS:
                        raise ValueError('待辦數量已達上限，請先完成或整理舊項目。')
                    existing={(t.get('title',''),t.get('owner','')) for t in workspace['tasks']}
                    added=0
                    for item in selected:
                        title=item['title'][:130]
                        if (title,owner.strip()) in existing:
                            continue
                        workspace['tasks'].append({
                            'title':title,'owner':owner.strip()[:150],
                            'due_date':due.strip(),'status':'待處理',
                            'note':'AI 建議：'+item['next_step'][:170]+
                                   '｜引用：'+','.join(item['evidence_ids']),
                        })
                        added+=1
                    store.save_context(source_sha,product,{**current,'workflow':workspace})
                    st.success(f'已新增 {added} 項待辦。請到「法規預審」的證據／缺失追蹤管理。')
                    st.rerun()
                except (CloudError,ValueError) as exc:
                    st.error(str(exc))
    with st.expander('核對 AI 建議後，在此補填商品缺漏欄位',expanded=False):
        fillable=[field for field in FIELD_NAMES
                  if not str(getattr(product,field,'') or '').strip()
                  or field not in product.fields]
        if fillable:
            st.caption('AI 的判斷只能供參考。請依供應商回覆或正式規格書確認數值，'
                       '每項補填均保留人員與操作紀錄，並標示為人工修正待佐證。')
            with st.form('audit_fill_'+source_sha+'_'+safe_download_stem(product.sku)+'_'+str(product.page)):
                fill_field=st.selectbox('選擇待補或待確認欄位',fillable,
                    format_func=lambda field:FIELD_NAMES[field])
                new_value=st.text_input('覆核後的欄位內容',
                    value=str(getattr(product,fill_field,'') or ''))
                reviewer=st.text_input('覆核人員（必填）')
                verified=st.checkbox('我已依原始文件或供應商正式回覆核對此資料')
                submit=st.form_submit_button('儲存這項修正')
            if submit:
                if not verified or not reviewer.strip() or not new_value.strip():
                    st.error('請完成欄位、覆核人員及確認勾選。')
                else:
                    try:
                        store.record_correction(source_sha,product,fill_field,
                                                new_value.strip(),reviewer.strip())
                        st.success('已儲存修正。請重新檢查稽核結果。')
                        st.rerun()
                    except (CloudError,ValueError) as exc:
                        st.error(str(exc))
        else:
            st.success('此商品目前沒有尚待補填或無原文引句的欄位。')
    st.markdown('### 供應商補件函')
    letter=st.text_area('可編輯後複製給供應商',value=supplier_request(case,result),
        height=200,key='audit_supplier_'+request_fp+('_ai' if result else '_basic'))
    if result:
        st.download_button('下載稽核摘要與補件清單（Word）',
            audit_memo_docx(case,result,letter),
            file_name=f"{safe_download_stem(case['sku'])}_{market}_audit_memo.docx",
            mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            width='stretch')
        archive={'sku':case['sku'],'market':market,
                 'documents':case['documents'],'source_evidence':case['evidence'],
                 'ai_audit':result}
        st.download_button('下載 AI 稽核與來源紀錄（JSON）',
            json.dumps(archive,ensure_ascii=False,indent=2).encode(),
            file_name=f"{safe_download_stem(case['sku'])}_{market}_audit.json",mime='application/json')
    st.caption('AI 僅提出待人工覆核的建議，未逐條完成法律解釋或驗證供應商文件真實性。')
