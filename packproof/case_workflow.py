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
from docx.shared import RGBColor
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
        status=("已人工核對文件，仍需核對適用條款與產品版本" if linked else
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


def _styled_doc(title:str,product,context:dict,recipient:str)->Document:
    w=normalize_workspace(context.get("workflow"))
    doc=Document()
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
    w=normalize_workspace(context.get("workflow"))
    doc.add_heading("包裝組件及材料明細（BOM）",1)
    if not w["components"]:
        doc.add_paragraph("[待補] 尚未建立 BOM，不能核算各材料重量。")
    else:
        t=doc.add_table(rows=1,cols=5)
        t.style="Light Shading Accent 1"
        for cell,title in zip(t.rows[0].cells,["組件","材質","重量 g／件","供應商","狀態"]):
            cell.text=title
        for c in w["components"]:
            cells=t.add_row().cells
            for cell,val in zip(cells,[c.get("name",""),c.get("material",""),
                  str(c.get("weight_g","")),c.get("supplier",""),component_status(c)]):
                cell.text=str(val)[:100]


def _doc_bytes(doc:Document)->bytes:
    stream=BytesIO()
    doc.save(stream)
    return stream.getvalue()


def internal_review(product,context:dict)->bytes:
    w=normalize_workspace(context.get("workflow"))
    status=readiness(product,context)
    doc=_styled_doc("PackProof｜內部包裝法遵預審與補件工作底稿",product,context,"品保／法遵／出口業務內部使用")
    doc.add_heading("案件狀態："+status["state"],1)
    _append_bom(doc,context)
    doc.add_heading("逐項法規／證據清單",1)
    for item in status["items"]:
        doc.add_heading(item["code"]+"｜"+item["subject"],2)
        doc.add_paragraph("狀態："+item["status"])
        if item["law"]:doc.add_paragraph("法規參考："+item["law"])
        if item["legal_url"]:doc.add_paragraph("官方來源："+item["legal_url"])
        doc.add_paragraph("待辦："+item["action"])
    doc.add_heading("補件及責任追蹤",1)
    if not w["tasks"]:doc.add_paragraph("未建立待辦紀錄。")
    for task in w["tasks"]:
        doc.add_paragraph("・"+str(task.get("title",""))+"｜"+str(task.get("owner","未指派"))+
            "｜"+str(task.get("due_date","未設期限"))+"｜"+str(task.get("status","待處理")))
    doc.add_paragraph("本底稿僅供內部檢查；法律適用性、條文時點及證據完整性均需人工覆核。")
    return _doc_bytes(doc)


def customer_packet(product,context:dict)->bytes:
    w=normalize_workspace(context.get("workflow"))
    doc=_styled_doc("PackProof｜出口客戶包裝技術資料包",product,context,"客戶採購／品保審閱，非官方合規證明")
    doc.add_heading("產品規格（供客戶核對）",1)
    for field,label in (("material","主體材料"),("weight","標示單件重量"),
                        ("dimensions","尺寸"),("capacity","容量"),
                        ("packing","包裝數量"),("properties","性能／商業宣稱")):
        val=str(getattr(product,field,"") or "[待確認]")
        citation=getattr(product,"fields",{}).get(field)
        status=("供應商文件引文，產品關聯待人工核對" if citation and getattr(citation,"quote","")
                else "尚無直接文件引文，需補證")
        doc.add_paragraph(label+"："+val+"｜"+status)
    _append_bom(doc,context)
    doc.add_heading("隨附證據索引（本文件不包含檢驗報告原檔）",1)
    evidence=w["evidence"]
    if not evidence:doc.add_paragraph("[待補] 尚無已登記的檢驗報告或供應商聲明。")
    for item in evidence:
        doc.add_paragraph(str(item.get("type","其他"))+"｜"+str(item.get("document","未填"))+
                          "｜"+str(item.get("status","待確認"))+
                          "｜覆核："+str(item.get("reviewer","未覆核")))
    doc.add_heading("客戶需確認的交易條件",1)
    doc.add_paragraph("供貨及責任主體、食品接觸用途、上市日期、標示與語言要求，"
                      "應由雙方依契約及實際市場核對。")
    doc.add_paragraph("本資料包僅整理已提供資訊，不包含正式簽署聲明與政府申報憑證。"
                      "列名的證據文件仍需經人工檢查後另行附上。")
    return _doc_bytes(doc)




def customer_packet_en(product,context:dict)->bytes:
    """English evidence index for importers' technical review; not a signed DoC."""
    w=normalize_workspace(context.get("workflow"))
    doc=Document()
    doc.add_heading("PackProof | Packaging Technical Information Packet",0)
    doc.add_paragraph("Recipient: Importer / Customer Quality Assurance (pre-review only)")
    doc.add_paragraph("Prepared: "+date.today().isoformat())
    doc.add_paragraph("Product code: "+str(product.sku))
    doc.add_paragraph("Product description (supplier wording): "+str(product.name))
    doc.add_paragraph("Destination: "+MARKETS.get(context.get("market"),"Other market"))
    doc.add_paragraph("Member state / province: "+
                      str(context.get("eu_state") or context.get("subregion") or "[TO BE VERIFIED]"))
    doc.add_paragraph("Declared manufacturer: "+(w["manufacturer"] or "[TO BE CONFIRMED]"))
    doc.add_paragraph("Manufacturer address: "+(w["manufacturer_address"] or "[TO BE CONFIRMED]"))
    doc.add_paragraph("Importer: "+(w["importer"] or "[TO BE CONFIRMED]"))
    doc.add_paragraph("Customer: "+(w["customer"] or "[TO BE CONFIRMED]"))
    doc.add_paragraph("Operator role: "+(context.get("actor") or "[TO BE VERIFIED]"))
    doc.add_paragraph("Supply / market date: "+(context.get("market_date") or "[TO BE VERIFIED]"))
    doc.add_paragraph("Intended use: "+(context.get("intended_use") or
                                        product.intended_use or "[TO BE VERIFIED]"))
    doc.add_heading("Product specification as reported by the supplier",1)
    for field,label in (("material","Material"),("weight","Unit weight"),
                        ("dimensions","Dimensions"),("capacity","Capacity"),
                        ("packing","Pack size"),("properties","Performance claim")):
        val=str(getattr(product,field,"") or "[NOT PROVIDED]")
        cited=getattr(product,"fields",{}).get(field)
        status=("Supplier source quote is recorded; verify SKU/version association"
                if cited and getattr(cited,"quote","")
                else "No directly traceable quote; evidence required")
        doc.add_paragraph(label+": "+val+" | "+status)
    doc.add_heading("Packaging component BOM",1)
    if not w["components"]:
        doc.add_paragraph("[MISSING] Component-level material/weight details.")
    else:
        for c in w["components"]:
            doc.add_paragraph(str(c.get("name",""))+": "+str(c.get("material",""))+
                ", "+str(c.get("weight_g",""))+" g per unit; supplier: "+
                str(c.get("supplier","Not recorded")))
    doc.add_heading("Document register (supporting PDFs not included)",1)
    if not w["evidence"]:
        doc.add_paragraph("[MISSING] No supporting test/declaration documents registered.")
    for item in w["evidence"]:
        doc.add_paragraph(str(item.get("type","Evidence"))+" | "+
            str(item.get("document","No document ID"))+" | "+
            str(item.get("status","Review pending"))+" | Reviewer: "+
            str(item.get("reviewer","Not recorded")))
    doc.add_heading("Review and handover limitations",1)
    doc.add_paragraph(
        "This document records supplier-declared specifications and uploaded-document "
        "references for commercial review. Referenced test reports and declarations must "
        "be reviewed and shared separately. It is not an issued declaration of conformity, "
        "does not validate food-contact migration testing, and does not substitute for "
        "manufacturer responsibilities, applicable regulations, or EPR registration.")
    return _doc_bytes(doc)

def signature_readiness(product,context:dict)->bytes:
    status=readiness(product,context)
    doc=_styled_doc("PackProof｜正式合規簽署前核對表",product,context,"法定製造商／授權簽署人")
    doc.add_heading("簽署狀態：尚未取得簽署核可",1)
    if status["missing"]:
        for item in status["missing"]:
            p=doc.add_paragraph("待確認："+item)
            for run in p.runs:run.font.color.rgb=RGBColor(190,35,50)
    doc.add_paragraph("本文件並非正式符合性聲明。正式簽署前須確認適用法規、相關測試、"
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
