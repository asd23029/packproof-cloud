"""Scenario dataset for 'A 公司' (a fictional small-appliance exporter).

All figures are illustrative assumptions used to demonstrate the method;
they are not measurements from a real company.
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
    std = [
        ('CT-A', 20, 15, 15, 120, 6), ('CT-B', 25, 20, 15, 170, 8),
        ('CT-C', 30, 25, 20, 260, 11), ('CT-D', 40, 30, 30, 450, 17),
        ('CT-E', 50, 40, 30, 650, 24), ('CT-F', 62, 42, 45, 980, 40),
        ('CT-G', 66, 46, 50, 1150, 48), ('CT-H', 70, 50, 50, 1300, 54),
    ]
    out = [Carton(c, f'標準外箱 {c}', Dims(l, w, h), wt, cost) for c, l, w, h, wt, cost in std]
    out.append(Carton('CT-X-DF12', '訂製外箱 DF-12', Dims(58, 38, 40), 900, 36, custom=True))
    return out


def skus() -> list[SKU]:
    return [
        SKU('DF-12', '12 吋桌上型風扇', Dims(27, 17, 36), 1800, '中', 20_000, '經銷商'),
        SKU('PS-65', '65W 電源供應器', Dims(11, 10, 6), 320, '低', 30_000, '經銷商＋電商'),
        SKU('SP-02', '智慧插座', Dims(10, 6, 5), 110, '低', 50_000, '電商'),
    ]


def _c(code, name, mat, layer, w, cost, qty=1, supplier='甲包材', report=''):
    return Component(code, name, mat, layer, w, qty, cost, 'v1', supplier, report)


def schemes() -> list[Scheme]:
    current = Scheme('DF-12-S0', 'DF-12', '現行方案', Dims(30, 20, 40), [
        _c('PK-BX-DF12', '彩盒（紙）', 'PAPER', 'sales', 400, 20),
        _c('PK-LM-DF12', '彩盒覆膜', 'LAM', 'sales', 20, 2),
        _c('PK-EPS-DF12', 'EPS 緩衝', 'EPS', 'sales', 120, 9, supplier='乙塑膠'),
        _c('PK-PE-01', 'PE 袋', 'PE', 'sales', 15, 2, supplier='乙塑膠'),
        _c('PK-MN-DF12', '說明書', 'PAPER', 'sales', 30, 3, supplier='丙印刷'),
        _c('PK-TP-01', '膠帶與標籤', 'TAPE', 'sales', 5, 2),
    ], carton_code='CT-G', status='approved', approved_by='包裝課', drop_test_passed=True,
        note='沿用多年之經驗配置')
    pulp = Scheme('DF-12-S1', 'DF-12', '方案 B 紙漿模塑', Dims(30, 20, 40), [
        _c('PK-BX-DF12N', '彩盒（未覆膜）', 'PAPER', 'sales', 410, 21),
        _c('PK-PU-DF12', '紙漿模塑緩衝', 'PULP', 'sales', 140, 16, supplier='丁紙模'),
        _c('PK-PE-01', 'PE 袋', 'PE', 'sales', 15, 2, supplier='乙塑膠'),
        _c('PK-MN-DF12', '說明書', 'PAPER', 'sales', 30, 3, supplier='丙印刷'),
        _c('PK-TP-01', '膠帶與標籤', 'TAPE', 'sales', 5, 2),
    ], carton_code='CT-G')
    slim = Scheme('DF-12-S2', 'DF-12', '方案 C 折疊內襯＋縮盒', Dims(28, 18, 38), [
        _c('PK-BX-DF12S', '縮小彩盒（未覆膜）', 'PAPER', 'sales', 390, 18),
        _c('PK-IN-DF12', '瓦楞折疊內襯', 'CORR', 'sales', 90, 8),
        _c('PK-PE-01', 'PE 袋', 'PE', 'sales', 15, 2, supplier='乙塑膠'),
        _c('PK-MN-DF12', '說明書', 'PAPER', 'sales', 30, 3, supplier='丙印刷'),
        _c('PK-TP-01', '膠帶與標籤', 'TAPE', 'sales', 5, 2),
    ], carton_code='CT-X-DF12')
    psu = Scheme('PS-65-S0', 'PS-65', '現行方案', Dims(13, 12, 8), [
        _c('PK-BX-PS65', '彩盒（紙）', 'PAPER', 'sales', 85, 4),
        _c('PK-PE-01', 'PE 袋', 'PE', 'sales', 6, 1, supplier='乙塑膠'),
        _c('PK-MN-PS65', '說明書', 'PAPER', 'sales', 12, 1, supplier='丙印刷'),
        _c('PK-TP-01', '膠帶與標籤', 'TAPE', 'sales', 2, 1),
    ], carton_code='CT-D', status='approved', approved_by='包裝課', drop_test_passed=True)
    plug = Scheme('SP-02-S0', 'SP-02', '現行方案', Dims(12, 8, 6), [
        _c('PK-BX-SP02', '彩盒（紙）', 'PAPER', 'sales', 45, 2.5),
        _c('PK-BL-SP02', '吸塑內托', 'PP', 'sales', 12, 1.5, supplier='乙塑膠'),
        _c('PK-TP-01', '膠帶與標籤', 'TAPE', 'sales', 2, 1),
    ], carton_code='CT-D', status='approved', approved_by='包裝課', drop_test_passed=True)
    return [current, pulp, slim, psu, plug]


def project() -> Project:
    return Project('A 公司（情境個案）', skus(), materials(), cartons(), schemes(), Freight())
