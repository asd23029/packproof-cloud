"""Full guest workflow shares registered-user app pages without Supabase credentials."""
from hashlib import sha256
from io import BytesIO
from uuid import uuid4
from unittest.mock import patch
import pytest
from streamlit.testing.v1 import AppTest

from packproof.guest_backend import GuestCaseStore, SessionAPI
from packproof.offline_engine import Analysis, Product


def test_guest_store_upload_edit_context_and_deletion():
    uid = str(uuid4())
    state = {}
    s = GuestCaseStore(state, uid)
    blob = b"sku,name,material\n123,Test,PP\n"
    digest = s.add_source("test.csv", blob)
    assert digest == sha256(blob).hexdigest()
    p = Product(sku="123", name="Test", material="PP", source="test.csv", page=1)
    s.save_analysis(Analysis("test.csv", digest, 1, [p], [], {1: "123 PP"}))
    assert s.get_bytes(digest) == blob
    assert s.list_sources()[0]["products"] == 1
    other=GuestCaseStore({}, str(uuid4()))
    assert not other.list_sources()
    assert len(s.get_analysis(digest).products) == 1
    s.record_correction(digest,p,"material","PET","Guest")
    assert s.apply_corrections(s.get_analysis(digest)).products[0].material=="PET"
    s.save_context(digest,p,{"market":"EU","target":"yes"})
    assert s.get_context(digest,p)["target"]=="yes"
    assert s.activity(digest)
    s.delete_source(digest)
    assert s.list_sources() == []
    with pytest.raises(KeyError):
        s.get_analysis(digest)


def test_guest_credit_is_session_bounded():
    s=GuestCaseStore({}, str(uuid4()))
    assert [s.consume_ai_credit() for _ in range(10)] == list(range(9,-1,-1))
    with pytest.raises(Exception, match="AI"):
        s.consume_ai_credit()


@pytest.mark.parametrize("page", [
    "總覽","匯入文件","商品覆核","法規預審","產生文件",
    "AI 分析與稽核","官方法規查詢","操作紀錄"
])
def test_full_guest_pages_render(page):
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    at=AppTest.from_file(root/"app.py",default_timeout=12)
    at.secrets["SUPABASE_URL"]="https://test.invalid.supabase.co"
    at.secrets["SUPABASE_ANON_KEY"]="test-key"
    at.session_state["guest_mode"]=True
    guest_id="a0a0a0a0-1111-4111-8111-111111111111"
    at.session_state["_guest_user_id"]=guest_id
    at.session_state["_account_scope_user"]=guest_id
    at.session_state["interface_mode"]="完整工作台"
    at.session_state["page"]=page
    at.run()
    assert not at.exception, (page, [str(x.message) for x in at.exception])
    assert any(x.label=="結束訪客模式" for x in at.button)


def test_guest_main_ai_workspace_renders_without_login():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    at=AppTest.from_file(root/"app.py",default_timeout=12)
    at.secrets["SUPABASE_URL"]="https://test.invalid.supabase.co"
    at.secrets["SUPABASE_ANON_KEY"]="test-key"
    at.session_state["guest_mode"]=True
    at.run()
    assert not at.exception
    # The first guest render creates a new isolated identity and resets
    # previous page selections. Navigate only after that initialization.
    at.session_state["page"]="AI 分析與稽核"
    at.session_state["interface_mode"]="完整工作台"
    at.run()
    assert not at.exception
    assert at.session_state["page"] == "AI 分析與稽核"
