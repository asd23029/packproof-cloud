// Locks the figures printed in the submission. If one of these fails, the site and the paper disagree.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as E from '../web/js/engine.js';
import { scenario, linerCase, ORDERS, FIXED_CARTON } from '../web/js/data.js';

const round = (v, n = 0) => Number((v + 1e-9).toFixed(n));
const ev = (p, id) => E.evaluate(p, E.find(p.schemes, 'id', id));
const detail = (e, title) => e.checks.find((c) => c.title === title).detail;

test('table 8: specification and unit cost of the four schemes', () => {
  const p = scenario();
  const rows = {
    'DF-12-S0': [400, 63.8, false, 36.8, 1712, 50, 52.6, 102.6], 'DF-12-S1': [400, 63.8, false, 12.2, 2376, 50, 37.9, 87.9],
    'DF-12-S2': [410, 98.8, true, 36.8, 1712, 61, 52.6, 113.6], 'DF-12-S3': [340, 98.5, true, 13.1, 2948, 42, 30.5, 72.5],
  };
  for (const [id, want] of Object.entries(rows)) {
    const e = ev(p, id);
    assert.deepEqual([e.weight, round(e.share * 100, 1), e.pass, round(e.void * 100, 1), e.perContainer,
      round(e.packaging, 1), round(e.freight, 1), round(e.total, 1)], want, id);
    assert.equal(e.units, 4);
  }
  assert.equal(E.bestScheme(E.schemesFor(p, 'DF-12').map((s) => E.evaluate(p, s))).scheme.id, 'DF-12-S3');
});

test('producer fees in the Netherlands, 2026 rates', () => {
  const p = scenario();
  assert.deepEqual(p.schemes.slice(0, 4).map((s) => round(E.evaluate(p, s).epr / 35.4, 2)), [0.21, 0.21, 0.04, 0.04]);
});

test('table 9: three sources of the saving', () => {
  const p = scenario(), s = E.savings(p, ev(p, 'DF-12-S3'));
  assert.deepEqual([s.carton, s.box, s.price, s.total].map((v) => round(v, 2)), [14.69, 7.35, 8, 30.04]);
  assert.deepEqual([s.carton, s.box, s.price, s.total].map((v) => round(v * 20000)), [293826, 146992, 160000, 600818]);
  const a = E.savings(p, ev(p, 'DF-12-S1'));
  assert.deepEqual([a.carton, a.box, a.price].map((v) => round(v, 2)), [14.69, 0, 0]);
});

test('table 10: stacking and pallet layers', () => {
  const p = scenario();
  const rows = { 'DF-12-S0': [1800, 100, 8], 'DF-12-S1': [2304, 89.1, 8], 'DF-12-S2': [1800, 111, 8], 'DF-12-S3': [3024, 71.8, 16] };
  for (const [id, want] of Object.entries(rows)) {
    const x = E.loading(p, ev(p, id));
    assert.deepEqual([x.stacked, round(x.total, 1), x.pallet], want, id);
  }
});

test('table 12: three mixed orders', () => {
  const p = scenario(), fixed = E.find(p.cartons, 'code', FIXED_CARTON);
  const want = [['60×40×42', 58.9, 38.2, 140, 4], ['40×40×42', 68.6, 29.1, 93, 6], ['60×40×42', 61.7, 42.4, 140, 4]];
  const before = [], after = [], money = [];
  ORDERS.forEach((o, i) => {
    const all = E.cartonCandidates(p, E.orderLines(p, o.lines));
    const best = all.find((c) => c.fits), now = all.find((c) => c.carton === fixed);
    assert.ok(now.fits);
    assert.deepEqual([E.dimLabel(best.carton.size), round(now.void * 100, 1), round(best.void * 100, 1), round(best.freight), best.pallet], want[i]);
    assert.equal(round(now.freight), 210);
    assert.equal(now.pallet, 2);
    before.push(now.void); after.push(best.void); money.push(best.freight);
  });
  const mean = (xs) => xs.reduce((a, b) => a + b) / xs.length;
  assert.deepEqual([round(mean(before) * 100, 1), round(mean(after) * 100, 1), round(mean(money))], [63.1, 36.5, 124]);
});

test('table 14: PPWR pre-assessment', () => {
  const p = scenario();
  const rows = {
    'DF-12-S0': ['基準 400 公克', '沿用既有報告', '待備妥', '彩盒覆膜、EPS 緩衝須附來源證明'], 'DF-12-S1': ['不變', '待更換外箱後重測', '待外箱定案後更新', '彩盒覆膜、EPS 緩衝須附來源證明'],
    'DF-12-S2': ['每台增加 10 公克包材', '待打樣後進行測試', '待換料定案後更新', '各塑膠件重量占比均低於 5%，免適用'],
    'DF-12-S3': ['每台減少 60 公克包材', '待打樣後進行測試', '待包裝設計定案後更新', '各塑膠件重量占比均低於 5%，免適用'],
  };
  for (const [id, want] of Object.entries(rows)) {
    const e = ev(p, id);
    assert.deepEqual(['包裝減量', '落摔測試', '技術文件與符合性聲明', '再生塑膠含量要求'].map((t) => detail(e, t)), want, id);
    assert.equal(e.blocked, false);
  }
});

test('table 24: only filled lots save freight', () => {
  const p = scenario(), of = (id) => { const x = E.shipping(p, ev(p, id)); return [round(x.from, 1), round(x.to, 1), Math.round(x.pack), Math.round(x.schedule)]; };
  const plan = (name, lot) => { p.freight.plan = name; p.skus[0].lot = lot; };
  assert.deepEqual([of('DF-12-S1'), of('DF-12-S2'), of('DF-12-S3')], [[11.7, 8.4, 293826, 0], [11.7, 11.7, 0, 0], [11.7, 6.8, 440818, 0]]);
  plan('lot', 1712);
  assert.deepEqual(of('DF-12-S3'), [11.7, 11.7, 0, 0]);                 // a smaller carton alone changes nothing
  plan('lot', 5000);
  assert.deepEqual([of('DF-12-S1'), of('DF-12-S3')], [[12, 12, 0, 28598], [12, 8, 360000, 28598]]);
  plan('lot', 1000);
  assert.deepEqual(of('DF-12-S3'), [20, 20, 0, 748598]);                // better scheduling is not a packaging saving
  plan('full', 1000);
  assert.deepEqual(of('DF-12-S3'), [11.7, 6.8, 440818, 748598]);
  for (const [name, lot] of [['full', 1712], ['lot', 1712], ['lot', 1000], ['lot', 1800], ['lot', 5000]]) {
    plan(name, lot);
    for (const id of ['DF-12-S1', 'DF-12-S2', 'DF-12-S3']) {            // the saving per unit, the yearly total and the containers agree
      const e = ev(p, id), x = E.shipping(p, e);
      assert.ok(Math.abs(E.firstYear(p, e).annual - x.pack - x.material) < 0.01, `${id} ${name} ${lot}`);
    }
  }
});

test('plastic parts under 5% of the packaging need no recycled content', () => {
  const p = scenario(), s = E.find(p.schemes, 'id', 'DF-12-S3'), needs = () => E.documents(p, s).some((d) => d.key === 'recycled');
  assert.equal(needs(), false);                                         // PE bag 15 g of 340 g
  E.find(s.components, 'item', 'PK-PE-01').weight = 18;                 // 18 g of 343 g is 5.2%
  assert.equal(needs(), true);
  assert.ok(E.plasticParts(p, E.find(p.schemes, 'id', 'DF-12-S0')).find((x) => x.item === 'PK-LM-DF12').due, 'exactly 5% is not under 5%');
});

test('table 16: the liner changes supplier', () => {
  const p = scenario(), change = { supplier: '供應商乙', weight: 96, cost: 7.2 };
  const [hit, ...rest] = E.previewChange(p, 'PK-IN-DF12', change);
  assert.equal(rest.length, 0);
  assert.deepEqual([hit.before.weight, hit.after.weight, round(hit.before.total, 1), round(hit.after.total, 1), round(hit.after.share * 100, 1)],
    [340, 346, 72.5, 71.7, 98.6]);
  const s = E.find(p.schemes, 'id', 'DF-12-S3');
  assert.equal(s.components[1].version, 'v1', 'preview must not change the project');
  Object.assign(s, { status: 'approved', dropTest: true });
  s.components[1].report = 'MC-1';
  assert.deepEqual(E.applyChange(p, 'PK-IN-DF12', change), ['DF-12-S3']);
  assert.deepEqual([s.status, s.dropTest, s.components[1].version, s.components[1].report], ['needs_review', false, 'v2', ''], 'the old certificate no longer applies');
});

test('tables 23 and 25: phased first year and the years after, under three freight rates', () => {
  const rows = [[78200, 27.15, 543022, -31411, 447022, 6483], [90000, 30.04, 600818, 11934, 504818, 5859], [161300, 47.5, 950045, 273843, 854045, 3706]];
  for (const [rate, per, annual, first, next, even] of rows) {
    const p = scenario();
    p.freight.container = rate;
    const f = E.firstYear(p, ev(p, 'DF-12-S3')), a = E.firstYear(p, ev(p, 'DF-12-S1')), oneOff = 76000 + 160000;   // samples, dies and plates; two drop tests
    assert.deepEqual([round(f.per, 2), round(f.annual), round(f.next), f.breakEven], [per, annual, next, even]);
    assert.equal(Math.round(a.annual * 3 / 12 + f.annual * 7 / 12 - f.fee - oneOff), first, 'scheme A in months 3 to 5, scheme C from month 6');
  }
});

test('table 11: every carton of order A passes or says why not', () => {
  const p = scenario(), of = (...q) => E.cartonCandidates(p, E.orderLines(p, ['DF-12', 'PS-220', 'SP-02'].map((c, i) => [c, q[i]]))), all = of(2, 6, 10);
  assert.deepEqual(all.map((c) => [E.dimLabel(c.carton.size), round(c.gross, 1), Math.round(c.cost) + Math.round(c.freight), c.why?.text ?? '可用']), [
    ['40×30×42', 14.5, 104, '容量不足'], ['40×40×42', 14.8, 138, '容量不足'], ['58×38×40', 15, 170, '高度不足 2 公分'],
    ['60×40×42', 15.1, 195, '可用'], ['62×42×42', 15.2, 215, '可用'], ['66×46×50', 15.5, 274, '可用']]);
  assert.equal(E.explain(all), '另外 3 種更便宜的外箱都放不下。');
  assert.equal(E.explain(of(0, 0, 2)), '這是最便宜的一種外箱。');
  const heavy = of(0, 30, 0);                                       // they fit, but nobody should lift 36 kg
  assert.ok(heavy.every((c) => !c.fits) && heavy.at(-1).placements && heavy.at(-1).why.text === '超過 25 公斤');
  assert.equal(E.boxesNeeded(p, E.orderLines(p, [['PS-220', 30]])), 2);
  p.rules.maxGross = 40;
  assert.ok(of(0, 30, 0).some((c) => c.fits), 'the limit is project data');
  E.skuOf(p, 'PS-220').weight = 0;
  assert.equal(of(0, 30, 0).at(-1).gross, null);                    // unknown weight is not passed off as light
  p.cartons.find((c) => c.code === 'CT-6040').cost = 200;
  assert.equal(E.dimLabel(of(2, 6, 10).find((c) => c.fits).carton.size), '62×42×42', 'the carton price counts too');
});

test('packing rules hold for every order and carton', () => {
  const p = scenario();
  for (const o of ORDERS) {
    const lines = E.orderLines(p, o.lines);
    for (const c of E.cartonCandidates(p, lines).filter((x) => x.fits)) {
      const inner = E.usable(c.carton.size), ps = c.placements;
      assert.equal(ps.length, o.lines.reduce((t, x) => t + x[1], 0));
      ps.forEach((a, i) => {
        assert.ok(Math.min(a.x, a.y, a.z) >= 0 && a.x + a.l <= inner.l + 1e-6 && a.y + a.w <= inner.w + 1e-6 && a.z + a.h <= inner.h + 1e-6);
        if (a.label === 'DF-12') assert.equal(a.h, 40);
        let below = 0;
        ps.forEach((b, j) => {
          if (i === j) return;
          const ox = Math.min(a.x + a.l, b.x + b.l) - Math.max(a.x, b.x), oy = Math.min(a.y + a.w, b.y + b.w) - Math.max(a.y, b.y);
          const oz = Math.min(a.z + a.h, b.z + b.h) - Math.max(a.z, b.z);
          assert.ok(Math.min(ox, oy, oz) <= 1e-6, 'overlap');
          if (ox > 1e-6 && oy > 1e-6 && Math.abs(b.z + b.h - a.z) < 1e-6) { assert.notEqual(b.label, 'DF-12'); below += ox * oy; }
        });
        assert.ok(a.z === 0 || below >= a.l * a.w - 1e-3, 'full support');
      });
    }
  }
});

test('edge cases', () => {
  const p = scenario();
  assert.deepEqual(E.fitCarton({ l: 28, w: 18, h: 38 }, 4), { l: 58, w: 38, h: 40 });
  assert.deepEqual(E.fitCarton({ l: 30, w: 20, h: 40 }, 4), { l: 62, w: 42, h: 42 });
  assert.equal(E.packMixed([{ label: 'x', box: { l: 100, w: 10, h: 10 }, qty: 1 }], p.cartons[0].size), null);
  assert.equal(E.packMixed([{ label: 'x', box: { l: 9, w: 7, h: 6 }, qty: 900 }], p.cartons[0].size), null);
  const plug = ev(p, 'SP-02-S0');
  assert.deepEqual([plug.units, plug.void, plug.freight, E.loading(p, plug)], [0, null, 0, null]);
  E.skuOf(p, 'SP-02').food = true;
  assert.equal(ev(p, 'SP-02-S0').blocked, true);
  E.find(p.schemes, 'id', 'DF-12-S0').carton = 'CT-4030';
const small = ev(p, 'DF-12-S0');
  assert.deepEqual([small.units, detail(small, '包裝空隙率'), small.blocked], [1, '52.4%，超過法規上限 50%', true]);
});

test('figure 5: every batch is answered with the version it shipped with', () => {
  const p = linerCase();
  const got = p.batches.map((b) => {
    const a = E.versionAt(p, b.sku, b.date), q = E.snapshotProject(p, a), e = E.evaluate(q, q.schemes[0]);
    return [b.no, a.version, e.weight, round(e.total, 1), a.snapshot.scheme.components[1].supplier, a.snapshot.docs.drop.no];
  });
  assert.deepEqual(got, [
    ['B01', 1, 340, 72.5, '供應商甲', 'DT-2026-041'], ['B02', 1, 340, 72.5, '供應商甲', 'DT-2026-041'], ['B03', 1, 340, 72.5, '供應商甲', 'DT-2026-041'],
    ['B04', 2, 346, 71.7, '供應商乙', 'DT-2026-057'], ['B05', 2, 346, 71.7, '供應商乙', 'DT-2026-057']]);
  assert.equal(E.versionAt(p, 'DF-12', '2026-09-30').scheme, 'DF-12-S0');
  assert.equal(E.versionAt(p, 'DF-12', '2025-12-31'), null);
});

test('approving freezes the specification', () => {
  const p = scenario(), c = E.find(p.schemes, 'id', 'DF-12-S3');
  assert.deepEqual(E.blockers(p, E.evaluate(p, c)), ['尚未通過落摔測試']);
  c.dropTest = true;
  assert.deepEqual(E.blockers(p, E.evaluate(p, c)), []);
  const a = E.approve(p, c.id, { effective: '2027-01-04' });
  assert.ok(E.same(a.snapshot.scheme, c));
  assert.deepEqual(E.schemesFor(p, 'DF-12').map((s) => s.status), ['draft', 'draft', 'draft', 'approved']);
  c.components[0].weight = 1; p.cartons.find((x) => x.code === 'CT-DF12C').size.l = 99; p.rules.maxVoid = 0.01;
  const q = E.snapshotProject(p, a), e = E.evaluate(q, q.schemes[0]);
  assert.deepEqual([e.weight, round(e.void * 100, 1), e.blocked], [340, 13.1, false]);
  assert.equal(E.earliest(p, 'DF-12', '2027-02-01'), '2027-02-01');
});

test('thresholds are project data', () => {
  const p = scenario();
  p.rules = { ...p.rules, version: 'PPWR-2027.01', maxVoid: 0.3, recyclableScreen: 0.6 };
  const e = ev(p, 'DF-12-S0');
  assert.deepEqual([detail(e, '包裝空隙率'), detail(e, '可回收材料占比'), e.blocked], ['36.8%，超過設定上限 30%', '63.8%，高於內部標準 60%', true]);
});

test('supporting documents: missing, expired and on file', () => {
  const p = scenario(), s = E.find(p.schemes, 'id', 'DF-12-S0');
  s.components[0].report = 'MC-1';
  p.docs[s.id].recycled = { no: 'RC-9', date: '2025-01-01', expires: '2026-01-01' };
  const list = E.documents(p, s, '2026-12-24'), state = (k) => list.find((d) => d.key === k).state;
  assert.equal(list.length, 6 + 4);
  assert.deepEqual([state('item:PK-BX-DF12'), state('item:PK-EPS-DF12'), state('drop'), state('recycled'), state('declaration')], ['ok', 'missing', 'ok', 'expired', 'missing']);
  E.skuOf(p, 'DF-12').food = true;
  assert.ok(E.documents(p, s).some((d) => d.key === 'pfas'));
});

test('older project files are completed, broken ones refused', () => {
  const p = scenario();
  for (const k of ['rules', 'docs', 'approvals', 'batches', 'log']) delete p[k];
  const m = E.migrate(structuredClone(p));
  assert.deepEqual(m.approvals.map((a) => a.scheme), ['DF-12-S0', 'PS-220-S0', 'SP-02-S0']);
  assert.throws(() => E.migrate({ skus: [] }));
  p.schemes[0].components[0].material = 'NOPE';
  assert.throws(() => E.migrate(p));
});

test('large orders: legal placements, and quick even when nothing fits', () => {
  const p = scenario(), start = performance.now();
  for (const [fan, psu, plug] of [[2, 6, 24], [1, 30, 20], [0, 60, 0], [0, 0, 200], [3, 200, 200], [0, 30, 60], [1, 10, 120]]) {
    const lines = E.orderLines(p, [['DF-12', fan], ['PS-220', psu], ['SP-02', plug]]);
    for (const c of E.cartonCandidates(p, lines).filter((x) => x.fits)) {
      const inner = E.usable(c.carton.size), b = c.placements, over = (a, z, k, d) => Math.min(a[k] + a[d], z[k] + z[d]) - Math.max(a[k], z[k]);
      assert.equal(b.length, fan + psu + plug);
      for (const x of b) {
        assert.ok(x.x > -1e-6 && x.y > -1e-6 && x.z > -1e-6 && x.x + x.l < inner.l + 1e-6 && x.y + x.w < inner.w + 1e-6 && x.z + x.h < inner.h + 1e-6, '出界');
        let carried = x.z < 1e-6 ? x.l * x.w : 0;
        for (const y of b) {
          if (x === y) continue;
          const [l, w, h] = [over(x, y, 'x', 'l'), over(x, y, 'y', 'w'), over(x, y, 'z', 'h')];
          assert.ok(l < 1e-6 || w < 1e-6 || h < 1e-6, '重疊');
          if (l > 1e-6 && w > 1e-6 && Math.abs(y.z + y.h - x.z) < 1e-6) { assert.ok(!y.topClear, '壓在不可堆疊的貨上'); carried += l * w; }
        }
        assert.ok(carried > x.l * x.w - 1e-3, '懸空');
      }
    }
  }
  assert.ok(performance.now() - start < 6000, `${Math.round(performance.now() - start)} ms`);
});
