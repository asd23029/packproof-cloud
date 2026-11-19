"""Evidence-first PPWR classification and staged requirements (EU 2025/40).

These helpers never certify compliance. Deadlines that depend on future delegated
or implementing acts are deliberately conditional, not asserted as fixed.
Source: official EUR-Lex Regulation EU 2025/40 and Commission 2026 guidance.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date

PPWR = "https://eur-lex.europa.eu/eli/reg/2025/40/oj/eng"
GUIDANCE = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52026XC03084"
LEVELS = {
    "unknown": "待人工分類",
    "sales": "銷售包裝",
    "grouped": "集合包裝",
    "transport": "運輸包裝",
    "service": "服務包裝（需核對銷售包裝分類及供應方式）",
}
APP_START = date(2026, 8, 12)
TARGET_2030 = date(2030, 1, 1)


def classification_gaps(ctx) -> list[dict]:
    """Ask for Article 3/Annex I evidence even for an empty container."""
    if ctx.is_packaging == "no":
        return [{"code":"CLASS-EXCLUSION", "subject":"非包裝判定的理由及證據",
                 "status":"仍待法律覆核",
                 "action":"記錄主要功能、設計、商品不可分割性、Annex I、提供市場方式與排除理由。",
                 "evidence":ctx.classification_reason or "未提供排除理由"}]
    if ctx.is_packaging != "yes":
        return [{"code":"CLASS-SCOPE","subject":"是否屬 PPWR 包裝",
                 "status":"待人工認定",
                 "action":"檢查 Article 3、Annex I、產品功能及預定用途；空容器亦不可直接排除。",
                 "evidence":ctx.market_supply_mode or "尚未提供交易方式"}]
    result=[]
    if ctx.packaging_level not in LEVELS or ctx.packaging_level == "unknown":
        result.append({"code":"CLASS-LEVEL","subject":"銷售／集合／運輸包裝層級",
                       "status":"待人工分類",
                       "action":"按各層實際用途分別登錄材質及重量；若為服務包裝須核對分類方式。",
                       "evidence":"尚未建立包裝層級"})
    if ctx.integral_part == "unknown":
        result.append({"code":"CLASS-INTEGRAL","subject":"是否為商品不可分割部分",
                       "status":"待取得情境",
                       "action":"確認包材與產品的不可分割性，以及預定壽命與使用方式。",
                       "evidence":"使用者尚未確認"})
    if not ctx.market_supply_mode.strip():
        result.append({"code":"CLASS-SUPPLY","subject":"首次提供歐盟市場的方式",
                       "status":"待補交易證據",
                       "action":"確認誰在何國以何種方式供應；空包裝仍可能屬法定包裝。",
                       "evidence":"尚未提供銷售／供貨描述"})
    if not ctx.classification_reason.strip():
        result.append({"code":"CLASS-REASON","subject":"分類理由與 Annex I 引用",
                       "status":"待人工紀錄",
                       "action":"記錄 Article 3 分析與 Annex I 的參考項目；Annex I 並非排除或納入的充分證明。",
                       "evidence":ctx.annex_i_reference or "尚未提供"})
    if ctx.empty_packaging == "yes":
        result.append({"code":"CLASS-EMPTY","subject":"空包裝的預定用途",
                       "status":"需核對上市情境",
                       "action":"空瓶、空杯或空紙盒仍須按預定功能及提供市場方式評估。",
                       "evidence":ctx.market_supply_mode or "空容器用途尚未說明"})
    return result


def _date(value: str):
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError, AttributeError):
        return None


def staged_requirements(ctx) -> list[dict]:
    """Return *applicability preparation* signals, never findings of infringement."""
    if ctx.target != "yes" or ctx.is_packaging != "yes":
        return []
    asof=_date(ctx.market_date)
    checks=[]
    def append(code, title, start, clause, action, conditional=False, food_only=False):
        if food_only and ctx.food_contact != "yes":
            return
        if asof is None:
            status="市場日期待確認"
        elif asof < start:
            status="尚未到主要適用時點"
        elif conditional:
            status="日期與授權／執行細則待核對"
        else:
            status="已達基本適用時點，仍須查核適用性"
        checks.append({"code":code,"subject":title,"status":status,
                       "action":action,"clause":clause,
                       "evidence":ctx.market_date or "未提供上市日期",
                       "url":PPWR})
    append("PPWR-BASE","PPWR 基本適用時點",APP_START,"Article 71",
           "確認實際首次供應日期、過渡條款與適用要求。")
    append("PPWR-PFAS","食品接觸包裝 PFAS 限制",APP_START,"Article 5(5)",
           "確認是否屬食品接觸包裝、適用限值、採樣方法及實際檢驗證據。",food_only=True)
    append("PPWR-RECYCLE-BASE","可回收性基本原則",APP_START,"Article 6(1)",
           "檢查目前適用之回收性規範及設計證據；不得將未發布的評分細則當作已生效。")
    append("PPWR-RECYCLE-GRADES","可回收性分級 A–C",TARGET_2030,"Article 6(2)(a), 6(4)",
           "核對 2030-01-01 與相關授權法規生效後 24 個月孰晚、豁免及實際分級方法。",
           conditional=True)
    append("PPWR-PCR","塑膠包裝消費後再生料比例",TARGET_2030,"Article 7(1), 7(8)",
           "核對 2030-01-01 與相關執行法規生效後 3 年孰晚、適用包裝類型及例外。",
           conditional=True)
    append("PPWR-MIN","包裝減量與必要重量／體積",TARGET_2030,"Article 10",
           "依條款及後續技術細則確認實際適用時點；準備設計理由及減量紀錄。",
           conditional=True)
    append("PPWR-REUSE","再使用要求與適用目標",APP_START,"Articles 11, 29",
           "區分一般可重複使用設計要求與特定包裝 2030 年再使用目標、例外及責任主體。",
           conditional=True)
    return checks
