import { approve, applyChange, migrate } from './engine.js';

// Scenario data of A 公司. Same figures as the submission (tables 6 to 13); change both together.
const c = (item, name, material, weight, cost, supplier = '甲包材') =>
  ({ item, name, material, layer: 'sales', weight, qty: 1, cost, version: 'v1', supplier, report: '' });
const d = (l, w, h) => ({ l, w, h });

export const ORDERS = [
  { name: '訂單甲', lines: [['DF-12', 2], ['PS-220', 6], ['SP-02', 10]] },
  { name: '訂單乙', lines: [['DF-12', 1], ['PS-220', 10], ['SP-02', 16]] },
  { name: '訂單丙', lines: [['DF-12', 2], ['PS-220', 4], ['SP-02', 8]] },
];
export const FIXED_CARTON = 'CT-STD';
export const FREIGHT_CASES = [
  { value: 78200, label: '2025 年 12 月 11 日運價' },
  { value: 90000, label: '試算基準' },
  { value: 161300, label: '2026 年 12 月 17 日運價' },
];

export function scenario() {
  const current = () => [
    c('PK-BX-DF12', '彩盒（紙）', 'PAPER', 400, 20), c('PK-LM-DF12', '彩盒覆膜', 'LAM', 20, 2),
    c('PK-EPS-DF12', 'EPS 緩衝', 'EPS', 120, 9, '乙塑膠'), c('PK-PE-01', 'PE 袋', 'PE', 15, 2, '乙塑膠'),
    c('PK-MN-DF12', '說明書', 'PAPER', 30, 3, '丙印刷'), c('PK-TP-01', '膠帶與標籤', 'TAPE', 5, 2),
  ];
  const scheme = (id, sku, name, box, components, more = {}) =>
    ({ id, sku, name, box, components, carton: '', units: 0, status: 'draft', dropTest: false, ...more });
  const inUse = { status: 'approved', dropTest: true };
  const p = {
    company: 'A 公司（情境個案）',
    freight: { container: 90000, m3: 65 },
    fees: { subscription: 96000, setup: 80000 },
    skus: [
      { sku: 'DF-12', name: '12 吋桌上型風扇', size: d(27, 17, 36), weight: 1800, annual: 20000, channel: '經銷商', food: false, upright: true, topClear: true },
      { sku: 'PS-220', name: '電源供應器', size: d(21, 8.5, 4.6), weight: 1100, annual: 30000, channel: '經銷商與電商', food: false, upright: false, topClear: false },
      { sku: 'SP-02', name: '智慧插座', size: d(8, 6, 5), weight: 110, annual: 50000, channel: '電商', food: false, upright: false, topClear: false },
    ],
    materials: [
      { code: 'PAPER', name: '紙板', family: 'paper', recyclable: true, epr: 3 },
      { code: 'CORR', name: '瓦楞紙板', family: 'paper', recyclable: true, epr: 3 },
      { code: 'PULP', name: '紙漿模塑', family: 'pulp', recyclable: true, epr: 3 },
      { code: 'PE', name: '聚乙烯薄膜', family: 'plastic', recyclable: true, epr: 15 },
      { code: 'PP', name: '聚丙烯', family: 'plastic', recyclable: true, epr: 15 },
      { code: 'LAM', name: '覆膜（PP 複合層）', family: 'composite', recyclable: false, epr: 20 },
      { code: 'EPS', name: '發泡聚苯乙烯', family: 'eps', recyclable: false, epr: 25 },
      { code: 'TAPE', name: '膠帶與標籤', family: 'other', recyclable: false, epr: 20 },
    ],
    cartons: [
      { code: 'CT-STD', name: '固定外箱', size: d(66, 46, 50), weight: 1150, cost: 48, material: 'CORR', custom: false },
      { code: 'CT-DF12A', name: '方案 A 外箱', size: d(62, 42, 42), weight: 1116, cost: 48, material: 'CORR', custom: false },
      { code: 'CT-DF12C', name: '方案 C 外箱', size: d(58, 38, 40), weight: 900, cost: 36, material: 'CORR', custom: false },
      { code: 'CT-6040', name: '60×40 模組箱', size: d(60, 40, 42), weight: 1028, cost: 41, material: 'CORR', custom: false },
      { code: 'CT-4040', name: '40×40 模組箱', size: d(40, 40, 42), weight: 685, cost: 28, material: 'CORR', custom: false },
      { code: 'CT-4030', name: '40×30 模組箱', size: d(40, 30, 42), weight: 514, cost: 21, material: 'CORR', custom: false },
    ],
    schemes: [
      scheme('DF-12-S0', 'DF-12', '現行方案', d(30, 20, 40), current(), { carton: 'CT-STD', units: 4, ...inUse }),
      scheme('DF-12-S1', 'DF-12', '方案 A 只縮外箱', d(30, 20, 40), current(), { carton: 'CT-DF12A', units: 4 }),
      scheme('DF-12-S2', 'DF-12', '方案 B 只換材質', d(30, 20, 40), [
        c('PK-BX-DF12N', '彩盒（未覆膜）', 'PAPER', 410, 21), c('PK-PU-DF12', '紙漿模塑緩衝', 'PULP', 140, 16, '丁紙模'),
        c('PK-PE-01', 'PE 袋', 'PE', 15, 2, '乙塑膠'), c('PK-MN-DF12', '說明書', 'PAPER', 30, 3, '丙印刷'),
        c('PK-TP-01', '膠帶與標籤', 'TAPE', 5, 2)], { carton: 'CT-STD', units: 4 }),
      scheme('DF-12-S3', 'DF-12', '方案 C 全部調整', d(28, 18, 38), [
        c('PK-BX-DF12S', '縮小彩盒（未覆膜）', 'PAPER', 390, 18), c('PK-IN-DF12', '瓦楞折疊內襯', 'CORR', 90, 8, '供應商甲'),
        c('PK-PE-01', 'PE 袋', 'PE', 15, 2, '乙塑膠'), c('PK-MN-DF12', '說明書', 'PAPER', 30, 3, '丙印刷'),
        c('PK-TP-01', '膠帶與標籤', 'TAPE', 5, 2)], { carton: 'CT-DF12C', units: 4 }),
      scheme('PS-220-S0', 'PS-220', '現行方案', d(22, 10, 8), [
        c('PK-BX-PS220', '彩盒（紙）', 'PAPER', 85, 4), c('PK-PE-01', 'PE 袋', 'PE', 6, 1, '乙塑膠'),
        c('PK-MN-PS220', '說明書', 'PAPER', 12, 1, '丙印刷'), c('PK-TP-01', '膠帶與標籤', 'TAPE', 2, 1)], inUse),
      scheme('SP-02-S0', 'SP-02', '現行方案', d(9, 7, 6), [
        c('PK-BX-SP02', '彩盒（紙）', 'PAPER', 45, 2.5), c('PK-BL-SP02', '吸塑內托', 'PP', 12, 1.5, '乙塑膠'),
        c('PK-TP-01', '膠帶與標籤', 'TAPE', 2, 1)], inUse),
    ],
    docs: {}, approvals: [], batches: [], log: [],
  };
  // The specifications in use when the case starts, and what has been shipped with them.
  for (const s of p.schemes.filter((x) => x.status === 'approved')) approve(p, s.id, { effective: '2026-01-05', note: '沿用既有規格', by: '包裝課主管', at: '2026-01-05T01:30:00.000Z' });
  p.docs['DF-12-S0'] = { drop: { no: 'DT-2025-118', date: '2025-11-20', expires: '' } };
  p.batches = [
    { no: 'DF2610-02', sku: 'DF-12', date: '2026-10-15', qty: 1712, customer: '德國經銷商' },
    { no: 'DF2611-01', sku: 'DF-12', date: '2026-11-12', qty: 1712, customer: '荷蘭經銷商' },
    { no: 'PS2611-04', sku: 'PS-220', date: '2026-11-18', qty: 600, customer: '德國經銷商' },
  ];
  return migrate(p);
}

/** Table 13 of the submission: scheme C is in production when the liner changes supplier. */
export function linerCase() {
  const p = scenario(), c = p.schemes.find((s) => s.id === 'DF-12-S3');
  c.dropTest = true;
  p.docs[c.id] = { drop: { no: 'DT-2026-041', date: '2026-09-18', expires: '' } };
  c.components[1].report = 'MC-甲-0902';
  approve(p, c.id, { effective: '2026-10-01', note: '方案 C 量產', by: '包裝課主管', at: '2026-09-25T02:00:00.000Z' });
  applyChange(p, 'PK-IN-DF12', { supplier: '供應商乙', weight: 96, cost: 7.2 });
  c.dropTest = true;
  p.docs[c.id] = { drop: { no: 'DT-2026-057', date: '2026-11-06', expires: '' } };
  c.components[1].report = 'MC-乙-1103';
  approve(p, c.id, { effective: '2026-11-16', note: '內襯改向供應商乙訂購', by: '包裝課主管', at: '2026-11-10T02:00:00.000Z' });
  p.batches = [['B01', '2026-10-12'], ['B02', '2026-10-26'], ['B03', '2026-11-09'], ['B04', '2026-11-20'], ['B05', '2026-12-07']]
    .map(([no, date]) => ({ no, sku: 'DF-12', date, qty: 1712, customer: '德國經銷商' }));
  return p;
}
