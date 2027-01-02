// Checks the Blood program against the JavaScript it replaced, number by number: every scheme, the 1,000 random
// orders of table 13 and all 737 small orders. The JavaScript is read from the last commit that still had it.
//   node test/compare.mjs [part …]        parts: schemes, orders, files, measure, pages
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, symlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { openBridge } from './bridge.mjs';

const LAST_JS = '8b9380a', dir = mkdtempSync(join(tmpdir(), 'packfit-js-'));
execFileSync('tar', ['-x', '-C', dir], { input: execFileSync('git', ['archive', LAST_JS, 'web', 'package.json'], { maxBuffer: 64e6 }) });
const js = (name) => import(join(dir, 'web/js', name));
const E = await js('engine.js'), D = await js('data.js'), blood = await openBridge(), wanted = process.argv.slice(2);
const part = (name) => !wanted.length || wanted.includes(name);

let checks = 0, wrong = 0, slack = 1e-9;
/** Numbers may differ in the last binary digits, nothing else may. */
function differ(a, b, path = '') {
  if (typeof a === 'number' && typeof b === 'number') return Math.abs(a - b) <= slack * Math.max(1, Math.abs(a)) || (a !== a && b !== b) ? '' : `${path}: ${a} ≠ ${b}`;
  if (a && b && typeof a === 'object' && typeof b === 'object') {
    for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) { const d = differ(a[k], b[k], `${path}.${k}`); if (d) return d; }
    return '';
  }
  return isDeepStrictEqual(a, b) ? '' : `${path}: ${JSON.stringify(a)} ≠ ${JSON.stringify(b)}`;
}
function same(name, a, b) { checks++; const d = differ(a, b); if (d) { wrong++; if (wrong < 20) console.error(`✗ ${name}${d}`); } }
const section = (title, from) => console.log(`${title}：${checks - from} 項比對`);
const clean = (p) => JSON.parse(JSON.stringify(p));
let seed = 7;
const pick = (n) => { seed = (seed * 1664525 + 1013904223) % 4294967296; return Math.floor((seed / 4294967296) * n); };
let from = 0;
const utf8 = new TextEncoder(), json = (x) => utf8.encode(JSON.stringify(x));

// ------------------------------------------------------------------ data and evaluation
if (part('schemes')) {
from = checks;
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
seed = 7;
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
}

// ------------------------------------------------------------------ packing
if (part('orders')) {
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
}

// ------------------------------------------------------------------ Excel and CSV
if (part('files')) {
from = checks;
const X = await js('xlsx.js'), R = await js('erp.js'), { unzipSync, strFromU8 } = await import(join(dir, 'web/vendor/fflate.js'));
const files = (bytes) => Object.fromEntries(Object.entries(unzipSync(bytes)).map(([k, v]) => [k, strFromU8(v)]));
const realDate = Date;                                              // both programs are asked on the same day
globalThis.Date = class extends realDate { constructor(...a) { super(...(a.length ? a : ['2026-12-29T02:03:04.005Z'])); } };
const both = (name, bytes, q, { keep = false, may = true, materials = false } = {}) => {
  let a;
  try { const r = R.applyImport(q, R.readWorkbook(bytes, materials ? q.materials : null), { keep, mayApprove: may, by: 'boss' }); a = clean({ project: r.project, approved: r.approved, waiting: r.waiting }); } catch (e) { if (!(e instanceof R.ImportProblem)) throw e; a = { problem: e.message }; }
  same(name, a, blood('import', Buffer.concat([json({ project: q, keep, may, materials }), Buffer.from('\n'), bytes])));
};
const edited = (q, change) => { const book = X.readXlsx(R.exportWorkbook(q)); change(book); return X.writeXlsx(Object.entries(book).map(([name, rows]) => ({ name, rows }))); };
for (const [name, q] of [['scenario ', D.scenario()], ['liner ', D.linerCase()]]) {
  same(`${name}export `, files(R.exportWorkbook(q)), files(blood.raw('export', json(q))));
  same(`${name}csv `, R.writeBackCsv(q), new TextDecoder('utf-8', { ignoreBOM: true }).decode(blood.raw('csv', json(q))));
  q.schemes.forEach((s, index) => {
    same(`${name}customer ${s.id} `, files(R.customerSheet(q, s, [['版本', 'V1']])), files(blood.raw('customer', json({ project: q, index }))));
    same(`${name}documents ${s.id} `, files(R.documentIndex(q, s)), files(blood.raw('index', json({ project: q, index }))));
  });
  for (const keep of [false, true]) for (const may of [false, true]) both(`${name}import `, R.exportWorkbook(q), q, { keep, may });
  both(`${name}own export `, blood.raw('export', json(q)), q);
  // one cell after the other is emptied or replaced
  for (const [sheet, rows] of Object.entries(X.readXlsx(R.exportWorkbook(q))).slice(0, 6)) rows[0].forEach((title, c) => {
    for (const v of ['', '很重', -1, 0, '　12 ', '2026/1/5', 46380, true, '是', '<&">', 1.5]) both(`${name}${sheet} ${title} = ${v} `, edited(q, (b) => { if (b[sheet][1]) b[sheet][1][c] = v; }), q, { keep: true });
    both(`${name}${sheet} without ${title} `, edited(q, (b) => { b[sheet] = b[sheet].map((r) => r.filter((_, i) => i !== c)); }), q);
  });
  for (const sheet of ['料號主檔', '材質', '出貨批號']) for (const materials of [false, true]) both(`${name}without ${sheet} `, edited(q, (b) => { delete b[sheet]; }), q, { materials });
  both(`${name}twice `, edited(q, (b) => { b.外箱規格.push(b.外箱規格[1]); }), q);
}
both('no workbook ', new Uint8Array([1, 2, 3]), D.scenario());
globalThis.Date = realDate;
section('Excel 與 CSV', from);
}

// ------------------------------------------------------------------ photo measuring
if (part('measure')) {
from = checks; seed = 5; slack = 1e-5;
const M = await js('measure.js'), W = 1500, H = 2000, KEYS = ['front', 'left', 'right', 'top', 'topLeft', 'topRight', 'back', 'topBack'];
const sub = (a, b) => a.map((x, i) => x - b[i]), dot = (a, b) => a.reduce((t, x, i) => t + x * b[i], 0), cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], unit = (a) => a.map((x) => x / Math.hypot(...a));
const camera = (eye, look, f) => { const z = unit(sub(look, eye)), x = unit(cross(z, [0, 0, 1])), y = cross(z, x); return (p) => { const d = sub(p, eye); return [W / 2 + (f * dot(x, d)) / dot(z, d), H / 2 + (f * dot(y, d)) / dot(z, d)]; }; };
/** A box of l × w × h with an A4 sheet in front of it, as the corners a camera would see. */
const scene = ({ l, w, h, turn, sheet, eye }) => {
  const see = camera(eye, [0, -3, h / 3], 1500), c = Math.cos(turn), s = Math.sin(turn), p = (i, j, k) => see([-c * l * i + s * w * j, s * l * i + c * w * j, h * k]), a = Math.cos(sheet), b = Math.sin(sheet);
  return { paper: [[-1, -1], [1, 1], [1, -1], [-1, 1]].map(([x, y]) => see([a * x * 14.85 - b * y * 10.5, -21 + b * x * 14.85 + a * y * 10.5, 0])), box: { front: p(0, 0, 0), left: p(1, 0, 0), right: p(0, 1, 0), top: p(0, 0, 1) },
    lid: [p(0, 0, 1), p(1, 0, 1), p(1, 1, 1), p(0, 1, 1)], sideL: [p(0, 0, 0), p(1, 0, 0), p(1, 0, 1), p(0, 0, 1)], sideR: [p(0, 0, 0), p(0, 1, 0), p(0, 1, 1), p(0, 0, 1)] };
};
/** The scene in flat greys with a little noise, four bytes a pixel. */
const paint = (s) => {
  const px = new Uint8Array(4 * W * H).fill(255), put = (i, v) => { v = Math.round(v + (pick(9) - 4)); px[i * 4] = v; px[i * 4 + 1] = v; px[i * 4 + 2] = v; };
  for (let i = 0; i < W * H; i++) put(i, 120);
  for (const [poly, level] of [[s.paper, 235], [s.sideL, 190], [s.sideR, 70], [s.lid, 215]]) {
    const m = poly.reduce((t, p) => [t[0] + p[0] / 4, t[1] + p[1] / 4], [0, 0]), q = [...poly].sort((a, b) => Math.atan2(a[1] - m[1], a[0] - m[0]) - Math.atan2(b[1] - m[1], b[0] - m[0])), xs = q.map((p) => p[0]), ys = q.map((p) => p[1]);
    for (let y = Math.max(0, Math.floor(Math.min(...ys))); y <= Math.min(H - 1, Math.max(...ys)); y++) for (let x = Math.max(0, Math.floor(Math.min(...xs))); x <= Math.min(W - 1, Math.max(...xs)); x++) if (q.every((p, i) => { const n = q[(i + 1) % 4]; return (n[0] - p[0]) * (y - p[1]) - (n[1] - p[1]) * (x - p[0]) >= 0; })) put(y * W + x, level);
  }
  return px;
};
const ask = (m, pixels, reach = 0, sheet = false) => blood('measure', Buffer.concat([json({ paper: m.paper, vague: m.paper.map((p) => !!m.vague?.has(p)), box: KEYS.map((k) => m.box[k] ?? null), firm: KEYS.map((k) => !!m.firm?.has(k)), width: W, height: H, focal: m.focal ?? 0, loose: m.loose ?? 0, reach, sheet }), Buffer.from('\n'), pixels ?? Buffer.alloc(0)]));
const told = (r) => r && { l: r.l, w: r.w, h: r.h, exact: r.exact, error: r.error, corners: KEYS.map((k) => r.corners[k]), lid: r.lid, share: r.match ?? 1, sure: r.sure ?? true };
const any = () => ({ l: 8 + pick(40), w: 8 + pick(30), h: 5 + pick(40), turn: 0.3 + pick(90) / 100, sheet: pick(628) / 100, eye: [pick(40) - 20, -85 - pick(40), 60 + pick(50)] });
const shake = (by) => (p) => [p[0] + pick(by) - by / 2, p[1] + pick(by) - by / 2];
for (let i = 0; i < 300; i++) {
  const s = scene(any()), off = shake([1, 8, 30, 300][i % 4]), m = { paper: s.paper.map(off), box: Object.fromEntries(Object.entries(s.box).map(([k, p]) => [k, off(p)])), width: W, height: H, loose: [0, 6, 16][i % 3], focal: i % 2 ? 36 : 0, firm: new Set(KEYS.filter(() => !pick(3))) };
  m.vague = new Set(m.paper.filter(() => !pick(3)));
  same(`marks ${i} `, told(M.measure(m)), ask(m));
}
for (let i = 0; i < 6; i++) {
  const s = scene(any()), px = paint(s), grey = (x, y) => { const j = 4 * (Math.min(H - 1, Math.max(0, y)) * W + Math.min(W - 1, Math.max(0, x))); return 0.299 * px[j] + 0.587 * px[j + 1] + 0.114 * px[j + 2]; }, off = shake(24), reach = 40, given = s.paper.map(off);
  const a = M.fitSheet(grey, given, reach), m = { paper: a.corners, vague: a.vague, box: Object.fromEntries(Object.entries(s.box).map(([k, p]) => [k, off(p)])), width: W, height: H, loose: 16, firm: new Set(i % 3 === 2 ? ['top'] : []) };
  same(`sheet ${i} `, { corners: a.corners, vague: a.corners.map((c) => a.vague.has(c)) }, ask({ paper: given, box: {} }, px, reach, true));
  same(`photo ${i} `, told(M.fitBox({ ...m, grey, reach })), ask(m, px, reach));
}
const photo = new Uint8Array(readFileSync(join(dir, 'web/img/sample.jpg')));
same('focal of the sample ', M.focalLength(photo), blood('focal', photo));
const u16 = (v) => [v & 255, v >> 8], u32 = (v) => [...u16(v & 65535), ...u16(v >>> 16)], tiff = [0x49, 0x49, 42, 0, ...u32(8), ...u16(1), ...u16(0x8769), ...u16(4), ...u32(1), ...u32(26), ...u32(0), ...u16(1), ...u16(0xa405), ...u16(3), ...u32(1), ...u16(26), 0, 0, ...u32(0)], exif = [0x45, 0x78, 0x69, 0x66, 0, 0, ...tiff], full = [0xff, 0xd8, 0xff, 0xe1, (exif.length + 2) >> 8, (exif.length + 2) & 255, ...exif, 0xff, 0xda, 0, 2];
for (let n = 0; n <= full.length; n++) same(`focal of ${n} bytes `, M.focalLength(new Uint8Array(full.slice(0, n))), blood('focal', new Uint8Array(full.slice(0, n))));
slack = 1e-9;
section('拍照量測', from);
}

// ------------------------------------------------------------------ pages and drawings
if (part('pages')) {
from = checks; seed = 3;
process.env.TZ = 'Asia/Taipei';
const USER = { id: 'u1', email: 'boss@example.com' }, kept = { 'packfit-session': JSON.stringify({ user: USER }) };
globalThis.localStorage = { getItem: (k) => kept[k] ?? null, setItem() {}, removeItem() {} };
globalThis.fetch = async () => ({ status: 200, json: async () => ({ url: 'http://localhost:1', key: 'k' }) });
const P = await js('pages.js'), St = await js('store.js'), W = await js('draw.js'), C = await js('cloud.js'), realDate = Date;
await C.configure();
globalThis.Date = class extends realDate { constructor(...a) { super(...(a.length ? a : ['2026-12-29T02:03:04.005Z'])); } };
const theme = {}; globalThis.document = { documentElement: { dataset: theme } }; globalThis.window = { devicePixelRatio: 1 };
const plain = (h) => h.replace(/\s+/g, ' ').replace(/> </g, '><').replace(/> /g, '>').replace(/ </g, '<').replace(/\d+\.\d{6,}/g, (x) => String(+(+x).toFixed(6)));
/** What a drawing sends to the canvas, in the form Blood hands it over. */
const strokes = (v) => {
  const out = [], r = (x) => Math.round(x * 100) / 100; let path = [], dash = false, lw = 0, arc = null;
  const c = { setTransform() {}, clearRect() {}, beginPath() { path = []; arc = null; this.done = false; }, moveTo(x, y) { path.push(r(x), r(y)); }, lineTo(x, y) { path.push(r(x), r(y)); }, closePath() { this.shape = ['p', '', '', 1.1, 0, ...path]; out.push(this.shape); },
    setLineDash(d) { dash = d.length > 0; }, stroke() { this.shape[2] = this.strokeStyle; this.shape[4] = +dash; }, arc(x, y, q) { arc = [r(x), r(y), q]; }, fill() { if (arc) out.push(['d', this.fillStyle, ...arc]); else this.shape[1] = this.fillStyle; } };
  W.mount3d({ clientWidth: 420, clientHeight: 300, getContext: () => c, isConnected: false }, { ...v, group: `${v.group}${Math.random()}` });
  return [...out, 0];
};
const showPage = (name, q, tab, { role = '', user = null, loaded = false, remote = {}, light = false, ...set } = {}) => {
  const S = St.S, zero = { sku: '', view: '', bom: '', doc: '', customer: '', batch: '', find: '', status: '', shown: 50, orderName: '', lines: {}, fixed: '', impact: null, error: '' };
  Object.assign(S, zero, set, { project: structuredClone(q), team: role ? { id: 't', name: '甲', role } : null });
  theme.theme = light ? 'light' : 'dark';
  St.settle(); P.resetViews();
  const draft = set.impact?.draft ?? {}, html = P.page[tab](loaded ? remote : undefined), list = P.views;
  const got = blood('page', { project: clean(q), tab, role, user: USER, loaded, light, ...remote, sku: set.sku, view: set.view, bom: set.bom, doc: set.doc, customer: set.customer, batch: set.batch, find: set.find, status: set.status, shown: set.shown, order: set.orderName, fixed: set.fixed, error: set.error,
    item: set.impact?.item, ...draft, lines: Object.entries(set.lines ?? {}).map(([sku, qty]) => ({ sku, qty })) });
  const a = plain(html), b = plain(got.html ?? JSON.stringify(got));
  let i = 0; while (i < a.length && a[i] === b[i]) i++;
  same(`${name}${tab} `, a === b ? '' : a.slice(Math.max(0, i - 60), i + 80), a === b ? '' : b.slice(Math.max(0, i - 60), i + 80));
  same(`${name}${tab} drawings `, list.map((v) => ({ id: v.id, count: v.placements.length })), got.views?.map((v) => ({ id: v.id, count: v.count })));
  list.forEach((v, k) => { slack = 0.011; same(`${name}${tab} ${v.id} `, strokes(v), JSON.parse(got.views[k].steps)); slack = 1e-9; });
};
const TABS = Object.keys(P.page), lines = { 'DF-12': 2, 'PS-220': 6, 'SP-02': 10 };
const odd = D.scenario(); odd.company = '<&">\''; odd.skus[0].name = "<b>'風扇'</b>"; odd.skus[1].food = true; odd.skus[2].annual = 0; odd.schemes[1].name = 'A & "B"'; odd.schemes[3].components[0].qty = 2; odd.schemes[0].status = 'needs_review'; odd.materials[0].family = '自訂'; odd.cartons[3].cost = 12.345; odd.rules.maxVoid = 0.333; odd.freight.container = 77777; odd.sample = false;
const empty = { ...D.scenario(), skus: [], schemes: [], approvals: [], batches: [], docs: {}, log: [] }, bare = D.scenario(); bare.schemes = bare.schemes.filter((s) => s.sku !== 'DF-12'); bare.approvals = bare.approvals.filter((a) => a.sku !== 'DF-12');
const many = D.scenario(); many.log = Array.from({ length: 9 }, (_, i) => ({ time: `2026-12-${20 + i}T18:0${i}:00.000Z`, text: `修改 <${i}>` })); for (let i = 0; i < 70; i++) { many.batches.push({ no: `X${i}`, sku: ['DF-12', 'SP-02', 'PS-220'][i % 3], date: `20${24 + (i % 4)}-0${1 + (i % 9)}-15`, qty: i, customer: '' }); many.skus.push({ ...many.skus[1], sku: `N${i}`, name: `品項${i}` }); }
const lot = D.scenario(); lot.freight.plan = 'lot'; lot.skus[0].lot = 1000;
const when = '2026-12-27T08:15:30.123456+00:00', remote = { audit: [{ at: when, email: 'a@b.c', text: '改 <x>' }], revisions: [{ revision: 7, saved_at: when, saved_email: 'a@b.c' }, { revision: 6, saved_at: when, saved_email: 'd@b.c' }], members: [{ user_id: 'u1', email: 'boss@example.com', role: 'admin', joined_at: when }, { user_id: 'u2', email: 'x@b.c', role: 'viewer', joined_at: when }], invites: [{ email: 'new@b.c', role: 'editor', created_at: when }] };
for (const [name, q] of [['scenario ', D.scenario()], ['liner ', D.linerCase()], ['odd ', odd], ['empty ', empty], ['bare ', bare], ['many ', many], ['lot ', lot]]) for (const tab of TABS) {
  showPage(name, q, tab, { lines });
  for (const role of ['admin', 'manager', 'editor', 'viewer']) for (const loaded of [false, true]) if (loaded || role === 'viewer' || role === 'manager') showPage(`${name}${role} `, q, tab, { role, loaded, remote, lines });
}
for (const q of [D.scenario(), D.linerCase(), odd, lot]) for (const s of q.schemes) { showPage(`view ${s.id} `, q, 'schemes', { sku: s.sku, view: s.id, light: true }); showPage(`bom ${s.id} `, q, 'bom', { bom: s.id }); showPage(`doc ${s.id} `, q, 'documents', { doc: s.id }); }
for (const find of ['風扇', 'df', 'ps-220', 'zz', ' 方案 a', 'X1']) for (const status of ['', 'draft', 'approved', 'todo', 'needs_review']) { showPage(`find ${find} ${status} `, many, 'dashboard', { find, status }); showPage(`find ${find} `, many, 'batches', { find, batch: 'X1' }); }
for (const batch of ['B01', 'B05', 'X3', 'X4', 'X0', '']) { showPage(`batch ${batch} `, D.linerCase(), 'batches', { batch }); showPage(`batch ${batch} `, many, 'batches', { batch, shown: 100 }); }
for (let i = 0; i < 60; i++) showPage(`order ${i} `, [D.scenario(), odd][i % 2], 'orders', { lines: { 'DF-12': pick(4), 'PS-220': pick(25) * pick(2), 'SP-02': pick(40) }, fixed: ['CT-STD', 'CT-4030', 'CT-6040'][i % 3], orderName: ['訂單甲', 'custom'][i % 2] });
for (const draft of [{}, { supplier: '供應商乙', weight: 96, cost: 7.2 }, { material: 'EPS' }, { weight: 90 }, { weight: 500 }]) for (const item of ['PK-IN-DF12', 'PK-PE-01', 'PK-TP-02']) for (const q of [D.scenario(), D.linerCase()]) showPage(`impact ${item} `, q, 'impact', { impact: { item, draft } });
showPage('error ', D.scenario(), 'erp', { error: '錯 <b>' });
globalThis.Date = realDate;
section('頁面與 3D 圖', from);
}

console.log(wrong ? `${wrong} 項不同` : `全部相同，共 ${checks} 項`);
process.exit(wrong ? 1 : 0);
