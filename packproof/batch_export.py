"""Batch export for selected SKU records. Every report is independently assessed.

No AI requests are issued in bulk, and a failed SKU never blocks its peers.
All outputs are documentary *pre-review* papers, not compliance certificates.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
import csv
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .engineering_quality import export_blockers
from .file_safety import safe_download_stem
from .legal import evaluate, CaseContext
from .markets import MARKETS, evaluate_market, market_documents
from .official_docs import split_annex_documents
from .case_workflow import internal_review, customer_packet, customer_packet_en, signature_readiness, supplier_request, epr_workbook

MAX_BATCH_PRODUCTS = 50
MAX_ARCHIVE_BYTES = 45 * 1024 * 1024
CHECK_FIELDS = ('name','material','dimensions','weight','capacity',
                'packing','intended_use','properties')


def _spreadsheet_text(value):
    """Keep supplier-provided formula-looking values inert in an Excel summary."""
    content = str(value if value is not None else '')
    if content.lstrip().startswith(('=', '+', '-', '@', '\t', '\r', '\n')):
        return "'" + content[:450]
    return content[:450]


def _product_record_key(product) -> tuple[str, int]:
    return str(product.sku), int(product.page)


def make_batch_summary(rows: list[dict]) -> bytes:
    wb=Workbook()
    sheet=wb.active
    sheet.title='批次預審總表'
    headers=['序號','SKU','產品名稱','出口市場','文件名稱','頁碼','狀態',
             '缺漏欄位','待核對項目','失敗原因','供應鏈角色','市場日期']
    sheet.append(['PackProof｜包裝法規批次預審紀錄'])
    sheet.merge_cells(start_row=1,start_column=1,end_row=1,end_column=len(headers))
    sheet['A1'].font=Font(size=16,bold=True,color='FFFFFF')
    sheet['A1'].fill=PatternFill('solid',fgColor='17675D')
    sheet.row_dimensions[1].height=30
    sheet.append(['按每個 SKU 獨立評估；「待補資料」不等於違法，所有結論須人工覆核。'])
    sheet.merge_cells(start_row=2,start_column=1,end_row=2,end_column=len(headers))
    sheet.append(headers)
    for cell in sheet[3]:
        cell.font=Font(bold=True,color='FFFFFF')
        cell.fill=PatternFill('solid',fgColor='285F58')
    for i,row in enumerate(rows,1):
        sheet.append([
            i, _spreadsheet_text(row['sku']),_spreadsheet_text(row['name']),
            row['market_label'],_spreadsheet_text(row['source']),
            row['page'],row['status'],_spreadsheet_text('、'.join(row['missing'])),
            _spreadsheet_text('；'.join(row['issues'])[:450]),
            _spreadsheet_text(row['error']),_spreadsheet_text(row['actor']),
            _spreadsheet_text(row['market_date'])
        ])
    for column,width in enumerate([8,20,30,25,27,9,18,32,52,40,25,18],start=1):
        sheet.column_dimensions[get_column_letter(column)].width=width
    sheet.freeze_panes='D4'
    sheet.auto_filter.ref=f'A3:L{3+len(rows)}'
    for row in sheet.iter_rows(min_row=4):
        for cell in row:
            cell.alignment=Alignment(vertical='top',wrap_text=True)
        status=row[6]
        if status.value == '預審底稿已產生':
            status.fill=PatternFill('solid',fgColor='EAF4EF')
        elif status.value in ('待補資料','已阻擋'):
            status.fill=PatternFill('solid',fgColor='FFF2DB')
        elif status.value == '輸出失敗':
            status.fill=PatternFill('solid',fgColor='FCE5E5')
    stream=BytesIO()
    wb.save(stream)
    return stream.getvalue()


def batch_documents(items, analyses: list, contexts: dict,
                    imported_laws: dict | None=None, max_items: int=MAX_BATCH_PRODUCTS,
                    include_delivery: bool=False):
    """Return ZIP and complete row results for independent product pre-reviews.

    items: list of (analysis, product) tuples after user corrections have been
    applied. contexts: keyed by (sha256, sku, page) and must be saved on server.
    """
    if not items or len(items)>min(max_items,MAX_BATCH_PRODUCTS):
        raise ValueError(f'請選擇 1 至 {MAX_BATCH_PRODUCTS} 個產品。')
    laws=imported_laws or {}
    rows=[]
    buf=BytesIO()
    names=Counter()
    with ZipFile(buf,'w',ZIP_DEFLATED,compresslevel=6) as archive:
        for analysis, product in items:
            context=contexts.get((analysis.sha256,product.sku,product.page))
            status='待補資料'
            err=''
            issue_titles=[]
            missing=[]
            market='OTHER'
            label=MARKETS['OTHER']
            actor=''
            market_date=''
            if context is not None:
                market=context.get('market','EU')
                if market not in MARKETS:
                    market='OTHER'
                label=(context.get('custom_market') or label) if market=='OTHER' else MARKETS[market]
                actor=context.get('actor','')
                market_date=context.get('market_date','')
            try:
                if not context:
                    raise ValueError('尚未儲存此 SKU 的目的市場與查核情境。')
                blockers=export_blockers(analyses,product)
                if blockers:
                    status='已阻擋'
                    issue_titles=[b.message for b in blockers][:4]
                    raise ValueError('來源引用或同 SKU 規格存在重大矛盾，請先處理。')
                missing=[f for f in CHECK_FIELDS if not str(getattr(product,f,'') or '').strip()]
                manual=[field for field in CHECK_FIELDS
                        if field not in product.fields and str(getattr(product,field,'') or '').strip()]
                if manual:
                    issue_titles.append('人工修正／補填尚無原始直接引句：'+', '.join(manual))
                report_product=deepcopy(product)
                # Preserve human-supplied/unverifiable entries, but mark them
                # visibly as unconfirmed in both the EU and other-market Word.
                for field in CHECK_FIELDS:
                    value=str(getattr(report_product,field,'') or '').strip()
                    if value and field not in report_product.fields:
                        setattr(report_product,field,'[來源引句待確認] '+value)
                if market=='EU':
                    allowed=set(CaseContext.__dataclass_fields__)
                    ctx=CaseContext(**{k:v for k,v in context.items() if k in allowed})
                    findings=evaluate(product,ctx)
                    annexes=split_annex_documents(report_product,analysis,context=context)
                    zh,en=annexes["unsigned_doc_zh"],annexes["unsigned_doc_en"]
                else:
                    findings=evaluate_market(product,market,context)
                    zh,en=market_documents(report_product,analysis,market,context,laws.get(market,[]))
                issue_titles.extend(f.subject for f in findings
                                    if f.status not in ('資料已取得',)) 
                stem=safe_download_stem(product.sku)
                names[stem]+=1
                unique=f'{stem}_{names[stem]:03d}_{analysis.sha256[:8]}_p{product.page}'
                archive.writestr(f'{unique}/{unique}_zh-TW.docx',zh)
                archive.writestr(f'{unique}/{unique}_EN.docx',en)
                if market=='EU':
                    archive.writestr(f'{unique}/{unique}_AnnexVII_Technical_zh.docx',
                                     annexes["annex_vii_zh"])
                    archive.writestr(f'{unique}/{unique}_AnnexVII_Technical_en.docx',
                                     annexes["annex_vii_en"])
                if include_delivery:
                    archive.writestr(f'{unique}/{unique}_internal_review.docx',
                                     internal_review(report_product,context))
                    archive.writestr(f'{unique}/{unique}_customer_packet.docx',
                                     customer_packet(report_product,context))
                    archive.writestr(f'{unique}/{unique}_customer_packet_EN.docx',
                                     customer_packet_en(report_product,context))
                    archive.writestr(f'{unique}/{unique}_signature_checklist.docx',
                                     signature_readiness(report_product,context))
                    archive.writestr(f'{unique}/{unique}_supplier_request.docx',
                                     supplier_request(report_product,context))
                    archive.writestr(f'{unique}/{unique}_EPR_data.xlsx',
                                     epr_workbook(report_product,context))
                missing_essential=[key for key in ('name','material','weight','intended_use')
                                   if key in missing]
                status='預審底稿已產生' if not missing_essential else '待補資料'
            except (ValueError, KeyError, TypeError, RuntimeError, OSError) as exc:
                err=str(exc)[:240]
                if status != '已阻擋':
                    status='輸出失敗' if context is not None else '待補資料'
            rows.append({'sku':product.sku,'name':product.name,'market':market,
                         'market_label':label,'source':analysis.filename,'page':product.page,
                         'status':status,'missing':missing,'issues':issue_titles[:7],
                         'error':err,'actor':actor,'market_date':market_date})
        archive.writestr('PackProof_批次預審總表.xlsx',make_batch_summary(rows))
    if buf.tell() > MAX_ARCHIVE_BYTES:
        raise ValueError('批次報告超過 45 MB，請分批輸出。')
    return buf.getvalue(),rows
