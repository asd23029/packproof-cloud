// Checks the Blood program against the JavaScript it replaced, number by number: every scheme, the 1,000 random
// orders of table 13 and all 737 small orders. The JavaScript is read from the last commit that still had it.
//   node test/compare.mjs [bridge.wasm]
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, symlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { openBridge } from './bridge.mjs';

const LAST_JS = '8b9380a', dir = mkdtempSync(join(tmpdir(), 'packfit-js-'));
execFileSync('tar', ['-x', '-C', dir], { input: execFileSync('git', ['archive', LAST_JS, 'web', 'package.json'], { maxBuffer: 64e6 }) });
const js = (name) => import(join(dir, 'web/js', name));
const E = await js('engine.js'), D = await js('data.js'), blood = await openBridge(process.argv[2]);

let checks = 0, wrong = 0;
/** Numbers may differ in the last binary digits, nothing else may. */
function differ(a, b, path = '') {
  if (typeof a === 'number' && typeof b === 'number') return Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a)) || (a !== a && b !== b) ? '' : `${path}: ${a} ≠ ${b}`;
  if (a && b && typeof a === 'object' && typeof b === 'object') {
    for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) { const d = differ(a[k], b[k], `${path}.${k}`); if (d) return d; }
    return '';
  }
  return isDeepStrictEqual(a, b) ? '' : `${path}: ${JSON.stringify(a)} ≠ ${JSON.stringify(b)}`;
}
function same(name, a, b) { checks++; const d = differ(a, b); if (d) { wrong++; if (wrong < 20) console.error(`✗ ${name}${d}`); } }
const section = (title, from) => console.log(`${title}：${checks - from} 項比對`);

// ------------------------------------------------------------------ data and evaluation
let from = checks;
const clean = (p) => JSON.parse(JSON.stringify(p));
same('scenario', clean(D.scenario()), blood('scenario'));
same('liner', clean(D.linerCase()), blood('liner'));
const old = (p) => p.schemes.map((s) => {
  const e = E.evaluate(p, s), v = E.savings(p, e), l = E.loading(p, e), y = E.firstYear(p, e), x = v.base.units && e.units ? E.shipping(p, e) : null;
  return { id: s.id, weight: e.weight, share: e.share, pass: e.pass, units: e.units, void: e.void, per: e.perContainer, packaging: e.packaging, freight: e.freight, epr: e.epr, total: e.total,
    checks: e.checks.map((c) => [c.state, c.title, c.detail, c.article]), saving: [v.carton, v.box, v.price, v.total], load: l && [l.stacked, l.total, l.pallet],
    ship: x ? [x.lot, x.kept, x.full, x.from, x.to, x.pack, x.material, x.was, x.filled, x.schedule] : [], year: [y.per, y.annual, y.fee, y.next, y.breakEven], blockers: E.blockers(p, e),
    documents: E.documents(p, s, '2026-12-29').map((d) => [d.key, d.title, d.scope, d.article, d.no ?? '', d.state]) };
});
const evaluated = (name, p) => same(name, old(p), blood('evaluate', clean(p)));
evaluated('scenario ', D.scenario()); evaluated('liner ', D.linerCase());
let seed = 7;
const pick = (n) => { seed = (seed * 1664525 + 1013904223) % 4294967296; return Math.floor((seed / 4294967296) * n); };
for (let i = 0; i < 300; i++) {                                     // changed projects: other rates, limits, sizes, materials and food contact
  const p = D.scenario();
  p.freight.container = 50000 + pick(150000); p.freight.plan = pick(2) ? 'lot' : 'full'; p.skus[0].lot = pick(3) * pick(3000);
  p.rules.maxVoid = (20 + pick(60)) / 100; p.rules.recyclableScreen = (50 + pick(50)) / 100; p.skus.forEach((s) => { s.food = !pick(3); s.upright = !!pick(2); s.annual = pick(50000); });
  for (const s of p.schemes) {
    s.box = { l: 5 + pick(300) / 10, w: 5 + pick(200) / 10, h: 5 + pick(300) / 10 }; s.units = pick(3) ? pick(9) : 0; s.carton = pick(5) ? p.cartons[pick(6)].code : ''; s.dropTest = !!pick(2);
    for (const c of s.components) { c.weight = pick(3000) / 10; c.qty = 1 + pick(2); c.cost = pick(200) / 10; c.material = p.materials[pick(8)].code; c.layer = ['sales', 'sales', 'sales', 'grouped', 'transport'][pick(5)]; if (!pick(4)) c.report = 'pfas-1'; }
  }
  evaluated(`changed project ${i} `, p);
}
section('方案試算、PPWR 檢核、節省與文件', from);

// ------------------------------------------------------------------ packing
from = checks;
const p = D.scenario(), CODES = ['DF-12', 'PS-220', 'SP-02'];
const found = (order) => E.cartonCandidates(p, E.orderLines(p, CODES.map((c, i) => [c, order[i]])).filter((x) => x.qty)).map((c) => ({ code: c.carton.code, fits: c.fits, why: c.why?.text ?? '', gross: c.gross, void: c.void, total: c.total, pallet: c.pallet,
  boxes: c.placements && c.placements.map((b) => ({ l: b.l, w: b.w, h: b.h, x: b.x, y: b.y, z: b.z })) }));
function orders(list) {
  const started = performance.now(), b = blood('orders', { project: clean(p), codes: CODES, orders: list }), middle = performance.now();
  list.forEach((q, i) => same(`order ${q} `, found(q), b[i]));
  return [middle - started, performance.now() - middle].map((t) => `${(t / 1000).toFixed(1)} 秒`);
}
seed = 11;
const random = [];
while (random.length < 1000) { const q = [pick(3), pick(13), pick(19)]; if (q[0] + q[1] + q[2] >= 2 && found(q).find((c) => c.code === D.FIXED_CARTON).fits) random.push(q); }
const small = [];
for (let a = 0; a < 3; a++) for (let b = 0; b < 13; b++) for (let c = 0; c < 19; c++) if (a + b + c >= 2) small.push([a, b, c]);
const t = orders(random);
section(`1,000 筆隨機訂單（Blood ${t[0]}，JavaScript ${t[1]}）`, from);
from = checks;
orders(small); orders([[2, 6, 24], [1, 30, 20], [0, 60, 0], [0, 0, 200], [3, 200, 200], [0, 30, 60], [1, 10, 120]]);
section('小訂單全部組合與大量訂單', from);

console.log(wrong ? `${wrong} 項不同` : `全部相同，共 ${checks} 項`);
process.exitCode = wrong ? 1 : 0;
