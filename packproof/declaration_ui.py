"""Three-step, evidence-first PPWR declaration export in the existing Streamlit app."""
from __future__ import annotations

from hashlib import sha256
import json
import streamlit as st

from .declaration_studio import LANGUAGES, OFFICIAL_PPWR, inspect_case, multilingual_package
from .ppwr_official_models import language_check
from .case_workflow import normalize_workspace
from .file_safety import safe_download_stem
from .review_gate import case_fingerprint, confirm_case, review_status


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
    pending_step_key = prefix + "_pending_step"
    pending_step = st.session_state.pop(pending_step_key, None)
    if pending_step in STEPS:
        # Apply navigation before the radio widget is instantiated in this run.
        st.session_state[step_key] = pending_step
    step = st.radio("文件建立進度", STEPS, horizontal=True, key=step_key)
    workspace = normalize_workspace(ctx.get("workflow"))
    source_shas = {row["sha"] for row in store.list_sources()}
    recorded_evidence = inspect_case(product, analysis, ctx, source_shas)["linked_evidence"]
    evidence_options = {"": "先選擇已核對的來源文件"}
    for record in recorded_evidence:
        evidence_options.setdefault(
            record["source_sha"], record["document"] + "｜" + record["source_sha"][:12]
        )
    def _existing_reference(key):
        rows = ctx.get(key) or []
        return rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}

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
            with st.expander("進階：法規、標準與責任主體資料"):
                st.caption("先在證據工作台登錄來源、適用 SKU、核對人及 SHA-256，再選擇其對應的法規與標準。")
                rep = ctx.get("authorised_representative") or {}
                rep = rep if isinstance(rep, dict) else {}
                representative_name = st.text_input("授權代表名稱（如適用）",
                                                     value=str(rep.get("name") or ""))
                representative_address = st.text_input("授權代表地址（如適用）",
                                                        value=str(rep.get("address") or ""))
                current_standard = _existing_reference("applied_standards")
                std_ref = st.text_input("實際採用的標準／技術規格",
                                        value=str(current_standard.get("reference") or ""))
                std_sha = st.selectbox(
                    "標準佐證文件", list(evidence_options),
                    index=list(evidence_options).index(current_standard.get("evidence_sha"))
                    if current_standard.get("evidence_sha") in evidence_options else 0,
                    format_func=lambda value: evidence_options[value])
                std_reviewer = st.text_input(
                    "標準核對人", value=str(current_standard.get("reviewer") or ""))
                current_act = _existing_reference("other_union_acts")
                act_ref = st.text_input("其他適用歐盟法規（選填）",
                                        value=str(current_act.get("reference") or ""))
                act_pub = st.text_input("法規官方公報引用／發布資訊",
                                        value=str(current_act.get("publication_reference") or ""))
                act_sha = st.selectbox(
                    "其他法規佐證文件", list(evidence_options),
                    index=list(evidence_options).index(current_act.get("evidence_sha"))
                    if current_act.get("evidence_sha") in evidence_options else 0,
                    format_func=lambda value: evidence_options[value])
                act_reviewer = st.text_input("其他法規核對人",
                                             value=str(current_act.get("reviewer") or ""))
                body_data = ctx.get("notified_body") or {}
                body_data = body_data if isinstance(body_data, dict) else {}
                notified_choices = ["尚未核對", "經覆核不適用", "已取得公告機構證書"]
                notified_codes = {"尚未核對": "pending", "經覆核不適用": "not_applicable",
                                  "已取得公告機構證書": "certificate"}
                selected_notified = st.selectbox(
                    "公告機構／證書",
                    notified_choices,
                    index=next((i for i, label in enumerate(notified_choices)
                                if notified_codes[label] == body_data.get("decision")), 0))
                if selected_notified == "經覆核不適用":
                    notified_reason = st.text_input("不適用的依據",
                        value=str(body_data.get("reason") or ""))
                    notified_reviewer = st.text_input("公告機構適用性核對人",
                        value=str(body_data.get("reviewer") or ""))
                elif selected_notified == "已取得公告機構證書":
                    st.caption("公告機構與證書資料請在證據工作台登錄；以下資料僅於證據完整時帶入。")
                    notified_name = st.text_input("公告機構名稱",
                        value=str(body_data.get("name") or ""))
                    notified_address = st.text_input("公告機構地址",
                        value=str(body_data.get("address") or ""))
                    notified_number = st.text_input("公告機構編號",
                        value=str(body_data.get("number") or ""))
                    notified_intervention = st.text_input("執行工作",
                        value=str(body_data.get("intervention") or ""))
                    notified_certificate = st.text_input("證書編號",
                        value=str(body_data.get("certificate") or ""))
                    notified_cert_date = st.text_input("證書簽發日期 YYYY-MM-DD",
                        value=str(body_data.get("certificate_date") or ""))
                    notified_cert_sha = st.selectbox(
                        "公告機構證書來源文件", list(evidence_options),
                        index=list(evidence_options).index(body_data.get("evidence_sha"))
                        if body_data.get("evidence_sha") in evidence_options else 0,
                        format_func=lambda value: evidence_options[value])
                    notified_reviewer = st.text_input("公告機構資料核對人",
                        value=str(body_data.get("reviewer") or ""))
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
                ctx["authorised_representative"] = {
                    "name": representative_name.strip()[:250],
                    "address": representative_address.strip()[:250]
                }
                ctx["applied_standards"] = [{
                    "reference": std_ref.strip()[:250], "evidence_sha": std_sha,
                    "reviewer": std_reviewer.strip()[:120], "status": "已人工核對"
                }] if std_ref.strip() else []
                ctx["other_union_acts"] = [{
                    "reference": act_ref.strip()[:250],
                    "publication_reference": act_pub.strip()[:250],
                    "evidence_sha": act_sha, "reviewer": act_reviewer.strip()[:120],
                    "status": "已人工核對"
                }] if act_ref.strip() else []
                if selected_notified == "經覆核不適用":
                    ctx["notified_body"] = {
                        "decision": "not_applicable", "reviewer": notified_reviewer.strip()[:120],
                        "reason": notified_reason.strip()[:250]
                    }
                elif selected_notified == "已取得公告機構證書":
                    ctx["notified_body"] = {
                        "decision": "certificate", "name": notified_name.strip()[:250],
                        "address": notified_address.strip()[:250],
                        "number": notified_number.strip()[:120],
                        "intervention": notified_intervention.strip()[:250],
                        "certificate": notified_certificate.strip()[:250],
                        "certificate_date": notified_cert_date.strip()[:20],
                        "evidence_sha": notified_cert_sha,
                        "reviewer": notified_reviewer.strip()[:120]
                    }
                else:
                    ctx["notified_body"] = {"decision": "pending"}
                store.save_context(sha, product, ctx)
                st.session_state[pending_step_key] = STEPS[1]
                st.rerun()
            except (ValueError, RuntimeError, OSError) as exc:
                st.error("資料儲存失敗：" + str(exc))
        return

    known_shas = {row["sha"] for row in store.list_sources()}
    review = inspect_case(product, analysis, ctx, known_shas)
    if step == STEPS[1]:
        st.write("**本次資料核對**｜SKU：" + str(product.sku))
        st.dataframe(review["checks"], hide_index=True, width="stretch")
        with st.expander("Articles 5–12｜逐條證據對照"):
            st.dataframe([{"法規": x["article"], "項目": x["topic"],
                           "適用時程": x["applicability"],
                           "證據狀態": x["evidence_status"]}
                          for x in review["article_matrix"]], hide_index=True,
                         width="stretch")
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
        review_state = review_status(product, analysis, ctx)
        if review_state["valid"]:
            st.success("資料覆核有效｜" + review_state["reviewer"] +
                       "｜" + review_state["confirmed_at"])
        else:
            st.warning(review_state["message"])
        with st.form(prefix + "_evidence_signoff"):
            reviewer_name = st.text_input("覆核人員名稱／代碼（必填）")
            checked_sources = st.checkbox(
                "我已核對選定 SKU、原始文件、BOM、證據來源及尚待補件項目")
            checked_date = st.checkbox(
                "我已核對出口目的國、供貨日期與適用法規時點；未核實資料仍保留待確認")
            st.caption("此確認只記錄人工資料核對，不代表產品已通過歐盟法規符合性評估。")
            review_submitted = st.form_submit_button("儲存本版本人工覆核")
        if review_submitted:
            try:
                confirmation = confirm_case(product, analysis, ctx, reviewer_name,
                                            checked_sources, checked_date)
                saved = {**ctx, "human_review": confirmation}
                store.save_context(sha, product, saved)
                store._activity(sha, product.sku, "HUMAN_EVIDENCE_REVIEW", {
                    "fingerprint": confirmation["fingerprint"],
                    "reviewer": confirmation["reviewer"]})
                st.success("人工覆核已儲存。")
                st.rerun()
            except (ValueError, RuntimeError, OSError) as exc:
                st.error(str(exc))
        col1, col2 = st.columns(2)
        with col1:
            if st.button("返回修改製造商資料", width="stretch", key=prefix + "_back"):
                st.session_state[pending_step_key] = STEPS[0]
                st.rerun()
        with col2:
            if st.button("確認核對結果，選擇文件語言", type="primary",
                         disabled=not review_state["valid"],
                         width="stretch", key=prefix + "_next"):
                st.session_state[pending_step_key] = STEPS[2]
                st.rerun()
        return

    current_review = review_status(product, analysis, ctx)
    if not current_review["valid"]:
        st.warning(current_review["message"] + "。請返回第②步完成資料核對。")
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
    if languages:
        st.caption(language_check(ctx.get("eu_state", ""), languages)["state"])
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
