"""Core PackFit calculations, checked against the figures in the submission."""
from __future__ import annotations

import pytest

from packfit import demo, impact
from packfit.cloud import project_from_json, project_json
from packfit.domain import Dims, Project
from packfit.erp_io import (ImportError_, customer_sheet, erp_writeback, export_workbook,
                            import_workbook)
from packfit.evaluate import evaluate, loading, rollup, savings
from packfit.packing import (OrderLine, choose_carton, design_custom_carton, empty_space_ratio,
                             grid_fit, pack_mixed, pallet_layer, usable)
from packfit.regulation import screen


@pytest.fixture()
def project() -> Project:
    return demo.project()


def order(project, name) -> list[OrderLine]:
    box = {s.sku: s.sales_box for s in project.schemes if s.status == 'approved'}
    return [OrderLine(c, box[c], q, project.sku(c).upright, project.sku(c).top_clear)
            for c, q in demo.ORDERS[name]]


def test_screening_threshold():
    assert screen(0.80) == '通過'
    assert screen(0.799) == '待改善'


def test_empty_space_ratio_formula():
    assert empty_space_ratio(151.8, 96.0) == pytest.approx(0.36759, abs=1e-4)
    assert empty_space_ratio(36, 9.6) == pytest.approx(0.7333, abs=1e-4)
    with pytest.raises(ValueError):
        empty_space_ratio(0, 1)


def test_bom_rollup_by_layer(project):
    layers = rollup(project, project.scheme('DF-12-S0'))
    assert layers['sales'].weight_g == pytest.approx(590)
    assert layers['sales'].recyclable_g == pytest.approx(445)
    assert layers['grouped'].weight_g == 0


# Table 7: specification and unit cost of the four schemes.
@pytest.mark.parametrize('sid,weight,share,result,esr,units_ct,pack,freight,subtotal', [
    ('DF-12-S0', 590, 75.4, '待改善', 36.8, 1712, 50.0, 52.6, 102.6),
    ('DF-12-S1', 590, 75.4, '待改善', 12.2, 2376, 50.0, 37.9, 87.9),
    ('DF-12-S2', 600, 99.2, '通過', 36.8, 1712, 56.0, 52.6, 108.6),
    ('DF-12-S3', 530, 99.1, '通過', 13.1, 2948, 42.0, 30.5, 72.5),
])
def test_scheme_comparison(project, sid, weight, share, result, esr, units_ct, pack, freight, subtotal):
    ev = evaluate(project, project.scheme(sid))
    assert ev.sales_weight_g == pytest.approx(weight)
    assert round(ev.recyclable_share * 100, 1) == share
    assert ev.screen == result
    assert ev.units_per_carton == 4
    assert round(ev.esr * 100, 1) == esr
    assert ev.units_per_container == units_ct
    assert round(ev.packaging_cost, 1) == pack
    assert round(ev.freight_cost, 1) == freight
    assert round(ev.subtotal, 1) == subtotal


# Table 8: where the saving of scheme C comes from.
def test_savings_split(project):
    units = project.sku('DF-12').eu_annual_units
    parts = savings(project, project.scheme('DF-12-S3'))
    assert [round(v, 2) for _, v in parts] == [14.69, 7.35, 8.00]
    assert [round(v * units) for _, v in parts] == [293_826, 146_992, 160_000]
    assert round(sum(v for _, v in parts) * units) == 600_818
    only_carton = savings(project, project.scheme('DF-12-S1'))
    assert [round(v, 2) for _, v in only_carton] == [14.69, 0, 0]


# Table 9: loading by volume, by regular stacking, and per pallet layer.
@pytest.mark.parametrize('sid,stacked,cost,pallet', [
    ('DF-12-S0', 1440, 112.5, 8), ('DF-12-S1', 1920, 96.9, 8),
    ('DF-12-S2', 1440, 118.5, 8), ('DF-12-S3', 2520, 77.7, 16),
])
def test_loading_alternatives(project, sid, stacked, cost, pallet):
    x = loading(project, evaluate(project, project.scheme(sid)))
    assert (x.units_stacked, round(x.total_stacked, 1), x.pallet_units) == (stacked, cost, pallet)


# Table 11: PPWR pre-assessment.
@pytest.mark.parametrize('sid,weight,drop,documents', [
    ('DF-12-S0', '基準 590 g', '沿用既有報告', '須備妥'),
    ('DF-12-S1', '重量不變', '外箱須重測', '外箱改版後更新'),
    ('DF-12-S2', '每台增加 10 g', '須打樣測試', '換料後更新'),
    ('DF-12-S3', '每台減少 60 g', '須打樣測試', '改版後更新'),
])
def test_pre_assessment(project, sid, weight, drop, documents):
    ev = evaluate(project, project.scheme(sid))
    got = {c.title: c.detail for c in ev.checks}
    assert got['銷售包裝減量'] == weight
    assert got['落摔測試'] == drop
    assert got['技術文件與符合性聲明'] == documents
    assert ev.fail_count == 0
    assert ('EPS' in got['塑膠再生料含量']) == (sid in ('DF-12-S0', 'DF-12-S1'))


def test_food_contact_requires_pfas_evidence(project):
    project.sku('SP-02').food_contact = True
    ev = evaluate(project, project.scheme('SP-02-S0'))
    assert {c.title: c.status for c in ev.checks}['PFAS 限值'] == 'fail'
    project.scheme('SP-02-S0').components[0].test_report = 'PFAS 檢測 2026-11'
    ev = evaluate(project, project.scheme('SP-02-S0'))
    assert {c.title: c.status for c in ev.checks}['PFAS 限值'] == 'ok'


def test_grid_fit_and_custom_carton():
    n, _, grid = grid_fit(Dims(30, 20, 40), usable(Dims(66, 46, 50)))
    assert n == 4 and sorted(grid) == [1, 2, 2]
    carton, grid = design_custom_carton(Dims(28, 18, 38), 4)
    assert (carton.l, carton.w, carton.h) == (58, 38, 40)
    assert grid == (2, 2, 1)
    carton, _ = design_custom_carton(Dims(30, 20, 40), 4)
    assert carton.as_tuple() == (62, 42, 42)


# Table 10: the three mixed orders.
@pytest.mark.parametrize('name,carton,before,after,freight,layer', [
    ('訂單甲', (60, 40, 42), 58.9, 38.2, 140, 4),
    ('訂單乙', (40, 40, 42), 68.6, 29.1, 93, 6),
    ('訂單丙', (60, 40, 42), 61.7, 42.4, 140, 4),
])
def test_mixed_orders(project, name, carton, before, after, freight, layer):
    lines = order(project, name)
    fixed = project.carton(demo.FIXED_CARTON)
    assert pack_mixed(lines, fixed.inner) is not None
    choice = choose_carton(lines, project.cartons)
    assert choice.carton.inner.as_tuple() == carton
    assert round(empty_space_ratio(fixed.inner.volume_l, choice.content_l) * 100, 1) == before
    assert round(choice.esr * 100, 1) == after
    assert round(project.freight.container_cost * choice.carton.inner.volume_l / 65_000) == freight
    assert pallet_layer(choice.carton.inner) == layer
    assert len(choice.placements) == sum(q for _, q in demo.ORDERS[name])


@pytest.mark.parametrize('name', list(demo.ORDERS))
def test_mixed_packing_follows_the_rules(project, name):
    lines = order(project, name)
    choice = choose_carton(lines, project.cartons)
    inner, placed = usable(choice.carton.inner), choice.placements
    height = {ln.label: ln.box.h for ln in lines}
    for i, p in enumerate(placed):
        assert min(p.x, p.y, p.z) >= 0
        assert p.x + p.l <= inner.l + 1e-6 and p.y + p.w <= inner.w + 1e-6 and p.z + p.h <= inner.h + 1e-6
        if p.label == 'DF-12':
            assert p.h == height['DF-12']                       # upright
        below = 0.0
        for j, q in enumerate(placed):
            if i == j:
                continue
            ox = min(p.x + p.l, q.x + q.l) - max(p.x, q.x)
            oy = min(p.y + p.w, q.y + q.w) - max(p.y, q.y)
            oz = min(p.z + p.h, q.z + q.h) - max(p.z, q.z)
            assert min(ox, oy, oz) <= 1e-6                      # no overlap
            if ox > 1e-6 and oy > 1e-6 and abs(q.z + q.h - p.z) < 1e-6:
                assert q.label != 'DF-12'                       # nothing on top of a fan
                below += ox * oy
        assert p.z == 0 or below >= p.l * p.w - 1e-3            # full support


def test_order_that_does_not_fit(project):
    assert choose_carton([OrderLine('x', Dims(100, 10, 10), 1)], project.cartons) is None


# Table 13: the liner changes supplier.
def test_liner_change(project):
    change = dict(supplier='供應商乙', weight_g=96.0, unit_cost=7.2)
    hit, = impact.preview(project, 'PK-IN-DF12', **change)
    assert (hit.weight_before, hit.weight_after) == (530, 536)
    assert (round(hit.cost_before, 1), round(hit.cost_after, 1)) == (72.5, 71.7)
    assert round(hit.share_after * 100, 1) == 99.1
    project.scheme('DF-12-S3').status = 'approved'
    impact.apply_change(project, 'PK-IN-DF12', user='tester', **change)
    scheme = project.scheme('DF-12-S3')
    assert scheme.status == 'needs_review' and not scheme.drop_test_passed


def test_change_impact_flags_approved_schemes(project):
    hits = impact.preview(project, 'PK-PE-01', material='LAM')
    assert {h.scheme_id for h in hits} == {'DF-12-S0', 'DF-12-S1', 'DF-12-S2', 'DF-12-S3', 'PS-220-S0'}
    touched = impact.apply_change(project, 'PK-PE-01', user='tester', supplier='戊塑膠')
    assert 'DF-12-S0' in touched
    assert project.scheme('DF-12-S0').status == 'needs_review'
    comp = [c for c in project.scheme('DF-12-S0').components if c.item_code == 'PK-PE-01'][0]
    assert comp.version == 'v2' and comp.supplier == '戊塑膠'
    assert project.audit[-1]['action'] == 'change_item'
    with pytest.raises(ValueError):
        impact.apply_change(project, 'PK-PE-01', user='t', layer='sales')


def test_excel_round_trip(project):
    data = export_workbook(project)
    back = import_workbook(data, project.company)
    assert [s.sku for s in back.skus] == [s.sku for s in project.skus]
    assert back.sku('DF-12').upright and back.sku('DF-12').top_clear
    for sid in ('DF-12-S0', 'DF-12-S3'):
        a, b = evaluate(project, project.scheme(sid)), evaluate(back, back.scheme(sid))
        assert a.subtotal == pytest.approx(b.subtotal)
        assert a.screen == b.screen


def test_excel_import_rejects_bad_rows(project):
    import pandas as pd
    from io import BytesIO
    with pytest.raises(ImportError_):
        import_workbook(b'not an excel file', 'x')
    sheets = pd.read_excel(BytesIO(export_workbook(project)), sheet_name=None)
    sheets['包裝BOM'].loc[0, '包裝層級'] = '外層'
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as xw:
        for k, v in sheets.items():
            v.to_excel(xw, sheet_name=k, index=False)
    with pytest.raises(ImportError_, match='包裝層級'):
        import_workbook(buf.getvalue(), 'x')


def test_customer_sheet_and_writeback(project):
    assert customer_sheet(project, 'DF-12-S3')[:2] == b'PK'
    assert customer_sheet(project, 'SP-02-S0')[:2] == b'PK'   # no carton assigned
    csv = erp_writeback(project).decode('utf-8-sig')
    assert 'DF-12-S0' in csv and 'DF-12-S3' not in csv  # only approved schemes


def test_project_json_round_trip(project):
    project.log('tester', 'approve', scheme='DF-12-S3')
    back = project_from_json(project_json(project))
    assert back.to_dict() == project.to_dict()


def test_projects_saved_before_the_update_still_load(project):
    data = project.to_dict()
    for sku in data['skus']:
        sku.pop('upright'), sku.pop('top_clear')
    old = Project.from_dict(data)
    assert not old.sku('DF-12').upright
    assert evaluate(old, old.scheme('DF-12-S3')).units_per_carton == 4


def test_workbook_without_the_new_columns_still_imports(project):
    import pandas as pd
    from io import BytesIO
    sheets = pd.read_excel(BytesIO(export_workbook(project)), sheet_name=None)
    sheets['料號主檔'] = sheets['料號主檔'].drop(columns=['須直立', '上方不壓貨'])
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as xw:
        for k, v in sheets.items():
            v.to_excel(xw, sheet_name=k, index=False)
    assert len(import_workbook(buf.getvalue(), 'x').skus) == 3
