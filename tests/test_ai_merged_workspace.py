"""The combined AI workspace exposes two distinct jobs from the main menu."""
from pathlib import Path
from unittest.mock import patch

from test_streamlit_smoke import FakeCaseStore, FakeLegalIndex, app_test


def test_audit_is_primary_and_duplicate_nav_is_removed():
    app=Path(__file__).resolve().parents[1].joinpath('app.py').read_text(encoding='utf-8')
    assert "'AI 分析與稽核'" in app
    assert "'AI 輔助'" not in app.replace("if st.session_state.get('page') == 'AI 輔助':", "")
    assert "st.page_link('pages/1_AI_法遵稽核.py'" not in app
    with patch("packproof.cloud_backend.CloudCaseStore",FakeCaseStore), \
         patch("packproof.cloud_backend.CloudLegalIndex",FakeLegalIndex):
        at=app_test("AI 分析與稽核").run()
    assert not at.exception
    assert at.session_state["ai_workspace_mode"]=="法遵稽核"
    assert any("AI 法遵稽核" in x.value for x in at.subheader)
    assert not [b for b in at.button if b.label=="開始分析"]


def test_extraction_mode_keeps_separate_ai_controls():
    with patch("packproof.cloud_backend.CloudCaseStore",FakeCaseStore), \
         patch("packproof.cloud_backend.CloudLegalIndex",FakeLegalIndex):
        at=app_test("AI 分析與稽核")
        at.session_state["ai_workspace_mode"]="欄位辨識"
        at.run()
    assert not at.exception
    assert any("AI 欄位辨識與補全" in x.value for x in at.subheader)
    assert [b for b in at.button if b.label=="開始分析"]
    assert not [b for b in at.button if b.label=="開始 AI 案件稽核"]
