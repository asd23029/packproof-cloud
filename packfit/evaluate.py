"""Packaging BOM roll-up, PPWR pre-assessment and unit cost for one scheme."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import regulation as reg
from .domain import LAYERS, Project, Scheme
from .packing import (Placement, design_custom_carton, empty_space_ratio, grid_fit, grid_placements,
                      pallet_layer, stacked_cartons, usable)


@dataclass
class LayerRollup:
    layer: str
    weight_g: float = 0.0
    recyclable_g: float = 0.0
    families: dict[str, float] = field(default_factory=dict)

    @property
    def share(self) -> float:
        return self.recyclable_g / self.weight_g if self.weight_g else 0.0


@dataclass
class Check:
    status: str        # ok / warn / fail / na
    title: str
    detail: str
    article: str = ''


@dataclass
class Evaluation:
    scheme: Scheme
    layers: dict[str, LayerRollup]
    sales_weight_g: float
    recyclable_share: float
    screen: str        # 通過 / 待改善, internal threshold on the recyclable share
    carton_label: str
    units_per_carton: int
    esr: float | None
    units_per_container: int
    packaging_cost: float
    freight_cost: float
    epr_cost: float
    checks: list[Check]
    placements: list[Placement]

    @property
    def subtotal(self) -> float:
        """Packaging material + freight per unit (EPR shown separately)."""
        return self.packaging_cost + self.freight_cost

    @property
    def total(self) -> float:
        return self.subtotal + self.epr_cost

    @property
    def fail_count(self) -> int:
        return sum(c.status == 'fail' for c in self.checks)


def rollup(project: Project, scheme: Scheme) -> dict[str, LayerRollup]:
    """Accumulate weight and recyclable weight per PPWR layer along the BOM."""
    out = {layer: LayerRollup(layer) for layer in LAYERS}
    for comp in scheme.components:
        mat = project.material(comp.material)
        lr = out[comp.layer]
        w = comp.total_weight_g
        lr.weight_g += w
        if mat.recyclable:
            lr.recyclable_g += w
        lr.families[mat.family] = lr.families.get(mat.family, 0.0) + w
    return out


def evaluate(project: Project, scheme: Scheme) -> Evaluation:
    sku = project.sku(scheme.sku)
    layers = rollup(project, scheme)
    sales = layers['sales']

    # ---- transport carton -------------------------------------------------
    carton = project.carton(scheme.carton_code) if scheme.carton_code else None
    units, esr, per_container, placements = 0, None, 0, []
    carton_cost_per_unit = 0.0
    carton_epr_per_unit = 0.0
    if carton:
        inner = usable(carton.inner)
        fit, _, _ = grid_fit(scheme.sales_box, inner, sku.upright)
        units = min(scheme.units_per_carton or fit, fit)
        if units:
            esr = empty_space_ratio(carton.inner.volume_l, units * scheme.sales_box.volume_l)
            placements = grid_placements(scheme.sales_box, inner, units, scheme.sku, sku.upright)
            per_container = int(project.freight.usable_m3 * 1000 // carton.inner.volume_l) * units
            carton_cost_per_unit = carton.unit_cost / units
            mat = project.material(carton.material)
            carton_epr_per_unit = carton.weight_g / 1000 * mat.epr_rate / units
            layers['transport'].weight_g += carton.weight_g / units
            if mat.recyclable:
                layers['transport'].recyclable_g += carton.weight_g / units
            layers['transport'].families[mat.family] = (
                layers['transport'].families.get(mat.family, 0.0) + carton.weight_g / units)

    # ---- cost per unit ----------------------------------------------------
    per_unit_components = 0.0
    epr = 0.0
    for comp in scheme.components:
        divisor = units if comp.layer == 'transport' and units else 1
        per_unit_components += comp.unit_cost * comp.qty / divisor
        epr += comp.total_weight_g / 1000 * project.material(comp.material).epr_rate / divisor
    packaging_cost = per_unit_components + carton_cost_per_unit
    freight = project.freight.container_cost / per_container if per_container else 0.0
    epr += carton_epr_per_unit

    checks = run_checks(project, scheme, sales, esr, units, sku.food_contact)
    return Evaluation(scheme, layers, sales.weight_g, sales.share, reg.screen(sales.share),
                      carton.inner.label() if carton else '—', units, esr, per_container,
                      packaging_cost, freight, epr, checks, placements)


def baseline(project: Project, sku: str) -> Scheme:
    """The scheme in use, which the other schemes of the SKU are compared with."""
    schemes = project.schemes_for(sku)
    return next((s for s in schemes if s.status in ('approved', 'needs_review')), schemes[0])


def _sales_lines(scheme: Scheme) -> list[tuple]:
    return sorted((c.item_code, c.material, c.weight_g, c.qty) for c in scheme.components
                  if c.layer == 'sales')


def run_checks(project: Project, scheme: Scheme, sales: LayerRollup, esr: float | None,
               units: int, food_contact: bool) -> list[Check]:
    checks: list[Check] = []
    base = baseline(project, scheme.sku)
    in_use = scheme.scheme_id == base.scheme_id
    box_changed = scheme.sales_box != base.sales_box
    bom_changed = _sales_lines(scheme) != _sales_lines(base)
    carton_changed = scheme.carton_code != base.carton_code

    if esr is None:
        detail = ('彩盒放不進指定外箱' if scheme.carton_code
                  else '未指定外箱；混裝出貨的品項請到「混裝訂單裝箱」依訂單選箱')
        checks.append(Check('warn', '運輸包裝空隙率', detail, '第 24 條'))
    else:
        ok = esr <= reg.MAX_EMPTY_SPACE_RATIO + 1e-9
        checks.append(Check('ok' if ok else 'fail', '運輸包裝空隙率',
                            f'{esr:.1%}，{"符合" if ok else "超過"}上限 {reg.MAX_EMPTY_SPACE_RATIO:.0%}',
                            '第 24 條'))

    result = reg.screen(sales.share)
    checks.append(Check('ok' if result == '通過' else 'warn', '可回收材質重量占比',
                        f'{sales.share:.1%}，{result}（內部門檻 {reg.RECYCLABLE_SCREEN:.0%}）'))
    watched = [f'{reg.WATCH_FAMILIES[f]} {w:g} g' for f, w in sales.families.items()
               if f in reg.WATCH_FAMILIES]
    checks.append(Check('warn' if watched else 'ok', '材質警示',
                        '含' + '、'.join(watched) if watched else '未使用 EPS 或覆膜複合材質'))

    if sales.families.get('eps'):
        checks.append(Check('warn', '塑膠再生料含量', 'EPS 須補再生料來源證明', '第 7 條'))
    elif sales.families.get('plastic'):
        checks.append(Check('warn', '塑膠再生料含量',
                            f'確認其餘塑膠件（{sales.families["plastic"]:g} g）的再生料來源', '第 7 條'))
    else:
        checks.append(Check('ok', '塑膠再生料含量', '沒有塑膠件', '第 7 條'))

    base_weight = rollup(project, base)['sales'].weight_g
    diff = sales.weight_g - base_weight
    if in_use:
        checks.append(Check('na', '銷售包裝減量', f'基準 {base_weight:g} g', '第 10 條'))
    elif abs(diff) < 1e-9:
        checks.append(Check('na', '銷售包裝減量', '重量不變', '第 10 條'))
    else:
        checks.append(Check('ok' if diff < 0 else 'warn', '銷售包裝減量',
                            f'每台{"減少" if diff < 0 else "增加"} {abs(diff):g} g', '第 10 條'))

    if food_contact:
        has_report = any('PFAS' in c.test_report.upper() for c in scheme.components
                         if c.layer == 'sales')
        checks.append(Check('ok' if has_report else 'fail', 'PFAS 限值',
                            '已附檢測報告' if has_report else '食品接觸包裝須附 PFAS 檢測報告',
                            '第 5 條'))

    # The drop test is a hard gate before approval.
    if scheme.drop_test_passed:
        checks.append(Check('ok', '落摔測試', '沿用既有報告' if in_use else '已通過'))
    else:
        checks.append(Check('warn', '落摔測試',
                            '須打樣測試' if box_changed or bom_changed or in_use else '外箱須重測'))
    checks.append(Check('warn', '統一材質標示', '待施行細則公布', '第 12 條'))
    documents = ('須備妥' if in_use else '改版後更新' if box_changed else '換料後更新' if bom_changed
                 else '外箱改版後更新' if carton_changed else '須備妥')
    checks.append(Check('warn', '技術文件與符合性聲明', documents, '第 15、39 條'))
    return checks


# ---------------------------------------------------------------- comparisons
def savings(project: Project, scheme: Scheme) -> list[tuple[str, float]]:
    """Split the saving per unit against the scheme in use into three sources.

    When the sales box changes, the carton part is what a carton fitted to the
    current sales box would save; the rest of the freight saving is due to the
    smaller sales box.
    """
    base = baseline(project, scheme.sku)
    b, e = evaluate(project, base), evaluate(project, scheme)
    carton_part, box_part = b.freight_cost - e.freight_cost, 0.0
    if scheme.sales_box != base.sales_box and b.units_per_carton:
        fitted, _ = design_custom_carton(base.sales_box, b.units_per_carton)
        per_container = int(project.freight.usable_m3 * 1000 // fitted.volume_l) * b.units_per_carton
        fitted_freight = project.freight.container_cost / per_container
        carton_part, box_part = b.freight_cost - fitted_freight, fitted_freight - e.freight_cost
    return [('縮小外箱', carton_part), ('縮小彩盒，提高裝載量', box_part),
            ('包材單價', b.packaging_cost - e.packaging_cost)]


@dataclass
class Loading:
    units_volume: int          # by usable volume
    total_volume: float
    units_stacked: int         # upright cartons in regular layers
    total_stacked: float
    pallet_units: int          # sales units per layer on a EUR pallet


def loading(project: Project, ev: Evaluation) -> Loading | None:
    """Container loading by volume, by regular stacking, and per pallet layer."""
    if not ev.units_per_carton:
        return None
    carton = project.carton(ev.scheme.carton_code).inner
    stacked = stacked_cartons(carton) * ev.units_per_carton
    return Loading(ev.units_per_container, ev.subtotal, stacked,
                   ev.packaging_cost + (project.freight.container_cost / stacked if stacked else 0.0),
                   pallet_layer(carton) * ev.units_per_carton)
