import test from 'node:test';
import assert from 'node:assert/strict';
import { evaluate, find, isoDate, lastApproval, versionAt, itemConflicts } from '../web/js/engine.js';
import { scenario, linerCase } from '../web/js/data.js';
import { readXlsx, writeXlsx } from '../web/js/xlsx.js';
import { applyImport, exportWorkbook, readWorkbook, customerSheet, documentIndex, writeBackCsv, ImportProblem } from '../web/js/erp.js';

const importWorkbook = (bytes, p, opts) => applyImport(p, readWorkbook(bytes), opts).project;

test('workbook round trip keeps every result', () => {
  const p = scenario(), back = importWorkbook(exportWorkbook(p), p);
  assert.deepEqual(back.skus, p.skus);
  assert.deepEqual(back.cartons, p.cartons);
  assert.deepEqual(back.materials, p.materials);
  assert.deepEqual(back.schemes, p.schemes);
  assert.deepEqual(back.batches, p.batches);
  assert.deepEqual(back.approvals.map((a) => [a.scheme, a.version, a.effective]), p.approvals.map((a) => [a.scheme, a.version, a.effective]));
  assert.equal(back.docs['DF-12-S0'].drop.no, 'DT-2025-118');
  p.schemes.forEach((s, i) => assert.equal(evaluate(back, back.schemes[i]).total, evaluate(p, s).total));
});

test('special characters survive', () => {
  const rows = [['欄位', 'n'], ['A&B <甲> "乙"', 1.5], [true, ''], ['  前後空白  ', 0]];
  assert.deepEqual(readXlsx(writeXlsx([{ name: '測&試', rows }])), { '測&試': [rows[0], rows[1], [true], rows[3]] });
});

test('import explains what to fix', () => {
  const p = scenario();
  const broken = (sheet, row, column, value) => {
    const book = readXlsx(exportWorkbook(p));
    book[sheet][row][book[sheet][0].indexOf(column)] = value;
    return writeXlsx(Object.entries(book).map(([name, rows]) => ({ name, rows })));
  };
  const message = (bytes) => { try { importWorkbook(bytes, p); } catch (e) { assert.ok(e instanceof ImportProblem); return e.message; } return ''; };
  assert.match(message(new Uint8Array([1, 2, 3])), /\.xlsx 範本/);
  assert.equal(message(broken('包裝BOM', 1, '單件重g', '很重')), '工作表「包裝BOM」第 2 列的「單件重g」不是數字：很重。');
  assert.equal(message(broken('包裝BOM', 3, '材質代碼', 'XXX')), '工作表「包裝BOM」第 4 列的「材質代碼」不在材質表：XXX。');
  assert.equal(message(broken('外箱規格', 1, '長cm', 0)), '工作表「外箱規格」第 2 列的「長cm」必須大於 0。');
  assert.equal(message(broken('出貨批號', 1, '出貨日', '2026-02-30')), '工作表「出貨批號」第 2 列的「出貨日」不是日期：2026-02-30。');
  assert.equal(message(broken('佐證文件', 1, '文件', '其他')).slice(0, 25), '工作表「佐證文件」第 2 列的「文件」須為落摔測試');
  assert.equal(message(broken('料號主檔', 2, '料號', 'DF-12')), '工作表「料號主檔」的代碼 DF-12 重複。');
});

test('write-back holds approved schemes only', () => {
  const p = scenario(), csv = writeBackCsv(p);
  assert.ok(csv.startsWith('\ufeff方案代碼,'));
  assert.ok(csv.includes('DF-12-S0') && !csv.includes('DF-12-S3'));
  const rows = csv.trim().split('\r\n').map((r) => r.split(',')), at = (c) => rows[0].indexOf(c), box = rows.find((r) => r[at('包材料號')] === 'CT-STD');
  assert.deepEqual([box[at('包裝層級')], box[at('用量')], box[at('單件重g')], box[at('核准版次')], box[at('外箱長cm')], box[at('外箱高cm')]], ['運輸包裝', '0.25', '1890', 'V1', '66', '50'], 'the ERP needs the carton to build the BOM');
  p.schemes[0].components[0].supplier = '=1+1';
  assert.ok(writeBackCsv(p).includes("'=1+1"));
});

test('customer sheet lists the carton share', () => {
  const p = scenario(), rows = readXlsx(customerSheet(p, find(p.schemes, 'id', 'DF-12-S3')))['包材明細'];
  assert.deepEqual(rows.at(-1).slice(2, 8), ['運輸包裝', 'CT-DF12C', '方案 C 外箱', '瓦楞紙板', 330, '是']);
  assert.ok(readXlsx(customerSheet(p, find(p.schemes, 'id', 'SP-02-S0')))['摘要']);
});

test('one item code has one specification', () => {
  const p = scenario();
  assert.deepEqual(itemConflicts(p.schemes), []);
  find(p.schemes, 'id', 'PS-220-S0').components[1].item = 'PK-PE-01';
  assert.deepEqual(itemConflicts(p.schemes), ['PK-PE-01']);
  find(p.schemes, 'id', 'PS-220-S0').components[1].version = 'v2';
  assert.deepEqual(itemConflicts(p.schemes), []);
});

test('a file taken from an ERP may leave out the materials', () => {
  const p = scenario(), book = readXlsx(exportWorkbook(p));
  delete book['材質'];
  const bytes = writeXlsx(Object.entries(book).map(([name, rows]) => ({ name, rows })));
  assert.throws(() => readWorkbook(bytes), ImportProblem);
  assert.deepEqual(readWorkbook(bytes, p.materials).materials, p.materials);
});

test('company imports keep approved versions and batches', () => {
  const p = linerCase(), book = readXlsx(exportWorkbook(p)), bom = book['包裝BOM'], col = (c) => bom[0].indexOf(c);
  // Unchanged file: nothing new is approved.
  let r = applyImport(p, readWorkbook(exportWorkbook(p)), { keep: true });
  assert.deepEqual([r.approved, r.waiting, r.project.approvals.length], [0, 0, p.approvals.length]);
  // The approved liner gets heavier in the file.
  bom.find((x) => x[col('方案代碼')] === 'DF-12-S3' && x[col('包材料號')] === 'PK-IN-DF12')[col('單件重g')] = 99;
  const bytes = writeXlsx(Object.entries(book).map(([name, rows]) => ({ name, rows })));
  r = applyImport(p, readWorkbook(bytes), { keep: true, mayApprove: false });
  assert.deepEqual([r.approved, r.waiting, find(r.project.schemes, 'id', 'DF-12-S3').status], [0, 1, 'needs_review']);
  r = applyImport(p, readWorkbook(bytes), { keep: true, by: 'boss' });
  assert.deepEqual([r.approved, lastApproval(r.project, 'DF-12-S3').version, lastApproval(r.project, 'DF-12-S3').effective], [1, 3, isoDate()], 'no back-dating');
  assert.equal(versionAt(r.project, 'DF-12', '2026-10-20').version, 1);
  assert.equal(r.project.batches.length, 5);
});

test('Excel dates arrive as serial numbers', () => {
  const p = scenario(), book = readXlsx(exportWorkbook(p));
  book['出貨批號'][1][2] = 46380; book['出貨批號'][2][2] = '2026/1/5';
  const parts = readWorkbook(writeXlsx(Object.entries(book).map(([name, rows]) => ({ name, rows }))));
  assert.deepEqual(parts.batches.slice(0, 2).map((b) => b.date), ['2026-12-24', '2026-01-05']);
});

test('three hundred items import and evaluate quickly', () => {
  const p = scenario(), base = p.schemes.slice(0, 4), sku = p.skus[0];
  p.skus = Array.from({ length: 300 }, (_, i) => ({ ...sku, sku: `K${i}` }));
  p.schemes = p.skus.flatMap((k) => base.map((s, j) => ({ ...structuredClone(s), sku: k.sku, id: `${k.sku}-S${j}` })));
  p.approvals = []; p.batches = []; p.docs = {};
  const t0 = performance.now(), q = importWorkbook(exportWorkbook(p), p);
  q.schemes.forEach((s) => evaluate(q, s));
  assert.equal(q.approvals.length, 300);
  assert.ok(JSON.stringify(q).length < 6e6, 'fits the 8 MB limit');
  assert.ok(performance.now() - t0 < 8000, `${performance.now() - t0} ms`);
});

test('document index shows gaps', () => {
  const p = linerCase(), rows = readXlsx(documentIndex(p, find(p.schemes, 'id', 'DF-12-S3')))['佐證文件'];
  assert.ok(rows.some((r) => r[2] === '材質證明' && r[5] === 'MC-乙-1103' && r[9] === '已備妥'));
  assert.ok(rows.some((r) => r[2] === '歐盟符合性聲明' && r[9] === '缺件'));
});
