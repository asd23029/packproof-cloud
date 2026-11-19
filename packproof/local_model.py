"""可選的純本機 GGUF 模型校對，完全不呼叫雲端 API。

如有 llama-cpp-python 與使用者自己放在 Mac 的 GGUF 模型，才會執行。
對模型輸出強制驗證來源引文，未有來源不覆寫已辨識欄位。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .offline_engine import Analysis, Evidence, Product


class LocalModelError(RuntimeError):
    pass


def load_model(model_file: str, n_ctx: int = 4096):
    path = Path(model_file).expanduser().resolve()
    if not path.is_file() or path.suffix.lower() != ".gguf":
        raise LocalModelError("請指定 Mac 上已下載的 .gguf 模型檔案。")
    try:
        from llama_cpp import Llama
    except ImportError as exc:
        raise LocalModelError("尚未安裝 llama-cpp-python；可選擇不啟用本機 AI，使用離線版面解析。") from exc
    try:
        return Llama(model_path=str(path), n_ctx=n_ctx, n_gpu_layers=-1, verbose=False)
    except Exception as exc:
        raise LocalModelError(f"無法載入本機模型：{exc}") from exc


def _parse_model_json(s: str) -> dict[str, Any]:
    s = re.sub(r"^\s*```(?:json)?|```\s*$", "", s.strip())
    begin, end = s.find("{"), s.rfind("}")
    if begin < 0 or end <= begin:
        raise LocalModelError("模型沒有返回可解析的 JSON；這次不會覆寫辨識結果。")
    try:
        obj = json.loads(s[begin:end + 1])
    except json.JSONDecodeError as exc:
        raise LocalModelError("模型 JSON 格式不完整。") from exc
    if not isinstance(obj, dict):
        raise LocalModelError("模型輸出不是物件。")
    return obj


def verify_fields(obj: dict[str, Any], original: str, skus: set[str]) -> dict[str, dict[str, dict[str, str]]]:
    """僅接受原文包含精確引句、且 SKU 出現在本頁的模型建議。"""
    output: dict[str, dict[str, dict[str, str]]] = {}
    for product in obj.get("products", []):
        if not isinstance(product, dict):
            continue
        sku = str(product.get("sku", "")).strip().upper()
        if sku not in skus or not isinstance(product.get("fields"), dict):
            continue
        fields = {}
        for key, value in product["fields"].items():
            if key not in {"name", "material", "dimensions", "weight", "capacity", "packing", "intended_use"}:
                continue
            if not isinstance(value, dict):
                continue
            quote = str(value.get("quote", "")).strip()
            text = str(value.get("value", "")).strip()
            # 禁止無法在上傳文檔中找到的『模型推測』直接變成事實。
            if not quote or quote not in original or not text or len(text) > 200:
                continue
            fields[key] = {"value": text, "quote": quote}
        if fields:
            output[sku] = fields
    return output


def enrich_one_page(model, analysis: Analysis, page: int) -> tuple[int, str]:
    """每次只分析一頁；先抽取整頁座標文字，仍由人確認多欄配對。"""
    text = analysis.pages.get(page, "")
    candidates = [p for p in analysis.products if p.page == page]
    if not text or not candidates:
        return 0, "該頁沒有可查核的產品文字。"
    sku_set = {p.sku for p in candidates}
    prompt = ("你是產品型錄的本機資料整理助手。只使用下面的原文，不得猜測。"
              "同頁有多欄產品，請根據明確的編碼與附近文字配對。"
              "回傳 JSON，格式：{\"products\":[{\"sku\":\"...\",\"fields\":{\"material\":{\"value\":\"...\",\"quote\":\"文件中原句\"}}}]}。"
              "quote 必須從原文逐字複製，不得造句。沒有把握的欄位不要輸出。"
              "只可使用這些 SKU：" + ", ".join(sorted(sku_set)) + "\n原文：\n" + text[:14000])
    try:
        response = model.create_chat_completion(
            messages=[{"role": "user", "content": prompt}], temperature=0, max_tokens=1500)
        content = response["choices"][0]["message"]["content"]
        parsed = _parse_model_json(content)
        safe = verify_fields(parsed, text, sku_set)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LocalModelError(f"模型輸出無法驗證：{exc}") from exc
    changed = 0
    for p in candidates:
        for key, item in safe.get(p.sku, {}).items():
            if key in {"name", "material"} and getattr(p, key) and getattr(p, key) != "未能可靠辨識品名":
                # 有已有明確來源時，不能讓模型不經人工覆核就覆寫。
                continue
            setattr(p, key, item["value"])
            p.fields[key] = Evidence(p.source, page, item["quote"])
            p.notes.append(f"{key} 由本機模型提出並通過原文引文比對；請確認所屬商品與內容")
            changed += 1
    return changed, "僅套用有逐字來源的建議；已擷取欄位不被模型強制覆蓋。"


# PackProof v9: run local AI through the Ollama localhost API. Avoids
# Python extension packages that do not have Python 3.15 wheels.
import urllib.request
import urllib.error

_OLLAMA_API = "http://127.0.0.1:11434"


def available_ollama_models(timeout: int = 4) -> list[str]:
    try:
        with urllib.request.urlopen(_OLLAMA_API + "/api/tags", timeout=timeout) as response:
            payload = json.load(response)
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return []
    return [m['name'] for m in payload.get('models', [])
            if isinstance(m, dict) and isinstance(m.get('name'), str)]


def ollama_chat(model_name: str, prompt: str, timeout: int = 420) -> str:
    if not model_name or not isinstance(prompt, str):
        raise LocalModelError('請先選擇已安裝的 AI 模型。')
    body = json.dumps({
        'model': model_name,
        'messages': [{'role': 'user', 'content': prompt}],
        'stream': False,
        'format': 'json',
        'options': {'temperature': 0, 'num_ctx': 8192},
    }, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(_OLLAMA_API + '/api/chat', data=body,
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        message = exc.read(1000).decode('utf-8', errors='replace')
        raise LocalModelError('AI 模型未能完成分析：' + message) from exc
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        raise LocalModelError('無法連線至本機 AI 服務。請重新開啟 PackProof。') from exc
    content = data.get('message', {}).get('content')
    if not isinstance(content, str) or not content.strip():
        raise LocalModelError('AI 沒有返回可讀取的分析結果。')
    return content
