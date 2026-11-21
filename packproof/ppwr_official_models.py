"""PPWR Annex VIII official model headings and export-language guidance.

Field labels follow Regulation (EU) 2025/40, Annex VIII. English and French
wording follows the official OJ; German is cross-checked against the German
EUR-Lex text. Traditional Chinese is an accompanying working translation.
No Member-State language requirement is inferred merely from document language.
"""
from __future__ import annotations

LEGAL_SOURCE = "https://eur-lex.europa.eu/eli/reg/2025/40/oj/eng"
OFFICIAL_LANG_URL = {
    "en": "https://eur-lex.europa.eu/eli/reg/2025/40/oj/eng",
    "de": "https://eur-lex.europa.eu/eli/reg/2025/40/oj/deu",
    "fr": "https://eur-lex.europa.eu/eli/reg/2025/40/oj/fra",
}
ANNEX_VIII = {
    "en": {
        "annex": "ANNEX VIII",
        "title": "EU declaration of conformity No (*)",
        "fields": [
            "No … (unique identification of the packaging):",
            "Name and address of the manufacturer and, where applicable, the manufacturer’s authorised representative:",
            "This declaration of conformity is issued under the sole responsibility of the manufacturer.",
            "Object of the declaration (identification of the packaging allowing traceability): description of the packaging:",
            "The object of the declaration referred to point 4 is in conformity with the relevant Union harmonisation legislation: … (reference to the other Union acts applied).",
            "References to the relevant harmonised standards or the common specifications used or references to the other technical specifications in relation to which conformity is declared:",
            "Where applicable, the notified body … (name, address, number) … performed … (description of intervention) … and issued the certificate(s): … (details, including the date of the certificate(s), and, where appropriate, information on the duration and conditions of validity).",
            "Additional information:",
        ],
        "signature": ["Signed for and on behalf of:", "(place and date of issue):", "(name, function) (signature):"],
        "footnote": "(*) Identification number of the declaration.",
        "review": "[PENDING REVIEW]",
        "unused": "[NOT APPLICABLE — REVIEWED]",
        "unsigned": "Document status: pre-signature review; unsigned",
        "place": "Place and date", "reviewer": "Reviewer",
        "scope": "Articles 5–12 evidence review pending",
        "standards": "No verified specifications linked to this SKU",
        "notified": "Notified-body applicability under review",
        "source": "Source file", "evidence": "Evidence register", "date": "Market date",
        "fingerprint": "Case version SHA-256", "language": "Language check",
    },
    "fr": {
        "annex": "ANNEXE VIII",
        "title": "Déclaration UE de conformité n° (*)",
        "fields": [
            "N° .... (identification unique de l’emballage):",
            "Nom et adresse du fabricant et, le cas échéant, du mandataire du fabricant:",
            "La présente déclaration de conformité est établie sous la seule responsabilité du fabricant.",
            "Objet de la déclaration (identification de l’emballage permettant sa traçabilité): description de l’emballage:",
            "L’objet de la déclaration visé au point 4 est conforme à la législation d’harmonisation pertinente de l’Union: … (référence aux autres actes de l’Union applicables).",
            "Références aux normes harmonisées ou spécifications communes pertinentes utilisées ou références aux autres spécifications techniques par rapport auxquelles la conformité est déclarée:",
            "Le cas échéant, l’organisme notifié … (nom, adresse, numéro) … a effectué … (description de l’intervention) et a établi le ou les certificats suivants: … (détails, y compris la date des certificats, et, le cas échéant, informations relatives à la durée et aux conditions de validité).",
            "Informations supplémentaires:",
        ],
        "signature": ["Signé par et au nom de:", "(date et lieu d’établissement):", "(nom, fonction) (signature):"],
        "footnote": "(*) Numéro d’identification de la déclaration.",
        "review": "[VÉRIFICATION EN ATTENTE]",
        "unused": "[SANS OBJET — VÉRIFIÉ]",
        "unsigned": "Statut : en cours de vérification / non signée",
        "place": "Date et lieu", "reviewer": "Vérificateur",
        "scope": "Vérification des articles 5 à 12 en attente",
        "standards": "Aucune spécification vérifiée liée à ce produit",
        "notified": "Applicabilité de l’organisme notifié à vérifier",
        "source": "Document source", "evidence": "Registre des preuves", "date": "Date de mise sur le marché",
        "fingerprint": "Empreinte SHA-256 du dossier", "language": "Contrôle linguistique",
    },
    "de": {
        "annex": "ANHANG VIII",
        "title": "EU-Konformitätserklärung Nr. (*)",
        "fields": [
            "Nr. … (eindeutige Kennung der Verpackung):",
            "Name und Anschrift des Erzeugers und gegebenenfalls des Bevollmächtigten des Erzeugers:",
            "Die alleinige Verantwortung für die Ausstellung dieser Konformitätserklärung trägt der Erzeuger.",
            "Gegenstand der Erklärung (Kennung der Verpackung zwecks Rückverfolgbarkeit): Beschreibung der Verpackung:",
            "Der unter Nummer 4 genannte Gegenstand der Erklärung erfüllt die einschlägigen Rechtsvorschriften der Union in Bezug auf die Harmonisierung: … (Verweis auf die anderen angewandten Rechtsakte der Union).",
            "Angabe der einschlägigen harmonisierten Normen oder gemeinsamen Spezifikationen, die zugrunde gelegt wurden, oder Angabe anderer technischer Spezifikationen, für die die Konformität erklärt wird:",
            "Die notifizierte Stelle … (Name, Anschrift, Kennnummer) … hat, falls anwendbar, … (Beschreibung ihrer Maßnahme) durchgeführt und die folgende(n) Bescheinigung(en) ausgestellt: … (Einzelheiten, einschließlich des Datums der Bescheinigung(en), und gegebenenfalls Angaben zur Dauer und zu den Gültigkeitsbedingungen).",
            "Zusätzliche Angaben:",
        ],
        "signature": ["Unterzeichnet für und im Namen von:", "(Ort und Datum der Ausstellung):", "(Name, Funktion) (Unterschrift):"],
        "footnote": "(*) Kennnummer der Erklärung.",
        "review": "[PRÜFUNG AUSSTEHEND]",
        "unused": "[NICHT ANWENDBAR — GEPRÜFT]",
        "unsigned": "Dokumentstatus: in Prüfung / nicht unterzeichnet",
        "place": "Ort und Datum", "reviewer": "Prüfer",
        "scope": "Nachweisprüfung zu Artikeln 5 bis 12 ausstehend",
        "standards": "Keine geprüften Spezifikationen für diesen Artikel zugeordnet",
        "notified": "Anwendbarkeit einer notifizierten Stelle ist zu prüfen",
        "source": "Quelldokument", "evidence": "Nachweisverzeichnis", "date": "Datum des Inverkehrbringens",
        "fingerprint": "SHA-256 des Datenstands", "language": "Sprachprüfung",
    },
    "zh": {
        "annex": "附件 VIII",
        "title": "歐盟符合性聲明編號 (*)",
        "fields": [
            "包裝唯一識別編號：",
            "製造商名稱及地址；如適用，包含製造商授權代表：",
            "本符合性聲明由製造商負單獨責任簽發。",
            "聲明標的（足以追溯的包裝識別）及包裝描述：",
            "第 4 項聲明標的符合相關歐盟調和法規：（其他適用歐盟法律文件的引用）。",
            "已採用之相關協調標準、共通規範或其他作為符合性聲明依據的技術規格：",
            "如適用，公告機構（名稱、地址、編號）、執行工作及核發證書（包含日期、效期及條件）：",
            "其他資訊：",
        ],
        "signature": ["代表以下製造商簽署：", "（簽署地點與日期）：", "（姓名、職稱及簽名）："],
        "footnote": "(*) 符合性聲明的識別編號。",
        "review": "【待核對】",
        "unused": "【經確認不適用】",
        "unsigned": "文件狀態：中文參考譯本；待核對／未簽署",
        "place": "地點與日期", "reviewer": "覆核者",
        "scope": "第 5 至 12 條證據尚待逐項覆核",
        "standards": "尚無與此 SKU 對應的已核對技術規格",
        "notified": "公告機構適用性待確認",
        "source": "來源文件", "evidence": "證據索引", "date": "上市日期",
        "fingerprint": "案件版本 SHA-256", "language": "語言核對",
    },
}

# These are ordinary-language hints, not a representation of individual
# Member-State legal requirements. Actual required languages are confirmed
# by the recipient or Member State before issuance (Article 39(2)).
COUNTRY_HINTS = {
    "germany": ("de", "德文"), "deutschland": ("de", "德文"),
    "德國": ("de", "德文"), "de": ("de", "德文"),
    "france": ("fr", "法文"), "法國": ("fr", "法文"), "fr": ("fr", "法文"),
    "austria": ("de", "德文"), "österreich": ("de", "德文"),
    "奧地利": ("de", "德文"), "at": ("de", "德文"),
    "ireland": ("en", "英文"), "愛爾蘭": ("en", "英文"), "ie": ("en", "英文"),
}


def language_check(member_state: str, selected: list[str] | tuple[str, ...]) -> dict:
    value = str(member_state or "").strip().lower()
    hint = COUNTRY_HINTS.get(value)
    if not value:
        return {"state": "目的會員國待填寫", "suggested_locale": None,
                "included": False, "legal_source": LEGAL_SOURCE, "confirmed": False}
    if hint is None:
        return {"state": "目的會員國語言要求待核對", "suggested_locale": None,
                "included": False, "legal_source": LEGAL_SOURCE, "confirmed": False}
    locale, name = hint
    return {"state": f"已包含目的國常用語言：{name}" if locale in selected else
            f"建議增加目的國常用語言：{name}",
            "suggested_locale": locale, "included": locale in selected,
            "legal_source": LEGAL_SOURCE, "confirmed": False}


# Mapping refers to supporting evidence only; it must never be interpreted
# as an automatic determination that the article has been satisfied.
ARTICLE_RULES = {
    "Article 5": ("物質限制", ("PPWR-PFAS", "PFAS", "PPWR-ART5")),
    "Article 6": ("可回收性", ("PPWR-RECYCLE-BASE", "PPWR-RECYCLE-GRADES", "PPWR-ART6")),
    "Article 7": ("塑膠再生料", ("PPWR-PCR", "PPWR-ART7")),
    "Article 8": ("生物基塑膠原料", ("PPWR-ART8",)),
    "Article 9": ("可堆肥性", ("PPWR-ART9",)),
    "Article 10": ("包裝減量", ("PPWR-MIN", "PPWR-ART10")),
    "Article 11": ("可重複使用", ("PPWR-REUSE", "PPWR-ART11")),
    "Article 12": ("包裝標示", ("PPWR-ART12",)),
}



VALUE_LABELS = {
    "zh": {
        "name":"產品名稱", "sku":"供應商料號", "material":"材質",
        "dimensions":"尺寸", "weight":"單件重量", "intended":"預定用途",
        "packaging":"包裝層級", "components":"包裝 BOM",
        "representative":"製造商授權代表", "destination":"歐盟目的國",
        "operator":"供應鏈角色", "spec_name":"名稱", "address":"地址",
        "number":"編號", "intervention":"執行內容",
        "certificate":"證書", "certificate_date":"證書日期",
        "evidence_sha":"證據 SHA-256", "reviewer":"核對人",
    },
    "en": {
        "name":"Product", "sku":"Supplier SKU", "material":"Material",
        "dimensions":"Dimensions", "weight":"Unit weight", "intended":"Intended use",
        "packaging":"Packaging level", "components":"Component BOM",
        "representative":"Authorised representative", "destination":"EU destination",
        "operator":"Economic operator role", "spec_name":"Name", "address":"Address",
        "number":"Number", "intervention":"Intervention",
        "certificate":"Certificate", "certificate_date":"Certificate date",
        "evidence_sha":"Evidence SHA-256", "reviewer":"Reviewer",
    },
    "de": {
        "name":"Produkt", "sku":"Lieferantenartikelnummer", "material":"Material",
        "dimensions":"Abmessungen", "weight":"Stückgewicht", "intended":"Verwendungszweck",
        "packaging":"Verpackungsebene", "components":"Komponentenliste",
        "representative":"Bevollmächtigter des Erzeugers", "destination":"EU-Zielland",
        "operator":"Rolle des Wirtschaftsakteurs", "spec_name":"Name",
        "address":"Anschrift", "number":"Kennnummer", "intervention":"Maßnahme",
        "certificate":"Bescheinigung", "certificate_date":"Ausstellungsdatum",
        "evidence_sha":"Nachweis SHA-256", "reviewer":"Prüfer",
    },
    "fr": {
        "name":"Produit", "sku":"Référence fournisseur", "material":"Matériau",
        "dimensions":"Dimensions", "weight":"Poids unitaire", "intended":"Utilisation prévue",
        "packaging":"Niveau d’emballage", "components":"Composition de l’emballage",
        "representative":"Mandataire du fabricant", "destination":"État membre de destination",
        "operator":"Rôle de l’opérateur économique", "spec_name":"Nom",
        "address":"Adresse", "number":"Numéro", "intervention":"Intervention",
        "certificate":"Certificat", "certificate_date":"Date du certificat",
        "evidence_sha":"Preuve SHA-256", "reviewer":"Vérificateur",
    },
}
