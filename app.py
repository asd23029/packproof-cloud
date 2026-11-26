"""PackProof Cloud: 私人文件、文字辨識與 PPWR 預審。"""
from __future__ import annotations

from dataclasses import asdict
from io import BytesIO
import json
from pathlib import Path
import zipfile
import os
import time

import pymupdf
import streamlit as st

from packproof.cloud_backend import (CloudCaseStore, CloudLegalIndex, CloudError,
    sign_in,sign_up,refresh_login)
from packproof.ai_providers import generate_json
from packproof.ai_settings import provider_controls
from packproof.file_safety import safe_download_stem, safe_download_filename
from packproof.product_selector import choose_product
from packproof.batch_export import batch_documents, MAX_BATCH_PRODUCTS
from packproof.case_workspace_ui import render_workspace
from packproof.case_workflow import (deliverables, internal_review, customer_packet,
                                    signature_readiness, epr_workbook, supplier_request,
                                    readiness, customer_packet_en)
from packproof.offline_engine import analyze_upload, DocumentReadError
from packproof.offline_ocr import ocr_ready
from packproof.engineering_quality import (
    validate_upload, verify_evidence, export_blockers,
)
from packproof.legal import CaseContext, evaluate
from packproof.official_docs import two_language_documents
from packproof.markets import MARKETS, OFFICIAL_LAWS, evaluate_market, market_documents
from packproof.local_model import verify_fields, _parse_model_json, LocalModelError

ROOT = Path(__file__).resolve().parent
FIELDS = {
    'name': '產品名稱', 'material': '材質／組成', 'dimensions': '尺寸',
    'weight': '單件重量', 'capacity': '容量', 'packing': '供貨包裝',
    'intended_use': '用途', 'properties': '特性／宣稱',
}

st.set_page_config(page_title='PackProof｜文件與法規預審', page_icon='📑',
                   layout='wide', initial_sidebar_state='expanded')
st.markdown("""<style>
html,body,[data-testid="stAppViewContainer"]{font-family:-apple-system,BlinkMacSystemFont,"Noto Sans CJK TC","Microsoft JhengHei",sans-serif;background:#fff;color:#1d1d1f}
.block-container{max-width:1140px;padding-top:2.5rem;padding-bottom:4rem}
[data-testid="stSidebar"]{background:#f5f5f7;border-right:1px solid #e8e8ed}
[data-testid="stMetric"]{border:1px solid #eeeeef;border-radius:16px;padding:14px;background:#fafafa}
[data-testid="stDataFrame"]{border:1px solid #e8e8ed;border-radius:12px;overflow:hidden}
[data-testid="stVerticalBlockBorderWrapper"]{border-radius:16px!important}
[data-testid="stButton"] button[kind="primary"],[data-testid="stFormSubmitButton"] button[kind="primary"],[data-testid="stDownloadButton"] button[kind="primary"]{background:#0071e3!important;border:1px solid #0071e3!important;color:white!important;font-weight:600!important;min-height:46px;border-radius:12px!important}
[data-testid="stButton"] button[kind="primary"]:hover,[data-testid="stFormSubmitButton"] button[kind="primary"]:hover,[data-testid="stDownloadButton"] button[kind="primary"]:hover{background:#0066cc!important}
[data-testid="stButton"] button:focus-visible,[data-testid="stFormSubmitButton"] button:focus-visible,[data-testid="stDownloadButton"] button:focus-visible{outline:3px solid #a3cfff!important;outline-offset:2px}
div[data-baseweb="input"]>div,div[data-baseweb="select"]>div{border-radius:11px!important}
h1{font-size:clamp(2rem,3.6vw,2.7rem)!important;font-weight:720!important;letter-spacing:-.035em}
h2,h3{letter-spacing:-.02em}
</style>""",unsafe_allow_html=True)


def setting(name: str) -> str:
    # Do not provide server-funded AI API keys to disposable guest sessions.
    if st.session_state.get('guest_mode') and name.endswith('_API_KEY'):
        return ''
    # Cloud secrets are read on the server, never embedded in GitHub.
    val=os.environ.get(name,'')
    if val: return val
    try: return str(st.secrets.get(name,'') or '')
    except (FileNotFoundError,KeyError): return ''


def auth_screen(url: str, key: str) -> None:
    st.caption("PACKPROOF")
    st.title("包裝法遵，從這裡開始。")
    st.write("三個步驟完成商品整理、證據核對與多語言聲明。")
    mode=st.radio("使用方式", ["立即體驗", "登入帳號", "建立帳號"],
                  horizontal=True, key="auth_path")
    if mode == "立即體驗":
        st.caption("無須註冊，資料暫存於目前工作階段。")
        if st.button("開始使用", type="primary", width="stretch"):
            st.session_state["guest_mode"]=True
            st.rerun()
    elif mode == "登入帳號":
        with st.form("login_form"):
            email=st.text_input("電子郵件", placeholder="name@example.com")
            password=st.text_input("密碼", type="password")
            submitted=st.form_submit_button("登入並繼續", type="primary",
                                            width="stretch")
        if submitted:
            try:
                user=sign_in(url,key,email.strip(),password)
                st.session_state["cloud_login"]=user
                st.session_state["cloud_exp"]=time.time()+int(user.get("expires_in",3600))
                st.rerun()
            except CloudError as exc:
                st.error(str(exc))
    else:
        with st.form("signup_form"):
            email=st.text_input("電子郵件",key="register_email")
            password=st.text_input("設定密碼（至少 8 碼）",
                                   type="password",key="register_pass")
            submitted=st.form_submit_button("建立帳號", type="primary",width="stretch")
        if submitted:
            if len(password)<8:
                st.warning("密碼至少需要 8 碼。")
            else:
                try:
                    sign_up(url,key,email.strip(),password)
                    st.success("註冊資料已送出，請至信箱完成驗證。")
                except CloudError as exc:
                    st.error(str(exc))


def get_login(url: str, key: str) -> dict | None:
    data=st.session_state.get('cloud_login')
    if not data: return None
    if time.time()+60>=st.session_state.get('cloud_exp',0):
        try:
            data=refresh_login(url,key,data['refresh_token'])
            st.session_state['cloud_login']=data
            st.session_state['cloud_exp']=time.time()+int(data.get('expires_in',3600))
        except (CloudError,KeyError):
            st.session_state.pop('cloud_login',None)
            return None
    return data


url,key=setting('SUPABASE_URL'),setting('SUPABASE_ANON_KEY')
if not url or not key:
    st.title('PackProof')
    st.error('服務尚未完成設定，請聯絡網站管理員。')
    st.stop()

guest_mode=bool(st.session_state.get('guest_mode'))
if guest_mode:
    from packproof.guest_backend import get_guest_store, get_guest_legal_index
    s=get_guest_store()
    session={"user":{"id":s.user_id,"email":"訪客（暫存工作階段）"}}
else:
    session=get_login(url,key)
    if not session:
        auth_screen(url,key)
        st.stop()
user_id=session.get('user',{}).get('id','')
if not user_id:
    st.session_state.pop('cloud_login',None)
    st.rerun()
# Never retain one user's AI suggestions or selected document after another
# account signs in within the same browser session.
if st.session_state.get('_account_scope_user') != user_id:
    for state_key in tuple(st.session_state.keys()):
        if state_key in {'ai_proposals','ai_proposal_sha','ai_proposal_page',
                         'ai_proposal_provider','ai_proposal_model',
                         'user_openai_api_key', 'page','目前文件','關聯文件','商品／料號','interface_mode'} or state_key.startswith(('ctx_', 'audit_', 'extract_', 'user_', 'pre_review_')) or state_key.startswith('simple_'):
            st.session_state.pop(state_key,None)
    st.session_state['_account_scope_user'] = user_id
if guest_mode:
    idx=get_guest_legal_index(s)
else:
    s=CloudCaseStore(url,key,session['access_token'],user_id)
    idx=CloudLegalIndex(s.api,s.user_id)


def download_zip(zh_bytes: bytes, en_bytes: bytes, sku: str, market: str = 'EU') -> bytes:
    stream = BytesIO()
    sku = safe_download_stem(sku)
    marker = 'PPWR_AnnexVII-VIII' if market == 'EU' else f'{market}_pre_review'
    with zipfile.ZipFile(stream, 'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr(f'{sku}_{marker}_zh-TW.docx', zh_bytes)
        z.writestr(f'{sku}_{marker}_EN.docx', en_bytes)
    return stream.getvalue()


def pdf_preview(blob: bytes, page_num: int, evidence=None):
    from PIL import Image, ImageDraw
    with pymupdf.open(stream=blob,filetype='pdf') as pdf:
        if not (1 <= page_num <= len(pdf)):
            st.warning('原始頁碼不在此 PDF 內。')
            return
        scale = 1.6
        rect = pdf[page_num-1].rect
        if (rect.width <= 0 or rect.height <= 0
                or rect.width * rect.height * scale * scale > 24_000_000):
            st.warning('這一頁尺寸過大，已略過高解析度預覽。請在原始 PDF 中查看。')
            return
        pix = pdf[page_num-1].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        img = Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        if evidence and evidence.x >= 0 and evidence.y >= 0:
            d = ImageDraw.Draw(img)
            # 舊版證據欄位只有文字行起點；此框提示位置，不表示完整文字 bbox。
            x,y=int(evidence.x*scale),int(evidence.y*scale)
            d.rectangle((max(0,x-7),max(0,y-5),min(img.width,x+115),min(img.height,y+24)),
                        outline='#E74C3C',width=3)
        st.image(img,caption=f'原始 PDF 第 {page_num} 頁（紅框為候選引文附近位置）',
                 width='stretch')


def navigate(page: str) -> None:
    """Handle navigation in the button callback, before widgets are instantiated."""
    st.session_state['page'] = page


def navigate_ai_audit() -> None:
    """Open the primary audit workflow from any other PackProof step."""
    st.session_state['page'] = 'AI 分析與稽核'
    st.session_state['ai_workspace_mode'] = '法遵稽核'


if 'interface_mode' not in st.session_state:
    # Opening an old workbench link keeps existing deep-link and test paths usable.
    st.session_state['interface_mode'] = (
        '完整工作台' if 'page' in st.session_state else '簡易模式'
    )
with st.sidebar:
    st.caption('PACKPROOF')
    st.radio('操作模式', ['簡易模式', '完整工作台'],
             key='interface_mode', horizontal=False)
if st.session_state['interface_mode'] == '簡易模式':
    from packproof.quickstart_ui import render_quickstart
    with st.sidebar:
        st.caption('一個畫面，一項主要操作。')
        account_action = st.selectbox(
            '帳號', ['目前工作階段', '結束訪客模式' if guest_mode else '登出'],
            key='simple_account_action'
        )
        if account_action != '目前工作階段':
            st.session_state.clear()
            st.rerun()
    render_quickstart(s, analyze_upload, validate_upload, ocr_ready)
    st.stop()

with st.sidebar:
    st.markdown('## PackProof')
    st.caption('完整工作台')
    st.caption(session.get('user',{}).get('email','已登入'))
    if st.button('結束訪客模式' if guest_mode else '登出',width='stretch'):
        st.session_state.clear()
        st.rerun()
    st.divider()
    st.caption('主要流程：匯入文件 → 商品覆核 → 法規預審 → 產生文件')
    if st.session_state.get('page') == 'AI 輔助':
        st.session_state['page'] = 'AI 分析與稽核'
    active = st.radio('功能選單', ['總覽','匯入文件','商品覆核','法規預審','產生文件','AI 分析與稽核','官方法規查詢','操作紀錄'], label_visibility='collapsed',key='page')
    st.divider()
    st.caption('訪客資料僅存於目前工作階段，離開後可能遺失。' if guest_mode else '文件存放於私人雲端空間')
st.title(active)
st.caption('供應鏈文件辨識、法規預審與可追溯的多語言聲明')
try:
    existing_sources = s.list_sources()
except CloudError as exc:
    st.error(str(exc))
    st.stop()
if active == '總覽':
    a,b,c=st.columns(3)
    a.metric('文件',len(existing_sources))
    b.metric('商品',sum(v['products'] for v in existing_sources))
    c.metric('儲存位置','訪客暫存' if guest_mode else '私人雲端')
    st.markdown('### 三步驟・多語言歐盟聲明')
    st.caption('① 確認產品與製造商 → ② 核對證據及缺口 → ③ 選擇語言並產出。')
    st.button('開始產生多語言 EU DoC',type='primary',width='stretch',
              disabled=not existing_sources,on_click=navigate,args=('產生文件',))
    st.markdown('### 完整工作流程')
    st.caption('初次使用可依序匯入文件、覆核商品及儲存法規情境。')
    c1,c2=st.columns(2)
    with c1:
        st.markdown('**1. 匯入文件**')
        st.caption('上傳 PDF、Word、Excel、圖片或型錄。')
        st.button('開始匯入',type='primary',width='stretch',
                  on_click=navigate,args=('匯入文件',))
    with c2:
        st.markdown('**2. 商品覆核**')
        st.caption('檢查辨識資訊與文件來源。')
        st.button('前往商品覆核',disabled=not existing_sources,width='stretch',
                  on_click=navigate,args=('商品覆核',))
    c3,c4=st.columns(2)
    with c3:
        st.markdown('**3. 法規預審**')
        st.caption('選擇出口國家並確認適用情境。')
        st.button('前往法規預審',disabled=not existing_sources,width='stretch',
                  on_click=navigate,args=('法規預審',))
    with c4:
        st.markdown('**4. 產生文件**')
        st.caption('多語言 EU DoC、技術文件與各國預審資料。')
        st.button('前往產生文件',disabled=not existing_sources,width='stretch',
                  on_click=navigate,args=('產生文件',))
    st.button('開啟 AI 法遵稽核', disabled=not existing_sources,
              on_click=navigate_ai_audit, width='stretch')
    if existing_sources:
        st.markdown('### 最近文件')
        st.dataframe([{'檔案':x['name'],'商品數':x['products']} for x in existing_sources[:10]],hide_index=True,width='stretch')
    st.stop()

if active == '匯入文件':
    st.subheader('新增文件')
    st.write('拖曳檔案或點選下方區域上傳。支援 PDF、Word、Excel、CSV、文字和圖片。')
    files = st.file_uploader('選擇文件',
                             type=['pdf','docx','xlsx','csv','txt','png','jpg','jpeg'],
                             accept_multiple_files=True)
    use_ocr = st.checkbox('掃描 PDF 自動補做 OCR（逐頁辨識，可能較久）', value=ocr_ready(), key='cloud_upload_ocr', help='網站優先讀取 PDF 文字層；僅在圖片型頁面文字不足時啟動 OCR。')
    if not ocr_ready():
        st.warning('掃描文字 OCR 尚未準備完成；仍可辨識具有文字層的 PDF、Word、Excel 或 CSV。')
    if st.button('匯入並分析',type='primary',disabled=not files):
        succeeded = 0
        for file in files or []:
            try:
                content=file.getvalue()
                validate_upload(file.name,content)
                progress=st.progress(0,text=f'{file.name}：準備分析')
                def report(page,total):
                    progress.progress(min(page/max(total,1),1.0),text=f'{file.name}：已處理 {page}/{total} 頁')
                try:
                    with st.spinner(f'分析並儲存 {file.name} ...'):
                        image_file=file.name.lower().endswith(('.png','.jpg','.jpeg'))
                        obj=analyze_upload(content,file.name,use_ocr=(use_ocr or image_file),progress=report)
                        digest=s.add_source(file.name,content)
                        if digest != obj.sha256:
                            raise ValueError('來源 SHA-256 與解析結果不一致')
                        s.save_analysis(obj)
                finally:
                    progress.empty()
                st.success(f'{file.name} 已匯入，找到 {len(obj.products)} 筆商品資料。')
                for warn in obj.warnings[:3]:
                    st.caption(warn)
                succeeded += 1
            except (DocumentReadError,ValueError,OSError,CloudError) as exc:
                st.error(f'{file.name}：{exc}')
        if succeeded:
            st.success('匯入完成。可至「商品覆核」查看結果。')
    current_sources=s.list_sources()
    if current_sources:
        st.metric('已匯入文件', len(current_sources))
        st.divider()
        st.button('下一步：商品覆核',type='primary',width='stretch',
                  on_click=navigate,args=('商品覆核',))


if active == '官方法規查詢':
    st.subheader('常見出口市場｜官方法規資料庫')
    st.write('已內建各市場的政府官方法規連結與預審清單。可另上傳官方 PDF 建立個人全文索引。')
    st.caption('以下提供官方法規查詢入口，可逐項查詢申報門檻、法規版本與地域適用條件。')
    law_market = st.selectbox('選擇目的市場', list(MARKETS),
                              format_func=lambda v: MARKETS[v], key='law_library_market')
    refs = OFFICIAL_LAWS.get(law_market, ())
    if refs:
        for i, (title, official_url, note) in enumerate(refs):
            with st.container(border=True):
                st.markdown('**' + title + '**')
                st.caption(note)
                st.link_button('查看政府官方法規', official_url)
    else:
        st.info('可上傳目的國法規 PDF 建立私人索引。自訂來源尚未經系統驗證官方身分，報告不會自動判定符合法律。')
    uploaded_laws = [v for v in idx.sources() if v['market'] == law_market]
    st.markdown('#### 已建立的私人法規全文索引')
    st.caption(f'這個市場已匯入 {len(uploaded_laws)} 份 PDF；不同使用者的資料彼此隔離。')
    if uploaded_laws:
        st.dataframe([{'文件': v['title'], '頁數':v['pages'], '版本':v['revision'],
                       '官方來源':v['url']} for v in uploaded_laws],
                     hide_index=True, width='stretch')
    with st.expander('上傳政府官方法規 PDF 並建立全文索引'):
        with st.form('legal_pdf_import_' + law_market):
            pdf = st.file_uploader('官方法規 PDF（須有可搜尋的文字層）', type=['pdf'],
                                   key='legal_pdf_' + law_market)
            law_url = st.text_input('PDF 原始來源網址（必填，其他國家須人工確認官方身分）',
                                    placeholder='https:// 政府網站的實際文件來源')
            revision = st.text_input('法規版次或取得日期', value='')
            submitted = st.form_submit_button('匯入此市場的法規全文', type='primary')
        if submitted:
            if pdf is None or not law_url.strip() or not revision.strip():
                st.error('請選擇 PDF，填寫實際的政府官方來源網址與版本／取得日期。')
            else:
                try:
                    result = idx.import_pdf(pdf.getvalue(), pdf.name, law_url.strip(), revision.strip(),
                        expected_market=law_market)
                    st.success(f"已匯入 {result['pages']} 頁，建立 {result['fragments']} 個文字索引段落。")
                    st.caption('系統未自動下載比對官方原件；自訂國家僅儲存使用者提供的來源，法規真實性與適用性仍待人工確認。')
                except (ValueError, RuntimeError, CloudError, OSError) as exc:
                    st.error(str(exc))
    if uploaded_laws and law_market == "EU" and not guest_mode:
        with st.expander('選用：建立私人 pgvector 語意索引'):
            st.caption('只支援已上傳的 EU 官方法規 PDF；索引與原檔均維持帳號隔離。'
                       '建立索引會將選定 PDF 的文字段落傳送至 OpenAI embeddings API，可能產生 API 費用。'
                       '法規版本由上傳者登錄，系統不保證文件自動更新為最新版本。')
            with st.form('law_vector_index'):
                chosen_law = st.selectbox(
                    '選擇已匯入的歐盟法規文件',
                    [law['sha'] for law in uploaded_laws],
                    format_func=lambda value: next(
                        law['title'] + '｜' + law['revision']
                        for law in uploaded_laws if law['sha'] == value))
                embedding_key = st.text_input(
                    '你的 OpenAI API 金鑰（只用於本次索引）', type='password')
                vectors_consent = st.checkbox(
                    '我同意將選取的歐盟法規 PDF 文字傳送至 OpenAI 建立向量索引')
                start_index = st.form_submit_button('建立法規向量索引')
            if start_index:
                if not embedding_key.strip() or not vectors_consent:
                    st.error('請提供 API 金鑰並確認本次法規文字傳送。')
                else:
                    try:
                        with st.spinner('正在建立法規文字向量索引…'):
                            done = idx.vectorize_source(chosen_law, embedding_key)
                        st.success('建立完成：' + str(done['indexed']) +
                                   ' 段法規文字。來源版本：' + done['source_revision'])
                    except (ValueError, CloudError, RuntimeError) as exc:
                        st.error(str(exc))
    if uploaded_laws:
        st.markdown('#### 搜尋已上傳的法規全文')
        st.caption('法規檢索提供官方原文與版本線索；條文適用性由規則引擎和人工核對。')
        with st.form('law_search_form_' + law_market):
            query = st.text_input('條號、法規內容或查詢問題（目前市場）')
            search_mode = st.radio(
                '檢索方式', ['關鍵字', '語意＋關鍵字']
                if law_market == 'EU' and not guest_mode else ['關鍵字'],
                horizontal=True)
            search_key = st.text_input('OpenAI API 金鑰（語意檢索用）',
                                       type='password') if search_mode != '關鍵字' else ''
            submitted_search = st.form_submit_button('搜尋法規')
        if submitted_search:
            try:
                if not query.strip():
                    raise ValueError('請輸入查詢內容。')
                if search_mode != '關鍵字' and not search_key.strip():
                    raise ValueError('語意檢索需要 OpenAI API 金鑰。')
                found = idx.hybrid_search(query, api_key=search_key.strip()
                                          if search_mode != '關鍵字' else None,
                                          market=law_market, limit=8)
                st.session_state['legal_hits_' + law_market] = found
            except (ValueError, CloudError, RuntimeError) as exc:
                st.error(str(exc))
        for hit in st.session_state.get('legal_hits_' + law_market, []):
            st.markdown('**' + str(hit['section']) + '｜第 ' + str(hit['page']) + ' 頁**')
            st.caption('來源版次：' + str(hit.get('revision') or '待確認'))
            st.write(str(hit.get('quote') or '')[:600])
            if hit.get('url'):
                st.link_button('查看官方法規來源', hit['url'])
    st.divider()
    st.button('下一步：操作紀錄',width='stretch',
              on_click=navigate,args=('操作紀錄',))
    st.stop()

sources=s.list_sources()
if not sources:
    if active == '商品覆核':
        st.info('尚未匯入文件，請先新增文件。')
    elif active == '法規預審':
        st.info('尚無商品可查核。')
    elif active == '產生文件':
        st.info('尚無商品可輸出。')
    elif active == 'AI 分析與稽核':
        st.info('尚未匯入文件，請先新增文件。')
    elif active == '操作紀錄':
        st.info('目前沒有操作紀錄。')
    st.button('前往匯入文件',type='primary',width='stretch',
              on_click=navigate,args=('匯入文件',))
    st.stop()

source_labels={f'{v["name"]} • {v["sha"][:10]} • {v["products"]} 筆':v['sha'] for v in sources}
with st.sidebar:
    selected_label = st.selectbox('目前文件',list(source_labels))
sha=source_labels[selected_label]
with st.sidebar:
    linked_labels = st.multiselect('其他關聯文件（最多 3 份）',
        [label for label in source_labels if label != selected_label],
        max_selections=3,
        help='目前文件會自動納入；最多再選 3 份同一商品與供應鏈的文件。')
linked_shas = {source_labels[x] for x in linked_labels} | {sha}
case_analyses = [s.get_analysis(x) for x in linked_shas]
base_analysis = s.get_analysis(sha)
analysis = s.apply_corrections(base_analysis)
products = analysis.products
# Product selection is the first visible control on every case workflow page.
# A dedicated session value preserves the chosen SKU across those pages.
chosen_idx, selected_product = choose_product(
    products, sha, user_id, active
)
if selected_product is None and active in ('法規預審', '產生文件', 'AI 分析與稽核'):
    st.info('尚無可檢驗產品，請先至「商品覆核」建立或確認產品。')

if active == '商品覆核':
    if not selected_product:
        st.warning('沒有找到商品編碼。請確認文件內容，或新增產品資料。')
        with st.form('manual_product_form'):
            pname=st.text_input('原文件中看到的產品名稱')
            ppage=st.number_input('所在頁碼',min_value=1,max_value=max(1,analysis.page_count),value=1)
            reviewer=st.text_input('建立人員姓名／代碼')
            create=st.form_submit_button('建立待覆核產品記錄')
        if create:
            try:
                new_sku=s.add_manual_product(sha,int(ppage),pname,reviewer)
                st.success(f'已建立：{new_sku}。全部未驗證欄位須經人工核實。')
                st.rerun()
            except (ValueError,CloudError) as exc:
                st.error(str(exc))
    else:
        p=selected_product
        st.subheader(f'{p.sku}｜{p.name}')
        m1,m2,m3=st.columns(3)
        m1.metric('來源頁',p.page)
        m2.metric('已有引文欄位',len(p.fields))
        m3.metric('自動配對信心',p.confidence)
        related=[]
        for other in case_analyses:
            if other.sha256 != sha:
                for op in other.products:
                    if op.sku == p.sku:
                        related.append({'文件':other.filename,'料號':op.sku,'材質':op.material,
                                        '規格':op.dimensions,'重量':op.weight,'頁碼':op.page})
        if related:
            with st.expander('同一案件／同料號：其他文件的證據（不自動合併）'):
                st.dataframe(related,hide_index=True,width='stretch')
                st.caption('請先核對企業名稱、批次與產品版本，再採用關聯文件內容。')
        if p.notes:
            with st.expander('辨識風險及人工修改註記'):
                for note in p.notes: st.write('• '+note)
        left,right=st.columns([1.05,1],gap='large')
        with left:
            st.markdown('#### 欄位與對應引文')
            rows=[]
            for key,label in [('sku','SKU／編碼')]+list(FIELDS.items()):
                ev=p.fields.get(key)
                rows.append({'欄位':label,'辨識值':getattr(p,key,''),
                             '引文':ev.quote if ev else '人工修正或尚無直接引文',
                             '頁碼':ev.page if ev else p.page})
            st.dataframe(rows,hide_index=True,width='stretch',
                         column_config={'引文':st.column_config.TextColumn(width='large')})
            st.markdown('#### 修正不確定欄位')
            st.caption('修改後將保留原始文件與操作紀錄。')
            with st.form('correction_form'):
                reviewer=st.text_input('覆核人員',placeholder='例如：品保 A')
                field=st.selectbox('欲修正的欄位',list(FIELDS),
                                   format_func=lambda k:FIELDS[k])
                newval=st.text_input('核實後的正確值',value=getattr(p,field,''))
                committed=st.form_submit_button('儲存修改')
            if committed:
                try:
                    s.record_correction(sha,p,field,newval,reviewer)
                    st.success('修改已儲存。')
                    st.rerun()
                except (ValueError,CloudError) as exc:
                    st.error(str(exc))
        with left:
            missing_fields=[field for field in FIELDS if not str(getattr(p,field,'') or '').strip()]
            with st.expander(f'在 App 內補齊缺漏資料（{len(missing_fields)} 項）',expanded=bool(missing_fields)):
                st.caption('補填值會列為「人工修正待佐證」，保留原始文件及修正紀錄。'
                           '填入數值不會自動取得法規合規資格。')
                if missing_fields:
                    with st.form('fill_missing_fields_'+sha+'_'+str(p.page)+'_'+safe_download_stem(p.sku)):
                        reviewer_missing=st.text_input('覆核人員（必填）')
                        filled={}
                        for field in missing_fields:
                            filled[field]=st.text_input(FIELDS[field],key='fill_'+sha+'_'+str(p.page)+'_'+safe_download_stem(p.sku)+'_'+field)
                        confirm_missing=st.checkbox('我已根據供應商資料或內部紀錄確認補填內容')
                        commit_missing=st.form_submit_button('儲存已填寫的缺漏欄位',type='primary')
                    if commit_missing:
                        provided={field:value.strip() for field,value in filled.items() if value.strip()}
                        if not reviewer_missing.strip() or not confirm_missing or not provided:
                            st.error('請輸入覆核人員、至少一個補填欄位，並勾選人工確認。')
                        else:
                            completed=0
                            try:
                                for field,value in provided.items():
                                    s.record_correction(sha,p,field,value,reviewer_missing)
                                    completed+=1
                                st.success(f'已儲存 {completed} 個補填欄位。')
                                st.rerun()
                            except (CloudError,ValueError) as exc:
                                st.error(f'已儲存 {completed} 項，其餘失敗：{exc}')
                else:
                    st.success('目前沒有空白商品欄位。資料是否有充分原始證據，仍請檢視來源查核。')
        with right:
            st.markdown('#### 原始文件來源')
            field_key=st.selectbox('定位原始證據',list(p.fields),
                                   format_func=lambda k: FIELDS.get(k,'SKU／編碼')) if p.fields else None
            evidence=p.fields.get(field_key) if field_key else None
            if analysis.filename.lower().endswith('.pdf'):
                pdf_preview(s.get_bytes(sha),evidence.page if evidence else p.page,evidence)
            else:
                st.info('目前 PDF 支援原始頁面定位；Word、Excel 可檢視擷取文字與修正記錄。')
            if evidence:
                st.code(evidence.quote,language='text',wrap_lines=True)
        from packproof.engineering_quality import find_cross_document_conflicts
        errs=verify_evidence([base_analysis]) + find_cross_document_conflicts(case_analyses)
        relevant=[e for e in errs if e.sku==p.sku]
        if relevant:
            st.warning('偵測到來源核對問題：請先覆核下列項目，可能限制文件輸出。')
            st.dataframe([asdict(x) for x in relevant],hide_index=True)

if active == '商品覆核':
    st.divider()
    st.button('下一步：法規預審',type='primary',width='stretch',
              disabled=not bool(selected_product),
              on_click=navigate,args=('法規預審',))

if active == '法規預審':
    from packproof.pre_review_ui import render_pre_review
    context_saved = render_pre_review(s, sha, selected_product)
    st.divider()
    st.button('前往 AI 法遵稽核', on_click=navigate_ai_audit,
              width='stretch', key='audit_from_compliance')
    st.button('下一步：產生文件', type='primary', width='stretch',
              disabled=not context_saved,
              on_click=navigate, args=('產生文件',))

if active == '產生文件':
    from packproof.declaration_ui import render_declaration_studio
    render_declaration_studio(s, sha, selected_product, analysis)
    st.divider()
    st.subheader('其他文件與批次匯出')
    export_mode=st.radio('報告產生方式',['單筆產品','批次產品'],
                         horizontal=True,key='export_mode')
    if export_mode == '單筆產品':
        if not selected_product:
            st.warning('尚無可輸出商品。')
        else:
            p=selected_product
            context=s.get_context(sha,p)
            market=context.get('market','EU')
            if market not in MARKETS:
                market='OTHER'
            st.write(f'目前目的市場：**{MARKETS[market]}**')
            st.caption('待確認資料以紅字標記，請依案件狀態選取需要的文件。')
            st.caption('更改市場請先到「法規預審」選擇目的國並儲存。')
            extracted = sum(bool(getattr(p, field, '')) for field in
                            ('material','dimensions','weight','capacity','packing','intended_use'))
            if extracted <= 1:
                st.warning('這筆 SKU 的來源規格僅成功擷取 ' + str(extracted) +
                           ' 項。匯出文件的缺漏欄位會標示待補。請先到「商品覆核」檢視原始文字與欄位引文；'
                           '掃描型 PDF 可回到「匯入文件」啟用 OCR 重新分析。')

            blockers=export_blockers(case_analyses,base_analysis.products[chosen_idx])
            if blockers:
                st.error('來源存在尚未處理的重大證據問題，請先到商品覆核確認。')
                st.dataframe([asdict(entry) for entry in blockers],hide_index=True)
            else:
                from copy import deepcopy
                report_product=deepcopy(p)
                for fld in FIELDS:
                    if any(note.startswith(f'{fld}：') and '人工修正' in note for note in p.notes):
                        value=getattr(report_product,fld,'')
                        setattr(report_product,fld,f'[人工修正待佐證] {value}' if value else '[待確認]')
                try:
                    if market=='EU':
                        from packproof.official_docs import split_annex_documents
                        parts=split_annex_documents(report_product,analysis,context=context)
                        from packproof.review_gate import review_status
                        from packproof.document_templates import manifest
                        review_state = review_status(p, analysis, context)
                        if review_state["valid"]:
                            st.success("案件資料覆核已記錄：" + review_state["reviewer"])
                        else:
                            st.warning("此版本尚未完成資料核對：" + review_state["message"] +
                                       "。仍可下載未簽署草稿，正式簽署前應完成核對。")
                        st.markdown('#### Annex VII｜技術文件（獨立輸出）')
                        st.caption('包含設計、BOM、適用要求、檢測及證據缺口；此為製造商覆核用技術文件。')
                        st.download_button('下載 Annex VII 中文技術文件',parts['annex_vii_zh'],
                            file_name=f'{safe_download_stem(p.sku)}_AnnexVII_zh.docx',
                            mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                        st.download_button('Download Annex VII Technical Documentation',parts['annex_vii_en'],
                            file_name=f'{safe_download_stem(p.sku)}_AnnexVII_en.docx',
                            mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                        st.markdown('#### Annex VIII｜EU DoC 未簽署草稿')
                        st.caption('文件狀態：未簽署。可於完成符合性評估與資料核對後由責任製造商簽署。')
                        st.download_button('下載 Annex VIII 中文未簽署聲明草稿',parts['unsigned_doc_zh'],
                            file_name=f'{safe_download_stem(p.sku)}_EU_DoC_UNSIGNED_zh.docx',
                            mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                        st.download_button('Download Annex VIII UNSIGNED EU DoC',parts['unsigned_doc_en'],
                            file_name=f'{safe_download_stem(p.sku)}_EU_DoC_UNSIGNED_en.docx',
                            mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                        from io import BytesIO as _BytesIO
                        from zipfile import ZipFile as _ZipFile, ZIP_DEFLATED as _ZIP_DEFLATED
                        package=_BytesIO()
                        with _ZipFile(package,'w',_ZIP_DEFLATED) as z:
                            for filename,key in [('AnnexVII_zh','annex_vii_zh'),
                                                 ('AnnexVII_en','annex_vii_en'),
                                                 ('AnnexVIII_UNSIGNED_zh','unsigned_doc_zh'),
                                                 ('AnnexVIII_UNSIGNED_en','unsigned_doc_en')]:
                                z.writestr(f'{safe_download_stem(p.sku)}_{filename}.docx',parts[key])
                            z.writestr('PackProof_document_manifest.json',
                                       json.dumps(manifest('zh/en', review_state),
                                                  ensure_ascii=False, indent=2).encode('utf-8'))
                        st.download_button('下載 Annex VII／VIII 中英文件 ZIP',package.getvalue(),
                            file_name=f'{safe_download_stem(p.sku)}_PPWR_documents.zip',mime='application/zip')
                    else:
                        imported=[row for row in idx.sources() if row['market']==market]
                        zh,en=market_documents(report_product,analysis,market,context,imported)
                        tag=market+'_pre_review'
                        st.download_button('下載繁體中文 Word',zh,
                            file_name=f'{safe_download_stem(p.sku)}_{tag}_zh-TW.docx',
                            mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                        st.download_button('Download English Word',en,
                            file_name=f'{safe_download_stem(p.sku)}_{tag}_EN.docx',
                            mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                        st.download_button('下載中英雙語 ZIP',
                            download_zip(zh,en,p.sku,market),
                            file_name=f'{safe_download_stem(p.sku)}_{tag}_documents.zip',mime='application/zip')
                except (ValueError,RuntimeError,CloudError,OSError) as exc:
                    st.error(f'無法產生文件：{exc}')
            if context:
                st.markdown('### 依收件對象產生實用文件')
                st.caption('內部底稿給品保與法遵、技術資料包給國外客戶、簽署前檢查給責任製造商。'
                           'EPR 表整理申報所需的材質、重量與供貨資料。')
                from packproof.case_workflow import normalize_workspace
                ws=normalize_workspace(context.get('workflow'))
                if not ws['manufacturer'] or not ws['components']:
                    st.warning('尚未完成製造商資料或 BOM；可先產生待補資料底稿，'
                               '請至「法規預審」的出口案件工作台補齊。')
                ready=readiness(p,context)
                st.write('**案件狀態：** '+ready['state']+
                         f"｜待補／待確認項目 {len(ready['missing'])} 項")
                purpose=st.selectbox('文件用途與收件人',[
                    '內部品保／法遵預審底稿',
                    '國外客戶技術資料包（英文）',
                    '客戶技術資料包（繁體中文）',
                    '法定製造商簽署前檢查表',
                    '供應商補件要求',
                    'EPR 重量資料準備',
                    '完整資料包（ZIP）'],key='report_audience')
                exports={
                    '內部品保／法遵預審底稿':(internal_review,'internal_review.docx'),
                    '國外客戶技術資料包（英文）':(customer_packet_en,'customer_packet_EN.docx'),
                    '客戶技術資料包（繁體中文）':(customer_packet,'customer_packet_zh.docx'),
                    '法定製造商簽署前檢查表':(signature_readiness,'signature_checklist.docx'),
                    '供應商補件要求':(supplier_request,'supplier_request.docx'),
                    'EPR 重量資料準備':(epr_workbook,'epr_data.xlsx')}
                try:
                    if purpose == '完整資料包（ZIP）':
                        blob=deliverables(p,analysis,context)
                        filename=safe_download_stem(p.sku)+'_export_delivery.zip'
                        mime='application/zip'
                    else:
                        writer,suffix=exports[purpose]
                        blob=writer(p,context)
                        filename=safe_download_stem(p.sku)+'_'+suffix
                        mime=('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                              if suffix.endswith('xlsx')
                              else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                    st.download_button('下載：'+purpose,blob,file_name=filename,mime=mime,
                                       type='primary',width='stretch')
                    if purpose.startswith(('國外客戶技術資料包','客戶技術資料包')):
                        st.caption('客戶資料包列出測試與聲明文件索引；原始檢測 PDF 可依清單逐份附上。')
                except (ValueError,RuntimeError,CloudError,OSError) as exc:
                    st.error('文件產生失敗：'+str(exc))
    else:
        st.write('選擇本次要檢驗的多個 SKU。每筆使用自己已儲存的出口市場與查核情境，'
                 '獨立輸出中英文 Word，並附 Excel 批次預審總表。')
        st.caption(f'單次最多 {MAX_BATCH_PRODUCTS} 筆；未設定市場、資料缺漏或有矛盾的商品'
                   '會在總表分別註記，不會影響其他商品。')
        resolved=[]
        seen_source=set()
        for doc in [analysis]+case_analyses:
            if doc.sha256 in seen_source:
                continue
            seen_source.add(doc.sha256)
            current_doc=analysis if doc.sha256==sha else s.apply_corrections(doc)
            for product in current_doc.products:
                resolved.append((current_doc,product))
        if not resolved:
            st.info('尚無已辨識商品可供批次處理。請先至商品覆核確認。')
        else:
            choices=list(range(len(resolved)))
            default=choices[:min(10,len(choices))]
            selected_ids=st.multiselect('勾選要產生報告的產品',
                options=choices,default=default,
                max_selections=MAX_BATCH_PRODUCTS,
                format_func=lambda i:(
                    f'{resolved[i][1].sku}｜{resolved[i][1].name[:28]}｜'
                    f'{resolved[i][0].filename}｜第 {resolved[i][1].page} 頁'
                ),
                key='batch_product_choices')
            st.caption(f'已選擇 {len(selected_ids)} / {len(resolved)} 筆商品')
            if selected_ids:
                preview=[{'SKU':resolved[i][1].sku,'品名':resolved[i][1].name,
                          '來源':resolved[i][0].filename,'頁碼':resolved[i][1].page}
                         for i in selected_ids]
                st.dataframe(preview,hide_index=True,width='stretch')
            include_delivery=st.checkbox('批次包含內部底稿、客戶資料包及 EPR 數據',
                value=True,key='batch_delivery_documents')
            selection_key=(tuple((resolved[i][0].sha256,resolved[i][1].sku,
                                   resolved[i][1].page,i) for i in selected_ids),
                           include_delivery)
            if st.button('開始批次檢驗並產生報告',type='primary',
                         disabled=not bool(selected_ids),width='stretch'):
                try:
                    selected_items=[resolved[i] for i in selected_ids]
                    contexts={(doc.sha256,p.sku,p.page):s.get_context(doc.sha256,p)
                              for doc,p in selected_items}
                    laws_by_market={}
                    for row in idx.sources():
                        laws_by_market.setdefault(row['market'],[]).append(row)
                    with st.spinner('正在逐筆產生預審報告與總表...'):
                        archive,rows=batch_documents(
                            selected_items,
                            [doc for doc,_ in selected_items],
                            contexts,laws_by_market,include_delivery=include_delivery)
                    st.session_state['batch_export_result']=(selection_key,archive,rows)
                    st.success(f'已完成 {len(rows)} 筆批次預審。')
                except (CloudError,ValueError,RuntimeError,OSError) as exc:
                    st.session_state.pop('batch_export_result',None)
                    st.error('批次報告產生失敗：'+str(exc))
            cached=st.session_state.get('batch_export_result')
            if cached and cached[0]==selection_key:
                _,archive,rows=cached
                st.markdown('#### 批次檢驗結果')
                st.dataframe([{'SKU':x['sku'],'出口市場':x['market_label'],
                               '狀態':x['status'],'缺漏數量':len(x['missing']),
                               '說明':x['error'] or '；'.join(x['issues'])[:130]} for x in rows],
                             hide_index=True,width='stretch')
                st.download_button('下載批次報告（Excel 總表＋逐 SKU 中英文 Word）',
                    archive,file_name='PackProof_Batch_Review.zip',
                    mime='application/zip',type='primary',width='stretch')
                st.caption('批次報告逐筆列出目的市場、資料來源、檢查結果與待補項目。')
    st.divider()
    st.button('前往 AI 法遵稽核', on_click=navigate_ai_audit,
              width='stretch')
    st.button('下一步：官方法規查詢（選用）',width='stretch',
              on_click=navigate,args=('官方法規查詢',))

if active == 'AI 分析與稽核':
    st.write('使用目前選定的 SKU 與來源文件，進行跨文件稽核或補全商品欄位。')
    st.caption('側邊欄可切換目前文件，並選擇最多 3 份關聯文件；原始文件與覆核紀錄保持可追溯。')
    ai_mode = st.radio(
        '分析功能',
        ['法遵稽核', '欄位辨識'],
        horizontal=True, key='ai_workspace_mode',
        help='法遵稽核適用跨文件風險與補件檢查；欄位辨識適用單一商品來源頁的資訊補全。'
    )
    if ai_mode == '法遵稽核':
        st.caption('檢查供應商文件的規格衝突、來源證據及法規預審疑點，並產出補件清單與可下載的稽核文件。')
        from packproof.audit_ui import render_audit_ui
        render_audit_ui(s, sha, analysis, case_analyses, selected_product, setting)
    else:
        st.caption('僅分析選定商品的原文頁面；產生候選欄位後，由人工逐項核對並決定是否採用。')
        st.subheader('AI 欄位辨識與補全')
        st.write('根據目前選定的商品與來源頁面，擷取可逐字核對的材質、重量、尺寸及其他缺漏欄位。所有建議須人工確認後才會寫入紀錄。')
        st.caption('每日每個帳號最多分析 10 次。')
        provider, model, api_key = provider_controls(setting, 'extract')
        if selected_product and analysis.pages.get(selected_product.page,'').strip():
            page_text=analysis.pages.get(selected_product.page,'')
            st.caption(f'來源文件：{analysis.filename}，第 {selected_product.page} 頁')
            consent=st.checkbox('我同意將目前這一頁的文字傳送至選定的 AI 供應商進行分析。')
            if st.button('開始分析',type='primary',disabled=not bool(api_key) or not consent or not page_text):
                try:
                    with st.spinner('正在分析文件...'):
                        s.consume_ai_credit()
                        allowed={p.sku for p in analysis.products if p.page==selected_product.page}
                        prompt=('你是商品規格表候選資訊辨識工具。不要猜測或宣稱符合法規。'
                                '只回傳JSON {"products":[{"sku":"...","fields":'
                                '{"material":{"value":"...","quote":"原文逐字引句"}}}]}。'
                                '當多欄可能混淆時不要給出欄位。每個quote必須原文完全一致。'
                                f'允許商品編碼：{sorted(allowed)}。\n原文：\n{page_text[:14000]}')
                        raw=generate_json(prompt,provider,api_key,model)
                        proposals=verify_fields(_parse_model_json(raw),page_text,allowed)
                        st.session_state['ai_proposals']=proposals
                        st.session_state['ai_proposal_sha']=sha
                        st.session_state['ai_proposal_page']=selected_product.page
                        st.session_state['ai_proposal_provider']=provider
                        st.session_state['ai_proposal_model']=model
                        st.success('分析完成，請確認以下建議。')
                except (CloudError,LocalModelError,OSError,RuntimeError,KeyError,ValueError,TypeError) as exc:
                    st.error(str(exc))
            if (st.session_state.get('ai_proposal_sha')==sha and
                st.session_state.get('ai_proposal_page')==selected_product.page and
                st.session_state.get('ai_proposal_provider')==provider and
                st.session_state.get('ai_proposal_model')==model):
                selected=st.session_state.get('ai_proposals',{}).get(selected_product.sku,{})
                if selected:
                    st.markdown('#### AI 提取的候選欄位')
                    st.caption('每個建議均含目前頁面可逐字查到的原文引句。'
                               '請核對所選 SKU、商品版本與計量單位。')
                    with st.form('accept_ai_fields_'+sha+'_'+str(selected_product.page)+'_'+safe_download_stem(selected_product.sku)):
                        accepted_fields={}
                        for field,suggestion in selected.items():
                            if field not in FIELDS:
                                continue
                            st.markdown('**'+FIELDS[field]+'**')
                            st.caption('原文引句：'+suggestion['quote'][:280])
                            accepted_fields[field]=st.checkbox(
                                '採用 AI 建議：'+suggestion['value'][:120],
                                value=False,key='ai_accept_'+field)
                        reviewer_ai=st.text_input('採用人員（必填）')
                        confirmed_ai=st.checkbox('我已對照原始文件，確認這些候選資料屬於目前 SKU')
                        apply_ai=st.form_submit_button('儲存已勾選的 AI 建議',type='primary')
                    if apply_ai:
                        chosen=[field for field,ticked in accepted_fields.items() if ticked]
                        if not chosen or not reviewer_ai.strip() or not confirmed_ai:
                            st.error('請勾選至少一個欄位，填寫採用人員並確認原始文件。')
                        else:
                            completed=0
                            try:
                                for field in chosen:
                                    suggestion=selected[field]
                                    if suggestion['quote'] not in page_text:
                                        raise ValueError('原文引句已變更，請重新辨識。')
                                    s.record_correction(sha,selected_product,field,
                                                        suggestion['value'],reviewer_ai)
                                    s._activity(sha,selected_product.sku,'AI_SUGGESTION_ACCEPTED',{
                                        'field':field,'source_quote':suggestion['quote'][:300],
                                        'page':selected_product.page,'provider':provider,
                                        'model':model,'reviewer':reviewer_ai.strip()})
                                    completed+=1
                                st.success(f'已儲存 {completed} 項候選欄位，並保留人工覆核紀錄。')
                                st.rerun()
                            except (CloudError,ValueError) as exc:
                                st.error(f'已儲存 {completed} 項，其餘失敗：{exc}')
                else:
                    st.info('目前沒有找到足夠原文依據的補充資料。')
            st.caption('只傳送目前頁面的擷取文字至選定的 AI 服務，不會傳送整份原始 PDF。請依供應商服務條款使用。')
        else:
            st.info('請選擇有可搜尋原文的 PDF、Word 或文字商品。Excel 可先使用「商品覆核」補填，或切換至上方的「法遵稽核」比對已選文件。')
    st.divider()
    st.button('下一步：官方法規查詢（選用）', width='stretch',
              on_click=navigate, args=('官方法規查詢',))

if active == '操作紀錄':
    st.subheader('來源與稽核軌跡')
    st.dataframe(s.list_sources(),hide_index=True,width='stretch')
    st.caption('每位使用者只能查看自己的檔案及變更紀錄；訪客資料只存在目前工作階段。' if guest_mode else '每位使用者只能查看自己的檔案及變更紀錄')
    st.download_button('下載原始文件',s.get_bytes(sha),file_name=safe_download_filename(analysis.filename),
                       mime='application/octet-stream')
    with st.expander('刪除文件'):
        st.warning('刪除後，這份文件及其商品覆核、法規情境和操作紀錄都無法復原。')
        confirm=st.checkbox('我確定要永久刪除這份文件')
        if st.button('永久刪除',disabled=not confirm):
            try:
                s.delete_source(sha)
                st.success('文件已刪除。')
                st.rerun()
            except (CloudError,ValueError) as exc: st.error(str(exc))
    acts=s.activity(sha)
    if acts: st.dataframe(acts,hide_index=True,width='stretch')
    else: st.info('這份文件尚無人工覆核／情境調整紀錄。')
    if st.button('檢查來源引句完整性'):
        issues=verify_evidence([base_analysis])
        if issues: st.dataframe([asdict(i) for i in issues],hide_index=True)
        else: st.success('檔案引用與原文引句檢查通過。請確認商品與欄位配對結果。')

if active == '操作紀錄':
    st.divider()
    st.button('返回總覽',width='stretch',on_click=navigate,args=('總覽',))
