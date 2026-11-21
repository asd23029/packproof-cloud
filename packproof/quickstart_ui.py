"""Beginner-first PackProof interface: one clear action per screen.

The full workbench stays available through the mode switch. This flow stores
the same sources, product analyses and case contexts as the full workbench.
"""
from __future__ import annotations

from datetime import date
import re
import streamlit as st

from .declaration_studio import LANGUAGES, inspect_case, multilingual_package
from .ppwr_official_models import language_check
from .file_safety import safe_download_stem


STAGES = ("welcome", "upload", "product", "details", "export")
PACKAGING_OPTIONS = {
    "尚未確認": "unknown",
    "銷售包裝": "sales",
    "組合包裝": "grouped",
    "運輸包裝": "transport",
    "服務包裝": "service",
}
FOOD_OPTIONS = {"不確定": "unknown", "會接觸食品": "yes", "不接觸食品": "no"}
ACTOR_OPTIONS = ["包材製造商", "出口商／供應商", "品牌商", "進口商", "其他"]
SUPPORTED_UPLOADS = ["pdf", "docx", "xlsx", "csv", "txt", "png", "jpg", "jpeg"]


def valid_date(raw: str) -> bool:
    """Allow an unknown date, never accept impossible or malformed values."""
    if not raw:
        return True
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return False
    try:
        date.fromisoformat(raw)
        return True
    except ValueError:
        return False


def _set_stage(value: str) -> None:
    if value not in STAGES:
        raise ValueError("未知的操作階段")
    st.session_state["simple_stage"] = value


def _progress(index: int) -> None:
    st.caption(f"建立歐盟聲明  ·  第 {index} / 3 步")
    st.progress({1: 0.28, 2: 0.62, 3: 1.0}[index])


def _back_navigation(stage: str) -> None:
    """Offer navigation as a menu rather than another competing button."""
    targets = {
        "upload": [("目前頁面", "upload"), ("回到首頁", "welcome")],
        "product": [("目前頁面", "product"), ("更換上傳文件", "upload")],
        "details": [("目前頁面", "details"), ("選擇其他商品", "product"),
                    ("重新匯入文件", "upload")],
        "export": [("目前頁面", "export"), ("修改商品與製造商", "details"),
                   ("選擇其他商品", "product"), ("重新匯入文件", "upload")],
    }
    if stage not in targets:
        return
    options = dict(targets[stage])
    widget_key = "simple_back_" + stage

    def change_stage():
        selected = st.session_state.get(widget_key, "目前頁面")
        destination = options.get(selected, stage)
        if destination != stage:
            _set_stage(destination)
        # Clear the last choice so returning to this step remains possible.
        st.session_state[widget_key] = "目前頁面"

    with st.sidebar:
        st.selectbox(
            "返回修改", list(options), key=widget_key, on_change=change_stage,
            help="要修改先前資料，從這裡返回；目前頁面只有一個主要操作。"
        )


def _load_product(store):
    sha = st.session_state.get("simple_sha")
    sku = st.session_state.get("simple_sku")
    page = st.session_state.get("simple_product_page")
    if not sha or not sku:
        return None
    if sha not in {s["sha"] for s in store.list_sources()}:
        return None
    analysis = store.apply_corrections(store.get_analysis(sha))
    product = next((p for p in analysis.products
                    if p.sku == sku and p.page == page), None)
    return (sha, analysis, product) if product is not None else None


def render_quickstart(store, analyze_upload, validate_upload, ocr_ready) -> None:
    stage = st.session_state.get("simple_stage", "welcome")
    if stage not in STAGES:
        stage = "welcome"
        _set_stage(stage)
    st.markdown("""<style>
    [data-testid="stMainBlockContainer"]{max-width:780px!important;padding-top:3.8rem!important}
    [data-testid="stMetric"]{border:0!important;background:#f5f5f7!important}
    </style>""", unsafe_allow_html=True)
    _back_navigation(stage)

    if stage == "welcome":
        st.caption("PACKPROOF  /  SIMPLE")
        st.title("讓包裝文件，清楚完成。")
        st.write("匯入文件、確認商品、選好語言，即可取得具來源紀錄的歐盟聲明草稿。")
        st.markdown("#### 三個步驟")
        st.write("**01　選擇文件與商品**")
        st.caption("上傳供應商型錄或規格書，選定要處理的 SKU。")
        st.write("**02　確認關鍵資料**")
        st.caption("填寫製造商與出口資訊，系統會整理待補證據。")
        st.write("**03　下載多語言文件**")
        st.caption("繁體中文、英文、德文、法文，共用同一份來源資料。")
        current = store.list_sources()
        if current:
            st.caption(f"目前已有 {len(current)} 份文件，可直接沿用。")
        if st.button("開始建立文件", type="primary", width="stretch",
                     key="simple_begin"):
            _set_stage("upload" if not current else "product")
            st.rerun()
        return

    if stage == "upload":
        _progress(1)
        st.title("先匯入一份文件。")
        st.write("支援 PDF、Word、Excel、CSV 與圖片。")
        uploaded = st.file_uploader(
            "選擇供應商文件", type=SUPPORTED_UPLOADS, key="simple_upload",
            help="建議先使用有 SKU、材料與商品描述的規格書。"
        )
        with st.expander("掃描檔辨識設定"):
            use_ocr = st.checkbox("啟用 OCR 讀取掃描圖片",
                                  value=False, key="simple_use_ocr")
            if not ocr_ready():
                st.caption("掃描 PDF 的 OCR 元件尚未準備完成；一般可選取文字的 PDF 可直接分析。")
        if st.button("辨識文件", type="primary", width="stretch",
                     disabled=uploaded is None, key="simple_process"):
            try:
                data = uploaded.getvalue()
                validate_upload(uploaded.name, data)
                with st.spinner("正在擷取商品資料…"):
                    obj = analyze_upload(data, uploaded.name,
                                         use_ocr=bool(use_ocr or uploaded.name.lower().endswith(
                                             (".png", ".jpg", ".jpeg"))))
                    digest = store.add_source(uploaded.name, data)
                    if digest != obj.sha256:
                        raise ValueError("來源檔案與解析結果的指紋不同，請重新匯入。")
                    store.save_analysis(obj)
                st.session_state["simple_sha"] = digest
                _set_stage("product")
                st.rerun()
            except Exception as exc:
                # The UI never reports a completed import after an error.
                st.error("文件分析失敗：" + str(exc))
        return

    if stage == "product":
        _progress(1)
        st.title("這次要處理哪個商品？")
        sources = store.list_sources()
        if not sources:
            _set_stage("upload")
            st.rerun()
        sha = st.selectbox(
            "來源文件", options=[s["sha"] for s in sources],
            format_func=lambda x: next((s["name"] for s in sources if s["sha"] == x), x),
            index=next((i for i, item in enumerate(sources)
                        if item["sha"] == st.session_state.get("simple_sha")), 0),
            key="simple_selected_source",
        )
        try:
            analysis = store.apply_corrections(store.get_analysis(sha))
        except (KeyError, ValueError, RuntimeError) as exc:
            st.error("讀取商品資料失敗：" + str(exc))
            return
        if not analysis.products:
            st.warning("目前文件尚未辨識出商品料號，請切換「完整工作台」補登商品。")
            return
        choices = list(range(len(analysis.products)))
        selected = st.selectbox(
            "商品／SKU", choices,
            format_func=lambda i: f"{analysis.products[i].sku}　{analysis.products[i].name}",
            key="simple_selected_product",
        )
        product = analysis.products[selected]
        with st.container(border=True):
            st.write("**" + str(product.name) + "**")
            st.caption(f"SKU：{product.sku}　｜　材質：{product.material or '待確認'}")
            st.caption(f"來源：{analysis.filename}　｜　第 {product.page} 頁")
        if st.button("確認這個商品", type="primary", width="stretch",
                     key="simple_pick"):
            st.session_state["simple_sha"] = sha
            st.session_state["simple_sku"] = product.sku
            st.session_state["simple_product_page"] = product.page
            _set_stage("details")
            st.rerun()
        return

    loaded = _load_product(store)
    if loaded is None:
        st.warning("原始商品資料已更新，請重新選擇商品。")
        if st.button("重新選擇商品", type="primary", width="stretch",
                     key="simple_reselect"):
            _set_stage("product")
            st.rerun()
        return

    sha, analysis, product = loaded
    ctx = store.get_context(sha, product) or {}
    workflow = dict(ctx.get("workflow") or {})

    if stage == "details":
        _progress(2)
        st.title("確認這個商品的資料。")
        st.caption(f"{product.sku}　·　{product.name}　·　目的市場：歐盟")
        st.write("請確認製造商與文件識別資訊。不清楚的資料可留空，下載文件會顯示待確認狀態。")
        with st.form("simple_details_form"):
            maker = st.text_input("製造商名稱",
                                  value=workflow.get("manufacturer", ""))
            address = st.text_input("製造商完整地址",
                                    value=workflow.get("manufacturer_address", ""))
            identifier = st.text_input(
                "包裝識別碼／版本",
                value=str(ctx.get("packaging_identifier") or ""),
                help="製造商用來識別這款包裝的正式編碼，可與供應商 SKU 不同。")
            declaration = st.text_input(
                "聲明編號", value=str(ctx.get("declaration_reference") or ""),
                help="企業管理 EU DoC 的文件編號。")
            country = st.text_input("歐盟目的國",
                                    value=str(ctx.get("eu_state") or ""),
                                    placeholder="例如 Germany")
            market_date = st.text_input(
                "預計提供歐盟市場的日期",
                value=str(ctx.get("market_date") or ""),
                placeholder="YYYY-MM-DD")
            actor_value = str(ctx.get("actor") or "")
            actor = st.selectbox(
                "供應鏈角色",
                ["尚未確認"] + ACTOR_OPTIONS,
                index=(["尚未確認"] + ACTOR_OPTIONS).index(actor_value)
                if actor_value in ACTOR_OPTIONS else 0,
            )
            level_options = list(PACKAGING_OPTIONS)
            level_existing = str(ctx.get("packaging_level") or "unknown")
            level = st.selectbox(
                "包裝種類", level_options,
                index=next((i for i, label in enumerate(level_options)
                            if PACKAGING_OPTIONS[label] == level_existing), 0),
            )
            fcm_options = list(FOOD_OPTIONS)
            food = st.selectbox(
                "是否接觸食品", fcm_options,
                index=next((i for i, label in enumerate(fcm_options)
                            if FOOD_OPTIONS[label] == str(ctx.get("food_contact") or "unknown")), 0),
            )
            intended = st.text_input(
                "產品用途", value=str(ctx.get("intended_use") or product.intended_use or ""))
            submitted = st.form_submit_button("儲存並查看結果", type="primary",
                                              width="stretch")
        if submitted:
            if not valid_date(market_date.strip()):
                st.error("日期請使用 YYYY-MM-DD，例如 2027-05-20。")
                return
            try:
                new_ctx = dict(ctx)
                new_workflow = dict(workflow)
                new_workflow["manufacturer"] = maker.strip()[:250]
                new_workflow["manufacturer_address"] = address.strip()[:250]
                new_ctx["workflow"] = new_workflow
                new_ctx["market"] = "EU"
                new_ctx["target"] = "yes"
                new_ctx["is_packaging"] = "yes" if level != "尚未確認" else "unknown"
                new_ctx["packaging_level"] = PACKAGING_OPTIONS[level]
                new_ctx["food_contact"] = FOOD_OPTIONS[food]
                new_ctx["packaging_identifier"] = identifier.strip()[:120]
                new_ctx["declaration_reference"] = declaration.strip()[:120]
                new_ctx["eu_state"] = country.strip()[:250]
                new_ctx["market_date"] = market_date.strip()
                new_ctx["actor"] = "" if actor == "尚未確認" else actor
                new_ctx["intended_use"] = intended.strip()[:500]
                store.save_context(sha, product, new_ctx)
                _set_stage("export")
                st.rerun()
            except (ValueError, RuntimeError, OSError) as exc:
                st.error("儲存資料失敗：" + str(exc))
        return

    _progress(3)
    st.title("文件已準備好。")
    st.caption(f"{product.sku}　·　{product.name}")
    known_shas = {item["sha"] for item in store.list_sources()}
    review = inspect_case(product, analysis, ctx, known_shas)
    if review["pending"]:
        st.info(f"目前有 {len(review['pending'])} 項資料待補／待覆核，文件內會標示。")
    else:
        st.success("已整理所有基本資料欄位。")
    with st.expander("查看來源證據與待確認項目"):
        st.dataframe(review["checks"], hide_index=True, width="stretch")
        st.write("**法規條款證據對照**")
        st.dataframe([{"法規": row["article"], "主題": row["topic"],
                       "狀態": row["evidence_status"]} for row in review["article_matrix"]],
                     hide_index=True, width="stretch")
        if review["linked_evidence"]:
            st.caption(f"已核對證據來源：{len(review['linked_evidence'])} 筆")
    selected_languages = st.multiselect(
        "下載語言", options=list(LANGUAGES),
        default=["zh", "en"],
        format_func=lambda value: LANGUAGES[value],
        key="simple_langs",
    )
    if selected_languages:
        st.caption(language_check(ctx.get("eu_state", ""), selected_languages)["state"])
    st.caption("產出 PPWR Annex VIII 未簽署聲明（Word）及案件證據紀錄（JSON），"
               "共用同一份產品資料。")
    if selected_languages:
        try:
            with st.spinner("正在整理多語言文件…"):
                data, _manifest = multilingual_package(
                    product, analysis, ctx, selected_languages, known_shas
                )
            st.download_button(
                "下載多語言聲明 ZIP", data, type="primary", width="stretch",
                mime="application/zip",
                file_name=safe_download_stem(product.sku) + "_PPWR_Multilingual_DoC.zip",
                key="simple_download",
            )
        except (ValueError, RuntimeError, OSError) as exc:
            st.error("文件整理失敗：" + str(exc))
    else:
        st.button("請先選擇語言", disabled=True, width="stretch",
                  key="simple_no_langs")
