// The photo screens: take or choose a picture, mark the sheet and the box, read the size.
// The picture stays in this page. It is never stored or sent.
import { CORNERS, EDGES, fitBox, fitSheet, focalLength, measure } from './measure.js';
import { esc } from './ui.js';

const LONG = 2000;                                                  // working size of the photo, long side
const SEEN = [...CORNERS, 'topLeft', 'topRight'];                     // corners with a handle once the box is drawn
const HINT = { front: [30, 58], left: [8, 46], right: [54, 44], top: [30, 28], topLeft: [8, 16], topRight: [54, 14] };
const NAMES = { front: '點最靠近你的底角', left: '點左邊的底角', right: '點右邊的底角', top: '點最靠近你的頂角' };
/** The box corner asked for, on a small drawing. */
const hint = (now) => { const p = HINT, path = (...k) => k.map((x) => p[x].join()).join(' ');
  return `<svg class="hint" viewBox="0 0 64 68" aria-hidden="true"><polygon points="${path('front', 'left', 'topLeft', 'top')}"/><polygon points="${path('front', 'right', 'topRight', 'top')}"/><polygon points="${path('top', 'topLeft')} 33,4 ${p.topRight.join()}"/><circle cx="${p[now][0]}" cy="${p[now][1]}" r="6"/></svg>`; };

/** The sample picture and its marks (as shares of width and height), fetched once. */
const files = {};
const fetched = (name) => (files[name] ??= fetch(name).then((r) => { if (!r.ok) throw new Error(name); return name.endsWith('.json') ? r.json() : r.blob(); }).catch((e) => { delete files[name]; throw e; }));

/** Ask for a photo and return { l, w, h, error } in cm, or null when closed. */
export function shoot({ title = '拍照量測尺寸', use = '使用這個尺寸' } = {}) {
  return new Promise((resolve) => {
    const d = document.createElement('dialog'), touch = matchMedia('(pointer:coarse)').matches;
    d.className = 'shoot'; d.setAttribute('aria-label', title);
    d.innerHTML = '<div class="start"><header class="bar"><p class="name">PackFit</p><ol class="steps"></ol><button type="button" class="btn quiet" data-cam="close">關閉</button></header><div class="stage"><canvas tabindex="0"></canvas></div><div class="ask"></div><input type="file" accept="image/*" capture="environment" hidden data-take><input type="file" accept="image/*" hidden data-pick></div>';
    const q = (s) => d.querySelector(s), canvas = q('canvas'), pen = canvas.getContext('2d');
    let photo = null, width = 0, height = 0, pixels = null, focal = 0, sample = false;
    let paper = [], vague = new Set(), box = {}, firm = new Set(), result = null, chosen = -1, cursor = null, moved = false, hold = null, turn = 0, loading = false, busy = false, error = '';

    const phase = () => (!photo || sample === 'guide' ? 0 : paper.length < 4 ? 1 : NEXT() ? 2 : 3);
    const NEXT = () => CORNERS.slice(0, 4).find((k) => !box[k]);
    const points = () => [...paper.map((p, i) => ['paper', i, p]), ...Object.entries(box).map(([k, p]) => ['box', k, p])];
    const grey = (x, y) => { const i = 4 * (Math.min(height - 1, Math.max(0, y)) * width + Math.min(width - 1, Math.max(0, x))); return 0.299 * pixels[i] + 0.587 * pixels[i + 1] + 0.114 * pixels[i + 2]; };

    // ---------------------------------------------------------------- picture
    const fit = () => { const w = canvas.clientWidth, h = canvas.clientHeight, k = Math.min(w / width, h / height); return { k, x: (w - width * k) / 2, y: (h - height * k) / 2, w, h }; };
    function draw() {
      const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight;
      if (!w || !d.open) return;
      canvas.width = w * dpr; canvas.height = h * dpr;
      pen.setTransform(dpr, 0, 0, dpr, 0, 0); pen.clearRect(0, 0, w, h);
      if (!photo) return;
      const f = fit(), at = ([x, y]) => [f.x + x * f.k, f.y + y * f.k];
      pen.imageSmoothingQuality = 'high';
      pen.drawImage(photo, f.x, f.y, width * f.k, height * f.k);
      overlay(pen, at);
      if (hold || cursor) loupe(hold?.p ?? cursor, f);
    }
    function overlay(c, at, thin = 1) {
      const line = (a, b, color, dash = []) => { for (const [s, lw, ds] of [['rgba(0,0,0,.55)', 4.5, []], [color, 2, dash]]) { if (ds !== dash && dash.length) continue; c.beginPath(); c.moveTo(...a); c.lineTo(...b); c.setLineDash(ds); c.lineWidth = lw * thin; c.strokeStyle = s; c.stroke(); } c.setLineDash([]); };
      if (paper.length === 4) { const m = paper.reduce((t, p) => [t[0] + p[0] / 4, t[1] + p[1] / 4], [0, 0]), ring = [...paper].sort((a, b) => Math.atan2(a[1] - m[1], a[0] - m[0]) - Math.atan2(b[1] - m[1], b[0] - m[0])).map(at); ring.forEach((p, i) => line(p, ring[(i + 1) % 4], '#fff')); }
      if (result) {
        const g = (k) => at(result.corners[k]);
        for (const [face, alpha] of [[['front', 'left', 'topLeft', 'top'], .22], [['front', 'right', 'topRight', 'top'], .32], [['top', 'topLeft', 'topBack', 'topRight'], .14]]) { c.beginPath(); face.forEach((k, i) => (i ? c.lineTo(...g(k)) : c.moveTo(...g(k)))); c.closePath(); c.fillStyle = `rgba(37,125,224,${alpha})`; c.fill(); }
        EDGES.forEach(([a, b], i) => line(g(a), g(b), '#7db9ff', i > 8 ? [4, 5] : []));
      } else for (const [a, b] of [['front', 'left'], ['front', 'right'], ['front', 'top']]) if (box[a] && box[b]) line(at(box[a]), at(box[b]), '#7db9ff');
      points().forEach(([kind, , p], i) => { const [x, y] = at(p); c.beginPath(); c.arc(x, y, 8 * thin, 0, 7); c.lineWidth = 5 * thin; c.strokeStyle = 'rgba(0,0,0,.55)'; c.stroke(); c.lineWidth = (i === chosen ? 4 : 2) * thin; c.strokeStyle = kind === 'paper' ? '#fff' : '#7db9ff'; c.stroke(); });
    }
    /** Three times larger, beside the finger, with the exact spot in the middle. */
    function loupe(p, f) {
      const r = Math.min(64, f.w / 5), zoom = Math.max(0.9, f.k * 3.2), [x, y] = [f.x + p[0] * f.k, f.y + p[1] * f.k];
      const cx = Math.min(f.w - r - 4, Math.max(r + 4, x)), above = y - r - 46 > r + 4, cy = above ? y - r - 46 : Math.min(f.h - r - 4, y + r + 46);
      pen.save(); pen.beginPath(); pen.arc(cx, cy, r, 0, 7); pen.fillStyle = '#000'; pen.fill(); pen.clip();
      pen.drawImage(photo, cx - p[0] * zoom, cy - p[1] * zoom, width * zoom, height * zoom);
      pen.restore();
      pen.beginPath(); pen.moveTo(cx - 12, cy); pen.lineTo(cx - 3, cy); pen.moveTo(cx + 3, cy); pen.lineTo(cx + 12, cy); pen.moveTo(cx, cy - 12); pen.lineTo(cx, cy - 3); pen.moveTo(cx, cy + 3); pen.lineTo(cx, cy + 12);
      pen.lineWidth = 4; pen.strokeStyle = 'rgba(0,0,0,.6)'; pen.stroke(); pen.lineWidth = 1.5; pen.strokeStyle = '#fff'; pen.stroke();
      pen.beginPath(); pen.arc(cx, cy, r, 0, 7); pen.lineWidth = 2; pen.stroke();
    }

    // ---------------------------------------------------------------- text
    function show() {
      const n = phase(), body = q('.ask'), had = document.activeElement?.dataset?.cam;
      q('.steps').innerHTML = [0, 1, 2].map((i) => `<li class="${i <= Math.max(0, n - 1) && n ? 'on' : ''}"></li>`).join('');
      q('.steps').setAttribute('aria-label', n ? `第 ${n} 步，共 3 步` : '準備拍照');
      canvas.setAttribute('role', 'img');
      canvas.setAttribute('aria-label', n === 0 ? '拍法示意：A4 紙平放在紙盒前，從斜上方拍，兩者都完整入鏡' : n === 3 ? `照片與量出的線框，${label()}` : '照片。方向鍵移動準星，Enter 標記');
      canvas.classList.toggle('mark', n > 0);
      const again = `<button type="button" class="btn" data-cam="again">${touch ? '重拍' : '換照片'}</button>`, undo = `<button type="button" class="btn" data-cam="undo"${points().length ? '' : ' disabled'}>復原</button>`;
      const text = [
        () => `<div><h1>拍照量測尺寸</h1><p class="count">A4 紙平放在貨品前，從斜上方拍</p></div><div class="controls"><p class="muted" role="status">${loading ? '讀取照片中' : '紙的四個角、貨品的底角與頂角都要入鏡。適用方形的盒子，照片不會上傳。'}</p>${error ? `<p class="error" role="alert">${esc(error)}</p>` : ''}
          <div class="go">${touch ? '<button type="button" class="btn primary" data-cam="take">拍照</button><button type="button" class="btn" data-cam="pick">選照片</button>' : '<button type="button" class="btn primary" data-cam="pick">選照片</button><button type="button" class="btn" data-cam="sample">用範例</button>'}</div>${touch ? '<button type="button" class="btn quiet" data-cam="sample">用範例試試看</button>' : ''}</div>`,
        () => `<div><h1>點 A4 紙的四個角</h1><p class="count"><b>${paper.length}</b> / 4</p></div><div class="controls"><p class="muted">按住可放大，放開就標記。</p><div class="go even">${undo}${again}</div></div>`,
        () => `<div class="with-hint"><div><h1>${NAMES[NEXT()]}</h1><p class="count"><b>${Object.keys(box).length}</b> / 4</p></div>${hint(NEXT())}</div><div class="controls"><p class="muted">按住可放大，放開就標記。</p><div class="go even">${undo}${again}</div></div>`,
        () => { const [act, say] = verdict(); return busy ? '<div><h1>對齊中</h1></div>' : `<div><h1>${result ? '線框對齊了嗎？' : '量不出來'}</h1><p class="count">${result ? `<b>${label()}</b> 公分` : '標記的位置不像一個盒子'}</p></div>
          <div class="controls"><p class="${act ? 'notice' : 'muted'}">${say}</p>
          <div class="go"><button type="button" class="btn primary" data-cam="use"${result ? '' : ' disabled'}>${use}</button>${again}</div></div>`; },
      ][n]();
      body.innerHTML = text;
      if (had && had !== 'close') (body.querySelector(`[data-cam="${had}"]:not(:disabled)`) ?? body.querySelector('.primary:not(:disabled)') ?? canvas).focus({ preventScroll: true });
      draw();
    }
    const label = () => (result ? `${result.l}×${result.w}×${result.h}` : '');
    /** What to tell the person about the result, and whether they have to act on it. */
    const verdict = () => (!result ? [true, '請拖曳圓點修正，或重拍一張。'] : !moved && vague.size ? [true, 'A4 紙的邊緣不清楚，請拖曳白色圓點對準紙角。'] : !moved && result.sure === false ? [true, '有一段邊線對不上，請拖曳藍色圓點對準。']
      : result.error > 2 ? [true, `誤差約 ±${result.error.toFixed(1)} 公分，偏大。靠近一點重拍會更準。`] : [false, `誤差約 ±${Math.max(0.1, result.error).toFixed(1)} 公分。沒對齊時，拖曳圓點修正。`]);

    // ---------------------------------------------------------------- marks
    const spare = (css, low, high) => Math.min(high, Math.max(low, css / fit().k));                // screen distance in pixels of the photo
    const marks = () => ({ paper, vague, box, firm, width, height, focal, loose: spare(4, 6, 24) });
    /** Line the drawing up with the photo; marks set by hand afterwards stay where they are. */
    function settle(reach) {
      result = phase() === 3 ? fitBox({ ...marks(), grey, reach }) : null;
      if (result) for (const k of SEEN) if (!firm.has(k)) box[k] = result.corners[k];
    }
    function add(p) {
      if (busy || points().some(([, , o]) => Math.hypot(o[0] - p[0], o[1] - p[1]) < 12)) return;
      if (paper.length < 4) { paper.push(p); if (paper.length === 4) ({ corners: paper, vague } = fitSheet(grey, paper, spare(11, 16, 60))); return show(); }
      box[NEXT()] = p;
      if (NEXT()) return show();
      busy = true; show();                                          // a moment of work: let the last mark appear first
      setTimeout(() => { settle(spare(11, 16, 60)); busy = false; if (d.isConnected) show(); }, 30);
    }
    const inside = ([x, y]) => [Math.min(width, Math.max(0, x)), Math.min(height, Math.max(0, y))];
    const spotOf = (e) => { const r = canvas.getBoundingClientRect(), f = fit(); return [(e.clientX - r.left - f.x) / f.k, (e.clientY - r.top - f.y) / f.k]; };
    canvas.onpointerdown = (e) => {
      if (!phase() || busy || e.button > 0) return;
      const p = spotOf(e), f = fit(), all = phase() === 3 ? points() : [], i = all.reduce((b, [, , o], n) => (Math.hypot(o[0] - p[0], o[1] - p[1]) < (b < 0 ? 26 / f.k : Math.hypot(all[b][2][0] - p[0], all[b][2][1] - p[1])) ? n : b), -1);
      if (i < 0 && (phase() === 3 || p[0] < -10 || p[1] < -10 || p[0] > width + 10 || p[1] > height + 10)) return;
      canvas.setPointerCapture(e.pointerId); cursor = null; chosen = i;
      hold = i < 0 ? { p: inside(p) } : { on: all[i], from: p, was: all[i][2], p: all[i][2] };
      draw();
    };
    canvas.onpointermove = (e) => {
      if (!hold) return;
      const p = spotOf(e);
      if (hold.on) { hold.p = inside([hold.was[0] + p[0] - hold.from[0], hold.was[1] + p[1] - hold.from[1]]); put(hold.on, hold.p); result = measure(marks()) ?? result; } else hold.p = inside(p);
      draw();
    };
    const put = ([kind, k], p) => { if (kind === 'paper') { vague.delete(paper[k]); paper[k] = p; } else { box[k] = p; firm.add(k); } moved = true; };
    canvas.onpointerup = () => { const h = hold; hold = null; if (!h) return; if (!h.on) return add(h.p); if (h.p !== h.was) settle(spare(4, 8, 24)); show(); };
    canvas.onpointercancel = () => { hold = null; draw(); };
    canvas.onkeydown = (e) => {
      const n = phase(), step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (!n || !(step || e.key === 'Enter')) return;
      e.preventDefault();
      if (n === 3) {                                                // Enter picks the next mark, arrows move it
        const all = points();
        if (e.key === 'Enter') { chosen = (chosen + 1) % all.length; cursor = all[chosen][2]; return draw(); }
        if (chosen < 0) chosen = 0;
        const [kind, k, p] = all[chosen], to = inside([p[0] + step[0] * (e.shiftKey ? 10 : 2), p[1] + step[1] * (e.shiftKey ? 10 : 2)]);
        put([kind, k], to); cursor = to; settle(spare(4, 8, 24)); return show();
      }
      cursor ??= [width / 2, height / 2];
      if (e.key === 'Enter') { const p = cursor; add(p); return; }
      cursor = inside([cursor[0] + step[0] * (e.shiftKey ? 40 : 8), cursor[1] + step[1] * (e.shiftKey ? 40 : 8)]); draw();
    };

    // ---------------------------------------------------------------- files
    const clear = () => { paper = []; vague = new Set(); box = {}; firm = new Set(); result = null; chosen = -1; moved = false; cursor = hold = null; };
    /** Everything is gathered first and shown in one step. A newer request always replaces an older one, so a slow download never swallows a tap. */
    async function load(source, kind) {
      const mine = ++turn;
      if (kind !== 'guide') { error = ''; loading = true; show(); }
      try {
        const blob = await source, picture = await createImageBitmap(blob), start = new Uint8Array(await blob.slice(0, 131072).arrayBuffer()), given = kind === 'sample' ? await fetched('img/sample.json') : null;
        if (mine !== turn || !d.isConnected) return picture.close();
        const k = Math.min(1, LONG / Math.max(picture.width, picture.height)), sheet = document.createElement('canvas'), c = sheet.getContext('2d', { willReadFrequently: true });
        sheet.width = width = Math.round(picture.width * k); sheet.height = height = Math.round(picture.height * k);
        c.imageSmoothingQuality = 'high'; c.drawImage(picture, 0, 0, width, height); picture.close();
        pixels = c.getImageData(0, 0, width, height).data; photo = sheet; sample = kind; focal = focalLength(start); clear();
        if (given) { const at = ([x, y]) => [x * width, y * height]; paper = given.paper.map(at); box = Object.fromEntries(CORNERS.map((n) => [n, at(given.box[n])])); settle(16); }
      } catch {
        if (mine !== turn || !d.isConnected) return;
        loading = false;
        if (kind !== 'guide') { error = kind === 'photo' ? '這張照片打不開，請改用 JPG 或 PNG' : '範例載入失敗，請檢查網路'; return intro(); }
      }
      loading = false; show();
    }
    /** Back to the first screen; the sample picture shows how to take the photo. */
    const intro = () => { photo = null; clear(); show(); return load(fetched('img/sample.jpg'), 'guide'); };
    d.addEventListener('change', (e) => { const file = e.target.files?.[0]; e.target.value = ''; if (file) load(file, 'photo'); e.stopPropagation(); });
    d.addEventListener('click', (e) => {
      const el = e.target.closest('[data-cam]');
      if (!el || el.disabled) return;
      ({
        close: () => d.close(), take: () => q('[data-take]').click(), pick: () => q('[data-pick]').click(), sample: () => load(fetched('img/sample.jpg'), 'sample'), again: () => { error = ''; intro(); },
        undo: () => { const last = CORNERS.findLast((k) => box[k]); if (last) delete box[last]; else paper.pop(); show(); },
        use: () => { d.answer = { l: result.l, w: result.w, h: result.h, error: result.error }; d.close(); },
      })[el.dataset.cam]();
    });
    const resized = new ResizeObserver(draw);
    d.addEventListener('close', () => { resized.disconnect(); d.remove(); resolve(d.answer ?? null); });
    document.body.append(d); d.showModal(); resized.observe(canvas); intro();
  });
}
