// Drawings: top view of a carton (SVG) and a rotatable 3D view (canvas, no WebGL needed).
export const COLORS = ['#257de0', '#f47230', '#00a884', '#8b6fd6', '#d9a406', '#c2496b', '#5b6b73'];
let printing = false;
/** Lines on black by default; the light theme and paper get a filled drawing. */
const look = () => (printing || document.documentElement.dataset.theme === 'light'
  ? { wall: '#f4f4f4', floor: '#e6e6e6', edge: '#6b6b6b', dot: '#b5b5b5', faces: [-0.12, -0.32, 0.28], line: () => 'rgba(255,255,255,.9)' }
  : { wall: null, floor: '#0c0c0c', edge: '#8c8c8c', dot: '#4d4d4d', faces: [-0.74, -0.84, -0.6], line: (hex) => shade(hex, 0.22) });

/** Top view to scale. `full` holds the largest length and width in the comparison, so drawings share one scale. */
export function topView(carton, placements, full, color) {
  const { l, w } = carton, off = 1, x0 = 0, y0 = full.w - w;
  const layer = placements.filter((p) => p.z < 0.01);
  return `<svg class="topview" viewBox="-1 -1 ${full.l + 2} ${full.w + 2}" style="width:100%" role="img" aria-label="外箱俯視圖，長 ${l} 公分、寬 ${w} 公分">
    <rect class="tray" x="${x0}" y="${y0}" width="${l}" height="${w}"/>
    ${layer.map((p) => `<rect x="${x0 + off + p.x}" y="${y0 + off + p.y}" width="${p.l}" height="${p.w}" fill="${color}" stroke="${color}"/>`).join('')}</svg>`;
}

const shade = (hex, k) => {
  const n = parseInt(hex.slice(1), 16), f = (v) => Math.round(k > 0 ? v + (255 - v) * k : v * (1 + k));
  return `rgb(${f(n >> 16)},${f((n >> 8) & 255)},${f(n & 255)})`;
};

/** Back-to-front order of non-overlapping boxes seen from direction v (orthographic). */
export function paintOrder(boxes, v) {
  const n = boxes.length, after = boxes.map(() => []), wait = new Array(n).fill(0);
  const lo = (b) => [b.x, b.y, b.z], hi = (b) => [b.x + b.l, b.y + b.w, b.z + b.h];
  for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
    const a0 = lo(boxes[i]), a1 = hi(boxes[i]), b0 = lo(boxes[j]), b1 = hi(boxes[j]);
    let iFirst = false, jFirst = false;
    for (let k = 0; k < 3; k++) {
      if (a1[k] <= b0[k] + 1e-6) { if (v[k] > 0) iFirst = true; else jFirst = true; }
      if (b1[k] <= a0[k] + 1e-6) { if (v[k] > 0) jFirst = true; else iFirst = true; }
    }
    if (iFirst && !jFirst) { after[i].push(j); wait[j]++; }
    if (jFirst && !iFirst) { after[j].push(i); wait[i]++; }
  }
  const depth = boxes.map((b) => (b.x + b.l / 2) * v[0] + (b.y + b.w / 2) * v[1] + (b.z + b.h / 2) * v[2]);
  const left = new Set(boxes.keys()), out = [];
  while (left.size) {
    const free = [...left].filter((i) => wait[i] === 0), from = free.length ? free : [...left];
    const next = from.reduce((a, b) => (depth[b] < depth[a] ? b : a));
    left.delete(next); out.push(next);
    for (const j of after[next]) wait[j]--;
  }
  return out;
}

const angles = new Map();                    // keeps the chosen view while the page re-renders

/**
 * Draw `view = { id, carton, placements, colors, full, show }` and let the reader turn it by dragging
 * or with the arrow keys. `full` is the largest carton on the page (same scale), `show` the number of
 * boxes already loaded.
 */
export function mount3d(canvas, view) {
  const at = angles.get(view.group ?? view.id) ?? { yaw: 0.72, pitch: 0.55 };
  angles.set(view.group ?? view.id, at);
  const draw = () => {
    const width = canvas.clientWidth, height = canvas.clientHeight, dpr = window.devicePixelRatio || 1;
    if (!width) return;
    canvas.width = width * dpr; canvas.height = height * dpr;
    const c = canvas.getContext('2d'), { l, w, h } = view.carton, f = view.full;
    const ink = look();
    const [cy, sy, cp, sp] = [Math.cos(at.yaw), Math.sin(at.yaw), Math.cos(at.pitch), Math.sin(at.pitch)];
    const v = [cp * cy, cp * sy, sp];
    const scale = Math.min(width / Math.hypot(f.l, f.w), height / (Math.hypot(f.l, f.w) * 0.56 + f.h)) * 0.97;
    const pt = (x, y, z) => {
      const [a, b, d] = [x - l / 2, y - w / 2, z - h / 2];
      return [width / 2 + (-sy * a + cy * b) * scale, height / 2 - (-sp * cy * a - sp * sy * b + cp * d) * scale];
    };
    const poly = (ps, fill, stroke, lw = 1, dash = []) => {
      c.beginPath(); ps.forEach((p, i) => (i ? c.lineTo(...p) : c.moveTo(...p))); c.closePath();
      if (fill) { c.fillStyle = fill; c.fill(); }
      if (stroke) { c.strokeStyle = stroke; c.lineWidth = lw; c.setLineDash(dash); c.stroke(); }
    };
    const face = (b, axis, max) => {
      const X = [b.x, b.x + b.l], Y = [b.y, b.y + b.w], Z = [b.z, b.z + b.h], k = max ? 1 : 0;
      if (axis === 0) return [pt(X[k], Y[0], Z[0]), pt(X[k], Y[1], Z[0]), pt(X[k], Y[1], Z[1]), pt(X[k], Y[0], Z[1])];
      if (axis === 1) return [pt(X[0], Y[k], Z[0]), pt(X[1], Y[k], Z[0]), pt(X[1], Y[k], Z[1]), pt(X[0], Y[k], Z[1])];
      return [pt(X[0], Y[0], Z[k]), pt(X[1], Y[0], Z[k]), pt(X[1], Y[1], Z[k]), pt(X[0], Y[1], Z[k])];
    };
    c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, width, height); c.lineJoin = 'round';
    const outer = { x: 0, y: 0, z: 0, l, w, h };
    [2, 0, 1].forEach((a) => poly(face(outer, a, v[a] < 0), a === 2 ? ink.floor : ink.wall, ink.edge, 1.1));
    c.fillStyle = ink.dot;
    if (v[2] > 0) for (let x = 5; x < l; x += 5) for (let y = 5; y < w; y += 5) { const [a, b] = pt(x, y, 0); c.beginPath(); c.arc(a, b, 0.9, 0, 7); c.fill(); }
    const boxes = view.placements.slice(0, view.show ?? view.placements.length).map((b) => ({ ...b, x: b.x + 1, y: b.y + 1 }));
    for (const i of paintOrder(boxes, v)) {
      const b = boxes[i], color = view.colors[b.label] ?? COLORS[0];
      ink.faces.forEach((k, a) => poly(face(b, a, v[a] > 0), shade(color, k), ink.line(color), 1.1));
    }
    [0, 1, 2].forEach((a) => poly(face(outer, a, v[a] > 0), null, ink.edge, 1.1, [4, 5]));
  };
  let from = null;
  canvas.onpointerdown = (e) => { from = [e.clientX, e.clientY, at.yaw, at.pitch]; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = (e) => {
    if (!from) return;
    at.yaw = from[2] - (e.clientX - from[0]) * 0.01;
    at.pitch = Math.max(0.08, Math.min(1.45, from[3] + (e.clientY - from[1]) * 0.008));
    redraw(view.group ?? view.id);
  };
  canvas.onpointerup = canvas.onpointercancel = () => { from = null; };
  canvas.onkeydown = (e) => {
    const step = { ArrowLeft: [0.12, 0], ArrowRight: [-0.12, 0], ArrowUp: [0, 0.08], ArrowDown: [0, -0.08] }[e.key];
    if (!step) return;
    e.preventDefault();
    at.yaw += step[0]; at.pitch = Math.max(0.08, Math.min(1.45, at.pitch + step[1]));
    redraw(view.group ?? view.id);
  };
  mounted.push({ canvas, draw, group: view.group ?? view.id, view });
  draw();
  return { view, draw };
}

let mounted = [];
const alive = () => (mounted = mounted.filter((m) => m.canvas.isConnected));
const redraw = (group) => alive().forEach((m) => { if (m.group === group) m.draw(); });
export const redrawAll = () => alive().forEach((m) => m.draw());
if (typeof window !== 'undefined') {
  window.addEventListener('resize', redrawAll);
  window.addEventListener('beforeprint', () => { printing = true; redrawAll(); });
  window.addEventListener('afterprint', () => { printing = false; redrawAll(); });
}
/** Load the boxes one after another, in packing order. */
export function load(shown) {
  const total = shown.view.placements.length, start = performance.now();
  if (matchMedia('(prefers-reduced-motion:reduce)').matches) return;
  const tick = (now) => {
    shown.view.show = Math.min(total, Math.ceil(((now - start) / 700) * total));
    shown.draw();
    if (shown.view.show < total) requestAnimationFrame(tick);
  };
  shown.view.show = 0; shown.draw(); requestAnimationFrame(tick);
}
