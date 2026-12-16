"""Packaging BOM roll-up, PPWR pre-assessment and unit cost for one scheme."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import regulation as reg
from .domain import LAYER_LABELS, LAYERS, Project, Scheme
from .packing import empty_space_ratio, grid_fit, grid_placements, Placement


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
    grade: str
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
    grade = reg.grade_for(sales.share)

    # ---- transport carton -------------------------------------------------
    carton = project.carton(scheme.carton_code) if scheme.carton_code else None
    units, esr, per_container, placements = 0, None, 0, []
    carton_cost_per_unit = 0.0
    carton_epr_per_unit = 0.0
    if carton:
        fit, _, _ = grid_fit(scheme.sales_box, carton.inner)
        units = min(scheme.units_per_carton or fit, fit)
        if units:
            esr = empty_space_ratio(carton.inner.volume_l, units * scheme.sales_box.volume_l)
            placements = grid_placements(scheme.sales_box, carton.inner, units, scheme.sku)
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

    checks = run_checks(project, scheme, sales, grade, esr, units, sku.food_contact)
    return Evaluation(scheme, layers, sales.weight_g, sales.share, grade,
                      carton.inner.label() if carton else '—', units, esr, per_container,
                      packaging_cost, freight, epr, checks, placements)


def run_checks(project: Project, scheme: Scheme, sales: LayerRollup, grade: str,
               esr: float | None, units: int, food_contact: bool) -> list[Check]:
    checks: list[Check] = []
    # Art. 24 empty space ratio
    if esr is None:
        checks.append(Check('warn', '運輸包裝空隙率', '尚未指定外箱，無法計算。', 'Art. 24'))
    else:
        ok = esr <= reg.MAX_EMPTY_SPACE_RATIO + 1e-9
        checks.append(Check('ok' if ok else 'fail', '運輸包裝空隙率',
                            f'{esr:.1%}（上限 {reg.MAX_EMPTY_SPACE_RATIO:.0%}，每箱 {units} 件）', 'Art. 24'))
    # Art. 6 recyclability grade
    if grade == '未達 C':
        checks.append(Check('fail', '可回收等級預評',
                            f'可回收材質占比 {sales.share:.1%}，低於 70%，2030 年起不得上市', 'Art. 6'))
    elif grade == 'C':
        checks.append(Check('warn', '可回收等級預評',
                            f'可回收材質占比 {sales.share:.1%}，預估等級 C；2038 年起須達 A 或 B', 'Art. 6'))
    else:
        checks.append(Check('ok', '可回收等級預評',
                            f'可回收材質占比 {sales.share:.1%}，預估等級 {grade}', 'Art. 6'))
    # Watch-list materials
    watched = [f'{reg.WATCH_FAMILIES[f]}（{w:g} g）' for f, w in sales.families.items()
               if f in reg.WATCH_FAMILIES]
    if watched:
        checks.append(Check('warn', '材質警示', '；'.join(watched), 'Art. 6'))
    else:
        checks.append(Check('ok', '材質警示', '無 EPS、無覆膜複合材質', 'Art. 6'))
    # Art. 5 PFAS
    if food_contact:
        has_report = any('PFAS' in c.test_report.upper() for c in scheme.components
                         if c.layer == 'sales')
        checks.append(Check('ok' if has_report else 'fail', 'PFAS 限制',
                            '已附 PFAS 檢測報告' if has_report else '食品接觸包裝須附 PFAS 檢測或宣告',
                            'Art. 5'))
    else:
        checks.append(Check('na', 'PFAS 限制', '非食品接觸包裝，不適用', 'Art. 5'))
    # Art. 12 labelling – pending implementing acts
    checks.append(Check('warn', '調和材質標示', '待歐盟實施細則公布後套用', 'Art. 12'))
    # Drop test is a hard gate before approval
    checks.append(Check('ok' if scheme.drop_test_passed else 'warn', '保護性驗證',
                        '已通過落摔測試' if scheme.drop_test_passed else '需完成落摔測試後方可核准', ''))
    return checks
