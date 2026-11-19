"""Streamlit case workspace for material BOM, evidence, issues, and EPR preparation."""
from __future__ import annotations

from datetime import date
from io import BytesIO
import json

import pandas as pd
import streamlit as st

from .case_workflow import (blank_workspace, normalize_workspace, readiness, epr_rows,
                            check_items, MAX_COMPONENTS, MAX_EVIDENCE, MAX_TASKS,
                            TASK_STATES, EVIDENCE_TYPES, EVIDENCE_STATES, epr_workbook)
from .cloud_backend import CloudError
from .file_safety import safe_download_stem

COMP_COLS=['name','material','packaging_level','weight_g','supplier','batch',
           'recycled_pct','recycled_evidence','design_assessment','document']
EVID_COLS=['type','document','version','issuer','sku','batch','report_id',
           'valid_until','source_sha','status','reviewer','rule_codes','note']
TASK_COLS=['title','owner','due_date','status','note']


def _edit_rows(rows,columns,labels,key,max_rows)->list[dict]:
    frame=pd.DataFrame([
        {k:", ".join(str(x) for x in r.get(k,[]) if str(x).strip())
             if isinstance(r.get(k),list)
             else r.get(k,"") for k in columns}
        for r in rows],columns=columns)
    edited=st.data_editor(frame,hide_index=True,num_rows='dynamic',
                          width='stretch',key=key,
                          column_config={k:st.column_config.TextColumn(labels.get(k,k))
                                         for k in columns})
    result=[]
    for row in edited.fillna("").to_dict('records'):
        entry={k:str(row.get(k,"") or "").strip()[:250] for k in columns}
        if any(entry.values()): result.append(entry)
    if len(result)>max_rows:
        raise ValueError(f"單一案件此類項目最多 {max_rows} 筆。")
    return result


def _save(store,sha,product,context,workspace,action):
    original=store.get_context(sha,product)
    merged={**original,**context,'workflow':normalize_workspace(workspace)}
    store.save_context(sha,product,merged)
    store._activity(sha,product.sku,'CASE_WORKSPACE_UPDATED',{'section':action,
        'bom_count':len(workspace['components']),
        'evidence_count':len(workspace['evidence']),
        'task_count':len(workspace['tasks'])})


def render_workspace(store,sha,product,context):
    if not product:
        st.info('請先選擇商品。')
        return
    workspace=normalize_workspace(context.get('workflow'))
    tab1,tab2,tab3,tab4=st.tabs(
        ['企業與客戶資料','包裝 BOM','證據／缺失追蹤','EPR 申報資料準備'])
    key=safe_download_stem(product.sku)+'_'+sha[:14]+'_'+str(product.page)
    with tab1:
        st.write('這些欄位會帶入內部預審底稿和客戶資料包；填寫資訊仍須人工核對。')
        with st.form('company_'+key):
            manufacturer=st.text_input('法定製造商名稱',value=workspace['manufacturer'])
            addr=st.text_input('製造商完整地址',value=workspace['manufacturer_address'])
            importer=st.text_input('目的國進口商／負責人',value=workspace['importer'])
            customer=st.text_input('客戶公司或客戶代號',value=workspace['customer'])
            customer_ref=st.text_input('客戶詢問／訂單編號',value=workspace['customer_reference'])
            packaging_use=st.text_area('實際包裝使用與供貨情境',value=workspace['packaging_use'])
            reviewer=st.text_input('資料確認人員',key='company_reviewer_'+key)
            submit=st.form_submit_button('儲存案件與客戶資料',type='primary')
        if submit:
            if not reviewer.strip():
                st.error('請填寫資料確認人員。')
            else:
                values=dict(workspace,manufacturer=manufacturer,manufacturer_address=addr,
                            importer=importer,customer=customer,customer_reference=customer_ref,
                            packaging_use=packaging_use)
                try:
                    _save(store,sha,product,context,values,'company')
                    st.success('案件資料已儲存。')
                    st.rerun()
                except (CloudError,ValueError) as exc:st.error(str(exc))
    with tab2:
        st.caption('一個 SKU 可能有杯身、蓋子、標籤、印刷層等多種材料。'
                   '請記錄每個組件的材質及單件重量；資料可供 EPR 重量彙整。')
        with st.form('bom_'+key):
            edited=_edit_rows(workspace['components'],COMP_COLS,{
                'name':'組件','material':'材質／樹脂','packaging_level':'包裝層級（sales／grouped／transport／service）',
                'weight_g':'重量 g／件','supplier':'供應商','batch':'批次／製程版本',
                'recycled_pct':'回收料占比％（尚待驗證）','recycled_evidence':'回收料來源／檢測證據編號',
                'design_assessment':'可回收性／減量設計證據編號','document':'材質佐證文件編號'
            },'bom_table_'+key,MAX_COMPONENTS)
            reviewer=st.text_input('BOM 覆核人員',key='bom_reviewer_'+key)
            submitted=st.form_submit_button('儲存 BOM',type='primary')
        if submitted:
            try:
                from .case_workflow import _number
                if not reviewer.strip():raise ValueError('請輸入 BOM 覆核人員。')
                for item in edited:
                    if not item.get('name') or not item.get('material'):
                        raise ValueError('每個 BOM 組件都必須有名稱與材質。')
                    weight=item.get('weight_g','')
                    if weight and _number(weight) is None:
                        raise ValueError('重量請填入非負數字，以 g／件計。')
                    ratio=item.get('recycled_pct','')
                    if ratio and (_number(ratio) is None or _number(ratio)>100):
                        raise ValueError('回收料比例請填 0 至 100。')
                    level=item.get('packaging_level','')
                    if level and level not in ('sales','grouped','transport','service','unknown'):
                        raise ValueError('包裝層級請使用 sales／grouped／transport／service／unknown。')
                values=dict(workspace,components=edited)
                _save(store,sha,product,context,values,'bom')
                st.success('BOM 已儲存，可用於 EPR 重量試算。')
                st.rerun()
            except (CloudError,ValueError) as exc:st.error(str(exc))
    with tab3:
        st.markdown('#### 證據文件登錄')
        st.caption('記錄材料、試驗報告與聲明的 SKU、批次、報告編號、效期及核對狀態。'
                   '可填入已匯入文件的 SHA-256 建立來源關聯；建立關聯不代表試驗已通過。'
                   '法規代碼可由下方逐項查核清單複製，多個以逗號分隔。')
        sources=store.list_sources()
        if sources:
            with st.expander('已匯入文件的 SHA-256（可複製到證據登錄）'):
                st.dataframe([{'文件名稱':x['name'],'SHA-256':x['sha']}
                              for x in sources],hide_index=True,width='stretch')
        with st.form('evidence_'+key):
            evidence=_edit_rows(workspace['evidence'],EVID_COLS,{
                'type':'證據類別','document':'檔案名稱／文件編號','version':'版本／日期',
                'issuer':'簽發單位','sku':'適用 SKU','batch':'適用批次',
                'report_id':'報告編號','valid_until':'有效至 YYYY-MM-DD',
                'source_sha':'已上傳原檔 SHA-256','status':'狀態','reviewer':'核對人',
                'rule_codes':'對應規則代碼（逗號分隔）','note':'備註'
            },'evidence_table_'+key,MAX_EVIDENCE)
            submitted=st.form_submit_button('儲存證據登錄')
        if submitted:
            try:
                source_map={x['sha']:x['name'] for x in sources}
                name_map={}
                for src in sources:
                    name_map.setdefault(src['name'], []).append(src['sha'])
                for index,item in enumerate(evidence):
                    item['id']=str(index+1)
                    item['rule_codes']=[x.strip()[:50] for x in
                        item.get('rule_codes','').split(',') if x.strip()][:15]
                    if item.get('valid_until'):
                        date.fromisoformat(item['valid_until'])
                    if not item.get('source_sha') and len(name_map.get(item.get('document',''),[]))==1:
                        item['source_sha']=name_map[item['document']][0]
                    if item.get('source_sha') and item['source_sha'] not in source_map:
                        raise ValueError('來源 SHA-256 不在本帳號已匯入文件內，請先上傳並核對。')
                    if item.get('sku') and item['sku'].strip().upper()!=str(product.sku).strip().upper():
                        raise ValueError('證據登錄的 SKU 必須與目前案件一致；其他商品請切換案件。')
                    if item.get('status')=='已人工核對' and (
                        not item.get('reviewer') or not item.get('document')):
                        raise ValueError('證據要標記為已人工核對，需填文件名稱及核對人。')
                values=dict(workspace,evidence=evidence)
                _save(store,sha,product,context,values,'evidence')
                st.success('證據登錄已儲存。')
                st.rerun()
            except (CloudError,ValueError) as exc:st.error(str(exc))
        st.markdown('#### 缺失與補件追蹤')
        with st.form('tasks_'+key):
            tasks=_edit_rows(workspace['tasks'],TASK_COLS,{
                'title':'缺失／補件事項','owner':'負責人／供應商',
                'due_date':'期限 YYYY-MM-DD','status':'處理狀態','note':'回覆與處理備註'
            },'tasks_table_'+key,MAX_TASKS)
            submitted=st.form_submit_button('儲存缺失處理狀態')
        if submitted:
            try:
                for task in tasks:
                    task['status']=task.get('status') or '待處理'
                    if task['status'] not in TASK_STATES:
                        raise ValueError('狀態限用：'+', '.join(TASK_STATES))
                    if task.get('due_date'):
                        date.fromisoformat(task['due_date'])
                _save(store,sha,product,context,dict(workspace,tasks=tasks),'tasks')
                st.success('待辦狀態已儲存。')
                st.rerun()
            except (CloudError,ValueError) as exc:st.error(str(exc))
        st.markdown('#### 法規要求與文件對照')
        for item in check_items(product,context):
            with st.expander(item['code']+'｜'+item['subject']+'｜'+item['status']):
                st.write('**待核對：** '+item['action'])
                if item['law']:st.caption(item['law'])
                if item['evidence']:st.write('已核對來源：'+', '.join(item['evidence']))
                if item['legal_url']:st.link_button('查看官方條文來源',item['legal_url'])
        st.caption('條文級查核僅適用內建已明確對應的條款；'
                   '其他國家目前仍以主管機關及申報主題做保守預審。')
    with tab4:
        st.markdown('#### EPR 申報資料準備')
        st.caption('此資料表用來整理可能需要申報的組件材質、重量與出貨量，'
                   '尚未套用各國申報門檻、費率，也不會替你提交至政府系統。')
        with st.form('epr_'+key):
            qty=st.number_input('預估供貨數量（單位包裝件數）',
                min_value=0,max_value=100_000_000,step=100,value=workspace['quantity_units'])
            period=st.text_input('供貨／申報期間',value=workspace['report_period'],
                                 placeholder='例如：2027-Q1')
            role=st.text_input('目的國 EPR 責任主體／登錄編號（如有）',
                               value=workspace['epr_role'])
            market=st.text_input('目的國或地方申報範圍',
                                 value=workspace['epr_market'] or context.get('eu_state') or '')
            saved=st.form_submit_button('儲存 EPR 估算條件')
        if saved:
            try:
                values=dict(workspace,quantity_units=int(qty),report_period=period,
                            epr_role=role,epr_market=market)
                _save(store,sha,product,context,values,'epr')
                st.success('已儲存 EPR 基礎資料。')
                st.rerun()
            except (CloudError,ValueError) as exc:st.error(str(exc))
        preview=epr_rows(product,context)
        if preview:
            st.dataframe(preview,hide_index=True,width='stretch')
            st.download_button('下載 EPR 申報準備 Excel',
                epr_workbook(product,context),
                file_name=safe_download_stem(product.sku)+'_EPR_data_prep.xlsx',
                mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        else:st.info('請先建立 BOM 組件明細。')
