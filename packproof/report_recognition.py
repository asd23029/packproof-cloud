"""Conservative document-type hints for uploaded laboratory / supplier reports.

This detects *candidate pages* only, never interprets pass/fail or a legal DoC.
A report page without the selected SKU is deliberately marked unlinked.
"""
from __future__ import annotations
import re

PATTERNS={
    "食品接觸／遷移測試":re.compile(
        r"overall migration|specific migration|migration test|食品接觸|遷移量|總遷移|溶出試驗",re.I),
    "限制物質／PFAS":re.compile(
        r"\bPFAS\b|perfluoro|PFOS|PFOA|氟化物|全氟",re.I),
    "回收性／材料評估":re.compile(
        r"recyclab(?:le|ility)|material composition|recycled content|回收性|材料組成",re.I),
    "測試報告／檢驗證書":re.compile(
        r"test report|laboratory report|certificate of analysis|inspection report|檢驗報告|測試報告|試驗報告",re.I),
}


def scan_candidate_reports(analyses:list,sku:str,max_documents:int=4,max_pages:int=70,
                           max_results:int=8)->list[dict]:
    sku=str(sku or "").strip()
    found=[]
    for doc in analyses[:max_documents]:
        for page,content in sorted(getattr(doc,"pages",{}).items())[:max_pages]:
            if not isinstance(content,str) or not content.strip():
                continue
            categories=[label for label,regex in PATTERNS.items() if regex.search(content)]
            if not categories:continue
            match=PATTERNS[categories[0]].search(content)
            start=max(0,match.start()-125)
            excerpt=content[start:start+450].strip()
            found.append({"id":"R"+str(len(found)+1),"file":doc.filename,
                          "sha256":doc.sha256,"page":int(page),
                          "kind":"、".join(categories[:3]),"excerpt":excerpt,
                          "sku_in_page":bool(sku and sku.lower() in content.lower()),
                          "relation":"含有相同 SKU 字串；仍需核對產品版本"
                                     if sku and sku.lower() in content.lower()
                                     else "未找到相同 SKU；不能認定此報告適用該產品"})
            if len(found)>=max_results:return found
    return found
