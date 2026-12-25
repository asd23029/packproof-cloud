// Size of a box from one photo. An A4 sheet lying on the same surface gives the scale and the camera
// position; the marked corners of the box then give length, width and height. Fingers are not exact, so
// the marks are only a start: the outline of the sheet and the box is then fitted to the edges in the
// photo. No server, no library.
export const A4 = [29.7, 21];
/** Corners to mark on the box, in this order. */
export const CORNERS = ['front', 'left', 'right', 'top'];

const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a.reduce((t, x, i) => t + x * b[i], 0);
const times = (a, k) => a.map((x) => x * k);
const plus = (a, b) => a.map((x, i) => x + b[i]);
const unit = (a) => times(a, 1 / Math.hypot(...a));

/** Solve A x = b with partial pivoting; null when singular. */
function linear(A, b) {
  const n = b.length, m = A.map((r, i) => [...r, b[i]]);
  for (let i = 0; i < n; i++) {
    let p = i;
    for (let r = i + 1; r < n; r++) if (Math.abs(m[r][i]) > Math.abs(m[p][i])) p = r;
    if (Math.abs(m[p][i]) < 1e-14) return null;
    [m[i], m[p]] = [m[p], m[i]];
    for (let r = 0; r < n; r++) {
      if (r === i) continue;
      const k = m[r][i] / m[i][i];
      for (let c = i; c <= n; c++) m[r][c] -= k * m[i][c];
    }
  }
  return m.map((r, i) => r[n] / r[i]);
}

/** Columns of the map from the table plane (cm) to the picture (centred, in units of its long side). */
function planeToPicture(world, seen) {
  const A = [], b = [];
  world.forEach(([X, Y], i) => {
    const [u, v] = seen[i];
    A.push([X, Y, 1, 0, 0, 0, -u * X, -u * Y], [0, 0, 0, X, Y, 1, -v * X, -v * Y]); b.push(u, v);
  });
  const h = linear(A, b);
  return h && [[h[0], h[3], h[6]], [h[1], h[4], h[7]], [h[2], h[5], 1]];
}

/** Rotation matrix (rows) from a rotation vector. */
function rotation(w) {
  const a = Math.hypot(...w);
  if (a < 1e-12) return [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
  const [x, y, z] = times(w, 1 / a), c = Math.cos(a), s = Math.sin(a), k = 1 - c;
  return [[c + x * x * k, x * y * k - z * s, x * z * k + y * s], [y * x * k + z * s, c + y * y * k, y * z * k - x * s], [z * x * k - y * s, z * y * k + x * s, c + z * z * k]];
}
const product = (A, B) => A.map((r) => [0, 1, 2].map((j) => r[0] * B[0][j] + r[1] * B[1][j] + r[2] * B[2][j]));

/** The unknowns: focal length, camera, and the box as front corner, direction, and three lengths. */
const place = (q, base) => ({ f: base.f * Math.exp(q[0]), R: product(rotation(q.slice(1, 4)), base.R), t: plus(base.t, q.slice(4, 7)),
  x: base.x + q[7], y: base.y + q[8], a: base.a + q[9], turn: base.turn, left: base.left * Math.exp(q[10]), right: base.right * Math.exp(q[11]), high: base.high * Math.exp(q[12]) });
const project = (m, p) => { const c = m.R.map((r, i) => dot(r, p) + m.t[i]); return [(m.f * c[0]) / c[2], (m.f * c[1]) / c[2]]; };
/** Corner of the box: `i` steps along the left edge, `j` along the right edge, `k` up. */
const corner = (m, i, j, k) => [m.x + Math.cos(m.a) * m.left * i - Math.sin(m.a) * m.turn * m.right * j, m.y + Math.sin(m.a) * m.left * i + Math.cos(m.a) * m.turn * m.right * j, m.high * k];
const AT = { front: [0, 0, 0], left: [1, 0, 0], right: [0, 1, 0], top: [0, 0, 1], topLeft: [1, 0, 1], topRight: [0, 1, 1], back: [1, 1, 0], topBack: [1, 1, 1] };

function start(world, paper, box, f) {
  const H = planeToPicture(world, paper);
  if (!H) return null;
  const col = H.map((c) => [c[0] / f, c[1] / f, c[2]]), s = 1 / Math.sqrt(Math.hypot(...col[0]) * Math.hypot(...col[1]));
  let r1 = times(col[0], s), r2 = times(col[1], s), t = times(col[2], s);
  if (t[2] < 0) [r1, r2, t] = [r1, r2, t].map((c) => times(c, -1));
  // nearest pair of perpendicular directions
  const p = unit(plus(unit(r1), unit(r2))), q = unit(plus(unit(r1), times(unit(r2), -1)));
  r1 = unit(plus(p, q)); r2 = unit(plus(p, times(q, -1)));
  const r3 = cross(r1, r2), R = [0, 1, 2].map((i) => [r1[i], r2[i], r3[i]]), eye = [0, 1, 2].map((j) => -(R[0][j] * t[0] + R[1][j] * t[1] + R[2][j] * t[2]));
  if (eye[2] <= 0) return null;                                     // seen from below: the other reading of the sheet
  const ray = ([u, v]) => [0, 1, 2].map((j) => R[0][j] * (u / f) + R[1][j] * (v / f) + R[2][j]);
  const ground = (uv) => { const d = ray(uv); return d[2] < -1e-6 ? plus(eye, times(d, -eye[2] / d[2])) : null; };
  const F = ground(box.front), L = ground(box.left), D = ground(box.right);
  if (!F || !L || !D) return null;
  const l = [L[0] - F[0], L[1] - F[1]], r = [D[0] - F[0], D[1] - F[1]], turn = l[0] * r[1] - l[1] * r[0] > 0 ? 1 : -1;
  const e = unit(plus(unit(l), unit([r[1] * turn, -r[0] * turn])));
  // height: where the line of sight passes the vertical edge
  const d = ray(box.top), g = [F[0] - eye[0], F[1] - eye[1]], k = (g[0] * d[0] + g[1] * d[1]) / (d[0] * d[0] + d[1] * d[1]);
  return { f, R, t, x: F[0], y: F[1], a: Math.atan2(e[1], e[0]), turn, left: Math.hypot(...l), right: Math.hypot(...r), high: Math.max(0.5, eye[2] + k * d[2]) };
}

const NOISE = 0.0006;            // how exact a fitted edge or a corner placed under the magnifier is, as a share of the long side
/** Least squares over all marks and edges; `wide` says how far the focal length may drift from `f0`. */
function refine(base, world, paper, slack, marks, edges, f0, wide) {
  const soft = (r) => Math.sign(r) * 2 * Math.sqrt(Math.log1p((r / 2) ** 2));       // one wrong edge must not bend the box
  const errors = (m) => {
    const out = [];
    world.forEach(([X, Y], i) => { const [u, v] = project(m, [X, Y, 0]), s = slack[i] || NOISE; out.push((u - paper[i][0]) / s, (v - paper[i][1]) / s); });
    for (const [k, uv, loose] of marks) { const [u, v] = project(m, corner(m, ...AT[k])); out.push((u - uv[0]) / (loose || NOISE), (v - uv[1]) / (loose || NOISE)); }
    for (const { a, b, points } of edges) {
      const [ax, ay] = project(m, corner(m, ...AT[a])), [bx, by] = project(m, corner(m, ...AT[b])), long = Math.hypot(bx - ax, by - ay);
      for (const [x, y] of points) out.push(soft(((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / long / NOISE));
    }
    out.push(Math.log(m.f / f0) / wide);
    return out;
  };
  const N = 13, zero = new Array(N).fill(0), H = 1e-6, cost = (e) => dot(e, e);
  let m = base, e = errors(m), lambda = 1e-2, JJ;
  const slopes = () => {
    const cols = zero.map((_, j) => { const q = [...zero]; q[j] = H; const up = errors(place(q, m)); return up.map((x, i) => (x - e[i]) / H); });
    JJ = cols.map((a) => cols.map((b) => dot(a, b)));
    return cols.map((a) => -dot(a, e));
  };
  for (let round = 0; round < 60; round++) {
    const g = slopes();
    let moved = false;
    for (let t = 0; t < 8 && !moved; t++) {
      const q = linear(JJ.map((r, i) => r.map((x, j) => (i === j ? x * (1 + lambda) + 1e-9 : x))), g);
      const next = q && place(q, m), en = next && errors(next);
      if (en && en.every(Number.isFinite) && cost(en) < cost(e)) { moved = cost(e) - cost(en) > 1e-9 * cost(e); m = next; e = en; lambda = Math.max(lambda / 5, 1e-9); if (!moved) t = 8; } else lambda *= 6;
    }
    if (!moved) break;
  }
  slopes();
  const spare = Math.max(1, e.length - N), spread = Math.max(1, Math.sqrt(cost(e) / spare));
  const sd = [10, 11, 12].map((j, i) => { const b = [...zero]; b[j] = 1; const c = linear(JJ, b); return c ? Math.sqrt(Math.max(0, c[j])) * [m.left, m.right, m.high][i] * spread : Infinity; });
  return { m, cost: cost(e), sd };
}

/**
 * `paper`: the four corners of the sheet in any order; `box`: marked corners by name; `width`, `height`:
 * picture size in the same units; `focal`: 35 mm equivalent when the camera recorded it; `loose`: how far
 * a mark may be off, 0 when exact; `firm`: marks that are exact all the same; `vague`: corners of the sheet
 * that are not exact; `edges`: points found on the edges of the box. Returns { l, w, h, error, corners } or null when the marks cannot be a box standing
 * next to a sheet. `error` is the expected deviation in cm, `corners` the box drawn on the photo.
 */
export function measure({ paper, box, width, height, focal = 0, loose = 0, firm = new Set(), vague = new Set(), edges = [] }) {
  if (paper.length !== 4 || !CORNERS.every((k) => box[k])) return null;
  const long = Math.max(width, height), norm = ([x, y]) => [(x - width / 2) / long, (y - height / 2) / long];
  const f0 = focal ? (focal / 43.27) * (Math.hypot(width, height) / long) : 0.75, wide = focal ? 0.03 : 0.12;
  const around = ring(paper), sheet = around.map(norm), slack = around.map((p) => (vague.has(p) ? loose / long : 0)), marks = Object.keys(AT).filter((k) => box[k]).map((k) => [k, norm(box[k]), firm.has(k) ? 0 : loose / long]), named = Object.fromEntries(marks), [p, q] = A4;
  const lines = edges.map((e) => ({ ...e, points: e.points.map(norm) }));
  let best = null;
  for (const world of [[[0, 0], [p, 0], [p, q], [0, q]], [[0, 0], [q, 0], [q, p], [0, p]]]) {       // long side first, or short side first
    const base = start(world, sheet, named, f0), r = base && refine(base, world, sheet, slack, marks, lines, f0, wide);
    if (r && (!best || r.cost < best.cost)) best = r;
  }
  if (!best) return null;
  const { m, sd } = best, sides = [m.left, m.right].sort((a, b) => b - a), all = [...sides, m.high];
  if (!all.every((x) => Number.isFinite(x) && x > 0.3 && x < 400)) return null;
  const error = Math.max(...sd) * 2.5, step = error > 0.4 ? 2 : 10, round = (x) => Math.max(1 / step, Math.round(x * step) / step);      // no finer than a photo can tell
  const corners = Object.fromEntries(Object.entries(AT).map(([k, c]) => { const [u, v] = project(m, corner(m, ...c)); return [k, [u * long + width / 2, v * long + height / 2]]; }));
  const eye = -(m.R[0][2] * m.t[0] + m.R[1][2] * m.t[1] + m.R[2][2] * m.t[2]);
  return { l: round(sides[0]), w: round(sides[1]), h: round(m.high), exact: all, error, corners, lid: eye > m.high };
}
/** The four points in one direction around their middle. */
export function ring(points) {
  const [x, y] = times(points.reduce(plus), 1 / points.length);
  return [...points].sort((a, b) => Math.atan2(b[1] - y, b[0] - x) - Math.atan2(a[1] - y, a[0] - x));
}
/** Edges of the box between the corners `measure` returns; the last three are hidden behind it. */
export const EDGES = [['front', 'left'], ['front', 'right'], ['front', 'top'], ['left', 'topLeft'], ['right', 'topRight'], ['top', 'topLeft'], ['top', 'topRight'], ['topLeft', 'topBack'], ['topRight', 'topBack'], ['back', 'left'], ['back', 'right'], ['back', 'topBack']];

/** 35 mm equivalent focal length from a JPEG's EXIF block; 0 when it is not there. */
export function focalLength(bytes) {
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  try {
    if (v.getUint16(0) !== 0xffd8) return 0;
    for (let at = 2; at < v.byteLength - 4;) {
      const mark = v.getUint16(at), size = v.getUint16(at + 2);
      if (mark === 0xffe1 && v.getUint32(at + 4) === 0x45786966) {
        const tiff = at + 10, le = v.getUint16(tiff) === 0x4949, u16 = (o) => v.getUint16(tiff + o, le), u32 = (o) => v.getUint32(tiff + o, le);
        const entry = (dir, tag) => { for (let i = 0; i < u16(dir); i++) if (u16(dir + 2 + i * 12) === tag) return dir + 10 + i * 12; return 0; };
        const link = entry(u32(4), 0x8769), found = link && entry(u32(link), 0xa405);
        return found ? u16(found) : 0;
      }
      if ((mark & 0xff00) !== 0xff00 || mark === 0xffda) return 0;
      at += 2 + size;
    }
  } catch { /* cut short or not a photo */ }
  return 0;
}

/**
 * Find the straight edge in the photo that runs about from `a` to `b`, at most `reach` pixels to the side.
 * `grey(x, y)` reads the brightness of a pixel. With `inside` only edges that are brighter towards that
 * point count. Returns two points on the edge, or null when nothing there looks like one.
 */
export function findEdge(grey, a, b, reach, inside = null) {
  const long = Math.hypot(b[0] - a[0], b[1] - a[1]);
  if (long < 24) return null;
  const t = [(b[0] - a[0]) / long, (b[1] - a[1]) / long], side = inside && t[0] * (inside[1] - a[1]) - t[1] * (inside[0] - a[0]) < 0 ? -1 : 1, n = [-t[1] * side, t[0] * side];
  const at = (x, y) => { const i = Math.floor(x), j = Math.floor(y), u = x - i, v = y - j; return (grey(i, j) * (1 - u) + grey(i + 1, j) * u) * (1 - v) + (grey(i, j + 1) * (1 - u) + grey(i + 1, j + 1) * u) * v; };
  const R = Math.max(14, Math.ceil(reach)), count = Math.max(12, Math.min(40, Math.round(long / 8))), cuts = [], all = [];
  for (let i = 0; i < count; i++) {
    const s = 0.06 + (0.88 * i) / (count - 1), x = a[0] + (b[0] - a[0]) * s, y = a[1] + (b[1] - a[1]) * s, v = [];
    for (let o = -R - 2; o <= R + 2; o++) { let sum = 0; for (let j = -2; j <= 2; j++) sum += at(x + n[0] * o + t[0] * j, y + n[1] * o + t[1] * j); v.push(sum / 5); }
    const g = v.map((_, k) => (k < 2 || k > v.length - 3 ? 0 : (v[k + 1] - v[k - 1] + 0.5 * (v[k + 2] - v[k - 2])) / 4)).map((z) => (inside ? Math.max(0, z) : Math.abs(z)));
    const peaks = [];
    for (let k = 2; k < g.length - 2; k++) if (g[k] > g[k - 1] && g[k] >= g[k + 1] && Math.abs(k - R - 2) <= reach + 1) { const d = g[k - 1] - 2 * g[k] + g[k + 1]; peaks.push([k - R - 2 + (d ? (0.5 * (g[k - 1] - g[k + 1])) / d : 0), g[k]]); }
    all.push(...g); cuts.push([s, peaks.sort((p, q) => q[1] - p[1]).slice(0, 4)]);
  }
  const floor = Math.max(0.6, 2.5 * [...all].sort((p, q) => p - q)[all.length >> 1]), strong = [...cuts.map((c) => c[1][0]?.[1] ?? 0)].sort((p, q) => p - q)[count >> 1] || 1;
  for (const c of cuts) c[1] = c[1].filter((p) => p[1] > floor).map(([o, g]) => [o, 0.35 + 0.65 * Math.min(1, g / strong)]);
  // Try every line. One that cannot reach the best score any more is dropped half way, which leaves the answer the same.
  const spots = [], n1 = cuts.length, rest = new Float64Array(n1 + 1);
  for (let p = -reach; p <= reach; p += 1.5) spots.push(p);
  for (let i = n1 - 1; i >= 0; i--) rest[i] = rest[i + 1] + cuts[i][1].reduce((m, z) => Math.max(m, z[1]), 0);
  const rate = (p, q, least) => {
    const near = Math.exp(-0.7 * ((p / reach) ** 2 + (q / reach) ** 2)), need = least / near - 1e-9;
    let score = 0;
    for (let i = 0; i < n1; i++) {
      if (score + rest[i] < need) return 0;
      const [s, peaks] = cuts[i], o = p + (q - p) * s;
      let hit = 0;
      for (const [z, w] of peaks) { const r = (z - o) / 2.6; if (r * r < 1) hit = Math.max(hit, w * (1 - r * r)); }
      score += hit;
    }
    return score * near;
  };
  let best = null, top = 0, least = 0;
  for (let i = 0; i < spots.length; i += 3) for (let j = 0; j < spots.length; j += 3) least = Math.max(least, rate(spots[i], spots[j], least));
  for (const p of spots) for (const q of spots) { const score = rate(p, q, Math.max(least, top)); if (score > top) { top = score; best = [p, q]; } }
  if (!best) return null;
  let [p, q] = best, hits = 0;
  for (let round = 0; round < 4; round++) {                         // straight line through the cuts that agree
    let A = 0, B = 0, C = 0, D = 0, E = 0; hits = 0;
    for (const [s, peaks] of cuts) {
      const o = p + (q - p) * s, near = peaks.filter((z) => Math.abs(z[0] - o) < 2.4).sort((x, y) => Math.abs(x[0] - o) - Math.abs(y[0] - o))[0];
      if (!near) continue;
      hits++; const w = near[1]; A += w * (1 - s) ** 2; B += w * s * (1 - s); C += w * s * s; D += w * (1 - s) * near[0]; E += w * s * near[0];
    }
    const det = A * C - B * B;
    if (hits < 4 || Math.abs(det) < 1e-9) return null;
    p = (C * D - B * E) / det; q = (A * E - B * D) / det;
  }
  if (hits < count * 0.45) return null;
  const found = [0.1, 0.9].map((s) => { const o = p + (q - p) * s; return [a[0] + (b[0] - a[0]) * s + n[0] * o, a[1] + (b[1] - a[1]) * s + n[1] * o]; });
  return Object.assign(found, { share: hits / count });
}
/** Largest distance of the points from the line through a and b. */
const dist = (points, a, b) => Math.max(...points.map((p) => Math.abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / Math.hypot(b[0] - a[0], b[1] - a[1])));
const meet = ([a, b], [c, d]) => {
  const x = b[0] - a[0], y = b[1] - a[1], u = d[0] - c[0], v = d[1] - c[1], k = x * v - y * u;
  if (Math.abs(k) < 1e-6) return null;
  const s = ((c[0] - a[0]) * v - (c[1] - a[1]) * u) / k;
  return [a[0] + x * s, a[1] + y * s];
};
/** Corners of the white sheet, from the edges between the four marks; `vague` holds those where no edge shows. */
export function fitSheet(grey, marks, reach) {
  let q = ring(marks), vague = new Set();
  for (const r of [reach, Math.max(6, reach / 3)]) {
    const mid = times(q.reduce(plus), 1 / 4), sides = q.map((p, i) => findEdge(grey, p, q[(i + 1) % 4], r, mid));
    vague = new Set();
    q = q.map((p, i) => {
      const a = sides[(i + 3) % 4], b = sides[i], c = a && b && meet(a, b), good = c && Math.hypot(c[0] - p[0], c[1] - p[1]) < r * 2, to = good ? c : p;
      if (!good) vague.add(to);
      return to;
    });
  }
  return { corners: q, vague };
}
/**
 * Fit the box to the edges in the photo, starting from the marks. Same arguments as `measure`, plus `grey`
 * and `reach`. When part of the outline misses the edges, the box may have been fitted to something else (a
 * shadow, a printed line), so the search starts again from other widths and the best one is kept. `sure` is
 * false when an edge still runs beside the drawing, or most of the outline cannot be seen.
 */
export function fitBox({ grey, reach, ...marks }) {
  const start = measure(marks), exact = (k) => marks.firm?.has(k), seen = (r) => EDGES.slice(0, r.lid ? 9 : 7);
  if (!start) return null;
  const follow = (steps) => {
    let r = start;
    for (const near of steps) {
      const edges = seen(r).filter(([a, b]) => !exact(a) && !exact(b)).map(([a, b]) => ({ a, b, points: findEdge(grey, r.corners[a], r.corners[b], near) })).filter((e) => e.points);
      const next = edges.length >= 3 && measure({ ...marks, edges });
      if (!next || Object.keys(start.corners).some((k) => Math.hypot(next.corners[k][0] - start.corners[k][0], next.corners[k][1] - start.corners[k][1]) > reach * 2.5)) break;
      r = next;
    }
    let on = 0, beside = 0; const list = seen(r);                     // an edge that cannot be seen is no evidence; one that runs beside the drawing is
    for (const [a, b] of list) {
      const p = r.corners[a], q = r.corners[b], e = findEdge(grey, p, q, 3);
      if (e && dist(e, p, q) < 2.2) { on += e.share; continue; }
      const other = findEdge(grey, p, q, Math.max(14, reach * 0.6));
      if (other && other.share > 0.6 && dist(other, p, q) > 2.5) beside++;
    }
    const match = on / list.length;
    return { ...r, match, sure: !beside && match > 0.6, score: match - 0.15 * beside };
  };
  let best = null;
  for (const k of [1, 0.6, 1.5, 0.35, 2]) {
    const r = follow([reach * k, Math.max(8, (reach * k) / 2.5), 6]);
    if (!best || r.score > best.score + 0.01) best = r;
    if (best.score > 0.97) break;
  }
  return best;
}
