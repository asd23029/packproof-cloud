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
    assert '方案 C 全部調整' in text and '30.04' in text and '600,818' in text


def test_approval_requires_drop_test():
    at = guest_app()
    at.sidebar.radio[0].set_value('新品包裝方案').run()
    view = [r for r in at.radio if r.label == '檢視方案'][0]
    view.set_value('DF-12-S3').run()
    approve = [b for b in at.button if b.label.startswith('核准此方案')][0]
    assert approve.disabled
    [c for c in at.checkbox if c.label == '已完成落摔測試'][0].check().run()
    approve = [b for b in at.button if b.label.startswith('核准此方案')][0]
    assert not approve.disabled
    approve.click().run()
    assert not at.exception
    project = at.session_state['project']
    assert project.scheme('DF-12-S3').status == 'approved'
    assert project.scheme('DF-12-S0').status == 'draft'


@pytest.mark.parametrize('sid', ['DF-12-S0', 'DF-12-S1', 'DF-12-S2', 'DF-12-S3'])
def test_every_scheme_can_be_viewed(sid):
    at = guest_app()
    at.sidebar.radio[0].set_value('新品包裝方案').run()
    [r for r in at.radio if r.label == '檢視方案'][0].set_value(sid).run()
    assert not at.exception


@pytest.mark.parametrize('sku', ['PS-220', 'SP-02'])
def test_items_without_a_carton_render(sku):
    at = guest_app()
    at.sidebar.radio[0].set_value('新品包裝方案').run()
    [s for s in at.selectbox if s.label == '料號'][0].set_value(sku).run()
    assert not at.exception


@pytest.mark.parametrize('name,value', [('訂單甲', '38.2%'), ('訂單乙', '29.1%'), ('訂單丙', '42.4%'),
                                        ('自訂訂單', None)])
def test_mixed_orders_on_the_page(name, value):
    at = guest_app()
    at.sidebar.radio[0].set_value('混裝訂單裝箱').run()
    [r for r in at.radio if r.label == '訂單'][0].set_value(name).run()
    assert not at.exception
    if value:
        assert value in [m.value for m in at.metric]
        table = at.dataframe[-1].value
        assert list(table.iloc[-1][['目前外箱空隙率', '建議外箱空隙率']]) == ['63.1%', '36.5%']


def test_applying_a_liner_change_on_the_page():
    at = guest_app()
    at.sidebar.radio[0].set_value('變更影響').run()
    [t for t in at.text_input if t.label == '供應商'][0].set_value('供應商乙').run()
    [n for n in at.number_input if n.label == '單件重（公克）'][0].set_value(96.0).run()
    [n for n in at.number_input if n.label == '單價（元）'][0].set_value(7.2).run()
    assert not at.exception
    row = at.dataframe[0].value.iloc[0]
    assert row['銷售包裝重（公克）'] == '530 → 536' and row['每台成本（元）'] == '72.5 → 71.7'
    [b for b in at.button if b.label == '套用變更'][0].click().run()
    assert not at.exception
    assert at.session_state['project'].scheme('DF-12-S3').components[1].version == 'v2'
