"""Separate, case-centered AI review page in PackProof Cloud."""
from __future__ import annotations
from pathlib import Path
import os
import sys
import time

import streamlit as st

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

from packproof.cloud_backend import CloudCaseStore, CloudError, refresh_login
from packproof.audit_ui import render_audit_ui
from packproof.product_selector import choose_product

st.set_page_config(page_title='PackProof｜AI 法遵稽核助手',page_icon='🔎',
                   layout='wide',initial_sidebar_state='expanded')


def setting(key):
    if st.session_state.get('guest_mode') and key.endswith('_API_KEY'):
        return ''
    val=os.environ.get(key,'')
    if val:return val
    try:return str(st.secrets.get(key,'') or '')
    except (FileNotFoundError,KeyError):return ''


url=setting('SUPABASE_URL')
key=setting('SUPABASE_ANON_KEY')
if not url or not key:
    st.error('服務資料庫尚未設定完成。')
    st.stop()

guest_mode=bool(st.session_state.get('guest_mode'))
if guest_mode:
    from packproof.guest_backend import get_guest_store
    store=get_guest_store()
    user_id=store.user_id
    login={"user":{"id":user_id,"email":"訪客（暫存工作階段）"}}
else:
    login=st.session_state.get('cloud_login')
    if not login:
        st.title('PackProof｜AI 法遵稽核助手')
        st.info('請先至 PackProof 首頁登入或啟用訪客模式，再開啟 AI 法遵稽核。')
        st.page_link('app.py',label='返回首頁',icon='🏠')
        st.stop()
    if time.time()+60>=st.session_state.get('cloud_exp',0):
        try:
            login=refresh_login(url,key,login['refresh_token'])
            st.session_state['cloud_login']=login
            st.session_state['cloud_exp']=time.time()+int(login.get('expires_in',3600))
        except (CloudError,KeyError):
            st.session_state.pop('cloud_login',None)
            st.warning('登入已過期，請返回首頁重新登入。')
            st.page_link('app.py',label='返回首頁',icon='🏠')
            st.stop()
    user_id=login.get('user',{}).get('id','')
    if not user_id:
        st.error('無法驗證登入身分。')
        st.stop()

# When another account logs in within the same browser, clear all previous AI data.
if st.session_state.get('_audit_user') != user_id:
    for item in tuple(st.session_state):
        if item.startswith(('audit_', 'extract_', 'user_')):
            st.session_state.pop(item,None)
    st.session_state['_audit_user']=user_id

if not guest_mode:
    store=CloudCaseStore(url,key,login['access_token'],user_id)
with st.sidebar:
    st.markdown('## PackProof AI')
    st.caption(login.get('user',{}).get('email','已登入'))
    if guest_mode:
        st.caption('訪客資料僅保存於目前操作階段；AI 功能請使用自己的 API 金鑰。')
    st.page_link('app.py',label='返回文件管理',icon='🏠')
    st.divider()

try:
    sources=store.list_sources()
except CloudError as exc:
    st.error(str(exc))
    st.stop()

if not sources:
    st.title('AI 法遵稽核助手')
    st.info('尚未匯入文件。請先回到首頁上傳供應商型錄、規格書或測試報告。')
    st.page_link('app.py',label='上傳文件',icon='📤')
    st.stop()

labels={f'{v["name"]} · {v["sha"][:10]} · {v["products"]} 個商品':v['sha']
        for v in sources}
options=list(labels)
with st.sidebar:
    current=st.selectbox('目前文件',options,key='audit_current_source')
    linked=st.multiselect('其他關聯文件（最多 3 份）',
            [label for label in options if label != current],
            default=[],max_selections=3,key='audit_related_sources',
            help='目前文件自動納入；最多再加入三份確定屬於同一產品的文件。')
    selected_sha=labels[current]
    linked_shas={labels[label] for label in linked}|{selected_sha}

try:
    documents=[store.get_analysis(source_hash) for source_hash in sorted(linked_shas)]
    selected=next(doc for doc in documents if doc.sha256==selected_sha)
    analysis=store.apply_corrections(selected)
    products=analysis.products
except (CloudError,KeyError,ValueError) as exc:
    st.error('文件資料讀取失敗：'+str(exc))
    st.stop()

if not products:
    st.title('AI 法遵稽核助手')
    st.warning('這份文件未找到可辨識的商品編碼。請先回到「商品覆核」新增或確認商品。')
    st.page_link('app.py',label='返回商品覆核',icon='🔍')
    st.stop()

# Keep the selected SKU aligned with the main review / report workflow.
product_index, product = choose_product(
    products, selected_sha, user_id, 'AI法遵稽核'
)

render_audit_ui(store,selected_sha,analysis,documents,product,setting)

st.divider()
if st.button('下一步：產生文件',type='primary',width='stretch'):
    st.session_state['page']='產生文件'
    st.switch_page('app.py')
