"""Per-user Supabase Auth/PostgREST/Storage adapter for PackProof Cloud.

Uses the signed-in user's access token for EVERY data operation.  No service-role
keys and no shared cached store: Supabase Row Level Security is the enforcement
boundary.  Upload object paths are always prefixed with the authenticated user ID.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse
import json
import re
import time
import uuid

import pymupdf
import requests

from .offline_engine import Analysis, Evidence, Product


class CloudError(RuntimeError):
    """Safe error text suitable for a product UI."""


def _clean_url(url: str) -> str:
    url = url.strip().rstrip('/')
    p = urlparse(url)
    if p.scheme != 'https' or not p.hostname or p.username or p.password:
        raise CloudError('雲端服務網址設定不正確。')
    if p.path not in ('', '/'):
        raise CloudError('雲端服務網址只需要專案根網址。')
    return url


def _resp(response: requests.Response) -> Any:
    if response.status_code >= 400:
        if response.status_code in (401, 403):
            raise CloudError('登入已失效或沒有操作權限，請重新登入。')
        if response.status_code == 413:
            raise CloudError('文件超過雲端儲存限制，請先縮小檔案。')
        if response.status_code == 429:
            raise CloudError('服務目前較忙碌，請稍後重試。')
        if response.status_code in (409, 422):
            raise CloudError('資料已存在或格式不符，請重新整理後再試。')
        # Do not show backend SQL, credentials, or remote paths in the UI.
        raise CloudError(f'雲端服務暫時無法完成操作（HTTP {response.status_code}）。請確認資料庫已初始化。')
    if not response.content:
        return None
    if 'application/json' in response.headers.get('content-type', ''):
        return response.json()
    return response.content


class SupabaseAPI:
    def __init__(self, url: str, anon_key: str, access_token: str):
        self.url = _clean_url(url)
        if not anon_key or not access_token:
            raise CloudError('尚未設定雲端服務或登入。')
        self.anon_key = anon_key
        self.access_token = access_token

    def headers(self, extra=None):
        return {'apikey': self.anon_key,
                'Authorization': f'Bearer {self.access_token}',
                **(extra or {})}

    def request(self, method: str, endpoint: str, *, params=None, json_body=None,
                content: bytes | None = None, headers=None, timeout=45):
        if not endpoint.startswith('/') or '://' in endpoint:
            raise CloudError('無效的服務路徑。')
        try:
            response = requests.request(
                method, self.url + endpoint,
                params=params, json=json_body, data=content,
                headers=self.headers(headers), timeout=timeout)
        except (requests.RequestException, TimeoutError) as exc:
            raise CloudError('無法連線至雲端服務，請檢查網路後重試。') from exc
        return _resp(response)

    def rows(self, table: str, params: dict):
        return self.request('GET', f'/rest/v1/{table}', params=params)

    def upsert(self, table: str, data: dict | list, keys: str):
        return self.request('POST', f'/rest/v1/{table}',
                            params={'on_conflict': keys}, json_body=data,
                            headers={'Content-Type':'application/json',
                                     'Prefer':'resolution=merge-duplicates,return=representation'})

    def insert(self, table: str, data: dict | list):
        return self.request('POST', f'/rest/v1/{table}', json_body=data,
                            headers={'Content-Type':'application/json', 'Prefer':'return=representation'})

    def storage_upload(self, path: str, data: bytes, mime: str):
        # ``x-upsert`` only overwrites an object in the same user's private prefix.
        return self.request('POST', '/storage/v1/object/packproof-private/' + quote(path, safe='/'),
                            content=data, headers={'Content-Type':mime,'x-upsert':'true'},timeout=120)

    # Keep every Storage request small, even for a large logical document.
    # The manifest occupies the original path, so existing database rows and
    # ownership-based Storage policies do not need to change.
    _CHUNK_SIZE = 4 * 1024 * 1024
    _CHUNK_MARKER = b'PACKPROOF-CHUNKED-STORAGE-V1\\n'

    def storage_upload_document(self, path: str, data: bytes, mime: str):
        if len(data) <= self._CHUNK_SIZE:
            return self.storage_upload(path, data, mime)
        uploaded = []
        try:
            for index, start in enumerate(range(0, len(data), self._CHUNK_SIZE)):
                part_path = f'{path}.parts/{index:06d}'
                self.storage_upload(part_path, data[start:start + self._CHUNK_SIZE],
                                    'application/octet-stream')
                uploaded.append(part_path)
            manifest = {
                'parts': len(uploaded),
                'size': len(data),
                'sha256': sha256(data).hexdigest(),
            }
            self.storage_upload(path,
                self._CHUNK_MARKER + json.dumps(manifest, separators=(',', ':')).encode('ascii'),
                'application/json')
        except Exception:
            for part_path in uploaded:
                try:
                    self.storage_remove(part_path)
                except Exception:
                    pass
            raise

    def _document_manifest(self, data: bytes):
        if not data.startswith(self._CHUNK_MARKER):
            return None
        try:
            obj = json.loads(data[len(self._CHUNK_MARKER):].decode('ascii'))
            count, size, digest = obj['parts'], obj['size'], obj['sha256']
            if (not isinstance(count, int) or isinstance(count, bool) or count < 1
                or not isinstance(size, int) or size <= self._CHUNK_SIZE
                or count != (size + self._CHUNK_SIZE - 1) // self._CHUNK_SIZE
                or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)):
                raise ValueError('invalid manifest')
            return obj
        except (ValueError, KeyError, TypeError, UnicodeError) as exc:
            raise CloudError('雲端文件的分段資訊損壞，請聯絡管理員。') from exc

    def storage_download_document(self, path: str) -> bytes:
        data = self.storage_download(path)
        manifest = self._document_manifest(data)
        if manifest is None:
            return data
        pieces = []
        for index in range(manifest['parts']):
            pieces.append(self.storage_download(f'{path}.parts/{index:06d}'))
        joined = b''.join(pieces)
        if len(joined) != manifest['size'] or sha256(joined).hexdigest() != manifest['sha256']:
            raise CloudError('雲端文件驗證失敗，請重新上傳。')
        return joined

    def storage_remove_document(self, path: str):
        manifest = self._document_manifest(self.storage_download(path))
        if manifest is not None:
            for index in range(manifest['parts']):
                self.storage_remove(f'{path}.parts/{index:06d}')
        return self.storage_remove(path)

    def storage_remove(self, path: str):
        return self.request('DELETE', '/storage/v1/object/packproof-private/' + quote(path,safe='/'))

    def storage_download(self, path: str) -> bytes:
        result = self.request('GET','/storage/v1/object/authenticated/packproof-private/' + quote(path,safe='/'),timeout=120)
        if not isinstance(result, bytes):
            raise CloudError('無法下載此文件。')
        return result


def auth_call(url: str, anon_key: str, method: str, route: str, payload=None) -> dict:
    u = _clean_url(url)
    try:
        r = requests.request(method, u + '/auth/v1/' + route,
                             json=payload, timeout=25,
                             headers={'apikey':anon_key,'Content-Type':'application/json'})
    except requests.RequestException as exc:
        raise CloudError('登入服務無法連線，請檢查網路。') from exc
    if not r.ok:
        # Supabase Auth uses distinct error codes for global outgoing-email
        # quota versus per-client throttling. Do not tell users they made too
        # many attempts when the project's shared email allowance is exhausted.
        try:
            body = r.json()
        except (ValueError, TypeError):
            body = {}
        body = body if isinstance(body, dict) else {}
        code = str(body.get('code') or body.get('error_code')
                   or r.headers.get('x-sb-error-code', '')).lower()
        if code == 'over_email_send_rate_limit':
            raise CloudError(
                '目前網站共用的驗證信寄送額度已滿，註冊暫時無法完成。'
                '請勿反覆提交；網站管理員需要設定自訂 SMTP 寄信服務。'
                '在此之前可先使用訪客模式。')
        if code == 'email_address_not_authorized':
            raise CloudError(
                '目前網站寄信服務尚未開放一般使用者信箱。'
                '管理員需要設定自訂 SMTP 寄信服務，才能寄送註冊驗證信。'
                '可先使用訪客模式。')
        if r.status_code == 429:
            raise CloudError('短時間內請求次數過多，請稍後再試，避免重複送出。')
        if r.status_code in (400, 401, 422):
            if route == 'signup':
                raise CloudError('無法建立帳號，請檢查電子郵件格式與密碼要求。')
            raise CloudError('帳號或密碼不正確，或尚未完成信箱驗證。')
        raise CloudError('帳號服務暫時無法使用。')
    return r.json()


def sign_in(url: str, key: str, email: str, password: str) -> dict:
    data=auth_call(url,key,'POST','token?grant_type=password',{'email':email,'password':password})
    if not data.get('access_token') or not data.get('user',{}).get('id'):
        raise CloudError('無法建立登入工作階段。')
    return data


def sign_up(url: str, key: str, email: str, password: str) -> dict:
    return auth_call(url,key,'POST','signup',{'email':email,'password':password})


def refresh_login(url: str, key: str, refresh_token: str) -> dict:
    data=auth_call(url,key,'POST','token?grant_type=refresh_token', {'refresh_token':refresh_token})
    if not data.get('access_token') or not data.get('user',{}).get('id'):
        raise CloudError('登入已過期，請重新登入。')
    return data


def decode_analysis(obj: dict) -> Analysis:
    products = []
    for row in obj.get('products', []):
        copied=dict(row)
        copied['fields']={k: Evidence(**v) for k,v in copied.get('fields',{}).items()}
        products.append(Product(**copied))
    return Analysis(filename=obj['filename'],sha256=obj['sha256'],
                    page_count=obj['page_count'],products=products,
                    warnings=obj.get('warnings', []),
                    pages={int(k):v for k,v in obj.get('pages',{}).items()})


class CloudCaseStore:
    def __init__(self, url: str, anon_key: str, access_token: str, user_id: str):
        self.user_id = str(uuid.UUID(user_id))
        self.api = SupabaseAPI(url,anon_key,access_token)

    def _scope(self, sha: str) -> dict:
        if not re.fullmatch(r'[0-9a-f]{64}',sha):
            raise ValueError('無效文件識別碼。')
        return {'user_id': 'eq.'+self.user_id, 'sha':'eq.'+sha}

    def _exists(self, sha: str) -> bool:
        return bool(self.api.rows('pp_sources',{**self._scope(sha),'select':'sha','limit':'1'}))

    def add_source(self, filename: str, contents: bytes) -> str:
        sha=sha256(contents).hexdigest()
        if not self._exists(sha):
            suffix=Path(filename).suffix.lower()
            mime={'pdf':'application/pdf','docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                  'xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                  'png':'image/png','jpg':'image/jpeg','jpeg':'image/jpeg',
                  'csv':'text/csv','txt':'text/plain'}.get(suffix.removeprefix('.'),'application/octet-stream')
            self.api.storage_upload_document(f'{self.user_id}/documents/{sha}',contents,mime)
        self.api.upsert('pp_sources',{'user_id':self.user_id,'sha':sha,
                        'name':Path(filename).name[:255], 'size':len(contents)},'user_id,sha')
        return sha

    def save_analysis(self, analysis: Analysis) -> None:
        if not self._exists(analysis.sha256):
            raise CloudError('找不到文件來源，無法儲存分析。')
        self.api.upsert('pp_results',{
            'user_id':self.user_id,'sha':analysis.sha256,'payload':asdict(analysis),
            'parsed_at':datetime.now(timezone.utc).isoformat()},'user_id,sha')
        self.api.request('PATCH','/rest/v1/pp_sources',params=self._scope(analysis.sha256),
                         json_body={'products_count':len(analysis.products)},
                         headers={'Content-Type':'application/json'})

    def list_sources(self) -> list[dict]:
        # Do not fetch entire OCR text/analyses merely to draw the home screen.
        items=self.api.rows('pp_sources',{'user_id':'eq.'+self.user_id,
                 'select':'sha,name,size,created_at,products_count',
                 'order':'created_at.desc','limit':'500'})
        return [{'sha':r['sha'],'name':r['name'],'size':r['size'],
                 'created_at':r['created_at'], 'products':r.get('products_count',0)}
                 for r in items]

    def delete_source(self, sha: str) -> None:
        # Delete the Storage object through its API (not by deleting storage metadata).
        # After that, remove the database row; child rows cascade.
        if not self._exists(sha):
            raise CloudError('找不到此文件。')
        self.api.storage_remove_document(f'{self.user_id}/documents/{sha}')
        self.api.request('DELETE','/rest/v1/pp_sources',params=self._scope(sha))

    def get_bytes(self, sha: str) -> bytes:
        self._scope(sha)
        if not self._exists(sha):
            raise KeyError('找不到此文件。')
        return self.api.storage_download_document(f'{self.user_id}/documents/{sha}')

    def get_analysis(self, sha: str) -> Analysis:
        rows=self.api.rows('pp_results',{**self._scope(sha),'select':'payload','limit':'1'})
        if not rows:
            raise KeyError('找不到此文件分析結果。')
        return decode_analysis(rows[0]['payload'])

    def consume_ai_credit(self) -> int:
        remaining=self.api.request('POST','/rest/v1/rpc/pp_take_ai_credit',
                     json_body={},headers={'Content-Type':'application/json'})
        if not isinstance(remaining,int):
            raise CloudError('無法確認 AI 使用額度，請稍後重試。')
        if remaining == -2:
            raise CloudError('今天的 AI 分析服務已達使用上限，請明天再試。')
        if remaining<0:
            raise CloudError('今日 AI 分析額度已使用完畢，請明天再試。')
        return remaining

    def _activity(self, sha: str, sku: str | None, action: str, payload: dict):
        self.api.insert('pp_activity',{'user_id':self.user_id,'sha':sha,
                        'sku':sku,'action':action,'payload':payload})

    def record_correction(self, sha: str, product: Product, field: str,
                          value: str, reviewer: str) -> None:
        allowed={'name','material','dimensions','weight','capacity','packing','intended_use','properties'}
        if field not in allowed or len(value)>600 or not reviewer.strip():
            raise ValueError('請確認欄位、內容及覆核人員。')
        if not self._exists(sha):
            raise CloudError('找不到此文件。')
        self.api.upsert('pp_corrections',{'user_id':self.user_id,'sha':sha,'sku':product.sku,
                        'page':product.page,'field':field,'value':value,'reviewer':reviewer.strip()},
                        'user_id,sha,sku,page,field')
        self._activity(sha,product.sku,'FIELD_CORRECTION',
                       {'field':field,'new':value,'reviewer':reviewer.strip()})

    def apply_corrections(self, analysis: Analysis) -> Analysis:
        rows=self.api.rows('pp_corrections',{**self._scope(analysis.sha256),
                      'select':'sku,page,field,value,reviewer'})
        by_key={(p.sku,p.page):p for p in analysis.products}
        for r in rows:
            p=by_key.get((r['sku'],r['page']))
            if p:
                setattr(p,r['field'],r['value'])
                p.notes.append(f"{r['field']}：{r['reviewer']} 人工修正；此值不是原文直接擷取")
                p.fields.pop(r['field'],None)
        return analysis

    def activity(self, sha: str) -> list[dict]:
        rows=self.api.rows('pp_activity',{**self._scope(sha),
                  'select':'ts,sku,action,payload','order':'ts.desc','limit':'500'})
        return rows

    def save_context(self, sha: str, product: Product, context: dict) -> None:
        self.api.upsert('pp_contexts',{'user_id':self.user_id,'sha':sha,
            'sku':product.sku,'page':product.page,'payload':context},'user_id,sha,sku,page')
        self._activity(sha,product.sku,'CONTEXT_UPDATED',context)

    def get_context(self, sha: str, product: Product) -> dict:
        rows=self.api.rows('pp_contexts',{**self._scope(sha),'sku':'eq.'+product.sku,
                      'page':'eq.'+str(product.page),'select':'payload','limit':'1'})
        return rows[0]['payload'] if rows else {}

    def add_manual_product(self, sha: str, page: int, name: str, reviewer: str) -> str:
        if not reviewer.strip() or not name.strip():
            raise ValueError('請填寫產品名稱與建立人員。')
        obj=self.get_analysis(sha)
        if not 1<=page<=obj.page_count:
            raise ValueError('頁碼超出範圍。')
        existing={p.sku for p in obj.products}
        counter=1
        while True:
            sku=f'[待編號_{sha[:8]}_{page}_{counter}]'
            if sku not in existing: break
            counter+=1
        obj.products.append(Product(sku=sku,name=name.strip(),source=obj.filename,
                            page=page,confidence='人工建立／待證據核實',
                            notes=['人工建立，未有可靠產品編碼；除明確來源引文外均為待確認資訊。']))
        self.save_analysis(obj)
        self._activity(sha,sku,'MANUAL_PRODUCT_CREATED',
                       {'name':name,'page':page,'reviewer':reviewer.strip()})
        return sku



class CloudLegalIndex:
    """User-scoped PDF legal text search for verified government domains."""

    def __init__(self, api: SupabaseAPI, user_id: str):
        self.api, self.uid = api, user_id

    def import_pdf(self, content: bytes, filename: str, official_url: str,
                   revision: str, expected_market: str | None = None) -> dict:
        from .markets import market_from_url
        jurisdiction = market_from_url(official_url)
        if expected_market == 'OTHER':
            if jurisdiction is not None:
                raise ValueError('這份法規來源屬於已支援市場，請切換至對應國家上傳。')
            # A user-provided custom-country URL is only a reference, NOT
            # a verified government source. No server-side URL fetch occurs.
            parsed = urlparse(official_url.strip())
            try:
                valid = (parsed.scheme == 'https' and bool(parsed.hostname)
                         and '.' in parsed.hostname and not parsed.username
                         and not parsed.password and parsed.port in (None, 443)
                         and parsed.hostname.lower() not in ('localhost', 'local'))
            except ValueError:
                valid = False
            if not valid:
                raise ValueError('自訂國家的文件來源必須使用有效的 HTTPS 網址。')
            jurisdiction = 'OTHER'
        elif jurisdiction is None:
            raise ValueError('此市場只接受系統列入白名單的政府官方 HTTPS 網址。')
        elif expected_market and expected_market != jurisdiction:
            raise ValueError('法規網址所屬國家與所選目的市場不一致。')
        if not content.startswith(b'%PDF-'):
            raise ValueError('法規文件必須具有有效的 PDF 檔頭。')
        try:
            with pymupdf.open(stream=content, filetype='pdf') as pdf:
                if len(pdf) < 1:
                    raise ValueError('法規 PDF 不可為空。')
                pages = [(i + 1, page.get_text('text', sort=True)) for i, page in enumerate(pdf)]
        except (pymupdf.FileDataError, pymupdf.FileNotFoundError) as exc:
            raise ValueError('無法解析法規 PDF。') from exc
        alltext = '\n'.join(t for _, t in pages).lower()
        if len(alltext) < 700:
            raise ValueError('PDF 沒有足夠的可搜尋文字，請上傳含文字層的官方文件。')
        if jurisdiction == 'EU':
            if 'european union' not in alltext[:30000] and 'europäische union' not in alltext[:30000]:
                raise ValueError('無法辨識歐盟官方文件標記。')
            if '32025R0040' in official_url and '2025/40' not in alltext:
                raise ValueError('無法辨識對應的 PPWR 法規編號。')
        digest = sha256(content).hexdigest()
        fragments = []
        for page, body in pages:
            match = re.search(r'\b(?:Article|ANNEX|Section|Regulation|第\s*\d+\s*條)\s*(?:\d+|[IVX]+)?', body, re.I)
            for i in range(0, len(body), 1500):
                snippet = body[i:i + 1800]
                if snippet.strip():
                    fragments.append({
                        'user_id': self.uid, 'source_sha': digest, 'page': page,
                        'chunk_index': i // 1500,
                        'section': match.group(0) if match else '法規段落未辨識',
                        'content': snippet,
                    })
        self.api.storage_upload_document(f'{self.uid}/laws/{digest}', content, 'application/pdf')
        self.api.upsert('pp_legal_sources', {
            'user_id': self.uid, 'sha': digest,
            'title': Path(filename).name[:255],
            'official_url': official_url.strip(), 'revision': revision[:150],
            'pages': len(pages),
        }, 'user_id,sha')
        for i in range(0, len(fragments), 75):
            self.api.upsert('pp_legal_fragments', fragments[i:i + 75],
                            'user_id,source_sha,page,chunk_index')
        return {'sha256': digest, 'pages': len(pages),
                'fragments': len(fragments), 'market': jurisdiction}

    def sources(self) -> list[dict]:
        from .markets import market_from_url
        rows = self.api.rows('pp_legal_sources', {
            'user_id': 'eq.' + self.uid,
            'select': 'sha,title,official_url,revision,pages',
            'order': 'created_at.desc', 'limit': '50',
        })
        return [
            {'sha': row['sha'], 'title': row['title'],
             'url': row['official_url'], 'revision': row['revision'],
             'pages': row['pages'],
             'market': market_from_url(row['official_url']) or 'OTHER'}
            for row in rows
        ]

    def vectorize_source(self, source_sha: str, api_key: str) -> dict:
        """Embed a user-selected, already uploaded official EU legal PDF.

        Never call without an explicit on-screen click and consent. The user
        controls the OpenAI API key and pays their chosen provider, if any.
        """
        from .legal_rag import embed_texts, vector_literal
        if hasattr(self.api, "data"):
            raise ValueError("訪客暫存模式不支援雲端向量索引，請登入後使用。")
        if not re.fullmatch(r"[0-9a-f]{64}", source_sha):
            raise ValueError("無效的法規文件識別碼。")
        source = next((row for row in self.sources()
                       if row["sha"] == source_sha and row["market"] == "EU"), None)
        if source is None:
            raise ValueError("只能建立本人已匯入的 EU 官方法規文件索引。")
        rows = self.api.rows("pp_legal_fragments", {
            "user_id": "eq." + self.uid,
            "source_sha": "eq." + source_sha,
            "select": "page,chunk_index,section,content",
            "order": "page.asc,chunk_index.asc",
            "limit": "601",
        })
        if not rows:
            raise ValueError("這份法規尚無可搜尋的文字段落。")
        if len(rows) > 600:
            raise ValueError("單次上限為 600 段，請先拆分 PDF 再建立語意索引。")
        indexed = 0
        for start in range(0, len(rows), 25):
            batch = rows[start:start + 25]
            vectors = embed_texts([str(item["content"])[:5000]
                                   for item in batch], api_key)
            update = [
                {"user_id": self.uid, "source_sha": source_sha,
                 "page": item["page"], "chunk_index": item["chunk_index"],
                 "section": item["section"], "content": item["content"],
                 "embedding": vector_literal(vector)}
                for item, vector in zip(batch, vectors)
            ]
            self.api.upsert("pp_legal_fragments", update,
                            "user_id,source_sha,page,chunk_index")
            indexed += len(update)
        return {"sha": source_sha, "indexed": indexed,
                "model": "text-embedding-3-small",
                "source_revision": source.get("revision", "")}

    def semantic_search(self, query: str, api_key: str,
                        limit: int = 8, source_sha: str | None = None) -> list[dict]:
        """Semantic lookup supplements rules and lexical lookup, never certifies."""
        from .legal_rag import embed_texts, vector_literal
        if hasattr(self.api, "data"):
            return []
        legal_sources = [s for s in self.sources() if s["market"] == "EU"]
        allowed = {s["sha"]: s for s in legal_sources}
        if source_sha and source_sha not in allowed:
            raise ValueError("法規索引來源不屬於目前使用者或不是 EU 官方來源。")
        if not legal_sources:
            return []
        available = self.api.rows("pp_legal_fragments", {
            "user_id": "eq." + self.uid,
            "source_sha": ("eq." + source_sha) if source_sha else
                          "in.(" + ",".join(allowed) + ")",
            "embedding": "not.is.null",
            "select": "source_sha", "limit": "1"
        })
        if not available:
            return []
        search_embedding = vector_literal(embed_texts([query.strip()[:1500]], api_key)[0])
        result = self.api.request(
            "POST", "/rest/v1/rpc/pp_search_legal_vectors",
            json_body={"in_query_embedding": search_embedding,
                       "in_limit": max(1, min(limit, 12)),
                       "in_source_sha": source_sha},
            headers={"Content-Type": "application/json"})
        if not isinstance(result, list):
            return []
        return [
            {"sha": hit["source_sha"], "page": hit["page"],
             "section": hit["section"], "quote": str(hit["content"])[:600],
             "url": allowed[hit["source_sha"]]["url"],
             "revision": allowed[hit["source_sha"]]["revision"],
             "similarity": hit.get("similarity")}
            for hit in result if hit.get("source_sha") in allowed
        ]

    def hybrid_search(self, query: str, api_key: str | None = None,
                      limit: int = 8, market: str = "EU") -> list[dict]:
        from .legal_rag import hybrid_merge
        lexical = self.search(query, limit=max(limit, 8), market=market)
        if market != "EU" or not api_key:
            return lexical[:limit]
        semantic = self.semantic_search(query, api_key, limit=max(limit, 8))
        return hybrid_merge(lexical, semantic, limit)

    def search(self, query: str, limit: int = 8, market: str | None = None) -> list[dict]:
        tokens = re.findall(r'[^\W_]{2,}', query, re.UNICODE)
        if not tokens:
            return []
        source_ids = [row['sha'] for row in self.sources()
                      if market is None or row['market'] == market]
        if not source_ids:
            return []
        rows = self.api.rows('pp_legal_fragments', {
            'user_id': 'eq.' + self.uid,
            'source_sha': 'in.(' + ','.join(source_ids) + ')',
            'content': 'ilike.*' + tokens[0] + '*',
            'select': 'source_sha,page,section,content,pp_legal_sources(official_url,revision)',
            'limit': str(min(50, max(limit, 1))),
        })
        return [
            {'sha': row['source_sha'], 'page': row['page'],
             'section': row['section'], 'quote': row['content'][:350],
             'url': (row.get('pp_legal_sources') or {}).get('official_url', ''),
             'revision': (row.get('pp_legal_sources') or {}).get('revision', '')}
            for row in rows[:limit]
        ]
