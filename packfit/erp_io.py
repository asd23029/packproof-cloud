"""ERP exchange: Excel import/export of SKU master, packaging BOM and cartons.

The workbook layout doubles as the import template, so an ERP export can be
pasted into it and a PackFit export can be loaded back into the ERP.
"""
from __future__ import annotations

from io import BytesIO

import pandas as pd

from .domain import (LAYER_FROM_LABEL, LAYER_LABELS, SKU, Carton, Component, Dims, Material,
                     Project, Scheme)
from .evaluate import evaluate
from .regulation import RECYCLABLE_SCREEN

SHEET_SKU, SHEET_BOM, SHEET_CARTON, SHEET_MAT = '料號主檔', '包裝BOM', '外箱規格', '材質'

SKU_COLS = ['料號', '品名', '產品長cm', '產品寬cm', '產品高cm', '產品重g', '易損等級',
            '年出口歐盟量', '通路', '食品接觸', '須直立', '上方不壓貨']
SKU_OPTIONAL = ('須直立', '上方不壓貨')     # absent in workbooks exported before 2026-12-24
BOM_COLS = ['方案代碼', '料號', '方案名稱', '彩盒長cm', '彩盒寬cm', '彩盒高cm', '外箱代碼',
            '每箱件數', '狀態', '包材料號', '包材名稱', '材質代碼', '包裝層級', '單件重g', '用量',
            '單價', '版本', '供應商', '檢測報告']
CARTON_COLS = ['外箱代碼', '名稱', '長cm', '寬cm', '高cm', '重量g', '單價', '訂製', '材質代碼']
MAT_COLS = ['材質代碼', '名稱', '材質類別', '可回收', 'EPR費率元每kg', '備註']


STATUS_LABELS = {'draft': '草稿', 'approved': '已核准', 'needs_review': '待重新確認'}


class ImportError_(ValueError):
    """Readable import problem for the UI."""


def _frames(project: Project) -> dict[str, pd.DataFrame]:
    skus = pd.DataFrame([[s.sku, s.name, s.product.l, s.product.w, s.product.h, s.product_weight_g,
                          s.fragility, s.eu_annual_units, s.channel, s.food_contact, s.upright, s.top_clear]
                         for s in project.skus], columns=SKU_COLS)
    rows = []
    for sc in project.schemes:
        for c in sc.components:
            rows.append([sc.scheme_id, sc.sku, sc.name, sc.sales_box.l, sc.sales_box.w,
                         sc.sales_box.h, sc.carton_code, sc.units_per_carton, sc.status,
                         c.item_code, c.name, c.material, LAYER_LABELS[c.layer], c.weight_g,
                         c.qty, c.unit_cost, c.version, c.supplier, c.test_report])
    bom = pd.DataFrame(rows, columns=BOM_COLS)
    cartons = pd.DataFrame([[c.code, c.name, c.inner.l, c.inner.w, c.inner.h, c.weight_g,
                             c.unit_cost, c.custom, c.material] for c in project.cartons],
                           columns=CARTON_COLS)
    mats = pd.DataFrame([[m.code, m.name, m.family, m.recyclable, m.epr_rate, m.note]
                         for m in project.materials], columns=MAT_COLS)
    return {SHEET_SKU: skus, SHEET_BOM: bom, SHEET_CARTON: cartons, SHEET_MAT: mats}


def _to_xlsx(frames: dict[str, pd.DataFrame]) -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as xw:
        for name, df in frames.items():
            df.to_excel(xw, sheet_name=name, index=False)
            ws = xw.sheets[name]
            for col in ws.columns:
                width = max(len(str(col[0].value or '')) * 2, 10)
                ws.column_dimensions[col[0].column_letter].width = min(width, 28)
    return buf.getvalue()


def export_workbook(project: Project) -> bytes:
    return _to_xlsx(_frames(project))


def template_workbook() -> bytes:
    from . import demo
    return export_workbook(demo.project())


def _bool(v) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in {'true', '1', 'y', 'yes', '是', 'v', '✓'}


def _num(v, field: str, row: int) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ImportError_(f'第 {row} 列「{field}」不是數字：{v!r}') from None
    if f != f:  # NaN
        raise ImportError_(f'第 {row} 列「{field}」不可空白')
    return f


def _txt(v) -> str:
    return '' if v is None or (isinstance(v, float) and v != v) else str(v).strip()


def import_workbook(data: bytes, company: str) -> Project:
    try:
        sheets = pd.read_excel(BytesIO(data), sheet_name=None, dtype=object)
    except Exception as exc:  # pandas raises many types for bad files
        raise ImportError_('無法讀取 Excel 檔，請使用 .xlsx 範本。') from exc
    missing = [s for s in (SHEET_SKU, SHEET_BOM, SHEET_CARTON, SHEET_MAT) if s not in sheets]
    if missing:
        raise ImportError_(f'缺少工作表：{"、".join(missing)}')
    for name, cols in ((SHEET_SKU, SKU_COLS), (SHEET_BOM, BOM_COLS),
                       (SHEET_CARTON, CARTON_COLS), (SHEET_MAT, MAT_COLS)):
        lack = [c for c in cols if c not in sheets[name].columns and c not in SKU_OPTIONAL]
        if lack:
            raise ImportError_(f'工作表「{name}」缺少欄位：{"、".join(lack)}')

    mats = [Material(_txt(r['材質代碼']), _txt(r['名稱']), _txt(r['材質類別']) or 'other',
                     _bool(r['可回收']), _num(r['EPR費率元每kg'], 'EPR費率元每kg', i + 2),
                     _txt(r['備註']))
            for i, r in sheets[SHEET_MAT].iterrows() if _txt(r['材質代碼'])]
    mat_codes = {m.code for m in mats}
    cartons = [Carton(_txt(r['外箱代碼']), _txt(r['名稱']),
                      Dims(_num(r['長cm'], '長cm', i + 2), _num(r['寬cm'], '寬cm', i + 2),
                           _num(r['高cm'], '高cm', i + 2)),
                      _num(r['重量g'], '重量g', i + 2), _num(r['單價'], '單價', i + 2),
                      _bool(r['訂製']), _txt(r['材質代碼']) or 'CORR')
               for i, r in sheets[SHEET_CARTON].iterrows() if _txt(r['外箱代碼'])]
    skus = [SKU(_txt(r['料號']), _txt(r['品名']),
                Dims(_num(r['產品長cm'], '產品長cm', i + 2), _num(r['產品寬cm'], '產品寬cm', i + 2),
                     _num(r['產品高cm'], '產品高cm', i + 2)),
                _num(r['產品重g'], '產品重g', i + 2), _txt(r['易損等級']) or '中',
                int(_num(r['年出口歐盟量'] if _txt(r['年出口歐盟量']) else 0, '年出口歐盟量', i + 2)),
                _txt(r['通路']), _bool(r['食品接觸']), _bool(r.get('須直立')), _bool(r.get('上方不壓貨')))
            for i, r in sheets[SHEET_SKU].iterrows() if _txt(r['料號'])]
    sku_codes = {s.sku for s in skus}
    carton_codes = {c.code for c in cartons}

    schemes: dict[str, Scheme] = {}
    for i, r in sheets[SHEET_BOM].iterrows():
        row = i + 2
        sid = _txt(r['方案代碼'])
        if not sid:
            continue
        sku = _txt(r['料號'])
        if sku not in sku_codes:
            raise ImportError_(f'包裝BOM 第 {row} 列的料號 {sku} 不在料號主檔')
        layer_label = _txt(r['包裝層級'])
        if layer_label not in LAYER_FROM_LABEL:
            raise ImportError_(f'包裝BOM 第 {row} 列的包裝層級須為：銷售包裝、集合包裝或運輸包裝')
        mat = _txt(r['材質代碼'])
        if mat not in mat_codes:
            raise ImportError_(f'包裝BOM 第 {row} 列的材質代碼 {mat} 不在材質表')
        carton = _txt(r['外箱代碼'])
        if carton and carton not in carton_codes:
            raise ImportError_(f'包裝BOM 第 {row} 列的外箱代碼 {carton} 不在外箱規格表')
        if sid not in schemes:
            schemes[sid] = Scheme(sid, sku, _txt(r['方案名稱']) or sid,
                                  Dims(_num(r['彩盒長cm'], '彩盒長cm', row),
                                       _num(r['彩盒寬cm'], '彩盒寬cm', row),
                                       _num(r['彩盒高cm'], '彩盒高cm', row)),
                                  carton_code=carton,
                                  units_per_carton=int(_num(r['每箱件數'] if _txt(r['每箱件數']) else 0,
                                                            '每箱件數', row)),
                                  status=_txt(r['狀態']) or 'draft')
        schemes[sid].components.append(Component(
            _txt(r['包材料號']), _txt(r['包材名稱']), mat, LAYER_FROM_LABEL[layer_label],
            _num(r['單件重g'], '單件重g', row), _num(r['用量'], '用量', row),
            _num(r['單價'] if _txt(r['單價']) else 0, '單價', row),
            _txt(r['版本']) or 'v1', _txt(r['供應商']), _txt(r['檢測報告'])))
    if not skus:
        raise ImportError_('料號主檔沒有資料')
    return Project(company, skus, mats, cartons, list(schemes.values()))


def customer_sheet(project: Project, scheme_id: str) -> bytes:
    """Per-SKU packaging data for an EU customer (weights by PPWR layer and material)."""
    sc = project.scheme(scheme_id)
    ev = evaluate(project, sc)
    sku = project.sku(sc.sku)
    rows = []
    for comp in sc.components:
        m = project.material(comp.material)
        rows.append([sku.sku, sku.name, LAYER_LABELS[comp.layer], comp.item_code, comp.name,
                     m.name, m.family, round(comp.total_weight_g, 2), '是' if m.recyclable else '否',
                     comp.version])
    if sc.carton_code and ev.units_per_carton:
        c = project.carton(sc.carton_code)
        m = project.material(c.material)
        rows.append([sku.sku, sku.name, LAYER_LABELS['transport'], c.code, c.name, m.name, m.family,
                     round(c.weight_g / ev.units_per_carton, 2), '是' if m.recyclable else '否', '—'])
    detail = pd.DataFrame(rows, columns=['料號', '品名', '包裝層級', '包材料號', '包材名稱', '材質',
                                         '材質類別', '每台重量g', '可回收', '版本'])
    summary = pd.DataFrame([
        ['方案', sc.name], ['核准狀態', STATUS_LABELS.get(sc.status, sc.status)], ['銷售包裝總重 g', round(ev.sales_weight_g, 1)],
        ['可回收材質重量占比', f'{ev.recyclable_share:.1%}'],
        [f'材質篩選（內部門檻 {RECYCLABLE_SCREEN:.0%}）', ev.screen],
        ['外箱尺寸 cm', ev.carton_label], ['每箱件數', ev.units_per_carton],
        ['運輸包裝空隙率', '—' if ev.esr is None else f'{ev.esr:.1%}'],
    ], columns=['項目', '內容'])
    return _to_xlsx({'摘要': summary, '包材明細': detail})


def erp_writeback(project: Project) -> bytes:
    """CSV of approved packaging BOMs for loading back into the ERP."""
    df = _frames(project)[SHEET_BOM]
    df = df[df['狀態'] == 'approved']
    return df.to_csv(index=False).encode('utf-8-sig')
