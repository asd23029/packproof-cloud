"""Scenario dataset for 'A 公司' (a fictional small-appliance exporter).

Same figures as the competition submission: box sizes, weights, costs, cartons
and the three mixed orders. Change both together.
"""
from __future__ import annotations

from .domain import SKU, Carton, Component, Dims, Freight, Material, Project, Scheme


def materials() -> list[Material]:
    return [
        Material('PAPER', '紙／紙板', 'paper', True, 3.0),
        Material('CORR', '瓦楞紙板', 'paper', True, 3.0),
        Material('PULP', '紙漿模塑', 'pulp', True, 3.0),
        Material('PE', '聚乙烯薄膜', 'plastic', True, 15.0),
        Material('PP', '聚丙烯', 'plastic', True, 15.0),
        Material('LAM', '覆膜（PP 複合層）', 'composite', False, 20.0, '保守假設為不可回收'),
        Material('EPS', '發泡聚苯乙烯', 'eps', False, 25.0, '保守假設為不可回收'),
        Material('TAPE', '膠帶／標籤（混合）', 'other', False, 20.0, '少量附屬物，保守假設為不可回收'),
    ]


def cartons() -> list[Carton]:
    """The six candidate cartons of the mixed-order trial."""
    return [
        Carton('CT-STD', '固定外箱', Dims(66, 46, 50), 1150, 48),
        Carton('CT-DF12A', '方案 A 外箱', Dims(62, 42, 42), 1116, 48),
        Carton('CT-DF12C', '方案 C 外箱', Dims(58, 38, 40), 900, 36),
        Carton('CT-6040', '60×40 模組箱', Dims(60, 40, 42), 1028, 41),
        Carton('CT-4040', '40×40 模組箱', Dims(40, 40, 42), 685, 28),
        Carton('CT-4030', '40×30 模組箱', Dims(40, 30, 42), 514, 21),
    ]


def skus() -> list[SKU]:
    return [
        SKU('DF-12', '12 吋桌上型風扇', Dims(27, 17, 36), 1800, '中', 20_000, '經銷商',
            upright=True, top_clear=True),
        SKU('PS-220', '電源供應器', Dims(21, 8.5, 4.6), 1100, '低', 30_000, '經銷商＋電商'),
        SKU('SP-02', '智慧插座', Dims(8, 6, 5), 110, '低', 50_000, '電商'),
    ]


# Three mixed orders of the case study: {order: [(SKU, quantity), ...]}
ORDERS = {
    '訂單甲': [('DF-12', 2), ('PS-220', 6), ('SP-02', 10)],
    '訂單乙': [('DF-12', 1), ('PS-220', 10), ('SP-02', 16)],
    '訂單丙': [('DF-12', 2), ('PS-220', 4), ('SP-02', 8)],
}
FIXED_CARTON = 'CT-STD'


def _c(code, name, mat, layer, w, cost, qty=1, supplier='甲包材', report=''):
    return Component(code, name, mat, layer, w, qty, cost, 'v1', supplier, report)


def schemes() -> list[Scheme]:
    def current_bom():
        return [
            _c('PK-BX-DF12', '彩盒（紙）', 'PAPER', 'sales', 400, 20),
            _c('PK-LM-DF12', '彩盒覆膜', 'LAM', 'sales', 20, 2),
            _c('PK-EPS-DF12', 'EPS 緩衝', 'EPS', 'sales', 120, 9, supplier='乙塑膠'),
            _c('PK-PE-01', 'PE 袋', 'PE', 'sales', 15, 2, supplier='乙塑膠'),
            _c('PK-MN-DF12', '說明書', 'PAPER', 'sales', 30, 3, supplier='丙印刷'),
            _c('PK-TP-01', '膠帶與標籤', 'TAPE', 'sales', 5, 2),
        ]
    current = Scheme('DF-12-S0', 'DF-12', '現行方案', Dims(30, 20, 40), current_bom(),
                     carton_code='CT-STD', units_per_carton=4, status='approved',
                     approved_by='包裝課', drop_test_passed=True)
    carton_only = Scheme('DF-12-S1', 'DF-12', '方案 A 只縮外箱', Dims(30, 20, 40), current_bom(),
                         carton_code='CT-DF12A', units_per_carton=4,
                         note='沿用現有彩盒與內襯，包材費沿用現行數值')
    pulp = Scheme('DF-12-S2', 'DF-12', '方案 B 只換材質', Dims(30, 20, 40), [
        _c('PK-BX-DF12N', '彩盒（未覆膜）', 'PAPER', 'sales', 410, 21),
        _c('PK-PU-DF12', '紙漿模塑緩衝', 'PULP', 'sales', 140, 16, supplier='丁紙模'),
        _c('PK-PE-01', 'PE 袋', 'PE', 'sales', 15, 2, supplier='乙塑膠'),
        _c('PK-MN-DF12', '說明書', 'PAPER', 'sales', 30, 3, supplier='丙印刷'),
        _c('PK-TP-01', '膠帶與標籤', 'TAPE', 'sales', 5, 2),
    ], carton_code='CT-STD', units_per_carton=4)
    slim = Scheme('DF-12-S3', 'DF-12', '方案 C 全部調整', Dims(28, 18, 38), [
        _c('PK-BX-DF12S', '縮小彩盒（未覆膜）', 'PAPER', 'sales', 390, 18),
        _c('PK-IN-DF12', '瓦楞折疊內襯', 'CORR', 'sales', 90, 8, supplier='供應商甲'),
        _c('PK-PE-01', 'PE 袋', 'PE', 'sales', 15, 2, supplier='乙塑膠'),
        _c('PK-MN-DF12', '說明書', 'PAPER', 'sales', 30, 3, supplier='丙印刷'),
        _c('PK-TP-01', '膠帶與標籤', 'TAPE', 'sales', 5, 2),
    ], carton_code='CT-DF12C', units_per_carton=4)
    # Shipped in mixed orders, so the carton is chosen per order.
    psu = Scheme('PS-220-S0', 'PS-220', '現行方案', Dims(22, 10, 8), [
        _c('PK-BX-PS220', '彩盒（紙）', 'PAPER', 'sales', 85, 4),
        _c('PK-PE-01', 'PE 袋', 'PE', 'sales', 6, 1, supplier='乙塑膠'),
        _c('PK-MN-PS220', '說明書', 'PAPER', 'sales', 12, 1, supplier='丙印刷'),
        _c('PK-TP-01', '膠帶與標籤', 'TAPE', 'sales', 2, 1),
    ], status='approved', approved_by='包裝課', drop_test_passed=True)
    plug = Scheme('SP-02-S0', 'SP-02', '現行方案', Dims(9, 7, 6), [
        _c('PK-BX-SP02', '彩盒（紙）', 'PAPER', 'sales', 45, 2.5),
        _c('PK-BL-SP02', '吸塑內托', 'PP', 'sales', 12, 1.5, supplier='乙塑膠'),
        _c('PK-TP-01', '膠帶與標籤', 'TAPE', 'sales', 2, 1),
    ], status='approved', approved_by='包裝課', drop_test_passed=True)
    return [current, carton_only, pulp, slim, psu, plug]


def project() -> Project:
    return Project('A 公司（情境個案）', skus(), materials(), cartons(), schemes(), Freight())
