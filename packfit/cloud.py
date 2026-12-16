"""Supabase Auth + private Storage for PackFit projects.

Every request uses the signed-in user's own access token, so Supabase Row
Level Security and the Storage ownership policy remain the enforcement
boundary.  A project is one JSON object under ``<user_id>/packfit/``.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote, urlparse

import requests

from .domain import Project

BUCKET = 'packproof-private'   # existing private bucket with per-user prefix policy


class CloudError(RuntimeError):
    """Safe error text suitable for a product UI."""


def _clean_url(url: str) -> str:
    p = urlparse((url or '').strip())
    if p.scheme != 'https' or not p.netloc:
        raise CloudError('雲端服務網址設定不正確。')
    return f'https://{p.netloc}'


def auth_call(url: str, anon_key: str, route: str, payload: dict) -> dict:
    try:
        r = requests.post(_clean_url(url) + '/auth/v1/' + route, json=payload, timeout=25,
                          headers={'apikey': anon_key, 'Content-Type': 'application/json'})
    except requests.RequestException as exc:
        raise CloudError('登入服務無法連線，請檢查網路。') from exc
    if not r.ok:
        if r.status_code == 429:
            raise CloudError('短時間內請求次數過多，請稍後再試。')
        if route == 'signup':
            raise CloudError('無法建立帳號，請檢查電子郵件格式與密碼要求。')
        raise CloudError('帳號或密碼不正確，或尚未完成信箱驗證。')
    return r.json()


def sign_in(url: str, key: str, email: str, password: str) -> dict:
    data = auth_call(url, key, 'token?grant_type=password', {'email': email, 'password': password})
    if not data.get('access_token') or not data.get('user', {}).get('id'):
        raise CloudError('無法建立登入工作階段。')
    return data


def sign_up(url: str, key: str, email: str, password: str) -> dict:
    return auth_call(url, key, 'signup', {'email': email, 'password': password})


def refresh_login(url: str, key: str, refresh_token: str) -> dict:
    data = auth_call(url, key, 'token?grant_type=refresh_token', {'refresh_token': refresh_token})
    if not data.get('access_token') or not data.get('user', {}).get('id'):
        raise CloudError('登入已過期，請重新登入。')
    return data


class CloudProjectStore:
    def __init__(self, url: str, anon_key: str, access_token: str, user_id: str):
        if not anon_key or not access_token or not user_id:
            raise CloudError('尚未登入。')
        self.base = _clean_url(url)
        self.headers = {'apikey': anon_key, 'Authorization': f'Bearer {access_token}'}
        self.path = f'{user_id}/packfit/project.json'

    def _req(self, method: str, endpoint: str, **kw) -> requests.Response:
        try:
            return requests.request(method, self.base + endpoint, timeout=45,
                                    headers={**self.headers, **kw.pop('headers', {})}, **kw)
        except requests.RequestException as exc:
            raise CloudError('無法連線至雲端服務，請稍後再試。') from exc

    def load(self) -> Project | None:
        r = self._req('GET', f'/storage/v1/object/authenticated/{BUCKET}/' + quote(self.path, safe='/'))
        if r.status_code in (400, 404):
            return None
        if not r.ok:
            raise CloudError('讀取雲端專案失敗。')
        try:
            return Project.from_dict(json.loads(r.content.decode('utf-8')))
        except (ValueError, KeyError, TypeError) as exc:
            raise CloudError('雲端專案格式損壞，請重新匯入。') from exc

    def save(self, project: Project) -> None:
        body = json.dumps(project.to_dict(), ensure_ascii=False).encode('utf-8')
        r = self._req('POST', f'/storage/v1/object/{BUCKET}/' + quote(self.path, safe='/'),
                      data=body, headers={'Content-Type': 'application/json', 'x-upsert': 'true'})
        if not r.ok:
            raise CloudError('儲存到雲端失敗。')


def project_json(project: Project) -> bytes:
    return json.dumps(project.to_dict(), ensure_ascii=False, indent=1).encode('utf-8')


def project_from_json(data: bytes) -> Project:
    try:
        obj: Any = json.loads(data.decode('utf-8'))
        return Project.from_dict(obj)
    except (ValueError, KeyError, TypeError, UnicodeError) as exc:
        raise CloudError('專案檔格式不正確。') from exc
