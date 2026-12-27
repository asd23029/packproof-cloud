// Table 13 of the submission: one fixed carton, judging by total volume, and trial packing, over 1,000 random mixed orders.
// Also finds which cartons are worth stocking. Run: node test/cartons.mjs
import * as E from '../web/js/engine.js';
import { scenario } from '../web/js/data.js';

const p = scenario(), litres = (c) => (c.l * c.w * c.h) / 1000, freight = (c) => (litres(c) * p.freight.container) / 65000, name = (c) => `${c.l}×${c.w}×${c.h}`;
const cartons = p.cartons.filter((x) => !x.custom).map((x) => x.size).sort((a, b) => litres(a) - litres(b)), all = cartons.map((_, i) => i), fixed = all.at(-1);
let seed = 11;
const pick = (n) => { seed = (seed * 1664525 + 1013904223) % 4294967296; return Math.floor((seed / 4294967296) * n); };

const orders = [];
while (orders.length < 1000) {
  const q = [pick(3), pick(13), pick(19)];
  if (q[0] + q[1] + q[2] < 2) continue;
  const lines = E.orderLines(p, [['DF-12', q[0]], ['PS-220', q[1]], ['SP-02', q[2]]]).filter((x) => x.qty);
  const fits = new Map(E.cartonCandidates(p, lines).map((c) => [name(c.carton.size), !!c.fits]));
  const row = { goods: lines.reduce((t, x) => t + litres(x.box) * x.qty, 0), fits: cartons.map((c) => fits.get(name(c))), lines, fan: q[0] > 0 };
  if (row.fits[fixed]) orders.push(row);
}
/** `fill`: the share of a carton the person expects to fill; without it the smallest carton that really fits is used. */
function run(stock, fill) {
  let cost = 0, empty = 0, over = 0, swapped = 0;
  for (const o of orders) {
    let i = fill ? stock.findIndex((k) => o.goods <= litres(cartons[k]) * fill) : 0;
    if (i < 0) i = stock.length - 1;
    const first = i;
    while (!o.fits[stock[i]]) i++;
    if (fill && i > first) swapped++;
    const c = cartons[stock[i]], v = 1 - o.goods / litres(c);
    cost += freight(c); empty += v; if (v > 0.5) over++;
  }
  const n = orders.length, pc = (x) => `${((x / n) * 100).toFixed(1)}%`;
  return { cost: cost / n, text: `${(cost / n).toFixed(1)} 元，空隙率 ${pc(empty)}，超過 50% ${pc(over)}，換箱 ${pc(swapped)}` };
}
console.log('只用固定外箱', run([fixed]).text);
for (const f of [0.6, 0.7, 0.8, 0.9]) console.log(`六種外箱，抓 ${f * 100}% 滿`, run(all, f).text);
console.log('六種外箱，系統試排', run(all).text);
for (let k = 1; k <= cartons.length; k++) {
  const sets = [...Array(2 ** cartons.length).keys()].map((m) => all.filter((i) => (m >> i) & 1)).filter((x) => x.length === k && x.includes(fixed)).map((x) => ({ x, r: run(x) })).sort((a, b) => a.r.cost - b.r.cost);
  console.log(`備 ${k} 種`, sets[0].x.map((i) => name(cartons[i])).join('、'), sets[0].r.text);
}

// Small orders leave these cartons half empty: every one of them is tall enough for a standing fan. Three lower cartons fix most of it.
{
  const more = [{ l: 30, w: 20, h: 32 }, { l: 40, w: 30, h: 22 }, { l: 40, w: 40, h: 22 }], can = (o, c) => E.tryCarton(p, o.lines, { code: name(c), size: c, weight: 0, cost: 0 }).fits;
  const best = (o, extra) => [...cartons.map((c, i) => [c, o.fits[i]]), ...extra.map((c) => [c, can(o, c)])].filter((x) => x[1]).map((x) => x[0]).sort((a, b) => litres(a) - litres(b))[0];
  const over = orders.filter((o) => o.goods / litres(best(o, [])) < 0.5);
  console.log(`超過 50% 的 ${over.length} 筆中，${over.filter((o) => !o.fan).length} 筆沒有風扇`);
  const picked = orders.map((o) => [o, best(o, more)]), mean = (f) => picked.reduce((t, x) => t + f(...x), 0) / picked.length;
  console.log(`加備 ${more.map(name).join('、')}：${mean((o, c) => freight(c)).toFixed(1)} 元，空隙率 ${(mean((o, c) => 1 - o.goods / litres(c)) * 100).toFixed(1)}%，超過 50% ${(mean((o, c) => (o.goods / litres(c) < 0.5 ? 1 : 0)) * 100).toFixed(1)}%`);
}

// Is the recommended carton really the cheapest that works? Every order of 0-2 fans, 0-12 power supplies and 0-18 plugs.
let total = 0, certain = 0, better = 0;
const unsure = [];
for (let a = 0; a < 3; a++) for (let b = 0; b < 13; b++) for (let c = 0; c < 19; c++) {
  if (a + b + c < 2) continue;
  const lines = E.orderLines(p, [['DF-12', a], ['PS-220', b], ['SP-02', c]]).filter((x) => x.qty), found = E.cartonCandidates(p, lines), i = found.findIndex((x) => x.fits);
  if (i < 0) continue;
  total++;
  const open = found.slice(0, i).filter((x) => x.why.code === 'trial');
  if (open.length) unsure.push([lines, open]); else certain++;
}
for (const [lines, open] of unsure) if (open.some((x) => E.packMixed(lines, x.carton.size, 6000, 99))) better++;
console.log(`${total} 種訂單，${certain} 種由尺寸、體積或重量即可確認，${unsure.length} 種靠試排，加試 6,000 次後 ${better} 種還能更小`);
