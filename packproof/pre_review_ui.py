"""Beginner-friendly pre-review. Legal findings and data stay fully traceable.

Never guess missing classifications, automatically claim compliance, or discard
saved advanced case/workflow fields. Users opt in to detailed legal evidence.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import date
import json

import streamlit as st

from .cloud_backend import CloudError
from .case_workspace_ui import render_workspace
from .file_safety import safe_download_stem
from .legal import CaseContext, evaluate
from .markets import MARKETS, OFFICIAL_LAWS, evaluate_market
from .ppwr_review import LEVELS

BOOL_OPTIONS = ("unknown", "yes", "no")
BOOL_NAMES = {"unknown": "不確定", "yes": "是", "no": "否"}
SCOPE_NAMES = {"unknown": "還不確定", "yes": "會", "no": "不會"}


def valid_market_date(value: str) -> bool:
    """Optional means unknown, but a supplied date must be a real ISO date."""
    if not value.strip():
        return True
    try:
        date.fromisoformat(value.strip())
        return True
    except ValueError:
        return False


def brief_findings(findings, limit: int = 5) -> dict:
    """Separate documented facts and future-stage notes from follow-up needs."""
    facts = [f for f in findings if f.code.startswith("DATA-")]
    later = [f for f in findings if f.status == "尚未到主要適用時點"]
    pending = [f for f in findings if not f.code.startswith("DATA-")
               and f.status != "尚未到主要適用時點"
               and f.status != "不在本次歐盟預審範圍"]
    priority_prefix = ("SCOPE", "CLASS-", "CLASSIFY", "ROLE", "DOCS", "FOOD", "PFAS")
    ordered = sorted(pending, key=lambda f: (
        next((i for i, p in enumerate(priority_prefix) if f.code.startswith(p)), 99),
        f.code))
    return {"facts": facts, "later": later, "pending": pending, "top": ordered[:limit]}


def _pick(label, options, current, key, names, *, horizontal=True, help_text=None):
    idx = options.index(current) if current in options else 0
    return st.radio(label, options, index=idx, horizontal=horizontal,
                    format_func=lambda option: names.get(option, option),
                    key=key, help=help_text)


def render_pre_review(store, sha: str, product) -> bool:
    """Render the simple path and return whether current inputs were persisted."""
    if product is None:
        st.warning("目前沒有可查核的商品，請先匯入文件或建立商品。")
        return False

    existing = store.get_context(sha, product) or {}
    prefix = f"pre_review_{sha[:14]}_{safe_download_stem(product.sku)}_{product.page}"
    st.subheader("3 步完成包裝法規初步檢查")
    st.caption(f"目前商品：{product.sku}｜{product.name}。不確定的問題可以直接選「不確定」，稍後再補。")
    st.info("這份結果會告訴你要補哪些資料、哪些條款需要進一步確認；"
            "不能取代正式的法律審查或製造商合規聲明。")

    st.markdown("#### ① 這個商品準備賣到哪裡？")
    markets = list(MARKETS)
    default_market = existing.get("market", "EU")
    market = st.selectbox("銷售／出口目的地", markets,
                          index=markets.index(default_market) if default_market in markets else 0,
                          format_func=lambda value: MARKETS[value],
                          key=prefix+"_market")
    if market == "EU":
        target = _pick("會將商品提供到歐盟市場嗎？", BOOL_OPTIONS,
                       existing.get("target", "unknown"), prefix+"_target",
                       SCOPE_NAMES, help_text="選「不會」只表示這次案件不評估歐盟市場，不代表產品免除其他法規。")
    else:
        target = "no"

    st.markdown("#### ② 這是什麼產品？")
    packaging = _pick("這個物品是否用來盛裝、保護、搬運或展示商品？",
                      BOOL_OPTIONS, existing.get("is_packaging", "unknown"),
                      prefix+"_packaging", BOOL_NAMES,
                      help_text="空瓶、空杯、空紙盒也可能屬於包裝；不確定時請選「不確定」。")
    food = _pick("它是否可能直接接觸食品？",
                 BOOL_OPTIONS, existing.get("food_contact", "unknown"),
                 prefix+"_food", BOOL_NAMES,
                 help_text="未取得實際用途證明時，可先選「不確定」。")
    level = existing.get("packaging_level", "unknown")
    empty = existing.get("empty_packaging", "unknown")
    if market == "EU" and packaging == "yes":
        level = _pick("它主要是哪一種包裝？", tuple(LEVELS),
                      level, prefix+"_level", LEVELS, horizontal=False,
                      help_text="銷售：單件商品包裝；集合：多件組合；運輸：外箱、棧板。不同層級需分別登錄。")
        empty = _pick("是否以空瓶、空杯或空包裝出貨？",
                      BOOL_OPTIONS, empty, prefix+"_empty", BOOL_NAMES)
    elif market == "EU" and packaging == "no":
        st.caption("即使勾選「否」，系統仍會要求保留排除理由，待人工核對。")
    intended = st.text_input("實際用途（可選填）",
                              value=existing.get("intended_use", ""),
                              placeholder="例如：食品外帶杯、物流外箱、未裝填的玻璃瓶",
                              key=prefix+"_intended")

    st.markdown("#### ③ 出貨資訊（不知道就留空）")
    left, right = st.columns(2)
    with left:
        mdate = st.text_input("預計銷售／提供市場日期",
                              value=existing.get("market_date", ""),
                              placeholder="YYYY-MM-DD，例如 2027-05-20",
                              key=prefix+"_date")
    with right:
        actor = st.text_input("你在供應鏈中的角色",
                              value=existing.get("actor", ""),
                              placeholder="例如：包材製造商、出口商、進口商",
                              key=prefix+"_actor")
    eu_state = existing.get("eu_state", "")
    subregion = existing.get("subregion", "")
    custom_market = existing.get("custom_market", "")
    if market == "EU":
        eu_state = st.text_input("預計銷售的歐盟國家（選填）",
                                 value=eu_state, placeholder="例如 Germany",
                                 key=prefix+"_eu_state")
    elif market in ("US", "CA", "AU"):
        subregion = st.text_input("目的地的州／省／領地（選填）",
                                   value=subregion, placeholder="例如 California",
                                   key=prefix+"_subregion")
    elif market == "OTHER":
        custom_market = st.text_input("請填寫目的國家／地區（選填）",
                                       value=custom_market,
                                       key=prefix+"_custom_market")

    with st.expander("進階補充資料（有資料再填即可）", expanded=False):
        st.caption("這些資訊能提高判斷精確度。未填寫會列為待確認，不會被系統當成合規。")
        integral = _pick("此物品是否為產品不可分割的一部分？",
                         BOOL_OPTIONS, existing.get("integral_part", "unknown"),
                         prefix+"_integral", BOOL_NAMES)
        annex_ref = st.text_input("Annex I 參考項目（如知道）",
                                   value=existing.get("annex_i_reference", ""),
                                   key=prefix+"_annex")
        supply_mode = st.text_area("實際供應方式與第一次提供市場的情境",
                                    value=existing.get("market_supply_mode", ""),
                                    placeholder="例如：台灣製造商出口空紙盒給德國品牌商",
                                    key=prefix+"_supply")
        reason = st.text_area("包裝分類理由／待釐清事項",
                               value=existing.get("classification_reason", ""),
                               key=prefix+"_reason")

    preserved = {key: existing.get(key, field.default)
                 for key, field in CaseContext.__dataclass_fields__.items()}
    preserved.update({
        "market": market,
        "target": target,
        "is_packaging": packaging,
        "food_contact": food,
        "packaging_level": level if market == "EU" and packaging == "yes" else "unknown",
        "empty_packaging": empty if market == "EU" and packaging == "yes" else "unknown",
        "integral_part": integral,
        "intended_use": intended.strip(),
        "market_date": mdate.strip(),
        "actor": actor.strip(),
        "eu_state": eu_state.strip(),
        "subregion": subregion.strip(),
        "custom_market": custom_market.strip(),
        "annex_i_reference": annex_ref.strip(),
        "market_supply_mode": supply_mode.strip(),
        "classification_reason": reason.strip(),
    })
    ctx = CaseContext(**preserved)
    changed = any(existing.get(k) != v for k, v in asdict(ctx).items())
    valid = valid_market_date(ctx.market_date)
    if not valid:
        st.error("日期格式不正確。請輸入真正存在的日期，例如 2027-05-20；"
                 "如果不知道，可以留空。")
    if st.button("開始預審並儲存", type="primary", width="stretch",
                 key=prefix+"_submit"):
        if valid:
            try:
                store.save_context(sha, product, {**existing, **asdict(ctx)})
                existing = {**existing, **asdict(ctx)}
                changed = False
                st.success("預審資料已儲存。下方是初步查核結果。")
            except (ValueError, CloudError) as exc:
                st.error("儲存失敗："+str(exc))
    context_saved = bool(existing) and not changed and valid
    if not context_saved:
        st.caption("完成以上問題後，按「開始預審並儲存」即可看到結果；"
                   "尚未儲存的選項不會寫入案件資料。")
        return False

    st.divider()
    st.markdown("### 初步檢查結果")
    findings = evaluate(product, ctx) if market == "EU" else evaluate_market(product, market, asdict(ctx))
    digest = brief_findings(findings)
    if market == "EU" and target == "no":
        st.info("本次標記為不供應歐盟市場；如果用途或銷售目的地改變，請重新檢查。")
    elif market == "EU" and target == "unknown":
        st.warning("目前仍不確定是否進入歐盟市場，暫無法完整評估 PPWR 適用性。")
    elif market == "EU" and packaging != "yes":
        st.warning("目前尚未取得確定的包裝法律分類；『不是包裝』也需要人工確認理由。")
    else:
        st.caption("已整理相關查核項目，請按下列待辦逐項補件與人工核對。")

    a, b, c = st.columns(3)
    a.metric("待確認事項", len(digest["pending"]))
    b.metric("尚未到主要適用時點", len(digest["later"]))
    c.metric("已記錄商品欄位", len(digest["facts"]))
    st.caption("上面是待確認項目的數量，並非合規率、通過率或違規件數。")

    if digest["top"]:
        st.markdown("#### 建議先做的事")
        for finding in digest["top"]:
            st.write("**"+finding.subject+"**："+finding.action)
        if len(digest["pending"]) > len(digest["top"]):
            st.caption("其餘待查項目可在下方「完整查核紀錄」查看。")
    elif market != "EU" or target == "yes":
        st.info("尚未列出其他待確認事項；仍需核對完整條款與正式證據。")
    if digest["later"]:
        st.info(f"另有 {len(digest['later'])} 項涉及未來分階段適用的要求；"
                "請在法規適用日期及相關細則確認後再評估。")

    if st.checkbox("查看完整查核紀錄、法規條文與 JSON", key=prefix+"_show_details"):
        st.download_button("下載 JSON 查核紀錄",
                           json.dumps([f.asdict() for f in findings],ensure_ascii=False,indent=2).encode("utf-8"),
                           file_name=f"{safe_download_stem(product.sku)}_{market}_legal_review.json",
                           mime="application/json")
        for f in findings:
            with st.expander(f"{f.subject}｜{f.status}"):
                st.write("**文件或情境資料：** "+(f.evidence or "尚無"))
                st.write("**初步判斷：** "+f.conclusion)
                st.write("**下一步：** "+f.action)
                st.caption(f.law+"｜"+getattr(f,"law_version","適用時點待確認"))
                if f.legal_url:
                    st.link_button("查看官方法規",f.legal_url)
        for title, official_url, note in OFFICIAL_LAWS.get(market, ()):
            st.link_button("官方來源："+title, official_url)
            st.caption(note)
        st.caption("法規來源仍須核對最新版本，系統不會單靠文字相似度宣稱合規。")

    if st.checkbox("開啟進階工作台：BOM、檢測文件、補件與 EPR",
                   key=prefix+"_show_workspace"):
        render_workspace(store, sha, product, existing)
    return True
