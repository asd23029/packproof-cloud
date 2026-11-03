"""Click-through checks: navigation and AI review in the real Streamlit UI."""
import json
from unittest.mock import patch

from .test_streamlit_smoke import FakeCaseStore, FakeLegalIndex, app_test


def test_next_step_button_really_changes_page():
    with patch("packproof.cloud_backend.CloudCaseStore", FakeCaseStore), \
         patch("packproof.cloud_backend.CloudLegalIndex", FakeLegalIndex):
        at=app_test("總覽").run()
        assert not at.exception
        buttons=[b for b in at.button if b.label == "開始匯入"]
        assert buttons
        buttons[0].click().run()
        assert not at.exception
        assert at.session_state["page"] == "匯入文件"
        next_buttons=[b for b in at.button if b.label == "下一步：商品覆核"]
        assert next_buttons
        next_buttons[0].click().run()
        assert not at.exception
        assert at.session_state["page"] == "商品覆核"
        next_buttons=[b for b in at.button if b.label == "下一步：法規預審"]
        assert next_buttons
        next_buttons[0].click().run()
        assert not at.exception
        assert at.session_state["page"] == "法規預審"


def test_gemini_workflow_creates_auditable_result_without_real_api():
    raw=json.dumps({
        "summary":"測試結果：請補充正式供應商證據",
        "findings":[{"title":"缺少來源證據","type":"missing",
                     "priority":"medium","reason":"尚無可追溯引句",
                     "evidence_ids":[],"next_step":"請供應商提供最新版正式規格書"}],
        "supplier_questions":["請提供載明材料及重量的最新版規格書"]
    },ensure_ascii=False)
    with patch("packproof.cloud_backend.CloudCaseStore",FakeCaseStore), \
         patch("packproof.cloud_backend.CloudLegalIndex",FakeLegalIndex), \
         patch("packproof.audit_ui.generate_json",return_value=raw) as gen:
        at=app_test("總覽").run()
        assert not at.exception
        at.switch_page("pages/1_AI_法遵稽核.py").run()
        assert not at.exception
        at.session_state["audit_provider"]="gemini"
        at.session_state["user_gemini_api_key"]="test-gemini-key"
        at.session_state["audit_consent"]=True
        at.run()
        assert not at.exception
        buttons=[b for b in at.button if b.label == "開始 AI 案件稽核"]
        assert buttons
        assert not buttons[0].disabled
        buttons[0].click().run()
        assert not at.exception, [str(e.message) for e in at.exception]
        gen.assert_called_once()
        args=gen.call_args.args
        assert args[1:4] == ("gemini","test-gemini-key","gemini-3.8-flash")
        result=at.session_state["audit_result"]
        assert "請補充" in result["summary"]
        assert result["findings"][0]["type"]=="missing"
        assert any("下載稽核摘要" in element.label
                   for element in at.get("button") if hasattr(element,"label"))


def test_account_switch_erases_secret_keys():
    from .test_streamlit_smoke import USER
    with patch("packproof.cloud_backend.CloudCaseStore", FakeCaseStore), \
         patch("packproof.cloud_backend.CloudLegalIndex", FakeLegalIndex):
        at=app_test("總覽")
        at.session_state["_account_scope_user"]="fcaa1a2a-e24e-48e9-b760-1bdc11c42576"
        at.session_state["user_gemini_api_key"]="old-secret"
        at.session_state["user_anthropic_api_key"]="other-old-secret"
        at.run()
        assert not at.exception
        assert "user_gemini_api_key" not in at.session_state
        assert "user_anthropic_api_key" not in at.session_state
        assert at.session_state["_account_scope_user"]==USER
