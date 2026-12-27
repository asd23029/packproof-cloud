import { approve, applyChange, migrate } from './engine.js';

// Scenario data of A 公司. Same figures as the submission (tables 6 to 14); change both together.
const c = (item, name, material, weight, cost, supplier = '甲包材') =>
  ({ item, name, material, layer: 'sales', weight, qty: 1, cost, version: 'v1', supplier, report: '' });
const d = (l, w, h) => ({ l, w, h });

export const ORDERS = [
  { name: '訂單甲', lines: [['DF-12', 2], ['PS-220', 6], ['SP-02', 10]] },
  { name: '訂單乙', lines: [['DF-12', 1], ['PS-220', 10], ['SP-02', 16]] },
  { name: '訂單丙', lines: [['DF-12', 2], ['PS-220', 4], ['SP-02', 8]] },
];
/** Where the scenario's figures come from: [parameter, value used, published figure, source, link]. */
export const SOURCES = [
  ['DF-12 風扇', '彩盒 30×20×40 公分，淨重 2.1 公斤', '12 吋風扇包裝盒 37.5×16.5×38.6 公分，淨重 2.1 公斤', '風速達科技', 'https://www.fanmotor.com.tw/productdoc/%E7%84%A1%E6%89%87%E8%91%89%E9%A2%A8%E6%89%87-%E5%BF%83%E5%BD%A2.pdf'],
  ['DF-12 包裝重量', '400 公克', '歐洲市售 12 吋桌扇淨重 1.70、毛重 2.10 公斤', 'Tristar 產品資料表', 'https://static.elongroup.se/Document/Article/148728/faktablad-klimatprodukter-tristar-ve-5930.pdf'],
  ['電源供應器', '產品 21×8.5×4.6 公分，1.1 公斤', 'GST220A 為 21×8.5×4.6 公分，1.1 公斤', '明緯 MEAN WELL', 'https://www.meanwell.com/Upload/PDF/GST220A/GST220A-SPEC.PDF'],
  ['智慧插座', '產品 6.8×3.8×3.5 公分，83 公克', '友訊 DSP-W118 為 6.8×3.8×3.5 公分，83 公克', '3CTown', 'https://www.3ctown.com.tw/product_show.php?product_code=0000000070816'],
  ['智慧插座彩盒', '9×7×6 公分', 'TRETAKT 智慧插座包裝 9×7×6 公分', 'IKEA', 'https://www.ikea.gr/en/products/tretakt-smart-plug/80540349/'],
  ['外箱單價', '66×46×50 公分 64 元，60×40×42 公分 55 元', '70×45×50 公分 75 元，60×40×40 公分 65 元', '正欣紙器', 'https://www.chinshin.com.tw/index.php?action=product'],
  ['外箱大量採購', '較零買低約 15%', '500 個以上的單價平均低約 15%', '安成紙器', 'https://www.boxes.com.tw/item.html'],
  ['外箱重量', '每平方公尺 880 公克', '50×30×50 公分五層紙箱 1,120 公克，換算每平方公尺 875 公克', '建辰紙業', 'https://www.ch3911.com.tw/index.php?route=product/product&product_id=362'],
  ['每箱毛重上限', '25 公斤', '25 公斤以內可用紙箱，超過時建議改用棧板或木箱', 'DHL Express（2026 年）', 'https://www.dhl.com/discover/content/dam/slovakia/Packing%20Guide%20-%20Large%20and%20Palletised%20Goods%202026.pdf'],
  ['緩衝材單價', 'EPS 9 元，紙漿模塑 21 元', 'EPS 15 至 30 元，紙漿模塑 35 至 80 元，為 2.3 至 2.7 倍', '圓廣印刷', 'https://www.rtadv.com/zhijiang-mosu-baozhuang-zhinan/'],
  ['40 呎高櫃內徑', '12.03×2.35×2.69 公尺', '12.032×2.352×2.69 公尺', '長榮海運', 'https://www.evergreen-shipping.com.ph/container-specifications'],
  ['每櫃可用體積', '65 立方公尺', '40 呎高櫃實用約 67 立方公尺', '民生國際物流', 'https://www.mingsung.com.tw/resources/container-specifications'],
  ['每櫃海運費', '90,000 元，約 2,717 美元', '歐洲線年約喊價每 40 呎櫃 2,500 至 2,800 美元', '工商時報', 'https://www.ctee.com.tw/news/20261127701241-430503'],
  ['海運費情境', '78,200 元、161,300 元', '上海至鹿特丹 2,361、4,869 美元', 'Drewry', 'https://www.drewry.co.uk/world-container-index-assessed-by-drewry'],
  ['EPR 費率', '紙類 0.6、硬質塑膠 43.2、軟質塑膠 46.7 元', '每公斤 0.017、1.22、1.32 歐元，以 35.4 元換算', 'Verpact（荷蘭，2026 年）', 'https://www.verpact.nl/en/rates'],
  ['年度訂閱費', '96,000 元', '每人每月 19 美元，13 人一年約 98,000 元', 'Ragic', 'https://www.ragic.com/intl/zh-TW/pricing'],
];
export const FIXED_CARTON = 'CT-STD';
export const FREIGHT_CASES = [
  { value: 78200, label: '2025/12/11' },
  { value: 90000, label: '基準' },
  { value: 161300, label: '2026/12/17' },
];

export function scenario() {
  const current = () => [
    c('PK-BX-DF12', '彩盒（紙）', 'PAPER', 210, 16), c('PK-LM-DF12', '彩盒覆膜', 'LAM', 20, 2),
    c('PK-EPS-DF12', 'EPS 緩衝', 'EPS', 120, 9, '乙塑膠'), c('PK-PE-01', 'PE 袋', 'PE', 15, 2, '乙塑膠'),
    c('PK-SP-DF12', '紙隔板', 'PAPER', 30, 3), c('PK-TP-01', '膠帶與標籤', 'TAPE', 5, 2),
  ];
  const scheme = (id, sku, name, box, components, more = {}) =>
    ({ id, sku, name, box, components, carton: '', units: 0, status: 'draft', dropTest: false, ...more });
  const inUse = { status: 'approved', dropTest: true };
  const p = {
    company: 'A 公司（情境個案）', sample: true,
    freight: { container: 90000, m3: 65, plan: 'full' },
    fees: { subscription: 96000, setup: 80000 },
    skus: [
      { sku: 'DF-12', name: '12 吋桌上型風扇', size: d(27, 17, 36), weight: 2100, annual: 20000, channel: '經銷商', food: false, upright: true, topClear: true, lot: 1712 },
      { sku: 'PS-220', name: '電源供應器', size: d(21, 8.5, 4.6), weight: 1100, annual: 30000, channel: '經銷商與電商', food: false, upright: false, topClear: false, lot: 0 },
      { sku: 'SP-02', name: '智慧插座', size: d(6.8, 3.8, 3.5), weight: 83, annual: 50000, channel: '電商', food: false, upright: false, topClear: false, lot: 0 },
    ],
    materials: [
      { code: 'PAPER', name: '紙板', family: 'paper', recyclable: true, epr: 0.6 },
      { code: 'CORR', name: '瓦楞紙板', family: 'paper', recyclable: true, epr: 0.6 },
      { code: 'PULP', name: '紙漿模塑', family: 'pulp', recyclable: true, epr: 0.6 },
      { code: 'PE', name: '聚乙烯薄膜', family: 'plastic', recyclable: true, epr: 46.7 },
      { code: 'PP', name: '聚丙烯', family: 'plastic', recyclable: true, epr: 43.2 },
      { code: 'LAM', name: '覆膜（PP 複合層）', family: 'composite', recyclable: false, epr: 46.7 },
      { code: 'EPS', name: '發泡聚苯乙烯', family: 'eps', recyclable: false, epr: 43.2 },
      { code: 'TAPE', name: '膠帶與標籤', family: 'other', recyclable: false, epr: 46.7 },
    ],
    cartons: [
      { code: 'CT-STD', name: '固定外箱', size: d(66, 46, 50), weight: 1890, cost: 64, material: 'CORR', custom: false },
      { code: 'CT-DF12A', name: '方案 A 外箱', size: d(62, 42, 42), weight: 1540, cost: 64, material: 'CORR', custom: false },
      { code: 'CT-DF12C', name: '方案 C 外箱', size: d(58, 38, 40), weight: 1320, cost: 48, material: 'CORR', custom: false },
      { code: 'CT-6040', name: '60×40 模組箱', size: d(60, 40, 42), weight: 1440, cost: 55, material: 'CORR', custom: false },
      { code: 'CT-4040', name: '40×40 模組箱', size: d(40, 40, 42), weight: 1150, cost: 45, material: 'CORR', custom: false },
      { code: 'CT-4030', name: '40×30 模組箱', size: d(40, 30, 42), weight: 890, cost: 34, material: 'CORR', custom: false },
    ],
    schemes: [
      scheme('DF-12-S0', 'DF-12', '現行方案', d(30, 20, 40), current(), { carton: 'CT-STD', units: 4, ...inUse }),
      scheme('DF-12-S1', 'DF-12', '方案 A 只縮外箱', d(30, 20, 40), current(), { carton: 'CT-DF12A', units: 4 }),
      scheme('DF-12-S2', 'DF-12', '方案 B 只換材質', d(30, 20, 40), [
        c('PK-BX-DF12N', '彩盒（未覆膜）', 'PAPER', 220, 17), c('PK-PU-DF12', '紙漿模塑緩衝', 'PULP', 140, 21, '丁紙模'),
        c('PK-PE-01', 'PE 袋', 'PE', 15, 2, '乙塑膠'), c('PK-SP-DF12', '紙隔板', 'PAPER', 30, 3),
        c('PK-TP-01', '膠帶與標籤', 'TAPE', 5, 2)], { carton: 'CT-STD', units: 4 }),
      scheme('DF-12-S3', 'DF-12', '方案 C 全部調整', d(28, 18, 38), [
        c('PK-BX-DF12S', '縮小彩盒（未覆膜）', 'PAPER', 200, 15), c('PK-IN-DF12', '瓦楞折疊內襯', 'CORR', 90, 8, '供應商甲'),
        c('PK-PE-01', 'PE 袋', 'PE', 15, 2, '乙塑膠'), c('PK-SP-DF12', '紙隔板', 'PAPER', 30, 3),
        c('PK-TP-01', '膠帶與標籤', 'TAPE', 5, 2)], { carton: 'CT-DF12C', units: 4 }),
      scheme('PS-220-S0', 'PS-220', '現行方案', d(22, 10, 8), [
        c('PK-BX-PS220', '彩盒（紙）', 'PAPER', 85, 4), c('PK-PE-02', '小 PE 袋', 'PE', 6, 1, '乙塑膠'),
        c('PK-SP-PS220', '紙隔板', 'PAPER', 12, 1), c('PK-TP-02', '小標籤', 'TAPE', 2, 1)], inUse),
      scheme('SP-02-S0', 'SP-02', '現行方案', d(9, 7, 6), [
        c('PK-BX-SP02', '彩盒（紙）', 'PAPER', 45, 2.5), c('PK-BL-SP02', '吸塑內托', 'PP', 12, 1.5, '乙塑膠'),
        c('PK-TP-02', '小標籤', 'TAPE', 2, 1)], inUse),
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
