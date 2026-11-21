"""Evidence-linked multilingual PPWR Annex VIII working declarations.

The eight numbered fields follow Regulation (EU) 2025/40 Annex VIII. Values
are copied from the selected SKU's documented case; missing assertions remain
explicitly pending. All language versions share one immutable case snapshot.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import json
import re

from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml.ns import qn

from .case_workflow import normalize_workspace, component_status
from .file_safety import safe_download_stem

OFFICIAL_PPWR = "https://eur-lex.europa.eu/eli/reg/2025/40/oj/eng"
LANGUAGES = {"zh": "繁體中文", "en": "English", "de": "Deutsch", "fr": "Français"}
WORDS = {
    "zh": {
        "title": "歐盟符合性聲明", "draft": "文件狀態：待核對／未簽署",
        "fields": [
            "1. 包裝唯一識別編號",
            "2. 製造商名稱與地址及適用時之授權代表",
            "3. 本聲明由製造商負單獨責任簽發",
            "4. 聲明標的與可追溯的包裝描述",
            "5. 適用歐盟調和法規及符合性資料",
            "6. 所採用之協調標準、共通規範或技術規格",
            "7. 如適用，公告機構、執行工作與證書",
            "8. 其他資訊",
        ],
        "responsibility": "本聲明由製造商負單獨責任簽發。",
        "pending": "【待核對】", "none": "【尚未提供】",
        "review": "適用條款與相關佐證：待完成逐項覆核。",
        "standards": "標準與技術規格索引：待補登。",
        "notified": "公告機構適用性及證書資料：待確認。",
        "signed": "代表下列製造商簽署", "place": "簽署地點與日期",
        "signature": "姓名／職稱／簽名", "source": "原始文件",
        "material": "材質", "weight": "單件重量", "dimensions": "尺寸",
        "use": "用途", "level": "包裝層級", "components": "組件",
        "evidence": "已覆核證據索引", "destination": "歐盟目的地",
        "date": "預計供應市場日期", "scope": "核對項目",
        "fingerprint": "資料版本指紋",
        "law": "法規來源", "missing": "資料狀態",
        "manufacturer": "製造商", "sku": "產品料號",
    },
    "en": {
        "title": "EU Declaration of Conformity", "draft": "Document status: pre-signature review; unsigned",
        "fields": [
            "1. No. (unique identification of the packaging)",
            "2. Manufacturer name and address; authorised representative where applicable",
            "3. Declaration issued under sole responsibility of the manufacturer",
            "4. Object of the declaration and traceable packaging description",
            "5. Relevant Union harmonisation legislation and conformity evidence",
            "6. Harmonised standards, common specifications or other technical specifications",
            "7. Notified body, intervention and certificates, where applicable",
            "8. Additional information",
        ],
        "responsibility": "This declaration of conformity is issued under the sole responsibility of the manufacturer.",
        "pending": "[PENDING REVIEW]", "none": "[NOT PROVIDED]",
        "review": "Applicable provisions and supporting evidence: pending case-level review.",
        "standards": "Standards and technical specifications: to be recorded.",
        "notified": "Notified-body applicability and certificate details: to be checked.",
        "signed": "Signed for and on behalf of", "place": "Place and date of issue",
        "signature": "Name / function / signature", "source": "Source document",
        "material": "Material", "weight": "Unit weight", "dimensions": "Dimensions",
        "use": "Intended use", "level": "Packaging level", "components": "Components",
        "evidence": "Reviewed evidence references", "destination": "EU destination",
        "date": "Intended placing-on-market date", "scope": "Outstanding checks",
        "fingerprint": "Case snapshot fingerprint",
        "law": "Legal source", "missing": "Data status",
        "manufacturer": "Manufacturer", "sku": "Product SKU",
    },
    "de": {
        "title": "EU-Konformitätserklärung", "draft": "Dokumentstatus: in Prüfung / nicht unterzeichnet",
        "fields": [
            "1. Nr. (eindeutige Kennzeichnung der Verpackung)",
            "2. Name und Anschrift des Herstellers sowie ggf. seines Bevollmächtigten",
            "3. Erklärung in alleiniger Verantwortung des Herstellers",
            "4. Gegenstand der Erklärung und rückverfolgbare Verpackungsbeschreibung",
            "5. Einschlägige Harmonisierungsrechtsvorschriften der Union und Nachweise",
            "6. Harmonisierte Normen, gemeinsame Spezifikationen oder andere technische Spezifikationen",
            "7. Ggf. notifizierte Stelle, Tätigkeit und Bescheinigungen",
            "8. Zusätzliche Angaben",
        ],
        "responsibility": "Diese Konformitätserklärung wird in alleiniger Verantwortung des Herstellers ausgestellt.",
        "pending": "[PRÜFUNG AUSSTEHEND]", "none": "[NICHT VORHANDEN]",
        "review": "Anwendbare Vorschriften und Nachweise: Prüfung des Einzelfalls ausstehend.",
        "standards": "Normen und technische Spezifikationen: noch einzutragen.",
        "notified": "Anwendbarkeit einer notifizierten Stelle und Bescheinigungen: zu prüfen.",
        "signed": "Unterzeichnet für und im Namen von", "place": "Ort und Datum der Ausstellung",
        "signature": "Name / Funktion / Unterschrift", "source": "Quelldokument",
        "material": "Material", "weight": "Stückgewicht", "dimensions": "Abmessungen",
        "use": "Verwendungszweck", "level": "Verpackungsebene", "components": "Bestandteile",
        "evidence": "Geprüfte Nachweise", "destination": "EU-Zielland",
        "date": "Geplanter Zeitpunkt des Inverkehrbringens", "scope": "Offene Prüfpunkte",
        "fingerprint": "Fingerabdruck des Datenstands",
        "law": "Rechtsquelle", "missing": "Datenstatus",
        "manufacturer": "Hersteller", "sku": "Artikelnummer",
    },
    "fr": {
        "title": "Déclaration UE de conformité", "draft": "Statut : en cours de vérification / non signée",
        "fields": [
            "1. Numéro (identification unique de l'emballage)",
            "2. Nom et adresse du fabricant et, le cas échéant, de son mandataire",
            "3. Déclaration établie sous la seule responsabilité du fabricant",
            "4. Objet de la déclaration et description traçable de l'emballage",
            "5. Législation d'harmonisation de l'Union applicable et justificatifs",
            "6. Normes harmonisées, spécifications communes ou autres spécifications techniques",
            "7. Le cas échéant, organisme notifié, intervention et certificats",
            "8. Informations complémentaires",
        ],
        "responsibility": "La présente déclaration de conformité est établie sous la seule responsabilité du fabricant.",
        "pending": "[VÉRIFICATION EN ATTENTE]", "none": "[NON FOURNI]",
        "review": "Dispositions applicables et justificatifs : examen du dossier en attente.",
        "standards": "Normes et spécifications techniques : à renseigner.",
        "notified": "Applicabilité d'un organisme notifié et certificats : à vérifier.",
        "signed": "Signé par et au nom de", "place": "Lieu et date d'émission",
        "signature": "Nom / fonction / signature", "source": "Document source",
        "material": "Matériau", "weight": "Poids unitaire", "dimensions": "Dimensions",
        "use": "Utilisation prévue", "level": "Niveau d'emballage", "components": "Composants",
        "evidence": "Références des preuves vérifiées", "destination": "État membre de destination",
        "date": "Date prévue de mise sur le marché", "scope": "Points à examiner",
        "fingerprint": "Empreinte du dossier",
        "law": "Source juridique", "missing": "État des données",
        "manufacturer": "Fabricant", "sku": "Référence SKU",
    },
}
_FILE_SHA = re.compile(r"^[0-9a-f]{64}$")
_PEND = ("[待確認]", "[未提供]", "[人工修正待佐證]", "TO BE CONFIRMED")


def _value(raw: object) -> str:
    result = str(raw or "").strip()
    return "" if any(token in result.upper() for token in _PEND) else result[:500]


def _linked_evidence(context: dict, product, known_shas: set[str] | None = None) -> list[dict]:
    workspace = normalize_workspace(context.get("workflow"))
    sku = str(getattr(product, "sku", "")).strip().upper()
    good = []
    for row in workspace["evidence"]:
        if row.get("status") != "已人工核對" or not row.get("reviewer"):
            continue
        item_sku = str(row.get("sku") or "").strip().upper()
        if item_sku != sku:
            continue
        due = str(row.get("valid_until") or "").strip()
        if due:
            try:
                if date.fromisoformat(due) < date.today():
                    continue
            except ValueError:
                continue
        document = _value(row.get("document"))
        proof_sha = str(row.get("source_sha") or "").strip().lower()
        if not document or not _FILE_SHA.fullmatch(proof_sha):
            continue
        if known_shas is not None and proof_sha not in known_shas:
            continue
        good.append({
            "document": document,
            "report_id": _value(row.get("report_id")),
            "sku": item_sku or sku,
            "source_sha": proof_sha,
            "reviewer": _value(row.get("reviewer")),
            "type": _value(row.get("type")),
        })
    return good[:50]


def inspect_case(product, analysis, context: dict | None, known_shas: set[str] | None = None) -> dict:
    """Prepare reproducible completeness checks; never calculate a legal pass rate."""
    ctx = context if isinstance(context, dict) else {}
    workspace = normalize_workspace(ctx.get("workflow"))
    try:
        market_date_valid = bool(ctx.get("market_date")) and bool(date.fromisoformat(
            str(ctx["market_date"]).strip()
        ))
    except (ValueError, TypeError):
        market_date_valid = False
    correction_notes = getattr(product, "notes", []) or []
    corrections_checked = not any("人工修正" in str(item) for item in correction_notes)
    requirements = [
        ("SKU 與商品名稱", bool(_value(getattr(product, "sku", "")) and _value(getattr(product, "name", "")))),
        ("製造商管控的包裝唯一識別碼", bool(_value(ctx.get("packaging_identifier")))),
        ("原始文件與 SHA-256", bool(
            _FILE_SHA.fullmatch(str(getattr(analysis, "sha256", "")).lower()) and
            _value(getattr(analysis, "filename", ""))
        )),
        ("歐盟市場範圍", ctx.get("market", "EU") == "EU" and ctx.get("target") == "yes"),
        ("包裝法律分類", ctx.get("is_packaging") == "yes" and
            bool(_value(ctx.get("packaging_level")) or _value(ctx.get("classification_reason")))),
        ("法定製造商及完整地址", bool(workspace["manufacturer"] and workspace["manufacturer_address"])),
        ("供應市場日期、目的國與交易角色", bool(
            market_date_valid and _value(ctx.get("eu_state")) and _value(ctx.get("actor"))
        )),
        ("人工修改欄位與來源核對", corrections_checked),
        ("商品材質與預定用途", bool(
            _value(getattr(product, "material", "")) and
            (_value(ctx.get("intended_use")) or _value(getattr(product, "intended_use", "")))
        )),
        ("包裝 BOM 組件及重量", bool(
            workspace["components"] and
            all(component_status(c) == "數值已填，待人工核對" for c in workspace["components"])
        )),
    ]
    linked = _linked_evidence(ctx, product, known_shas)
    requirements.append(("可追溯的人工核對證據", bool(linked)))
    requirements.append(("符合性聲明編號", bool(_value(ctx.get("declaration_reference")))))
    if ctx.get("food_contact") == "yes":
        supporting = any(
            x["type"] in ("食品接觸 DoC", "遷移測試", "物質／PFAS")
            for x in linked
        )
        requirements.append(("食品接觸材料支持文件", supporting))
    checks = [{"subject": label, "state": "資料已登錄" if ok else "待補／待覆核"}
              for label, ok in requirements]
    return {
        "checks": checks,
        "pending": [item["subject"] for item in checks if item["state"] != "資料已登錄"],
        "linked_evidence": linked,
        "source_sha": str(getattr(analysis, "sha256", "") or ""),
        "sku": str(getattr(product, "sku", "")),
        "document_state": "待簽署前核對",
    }


def _snapshot(product, analysis, context: dict, review: dict) -> dict:
    workspace = normalize_workspace(context.get("workflow"))
    return {
        "sku": _value(getattr(product, "sku", "")),
        "declaration_reference": _value(context.get("declaration_reference")),
        "packaging_identifier": _value(context.get("packaging_identifier")),
        "name": _value(getattr(product, "name", "")),
        "material": _value(getattr(product, "material", "")),
        "weight": _value(getattr(product, "weight", "")),
        "dimensions": _value(getattr(product, "dimensions", "")),
        "intended_use": _value(context.get("intended_use")) or _value(getattr(product, "intended_use", "")),
        "source_document": _value(getattr(analysis, "filename", "")),
        "source_page": getattr(product, "page", ""),
        "source_sha256": review["source_sha"],
        "market": context.get("market", "EU"),
        "destination_member_state": _value(context.get("eu_state")),
        "market_date": _value(context.get("market_date")),
        "actor": _value(context.get("actor")),
        "packaging_level": _value(context.get("packaging_level")),
        "manufacturer": workspace["manufacturer"],
        "manufacturer_address": workspace["manufacturer_address"],
        "components": [{
            "name": _value(c.get("name")), "material": _value(c.get("material")),
            "weight_g": _value(c.get("weight_g")), "batch": _value(c.get("batch")),
            "supplier": _value(c.get("supplier")),
        } for c in workspace["components"]],
        "evidence": review["linked_evidence"],
        "outstanding": review["pending"],
        "approved_signature": False,
        "legal_source": OFFICIAL_PPWR,
    }


def _signature_draft(document: Document, words: dict):
    document.add_paragraph(
        words["signed"] + ": " + words["pending"] + "\n" +
        words["place"] + ": " + words["pending"] + "\n" +
        words["signature"] + ": " + words["pending"]
    )


def _write_declaration(snapshot: dict, locale: str, fingerprint: str) -> bytes:
    words = WORDS[locale]
    pending = words["pending"]
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(1.85)
    section.bottom_margin = Cm(1.75)
    section.left_margin = Cm(2)
    section.right_margin = Cm(2)
    sty = doc.styles["Normal"]
    sty.font.name = "Noto Sans CJK TC" if locale == "zh" else "Arial"
    sty.font.size = Pt(10)
    sty.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Noto Sans CJK TC")
    title = doc.add_heading(words["title"], 0)
    title.runs[0].font.size = Pt(17)
    status = doc.add_paragraph(words["draft"])
    status.runs[0].bold = True
    status.runs[0].font.color.rgb = RGBColor(138, 37, 37)
    doc.add_paragraph("Regulation (EU) 2025/40 | Annex VIII | DoC No.: " +
                      (snapshot["declaration_reference"] or pending) + " | " +
                      words["sku"] + ": " + (snapshot["sku"] or pending))

    maker = snapshot["manufacturer"] or pending
    address = snapshot["manufacturer_address"] or pending
    component_summary = "; ".join(
        "/".join(filter(None, (row["name"], row["material"], row["weight_g"] + " g"
                               if row["weight_g"] else "", row["batch"])))
        for row in snapshot["components"][:30]
    ) or pending
    product_detail = "; ".join([
        snapshot["name"] or pending,
        words["sku"] + ": " + (snapshot["sku"] or pending),
        words["material"] + ": " + (snapshot["material"] or pending),
        words["dimensions"] + ": " + (snapshot["dimensions"] or pending),
        words["weight"] + ": " + (snapshot["weight"] or pending),
        words["use"] + ": " + (snapshot["intended_use"] or pending),
        words["level"] + ": " + (snapshot["packaging_level"] or pending),
        words["components"] + ": " + component_summary,
    ])
    evidence_refs = "; ".join(
        x["document"] + ("/" + x["report_id"] if x["report_id"] else "") +
        " (SHA-256: " + x["source_sha"] + ")"
        for x in snapshot["evidence"]
    ) or pending
    other = "\n".join([
        words["destination"] + ": " + (snapshot["destination_member_state"] or pending),
        words["date"] + ": " + (snapshot["market_date"] or pending),
        words["source"] + ": " + (snapshot["source_document"] or pending) +
        ", p. " + str(snapshot["source_page"]) + ", SHA-256: " + (snapshot["source_sha256"] or pending),
        words["evidence"] + ": " + evidence_refs,
        words["scope"] + ": " + (", ".join(snapshot["outstanding"]) if snapshot["outstanding"] else pending),
        words["fingerprint"] + ": " + fingerprint,
        words["law"] + ": " + OFFICIAL_PPWR,
    ])
    values = [
        snapshot["packaging_identifier"] or pending,
        maker + "\n" + address,
        words["responsibility"],
        product_detail,
        "Regulation (EU) 2025/40\n" + pending + " " + words["review"],
        pending + " " + words["standards"],
        pending + " " + words["notified"],
        other,
    ]
    for label, value in zip(words["fields"], values):
        heading = doc.add_paragraph()
        heading.paragraph_format.space_before = Pt(9)
        run = heading.add_run(label)
        run.bold = True
        para = doc.add_paragraph()
        sections = value.split(pending)
        for index, section_text in enumerate(sections):
            if index:
                flag = para.add_run(pending)
                flag.font.color.rgb = RGBColor(176, 26, 26)
                flag.bold = True
            if section_text:
                para.add_run(section_text)
    _signature_draft(doc, words)
    doc.core_properties.title = words["title"] + " — UNSIGNED — " + snapshot["sku"]
    doc.core_properties.author = "PackProof"
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def multilingual_package(product, analysis, context: dict, languages: list[str] | tuple[str, ...],
                         known_shas: set[str] | None = None) -> tuple[bytes, dict]:
    """Generate language-consistent, traceable unsigned Annex VIII drafts and JSON manifest."""
    languages = list(dict.fromkeys(languages))
    if not languages or any(lang not in LANGUAGES for lang in languages):
        raise ValueError("請至少選擇一種支援的文件語言。")
    ctx = context if isinstance(context, dict) else {}
    if ctx.get("market", "EU") != "EU":
        raise ValueError("本功能目前支援歐盟 Annex VIII；其他目的市場請使用各國預審文件。")
    review = inspect_case(product, analysis, ctx, known_shas)
    snapshot = _snapshot(product, analysis, ctx, review)
    canonical = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    fingerprint = sha256(canonical.encode("utf-8")).hexdigest()
    manifest = {
        "document_type": "PPWR Annex VIII / unsigned pre-signature declaration",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "languages": languages,
        "case_fingerprint_sha256": fingerprint,
        "source_sha256": review["source_sha"],
        "sku": snapshot["sku"],
        "validation": review["checks"],
        "verified_source_references": review["linked_evidence"],
        "snapshot": snapshot,
    }
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        for lang in languages:
            name = safe_download_stem(snapshot["sku"] or "PRODUCT")
            archive.writestr(
                f"{name}_AnnexVIII_UNSIGNED_{lang}.docx",
                _write_declaration(snapshot, lang, fingerprint)
            )
        archive.writestr("PackProof_case_manifest.json",
                         json.dumps(manifest, ensure_ascii=False, indent=2))
    return stream.getvalue(), manifest
