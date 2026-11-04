"""Country-aware packaging compliance *pre-review*; never certifies legal conformity.

Rule catalog is a curated checklist based on official public pages, with links.
Documents added by a user are provenance/search references, not executable regulations.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import date
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

from docx import Document
from docx.shared import Pt, RGBColor

MARKETS = {
    "EU": "歐盟 EU（PPWR）",
    "US": "美國 United States（依州別）",
    "JP": "日本 Japan",
    "KR": "韓國 South Korea",
    "UK": "英國 United Kingdom",
    "CA": "加拿大 Canada（依省別）",
    "AU": "澳洲 Australia（依州／領地）",
    "SG": "新加坡 Singapore",
    "OTHER": "其他國家／地區（自訂）",
}

# Official legislative/agency sources. These are a built-in catalog of links,
# not locally cached statutes or a promise that all applicable laws are covered.
OFFICIAL_LAWS = {
    "EU": (
        ("Regulation (EU) 2025/40 — PPWR", "https://eur-lex.europa.eu/eli/reg/2025/40/oj/eng", "歐盟包裝與包裝廢棄物規則"),
        ("Regulation (EC) 1935/2004 — Food contact", "https://eur-lex.europa.eu/eli/reg/2004/1935/oj/eng", "食品接觸時另行核對"),
    ),
    "US": (
        ("California SB 54 — CalRecycle", "https://calrecycle.ca.gov/packaging/packaging-epr/", "加州包裝 EPR，須核對涵蓋物料、角色與時點"),
        ("Oregon Recycling Modernization Act — Oregon DEQ", "https://www.oregon.gov/deq/recycling/pages/modernizing-oregons-recycling-system.aspx", "奧勒岡州包裝及服務包材生產者責任"),
    ),
    "JP": (
        ("容器包装リサイクル法 — 環境省", "https://www.env.go.jp/recycle/yoki/a_1_recycle/index.html", "容器包裝分類、回收責任"),
        ("容器包装リサイクル法関連法令 — 環境省", "https://www.env.go.jp/recycle/yoki/law02/", "法律與施行法令官方清單"),
    ),
    "KR": (
        ("자원의 절약과 재활용촉진에 관한 법률 — 국가법령정보센터", "https://law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1031842137", "包裝材質／方法與資源回收規定；須核對現行全文"),
        ("資源回收與 EPR 政策 — 環境部", "https://mcee.go.kr/eng/web/index.do?menuId=466", "政策性說明，非完整法令全文"),
    ),
    "UK": (
        ("Packaging EPR — GOV.UK", "https://www.gov.uk/government/collections/extended-producer-responsibility-for-packaging", "生產者責任、登錄及包裝數據申報"),
        ("Packaging Waste Regulations 2024 — legislation.gov.uk", "https://www.legislation.gov.uk/uksi/2024/1332/contents", "英國法規及修訂版本"),
    ),
    "CA": (
        ("Federal Plastics Registry — Canada.ca", "https://www.canada.ca/en/environment-climate-change/services/managing-reducing-waste/reduce-plastic-waste/federal-plastics-registry.html", "聯邦塑膠登錄與申報；另須核對省級 EPR"),
    ),
    "AU": (
        ("Taking responsibility for packaging — DCCEEW", "https://www.dcceew.gov.au/environment/protection/waste/packaging/taking-responsibility-for-our-packaging", "澳洲現行共管包裝架構及州領地要求"),
        ("Strengthening packaging regulation — DCCEEW", "https://www.dcceew.gov.au/environment/protection/waste/packaging/reforming-packaging-regulation", "改革中，不能將提案視為生效法規"),
    ),
    "SG": (
        ("Mandatory Packaging Reporting — NEA", "https://www.nea.gov.sg/our-services/waste-management/mandatory-packaging-reporting", "包裝材料、重量、形式、3R 計畫及責任主體門檻"),
        ("Packaging Reporting Regulations 2020 — Singapore Statutes Online", "https://sso.agc.gov.sg/SL/RSA2019-RG3", "官方附屬法規，須核對最新修訂"),
    ),
    "OTHER": (),
}

# (code, zh, en, evidence fields, source index, required next step)
RULES = {
    "US": (
        ("US-STATE", "州別及涵蓋範圍", "State-specific scope", (), 0, "先確認上市州別，州與州之間的 EPR 規則並不一致。"),
        ("US-MATERIAL", "涵蓋包裝材料與形式", "Covered materials and forms", ("material", "packing"), 0, "核對是否列入該州涵蓋物料及豁免項目。"),
        ("US-ROLE", "生產者責任及登錄", "Producer obligations and registration", (), 1, "核對品牌商、進口商、責任主體及當期適用規定。"),
    ),
    "JP": (
        ("JP-SCOPE", "容器包裝法律分類", "Container and packaging classification", ("material", "intended_use"), 0, "確認商品消費後是否成為法定容器包裝及品項類別。"),
        ("JP-ROLE", "再商品化義務主體", "Recycling obligation and operator role", (), 0, "確認製造、輸入、使用包裝的業者角色及例外。"),
        ("JP-LABEL", "材質識別及標示", "Material identification and labeling", ("material",), 1, "按適用材料類別檢核識別標示；不能僅憑型錄認定符合。"),
    ),
    "KR": (
        ("KR-MATERIAL", "包裝材質與方法", "Packaging material and method requirements", ("material", "dimensions"), 0, "核對韓國現行材料結構與包裝方法限制。"),
        ("KR-RECYCLE", "可回收性分級與標示", "Recyclability evaluation and labeling", ("material",), 0, "確認適用業者與包材是否需評估、標示或提出佐證。"),
        ("KR-EPR", "生產者回收責任", "Extended producer responsibility", (), 0, "核對製造／輸入／銷售角色、免除條件和申報規定。"),
    ),
    "UK": (
        ("UK-SCOPE", "EPR 責任主體與門檻", "EPR producer category and thresholds", (), 0, "確認企業角色、規模、適用國別、供應模式及報告期間。"),
        ("UK-DATA", "包裝資料分類與重量", "Packaging material and weight data", ("material", "weight"), 1, "整理材質、重量、包裝類別與市場供應數據。"),
        ("UK-RECYCLING", "回收性與其他報告要求", "Recyclability and reporting", ("material",), 0, "按申報年度核對適用的分類、回收性與費用規定。"),
    ),
    "CA": (
        ("CA-SCOPE", "聯邦登錄適用性", "Federal Plastics Registry applicability", (), 0, "確認加拿大境內責任主體、材質、活動和當期豁免門檻。"),
        ("CA-RESIN", "塑膠種類、來源及重量", "Resin identity, source and weight", ("material", "weight"), 0, "如涉及塑膠，取得樹脂種類、來源、各組件重量及計算方法。"),
        ("CA-PROVINCE", "省級 EPR 法規", "Provincial EPR obligations", (), 0, "指定省份，確認省級規範；聯邦申報不能取代省級要求。"),
    ),
    "AU": (
        ("AU-SCOPE", "包裝法規責任與規模", "Packaging stewardship and entity coverage", (), 0, "核對澳洲營業主體、營業額和適用的州／領地安排。"),
        ("AU-MATERIAL", "包材及循環利用資料", "Packaging and resource recovery evidence", ("material", "weight"), 0, "取得材料、重量及適用的設計／回收佐證。"),
        ("AU-STATE", "州／領地現行法規", "State and territory implementation", (), 0, "核對各州／領地執行法規；改革提案不得視為已生效。"),
    ),
    "SG": (
        ("SG-SCOPE", "MPR 申報主體與營收門檻", "MPR scope and turnover threshold", (), 0, "核對當地供應活動、企業角色、營業額及排除條件。"),
        ("SG-WEIGHT", "包裝材質、形式及重量", "Packaging material, form and weight", ("material", "weight", "packing"), 1, "確認每年輸入或使用的包裝資料和計算依據。"),
        ("SG-3R", "3R 計畫及留存紀錄", "3R plans and record retention", (), 0, "如屬受規管業者，檢視年度包裝報告、3R 計畫及紀錄保存義務。"),
    ),
    "OTHER": (
        ("OTHER-LAW", "目的地官方法規及適用性", "Destination law and applicability", (), 0, "先提供目的國官方法規及供貨交易情境，系統尚無預設國別規則。"),
        ("OTHER-DOC", "包裝規格證據完整性", "Packaging specifications and evidence", ("material", "weight"), 0, "整理商品材質、重量、規格、用途和文件版本，待專業覆核。"),
    ),
}

# Explicit allow-list for *uploaded* PDFs. A supplied URL is never fetched by
# the server, so no remote arbitrary URL/SSRF risk is introduced.
OFFICIAL_HOSTS = {
    "eur-lex.europa.eu", "commission.europa.eu", "environment.ec.europa.eu",
    "legislation.gov.uk", "www.legislation.gov.uk", "gov.uk", "www.gov.uk",
    "env.go.jp", "www.env.go.jp", "meti.go.jp", "www.meti.go.jp",
    "law.go.kr", "www.law.go.kr", "me.go.kr", "m.me.go.kr", "www.me.go.kr",
    "mcee.go.kr", "www.mcee.go.kr",
    "calrecycle.ca.gov", "www2.calrecycle.ca.gov", "www.oregon.gov", "oregon.gov",
    "epa.gov", "www.epa.gov", "fda.gov", "www.fda.gov",
    "canada.ca", "www.canada.ca", "laws-lois.justice.gc.ca",
    "dcceew.gov.au", "www.dcceew.gov.au", "legislation.gov.au", "www.legislation.gov.au",
    "nea.gov.sg", "www.nea.gov.sg", "sso.agc.gov.sg", "www.sso.agc.gov.sg",
}
HOST_MARKETS = {
    "EU": {"eur-lex.europa.eu", "commission.europa.eu", "environment.ec.europa.eu"},
    "US": {"calrecycle.ca.gov", "www2.calrecycle.ca.gov", "www.oregon.gov", "oregon.gov", "epa.gov", "www.epa.gov", "fda.gov", "www.fda.gov"},
    "JP": {"env.go.jp", "www.env.go.jp", "meti.go.jp", "www.meti.go.jp"},
    "KR": {"law.go.kr", "www.law.go.kr", "me.go.kr", "m.me.go.kr", "www.me.go.kr", "mcee.go.kr", "www.mcee.go.kr"},
    "UK": {"legislation.gov.uk", "www.legislation.gov.uk", "gov.uk", "www.gov.uk"},
    "CA": {"canada.ca", "www.canada.ca", "laws-lois.justice.gc.ca"},
    "AU": {"dcceew.gov.au", "www.dcceew.gov.au", "legislation.gov.au", "www.legislation.gov.au"},
    "SG": {"nea.gov.sg", "www.nea.gov.sg", "sso.agc.gov.sg", "www.sso.agc.gov.sg"},
}

def market_from_url(url: str) -> str | None:
    try:
        parsed = urlparse(url.strip())
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
            return None
        host = (parsed.hostname or "").lower()
    except ValueError:
        return None
    for market, domains in HOST_MARKETS.items():
        if host in domains:
            return market
    return None

@dataclass(frozen=True)
class MarketFinding:
    code: str
    status: str
    subject: str
    evidence: str
    conclusion: str
    action: str
    law: str
    legal_url: str

    def asdict(self) -> dict:
        return asdict(self)

def evaluate_market(product, market: str, context: dict | None = None) -> list[MarketFinding]:
    """Conservative documentary review, without automatic legal determinations."""
    context = context or {}
    market = market if market in RULES else "OTHER"
    sources = OFFICIAL_LAWS.get(market, ())
    result = []
    for code, zh, en, required, source_idx, action in RULES[market]:
        available = []
        missing = []
        for field in required:
            val = str(getattr(product, field, "") or "").strip()
            proof = getattr(product, "fields", {}).get(field)
            if val and proof and proof.quote:
                available.append(field + ": " + val[:100] + " | " + proof.document + " p." + str(proof.page))
            else:
                missing.append(field)
        if not required:
            status = "適用性待確認"
            evidence = "需核對進口商身分、目的市場、銷售方式及法規時點"
        elif missing:
            status = "待補資料／待覆核"
            evidence = "缺少有直接引文的欄位：" + "、".join(missing)
            if available:
                evidence += "；已有：" + "；".join(available)
        else:
            status = "已有來源資料，仍待法律覆核"
            evidence = "；".join(available)
        if code in ("US-STATE", "CA-PROVINCE", "AU-STATE") and not context.get("subregion","").strip():
            evidence += "；尚未指定州／省／領地"
        if code in ("SG-SCOPE", "UK-SCOPE", "AU-SCOPE", "CA-SCOPE") and not context.get("actor","").strip():
            evidence += "；尚未確認當地責任主體"
        if market == "OTHER":
            law = "尚無內建國別規則；請提供官方法規"
            url = ""
        else:
            law, url, _ = sources[min(source_idx, len(sources) - 1)]
        result.append(MarketFinding(
            code=code, status=status, subject=zh, evidence=evidence,
            conclusion="本項僅核對文件資料是否足以供人工查核，尚未判定符合法律要求。",
            action=action, law=law, legal_url=url))
    return result

def market_documents(product, analysis, market: str, context: dict | None = None,
                     imported_laws: list[dict] | None = None) -> tuple[bytes, bytes]:
    """Produce bilingual country-specific working papers, never an EU DoC for non-EU markets."""
    context = context or {}
    market = market if market in MARKETS else "OTHER"
    findings = evaluate_market(product, market, context)
    sources = OFFICIAL_LAWS.get(market, ())
    imported = imported_laws or []
    results = []
    for lang in ("zh", "en"):
        zh = lang == "zh"
        doc = Document()
        sec = doc.sections[0]
        from docx.shared import Cm
        sec.top_margin = sec.bottom_margin = Cm(2)
        sec.left_margin = sec.right_margin = Cm(2.2)
        normal = doc.styles["Normal"]
        normal.font.name = "Microsoft JhengHei" if zh else "Aptos"
        normal.font.size = Pt(10)
        doc.add_heading("PackProof｜出口包裝法規預審底稿" if zh else
                        "PackProof | Export Packaging Regulatory Pre-Review", 0)
        doc.add_paragraph(("目的市場：" if zh else "Destination: ") +
                          (context.get("custom_market","").strip() if market == "OTHER"
                           else MARKETS[market]))
        doc.add_paragraph(("編製日期：" if zh else "Prepared on: ") + date.today().isoformat())
        doc.add_paragraph(("原始資料：" if zh else "Source file: ") + str(getattr(analysis, "filename", "")))
        doc.add_paragraph("SHA-256: " + str(getattr(analysis, "sha256", "")))
        doc.add_heading("一、商品及交易情境" if zh else "1. Product and market context", 1)
        details = (
            ("SKU", getattr(product, "sku", "")),
            ("品名 / Product", getattr(product, "name", "")),
            ("材質 / Material", getattr(product, "material", "")),
            ("尺寸 / Dimensions", getattr(product, "dimensions", "")),
            ("重量 / Unit weight", getattr(product, "weight", "")),
            ("用途 / Intended use", context.get("intended_use","") or getattr(product, "intended_use", "")),
            ("市場子區域 / Subregion", context.get("subregion", "")),
            ("市場日期 / Market date", context.get("market_date", "")),
            ("交易角色 / Operator role", context.get("actor", "")),
        )
        for label, value in details:
            line = doc.add_paragraph()
            line.add_run(label + ": ")
            info = str(value).strip()
            run = line.add_run(info if info else ("[待確認]" if zh else "[TO BE CONFIRMED]"))
            if (not info or info.startswith(('[來源引句待確認]', '[人工修正待佐證]',
                                                   '[待確認]', '[TO BE CONFIRMED]'))):
                run.font.color.rgb = RGBColor(188, 32, 46)
        doc.add_heading("二、國別法規與證據缺口" if zh else "2. Country-specific preliminary checks", 1)
        for finding in findings:
            doc.add_heading(finding.code + " — " + (finding.subject if zh else
                next((row[2] for row in RULES[market] if row[0] == finding.code), finding.subject)), 2)
            p = doc.add_paragraph()
            p.add_run(("狀態 / Status: " if zh else "Status: "))
            status = p.add_run(finding.status if zh else "REVIEW REQUIRED")
            status.font.color.rgb = RGBColor(188, 32, 46)
            doc.add_paragraph(("證據：" if zh else "Evidence: ") + finding.evidence)
            doc.add_paragraph(("待查核：" if zh else "Next verification: ") + finding.action)
            if finding.legal_url:
                doc.add_paragraph("Official source: " + finding.law + " — " + finding.legal_url)
        doc.add_heading("三、官方法規來源" if zh else "3. Official sources", 1)
        if not sources:
            paragraph = doc.add_paragraph("[尚未建立目的國官方法規清單]" if zh else
                                          "[OFFICIAL LAW SOURCES NOT YET VERIFIED]")
            paragraph.runs[0].font.color.rgb = RGBColor(188, 32, 46)
        for title, url, note in sources:
            doc.add_paragraph(title + " — " + url + "\n" + note)
        if imported:
            doc.add_heading("四、另行上傳的法規文件" if zh else "4. User-imported legal PDFs", 1)
            for source in imported:
                doc.add_paragraph(str(source.get("title", "")) + " — " +
                                  str(source.get("url", "")) + " (" +
                                  str(source.get("revision", "")) + ")")
        disclaimer = ("本文件為基於目前取得資料的國別法規預審底稿。"
                      "官方連結和使用者另行上傳的 PDF 並未經系統逐條完成法律解釋；"
                      "資訊缺漏不等於違法。適用性、例外、施行日期、州／省級規定、"
                      "產品特殊用途及正式合規結論均需由具權責人員確認。"
                      if zh else
                      "This is a documentary pre-review working paper. The software does "
                      "not interpret every clause of linked or uploaded laws, does not "
                      "establish legal compliance, and does not treat missing evidence as "
                      "a violation. Scope, exemptions, effective dates, regional rules, "
                      "special product uses and final conclusions require qualified review.")
        doc.add_paragraph(disclaimer)
        stream = BytesIO()
        doc.save(stream)
        results.append(stream.getvalue())
    return results[0], results[1]
