"""Session-only guest workspace. Never touches Supabase or other users' data."""
from __future__ import annotations
import json
import pymupdf
import streamlit as st
from packproof.offline_engine import analyze_upload, DocumentReadError
from packproof.engineering_quality import validate_upload
from packproof.legal import CaseContext, evaluate
from packproof.markets import MARKETS, evaluate_market

def render_guest():
    st.title("PackProof｜訪客體驗")
    st.info("訪客模式：無須註冊，資料不寫入 Supabase。這是快速文字辨識，掃描頁及圖片 OCR 暫不開放，以避免免費服務長時間卡住。工作階段結束資料會遺失；請勿上傳機密文件。")
    if st.button("返回登入／建立帳號"):
        st.session_state.pop("guest_mode", None)
        st.session_state.pop("guest_analysis", None)
        st.rerun()
    file = st.file_uploader("上傳文件進行快速辨識（最大 8 MB；PDF 最多 12 頁）", type=["pdf","docx","xlsx","csv","txt"], key="guest_file")
    if st.button("開始辨識", type="primary", disabled=file is None):
        try:
            content=file.getvalue()
            if len(content)>8*1024*1024:
                raise ValueError("訪客模式每份檔案不可超過 8 MB")
            if file.name.lower().endswith(".pdf"):
                with pymupdf.open(stream=content, filetype="pdf") as doc:
                    if len(doc)>12:
                        raise ValueError("訪客模式 PDF 最多辨識 12 頁；請先拆分文件")
            validate_upload(file.name,content)
            with st.spinner("正在分析文件…"):
                st.session_state["guest_analysis"]=analyze_upload(content,file.name,use_ocr=False)
            st.success("文件辨識完成")
        except (ValueError,DocumentReadError,OSError) as exc:
            st.error(str(exc))
    analysis=st.session_state.get("guest_analysis")
    if analysis is None:
        return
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
