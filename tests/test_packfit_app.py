"""Streamlit smoke tests: every page renders in guest mode without exceptions."""
from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / 'app.py')
PAGES = ['合規儀表板', '新品包裝方案', '包裝 BOM', '混裝訂單裝箱', '變更影響', 'ERP 匯入匯出', '參數與費率']


@pytest.fixture(autouse=True)
def _no_cloud(monkeypatch):
    monkeypatch.delenv('SUPABASE_URL', raising=False)
    monkeypatch.delenv('SUPABASE_ANON_KEY', raising=False)


def guest_app() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    at.button[0].click().run()          # 開始使用（訪客）
    assert not at.exception
    return at


def test_landing_offers_guest_mode_without_cloud():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    assert any('開始使用' in b.label for b in at.button)


@pytest.mark.parametrize('page', PAGES)
def test_every_page_renders(page):
    at = guest_app()
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, page
    assert at.title[0].value


def test_scheme_page_recommends_lowest_cost_compliant_scheme():
    at = guest_app()
    at.sidebar.radio[0].set_value('新品包裝方案').run()
    text = ' '.join(s.value for s in at.success)
    assert '方案 C 折疊內襯＋縮盒' in text and '30.0' in text


def test_approval_requires_drop_test():
    at = guest_app()
    at.sidebar.radio[0].set_value('新品包裝方案').run()
    view = [r for r in at.radio if r.label == '檢視方案'][0]
    view.set_value('DF-12-S2').run()
    approve = [b for b in at.button if b.label.startswith('核准此方案')][0]
    assert approve.disabled
    [c for c in at.checkbox if c.label == '已完成落摔測試'][0].check().run()
    approve = [b for b in at.button if b.label.startswith('核准此方案')][0]
    assert not approve.disabled
    approve.click().run()
    assert not at.exception
    project = at.session_state['project']
    assert project.scheme('DF-12-S2').status == 'approved'
    assert project.scheme('DF-12-S0').status == 'draft'
