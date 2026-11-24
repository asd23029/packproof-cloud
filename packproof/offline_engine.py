"""PackProof 5.0: 全離線、多欄包材型錄解析與可追溯預審。

只有本機解析，絕不連接網路或呼叫雲端模型。
解析優先使用 PDF 既有文字的二維座標；無法可靠配對時留空。
可選本機 GGUF 模型輔助覆核，需使用者另外放入合法模型檔案。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from io import BytesIO
from pathlib import Path
import csv
import hashlib
import json
import re
from typing import Any

import pymupdf

SUPPORTED_EXTENSIONS = {"pdf", "docx", "xlsx", "csv", "txt", "png", "jpg", "jpeg"}
PPWR_URL = "https://eur-lex.europa.eu/eli/reg/2025/40/oj"
RULE_SNAPSHOT = "2026-11-02（離線規則示範，非即時法規認證）"
# SKU 以編碼/料號前綴定位，避免將尺寸、日期、包裝件數誤判為商品編號。
CODE_RE = re.compile(
    r"(?:編\s*碼|料\s*號|產品編號|SKU|Code)\s*[:：]?\s*"
    r"(?:黑|紅金|金|銀|紅|白)?\s*([A-Z][A-Z0-9]*(?:[-_][A-Z0-9]+)*\d[A-Z0-9-]*)",
    re.I,
)
ATTR_PATTERN = re.compile(
    r"(材質|尺寸|重量|容量|包裝|規格|用途|功能|特性|產地)\s*[:：]\s*"
    r"(.*?)"
    r"(?=\s*(?:材質|尺寸|重量|容量|包裝|規格|用途|功能|特性|耐熱|產地)\s*[:：]|$)",
    re.I,
)
ATTR_NAMES = {"材質", "尺寸", "重量", "容量", "包裝", "規格", "用途", "功能", "特性", "耐熱", "產地"}
STOP_NAMES = (
    "使用方法", "應用範例", "耐熱", "無毒", "日本進口", "保冷劑使用說明", "單位：", "PAGE",
    "尺寸", "重量", "容量", "材質", "包裝", "功能", "用途", "特性", "產地", "編碼", "部件",
    "適用產品", "可製作", "款式", "原料", "產品使用",
)


class DocumentReadError(ValueError):
    """上傳檔案無法解析時向使用者顯示的安全錯誤。"""


@dataclass
class Line:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    page: int


@dataclass
class Evidence:
    document: str
    page: int
    quote: str
    x: float = 0
    y: float = 0


@dataclass
class Product:
    sku: str
    name: str = "未能可靠辨識品名"
    material: str = ""
    dimensions: str = ""
    weight: str = ""
    capacity: str = ""
    packing: str = ""
    intended_use: str = ""
    properties: str = ""
    source: str = ""
    page: int = 0
    confidence: str = "待人工確認"
    fields: dict[str, Evidence] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Analysis:
    filename: str
    sha256: str
    page_count: int
    products: list[Product]
    warnings: list[str]
    pages: dict[int, str] = field(default_factory=dict)


def _clean(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace("\x07", "")).strip()


def _page_lines(page: pymupdf.Page, number: int) -> list[Line]:
    """取得各文字行的真實頁面座標，避免單純 PDF 文字排序造成串列。"""
    result: list[Line] = []
    info = page.get_text("dict")
    for block in info.get("blocks", []):
        if "lines" not in block:
            continue
        for row in block["lines"]:
            txt = _clean("".join(s.get("text", "") for s in row.get("spans", [])))
            if not txt:
                continue
            x0, y0, x1, y1 = row["bbox"]
            result.append(Line(txt, x0, y0, x1, y1, number))
    return result


def _is_product_title(line: Line, anchor: Line) -> bool:
    text = line.text.strip("＊* ")
    if not (2 <= len(text) <= 32) or re.match(r"^\d+$", text):
        return False
    if text.startswith(STOP_NAMES) or text.startswith(("附", "※", "(單位", "＊", "*")):
        return False
    if CODE_RE.search(text) or re.search(r"(?:^|\s)(?:\d+[cmg]+|\d+[cC][cC])(?:$|\s)", text):
        return False
    if re.search(r"(?:https?://|www\.|\bPAGE\b)", text, re.I):
        return False
    if re.fullmatch(r"[\w\s\-]+", text) and not re.search(r"[\u3400-\u9fff]", text):
        return False
    if line.x0 > anchor.x0 + 45:
        return False
    dy = abs(line.y0 - anchor.y0)
    horizontal = min(abs(line.x0 - anchor.x0), abs(line.x1 - anchor.x0))
    return dy <= 32 and horizontal <= 190


def _best_title(anchor: Line, lines: list[Line]) -> tuple[str, Line | None, float]:
    items = []
    for row in lines:
        if not _is_product_title(row, anchor):
            continue
        dy = abs(row.y0 - anchor.y0)
        dx = min(abs(row.x0 - anchor.x0), abs(row.x1 - anchor.x0))
        # 同列的 SKU 常擺在品名右側，因此距離取到品名右邊界。
        score = dy * 3 + dx * .30
        if row.text.endswith("系列"):
            score += 30
        items.append((score, row))
    if not items:
        return "未能可靠辨識品名", None, 1e6
    score, title = min(items, key=lambda pair: pair[0])
    if score >= 100:
        return "未能可靠辨識品名", None, score
    return title.text, title, score


def _get_code_anchors(lines: list[Line]) -> list[tuple[str, Line]]:
    anchors: list[tuple[str, Line]] = []
    seen = set()
    for ln in lines:
        # 拒絕純內文引用：例如「袋子(附蓋子編碼)」不能建立另一個商品。
        code_match = CODE_RE.search(ln.text)
        if code_match is None:
            continue
        if code_match.start() > 16 and not ln.text.startswith("●"):
            continue
        code = code_match.group(1).upper().strip("-_.")
        if len(code) < 4:
            continue
        sig = (code, round(ln.y0), round(ln.x0))
        if sig in seen:
            continue
        seen.add(sig)
        anchors.append((code, ln))
    return anchors


def _field_fragments(text: str) -> list[tuple[str, str]]:
    """拆開「重量：3.3g 容量：100cc」等同列多欄位。"""
    matches = []
    for m in ATTR_PATTERN.finditer(text):
        k, v = m.group(1), m.group(2).strip(" ：;；，。")
        if not v or len(v) >= 180:
            continue
        if k == "耐熱" and v == "":
            continue
        matches.append((k, v))
    # Suppliers sometimes write "材質 PP" or "重量 3 g" without a colon.
    # Recognise only explicit label/value lines; ordinary prose stays unassigned.
    if not matches:
        standalone = re.match(
            r"^\s*(材質|尺寸|重量|容量|包裝|規格|用途|功能|特性|耐熱)"
            r"[ \t　]+(.{1,100}?)\s*$", text
        )
        if standalone:
            label, value = standalone.group(1), standalone.group(2).strip()
            if not (label in ("重量", "容量") and not re.search(r"\d", value)):
                if value and not re.search(r"^(?:未|無|待|N/?A)", value, re.I):
                    matches.append((label, value))
    # 「耐熱120℃」雖無冒號，仍可留作功能描述。
    if not matches and re.search(r"耐熱\s*\d{2,3}\s*℃", text):
        matches.append(("耐熱", text))
    return matches


def _attribute_owner(ln: Line, anchors: list[dict[str, Any]]) -> int | None:
    choices: list[tuple[float, int]] = []
    for idx, item in enumerate(anchors):
        a: Line = item["line"]
        name_line: Line | None = item["title_line"]
        dy = ln.y0 - min(a.y0, name_line.y0 if name_line else a.y0)
        # 允許內文比編碼早一點出現；較遠項目則不確定。
        if not -20 <= dy <= 155:
            continue
        if name_line:
            hx = min(abs(ln.x0 - name_line.x0), abs(ln.x0 - a.x0))
        else:
            hx = abs(ln.x0 - a.x0)
        if hx > 250 or (hx > 115 and abs(ln.y0 - a.y0) > 7):
            continue
        score = abs(dy) * 1.3 + hx * 1.15
        if dy < -5:
            score += 45
        choices.append((score, idx))
    if not choices:
        return None
    score, owner = min(choices)
    return owner if score < 310 else None


def _assign_page(filename: str, page_num: int, lines: list[Line]) -> list[Product]:
    raw_anchors = _get_code_anchors(lines)
    anchors = []
    for code, ln in raw_anchors:
        title, title_line, title_score = _best_title(ln, lines)
        product = Product(sku=code, name=title, source=filename, page=page_num)
        product.fields["sku"] = Evidence(filename, page_num, ln.text, round(ln.x0, 1), round(ln.y0, 1))
        if title_line:
            product.fields["name"] = Evidence(filename, page_num, title_line.text, round(title_line.x0, 1), round(title_line.y0, 1))
        else:
            product.notes.append("商品編碼已辨識；品名未能可靠配對，請看原始頁面")
        anchors.append({"line": ln, "title_line": title_line, "title_score": title_score, "product": product})
    # 欄位應由整頁所有商品共同分配，而非從字串全頁取第一個「材質」。
    field_owners: dict[tuple[int, str], tuple[float, str, Line]] = {}
    for ln in lines:
        fragments = _field_fragments(ln.text)
        if not fragments or CODE_RE.search(ln.text) and ln.text.startswith("編碼"):
            continue
        owner = _attribute_owner(ln, anchors)
        if owner is None:
            continue
        a = anchors[owner]["line"]
        name_line = anchors[owner]["title_line"]
        base_x = name_line.x0 if name_line else a.x0
        score = abs(ln.y0 - a.y0) * 2.0 + abs(ln.x0 - base_x) * .55
        for k, value in fragments:
            key = (owner, k)
            if key not in field_owners or score < field_owners[key][0]:
                field_owners[key] = (score, value, ln)
    key_map = {
        "材質": "material", "尺寸": "dimensions", "規格": "dimensions", "重量": "weight",
        "容量": "capacity", "包裝": "packing", "用途": "intended_use",
        "功能": "properties", "特性": "properties", "耐熱": "properties",
    }
    for (idx, label), (_, value, ln) in field_owners.items():
        prop = key_map.get(label)
        if not prop:
            continue
        product = anchors[idx]["product"]
        if prop == "properties" and product.properties:
            product.properties += "; " + value
        elif prop == "dimensions" and product.dimensions:
            # 規格與尺寸可能並列，保留較具體原文。
            if label == "尺寸":
                product.dimensions = value
        else:
            setattr(product, prop, value)
        product.fields[prop] = Evidence(filename, page_num, ln.text, round(ln.x0, 1), round(ln.y0, 1))
    result = []
    for item in anchors:
        product = item["product"]
        count = sum(bool(getattr(product, k)) for k in ("material", "dimensions", "weight", "capacity", "packing"))
        # 分類是資料抽取信心，不是法規認證信心。
        product.confidence = "高（引句已擷取）" if item["title_score"] < 50 and count >= 2 else (
            "中（建議核對版面）" if item["title_score"] < 100 and count >= 1 else "待人工確認")
        if not product.material:
            product.notes.append("材料組成待補；請核對本商品專屬材料證據。")
        result.append(product)
    return result


def analyze_pdf(data: bytes, name: str, max_pages: int | None = None, use_ocr: bool = False, progress=None) -> Analysis:
    if not data:
        raise DocumentReadError("PDF 內容為空。")
    try:
        pdf = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise DocumentReadError("無法讀取 PDF，可能格式損壞或非 PDF 檔案。") from exc
    try:
        if pdf.is_encrypted:
            raise DocumentReadError("加密 PDF 請先取得合法密碼並解除保護。")
        if max_pages is not None and len(pdf) > max_pages:
            raise DocumentReadError(f"PDF 超過指定的 {max_pages} 頁處理範圍。")
        products: list[Product] = []
        warnings: list[str] = []
        page_text: dict[int, str] = {}
        scanned_pages = []
        recognized_pages = []
        skipped_ocr_pages = []
        for n, pg in enumerate(pdf, start=1):
            lines = _page_lines(pg, n)
            text_length = sum(len(l.text) for l in lines)
            # 掃描型錄通常為整頁圖片，可能仍有少量頁碼或頁眉文字。
            almost_full_page_image = False
            if text_length < 90:
                try:
                    area = max(pg.rect.width * pg.rect.height, 1)
                    almost_full_page_image = any(
                        pymupdf.Rect(item['bbox']).get_area() / area > 0.72
                        for item in pg.get_image_info()
                    )
                except (TypeError, KeyError, ValueError):
                    pass
            needs_ocr = text_length < 20 or (text_length < 90 and almost_full_page_image)
            if needs_ocr:
                if use_ocr:
                    from .offline_ocr import ocr_pdf_page
                    try:
                        detected = ocr_pdf_page(pg, n)
                        if detected:
                            lines = sorted(lines + detected, key=lambda row: (row.y0, row.x0))
                            recognized_pages.append(n)
                    except DocumentReadError as exc:
                        skipped_ocr_pages.append(n)
                        warnings.append(f'第 {n} 頁 OCR 未完成：{exc}')
                if sum(len(l.text) for l in lines) < 20:
                    scanned_pages.append(n)
            page_text[n] = "\n".join(row.text for row in sorted(lines, key=lambda t: (t.y0, t.x0)))
            products.extend(_assign_page(name, n, lines))
            if progress is not None:
                progress(n, len(pdf))
        if recognized_pages:
            warnings.append(f"已完成 {len(recognized_pages)} 頁圖片文字辨識，請檢查商品編碼及各項資料。")
        if skipped_ocr_pages:
            warnings.append(f"有 {len(skipped_ocr_pages)} 頁尚未 OCR（頁碼：{skipped_ocr_pages[:30]}）。"
                            "可重新上傳失敗頁面重試辨識。")
        if scanned_pages:
            warnings.append(f"有 {len(scanned_pages)} 頁未取得足夠文字（頁碼：{scanned_pages[:30]}），請確認掃描品質。")
        if not products:
            warnings.append("尚未辨識到明確產品編碼；請檢視原文件或使用 AI 輔助辨識。")
        warnings.append("多欄型錄由座標推測歸屬，品名／材質配對需人工抽查；置信度不是正確率。")
        return Analysis(name, hashlib.sha256(data).hexdigest(), len(pdf), products, warnings, page_text)
    finally:
        pdf.close()


def _from_rows(rows: list[dict[str, Any]], filename: str, hash_: str) -> Analysis:
    items = []
    for n, row in enumerate(rows, start=2):
        norm = {str(k).lower().replace(" ", "").strip(): str(v or "").strip() for k, v in row.items()}
        def find(*keys: str) -> str:
            return next((norm[k] for k in keys if norm.get(k)), "")
        sku = find("sku", "料號", "產品編號", "商品編號", "存貨編號", "公司料號", "code")
        title = find("品名", "產品名稱", "商品名稱", "name", "productname")
        if not sku and not title:
            continue
        obj = Product(sku=sku or f"[未提供料號-第{n}列]", name=title or "未能可靠辨識品名", source=filename, page=n,
                      material=find("材質", "主材質", "材料", "material"),
                      dimensions=find("尺寸", "規格", "dimension"),
                      weight=find("重量", "單重", "重量(g)", "weight"),
                      packing=find("包裝", "包裝數", "packing"),
                      capacity=find("容量", "capacity"),
                      intended_use=find("用途", "intendeduse"), confidence="表格直接讀取")
        obj.fields["sku"] = Evidence(filename, n, str(row))
        for key, col_name in (
            ("name", "品名"), ("material", "材質"), ("dimensions", "尺寸"),
            ("weight", "重量"), ("packing", "包裝"), ("capacity", "容量"),
            ("intended_use", "用途"),
        ):
            val = str(getattr(obj, key, "") or "").strip()
            if val and val != "未能可靠辨識品名":
                obj.fields[key] = Evidence(filename, n, f"{col_name}：{val}")
        items.append(obj)
    return Analysis(filename, hash_, 1, items, ["表格內容僅按原欄名對應，不推定尚未提供的檢測證據"], {})


def analyze_upload(data: bytes, filename: str, use_ocr: bool = False, progress=None) -> Analysis:
    """無須固定 Excel 模板，直接分析公司原有的 PDF/Word/Excel 等文件。"""
    extension = filename.rsplit(".", 1)[-1].lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise DocumentReadError(f"目前不支援 .{extension}，請使用 PDF／Word／Excel／CSV／TXT。")
    # Local import avoids cyclic imports: quality validator imports only data types.
    from .engineering_quality import validate_upload
    validate_upload(filename, data)
    if extension == "pdf":
        return analyze_pdf(data, filename, use_ocr=use_ocr, progress=progress)
    hash_ = hashlib.sha256(data).hexdigest()
    try:
        if extension == "docx":
            from docx import Document
            doc = Document(BytesIO(data))
            # Word 文字型規格書：辨識編碼，保留整行文本作證據。
            lines = [p.text for p in doc.paragraphs if p.text.strip()]
            for tbl in doc.tables:
                lines.extend("  ".join(c.text for c in r.cells) for r in tbl.rows)
            text = "\n".join(lines)
            return _analyze_plain(text, filename, hash_)
        if extension == "txt":
            return _analyze_plain(data.decode("utf-8-sig", errors="replace"), filename, hash_)
        if extension == "csv":
            import pandas as pd
            try:
                df = pd.read_csv(BytesIO(data), dtype=str, encoding="utf-8-sig", nrows=10000).fillna("")
            except UnicodeDecodeError:
                df = pd.read_csv(BytesIO(data), dtype=str, encoding="cp950", nrows=10000).fillna("")
            return _from_rows(df.head(10000).to_dict("records"), filename, hash_)
        if extension == "xlsx":
            import pandas as pd
            # Avoid eagerly loading every row of a large workbook into RAM.
            rows = []
            with pd.ExcelFile(BytesIO(data)) as book:
                if len(book.sheet_names) > 50:
                    raise DocumentReadError("Excel 工作表超過 50 個，請拆分後匯入。")
                for sheet in book.sheet_names:
                    remaining = 10000 - len(rows)
                    if remaining <= 0:
                        break
                    df = pd.read_excel(book, sheet_name=sheet, dtype=str, nrows=remaining)
                    rows.extend(df.fillna("").to_dict("records"))
            result = _from_rows(rows, filename, hash_)
            result.warnings.append("Excel 一次最多擷取 10,000 筆表格資料；若資料較多，請拆分工作簿。")
            return result
        if use_ocr:
            from .offline_ocr import ocr_image
            lines = ocr_image(data)
            return Analysis(filename, hash_, 1, _assign_page(filename, 1, lines),
                            ["圖片由本機 OCR 轉文字。印刷小字、表格與編碼可能誤識，需人工覆核。"],
                            {1: "\n".join(l.text for l in lines)})
        # 掃描圖片無文字層，不能聲稱已讀懂；提示在 Mac 安裝本機 OCR。
        return Analysis(filename, hash_, 1, [], [
            "這是圖片檔；未啟用本機 OCR，因此不會猜測照片上的產品資料。",
            "若要處理掃描圖片，請安裝本機 Tesseract 中文語言包（仍完全離線）或使用本機視覺模型。",
        ])
    except Exception as exc:
        raise DocumentReadError(f"讀取 {filename} 失敗，請檢查檔案格式：{exc}") from exc


def _analyze_plain(text: str, filename: str, hash_: str) -> Analysis:
    lns = [Line(_clean(t), 0, n * 15, 150, n * 15 + 10, 1)
           for n, t in enumerate(text.splitlines()) if _clean(t)]
    return Analysis(filename, hash_, 1, _assign_page(filename, 1, lns),
                    ["Word／TXT 無產品版面座標，若為多欄圖文請用 PDF 提高配對準確度。"], {1: text})


def compliance_review(product: Product, market: str = "歐盟（會員國未指定）") -> list[dict[str, str]]:
    """法遵『證據缺口』清單，不計算合規率或發放任何證明。"""
    translations = {
        "是否屬於包裝／銷售、集合、運輸層級": "Confirm whether the item meets the PPWR definition of packaging, and verify its sales, grouped or transport level based on its design and actual use.",
        "供應鏈角色與歐盟首次提供情境": "Confirm the legal roles of manufacturer, supplier and importer, the EU Member State, and the first placing-on-the-market date.",
        "包裝材料描述與成分": "Obtain verifiable material composition, component mass fractions and evidence relevant to applicable substance restrictions.",
        "單件淨重與多層包裝分項": "Verify measured packaging weight per relevant component and packaging level, with supporting design data.",
        "技術圖面、測試報告與方法": "Collect technical drawings, applicable standards, test reports and manufacturing control evidence; a product brochure is insufficient.",
        "依適用條款評估回收性、減量及再利用": "Determine the phase-in dates and applicable requirements for recyclability, minimisation and reuse; document the assessment method.",
        "食品接觸用途及適用物質限制": "Confirm the actual food-contact use, applicable food-contact material legislation and corresponding laboratory evidence.",
        "符合性評估、技術文件及 EU DoC": "The manufacturer must perform the applicable conformity assessment, retain supporting evidence, and assume responsibility for any EU Declaration of Conformity.",
    }
    def f(item: str, ref: str, status: str, action: str, detail: str = "") -> dict[str, str]:
        return {"檢核項目 / Check": item, "法律參考 / Reference": ref,
                "狀態 / Status": status, "建議措施 / Action": action + " / " + translations.get(item, "Manual review required."),
                "目前證據 / Evidence": detail, "官方法規 / Official source": PPWR_URL}
    out = [f("是否屬於包裝／銷售、集合、運輸層級", "Article 3; Annex I", "待人工認定 / Review",
             "依產品設計、實際用途、銷售方式判斷是否屬 PPWR 包裝；型錄名稱不足以決定。",
             f"品名：{product.name}; 用途：{product.intended_use or '未載'}")]
    out.append(f("供應鏈角色與歐盟首次提供情境", "Articles 15–21", "資訊不足 / Missing context",
                 "確認製造商、供應商、進口商、歐盟販售國與首次投放日期。", market))
    out.append(f("包裝材料描述與成分", "Article 5; Annex VII", "僅有宣稱待驗證 / Unverified" if product.material else "缺漏 / Missing",
                 "提供各構件材料成分、重量比例與適用物質限制的可驗證測試／聲明。", product.material or "型錄未載明"))
    out.append(f("單件淨重與多層包裝分項", "Articles 6, 10; Annex VII", "僅有宣稱待驗證 / Unverified" if product.weight else "缺漏 / Missing",
                 "按適用包裝層級、構件確認實測重量及相關設計數據。", product.weight or "型錄未載明"))
    out.append(f("技術圖面、測試報告與方法", "Annex VII(2)", "證據不足 / Evidence gap",
                 "蒐集圖面、適用標準、試驗報告及製造控制證據；型錄照片與宣傳文字不足以代替。"))
    out.append(f("依適用條款評估回收性、減量及再利用", "Articles 6, 10, 11; Annex VII", "待評估 / Review",
                 "先確認該產品及目標日期適用的分階段要求，建立計算與評估紀錄。"))
    if any(q in product.name + product.intended_use + product.properties for q in ["蛋糕", "食品", "布丁", "果醬", "烘焙", "慕斯", "餅乾", "茶葉", "餐", "水晶杯", "奶油"]):
        out.append(f("食品接觸用途及適用物質限制", "Article 5; Article 16(2)（視適用性）", "待確認 / Review",
                     "釐清是否直接接觸食品，確認適用的食品接觸材料規範與檢測證據；『食品級』宣稱請對應正式檢測證明。"))
    out.append(f("符合性評估、技術文件及 EU DoC", "Articles 38–39; Annexes VII–VIII", "尚不可簽署 / Not ready",
                 "待確認項目：製造商符合性評估、技術證據保存及 EU DoC 簽署流程。"))
    return out


def summary_row(p: Product) -> dict[str, Any]:
    return {"商品編碼": p.sku, "產品名稱": p.name, "材質": p.material, "尺寸": p.dimensions,
            "重量": p.weight, "容量": p.capacity, "包裝數": p.packing, "用途": p.intended_use,
            "其他特性": p.properties, "來源文件": p.source, "來源頁碼": p.page, "配對信心": p.confidence,
            "待確認原因": "；".join(p.notes)}


def csv_bytes(rows: list[dict[str, Any]]) -> bytes:
    if not rows:
        return "".encode("utf-8-sig")
    import io
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def json_bytes(analysis: list[Analysis]) -> bytes:
    # 避免重複把全部 60 頁文字再塞進下載檔案，原檔雜湊與產品來源已足夠追溯。
    data = [dict(filename=a.filename, sha256=a.sha256, page_count=a.page_count,
                 products=[p.to_dict() for p in a.products], warnings=a.warnings) for a in analysis]
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def bilingual_report(product: Product, findings: list[dict[str, str]]) -> bytes:
    """產生可編輯的雙語 DOCX 預審報告，沒有自動簽章或法律符合性結論。"""
    from docx import Document
    from docx.shared import Pt
    doc = Document()
    doc.add_heading("PackProof｜出口文件預審底稿 / Export Evidence Review", 0)
    doc.add_paragraph("DRAFT — INTERNAL REVIEW ONLY / 草稿，僅供企業內部預審", style="Subtitle")
    doc.add_paragraph(f"法規基準 / Regulatory snapshot: {RULE_SNAPSHOT}")
    doc.add_paragraph(f"來源檔案 / Source file: {product.source} ｜ 第 {product.page} 頁 / Page {product.page}")
    tab = doc.add_table(rows=1, cols=3)
    tab.style = "Light Shading Accent 1"
    for idx, val in enumerate(["欄位 / Field", "辨識內容 / Extracted", "原文來源 / Evidence"]):
        tab.rows[0].cells[idx].text = val
    fields = [("SKU / 料號", "sku"), ("品名 / Name", "name"), ("材質 / Material", "material"),
              ("尺寸 / Dimensions", "dimensions"), ("重量 / Weight", "weight"),
              ("容量 / Capacity", "capacity"), ("用途 / Intended use", "intended_use")]
    for label, key in fields:
        row = tab.add_row().cells
        row[0].text = label
        row[1].text = str(getattr(product, key, "")) or "未找到 / Not found"
        e = product.fields.get(key)
        row[2].text = (f"p.{e.page}: {e.quote[:140]}" if e else "無直接引文 / No direct quote")
    doc.add_heading("法遵證據缺口 / Evidence gaps", 1)
    for n, f in enumerate(findings, start=1):
        doc.add_heading(f"{n}. {f['檢核項目 / Check']}", 2)
        doc.add_paragraph(f"Reference: {f['法律參考 / Reference']}")
        doc.add_paragraph(f"Status: {f['狀態 / Status']}")
        doc.add_paragraph(f"Recommended action / 建議：{f['建議措施 / Action']}")
        doc.add_paragraph(f"Evidence / 已知資料：{f['目前證據 / Evidence']}")
    doc.add_heading("限制及簽署責任 / Limitations", 1)
    doc.add_paragraph("本底稿根據廠商提供文件進行離線預審。缺少資料不能推定違法；型錄敘述也不能作為測試證明。")
    doc.add_paragraph("This draft is based on supplied documents only. Missing evidence does not prove non-compliance. "
                      "A manufacturer's EU Declaration of Conformity requires applicable conformity assessment and the manufacturer's responsibility.")
    doc.add_paragraph("Official legal source: " + PPWR_URL)
    doc.add_paragraph("人工覆核者 / Reviewer: __________________   日期 / Date: __________________")
    output = BytesIO()
    doc.save(output)
    return output.getvalue()
