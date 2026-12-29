// PackFit calculation engine: packaging BOM roll-up, carton packing, PPWR pre-assessment, unit cost.
// Pure functions without DOM access, so the same file runs in the browser and in `node --test`.
// Dimensions are centimetres, weights grams, money NT$.

/** Default thresholds. Each project carries its own copy, so a company can update them. */
export const RULES = {
  version: 'PPWR-2026.12',
  maxVoid: 0.5,          // Art. 24: grouped, transport and e-commerce packaging
  targetVoid: 0.4,       // internal target for mixed orders
  recyclableScreen: 0.8, // internal screening threshold, not a PPWR performance grade
  plasticPart: 0.05,     // Article 7(5)(b): plastic parts under 5% of the packaging unit need no recycled content
  maxGross: 25,          // kg per packed carton; DHL Express (2026) advises a pallet or crate above this
};
export const rulesOf = (p) => ({ ...RULES, ...p.rules });

// Same rows as table 1 of the submission.
export const MILESTONES = [
  ['2026-08-12', '技術文件與符合性聲明', '第 15、39 條'],
  ['2026-08-12', '食品接觸包裝的 PFAS 限值', '第 5 條'],
  ['2028-08-12', '統一材質標示', '第 12 條，隨細則順延'],
  ['2030-01-01', '可回收設計分級', '第 6 條'],
  ['2030-01-01', '塑膠再生料最低含量', '第 7 條'],
  ['2030-01-01', '空隙率上限 50%', '第 24 條'],
  ['2030-01-01', '包裝減重與減積', '第 10 條'],
  ['2038-01-01', '可回收性能達 A 或 B 級', '第 6 條'],
];

export const LAYERS = { sales: '銷售包裝', grouped: '集合包裝', transport: '運輸包裝' };
export const STATUS = { draft: '草稿', approved: '已核准', needs_review: '待重新確認' };
export const FAMILIES = { paper: '紙', pulp: '紙漿', plastic: '塑膠', eps: '發泡塑膠', composite: '複合材', other: '其他' };

const EPS = 1e-6;
export const CLEARANCE = 2;                 // reserved on every axis of a carton
const PALLET = [120, 80];                   // EUR pallet
const CONTAINER = [1203, 235, 269];         // 40' high-cube container, inside
const div = (a, b) => Math.floor((a + EPS) / b);
const sum = (xs, f = (x) => x) => xs.reduce((t, x) => t + f(x), 0);

export const litres = (d) => (d.l * d.w * d.h) / 1000;
export const dimLabel = (d) => `${d.l}×${d.w}×${d.h}`;
export const usable = (d) => ({
  l: Math.max(d.l - CLEARANCE, 0), w: Math.max(d.w - CLEARANCE, 0), h: Math.max(d.h - CLEARANCE, 0),
});
export const voidRatio = (outer, content) => Math.max(0, (outer - content) / outer);

// ------------------------------------------------------------------ geometry
export function orientations(d, upright = false) {
  const { l, w, h } = d;
  const all = [[l, w, h], [l, h, w], [w, l, h], [w, h, l], [h, l, w], [h, w, l]];
  const seen = new Set();
  return all.filter((o) => {
    const key = o.join();
    if ((upright && o[2] !== h) || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Most identical boxes in a uniform grid inside `inner`. */
export function gridFit(item, inner, upright = false) {
  let best = { count: 0, o: [item.l, item.w, item.h], grid: [0, 0, 0] };
  for (const o of orientations(item, upright)) {
    const grid = [div(inner.l, o[0]), div(inner.w, o[1]), div(inner.h, o[2])];
    const count = grid[0] * grid[1] * grid[2];
    if (count > best.count) best = { count, o, grid };
  }
  return best;
}

export function gridPlacements(item, inner, count, label, upright = false) {
  const { count: max, o, grid } = gridFit(item, inner, upright);
  const out = [];
  for (let k = 0; k < grid[2]; k++)
    for (let j = 0; j < grid[1]; j++)
      for (let i = 0; i < grid[0]; i++)
        if (out.length < Math.min(max, count))
          out.push({ label, x: i * o[0], y: j * o[1], z: k * o[2], l: o[0], w: o[1], h: o[2] });
  return out;
}

/** Smallest carton for `units` upright boxes in a grid, clearance included. */
export function fitCarton(item, units) {
  let best = null;
  for (let a = 1; a <= units; a++) {
    if (units % a) continue;
    for (let b = 1; b <= units / a; b++) {
      if ((units / a) % b) continue;
      const c = units / a / b;
      for (const [p, q] of [[item.l, item.w], [item.w, item.l]]) {
        const round = (v) => Math.round(v * 10) / 10;
        let l = round(a * p + CLEARANCE), w = round(b * q + CLEARANCE);
        const h = round(c * item.h + CLEARANCE);
        if (w > l) [l, w] = [w, l];
        const d = { l, w, h };
        const v = litres(d);
        if (!best || v < best.v - EPS || (Math.abs(v - best.v) <= EPS && h < best.d.h)) best = { v, d };
      }
    }
  }
  return best.d;
}

/** Boxes of footprint a×b in one layer, mixing the two horizontal directions. */
export function perLayer(length, width, a, b) {
  let best = 0;
  for (let n = 0; n <= div(length, a); n++)
    best = Math.max(best, n * div(width, b) + div(length - n * a, b) * div(width, a));
  return best;
}
export const palletLayer = (c) => perLayer(...PALLET, c.l, c.w);
export const stackedCartons = (c) => perLayer(CONTAINER[0], CONTAINER[1], c.l, c.w) * div(CONTAINER[2], c.h);

// ------------------------------------------------------------------ mixed orders
function random(seed) {                      // mulberry32, so a result can be reproduced
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const hits = (a, x, y, z, l, w, h) =>
  x < a.x + a.l - EPS && a.x < x + l - EPS && y < a.y + a.w - EPS && a.y < y + w - EPS &&
  z < a.z + a.h - EPS && a.z < z + h - EPS;

function supported(placed, x, y, z, l, w) {
  if (z < EPS) return true;
  let area = 0;
  for (const p of placed) {
    if (Math.abs(p.z + p.h - z) > EPS) continue;
    const ox = Math.min(x + l, p.x + p.l) - Math.max(x, p.x);
    const oy = Math.min(y + w, p.y + p.w) - Math.max(y, p.y);
    if (ox > EPS && oy > EPS) {
      if (p.topClear) return false;
      area += ox * oy;
    }
  }
  return area >= l * w - 1e-3;
}

function place(sequence, inner, rnd) {
  const placed = [];
  let points = [[0, 0, 0]];
  for (const item of sequence) {
    let best = null, bestKey = null;
    for (const [x, y, z] of points) {
      for (const [l, w, h] of orientations(item.box, item.upright)) {
        if (x + l > inner.l + EPS || y + w > inner.w + EPS || z + h > inner.h + EPS) continue;
        if (placed.some((p) => hits(p, x, y, z, l, w, h))) continue;
        if (!supported(placed, x, y, z, l, w)) continue;
        const key = [rnd() < 0.5 ? z + h : z, x + y, rnd()];
        if (!best || key[0] < bestKey[0] || (key[0] === bestKey[0] &&
            (key[1] < bestKey[1] || (key[1] === bestKey[1] && key[2] < bestKey[2])))) {
          best = { label: item.label, x, y, z, l, w, h, topClear: item.topClear };
          bestKey = key;
        }
      }
    }
    if (!best) return null;
    const n = best;
    const next = [...points, [n.x + n.l, n.y, n.z], [n.x, n.y + n.w, n.z], [n.x, n.y, n.z + n.h]];
    for (const p of placed) {
      next.push([p.x + p.l, n.y, n.z], [n.x, p.y + p.w, n.z], [p.x + p.l, p.y, n.z], [p.x, p.y + p.w, n.z]);
    }
    placed.push(n);
    const seen = new Set();
    points = next.filter((q) => {
      const key = q.join();
      if (seen.has(key)) return false;
      seen.add(key);
      return !placed.some((p) => q[0] >= p.x - EPS && q[0] < p.x + p.l - EPS && q[1] >= p.y - EPS &&
        q[1] < p.y + p.w - EPS && q[2] >= p.z - EPS && q[2] < p.z + p.h - EPS);
    });
  }
  return placed;
}

/**
 * Many boxes at once: fill the carton with solid bricks of equal boxes and cut what is left into smaller
 * spaces. Every brick is complete, so whatever stands on it is carried in full. `order` says which goods
 * go first; `tall`, `deep` and `up` pick between equally valid ways to shape a brick and to cut.
 */
function bricks(order, inner, tall, deep, up) {
  const left = new Map(order.map((ln) => [ln, ln.qty])), out = [], spaces = [{ x: 0, y: 0, z: 0, l: inner.l, w: inner.w, h: inner.h }];
  let open = sum(order, (ln) => ln.qty);
  while (open && spaces.length) {
    const s = spaces.pop();
    let best = null;
    for (const ln of order) {
      const n = left.get(ln);
      if (!n) continue;
      for (const o of orientations(ln.box, ln.upright)) {
        let i = Math.floor((s.l + EPS) / o[0]), j = Math.floor((s.w + EPS) / o[1]), k = ln.topClear ? Math.min(1, Math.floor((s.h + EPS) / o[2])) : Math.floor((s.h + EPS) / o[2]);
        if (!i || !j || !k) continue;
        if (i * j * k > n) {                                        // not enough left for a full brick: a smaller one, high or flat
          if (tall) { k = Math.min(k, n); j = Math.min(j, Math.max(1, Math.floor(n / k))); i = Math.min(i, Math.max(1, Math.floor(n / (k * j)))); }
          else { i = Math.min(i, n); j = Math.min(j, Math.max(1, Math.floor(n / i))); k = Math.min(k, Math.max(1, Math.floor(n / (i * j)))); }
        }
        const full = i * j * k * o[0] * o[1] * o[2];
        if (!best || full > best.full) best = { ln, o, i, j, k, full };
      }
      if (best) break;                                              // the goods named first come first
    }
    if (!best) continue;
    const { ln, o, i, j, k } = best, l = i * o[0], w = j * o[1], h = k * o[2];
    for (let c = 0; c < k; c++) for (let b = 0; b < j; b++) for (let a = 0; a < i; a++) out.push({ label: ln.label, x: s.x + a * o[0], y: s.y + b * o[1], z: s.z + c * o[2], l: o[0], w: o[1], h: o[2], topClear: ln.topClear });
    left.set(ln, left.get(ln) - i * j * k); open -= i * j * k;
    const side = { x: s.x + l, y: s.y, z: s.z, l: s.l - l, w: deep ? s.w : w, h: s.h }, front = { x: s.x, y: s.y + w, z: s.z, l: deep ? l : s.l, w: s.w - w, h: s.h };
    const above = ln.topClear ? [] : [{ x: s.x, y: s.y, z: s.z + h, l, w, h: s.h - h }];
    spaces.push(...(up ? [side, front, ...above] : [...above, side, front]).filter((q) => q.l > EPS && q.w > EPS && q.h > EPS));
  }
  return open ? null : out;
}
const MANY = 30;
function packMany(lines, inner, rnd) {
  const some = lines.filter((ln) => ln.qty), by = (f) => [...some].sort((a, b) => f(b) - f(a)), orders = [by((x) => litres(x.box)), by((x) => litres(x.box) * x.qty), by((x) => x.box.h), by((x) => (x.topClear ? 0 : 1) + litres(x.box) / 1e6)];
  while (orders.length < 24) orders.push([...some].map((x) => [rnd(), x]).sort((a, b) => a[0] - b[0]).map((x) => x[1]));
  for (const order of orders) for (let v = 0; v < 8; v++) { const r = bricks(order, inner, v & 1, v & 2, v & 4); if (r) return r; }
  return null;
}
/**
 * Trial packing of a mixed order (problem definition: Martello, Pisinger & Vigo, 2000).
 * Every box rests on the floor or is fully supported; `upright` boxes stay standing and nothing rests
 * on `topClear` boxes. Solid bricks of equal boxes are tried first: quick, and easy to follow when
 * packing by hand. If none works, boxes are placed one by one, large ones first, in varied sequences.
 * Past 30 boxes those slow tries are cut down, so that no order holds up the page. Returns placements
 * in loading order, or null.
 */
export function packMixed(lines, carton, tries = 120, seed = 1) {
  const inner = usable(carton);
  const items = lines.flatMap((ln) => Array.from({ length: ln.qty }, () => ln));
  if (sum(items, (i) => litres(i.box)) > litres(inner) + EPS) return null;
  for (const ln of lines)
    if (ln.qty && !orientations(ln.box, ln.upright)
      .some((o) => o[0] <= inner.l + EPS && o[1] <= inner.w + EPS && o[2] <= inner.h + EPS)) return null;
  const rnd = random(seed);
  const solid = packMany(lines, inner, rnd);
  if (solid) return solid;
  if (items.length > MANY) tries = Math.min(tries, Math.floor(20000 / items.length ** 2));
  for (let t = 0; t < tries; t++) {
    const seq = items.map((i) => [-litres(i.box) * (t === 0 ? 1 : 0.3 + 1.4 * rnd()), i])
      .sort((a, b) => a[0] - b[0]).map((x) => x[1]);
    const placed = place(seq, inner, rnd);
    if (placed) return placed;
  }
  return null;
}

const cache = new Map();
export function packCached(lines, carton) {
  const key = JSON.stringify([lines, carton]);
  if (!cache.has(key)) {
    if (cache.size > 300) cache.clear();
    cache.set(key, packMixed(lines, carton));
  }
  return cache.get(key);
}

export const orderContent = (lines) => sum(lines, (ln) => litres(ln.box) * ln.qty);

/**
 * One carton checked against one order: does every item go in, is there enough room, is it light enough
 * to lift, and can it really be packed. `why` holds the first check that failed. Only 'trial' depends on
 * the search; the others are certain. Goods without a known weight leave `gross` empty.
 */
export function tryCarton(project, lines, carton) {
  const inner = usable(carton.size), goods = lines.filter((ln) => ln.qty), content = orderContent(goods), limit = rulesOf(project).maxGross;
  const gross = goods.every((ln) => ln.weight) ? (sum(goods, (ln) => ln.weight * ln.qty) + carton.weight) / 1000 : null;
  const stuck = goods.find((ln) => !orientations(ln.box, ln.upright).some((o) => o[0] <= inner.l + EPS && o[1] <= inner.w + EPS && o[2] <= inner.h + EPS));
  let why = null, placements = null;
  if (stuck) why = stuck.upright && stuck.box.h > inner.h ? { code: 'size', text: `高度不足 ${+(stuck.box.h - inner.h).toFixed(1)} 公分` } : { code: 'size', text: '單件太大' };
  else if (content > litres(inner) + EPS) why = { code: 'volume', text: '容量不足' };
  else {
    placements = packCached(lines, carton.size);
    if (!placements) why = { code: 'trial', text: '排不進去' };
    else if (gross > limit) why = { code: 'weight', text: `超過 ${limit} 公斤` };
  }
  const freight = cartonFreight(project, carton), cost = carton.cost ?? 0;
  return { carton, placements, fits: !why, why, gross, void: voidRatio(litres(carton.size), content), freight, cost, total: freight + cost, pallet: palletLayer(carton.size) };
}

/** All shared cartons checked against this order, lowest carton price plus freight first. */
export const cartonCandidates = (project, lines) => project.cartons.filter((c) => !c.custom).map((c) => tryCarton(project, lines, c))
  .sort((a, b) => a.total - b.total || litres(a.carton.size) - litres(b.carton.size));

/** The fewest cartons that keep every one of them under the weight limit. */
export const boxesNeeded = (project, lines) => {
  const lightest = Math.min(...project.cartons.filter((c) => !c.custom).map((c) => c.weight));
  return Math.ceil(sum(lines, (ln) => (ln.weight ?? 0) * ln.qty) / Math.max(1, rulesOf(project).maxGross * 1000 - lightest));
};

/** Why the first carton that works is the one to use. */
export function explain(all) {
  const i = all.findIndex((c) => c.fits), out = all.slice(0, i), has = (code) => out.some((c) => c.why.code === code);
  if (i < 0) return '';
  if (!i) return '這是最便宜的一種外箱。';
  return `另外 ${i} 種更便宜的外箱${has('trial') ? '試排後' : ''}都${has('weight') ? '超重或' : ''}放不下。`;
}

export const cartonFreight = (project, carton) =>
  (project.freight.container * litres(carton.size)) / (project.freight.m3 * 1000);

// ------------------------------------------------------------------ project lookups
export const find = (list, key, value) => list.find((x) => x[key] === value);
export const skuOf = (p, code) => find(p.skus, 'sku', code);
export const schemesFor = (p, sku) => p.schemes.filter((s) => s.sku === sku);
/** The scheme in use, which the other schemes of the item are compared with. */
export const baseline = (p, sku) =>
  schemesFor(p, sku).find((s) => s.status !== 'draft') ?? schemesFor(p, sku)[0];

export function orderLines(project, order) {
  return order.map(([code, qty]) => {
    const sku = skuOf(project, code), base = baseline(project, code), pack = sum(base.components.filter((c) => c.layer === 'sales'), (c) => c.weight * c.qty);
    return { label: code, box: base.box, qty, upright: !!sku.upright, topClear: !!sku.topClear, weight: sku.weight ? sku.weight + pack : 0 };
  });
}

// ------------------------------------------------------------------ evaluation
export function rollup(project, scheme) {
  const out = {};
  for (const layer of Object.keys(LAYERS)) out[layer] = { weight: 0, recyclable: 0, families: {} };
  for (const c of scheme.components) {
    const m = find(project.materials, 'code', c.material);
    const row = out[c.layer], w = c.weight * c.qty;
    row.weight += w;
    if (m.recyclable) row.recyclable += w;
    row.families[m.family] = (row.families[m.family] ?? 0) + w;
  }
  return out;
}

export function evaluate(project, scheme) {
  const sku = skuOf(project, scheme.sku);
  const layers = rollup(project, scheme);
  const sales = layers.sales;
  const share = sales.weight ? sales.recyclable / sales.weight : 0;
  const carton = scheme.carton ? find(project.cartons, 'code', scheme.carton) : null;
  let units = 0, ratio = null, perContainer = 0, placements = [], cartonCost = 0, epr = 0;
  if (carton) {
    const inner = usable(carton.size);
    const { count } = gridFit(scheme.box, inner, sku.upright);
    units = Math.min(scheme.units || count, count);
    if (units) {
      ratio = voidRatio(litres(carton.size), units * litres(scheme.box));
      placements = gridPlacements(scheme.box, inner, units, scheme.sku, sku.upright);
      perContainer = Math.floor((project.freight.m3 * 1000) / litres(carton.size)) * units;
      cartonCost = carton.cost / units;
      const m = find(project.materials, 'code', carton.material ?? 'CORR');
      const w = carton.weight / units;
      layers.transport.weight += w;
      if (m.recyclable) layers.transport.recyclable += w;
      epr += (w / 1000) * m.epr;
    }
  }
  let packaging = cartonCost;
  for (const c of scheme.components) {
    const per = c.layer === 'transport' && units ? units : 1;
    packaging += (c.cost * c.qty) / per;
    epr += ((c.weight * c.qty) / 1000) * find(project.materials, 'code', c.material).epr / per;
  }
  const freight = unitFreight(project, sku, perContainer);
  const ev = {
    scheme, sku, carton, layers, weight: sales.weight, share,
    pass: share >= rulesOf(project).recyclableScreen - 1e-9, units, void: ratio, perContainer, placements,
    packaging, freight, epr, total: packaging + freight,
  };
  ev.checks = runChecks(project, ev);
  ev.blocked = ev.checks.some((c) => c.state === 'fail');
  return ev;
}

const salesLines = (s) => JSON.stringify(s.components.filter((c) => c.layer === 'sales')
  .map((c) => [c.item, c.material, c.weight, c.qty]).sort());
/** One decimal, halves rounded up (0.6375 is 63.8%, whatever its binary form). */
export const pct = (v) => `${(Math.round(v * 1000 + 1e-9) / 10).toFixed(1)}%`;
const g = (v) => `${+v.toFixed(1)} 公克`;

function runChecks(project, ev) {
  const { scheme, sku } = ev, sales = ev.layers.sales, base = baseline(project, scheme.sku), rules = rulesOf(project);
  const cap = `${+(rules.maxVoid * 100).toFixed(1)}%`, floor = `${+(rules.recyclableScreen * 100).toFixed(1)}%`;
  const inUse = scheme.id === base.id;
  const boxChanged = dimLabel(scheme.box) !== dimLabel(base.box);
  const bomChanged = salesLines(scheme) !== salesLines(base);
  const cartonChanged = scheme.carton !== base.carton;
  const out = [];
  const add = (state, title, detail, article = '') => out.push({ state, title, detail, article });

  if (ev.void === null) {
    add('todo', '包裝空隙率', scheme.carton ? '彩盒放不進外箱' : '依訂單選箱', '第 24 條，最早 2030 年');
  } else {
    const ok = ev.void <= rules.maxVoid + 1e-9;
    add(ok ? 'ok' : 'fail', '包裝空隙率', `${pct(ev.void)}，${ok ? '低於' : '超過'}${rules.maxVoid === RULES.maxVoid ? '法規' : '設定'}上限 ${cap}`, '第 24 條，最早 2030 年');
  }
  add(ev.pass ? 'ok' : 'todo', '可回收材料占比', `${pct(ev.share)}，${ev.pass ? '高於' : '低於'}內部標準 ${floor}`);
  const watch = [['eps', 'EPS'], ['composite', '覆膜']].filter(([f]) => sales.families[f])
    .map(([f, name]) => `${name} ${g(sales.families[f])}`);
  add(watch.length ? 'todo' : 'ok', 'EPS 與覆膜使用情形', watch.length ? watch.join('、') : '未使用');
  const plastic = plasticParts(project, scheme), due = plastic.filter((x) => x.due), limit = `${+(rules.plasticPart * 100).toFixed(1)}%`;
  if (due.length) add('todo', '再生塑膠含量要求', `${due.map((x) => x.name).join('、')}須附來源證明`, '第 7 條，最早 2030 年');
  else add('ok', '再生塑膠含量要求', plastic.length ? `各塑膠件重量占比均低於 ${limit}，免適用` : '無塑膠件', '第 7 條，最早 2030 年');

  const baseWeight = rollup(project, base).sales.weight, diff = sales.weight - baseWeight;
  if (inUse) add('info', '包裝減量', `基準 ${g(baseWeight)}`, '第 10 條，2030 年起');
  else if (Math.abs(diff) < 1e-9) add('info', '包裝減量', '不變', '第 10 條，2030 年起');
  else add(diff < 0 ? 'ok' : 'todo', '包裝減量', `每台${diff < 0 ? '減少' : '增加'} ${g(Math.abs(diff))}包材`, '第 10 條，2030 年起');

  if (sku.food) {
    const has = scheme.components.some((c) => c.layer === 'sales' && /PFAS/i.test(c.report ?? ''));
    add(has ? 'ok' : 'fail', 'PFAS 限值', has ? '已附報告' : '須附檢測報告', '第 5 條，已適用');
  }
  if (scheme.dropTest) add('ok', '落摔測試', inUse ? '沿用既有報告' : '已通過');
  else add('todo', '落摔測試', boxChanged || bomChanged || inUse ? '待打樣後進行測試' : '待更換外箱後重測');
  add('todo', '包裝材質標示', '待相關細則公布後確認', '第 12 條，最早 2029 年');
  add('todo', '技術文件與符合性聲明', inUse ? '待備妥' : boxChanged ? '待包裝設計定案後更新' : bomChanged ? '待換料定案後更新'
    : cartonChanged ? '待外箱定案後更新' : '待備妥', '第 15、39 條，已適用');
  return out;
}

/** Plastic parts of the sales packaging, and which of them are heavy enough to need recycled content. */
export function plasticParts(project, scheme) {
  const own = scheme.components.filter((c) => c.layer === 'sales'), all = sum(own, (c) => c.weight * c.qty), limit = rulesOf(project).plasticPart;
  return own.filter((c) => ['plastic', 'eps', 'composite'].includes(find(project.materials, 'code', c.material)?.family) && c.weight * c.qty > 0)
    .map((c) => { const share = (c.weight * c.qty) / all; return { item: c.item, name: c.name, share, due: share >= limit - 1e-9 }; });
}

/** Lowest total cost among schemes that pass the screen and have no failed check. */
export const bestScheme = (evs) => evs.filter((e) => e.pass && !e.blocked && e.units)
  .sort((a, b) => a.total - b.total)[0] ?? null;

/**
 * Split the saving per unit against the scheme in use into carton, sales box and packaging price.
 * When the sales box changes, the carton part is what a carton fitted to the current box would save.
 */
export function savings(project, ev) {
  const b = evaluate(project, baseline(project, ev.scheme.sku));
  let carton = b.freight - ev.freight, box = 0;
  if (dimLabel(ev.scheme.box) !== dimLabel(b.scheme.box) && b.units) {
    const fitted = Math.floor((project.freight.m3 * 1000) / litres(fitCarton(b.scheme.box, b.units))) * b.units;
    const freight = unitFreight(project, ev.sku, fitted);
    carton = b.freight - freight;
    box = freight - ev.freight;
  }
  return { base: b, carton, box, price: b.packaging - ev.packaging, total: b.total - ev.total };
}

/**
 * Sea freight for one unit. Containers are paid for whole. With the plan 'lot' every shipment is the item's own
 * lot, however empty the last container leaves; otherwise lots fill a container and the rest goes with the next.
 */
export function unitFreight(project, sku, per) {
  const lot = project.freight.plan === 'lot' ? sku.lot : 0;
  return per > 0 ? project.freight.container * (lot > 0 ? Math.ceil(lot / per - EPS) / lot : 1 / per) : 0;
}

/**
 * Containers a year on average, with the saving split by cause. `from` and `to` are the scheme in use and `ev` under
 * the chosen plan, so `pack` is what the packaging alone saves. `schedule` is what filling the containers saves with
 * the packaging of today.
 */
export function shipping(project, ev) {
  const base = evaluate(project, baseline(project, ev.scheme.sku)), { annual } = ev.sku, lot = ev.sku.lot || base.perContainer, rate = project.freight.container;
  const keep = (per) => (annual / lot) * Math.ceil(lot / per - EPS), fill = (per) => annual / per;
  const plan = project.freight.plan === 'lot' && ev.sku.lot ? 'lot' : 'full', count = plan === 'lot' ? keep : fill, from = count(base.perContainer), to = count(ev.perContainer);
  return { lot, plan, kept: keep(ev.perContainer), full: fill(ev.perContainer), from, to, pack: (from - to) * rate, material: (base.packaging - ev.packaging) * annual,
    was: keep(base.perContainer), filled: fill(base.perContainer), schedule: (keep(base.perContainer) - fill(base.perContainer)) * rate };
}

/** Container loading by regular stacking and units per pallet layer. */
export function loading(project, ev) {
  if (!ev.units) return null;
  const stacked = stackedCartons(ev.carton.size) * ev.units;
  return { stacked, total: ev.packaging + unitFreight(project, ev.sku, stacked), pallet: palletLayer(ev.carton.size) * ev.units };
}

/** Result of switching to `ev`: annual saving, yearly saving once only the subscription is left to pay, units that pay back the system fees. */
export function firstYear(project, ev) {
  const per = savings(project, ev).total, units = ev.sku.annual;
  const fee = project.fees.subscription + project.fees.setup;
  return { per, annual: per * units, fee, next: per * units - project.fees.subscription, breakEven: per > 0 ? Math.ceil(fee / per) : null };
}

// ------------------------------------------------------------------ change impact
const bump = (v) => `v${(parseInt(String(v).replace(/\D/g, ''), 10) || 1) + 1}`;

/** Apply a change to every BOM line with `item`; approved schemes go back to review. Returns scheme ids. */
export function applyChange(project, item, change) {
  const touched = [];
  for (const s of project.schemes) {
    let hit = false;
    s.components = s.components.map((c) => {
      if (c.item !== item) return c;
      hit = true;
      // A certificate belongs to the supplier and material it was issued for.
      const report = 'supplier' in change || 'material' in change ? '' : c.report;
      return { ...c, report, ...change, version: bump(c.version) };
    });
    if (!hit) continue;
    touched.push(s.id);
    if ('weight' in change || 'material' in change) retest(project, s);
    if (s.status === 'approved') s.status = 'needs_review';
  }
  return touched;
}

export function previewChange(project, item, change) {
  const after = structuredClone(project);
  return applyChange(after, item, change).map((id) => ({
    before: evaluate(project, find(project.schemes, 'id', id)), after: evaluate(after, find(after.schemes, 'id', id)),
  }));
}

/** The drop test no longer covers this scheme: it and its report have to be renewed. */
export function retest(project, scheme) {
  scheme.dropTest = false;
  if (project.docs?.[scheme.id]?.drop) delete project.docs[scheme.id].drop;
}

// ------------------------------------------------------------------ approvals and shipped batches
const plain = (v) => (Array.isArray(v) ? v.map(plain) : v && typeof v === 'object'
  ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, plain(v[k])])) : v);
export const same = (a, b) => JSON.stringify(plain(a)) === JSON.stringify(plain(b));
export const isoDate = (d = new Date()) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);

export const approvalsOf = (p, sku) => p.approvals.filter((a) => a.sku === sku);
export const lastApproval = (p, id) => p.approvals.findLast((a) => a.scheme === id) ?? null;

/** Reasons that keep a scheme from being approved; empty when it can be. */
export function blockers(project, ev) {
  const out = ev.checks.filter((c) => c.state === 'fail').map((c) => `${c.title}：${c.detail}`);
  if (!ev.scheme.dropTest) out.push('尚未通過落摔測試');
  if (ev.scheme.carton && !ev.units) out.push('彩盒放不進外箱');
  if (!ev.scheme.components.length || !ev.weight) out.push('BOM 沒有重量');
  return out;
}

/** Item codes used with more than one weight, material or price in the same version: an ERP keeps one of each per code. */
export function itemConflicts(schemes) {
  const seen = new Map(), out = new Set();
  for (const c of schemes.flatMap((s) => s.components)) {
    const key = `${c.item}\n${c.version}`, spec = `${c.weight}|${c.material}|${c.cost}`;
    if (seen.has(key) && seen.get(key) !== spec) out.add(c.item);
    seen.set(key, spec);
  }
  return [...out];
}

/** Earliest date a new approval of this item may take effect: only the first may lie in the past. */
export const earliest = (project, sku, today = isoDate()) => (approvalsOf(project, sku).length ? today : '2000-01-01');

/** Freeze the scheme as its next version. Earlier versions stay in `approvals` untouched. */
export function approve(project, id, { effective, note = '', by = '', at = new Date().toISOString() }) {
  const scheme = find(project.schemes, 'id', id);
  for (const s of schemesFor(project, scheme.sku)) if (s !== scheme && s.status !== 'draft') s.status = 'draft';
  scheme.status = 'approved';
  const ev = evaluate(project, scheme), used = new Set(scheme.components.map((c) => c.material));
  if (ev.carton) used.add(ev.carton.material);
  const r = (v, d) => (v === null ? null : +v.toFixed(d));
  const approval = {
    sku: scheme.sku, scheme: id, version: 1 + project.approvals.filter((a) => a.scheme === id).length, effective, note, by, at,
    snapshot: structuredClone({
      scheme, sku: ev.sku, carton: ev.carton, materials: project.materials.filter((m) => used.has(m.code)), docs: project.docs[id] ?? {}, rules: rulesOf(project),
      result: { weight: r(ev.weight, 2), share: r(ev.share, 4), void: r(ev.void, 4), units: ev.units, perContainer: ev.perContainer, packaging: r(ev.packaging, 2), freight: r(ev.freight, 2), total: r(ev.total, 2) },
    }),
  };
  project.approvals.push(approval);
  return approval;
}

/** The approved version of an item in force on a date (latest effective date, then latest approval). */
export function versionAt(project, sku, date) {
  let hit = null;
  for (const a of approvalsOf(project, sku)) if (a.effective <= date && (!hit || a.effective >= hit.effective)) hit = a;
  return hit;
}

/** A project that holds only one approved snapshot, so old versions are shown with their own data. */
export const snapshotProject = (project, a) => ({
  ...project, skus: [a.snapshot.sku], materials: a.snapshot.materials, cartons: a.snapshot.carton ? [a.snapshot.carton] : [],
  schemes: [a.snapshot.scheme], docs: { [a.scheme]: a.snapshot.docs }, rules: a.snapshot.rules, approvals: [a],
});

// ------------------------------------------------------------------ supporting documents
/** Documents a scheme needs, each with what is on file and whether it is missing or out of date. */
export function documents(project, scheme, today = isoDate()) {
  const ev = evaluate(project, scheme), held = project.docs[scheme.id] ?? {}, f = ev.layers.sales.families;
  const list = scheme.components.map((c) => ({ key: `item:${c.item}`, title: '材質證明', scope: `${c.item} ${c.name} ${c.version}`, article: '', no: c.report, ...(held[`item:${c.item}`] ?? {}), ...(c.report ? { no: c.report } : { no: '' }) }));
  const add = (key, title, article) => list.push({ key, title, scope: scheme.name, article, no: '', ...(held[key] ?? {}) });
  add('drop', '落摔測試報告', '');
  if (plasticParts(project, scheme).some((x) => x.due)) add('recycled', '塑膠再生料來源證明', '第 7 條');
  if (ev.sku.food) add('pfas', 'PFAS 檢測報告', '第 5 條');
  add('technical', '技術文件', '第 15 條');
  add('declaration', '歐盟符合性聲明', '第 39 條');
  return list.map((d) => ({ ...d, state: !d.no ? 'missing' : d.expires && d.expires < today ? 'expired' : 'ok' }));
}

// ------------------------------------------------------------------ project files
/** Fill in what older or hand-made project files lack. Throws when the file is not a project. */
export function migrate(p) {
  if (!p || typeof p !== 'object' || !Array.isArray(p.skus) || !Array.isArray(p.schemes) || !Array.isArray(p.cartons) || !Array.isArray(p.materials)) throw new Error('not a project');
  p.rules = rulesOf(p); p.docs ??= {}; p.approvals ??= []; p.batches ??= []; p.log ??= [];
  p.freight ??= { container: 90000, m3: 65 }; p.freight.plan ??= 'full'; p.fees ??= { subscription: 0, setup: 0 };
  p.schemes.forEach((s) => { delete s.approvedAt; });
  p.schemes.forEach((s) => evaluate(p, s));
  // Schemes marked approved without a record get one, so every approved scheme has a version.
  p.schemes.filter((s) => s.status === 'approved' && !same(lastApproval(p, s.id)?.snapshot.scheme, s))
    .forEach((s) => approve(p, s.id, { effective: isoDate(), note: '載入時建立' }));
  return p;
}
