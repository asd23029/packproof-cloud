"""Three-step, evidence-first PPWR declaration export in the existing Streamlit app."""
from __future__ import annotations

from hashlib import sha256
import json
import streamlit as st

from .declaration_studio import LANGUAGES, OFFICIAL_PPWR, inspect_case, multilingual_package
from .case_workflow import normalize_workspace
from .file_safety import safe_download_stem


STEPS = ("① 確認產品與製造商", "② 核對資料與證據", "③ 選語言並產出")


def render_declaration_studio(store, sha: str, product, analysis) -> None:
    st.markdown("### 三步驟產出多語言 EU DoC")
    st.caption("同一筆 SKU 資料產出多語文件，對應來源證據與案件版本。")
    if product is None:
        st.info("請先匯入文件並選擇商品。")
        return

    ctx = store.get_context(sha, product) or {}
    market = ctx.get("market", "EU")
    if market != "EU":
        st.info("目前商品選擇的目的市場為非歐盟。可在法規預審更改，或使用下方各國文件輸出。")
        return

    prefix = "user_docgo_" + sha[:16] + "_" + safe_download_stem(product.sku)
    step_key = prefix + "_step"
    step = st.radio("文件建立進度", STEPS, horizontal=True, key=step_key)
    workspace = normalize_workspace(ctx.get("workflow"))

    if step == STEPS[0]:
        st.write("**選定商品**：" + str(product.sku) + "｜" + str(product.name))
        st.caption("來源：" + str(analysis.filename) + "｜SHA-256：" + str(analysis.sha256))
        with st.form(prefix + "_maker_form"):
            doc_ref = st.text_input("EU DoC 聲明編號", value=str(ctx.get("declaration_reference") or ""),
                                    help="保留與企業文件版本一致的識別編號；空白時標記待編配。")
            package_ref = st.text_input(
                "包裝唯一識別碼／版本", value=str(ctx.get("packaging_identifier") or ""),
                help="填寫製造商用以追溯包裝類型的正式識別碼；可與供應商 SKU 不同。"
            )
            maker = st.text_input("法定製造商名稱", value=workspace["manufacturer"])
            address = st.text_area("製造商完整地址（含國家）",
                                   value=workspace["manufacturer_address"], height=85)
            member_state = st.text_input("預定歐盟會員國",
                                         value=str(ctx.get("eu_state") or ""))
            market_date = st.text_input("預定供應歐盟市場日期 YYYY-MM-DD",
                                        value=str(ctx.get("market_date") or ""))
            actor = st.text_input("供應鏈角色", value=str(ctx.get("actor") or ""))
            submitted = st.form_submit_button("儲存並檢查證據", type="primary")
        if submitted:
            from datetime import date
            try:
                if market_date.strip():
                    date.fromisoformat(market_date.strip())
                ws = dict(ctx.get("workflow") or {})
                ws["manufacturer"] = maker.strip()[:250]
                ws["manufacturer_address"] = address.strip()[:250]
                ctx = dict(ctx)
                ctx["workflow"] = ws
                ctx["eu_state"] = member_state.strip()[:250]
                ctx["market_date"] = market_date.strip()[:10]
                ctx["actor"] = actor.strip()[:250]
                ctx["declaration_reference"] = doc_ref.strip()[:120]
                ctx["packaging_identifier"] = package_ref.strip()[:120]
                ctx["market"] = "EU"
                store.save_context(sha, product, ctx)
                st.session_state[step_key] = STEPS[1]
                st.rerun()
            except (ValueError, RuntimeError, OSError) as exc:
                st.error("資料儲存失敗：" + str(exc))
        return

    known_shas = {row["sha"] for row in store.list_sources()}
    review = inspect_case(product, analysis, ctx, known_shas)
    if step == STEPS[1]:
        st.write("**本次資料核對**｜SKU：" + str(product.sku))
        st.dataframe(review["checks"], hide_index=True, width="stretch")
        if review["pending"]:
            st.write("**優先補齊**：" + "、".join(review["pending"][:6]))
            st.caption("上表呈現資料整理進度。缺漏欄位將在文件中標記待確認。")
        if review["linked_evidence"]:
            st.write("**已登錄人工核對的文件證據**")
            st.dataframe([{"文件": r["document"], "報告編號": r["report_id"],
                           "來源 SHA-256": r["source_sha"][:16] + "…"}
                          for r in review["linked_evidence"]], hide_index=True,
                         width="stretch")
        st.link_button("查閱 PPWR Annex VIII 官方條文", OFFICIAL_PPWR)
        col1, col2 = st.columns(2)
        with col1:
            if st.button("返回修改製造商資料", width="stretch", key=prefix + "_back"):
                st.session_state[step_key] = STEPS[0]
                st.rerun()
        with col2:
            if st.button("確認核對結果，選擇文件語言", type="primary",
                         width="stretch", key=prefix + "_next"):
                st.session_state[step_key] = STEPS[2]
                st.rerun()
        return

    languages = st.multiselect(
        "文件語言", options=list(LANGUAGES),
        default=["zh", "en"], format_func=lambda lang: LANGUAGES[lang],
        key=prefix + "_langs",
        help="四個語言版本引用同一份 SKU 資料及文件證據；原始產品名稱與規格保留來源文字。"
    )
    st.write("**文件格式**：PPWR Annex VIII，未簽署 DoC（Word）")
    st.write("**文件追溯**：每份文件保留案件指紋，ZIP 附上來源證據與資料狀態 JSON。")
    if review["pending"]:
        st.caption("尚有 " + str(len(review["pending"])) + " 項待補／待覆核，於各語言文件保留相同的案件狀態。")
    selection = sha256(
        json.dumps([sha, str(product.sku), ctx, languages], ensure_ascii=False,
                   sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    cache_key = prefix + "_export"
    if st.button("產生多語言聲明文件", type="primary",
                 disabled=not bool(languages), width="stretch",
                 key=prefix + "_generate"):
        try:
            archive, manifest = multilingual_package(
                product, analysis, ctx, languages, known_shas
            )
            st.session_state[cache_key] = (selection, archive)
            st.success("已產生 " + str(len(languages)) + " 份多語言 Annex VIII 文件。")
        except (ValueError, RuntimeError, OSError) as exc:
            st.error("文件產出失敗：" + str(exc))
    cached = st.session_state.get(cache_key)
    if cached and cached[0] == selection:
        st.download_button(
            "下載多語言 EU DoC 與來源證據 ZIP",
            cached[1],
            file_name=safe_download_stem(product.sku) + "_PPWR_Multilingual_DoC.zip",
            mime="application/zip", type="primary", width="stretch",
            key=prefix + "_download",
        )
