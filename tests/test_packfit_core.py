"""Core PackFit calculations, checked against hand-computed scenario figures."""
from __future__ import annotations

import pytest

from packfit import demo, impact
from packfit.cloud import project_from_json, project_json
from packfit.domain import Dims, Project
from packfit.erp_io import (ImportError_, customer_sheet, erp_writeback, export_workbook,
                            import_workbook)
from packfit.evaluate import evaluate, rollup
from packfit.packing import (OrderLine, choose_carton, design_custom_carton, empty_space_ratio,
                             grid_fit, pack_mixed)
from packfit.regulation import grade_for


@pytest.fixture()
def project() -> Project:
    return demo.project()


def test_grade_thresholds():
    assert grade_for(0.95) == 'A'
    assert grade_for(0.949) == 'B'
    assert grade_for(0.80) == 'B'
    assert grade_for(0.70) == 'C'
    assert grade_for(0.699) == '未達 C'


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


@pytest.mark.parametrize('sid,weight,share,grade,esr,units_ct,subtotal', [
    ('DF-12-S0', 590, 0.7542, 'C', 0.3676, 1712, 102.6),
    ('DF-12-S1', 600, 0.9917, 'A', 0.3676, 1712, 108.6),
    ('DF-12-S2', 530, 0.9906, 'A', 0.1310, 2948, 72.5),
])
def test_scheme_comparison_matches_submission_table(project, sid, weight, share, grade, esr,
                                                    units_ct, subtotal):
    ev = evaluate(project, project.scheme(sid))
    assert ev.sales_weight_g == pytest.approx(weight)
    assert ev.recyclable_share == pytest.approx(share, abs=1e-4)
    assert ev.grade == grade
    assert ev.units_per_carton == 4
    assert ev.esr == pytest.approx(esr, abs=1e-4)
    assert ev.units_per_container == units_ct
    assert round(ev.subtotal, 1) == subtotal


def test_watch_list_flags_eps_and_laminate(project):
    cur = evaluate(project, project.scheme('DF-12-S0'))
    slim = evaluate(project, project.scheme('DF-12-S2'))
    warn = {c.title: c.status for c in cur.checks}
    assert warn['材質警示'] == 'warn'
    assert {c.title: c.status for c in slim.checks}['材質警示'] == 'ok'


def test_food_contact_requires_pfas_evidence(project):
    project.sku('SP-02').food_contact = True
    ev = evaluate(project, project.scheme('SP-02-S0'))
    assert {c.title: c.status for c in ev.checks}['PFAS 限制'] == 'fail'
    project.scheme('SP-02-S0').components[0].test_report = 'PFAS 檢測 2026-11'
    ev = evaluate(project, project.scheme('SP-02-S0'))
    assert {c.title: c.status for c in ev.checks}['PFAS 限制'] == 'ok'


def test_grid_fit_and_custom_carton():
    n, _, grid = grid_fit(Dims(30, 20, 40), Dims(66, 46, 50))
    assert n == 4 and sorted(grid) == [1, 2, 2]
    carton, grid = design_custom_carton(Dims(28, 18, 38), 4)
    assert (carton.l, carton.w, carton.h) == (58, 38, 40)
    assert grid == (2, 2, 1)


def test_mixed_order_picks_smaller_carton(project):
    lines = [OrderLine('SP-02', Dims(12, 8, 6), 8), OrderLine('PS-65', Dims(13, 12, 8), 4)]
    choice = choose_carton(lines, project.cartons)
    assert choice is not None
    assert choice.carton.code == 'CT-C'
    assert choice.content_l == pytest.approx(9.6)
    assert choice.esr == pytest.approx(0.36, abs=1e-3)
    assert len(choice.placements) == 12


def test_mixed_packing_has_no_overlaps_and_stays_inside():
    inner = Dims(30, 25, 20)
    placed = pack_mixed([OrderLine('a', Dims(12, 8, 6), 8), OrderLine('b', Dims(13, 12, 8), 4)], inner)
    assert placed
    for i, p in enumerate(placed):
        assert p.x + p.l <= inner.l + 1e-6 and p.y + p.w <= inner.w + 1e-6 and p.z + p.h <= inner.h + 1e-6
        for q in placed[i + 1:]:
            sep = (p.x + p.l <= q.x or q.x + q.l <= p.x or p.y + p.w <= q.y or q.y + q.w <= p.y
                   or p.z + p.h <= q.z or q.z + q.h <= p.z)
            assert sep


def test_change_impact_flags_approved_schemes(project):
    hits = impact.preview(project, 'PK-PE-01', material='LAM')
    assert {h.scheme_id for h in hits} == {'DF-12-S0', 'DF-12-S1', 'DF-12-S2', 'PS-65-S0'}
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
    for sid in ('DF-12-S0', 'DF-12-S2'):
        a, b = evaluate(project, project.scheme(sid)), evaluate(back, back.scheme(sid))
        assert a.subtotal == pytest.approx(b.subtotal)
        assert a.grade == b.grade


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
    assert customer_sheet(project, 'DF-12-S2')[:2] == b'PK'
    csv = erp_writeback(project).decode('utf-8-sig')
    assert 'DF-12-S0' in csv and 'DF-12-S2' not in csv  # only approved schemes


def test_project_json_round_trip(project):
    project.log('tester', 'approve', scheme='DF-12-S2')
    back = project_from_json(project_json(project))
    assert back.to_dict() == project.to_dict()
