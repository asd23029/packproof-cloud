"""本機 OCR：支援離線掃描 PDF、PNG、JPG，使用原生 Tesseract。

不依賴 Python 3.15 尚未支援的 ONNX Runtime / PyTorch。
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import csv
import os
import shutil
import subprocess
import tempfile

import pymupdf

from .offline_engine import Line, DocumentReadError

# A compressed, small PDF or PNG can expand into hundreds of MB of pixels.
MAX_OCR_PIXELS = 24_000_000
MAX_OCR_DIMENSION = 12_000



def _tesseract_executable() -> str | None:
    located = shutil.which('tesseract')
    if located:
        return located
    # Finder 啟動 .command 可能未載入 Homebrew 設定。
    for path in ('/opt/homebrew/bin/tesseract', '/usr/local/bin/tesseract',
                 '/usr/bin/tesseract'):
        if Path(path).is_file() and os.access(path, os.X_OK):
            return path
    return None


def ocr_ready() -> bool:
    executable=_tesseract_executable()
    return bool(executable and {'chi_tra','eng'}.issubset(_available_languages(executable)))


def _available_languages(executable: str) -> set[str]:
    try:
        result = subprocess.run([executable, '--list-langs'],
                                capture_output=True, text=True, timeout=15)
        return {line.strip() for line in (result.stdout + '\n' + result.stderr).splitlines()
                if line.strip() in ('chi_tra', 'eng')}
    except (OSError, subprocess.TimeoutExpired):
        return set()


def _tesseract_lines(image, page: int, pixel_to_point: float) -> list[Line]:
    executable = _tesseract_executable()
    if not executable:
        raise DocumentReadError('掃描文字辨識服務目前無法使用，請聯絡網站管理員。')
    languages = _available_languages(executable)
    if not languages:
        raise DocumentReadError('掃描文字辨識服務尚未完成設定，請聯絡網站管理員。')
    lang = '+'.join(l for l in ('chi_tra', 'eng') if l in languages)
    from PIL import Image, ImageOps
    try:
        rgb = Image.fromarray(image).convert('RGB')
        # OCR 在過小、低解析度的文件容易漏讀；只針對小圖片放大。
        if max(rgb.size) < 700:
            rgb = ImageOps.exif_transpose(rgb)
            rgb = rgb.resize((rgb.width*2, rgb.height*2), Image.Resampling.LANCZOS)
            scale = pixel_to_point / 2
        else:
            scale = pixel_to_point
        with tempfile.TemporaryDirectory(prefix='packproof_ocr_') as tmp:
            path = os.path.join(tmp, 'page.png')
            rgb.save(path)
            args = [executable, path, 'stdout', '-l', lang, '--psm', '11', 'tsv']
            proc = subprocess.run(args, capture_output=True, text=True, timeout=180, check=False)
        if proc.returncode:
            raise DocumentReadError('文字辨識失敗。請確認文件清晰，或聯絡網站管理員。')
    except subprocess.TimeoutExpired as exc:
        raise DocumentReadError('文字辨識逾時。請嘗試減少頁數或提高掃描品質。') from exc
    except OSError as exc:
        raise DocumentReadError('無法啟動文字辨識服務，請聯絡網站管理員。') from exc

    groups: dict[tuple[str, str, str, str], list[dict[str,str]]] = {}
    for word in csv.DictReader(proc.stdout.splitlines(), delimiter='\t'):
        if word.get('level') != '5' or not (word.get('text') or '').strip():
            continue
        key = tuple(word.get(k,'0') for k in ('page_num','block_num','par_num','line_num'))
        groups.setdefault(key, []).append(word)
    lines=[]
    for words in groups.values():
        try:
            x0 = min(int(w['left']) for w in words)
            y0 = min(int(w['top']) for w in words)
            x1 = max(int(w['left'])+int(w['width']) for w in words)
            y1 = max(int(w['top'])+int(w['height']) for w in words)
            text = ' '.join(w['text'].strip() for w in words)
            if text:
                lines.append(Line(text, x0*scale,y0*scale,x1*scale,y1*scale,page))
        except (ValueError,KeyError,TypeError):
            continue
    return sorted(lines, key=lambda row:(row.y0,row.x0))


def ocr_pdf_page(page: pymupdf.Page, page_number: int) -> list[Line]:
    import numpy as np
    zoom = 2.5
    # Reject giant pages before allocating PyMuPDF's rendering buffer.
    width, height = float(page.rect.width), float(page.rect.height)
    if (width <= 0 or height <= 0 or width * zoom > MAX_OCR_DIMENSION
            or height * zoom > MAX_OCR_DIMENSION
            or width * height * zoom * zoom > MAX_OCR_PIXELS):
        raise DocumentReadError('掃描頁尺寸過大，請拆分或縮小 PDF 頁面後再辨識。')
    try:
        pix=page.get_pixmap(matrix=pymupdf.Matrix(zoom,zoom),alpha=False,colorspace=pymupdf.csRGB)
    except Exception as exc:
        raise DocumentReadError('此頁無法轉換為圖片，請確認 PDF 是否損壞。') from exc
    image=np.frombuffer(pix.samples,dtype=np.uint8).reshape((pix.height,pix.width,3))
    return _tesseract_lines(image,page_number,1/zoom)


def ocr_image(data: bytes) -> list[Line]:
    import numpy as np
    from PIL import Image, ImageOps
    try:
        image = Image.open(BytesIO(data))
        width, height = image.size
        if (width <= 0 or height <= 0 or width > MAX_OCR_DIMENSION
                or height > MAX_OCR_DIMENSION
                or width * height > MAX_OCR_PIXELS):
            raise DocumentReadError('圖片解析度過大，請壓縮或縮小圖片後重新上傳。')
        image = ImageOps.exif_transpose(image).convert('RGB')
        pixels=np.asarray(image)
    except DocumentReadError:
        raise
    except Exception as exc:
        raise DocumentReadError('無法讀取圖片，請使用 JPG 或 PNG 檔案。') from exc
    return _tesseract_lines(pixels,1,1.0)
