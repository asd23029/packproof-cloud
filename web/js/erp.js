// ERP exchange: the import template, the full export, the write-back CSV and the customer sheet.
import { LAYERS, STATUS, approve, approvalsOf, documents, evaluate, find, dimLabel, isoDate, lastApproval, migrate, pct, same } from './engine.js';
import { readXlsx, writeXlsx } from './xlsx.js';

const SKU = ['料號', '品名', '產品長cm', '產品寬cm', '產品高cm', '產品重g', '年出口歐盟量', '通路', '食品接觸', '須直立', '上方不壓貨', '每批出貨量'];
const BOM = ['方案代碼', '料號', '方案名稱', '彩盒長cm', '彩盒寬cm', '彩盒高cm', '外箱代碼', '每箱件數', '狀態',
  '包材料號', '包材名稱', '材質代碼', '包裝層級', '單件重g', '用量', '單價', '版本', '供應商', '檢測報告', '落摔測試', '生效日'];
const CARTON = ['外箱代碼', '名稱', '長cm', '寬cm', '高cm', '重量g', '單價', '訂製', '材質代碼'];
const MATERIAL = ['材質代碼', '名稱', '材質類別', '可回收', 'EPR費率元每kg'];
const BATCH = ['批號', '料號', '出貨日', '數量', '客戶'];
const DOCS = ['方案代碼', '文件', '編號', '日期', '到期日', '連結'];
const OPTIONAL = new Set(['落摔測試', '生效日', '數量', '客戶', '日期', '到期日', '連結', '須直立', '上方不壓貨', '通路', '訂製', '版本', '供應商', '檢測報告', '每箱件數', '狀態', '每批出貨量']);
const SHEETS = { 料號主檔: SKU, 包裝BOM: BOM, 外箱規格: CARTON, 材質: MATERIAL };
const EXTRA = { 出貨批號: BATCH, 佐證文件: DOCS };       // may be left out of an import
const DOC_NAMES = { drop: '落摔測試報告', recycled: '塑膠再生料來源證明', pfas: 'PFAS 檢測報告', technical: '技術文件', declaration: '歐盟符合性聲明' };

const bomRows = (p, schemes = p.schemes) => schemes.flatMap((s) => s.components.map((c) => [
  s.id, s.sku, s.name, s.box.l, s.box.w, s.box.h, s.carton, s.units, STATUS[s.status],
  c.item, c.name, c.material, LAYERS[c.layer], c.weight, c.qty, c.cost, c.version, c.supplier, c.report, s.dropTest, s.status === 'approved' ? lastApproval(p, s.id)?.effective ?? '' : '']));

export const exportWorkbook = (p) => writeXlsx([
  { name: '料號主檔', rows: [SKU, ...p.skus.map((s) => [s.sku, s.name, s.size.l, s.size.w, s.size.h, s.weight, s.annual, s.channel, s.food, s.upright, s.topClear, s.lot || ''])] },
  { name: '包裝BOM', rows: [BOM, ...bomRows(p)] },
  { name: '外箱規格', rows: [CARTON, ...p.cartons.map((c) => [c.code, c.name, c.size.l, c.size.w, c.size.h, c.weight, c.cost, c.custom, c.material])] },
  { name: '材質', rows: [MATERIAL, ...p.materials.map((m) => [m.code, m.name, m.family, m.recyclable, m.epr])] },
  { name: '出貨批號', rows: [BATCH, ...p.batches.map((b) => [b.no, b.sku, b.date, b.qty, b.customer])] },
  { name: '佐證文件', rows: [DOCS, ...p.schemes.flatMap((s) => Object.entries(p.docs[s.id] ?? {}).filter(([k, d]) => DOC_NAMES[k] && d.no).map(([k, d]) => [s.id, DOC_NAMES[k], d.no, d.date, d.expires, d.link ?? '']))] },
  { name: '核准紀錄', rows: [['料號', '方案代碼', '方案名稱', '版本', '生效日', '核准者', '核准時間', '說明', '銷售包裝總重g', '可回收占比', '空隙率', '每台合計'],
    ...p.approvals.map((a) => [a.sku, a.scheme, a.snapshot.scheme.name, `V${a.version}`, a.effective, a.by, a.at, a.note, a.snapshot.result.weight, a.snapshot.result.share, a.snapshot.result.void ?? '', a.snapshot.result.units ? a.snapshot.result.total : ''])] },
  { name: '試算結果', rows: [['方案代碼', '品名', '方案名稱', '狀態', '銷售包裝總重g', '可回收占比', '材質篩選', '外箱', '每箱件數', '空隙率', '每櫃台數', '每台包材費', '每台海運費', '每台合計'],
    ...p.schemes.map((s) => { const e = evaluate(p, s); const r = (v, n) => +v.toFixed(n);
      return [s.id, e.sku.name, s.name, STATUS[s.status], r(e.weight, 1), r(e.share, 4), e.pass ? '通過' : '待改善', e.carton ? dimLabel(e.carton.size) : '依訂單',
        e.units || '', e.void === null ? '' : r(e.void, 4), e.perContainer || '', r(e.packaging, 2), e.units ? r(e.freight, 2) : '', e.units ? r(e.total, 2) : '']; })] },
]);

/**
 * Approved packaging BOMs as UTF-8 CSV with a byte-order mark, so Excel reads the Chinese correctly.
 * The carton is a line of its own with its share per unit, so that the ERP can build the whole BOM.
 */
export function writeBackCsv(p) {
  const cell = (v) => {
    let s = String(v ?? '');
    if (typeof v === 'string' && /^[=+\-@]/.test(s)) s = `'${s}`;   // keep spreadsheets from running it as a formula
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const approved = p.schemes.filter((s) => s.status === 'approved');
  const rows = approved.flatMap((s) => {
    const a = lastApproval(p, s.id), v = a ? `V${a.version}` : '', own = bomRows(p, [s]), box = s.units > 0 && find(p.cartons, 'code', s.carton);
    if (box) own.push([...own[0].slice(0, 9), box.code, box.name, box.material, LAYERS.transport, box.weight, +(1 / s.units).toFixed(6), box.cost, '', '', '', ...own[0].slice(19)]);
    return own.map((r) => [...r, v, ...(box ? [box.size.l, box.size.w, box.size.h] : ['', '', ''])]);
  });
  return `\ufeff${[[...BOM, '核准版次', '外箱長cm', '外箱寬cm', '外箱高cm'], ...rows].map((r) => r.map(cell).join(',')).join('\r\n')}\r\n`;
}

/** Packaging data of one scheme for the customer: weights per sales unit by layer and material. */
export function customerSheet(p, scheme, about = []) {
  const e = evaluate(p, scheme), rows = scheme.components.map((c) => {
    const m = find(p.materials, 'code', c.material);
    return [e.sku.sku, e.sku.name, LAYERS[c.layer], c.item, c.name, m.name, +(c.weight * c.qty).toFixed(2), m.recyclable ? '是' : '否', c.version, c.supplier, c.report];
  });
  if (e.units) {
    const m = find(p.materials, 'code', e.carton.material);
    rows.push([e.sku.sku, e.sku.name, LAYERS.transport, e.carton.code, e.carton.name, m.name, +(e.carton.weight / e.units).toFixed(2), m.recyclable ? '是' : '否', '', '', '']);
  }
  return writeXlsx([
    { name: '摘要', rows: [['項目', '內容'], ['料號', e.sku.sku], ['品名', e.sku.name], ['方案', scheme.name], ...about,
      ['銷售包裝總重（公克）', +e.weight.toFixed(1)], ['可回收材質重量占比', pct(e.share)],
      ['彩盒尺寸（公分）', dimLabel(scheme.box)], ['外箱尺寸（公分）', e.carton ? dimLabel(e.carton.size) : '依訂單'],
      ['每箱件數', e.units || '依訂單'], ['運輸包裝空隙率', e.void === null ? '依訂單' : pct(e.void)]] },
    { name: '包材明細', rows: [['料號', '品名', '包裝層級', '包材料號', '包材名稱', '材質', '每台重量（公克）', '可回收', '版本', '供應商', '檢測報告'], ...rows] },
  ]);
}

/** Index of the supporting documents of one scheme, for the technical file. */
export function documentIndex(p, scheme) {
  const word = { ok: '已備妥', missing: '缺件', expired: '已過期' };
  return writeXlsx([{ name: '佐證文件', rows: [['料號', '方案', '文件', '對應包材', '條文', '編號', '日期', '到期日', '連結', '狀態'],
    ...documents(p, scheme).map((d) => [scheme.sku, scheme.name, d.title, d.scope, d.article, d.no, d.date ?? '', d.expires ?? '', d.link ?? '', word[d.state]])] }]);
}

export class ImportProblem extends Error {}

/**
 * Read a filled-in template. Throws ImportProblem with the sheet, row and column to fix. A file taken from
 * an ERP has no table of materials; `materials` (those in use) then stands in.
 */
export function readWorkbook(bytes, materials = null) {
  let book;
  try { book = readXlsx(bytes); } catch { throw new ImportProblem('無法讀取，請使用 .xlsx 範本'); }
  const table = {};
  for (const [name, cols] of Object.entries({ ...SHEETS, ...EXTRA })) {
    if (!book[name]) { if (EXTRA[name] || (name === '材質' && materials)) { table[name] = []; continue; } throw new ImportProblem(`缺少工作表「${name}」。`); }
    const [head = [], ...rows] = book[name], at = Object.fromEntries(head.map((h, i) => [String(h).trim(), i]));
    const missing = cols.filter((c) => !(c in at) && !OPTIONAL.has(c));
    if (missing.length) throw new ImportProblem(`工作表「${name}」缺少欄位：${missing.join('、')}。`);
    table[name] = rows.map((r, i) => {
      const raw = (c) => r[at[c]] ?? '';
      const fail = (c, why) => { throw new ImportProblem(`工作表「${name}」第 ${i + 2} 列的「${c}」${why}。`); };
      return {
        fail, text: (c) => String(raw(c)).trim(),
        bool: (c) => raw(c) === true || /^(true|1|y|yes|是|v|✓)$/i.test(String(raw(c)).trim()),
        num: (c, { min = 0, blank } = {}) => {
          if (String(raw(c)).trim() === '') return blank ?? fail(c, '沒有填');
          const v = Number(raw(c));
          if (!Number.isFinite(v)) fail(c, `不是數字：${raw(c)}`);
          if (v < min) fail(c, min > 0 ? '必須大於 0' : '不可為負數');
          return v;
        },
        date: (c, blank) => {                        // Excel serial number, 2026-12-24 or 2026/12/24
          const v = raw(c), t = String(v).trim();
          if (t === '') return blank ?? fail(c, '沒有填');
          if (typeof v === 'number' && v > 20000 && v < 80000) return new Date(Math.round((v - 25569) * 864e5)).toISOString().slice(0, 10);
          const m = t.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})/);
          const iso = m && `${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}`;
          const day = new Date(`${iso}T00:00:00Z`);
          if (!iso || Number.isNaN(+day) || day.toISOString().slice(0, 10) !== iso) fail(c, `不是日期：${t}`);
          return iso;
        },
      };
    });
  }
  const dims = (r, a, b, c) => ({ l: r.num(a, { min: 0.01 }), w: r.num(b, { min: 0.01 }), h: r.num(c, { min: 0.01 }) });
  const unique = (list, key, sheet) => { const seen = new Set(); for (const x of list) { if (seen.has(x[key])) throw new ImportProblem(`工作表「${sheet}」的代碼 ${x[key]} 重複。`); seen.add(x[key]); } };
  const index = (list, key) => new Map(list.map((x) => [x[key], x]));
  const own = table.材質.filter((r) => r.text('材質代碼')).map((r) => ({
    code: r.text('材質代碼'), name: r.text('名稱') || r.text('材質代碼'), family: r.text('材質類別') || 'other', recyclable: r.bool('可回收'), epr: r.num('EPR費率元每kg', { blank: 0 }) }));
  if (!own.length && materials) own.push(...structuredClone(materials));
  const mat = index(own, 'code');
  const cartons = table.外箱規格.filter((r) => r.text('外箱代碼')).map((r) => {
    const material = r.text('材質代碼') || 'CORR';
    if (!mat.has(material)) r.fail('材質代碼', `不在材質表：${material}`);
    return { code: r.text('外箱代碼'), name: r.text('名稱') || r.text('外箱代碼'), size: dims(r, '長cm', '寬cm', '高cm'), weight: r.num('重量g'), cost: r.num('單價'), custom: r.bool('訂製'), material };
  });
  const skus = table.料號主檔.filter((r) => r.text('料號')).map((r) => ({
    sku: r.text('料號'), name: r.text('品名') || r.text('料號'), size: dims(r, '產品長cm', '產品寬cm', '產品高cm'), weight: r.num('產品重g', { blank: 0 }),
    annual: Math.round(r.num('年出口歐盟量', { blank: 0 })), channel: r.text('通路'), food: r.bool('食品接觸'), upright: r.bool('須直立'), topClear: r.bool('上方不壓貨'), lot: Math.round(r.num('每批出貨量', { blank: 0 })) }));
  if (!skus.length) throw new ImportProblem('工作表「料號主檔」沒有資料。');
  unique(own, 'code', '材質'); unique(cartons, 'code', '外箱規格'); unique(skus, 'sku', '料號主檔');
  const known = index(skus, 'sku'), box = index(cartons, 'code'), byId = new Map();
  const layer = Object.fromEntries(Object.entries(LAYERS).map(([k, v]) => [v, k]));
  const status = Object.fromEntries(Object.entries(STATUS).flatMap(([k, v]) => [[k, k], [v, k]]));
  for (const r of table.包裝BOM) {
    const id = r.text('方案代碼');
    if (!id) continue;
    if (!byId.has(id)) {
      if (!known.has(r.text('料號'))) r.fail('料號', `不在料號主檔：${r.text('料號')}`);
      const carton = r.text('外箱代碼'), st = status[r.text('狀態')] ?? 'draft';
      if (carton && !box.has(carton)) r.fail('外箱代碼', `不在外箱規格：${carton}`);
      byId.set(id, { effective: r.date('生效日', ''), scheme: { id, sku: r.text('料號'), name: r.text('方案名稱') || id, box: dims(r, '彩盒長cm', '彩盒寬cm', '彩盒高cm'), components: [], carton,
        units: Math.round(r.num('每箱件數', { blank: 0 })), status: st, dropTest: r.bool('落摔測試') } });
    }
    if (!layer[r.text('包裝層級')]) r.fail('包裝層級', '須為銷售包裝、集合包裝或運輸包裝');
    if (!mat.has(r.text('材質代碼'))) r.fail('材質代碼', `不在材質表：${r.text('材質代碼')}`);
    byId.get(id).scheme.components.push({ item: r.text('包材料號') || r.fail('包材料號', '沒有填'), name: r.text('包材名稱'), material: r.text('材質代碼'), layer: layer[r.text('包裝層級')],
      weight: r.num('單件重g'), qty: r.num('用量', { blank: 1 }), cost: r.num('單價', { blank: 0 }), version: r.text('版本') || 'v1', supplier: r.text('供應商'), report: r.text('檢測報告') });
  }
  if (!byId.size) throw new ImportProblem('工作表「包裝BOM」沒有資料。');
  const batches = table.出貨批號.filter((r) => r.text('批號')).map((r) => {
    if (!known.has(r.text('料號'))) r.fail('料號', `不在料號主檔：${r.text('料號')}`);
    return { no: r.text('批號'), sku: r.text('料號'), date: r.date('出貨日'), qty: Math.round(r.num('數量', { blank: 0 })), customer: r.text('客戶') };
  });
  unique(batches, 'no', '出貨批號');
  const docs = {}, kind = Object.fromEntries(Object.entries(DOC_NAMES).map(([k, v]) => [v, k]));
  for (const r of table.佐證文件) {
    if (!r.text('方案代碼')) continue;
    if (!byId.has(r.text('方案代碼'))) r.fail('方案代碼', `不在包裝BOM：${r.text('方案代碼')}`);
    if (!kind[r.text('文件')]) r.fail('文件', `須為${Object.values(DOC_NAMES).join('、')}`);
    (docs[r.text('方案代碼')] ??= {})[kind[r.text('文件')]] = { no: r.text('編號'), date: r.date('日期', ''), expires: r.date('到期日', ''), link: r.text('連結') };
  }
  return { skus, materials: own, cartons, schemes: [...byId.values()], batches, docs };
}

/**
 * Combine an import with the current project. `keep` (company data) preserves approved versions and
 * shipped batches; schemes marked approved in the file become a new version when the caller may approve.
 */
export function applyImport(current, parts, { keep = false, mayApprove = true, by = '' } = {}) {
  const today = isoDate();
  const p = { ...structuredClone(current), skus: parts.skus, materials: parts.materials, cartons: parts.cartons, docs: { ...(keep ? current.docs : {}), ...parts.docs },
    schemes: parts.schemes.map((x) => ({ ...x.scheme, status: 'draft' })), approvals: keep ? structuredClone(current.approvals) : [],
    batches: keep ? [...structuredClone(current.batches).filter((b) => !parts.batches.some((n) => n.no === b.no)), ...parts.batches] : parts.batches };
  let approved = 0, waiting = 0;
  for (const { scheme, effective } of parts.schemes) {
    if (scheme.status === 'draft') continue;
    const now = find(p.schemes, 'id', scheme.id), last = lastApproval(p, scheme.id), as = { ...now, status: 'approved' };
    if (last && approvalsOf(p, scheme.sku).at(-1) === last && same(last.snapshot.scheme, as)) now.status = 'approved';
    else if (scheme.status === 'approved' && mayApprove) {
      const first = !approvalsOf(p, scheme.sku).length;
      approve(p, scheme.id, { effective: effective && (first || effective >= today) ? effective : today, note: '由 Excel 匯入', by }); approved++;
    } else { now.status = 'needs_review'; waiting++; }
  }
  return { project: migrate(p), approved, waiting };
}
