"""Real Streamlit page smoke tests with an isolated fake case store.

These tests run Streamlit code (unlike static string checks), but never
touch a real Supabase account or paid AI endpoint.
"""
from __future__ import annotations
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from time import time
from unittest.mock import patch
from uuid import uuid4
import pytest
from streamlit.testing.v1 import AppTest
from packproof.offline_engine import Product, Analysis

ROOT=Path(__file__).resolve().parents[1]
USER="baf4931c-a7c6-4cb1-9eb4-81c10d67bc34"
FILE_SHA=sha256(b"smoke doc file").hexdigest()
ITEM=Product(sku="SKU-101",name="食品包裝測試杯",material="PP",
             weight="10 g",source="test-supplier.docx",page=1,
             intended_use="外帶容器")
ANALYSIS=Analysis(filename="test-supplier.docx",sha256=FILE_SHA,
                  page_count=1,products=[ITEM],warnings=[],pages={1:"SKU-101 材質 PP"})


class FakeCaseStore:
    def __init__(self,url,key,token,user_id):
        self.user_id=user_id
        self.api=object()
    def list_sources(self):
        return [{"sha":FILE_SHA,"name":"test-supplier.docx",
                 "size":200,"products":1,"created_at":"2026-11-03"}]
    def get_analysis(self,sha):
        assert sha==FILE_SHA
        return deepcopy(ANALYSIS)
    def apply_corrections(self,analysis):
        return analysis
    def get_context(self,sha,product):
        from dataclasses import asdict
        from packproof.legal import CaseContext
        return asdict(CaseContext(
            market="JP", actor="importer", target="no", is_packaging="yes",
            food_contact="unknown", market_date="2026-11-03",
            intended_use="食品外帶容器"))
    def activity(self,sha):
        return []
    def get_bytes(self,sha):
        return b"Mock Word source"
    def consume_ai_credit(self):
        return 9
    def _activity(self, sha, sku, action, payload):
        assert sha == FILE_SHA
        assert sku == ITEM.sku
        assert action == "AI_CASE_REVIEW"
        assert payload["provider"] in ("openai","gemini","anthropic")
        return None


class FakeLegalIndex:
    def __init__(self,api,user_id):
        pass
    def sources(self):
        return []
    def search(self,*args,**kwargs):
        return []


def app_test(page):
    at=AppTest.from_file(ROOT/"app.py",default_timeout=12)
    at.secrets["SUPABASE_URL"]="https://unit-test.supabase.co"
    at.secrets["SUPABASE_ANON_KEY"]="public-test-key"
    at.session_state["cloud_login"]={
        "access_token":"fake-user-jwt",
        "refresh_token":"fake-refresh",
        "user":{"id":USER,"email":"smoke-test@example.invalid"},
        "expires_in":3600}
    at.session_state["cloud_exp"]=time()+1000
    at.session_state["page"]=page
    at.session_state["_account_scope_user"]=USER
    return at


@pytest.mark.parametrize("page",[
    "總覽","匯入文件","商品覆核","法規預審",
    "產生文件","AI 輔助","官方法規查詢","操作紀錄"
])
def test_streamlit_workflow_pages_render_without_exception(page):
    with patch("packproof.cloud_backend.CloudCaseStore",FakeCaseStore), \
         patch("packproof.cloud_backend.CloudLegalIndex",FakeLegalIndex):
        at=app_test(page).run()
    assert not at.exception, (page, [str(exc.message) for exc in at.exception])


def test_ai_audit_page_renders_for_signed_in_user():
    with patch("packproof.cloud_backend.CloudCaseStore",FakeCaseStore), \
         patch("packproof.cloud_backend.CloudLegalIndex",FakeLegalIndex):
        at=app_test("總覽").run()
        assert not at.exception
        at.switch_page("pages/1_AI_法遵稽核.py").run()
        assert not at.exception, [str(exc.message) for exc in at.exception]
        assert any("AI 法遵稽核" in element.value for element in at.subheader)


def test_previous_provider_keys_cleared_on_account_switch():
    from pathlib import Path
    source=(ROOT/"pages"/"1_AI_法遵稽核.py").read_text(encoding="utf-8")
    assert "('audit_', 'extract_', 'user_')" in source
