// The program as it is shipped, in WebAssembly: the key figures of the submission and one file each way.
// The full tests are in blood/packfit/*_tests.blood (deploy/build.sh test).
import test from 'node:test';
import assert from 'node:assert/strict';
import { openBridge } from './bridge.mjs';

const blood = await openBridge(), round = (v, n = 0) => Number((v + 1e-9).toFixed(n));

test('tables 8 and 9: the four schemes and the yearly saving', () => {
  const all = blood('evaluate', blood('scenario')).slice(0, 4);
  assert.deepEqual(all.map((e) => [e.id, e.weight, round(e.share * 100, 1), round(e.void * 100, 1), e.per, round(e.total, 1)]), [
    ['DF-12-S0', 400, 63.8, 36.8, 1712, 102.6], ['DF-12-S1', 400, 63.8, 12.2, 2376, 87.9], ['DF-12-S2', 410, 98.8, 36.8, 1712, 113.6], ['DF-12-S3', 340, 98.5, 13.1, 2948, 72.5]]);
  assert.equal(round(all[3].saving.at(-1) * 20000), 600818);
});

test('table 12: the cheapest carton of three mixed orders', () => {
  const found = blood('orders', { project: blood('scenario'), codes: ['DF-12', 'PS-220', 'SP-02'], orders: [[2, 6, 10], [1, 10, 16], [2, 4, 8]] });
  assert.deepEqual(found.map((all) => { const c = all.find((x) => x.fits); return [c.code, round(c.void * 100, 1), c.pallet]; }), [['CT-6040', 38.2, 4], ['CT-4040', 29.1, 6], ['CT-6040', 42.4, 4]]);
});

test('an exported workbook can be imported again', () => {
  const project = blood('scenario'), bytes = blood.raw('export', new TextEncoder().encode(JSON.stringify(project)));
  const back = blood('import', Buffer.concat([Buffer.from(`${JSON.stringify({ project, keep: false, may: true, materials: false })}\n`), bytes]));
  assert.deepEqual(back.project.schemes, project.schemes);
});
