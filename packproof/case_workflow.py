"""Manufacturer-oriented case workspace, rule evidence register and client handover.

This module produces *pre-review* working papers and commercial evidence packets.
It never labels a product legally compliant without qualified assessment.
All structured case data lives in the existing per-user pp_contexts JSON payload.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import csv
import json
import re
from dataclasses import dataclass, asdict
from decimal import Decimal, InvalidOperation

from docx import Document
from docx.shared import RGBColor, Cm, Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font

from .legal import CaseContext, evaluate
from .markets import MARKETS, evaluate_market, OFFICIAL_LAWS
from .official_docs import split_annex_documents
from .file_safety import safe_download_stem

MAX_COMPONENTS=30
MAX_EVIDENCE=50
MAX_TASKS=50
TASK_STATES=("待處理","等待供應商","覆核中","已完成")
EVIDENCE_TYPES=("材料規格","組成／BOM","食品接觸 DoC","遷移測試","物質／PFAS","回收性資料",
                "設計／減量","製程／追溯","供應商聲明","其他")
EVIDENCE_STATES=("待取得","已收到待確認","已人工核對")
MARKET_FIELDS=("market","subregion","eu_state","market_date","actor","is_packaging","food_contact","intended_use",
               "packaging_level","integral_part","empty_packaging","annex_i_reference",
               "market_supply_mode","classification_reason")


def blank_workspace()->dict:
    return {"manufacturer":"","manufacturer_address":"","importer":"","customer":"",
            "customer_reference":"","packaging_use":"","components":[],
            "evidence":[], "tasks":[], "quantity_units":0,"report_period":"",
            "epr_role":"","epr_market":""}


def normalize_workspace(source:dict|None)->dict:
    source=source if isinstance(source,dict) else {}
    out=blank_workspace()
    for key in ("manufacturer","manufacturer_address","importer","customer",
                "customer_reference","packaging_use","report_period","epr_role","epr_market"):
        out[key]=str(source.get(key,"") or "").strip()[:250]
    try:
        qty=int(source.get("quantity_units") or 0)
    except (TypeError, ValueError, OverflowError):
        qty=0
    out["quantity_units"]=min(max(qty,0),100_000_000)
    for key,limit in (("components",MAX_COMPONENTS),("evidence",MAX_EVIDENCE),("tasks",MAX_TASKS)):
        raw=source.get(key,[])
        out[key]=[row for row in raw[:limit] if isinstance(row,dict)] if isinstance(raw,list) else []
    return out


def _number(value)->Decimal|None:
    if value in ("",None): return None
    try:
        n=Decimal(str(value))
    except (InvalidOperation,ValueError,TypeError):
        return None
    if not n.is_finite() or n<0 or n>Decimal("10000000"):
        return None
    return n


def component_status(c:dict)->str:
    if not str(c.get("name","")).strip() or not str(c.get("material","")).strip():
        return "待補組件或材質"
    if _number(c.get("weight_g")) is None:
        return "待補單件重量"
    return "數值已填，待人工核對"


def epr_rows(product, context:dict)->list[dict]:
    w=normalize_workspace(context.get("workflow"))
    qty=w["quantity_units"]
    out=[]
    for i,c in enumerate(w["components"],1):
        weight=_number(c.get("weight_g"))
        quantity_g=weight * qty if weight is not None and qty>0 else None
        ratio=_number(c.get("recycled_pct"))
        out.append({"sku":str(product.sku),"market":context.get("market",""),
            "region":context.get("eu_state","") or context.get("subregion",""),
            "period":w["report_period"],"component":str(c.get("name",""))[:120],
            "material":str(c.get("material",""))[:80],
            "packaging_level":str(c.get("packaging_level") or context.get("packaging_level") or "unknown"),
            "supplier":str(c.get("supplier",""))[:120],
            "batch":str(c.get("batch",""))[:120],
            "recycled_pct_claim":float(ratio) if ratio is not None and ratio<=100 else None,
            "recycled_evidence_ref":str(c.get("recycled_evidence",""))[:120],
            "design_assessment_ref":str(c.get("design_assessment",""))[:120],
            "unit_weight_g":float(weight) if weight is not None else None,
            "units_supplied":qty,
            "total_weight_kg":float(quantity_g/Decimal(1000)) if quantity_g is not None else None,
            "operator_role":w["epr_role"],"status":component_status(c)})
    return out


def check_items(product, context:dict)->list[dict]:
    """Conservative per-clause evidence checklist; not an automated legal determination."""
    market=context.get("market","EU")
    w=normalize_workspace(context.get("workflow"))
    records={str(r.get("id","")):r for r in w["evidence"]}
    items=[]
    for key,label,action in (
        ("MANUFACTURER","法定製造商與地址","確認法定製造商及完整地址"),
        ("DESTINATION","出口目的市場、交易角色及日期","核對目的市場、責任主體與上市時間"),
        ("COMPONENTS","組件 BOM、材質與重量","逐一確認各材料層與組件重量"),
    ):
        has=(bool(w["manufacturer"] and w["manufacturer_address"]) if key=="MANUFACTURER"
             else bool(context.get("market_date") and context.get("actor")) if key=="DESTINATION"
             else bool(w["components"]) and all(component_status(c)=="數值已填，待人工核對"
                                               for c in w["components"]))
        items.append({"code":key,"law":"文件及交易基本資料","reference":"",
                     "subject":label,"status":"已填資料待覆核" if has else "待補資料",
                     "evidence":[],"action":action,"legal_url":""})
    if market=="EU":
        ctx=CaseContext(**{k:v for k,v in context.items() if k in CaseContext.__dataclass_fields__})
        findings=evaluate(product,ctx)
    else:
        findings=evaluate_market(product,market,context)
    for f in findings:
        if f.code.startswith("DATA-"):continue
        def associated(row):
            sku=str(row.get("sku","")).strip().upper()
            if sku and sku!=str(product.sku).strip().upper():
                return False
            due=str(row.get("valid_until","")).strip()
            if due:
                try:
                    if date.fromisoformat(due)<date.today():
                        return False
                except ValueError:
                    return False
            return True
        linked=[r for r in records.values()
                if f.code in r.get("rule_codes",[]) and r.get("status")=="已人工核對"
                and r.get("document") and r.get("reviewer") and associated(r)]
        pending=[r for r in records.values() if f.code in r.get("rule_codes",[])]
        status=("已人工核對文件，下一步確認適用條款與產品版本" if linked else
                "文件已收到／SKU 或效期待查核" if pending else "缺少對應證據或適用性待確認")
        items.append({"code":f.code,"law":f.law,
                      "reference":f.law,
                      "subject":f.subject,"status":status,
                      "evidence":[r.get("document","") for r in linked],
                      "action":f.action,"legal_url":f.legal_url})
    # For EU FCM plastic, the finding must show the plastics DoC evidence gap.
    return items


def readiness(product, context:dict)->dict:
    w=normalize_workspace(context.get("workflow"))
    checks=check_items(product,context)
    missing=[row["subject"] for row in checks
             if row["status"] in ("待補資料","缺少對應證據或適用性待確認")]
    unresolved=[r for r in w["tasks"] if r.get("status")!="已完成"]
    if context.get("market")=="EU" and context.get("food_contact")=="yes" and not w["evidence"]:
        missing.append("食品接觸材料支持文件與供應商聲明")
    return {"state":"待補資料／待覆核" if missing or unresolved else "資料已整理待法律覆核",
            "missing":missing,"open_tasks":len(unresolved),"items":checks}



def _report_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    """Compact, monochrome tables for traceable case evidence."""
    if not rows:
        return
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.autofit = True
    for j, title in enumerate(headers):
        table.rows[0].cells[j].text = title
    trpr = table.rows[0]._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    trpr.append(repeat)
    for row in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, row):
            cell.text = str(value or "—")[:650]
    for i, row in enumerate(table.rows):
        for cell in row.cells:
            tcpr = cell._tc.get_or_add_tcPr()
            shade = OxmlElement("w:shd")
            shade.set(qn("w:fill"), "EAEAEA" if i == 0 else ("F7F7F7" if i % 2 == 0 else "FFFFFF"))
            tcpr.append(shade)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(1)
                paragraph.paragraph_format.space_before = Pt(1)
                for run in paragraph.runs:
                    run.font.name = "Noto Sans CJK TC"
                    run.font.size = Pt(8.5)
                    run.bold = i == 0
    doc.add_paragraph().paragraph_format.space_after = Pt(1)


def _evidence_register(doc: Document, context: dict, english: bool = False) -> None:
    w = normalize_workspace(context.get("workflow"))
    doc.add_heading("Supporting document register" if english else "供應商文件與檢測證據索引", 1)
    headers = (["Evidence / document", "SKU / batch", "Version / expiry", "Review status / reviewer"]
               if english else ["證據類別／文件", "適用 SKU／批次", "版本／有效日期", "審查狀態／覆核人"])
    rows = []
    for ev in w["evidence"]:
        rows.append([
            str(ev.get("type") or ("Evidence" if english else "其他")) + "｜" +
            str(ev.get("document") or ev.get("report_id") or "—"),
            str(ev.get("sku") or "—") + "／" + str(ev.get("batch") or "—"),
            str(ev.get("version") or "—") + "／" + str(ev.get("valid_until") or "—"),
            str(ev.get("status") or "—") + "／" + str(ev.get("reviewer") or "—"),
        ])
    if not rows:
        rows = [["Pending" if english else "待補文件", "—", "—", "—"]]
    _report_table(doc, headers, rows)
    # Source fingerprint / report ID remain visible in the file for independent retrieval.
    for ev in w["evidence"]:
        sha = str(ev.get("source_sha") or "").strip()
        rid = str(ev.get("report_id") or ev.get("document") or "").strip()
        if sha:
            doc.add_paragraph(("Source SHA-256: " if english else "來源檔案 SHA-256：")
                              + rid + "｜" + sha)


def _task_register(doc: Document, context: dict, english: bool = False) -> None:
    w = normalize_workspace(context.get("workflow"))
    doc.add_heading("Follow-up responsibilities" if english else "補件與改善追蹤", 1)
    rows = [[str(task.get("title") or "—"), str(task.get("owner") or "—"),
             str(task.get("due_date") or "—"), str(task.get("status") or "—")]
            for task in w["tasks"]]
    _report_table(doc,
                  ["Action", "Owner", "Due", "Status"] if english
                  else ["待辦事項", "負責人", "預定完成日", "處理狀態"],
                  rows or [["—", "—", "—", "—"]])


def _product_specs(doc: Document, product, english: bool = False) -> None:
    fields = [("material", "Material" if english else "材質／組成"),
              ("dimensions", "Dimensions" if english else "尺寸"),
              ("weight", "Unit weight" if english else "單件重量"),
              ("capacity", "Capacity" if english else "容量"),
              ("packing", "Pack size" if english else "包裝數量"),
              ("intended_use", "Intended use" if english else "預定用途"),
              ("properties", "Claims" if english else "性能／商業宣稱")]
    citations = getattr(product, "fields", {}) or {}
    rows = []
    for field, label in fields:
        original = citations.get(field) if hasattr(citations, "get") else None
        quote = str(getattr(original, "quote", "") or "").strip()
        page = getattr(original, "page", "") if original else ""
        trace = (("p. " if english else "第 ") + str(page) +
                 ("" if english else " 頁") + "｜" + quote[:110]) if quote else (
                 "Source pending" if english else "待補來源引文")
        rows.append([label, str(getattr(product, field, "") or "—"), trace])
    _report_table(doc,
                  ["Field", "Recorded value", "Source quotation"] if english
                  else ["規格項目", "登錄內容", "來源引文"],
                  rows)


def _format_report(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin, section.bottom_margin = Cm(1.85), Cm(1.85)
    section.left_margin, section.right_margin = Cm(1.9), Cm(1.9)
    normal = doc.styles["Normal"]
    normal.font.name = "Noto Sans CJK TC"
    normal.font.size = Pt(9.5)
    normal.paragraph_format.space_after = Pt(4)
    normal.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Noto Sans CJK TC")
    for name in ("Heading 1", "Heading 2"):
        style = doc.styles[name]
        style.font.name = "Noto Sans CJK TC"
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.font.size = Pt(12 if name == "Heading 1" else 10)


def _styled_doc(title:str,product,context:dict,recipient:str)->Document:
    w=normalize_workspace(context.get("workflow"))
    doc=Document()
    _format_report(doc)
    doc.add_heading(title,0)
    doc.add_paragraph("文件用途："+recipient)
    doc.add_paragraph("編製日期："+date.today().isoformat())
    doc.add_paragraph("SKU："+str(product.sku)+"　品名："+str(product.name))
    doc.add_paragraph("目的市場："+(w["epr_market"] or MARKETS.get(context.get("market"),"其他"))+
                      "　地區："+str(context.get("eu_state") or context.get("subregion") or "待確認"))
    doc.add_paragraph("責任製造商："+(w["manufacturer"] or "[待確認]"))
    doc.add_paragraph("製造商地址："+(w["manufacturer_address"] or "[待確認]"))
    doc.add_paragraph("交易角色："+(context.get("actor") or "[待確認]"))
    doc.add_paragraph("進口商："+(w["importer"] or "[待確認]"))
    doc.add_paragraph("客戶："+(w["customer"] or "[待確認]"))
    doc.add_paragraph("供貨／上市日期："+(context.get("market_date") or "[待確認]"))
    doc.add_paragraph("預定用途："+(context.get("intended_use") or product.intended_use or "[待確認]"))
    return doc


def _append_bom(doc:Document,context:dict):
    w = normalize_workspace(context.get("workflow"))
    doc.add_heading("包裝組件及材料明細（BOM）", 1)
    rows = []
    for component in w["components"]:
        rows.append([
            str(component.get("name") or "—"),
            str(component.get("material") or "—"),
            str(component.get("weight_g") or "—"),
            str(component.get("supplier") or "—"),
            str(component.get("batch") or "—"),
            component_status(component),
        ])
    _report_table(doc, ["組件", "材質", "重量 g／件", "供應商", "批次", "資料狀態"],
                  rows or [["待補", "—", "—", "—", "—", "尚未建立 BOM"]])



def _doc_bytes(doc:Document)->bytes:
    stream=BytesIO()
    doc.save(stream)
    return stream.getvalue()


def internal_review(product,context:dict)->bytes:
    status = readiness(product, context)
    doc = _styled_doc("PackProof｜內部包裝法遵預審與補件工作底稿",
                      product, context, "品保／法遵／出口業務")
    doc.add_heading("案件狀態：" + status["state"], 1)
    doc.add_heading("產品規格與可追溯來源", 1)
    _product_specs(doc, product)
    _append_bom(doc, context)
    doc.add_heading("逐項法規／證據查核矩陣", 1)
    entries = []
    for item in status["items"]:
        linked = "、".join(str(v) for v in item.get("evidence", [])) or "待核對"
        legal = str(item.get("law") or "待確認")
        if item.get("legal_url"):
            legal += "\n" + str(item["legal_url"])
        entries.append([
            str(item.get("code") or "—") + "｜" + str(item.get("subject") or "—"),
            legal + "\\n證據：" + linked,
            str(item.get("status") or "—"),
            str(item.get("action") or "—"),
        ])
    _report_table(doc, ["查核項目", "適用依據／證據", "目前狀態", "後續處理"], entries)
    _evidence_register(doc, context)
    _task_register(doc, context)
    return _doc_bytes(doc)



def customer_packet(product,context:dict)->bytes:
    doc = _styled_doc("PackProof｜出口客戶包裝技術資料包", product, context,
                      "客戶採購／品保")
    doc.add_heading("產品規格與文件來源", 1)
    _product_specs(doc, product)
    _append_bom(doc, context)
    _evidence_register(doc, context)
    w = normalize_workspace(context.get("workflow"))
    categories = "、".join(str(item.get("type") or "其他") for item in w["evidence"])
    doc.add_paragraph("證據類型：" + (categories or "待補") +
                      "；本資料包不包含檢測報告原始附件，請依文件索引調閱。")
    _task_register(doc, context)
    return _doc_bytes(doc)



def customer_packet_en(product,context:dict)->bytes:
    w = normalize_workspace(context.get("workflow"))
    doc = Document()
    _format_report(doc)
    doc.add_heading("PackProof | Packaging Technical Information Packet", 0)
    doc.add_paragraph("Recipient: Importer / Customer Quality Assurance")
    doc.add_paragraph("Document status: pre-signature review; unsigned.")
    doc.add_paragraph("Customer: " + (w["customer"] or "—"))
    _report_table(doc, ["Field", "Recorded case value"], [
        ["Prepared", date.today().isoformat()],
        ["Product / SKU", str(product.name) + " / " + str(product.sku)],
        ["Destination", MARKETS.get(context.get("market"), "Other")],
        ["Member state", str(context.get("eu_state") or context.get("subregion") or "—")],
        ["Manufacturer / address", w["manufacturer"] + " / " + w["manufacturer_address"]],
        ["Importer / customer", w["importer"] + " / " + w["customer"]],
        ["Market date", str(context.get("market_date") or "—")],
        ["Intended use", str(context.get("intended_use") or getattr(product, "intended_use", "") or "—")],
    ])
    doc.add_heading("Product specification and source excerpts", 1)
    _product_specs(doc, product, english=True)
    doc.add_heading("Packaging components (BOM)", 1)
    _report_table(doc,
                  ["Component", "Material", "Weight g", "Supplier", "Batch"],
                  [[str(c.get("name") or "—"), str(c.get("material") or "—"),
                    str(c.get("weight_g") or "—"), str(c.get("supplier") or "—"),
                    str(c.get("batch") or "—")] for c in w["components"]]
                  or [["Pending", "—", "—", "—", "—"]])
    _evidence_register(doc, context, english=True)
    _task_register(doc, context, english=True)
    return _doc_bytes(doc)



def signature_readiness(product,context:dict)->bytes:
    status=readiness(product,context)
    doc=_styled_doc("PackProof｜正式合規簽署前核對表",product,context,"法定製造商／授權簽署人")
    doc.add_heading("簽署狀態：尚未取得簽署核可",1)
    if status["missing"]:
        for item in status["missing"]:
            p=doc.add_paragraph("待確認："+item)
            for run in p.runs:run.font.color.rgb=RGBColor(190,35,50)
    doc.add_paragraph("文件狀態：待簽署確認。核對項目：適用法規、相關試驗、"
                      "製造商身分、內部生產管制及適用條文。")
    return _doc_bytes(doc)


def supplier_request(product,context:dict)->bytes:
    w=normalize_workspace(context.get("workflow"))
    doc=_styled_doc("PackProof｜供應商補件要求",product,context,"採購／供應商品保")
    doc.add_paragraph("您好，為完成本產品出口文件預審，請依下列項目提供最新版資料、"
                      "簽發日期、正確料號及適用批次：")
    gaps=readiness(product,context)["missing"]
    for i,item in enumerate(gaps[:25],1):doc.add_paragraph(str(i)+". "+item)
    for task in w["tasks"]:
        if task.get("status")!="已完成":
            doc.add_paragraph("待辦："+str(task.get("title",""))+"　負責："+str(task.get("owner","")))
    if not gaps:doc.add_paragraph("請確認現有材料及試驗文件是否為最新版本。")
    return _doc_bytes(doc)


def epr_workbook(product,context:dict)->bytes:
    wb=Workbook()
    sh=wb.active
    sh.title="EPR資料準備"
    sh.append(["目的市場","地區","期間","SKU","組件","材質","包裝層級","供應商",
               "批次","回收料％（供應商聲明）","回收料佐證編號","減量／回收性證據",
               "重量g/件","供貨件數","估算總重量kg","申報責任主體","狀態"])
    for row in epr_rows(product,context):
        sh.append([row["market"],row["region"],row["period"],row["sku"],
                   row["component"],row["material"],row["packaging_level"],row["supplier"],
                   row["batch"],row["recycled_pct_claim"],row["recycled_evidence_ref"],
                   row["design_assessment_ref"],row["unit_weight_g"],
                   row["units_supplied"],row["total_weight_kg"],row["operator_role"],row["status"]])
    for cell in sh[1]:
        cell.fill=PatternFill("solid",fgColor="1A665A")
        cell.font=Font(color="FFFFFF",bold=True)
    sh.freeze_panes="D2"
    sh.auto_filter.ref=f"A1:Q{max(2,sh.max_row)}"
    sh.column_dimensions["E"].width=25
    sh.column_dimensions["F"].width=20
    sh.column_dimensions["K"].width=25
    for row in sh.iter_rows(min_row=2):
        for cell in row:
            if cell.data_type=="f":
                cell.value="'"+str(cell.value)
            elif isinstance(cell.value,str) and cell.value.lstrip().startswith(("=","+","-","@")):
                cell.value="'"+cell.value
    bs=BytesIO();wb.save(bs);return bs.getvalue()


def deliverables(product,analysis,context:dict,include_eu_draft:bool=True)->bytes:
    """Download review artifacts. Never bundle unknown/unapproved source PDFs."""
    stem=safe_download_stem(product.sku)
    docs={
        stem+"_internal_review.docx":internal_review(product,context),
        stem+"_customer_technical_packet.docx":customer_packet(product,context),
        stem+"_customer_technical_packet_EN.docx":customer_packet_en(product,context),
        stem+"_pre_signature_checklist.docx":signature_readiness(product,context),
        stem+"_supplier_followup.docx":supplier_request(product,context),
        stem+"_EPR_data_prep.xlsx":epr_workbook(product,context),
    }
    if include_eu_draft and context.get("market")=="EU":
        parts=split_annex_documents(product,analysis,context=context)
        docs[stem+"_PPWR_AnnexVII_Technical_zh.docx"]=parts["annex_vii_zh"]
        docs[stem+"_PPWR_AnnexVII_Technical_en.docx"]=parts["annex_vii_en"]
        docs[stem+"_EU_PPWR_unsigned_zh.docx"]=parts["unsigned_doc_zh"]
        docs[stem+"_EU_PPWR_unsigned_en.docx"]=parts["unsigned_doc_en"]
    result=BytesIO()
    with ZipFile(result,"w",ZIP_DEFLATED) as archive:
        for name,data in docs.items():archive.writestr(name,data)
    return result.getvalue()
