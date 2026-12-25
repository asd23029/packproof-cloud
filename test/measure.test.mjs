import test from 'node:test';
import assert from 'node:assert/strict';
import { CORNERS, findEdge, fitBox, fitSheet, focalLength, measure } from '../web/js/measure.js';

const W = 1500, H = 2000, sub = (a, b) => a.map((x, i) => x - b[i]), dot = (a, b) => a.reduce((t, x, i) => t + x * b[i], 0), cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], unit = (a) => a.map((x) => x / Math.hypot(...a));
function camera(eye, look, f) { const z = unit(sub(look, eye)), x = unit(cross(z, [0, 0, 1])), y = cross(z, x); return (p) => { const d = sub(p, eye); return [W / 2 + (f * dot(x, d)) / dot(z, d), H / 2 + (f * dot(y, d)) / dot(z, d)]; }; }
/** A box of l × w × h with an A4 sheet in front of it, as the corners a camera would see. */
function scene(l, w, h, { turn = 0.7, sheet = 0.2, f = 1500, eye = [12, -95, 80], at = [0, -21] } = {}) {
  const see = camera(eye, [0, -3, h / 3], f), c = Math.cos(turn), s = Math.sin(turn), p = (i, j, k) => see([-c * l * i + s * w * j, s * l * i + c * w * j, h * k]), a = Math.cos(sheet), b = Math.sin(sheet);
  return { paper: [[-1, -1], [1, 1], [1, -1], [-1, 1]].map(([x, y]) => see([at[0] + a * x * 14.85 - b * y * 10.5, at[1] + b * x * 14.85 + a * y * 10.5, 0])),
    box: { front: p(0, 0, 0), left: p(1, 0, 0), right: p(0, 1, 0), top: p(0, 0, 1) }, lid: [p(0, 0, 1), p(1, 0, 1), p(1, 1, 1), p(0, 1, 1)], sideL: [p(0, 0, 0), p(1, 0, 0), p(1, 0, 1), p(0, 0, 1)], sideR: [p(0, 0, 0), p(0, 1, 0), p(0, 1, 1), p(0, 0, 1)], width: W, height: H };
}
const near = (r, size, slack) => size.forEach((x, i) => assert.ok(Math.abs(r.exact[i] - x) < slack, `${r.exact.map((v) => v.toFixed(2))} for ${size}`));

test('exact marks give the size, whichever way the sheet lies', () => {
  for (const sheet of [0, 0.4, Math.PI / 2, -0.8]) near(measure({ ...scene(30, 20, 40, { sheet }), focal: (1500 * 43.27) / Math.hypot(W, H) }), [30, 20, 40], 0.05);
  near(measure(scene(45, 12, 9)), [45, 12, 9], 0.25);
});
test('length is the longer side, and sizes are no finer than the photo allows', () => {
  const r = measure({ ...scene(18, 33, 25), loose: 6 });
  near(r, [33, 18, 25], 0.4);
  for (const x of [r.l, r.w, r.h]) assert.equal((x * 2) % 1, 0);
});
test('marks that cannot be a box are refused', () => {
  const s = scene(30, 20, 40);
  assert.equal(measure({ ...s, paper: s.paper.slice(0, 3) }), null);
  assert.equal(measure({ ...s, box: { front: s.box.front } }), null);
  assert.equal(measure({ ...s, paper: [[10, 10], [20, 20], [30, 30], [40, 40]] }), null);
});

/** Paint the scene in flat greys, with a little noise. */
function paint(s) {
  const px = new Uint8ClampedArray(W * H); let seed = 9;
  const noise = () => ((seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296 - 0.5) * 8;
  for (let i = 0; i < px.length; i++) px[i] = 120 + noise();
  const fill = (poly, level) => { const m = poly.reduce((t, p) => [t[0] + p[0] / poly.length, t[1] + p[1] / poly.length], [0, 0]), q = [...poly].sort((a, b) => Math.atan2(a[1] - m[1], a[0] - m[0]) - Math.atan2(b[1] - m[1], b[0] - m[0]));
    const xs = q.map((p) => p[0]), ys = q.map((p) => p[1]);
    for (let y = Math.floor(Math.min(...ys)); y <= Math.max(...ys); y++) for (let x = Math.floor(Math.min(...xs)); x <= Math.max(...xs); x++) if (q.every((p, i) => { const n = q[(i + 1) % q.length]; return (n[0] - p[0]) * (y - p[1]) - (n[1] - p[1]) * (x - p[0]) >= 0; })) px[y * W + x] = level + noise(); };
  fill(s.paper, 235); fill(s.sideL, 190); fill(s.sideR, 70); fill(s.lid, 215);
  return (x, y) => px[Math.min(H - 1, Math.max(0, y)) * W + Math.min(W - 1, Math.max(0, x))];
}
test('unsteady marks are pulled onto the outline in the photo', () => {
  const s = scene(30, 20, 40), grey = paint(s), off = [[14, -9], [-11, 8], [7, 13], [-12, -10]], shake = (p, i) => [p[0] + off[i][0], p[1] + off[i][1]];
  const { corners, vague } = fitSheet(grey, s.paper.map(shake), 40);
  assert.equal(vague.size, 0);
  for (const c of corners) assert.ok(Math.min(...s.paper.map((p) => Math.hypot(p[0] - c[0], p[1] - c[1]))) < 1.5);
  const r = fitBox({ ...s, paper: corners, box: Object.fromEntries(CORNERS.map((k, i) => [k, shake(s.box[k], i)])), grey, reach: 40, loose: 16 });
  assert.ok(r.sure && r.match > 0.97, `match ${r.match}`);
  near(r, [30, 20, 40], 0.4);
});
test('without edges in the photo the result is marked as uncertain', () => {
  const s = scene(30, 20, 40), blank = () => 128;
  assert.equal(findEdge(blank, [100, 100], [400, 300], 20), null);
  const { vague } = fitSheet(blank, s.paper, 40);
  assert.equal(vague.size, 4);
  const r = fitBox({ ...s, vague, grey: blank, reach: 40, loose: 16 });
  assert.ok(!r.sure && r.error > 2);
});
test('a corner placed by hand stays where it was put', () => {
  const s = scene(30, 20, 40), r = fitBox({ ...s, box: { ...s.box, top: [s.box.top[0], s.box.top[1] + 60] }, firm: new Set(CORNERS), grey: paint(s), reach: 30, loose: 16 });
  assert.ok(r.exact[2] < 38.5);
});
test('the focal length is read from the camera data of a JPEG', () => {
  const u16 = (v) => [v & 255, v >> 8], u32 = (v) => [...u16(v & 65535), ...u16(v >>> 16)];
  const tiff = [0x49, 0x49, 42, 0, ...u32(8), ...u16(1), ...u16(0x8769), ...u16(4), ...u32(1), ...u32(26), ...u32(0), ...u16(1), ...u16(0xa405), ...u16(3), ...u32(1), ...u16(26), 0, 0, ...u32(0)], body = [0x45, 0x78, 0x69, 0x66, 0, 0, ...tiff], size = body.length + 2;
  assert.equal(focalLength(new Uint8Array([0xff, 0xd8, 0xff, 0xe1, size >> 8, size & 255, ...body, 0xff, 0xda, 0, 2])), 26);
  assert.equal(focalLength(new Uint8Array([0xff, 0xd8, 0xff, 0xda, 0, 2, 0, 0])), 0);
  assert.equal(focalLength(new Uint8Array([1, 2])), 0);
});
