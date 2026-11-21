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
from .ppwr_official_models import ANNEX_VIII, ARTICLE_RULES, OFFICIAL_LANG_URL, VALUE_LABELS, language_check
from .file_safety import safe_download_stem

OFFICIAL_PPWR = "https://eur-lex.europa.eu/eli/reg/2025/40/oj/eng"
LANGUAGES = {"zh": "繁體中文", "en": "English", "de": "Deutsch", "fr": "Français"}
_FILE_SHA = re.compile(r"^[0-9a-f]{64}$")
_PEND = ("[待確認]", "[未提供]", "[人工修正待佐證]", "TO BE CONFIRMED")


def _value(raw: object) -> str:
    result = str(raw or "").strip()
    return "" if any(token in result.upper() for token in _PEND) else result[:500]


def _linked_evidence(context: dict, product, known_shas: set[str] | None = None) -> list[dict]:
    """Include only an exact-SKU reviewed upload with a real matching SHA.

    known_shas=None is a conservative offline mode: source existence cannot be
    independently checked, so evidence is not promoted to a verified reference.
    """
    workspace = normalize_workspace(context.get("workflow"))
    sku = str(getattr(product, "sku", "") or "").strip().upper()
    good = []
    available = {str(x).lower() for x in known_shas} if known_shas is not None else set()
    for record in workspace["evidence"]:
        if not isinstance(record, dict):
            continue
        if record.get("status") != "已人工核對" or not _value(record.get("reviewer")):
            continue
        record_sku = str(record.get("sku") or "").strip().upper()
        if not sku or record_sku != sku:
            continue
        date_due = str(record.get("valid_until") or "").strip()
        if date_due:
            try:
                if date.fromisoformat(date_due) < date.today():
                    continue
            except ValueError:
                continue
        source_hash = str(record.get("source_sha") or "").strip().lower()
        source_name = _value(record.get("document"))
        if (not source_name or not _FILE_SHA.fullmatch(source_hash) or
                source_hash not in available):
            continue
        raw_codes = record.get("rule_codes") or []
        if isinstance(raw_codes, str):
            raw_codes = raw_codes.split(",")
        codes = [str(code).strip().upper() for code in raw_codes] if isinstance(raw_codes, list) else []
        good.append({
            "document": source_name,
            "report_id": _value(record.get("report_id")),
            "sku": sku,
            "batch": _value(record.get("batch")),
            "source_sha": source_hash,
            "reviewer": _value(record.get("reviewer")),
            "type": _value(record.get("type")),
            "rule_codes": codes,
            "valid_until": date_due,
        })
    return good[:50]


def _reviewed_reference(raw: object, linked: list[dict]) -> dict | None:
    """Validate an optional legal/standard citation before promoting it to the DoC."""
    if not isinstance(raw, dict):
        return None
    citation = _value(raw.get("reference"))
    reviewer = _value(raw.get("reviewer"))
    ref_sha = str(raw.get("evidence_sha") or "").strip().lower()
    if (not citation or not reviewer or raw.get("status") != "已人工核對"
            or not _FILE_SHA.fullmatch(ref_sha)):
        return None
    evidence = next((item for item in linked if item["source_sha"] == ref_sha), None)
    if evidence is None:
        return None
    return {"reference": citation, "reviewer": reviewer,
            "evidence_sha": ref_sha, "evidence_document": evidence["document"],
            "report_id": evidence["report_id"]}


def _reviewed_references(records: object, linked: list[dict],
                         require_publication: bool = False) -> list[dict]:
    if isinstance(records, dict):
        records = [records]
    if not isinstance(records, list):
        return []
    verified = []
    seen = set()
    for raw in records[:30]:
        found = _reviewed_reference(raw, linked)
        if found and require_publication:
            publication = _value(raw.get("publication_reference"))
            if not publication:
                continue
            found["publication_reference"] = publication
        if found:
            marker = (found["reference"], found["evidence_sha"])
            if marker not in seen:
                verified.append(found)
                seen.add(marker)
    return verified


def _notified_body_record(raw: object, linked: list[dict]) -> dict:
    """Never generate a notified-body identity/certificate from a guess."""
    if not isinstance(raw, dict):
        return {"decision": "pending"}
    reviewer = _value(raw.get("reviewer"))
    if raw.get("decision") == "not_applicable":
        reason = _value(raw.get("reason"))
        if reviewer and reason:
            return {"decision": "not_applicable", "reason": reason, "reviewer": reviewer}
    if raw.get("decision") == "certificate":
        fields = ("name", "address", "number", "intervention", "certificate",
                  "certificate_date")
        record = {key: _value(raw.get(key)) for key in fields}
        proof_sha = str(raw.get("evidence_sha") or "").strip().lower()
        if (reviewer and all(record.values()) and _FILE_SHA.fullmatch(proof_sha)
                and any(item["source_sha"] == proof_sha for item in linked)):
            return {"decision": "certificate", **record,
                    "evidence_sha": proof_sha, "reviewer": reviewer}
    return {"decision": "pending"}


def _article_matrix(linked: list[dict], context: dict) -> list[dict]:
    """Evidence crosswalk for Articles 5–12; no automatic compliance approval."""
    # Stage data is already date-aware and preserves conditional deadlines.
    from dataclasses import asdict
    from .legal import CaseContext
    from .ppwr_review import staged_requirements
    keys = CaseContext.__dataclass_fields__
    legal_context = CaseContext(**{key: val for key, val in context.items() if key in keys})
    stage_rows = staged_requirements(legal_context)
    stage_by_code = {str(row["code"]).upper(): row for row in stage_rows}
    matrix = []
    for article, (topic, codes) in ARTICLE_RULES.items():
        matched = [
            {"document": ev["document"], "report_id": ev["report_id"],
             "source_sha": ev["source_sha"], "reviewer": ev["reviewer"],
             "rule_codes": [key for key in ev["rule_codes"] if key in codes]}
            for ev in linked if any(key in codes for key in ev["rule_codes"])
        ]
        stage = [stage_by_code[code]["status"] for code in codes if code in stage_by_code]
        matrix.append({
            "article": article, "topic": topic,
            "regulation": "Regulation (EU) 2025/40",
            "source_url": OFFICIAL_PPWR,
            "applicability": "; ".join(stage) if stage else "適用條件待核對",
            "evidence_status": "有相應已核對文件；條款判斷待確認" if matched
                               else "條款證據待核對",
            "evidence": matched,
            "conformity_asserted": False,
        })
    return matrix


def inspect_case(product, analysis, context: dict | None,
                 known_shas: set[str] | None = None) -> dict:
    """Check recorded case completeness and traceable evidence, not legal conformity."""
    ctx = context if isinstance(context, dict) else {}
    workspace = normalize_workspace(ctx.get("workflow"))
    try:
        market_date_valid = bool(ctx.get("market_date")) and bool(date.fromisoformat(
            str(ctx["market_date"]).strip()))
    except (ValueError, TypeError):
        market_date_valid = False
    correction_notes = getattr(product, "notes", []) or []
    corrections_checked = not any("人工修正" in str(note) for note in correction_notes)
    classification = str(ctx.get("packaging_level") or "")
    requirements = [
        ("SKU 與商品名稱", bool(_value(getattr(product, "sku", "")) and
                           _value(getattr(product, "name", "")))),
        ("製造商管控的包裝唯一識別碼", bool(_value(ctx.get("packaging_identifier")))),
        ("符合性聲明編號", bool(_value(ctx.get("declaration_reference")))),
        ("原始文件與 SHA-256", bool(
            _FILE_SHA.fullmatch(str(getattr(analysis, "sha256", "") or "").lower()) and
            _value(getattr(analysis, "filename", ""))
        )),
        ("歐盟市場範圍", ctx.get("market", "EU") == "EU" and ctx.get("target") == "yes"),
        ("包裝法律分類", ctx.get("is_packaging") == "yes" and
            (classification in ("sales", "grouped", "transport", "service") or
             bool(_value(ctx.get("classification_reason"))))),
        ("法定製造商及完整地址", bool(workspace["manufacturer"] and
                                 workspace["manufacturer_address"])),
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
            all(component_status(component) == "數值已填，待人工核對"
                for component in workspace["components"])
        )),
    ]
    linked = _linked_evidence(ctx, product, known_shas)
    requirements.append(("可追溯的人工核對證據", bool(linked)))
    if ctx.get("food_contact") == "yes":
        requirements.append((
            "食品接觸材料支持文件",
            any(item["type"] in ("食品接觸 DoC", "遷移測試", "物質／PFAS")
                for item in linked)
        ))
    standards = _reviewed_references(ctx.get("applied_standards"), linked)
    acts = _reviewed_references(ctx.get("other_union_acts"), linked,
                                require_publication=True)
    notified = _notified_body_record(ctx.get("notified_body"), linked)
    articles = _article_matrix(linked, ctx)
    requirements.append(("標準與技術規格對照",
                         bool(standards) or str(ctx.get("standards_applicability")) == "none_confirmed"))
    requirements.append(("公告機構適用性核對", notified["decision"] != "pending"))
    requirements.append(("PPWR Articles 5–12 條款佐證",
                         False))  # Evidence links alone never establish a legal conformity finding.
    checks = [{"subject": label, "state": "資料已登錄" if ok else "待補／待覆核"}
              for label, ok in requirements]
    return {
        "checks": checks,
        "pending": [x["subject"] for x in checks if x["state"] != "資料已登錄"],
        "linked_evidence": linked,
        "applied_standards": standards, "other_union_acts": acts,
        "notified_body": notified, "article_matrix": articles,
        "source_sha": str(getattr(analysis, "sha256", "") or ""),
        "sku": str(getattr(product, "sku", "")),
        "document_state": "待簽署前核對",
        "conformity_asserted": False,
    }


def _field_provenance(product) -> dict:
    provenance = {}
    for key, record in (getattr(product, "fields", {}) or {}).items():
        source_sha = _value(getattr(record, "source_sha", ""))
        provenance[key] = {
            "value": _value(getattr(product, key, "")),
            "document": _value(getattr(record, "document", "")),
            "page": getattr(record, "page", 0),
            "quote": _value(getattr(record, "quote", "")),
            "source_sha": source_sha,
        }
    return provenance


def _snapshot(product, analysis, context: dict, review: dict) -> dict:
    workspace = normalize_workspace(context.get("workflow"))
    rep = context.get("authorised_representative") or {}
    if not isinstance(rep, dict):
        rep = {}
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
        "field_provenance": _field_provenance(product),
        "market": context.get("market", "EU"),
        "destination_member_state": _value(context.get("eu_state")),
        "market_date": _value(context.get("market_date")),
        "actor": _value(context.get("actor")),
        "packaging_level": _value(context.get("packaging_level")),
        "manufacturer": workspace["manufacturer"],
        "manufacturer_address": workspace["manufacturer_address"],
        "authorised_representative": {
            "name": _value(rep.get("name")), "address": _value(rep.get("address"))},
        "components": [{
            "name": _value(c.get("name")), "material": _value(c.get("material")),
            "weight_g": _value(c.get("weight_g")), "batch": _value(c.get("batch")),
            "supplier": _value(c.get("supplier"))
        } for c in workspace["components"]],
        "evidence": review["linked_evidence"],
        "article_matrix": review["article_matrix"],
        "applied_standards": review["applied_standards"],
        "other_union_acts": review["other_union_acts"],
        "notified_body": review["notified_body"],
        "outstanding": review["pending"],
        "approved_signature": False,
        "conformity_asserted": False,
        "legal_source": OFFICIAL_PPWR,
    }


def _add_marked(paragraph, text: str, pending: str) -> None:
    """Render explicit pending fields in red, while preserving recorded facts."""
    for index, part in enumerate(str(text).split(pending)):
        if index:
            run = paragraph.add_run(pending)
            run.font.color.rgb = RGBColor(179, 26, 33)
            run.bold = True
        if part:
            paragraph.add_run(part)


def _signature_draft(document: Document, model: dict, snapshot: dict) -> None:
    pending = model["review"]
    value = snapshot.get("manufacturer") or pending
    entries = [value, pending, pending]
    for label, item in zip(model["signature"], entries):
        line = document.add_paragraph()
        line.paragraph_format.space_before = Pt(5)
        line.add_run(label + " ").bold = True
        _add_marked(line, item, pending)
    document.add_paragraph(model["footnote"])


def _notified_value(snapshot: dict, model: dict, labels: dict) -> str:
    record = snapshot["notified_body"]
    if record["decision"] == "not_applicable":
        return model["unused"] + " | " + record["reason"] + " | " + model["reviewer"] + ": " + record["reviewer"]
    if record["decision"] == "certificate":
        return "; ".join(f"{labels[key]}: {record[key]}" for key in
                         ("name", "address", "number", "intervention", "certificate",
                          "certificate_date", "evidence_sha", "reviewer")
                         if key in labels)
    return model["review"] + " " + model["notified"]


def _write_declaration(snapshot: dict, locale: str, fingerprint: str) -> bytes:
    """Render the eight official Annex VIII headings, signoff and footnote only."""
    model = ANNEX_VIII[locale]
    labels = VALUE_LABELS[locale]
    pending = model["review"]
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(1.75)
    section.bottom_margin = Cm(1.75)
    section.left_margin = Cm(2.15)
    section.right_margin = Cm(2.15)
    normal = doc.styles["Normal"]
    normal.font.name = "Noto Sans CJK TC" if locale == "zh" else "Arial"
    normal.font.size = Pt(10)
    normal.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Noto Sans CJK TC")
    doc.add_heading(model["annex"], level=1)
    title = doc.add_heading(model["title"] + " " +
                            (snapshot["declaration_reference"] or pending), level=0)
    title.runs[0].font.size = Pt(16)
    status = doc.add_paragraph(model["unsigned"])
    status.runs[0].bold = True
    status.runs[0].font.color.rgb = RGBColor(158, 32, 32)

    rep = snapshot["authorised_representative"]
    maker = (snapshot["manufacturer"] or pending) + "\n" + (snapshot["manufacturer_address"] or pending)
    if rep["name"] or rep["address"]:
        maker += "\n" + labels["representative"] + ": " + (rep["name"] or pending) + " — " + (rep["address"] or pending)

    component_summary = "; ".join(
        "/".join(filter(None, (row["name"], row["material"],
                               row["weight_g"] + " g" if row["weight_g"] else "",
                               row["batch"])))
        for row in snapshot["components"][:30]
    ) or pending
    material_desc = "; ".join((
        labels["name"] + ": " + (snapshot["name"] or pending),
        labels["sku"] + ": " + (snapshot["sku"] or pending),
        labels["material"] + ": " + (snapshot["material"] or pending),
        labels["dimensions"] + ": " + (snapshot["dimensions"] or pending),
        labels["weight"] + ": " + (snapshot["weight"] or pending),
        labels["intended"] + ": " + (snapshot["intended_use"] or pending),
        labels["packaging"] + ": " + (snapshot["packaging_level"] or pending),
        labels["components"] + ": " + component_summary,
    ))
    legislation = (
        "Regulation (EU) 2025/40 (OJ L, 2025/40, 22.1.2025); "
        "Articles 5–12: " + pending + " " + model["scope"]
    )
    if snapshot["other_union_acts"]:
        legislation += "\n" + "\n".join(
            item["reference"] + " (" + item["publication_reference"] + ") | " +
            item["evidence_document"] + " | SHA-256: " + item["evidence_sha"]
            for item in snapshot["other_union_acts"]
        )

    standards = "\n".join(
        item["reference"] + " | " + item["evidence_document"] +
        " | SHA-256: " + item["evidence_sha"]
        for item in snapshot["applied_standards"]
    ) if snapshot["applied_standards"] else pending + " " + model["standards"]
    body8 = "\n".join([
        labels["sku"] + ": " + (snapshot["sku"] or pending),
        labels["destination"] + ": " + (snapshot["destination_member_state"] or pending),
        labels["operator"] + ": " + (snapshot["actor"] or pending),
        model["date"] + ": " + (snapshot["market_date"] or pending),
        model["source"] + ": " + (snapshot["source_document"] or pending) +
        ", p. " + str(snapshot["source_page"]),
        model["fingerprint"] + ": " + fingerprint,
        model["evidence"] + ": PackProof_case_manifest.json",
    ])
    values = [
        snapshot["packaging_identifier"] or pending,
        maker,
        "",  # Annex VIII point 3 is itself the complete official responsibility statement.
        material_desc,
        legislation,
        standards,
        _notified_value(snapshot, model, labels),
        body8,
    ]
    for index, (label, value) in enumerate(zip(model["fields"], values), 1):
        heading = doc.add_paragraph(style="Heading 2")
        heading.paragraph_format.space_before = Pt(9)
        heading.add_run(f"{index}. {label}")
        if value:
            p = doc.add_paragraph()
            _add_marked(p, value, pending)
    _signature_draft(doc, model, snapshot)
    doc.core_properties.title = model["title"] + " — unsigned — " + snapshot["sku"]
    doc.core_properties.author = "PackProof"
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def _validate_annex_viii_document(blob: bytes, language: str) -> None:
    """Fail closed if any mandatory section/official signature item disappears."""
    model = ANNEX_VIII[language]
    doc = Document(BytesIO(blob))
    paras = [p.text for p in doc.paragraphs]
    full_text = "\n".join(paras)
    if not any(p.strip() == model["annex"] for p in paras):
        raise ValueError("Annex VIII 文件章節不完整")
    positions = [next((i for i, para in enumerate(paras)
                       if para.startswith(f"{number}. {label}")), -1)
                 for number, label in enumerate(model["fields"], 1)]
    if len(positions) != 8 or -1 in positions or positions != sorted(positions):
        raise ValueError("Annex VIII 八項官方欄位未依規定順序產生")
    if not all(sig in full_text for sig in model["signature"]):
        raise ValueError("Annex VIII 簽署區不完整")
    if model["footnote"] not in full_text or model["unsigned"] not in full_text:
        raise ValueError("Annex VIII 編號註記或文件狀態缺漏")


def create_annex_viii_document(language: str, product, analysis=None,
                               context: dict | None = None,
                               known_shas: set[str] | None = None) -> bytes:
    """Single official-model Word file, also used by legacy bilingual exports."""
    if language not in ANNEX_VIII or product is None:
        raise ValueError("請選擇產品及支援的文件語言")
    ctx = context if isinstance(context, dict) else {}
    if ctx.get("market", "EU") != "EU":
        raise ValueError("Annex VIII 文件僅用於歐盟 PPWR 案件")
    review = inspect_case(product, analysis, ctx, known_shas)
    snapshot = _snapshot(product, analysis, ctx, review)
    raw = json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    fingerprint = sha256(raw.encode("utf-8")).hexdigest()
    blob = _write_declaration(snapshot, language, fingerprint)
    _validate_annex_viii_document(blob, language)
    return blob


def multilingual_package(product, analysis, context: dict,
                         languages: list[str] | tuple[str, ...],
                         known_shas: set[str] | None = None) -> tuple[bytes, dict]:
    """Consistent four-language Annex VIII drafts and a clause-level audit manifest."""
    languages = list(dict.fromkeys(languages))
    if not languages or any(lang not in LANGUAGES for lang in languages):
        raise ValueError("請至少選擇一種支援的文件語言。")
    ctx = context if isinstance(context, dict) else {}
    if ctx.get("market", "EU") != "EU":
        raise ValueError("Annex VIII 文件僅用於歐盟 PPWR 案件")
    review = inspect_case(product, analysis, ctx, known_shas)
    snapshot = _snapshot(product, analysis, ctx, review)
    canonical = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    fingerprint = sha256(canonical.encode("utf-8")).hexdigest()
    locale_review = language_check(snapshot["destination_member_state"], languages)
    manifest = {
        "document_type": "Regulation (EU) 2025/40 Annex VIII / unsigned",
        "article_39_source": OFFICIAL_PPWR,
        "model_source_by_language": {
            lang: OFFICIAL_LANG_URL.get(lang, OFFICIAL_PPWR) for lang in languages
        },
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "languages": languages,
        "language_review": locale_review,
        "case_fingerprint_sha256": fingerprint,
        "source_sha256": review["source_sha"],
        "sku": snapshot["sku"],
        "validation": review["checks"],
        "article_5_to_12_crosswalk": review["article_matrix"],
        "verified_source_references": review["linked_evidence"],
        "unverified_or_missing": review["pending"],
        "approved_signature": False,
        "conformity_asserted": False,
        "snapshot": snapshot,
    }
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        for lang in languages:
            name = safe_download_stem(snapshot["sku"] or "PRODUCT")
            docx = _write_declaration(snapshot, lang, fingerprint)
            _validate_annex_viii_document(docx, lang)
            archive.writestr(f"{name}_AnnexVIII_UNSIGNED_{lang}.docx", docx)
        archive.writestr("PackProof_case_manifest.json",
                         json.dumps(manifest, ensure_ascii=False, indent=2))
    return stream.getvalue(), manifest
