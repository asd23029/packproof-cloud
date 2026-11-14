"""Session-only guest workspace; never grants access to another user's cloud data."""
from __future__ import annotations
import json
import streamlit as st
from packproof.offline_engine import analyze_upload, DocumentReadError
from packproof.engineering_quality import validate_upload
from packproof.legal import CaseContext, evaluate
from packproof.markets import MARKETS, evaluate_market

def render_guest():
    st.title("PackProof｜訪客體驗")
    st.info("訪客無須註冊，檔案不會儲存至正式帳號資料庫。分析結果只保留在本次操作階段，請勿上傳機密資料。")
    if st.button("返回登入／建立帳號"):
        st.session_state.pop("guest_mode", None)
        st.session_state.pop("guest_analyses", None)
        st.rerun()
    uploads = st.file_uploader(
        "選擇文件（可一次上傳多份）",
        type=["pdf","docx","xlsx","csv","txt","png","jpg","jpeg"],
        accept_multiple_files=True, key="guest_files")
    enable_ocr = st.checkbox("對掃描 PDF／圖片啟用 OCR（依頁數可能需要較長時間）", value=False, key="guest_ocr")
    if st.button("開始辨識", type="primary", disabled=not uploads):
        results=[]
        for uploaded in uploads or []:
            try:
                content=uploaded.getvalue()
                validate_upload(uploaded.name,content)
                progress=st.progress(0,text=f"{uploaded.name}：準備分析")
                def report(page,total):
                    progress.progress(min(page/max(total,1),1.0),text=f"{uploaded.name}：已處理 {page}/{total} 頁")
                try:
                    results.append(analyze_upload(content,uploaded.name,use_ocr=enable_ocr,progress=report))
                finally:
                    progress.empty()
                st.success(f"{uploaded.name} 辨識完成")
            except (ValueError,DocumentReadError,OSError) as exc:
                st.error(f"{uploaded.name}：{exc}")
        st.session_state["guest_analyses"]=results
    analyses=st.session_state.get("guest_analyses",[])
    if not analyses:
        return
    file_index=st.selectbox("查看已辨識文件",range(len(analyses)),format_func=lambda i:analyses[i].filename,key="guest_analysis_choice")
    analysis=analyses[file_index]
    st.subheader("辨識結果")
    st.write(f"文件：{analysis.filename}｜頁數：{analysis.page_count}｜商品數：{len(analysis.products)}")
    for warning in analysis.warnings:
        st.warning(warning)
    if not analysis.products:
        st.info("未辨識出商品，請嘗試具有明確商品編號的文件。")
        return
    rows=[{"SKU":p.sku,"名稱":p.name,"材質":p.material,"尺寸":p.dimensions,"頁碼":p.page,"信心":p.confidence} for p in analysis.products]
    st.dataframe(rows,hide_index=True,width="stretch")
    st.download_button("下載辨識結果 JSON",json.dumps([p.to_dict() for p in analysis.products],ensure_ascii=False,indent=2).encode("utf-8"),file_name="packproof_guest_products.json",mime="application/json")
    index=st.selectbox("選擇商品",range(len(analysis.products)),format_func=lambda i:f"{analysis.products[i].sku}｜{analysis.products[i].name}")
    product=analysis.products[index]
    st.subheader("法規預審")
    market=st.selectbox("出口市場",list(MARKETS),format_func=lambda k:MARKETS[k])
    if market=="EU":
        target=st.selectbox("是否供應歐盟",["unknown","yes","no"],format_func=lambda v:{"unknown":"尚未確認","yes":"是","no":"否"}[v])
        packaging=st.selectbox("是否為包裝",["unknown","yes","no"],format_func=lambda v:{"unknown":"尚未確認","yes":"是","no":"否"}[v])
        food_contact=st.selectbox("是否接觸食品",["unknown","yes","no"],format_func=lambda v:{"unknown":"尚未確認","yes":"是","no":"否"}[v])
        ctx=CaseContext(target=target,is_packaging=packaging,food_contact=food_contact)
        findings=evaluate(product,ctx)
    else:
        findings=evaluate_market(product,market,{"market":market})
    st.dataframe([f.asdict() for f in findings],hide_index=True,width="stretch")
    st.download_button("下載法規預審 JSON",json.dumps([f.asdict() for f in findings],ensure_ascii=False,indent=2).encode("utf-8"),file_name="packproof_guest_review.json",mime="application/json")
    st.caption("預審結果供初步覆核；未確認欄位不可視為已合規。正式案件保存及完整文件工作台請登入。")
