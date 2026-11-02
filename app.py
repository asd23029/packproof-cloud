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
from packproof.cloud_ai import analyze_page
from packproof.offline_engine import analyze_upload, DocumentReadError
from packproof.offline_ocr import ocr_ready
from packproof.engineering_quality import (
    validate_upload, verify_evidence, export_blockers,
)
from packproof.legal import CaseContext, evaluate
from packproof.official_docs import two_language_documents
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
.block-container {max-width:1200px;padding-top:1.6rem;padding-bottom:4rem}
[data-testid="stSidebar"] {background:#f6f8fa;border-right:1px solid #e5eaf0}
[data-testid="stMetric"] {border:1px solid #e4e9ed;border-radius:12px;padding:12px;background:white}
[data-testid="stButton"] button[kind="primary"], [data-testid="stFormSubmitButton"] button[kind="primary"] {background:#17675d;border-color:#17675d}
[data-testid="stDataFrame"] {border-radius:10px;overflow:hidden}
h1 {font-size:2rem!important}
</style>""",unsafe_allow_html=True)


def setting(name: str) -> str:
    # Cloud secrets are read on the server, never embedded in GitHub.
    val=os.environ.get(name,'')
    if val: return val
    try: return str(st.secrets.get(name,'') or '')
    except (FileNotFoundError,KeyError): return ''


def auth_screen(url: str, key: str) -> None:
    st.title('歡迎使用 PackProof')
    st.write('登入後即可管理文件、辨識商品資訊及產生法規預審報告。')
    tab1,tab2=st.tabs(['登入','建立帳號'])
    with tab1:
        with st.form('login_form'):
            email=st.text_input('電子郵件',placeholder='name@example.com')
            password=st.text_input('密碼',type='password')
            submitted=st.form_submit_button('登入',type='primary',use_container_width=True)
        if submitted:
            try:
                user=sign_in(url,key,email.strip(),password)
                st.session_state['cloud_login']=user
                st.session_state['cloud_exp']=time.time()+int(user.get('expires_in',3600))
                st.rerun()
            except CloudError as exc: st.error(str(exc))
    with tab2:
        with st.form('signup_form'):
            email=st.text_input('電子郵件',key='register_email')
            password=st.text_input('設定密碼（至少 8 碼）',type='password',key='register_pass')
            submitted=st.form_submit_button('建立帳號',use_container_width=True)
        if submitted:
            if len(password)<8: st.warning('密碼至少需要 8 碼。')
            else:
                try:
                    sign_up(url,key,email.strip(),password)
                    st.success('已送出註冊資料。請依照信箱中的驗證信完成啟用，再回來登入。')
                except CloudError as exc: st.error(str(exc))
    st.caption('文件僅供帳號本人存取。上傳資料會儲存在受控的雲端空間。')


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
                         'user_openai_api_key', 'page','目前文件','關聯文件','商品／料號'} or state_key.startswith('ctx_'):
            st.session_state.pop(state_key,None)
    st.session_state['_account_scope_user'] = user_id
s=CloudCaseStore(url,key,session['access_token'],user_id)
idx=CloudLegalIndex(s.api,s.user_id)


def download_zip(zh_bytes: bytes, en_bytes: bytes, sku: str) -> bytes:
    stream = BytesIO()
    with zipfile.ZipFile(stream, 'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr(f'{sku}_PPWR_AnnexVII-VIII_zh-TW.docx', zh_bytes)
        z.writestr(f'{sku}_PPWR_AnnexVII-VIII_EN.docx', en_bytes)
    return stream.getvalue()


def pdf_preview(blob: bytes, page_num: int, evidence=None):
    from PIL import Image, ImageDraw
    with pymupdf.open(stream=blob,filetype='pdf') as pdf:
        if not (1 <= page_num <= len(pdf)):
            st.warning('原始頁碼不在此 PDF 內。')
            return
        scale = 1.6
        pix = pdf[page_num-1].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        img = Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        if evidence and evidence.x >= 0 and evidence.y >= 0:
            d = ImageDraw.Draw(img)
            # 舊版證據欄位只有文字行起點；此框提示位置，不表示完整文字 bbox。
            x,y=int(evidence.x*scale),int(evidence.y*scale)
            d.rectangle((max(0,x-7),max(0,y-5),min(img.width,x+115),min(img.height,y+24)),
                        outline='#E74C3C',width=3)
        st.image(img,caption=f'原始 PDF 第 {page_num} 頁（紅框為候選引文附近位置）',
                 use_container_width=True)


def navigate(page: str) -> None:
    """Handle navigation in the button callback, before widgets are instantiated."""
    st.session_state['page'] = page


with st.sidebar:
    st.markdown('## 📦 PackProof')
    st.caption('文件合規管理')
    st.caption(session.get('user',{}).get('email','已登入'))
    if st.button('登出',use_container_width=True):
        st.session_state.clear()
        st.rerun()
    st.divider()
    active = st.radio('功能選單', ['總覽','匯入文件','商品覆核','法規預審','產生文件','AI 輔助','操作紀錄'], label_visibility='collapsed',key='page')
    st.divider()
    st.caption('文件存放於私人雲端空間')
st.title(active)
st.caption('包裝文件與歐盟 PPWR 預審')
try:
    existing_sources = s.list_sources()
except CloudError as exc:
    st.error(str(exc))
    st.stop()
if active == '總覽':
    a,b,c=st.columns(3)
    a.metric('文件',len(existing_sources))
    b.metric('商品',sum(v['products'] for v in existing_sources))
    c.metric('儲存位置','私人雲端')
    st.markdown('### 工作流程')
    st.write('匯入規格書或型錄、確認商品資料、完成法規預審，即可產生中英文文件。')
    a,b,c=st.columns(3)
    with a:
        st.markdown('**1. 匯入文件**')
        st.caption('新增 PDF、Word、Excel 或圖片。')
        st.button('新增文件', type='primary', use_container_width=True,
                  on_click=navigate, args=('匯入文件',))
    with b:
        st.markdown('**2. 覆核商品**')
        st.caption('對照來源確認商品資訊。')
        st.button('查看商品', disabled=not existing_sources, use_container_width=True,
                  on_click=navigate, args=('商品覆核',))
    with c:
        st.markdown('**3. 產生報告**')
        st.caption('匯出繁體中文及英文 Word。')
        st.button('查看匯出', disabled=not existing_sources, use_container_width=True,
                  on_click=navigate, args=('產生文件',))
    if existing_sources:
        st.markdown('### 最近文件')
        st.dataframe([{'檔案':x['name'],'商品數':x['products']} for x in existing_sources[:10]],hide_index=True,use_container_width=True)
    st.stop()

if active == '匯入文件':
    st.subheader('新增文件')
    st.write('拖曳檔案或點選下方區域上傳。支援 PDF、Word、Excel、CSV、文字和圖片。')
    files = st.file_uploader('選擇文件',
                             type=['pdf','docx','xlsx','csv','txt','png','jpg','jpeg'],
                             accept_multiple_files=True)
    if not ocr_ready():
        st.warning('掃描文件辨識服務目前無法使用，請聯絡網站管理員。')
    if st.button('匯入並分析',type='primary',disabled=not files):
        succeeded = 0
        for file in files or []:
            try:
                content=file.getvalue()
                validate_upload(file.name,content)
                if len(content)>25*1024*1024:
                    raise ValueError('線上版每份文件上限 25 MB，請先壓縮或分割。')
                with st.spinner(f'分析 {file.name} ...'):
                    obj=analyze_upload(content,file.name,use_ocr=True)
                    digest=s.add_source(file.name,content)
                    if digest != obj.sha256:
                        raise ValueError('來源 SHA-256 與解析結果不一致')
                    s.save_analysis(obj)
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

sources=s.list_sources()
if not sources:
    if active == '商品覆核': st.info('尚未匯入文件，請先新增文件。')
    if active == '法規預審': st.info('尚無商品可查核。')
    if active == '產生文件': st.info('尚無商品可輸出。')
    if active == 'AI 輔助': st.info('尚未匯入文件，請先新增文件。')
    if active == '操作紀錄': st.info('目前沒有操作紀錄。')
    st.stop()

source_labels={f'{v["name"]} • {v["sha"][:10]} • {v["products"]} 筆':v['sha'] for v in sources}
with st.sidebar:
    selected_label = st.selectbox('目前文件',list(source_labels))
sha=source_labels[selected_label]
with st.sidebar:
    linked_labels = st.multiselect('關聯文件',
        list(source_labels), default=[selected_label],
        help='只勾選確定屬於同一產品與供應鏈的文件；相同 SKU 可能在不同廠商重複。')
linked_shas = {source_labels[x] for x in linked_labels} | {sha}
case_analyses = [s.get_analysis(x) for x in linked_shas]
base_analysis = s.get_analysis(sha)
analysis = s.apply_corrections(base_analysis)
products = analysis.products
selected_product = None
if products:
    with st.sidebar:
        # index 0 is stable for rerun; filenames have hash-based unique identity
        chosen_idx = st.selectbox('商品／料號',range(len(products)),
             format_func=lambda i:f'{products[i].sku} • {products[i].name[:22]} • p.{products[i].page}')
    selected_product=products[chosen_idx]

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
                st.dataframe(related,hide_index=True,use_container_width=True)
                st.caption('相同料號不代表同一企業或同一產品版本；請手動確認後再進行修正。')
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
            st.dataframe(rows,hide_index=True,use_container_width=True,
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

if active == '法規預審':
    st.subheader('法規適用性評估')
    if not selected_product:
        st.warning('目前無可選商品。')
    else:
        p=selected_product
        existing=s.get_context(sha,p)
        def choice(key,label,options):
            vals={'unknown':'尚未確認','yes':'是','no':'否'}
            current=existing.get(key,'unknown')
            return st.selectbox(label, options,
                index=options.index(current) if current in options else 0,
                format_func=lambda x:vals[x], key=f'ctx_{sha}_{p.sku}_{p.page}_{key}')
        with st.form('market_form'):
            c1,c2,c3=st.columns(3)
            with c1: target=choice('target','是否將商品提供至歐盟',['unknown','yes','no'])
            with c2: packaging=choice('is_packaging','是否為 PPWR 意義的包裝',['unknown','yes','no'])
            with c3: food_contact=choice('food_contact','是否接觸食品',['unknown','yes','no'])
            eu_state=st.text_input('目的會員國',value=existing.get('eu_state',''),placeholder='例如 Germany')
            mdate=st.text_input('預計進入歐盟市場日期',value=existing.get('market_date',''),placeholder='YYYY-MM-DD')
            actor=st.text_input('企業在交易中的角色',value=existing.get('actor',''),placeholder='例如：臺灣供應商／歐盟進口商')
            intended=st.text_area('客戶實際用途與填裝／銷售方式',value=existing.get('intended_use',''))
            saved=st.form_submit_button('保存情境並重新評估',type='primary')
        ctx=CaseContext(target=target,is_packaging=packaging,
                        food_contact=food_contact,eu_state=eu_state,
                        market_date=mdate,actor=actor,intended_use=intended)
        if saved:
            s.save_context(sha,p,asdict(ctx))
            st.success('已記錄到稽核軌跡。')
        findings=evaluate(p,ctx)
        t1,t2=st.columns([3,1])
        with t1: st.write(f'共 {len(findings)} 項，包含文件事實與條件式法規查核。')
        with t2: st.download_button('下載 JSON 查核紀錄',
                  json.dumps([x.asdict() for x in findings],ensure_ascii=False,indent=2).encode('utf-8'),
                  file_name=f'{p.sku}_legal_review.json',mime='application/json')
        for f in findings:
            with st.expander(f'{f.code}｜{f.subject}｜{f.status}', expanded=f.code in ['SCOPE','CLASSIFY']):
                st.write(f'**證據：** {f.evidence or "尚無"}')
                st.write(f'**判斷：** {f.conclusion}')
                st.write(f'**下一步：** {f.action}')
                st.caption(f'{f.law}｜{f.law_version}')
                st.link_button('查看官方法規原文',f.legal_url)
        st.markdown('### 官方法規全文檢索')
        
        current=idx.sources()
        st.write(f'已儲存官方文件：{len(current)} 份')
        with st.expander('新增官方法規 PDF'):
            pdf=st.file_uploader('歐盟官方 PDF 原文',type='pdf',key='law_pdf')
            url=st.text_input('EUR-Lex 官方 PDF 來源網址',
                              value='https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32025R0040')
            revision=st.text_input('法規版本／取得日期',value='OJ publication / verify current version')
            if st.button('建立法規全文索引',disabled=pdf is None):
                try: st.success('已建立索引：'+str(idx.import_pdf(pdf.getvalue(),pdf.name,url,revision)))
                except (ValueError,RuntimeError,CloudError) as exc: st.error(str(exc))
        if current:
            query=st.text_input('搜尋官方原文（英文條號／關鍵字）',value='Article 39 conformity')
            for hit in idx.search(query):
                st.write(f'**{hit["section"]}／p.{hit["page"]}** — {hit["revision"]}')
                st.caption(hit['quote'][:350])
                st.link_button('開啟法規原文',hit['url'])

if active == '產生文件':
    st.subheader('產生中英文文件')
    if not selected_product:
        st.warning('尚無可輸出商品。')
    else:
        p=selected_product
        st.caption('待確認的資料將以紅字顯示，請在提交前完成核對。')
        blockers=export_blockers(case_analyses,base_analysis.products[chosen_idx])
        if blockers:
            st.error('文件內容有待確認的差異，請先至商品覆核處理。')
            st.dataframe([asdict(x) for x in blockers],hide_index=True)
        else:
            # Corrected fields without direct supporting evidence must not appear verified in black.
            from copy import deepcopy
            report_product=deepcopy(p)
            for fld in FIELDS:
                if any(note.startswith(f'{fld}：') and '人工修正' in note for note in p.notes):
                    val=getattr(report_product,fld,'')
                    setattr(report_product,fld,f'[人工修正待佐證] {val}' if val else '[待確認]')
            try:
                zh,en=two_language_documents(report_product,analysis)
                st.download_button('下載繁體中文 Word',zh,file_name=f'{p.sku}_PPWR_zh-TW.docx',
                                   mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                st.download_button('Download English Word',en,file_name=f'{p.sku}_PPWR_EN.docx',
                                   mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
                st.download_button('下載中英雙語 ZIP',download_zip(zh,en,p.sku),
                                   file_name=f'{p.sku}_PPWR_documents.zip',mime='application/zip')
            except (ValueError,RuntimeError) as exc:
                st.error(f'無法產生文件：{exc}')

if active == 'AI 輔助':
    st.subheader('AI 輔助辨識')
    st.write('AI 可協助找出商品欄位及原文依據。建議內容需要人工確認。')
    st.caption('每日每個帳號最多分析 10 次。')
    server_api_key = setting('OPENAI_API_KEY')
    if server_api_key:
        st.success('AI 服務已由網站管理員設定。')
        api_key = server_api_key
    else:
        st.info('請輸入 OpenAI API 金鑰以啟用本次登入的 AI 輔助辨識。')
        api_key = st.text_input(
            'OpenAI API Key（僅保留於目前登入工作階段）',
            type='password', key='user_openai_api_key',
            placeholder='sk-...', help='金鑰只由伺服器使用，不寫入資料庫或 GitHub。'
        ).strip()
        st.caption('可至 OpenAI API Platform 建立金鑰。ChatGPT 訂閱與 API 用量分開計費；不需要將金鑰提供給其他人。')
        st.link_button('開啟 OpenAI API 金鑰管理', 'https://platform.openai.com/api-keys')
    if selected_product and analysis.filename.lower().endswith('.pdf'):
        page_text=analysis.pages.get(selected_product.page,'')
        st.caption(f'來源文件：{analysis.filename}，第 {selected_product.page} 頁')
        consent=st.checkbox('我同意將目前這一頁的文字傳送至 OpenAI 進行分析。')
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
                    raw=analyze_page(prompt,api_key,setting('OPENAI_MODEL') or 'gpt-4.1-mini')
                    proposals=verify_fields(_parse_model_json(raw),page_text,allowed)
                    st.session_state['ai_proposals']=proposals
                    st.session_state['ai_proposal_sha']=sha
                    st.session_state['ai_proposal_page']=selected_product.page
                    st.success('分析完成，請確認以下建議。')
            except (CloudError,LocalModelError,OSError,RuntimeError,KeyError,ValueError,TypeError) as exc:
                st.error(str(exc))
        if (st.session_state.get('ai_proposal_sha')==sha and
            st.session_state.get('ai_proposal_page')==selected_product.page):
            selected=st.session_state.get('ai_proposals',{}).get(selected_product.sku,{})
            if selected:
                st.json(selected)
                st.info('這些建議尚未修改原始資料。請到「商品覆核」核對並儲存。')
            else:
                st.info('目前沒有找到足夠原文依據的補充資料。')
        st.caption('只傳送目前頁面擷取的文字至 OpenAI，不會傳送整份原始 PDF。資料處理依 OpenAI API 服務條款與設定辦理。')
    else:
        st.info('請先選擇已匯入的 PDF 商品文件。')

if active == '操作紀錄':
    st.subheader('來源與稽核軌跡')
    st.dataframe(s.list_sources(),hide_index=True,use_container_width=True)
    st.caption('每位使用者只能查看自己的檔案及變更紀錄')
    st.download_button('下載原始文件',s.get_bytes(sha),file_name=analysis.filename,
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
    if acts: st.dataframe(acts,hide_index=True,use_container_width=True)
    else: st.info('這份文件尚無人工覆核／情境調整紀錄。')
    if st.button('檢查來源引句完整性'):
        issues=verify_evidence([base_analysis])
        if issues: st.dataframe([asdict(i) for i in issues],hide_index=True)
        else: st.success('檔案引用、原文引句存在性檢查通過（不代表多欄商品配對準確）。')
