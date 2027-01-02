// The browser's side of PackFit. The program itself is written in Blood (blood/packfit) and runs as
// WebAssembly, which cannot touch a page on its own. This file tells it what happened and carries out the
// commands it answers with. It knows nothing about packaging, prices or accounts.

if (window.top !== window.self) throw new Error('PackFit does not run inside another page');     // a static host cannot send frame-ancestors
const root = document.getElementById('app'), $ = (s) => document.querySelector(s), on = (type, f) => document.addEventListener(type, f);
const shared = { get: (k) => { try { return localStorage.getItem(k) ?? ''; } catch { return ''; } }, set: (k, v) => { try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k); } catch { /* storage full or blocked */ } } };
const light = (yes) => { document.documentElement.dataset.theme = yes ? 'light' : 'dark'; $('meta[name=theme-color]').content = yes ? '#ffffff' : '#000000'; };
light(shared.get('packfit-theme') === 'light');

// ------------------------------------------------------------------ the program
let x, app;
const utf8 = new TextEncoder(), text = new TextDecoder(), none = new Uint8Array();
const put = (bytes) => { const at = x.blood_alloc(bytes.length || 1, 16) >>> 0; new Uint8Array(x.memory.buffer, at, bytes.length).set(bytes); return [at, bytes.length]; };
const free = ([at, n]) => x.blood_free(at, n || 1);
const answer = (n) => {
  const out = [x.blood_alloc(n || 1, 16) >>> 0, n];
  x.app_read(app, ...out);
  const list = JSON.parse(text.decode(new Uint8Array(x.memory.buffer, ...out)));
  free(out);
  return list;
};
const two = (n) => String(n).padStart(2, '0'), key = () => crypto.randomUUID();
const waiting = [];
let busy = false, broken = false;
/** Report an event and do what the program says. Events caused by the commands themselves wait their turn. */
function tell(kind, event = {}, bytes = none) {
  if (broken) return;
  waiting.push([kind, event, bytes]);
  if (busy || !app) return;
  busy = true;
  try {
    while (waiting.length) {
      const [k, e, b] = waiting.shift(), t = new Date();
      const json = put(utf8.encode(JSON.stringify({ kind: k, ms: t.getTime(), at: t.toISOString(), today: `${t.getFullYear()}-${two(t.getMonth() + 1)}-${two(t.getDate())}`, zone: -t.getTimezoneOffset(), uuid: key(), ...e }))), data = put(b);
      const list = answer(x.app_event(app, ...json, ...data) >>> 0);
      free(json); free(data);
      for (const c of list) run[c.c](c);
    }
  } catch (e) {                                                          // the program stopped: its memory can no longer be trusted, what was saved is safe
    broken = e instanceof WebAssembly.RuntimeError;
    console.error(e);
    run.toast({ text: broken ? '程式發生錯誤，請重新整理頁面' : '未完成，請再試一次' });
  } finally { busy = false; }
}

// ------------------------------------------------------------------ commands
const timers = new Map(), dialogs = new Map();
let unlock = null, stay = false, typedMail = '', told = {}, shown = [];
const into = (s, html) => { const t = Object.assign(document.createElement('template'), { innerHTML: html }); return t.content.firstElementChild; };
const run = {
  toast({ text: t }) { const el = $('#toast'); el.textContent = t; el.classList.add('on'); clearTimeout(timers.get('')); timers.set('', setTimeout(() => el.classList.remove('on'), 4000)); },
  title({ text: t }) { document.title = t; },
  text({ at, text: t }) { const el = $(at); if (el) el.textContent = t; },
  value({ at, value }) { const el = $(at); if (el) el.value = value; },
  disable({ at, on: yes }) { const el = $(at); if (el) el.disabled = !!yes; },
  focus({ at }) { $(at)?.focus({ preventScroll: true }); },
  top() { window.scrollTo(0, 0); },
  into_view({ at }) { $(at)?.scrollIntoView({ block: 'nearest' }); },
  print() { window.print(); },
  theme({ light: yes }) { light(yes); shown.forEach(paint); },
  store({ key: k, value }) { shared.set(k, value); },
  read({ key: k }) { tell('stored', { key: k, value: shared.get(k) }); },
  go({ hash }) { location.hash = hash; },
  home({ href }) { history.replaceState(null, '', href); },
  timer({ key: k, ms }) { clearTimeout(timers.get(k)); if (ms) timers.set(k, setTimeout(() => tell('tick', { key: k }), +ms)); },
  stay() { stay = true; },
  root({ html, typed }) {
    const old = typed ? [...root.querySelectorAll('.auth input')].map((i) => i.value) : [], at = typed ? document.activeElement?.name : '';
    root.innerHTML = html;
    if (typed) root.querySelectorAll('.auth input').forEach((i, n) => { if (old[n] !== undefined) i.value = old[n]; if (at && i.name === at) i.focus(); });
  },
  swap({ at, html }) { const old = root.querySelector(at), next = into(at, html); if (old && old.outerHTML !== next.outerHTML) old.replaceWith(next); },
  /** The mail address stays when signing in fails, the password does not. */
  keep({ value }) { typedMail = value; },
  kept({ at }) { const mail = $(at), pass = $('.auth [name=password]'); if (mail && typedMail) { mail.value = typedMail; if (pass) pass.value = ''; } },
  status({ text: t, warn }) { const el = $('#status'); if (el) { el.textContent = t; el.className = `status ${warn ? 'warn' : ''}`; } },
  page(p) {
    const el = document.activeElement, was = el?.dataset?.key ?? null, radio = el?.type === 'radio' ? el.name : null, caret = was && el.type === 'search' ? el.selectionStart : null;
    $('#company').textContent = p.company; $('#who').textContent = p.who; $('#theme').textContent = p.theme; $('#leave').textContent = p.leave;
    $('#load').hidden = $('#reset').hidden = !p.local;
    root.querySelectorAll('nav a').forEach((a) => { if (a.hash === `#/${p.tab}`) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
    if (p.top) menu(false);
    const main = $('#main');
    main.innerHTML = p.html; document.title = p.title;
    const used = {}, name = (s) => { const t = `${(s.closest('.block')?.querySelector('h2') ?? main.querySelector('h1')).textContent}表格`, n = (used[t] = (used[t] ?? 0) + 1); return `${t}${n > 1 ? ` ${n}` : ''}，可左右捲動`; };
    main.querySelectorAll('.scroll').forEach((s) => { if (s.scrollWidth > s.clientWidth) { s.tabIndex = 0; s.setAttribute('role', 'region'); s.setAttribute('aria-label', name(s)); } });
    const verdict = main.querySelector('.verdict'), says = verdict?.textContent;
    if (verdict && told.of === p.beam && told.says !== says) beam(verdict);
    if (p.beam) told = { of: p.beam, says };
    const again = was ? main.querySelector(`[data-key="${CSS.escape(was)}"]`) : radio ? main.querySelector(`input[name="${radio}"]:checked`) : null;
    if (again) { again.focus({ preventScroll: true }); if (caret !== null) again.setSelectionRange(caret, caret); } else if (p.top) { main.focus({ preventScroll: true }); window.scrollTo(0, 0); }
  },
  mount() { shown = [...root.querySelectorAll('canvas')]; shown.forEach((c) => { turnable(c); paint(c); }); },
  paint({ id }) { const c = document.getElementById(id); if (c) paint(c); },
  load({ id, total }) {                                                  // the boxes one after another
    if (matchMedia('(prefers-reduced-motion:reduce)').matches) return;
    const canvas = document.getElementById(id), start = performance.now();
    const tick = (now) => { if (!canvas.isConnected) return; const n = Math.min(+total, Math.ceil(((now - start) / 700) * total)); tell('load', { key: id, value: String(Math.max(0, n)) }); if (n < total) requestAnimationFrame(tick); };
    tell('load', { key: id, value: '0' }); requestAnimationFrame(tick);
  },
  download({ name, type, data }) {
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(new Blob([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], { type })), download: name });
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  },
  async fetch({ id, method, url, body, key: apikey, token }) {
    let status = 0, got = '';
    const headers = { ...(apikey ? { apikey } : {}), ...(body ? { 'Content-Type': 'application/json' } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) };
    try { const r = await fetch(url, { method, headers, body: body || undefined, cache: 'no-store', signal: AbortSignal.timeout(25000) }); got = await r.text(); status = r.status; } catch { status = 0; }
    tell('reply', { key: id, status, body: got });
  },
  /** One tab at a time renews the session; the others wait and then find it renewed. */
  lock() {
    const held = () => new Promise((done) => { unlock = done; tell('locked', { value: shared.get('packfit-session') }); });
    if (navigator.locks) navigator.locks.request('packfit-auth', held); else held();
  },
  unlock() { unlock?.(); unlock = null; },

  // dialogs
  ask({ id, title, body, ok, cancel, danger }) {
    const d = document.createElement('dialog'), button = (cls, value, type) => Object.assign(document.createElement('button'), { className: `btn ${cls}`.trim(), value, type });
    d.setAttribute('aria-labelledby', `${id}-title`);
    d.innerHTML = `<form method="dialog"><h2 id="${id}-title"></h2><div class="dialog-body">${body}</div><p class="error" role="alert" hidden></p><div class="dialog-buttons"></div></form>`;
    const form = d.querySelector('form'), yes = button(danger ? 'danger' : 'primary', 'yes', 'submit'), no = button('', 'no', 'button');
    d.querySelector('h2').textContent = title; yes.textContent = ok; no.textContent = cancel;
    d.querySelector('.dialog-buttons').append(...(cancel ? [no] : []), yes);
    no.onclick = () => d.close();
    form.onsubmit = (e) => { e.preventDefault(); yes.disabled = true; tell('answer', { key: id, fields: fields(form) }); };
    d.onclose = () => { d.remove(); dialogs.delete(id); tell('closed', { key: id }); };
    dialogs.set(id, d); document.body.append(d); d.showModal();
    (form.querySelector('[autofocus]') ?? form.querySelector('.dialog-body input, .dialog-body select') ?? yes).focus();
  },
  shut({ id }) { dialogs.get(id)?.close(); },
  /** The message goes under the control it is about, and leaves as soon as that control is changed. */
  complain({ id, name, text: t }) {
    const d = dialogs.get(id); if (!d) return;
    const form = d.querySelector('form'), error = d.querySelector('.error'), control = name ? form.elements[name] : null, field = control?.closest('.field');
    form.querySelector('[value=yes]').disabled = false;
    error.textContent = t; error.hidden = false; error.id = `${id}-problem`;
    if (!field) return;
    field.after(error);
    if (field.parentElement.classList.contains('row')) field.parentElement.append(error);
    control.setAttribute('aria-invalid', 'true'); control.setAttribute('aria-describedby', error.id); control.focus();
    control.addEventListener('input', () => { control.removeAttribute('aria-invalid'); control.removeAttribute('aria-describedby'); error.hidden = true; }, { once: true });
  },

  // the photo screens
  camera_open({ html }) {
    const d = camera = document.createElement('dialog');
    d.className = 'shoot'; d.setAttribute('aria-label', '拍照量測尺寸'); d.innerHTML = html;
    const canvas = d.querySelector('canvas'), spot = (e) => { const r = canvas.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
    let held = false;
    canvas.onpointerdown = (e) => { if (e.button > 0) return; held = true; canvas.setPointerCapture(e.pointerId); tell('cam', { name: 'down', ...spot(e) }); };
    canvas.onpointermove = (e) => { if (held) tell('cam', { name: 'drag', ...spot(e) }); };
    canvas.onpointerup = () => { if (held) { held = false; tell('cam', { name: 'up' }); } };
    canvas.onpointercancel = () => { held = false; tell('cam', { name: 'cancel' }); };
    canvas.onkeydown = (e) => { if (!/^(Arrow(Left|Right|Up|Down)|Enter)$/.test(e.key) || !canvas.classList.contains('mark')) return; e.preventDefault(); tell('cam', { name: 'key', key: e.key, shift: e.shiftKey }); };
    d.onchange = (e) => { const file = e.target.files?.[0]; e.target.value = ''; e.stopPropagation(); if (file) picture('photo', file); };
    d.onclick = (e) => {
      const el = e.target.closest('[data-cam]'); if (!el || el.disabled) return;
      const what = el.dataset.cam;
      if (what === 'take' || what === 'pick') d.querySelector(`[data-${what}]`).click(); else if (what === 'sample') picture('sample'); else tell('cam', { name: what });
    };
    const resized = new ResizeObserver(() => paint(canvas));
    d.onclose = () => { resized.disconnect(); d.remove(); if (camera === d) { camera = null; photo = null; turn++; } tell('cam', { name: 'close' }); };
    document.body.append(d); d.showModal(); resized.observe(canvas);
  },
  camera_shut() { const d = camera; camera = null; photo = null; turn++; d?.close(); },
  camera({ ask, steps, progress, about, mark }) {
    if (!camera) return;
    const had = document.activeElement?.dataset?.cam, body = camera.querySelector('.ask'), canvas = camera.querySelector('canvas'), bar = camera.querySelector('.steps');
    bar.innerHTML = steps; bar.setAttribute('aria-label', progress);
    canvas.setAttribute('aria-label', about); canvas.classList.toggle('mark', !!mark);
    body.innerHTML = ask;
    if (had && had !== 'close') (body.querySelector(`[data-cam="${had}"]:not(:disabled)`) ?? body.querySelector('.primary:not(:disabled)') ?? canvas).focus({ preventScroll: true });
    paint(canvas);
  },
  picture({ from }) { photo = null; picture(from); },
};

// ------------------------------------------------------------------ drawing
/** Each step is a list: p a face, d a dot, l a line, o a ring, i the photo, z the photo enlarged in a circle. */
function paint(canvas) {
  const w = canvas.clientWidth, h = canvas.clientHeight, dpr = window.devicePixelRatio || 1;
  if (!w || !h || broken) return;
  const id = put(utf8.encode(canvas.id)), list = answer(x.app_paint(app, ...id, w, h) >>> 0), c = canvas.getContext('2d');
  free(id);
  canvas.width = w * dpr; canvas.height = h * dpr;
  c.setTransform(dpr, 0, 0, dpr, 0, 0); c.lineJoin = 'round'; c.imageSmoothingQuality = 'high';
  const draw = {
    p(fill, line, width, dashed, ...at) { c.beginPath(); for (let i = 0; i < at.length; i += 2) c.lineTo(at[i], at[i + 1]); c.closePath(); if (fill) { c.fillStyle = fill; c.fill(); } if (line) { c.strokeStyle = line; c.lineWidth = width; c.setLineDash(dashed ? [4, 5] : []); c.stroke(); } },
    d(fill, px, py, r) { c.fillStyle = fill; c.beginPath(); c.arc(px, py, r, 0, 7); c.fill(); },
    l(color, width, dashed, ...at) { c.beginPath(); c.moveTo(at[0], at[1]); c.lineTo(at[2], at[3]); c.setLineDash(dashed ? [4, 5] : []); c.lineWidth = width; c.strokeStyle = color; c.stroke(); c.setLineDash([]); },
    o(color, width, px, py, r) { c.beginPath(); c.arc(px, py, r, 0, 7); c.lineWidth = width; c.strokeStyle = color; c.stroke(); },
    i(...at) { if (photo) c.drawImage(photo, ...at); },
    z(px, py, r, ...at) { c.save(); c.beginPath(); c.arc(px, py, r, 0, 7); c.fillStyle = '#000'; c.fill(); c.clip(); if (photo) c.drawImage(photo, ...at); c.restore(); },
  };
  for (const s of list) if (s) draw[s[0]](...s.slice(1));
}
/** Dragging and the arrow keys turn a drawing. */
function turnable(canvas) {
  let from = null;
  canvas.onpointerdown = (e) => { from = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = (e) => { if (!from) return; const [a, b] = from; from = [e.clientX, e.clientY]; tell('turn', { key: canvas.id, x: (a - e.clientX) * 0.01, y: (e.clientY - b) * 0.008 }); };
  canvas.onpointerup = canvas.onpointercancel = () => { from = null; };
  canvas.onkeydown = (e) => { const s = { ArrowLeft: [0.12, 0], ArrowRight: [-0.12, 0], ArrowUp: [0, 0.08], ArrowDown: [0, -0.08] }[e.key]; if (!s) return; e.preventDefault(); tell('turn', { key: canvas.id, x: s[0], y: s[1] }); };
}

// ------------------------------------------------------------------ photos
const LONG = 2000;                                                       // working size of a photo, long side
let camera = null, photo = null, turn = 0;
const files = {};
const fetched = (name) => (files[name] ??= fetch(name).then((r) => { if (!r.ok) throw new Error(name); return name.endsWith('.json') ? r.text() : r.blob(); }).catch((e) => { delete files[name]; throw e; }));
/** Read a picture and hand over its pixels. A newer request always replaces an older one. It is never stored or sent. */
async function picture(kind, file) {
  const mine = ++turn;
  if (kind !== 'guide') tell('picture', { name: 'wait', key: kind });
  try {
    const blob = file ?? await fetched('img/sample.jpg'), image = await createImageBitmap(blob), start = new Uint8Array(await blob.slice(0, 131072).arrayBuffer()), marks = kind === 'sample' ? await fetched('img/sample.json') : '';
    if (mine !== turn || !camera) return image.close();
    const k = Math.min(1, LONG / Math.max(image.width, image.height)), sheet = document.createElement('canvas'), c = sheet.getContext('2d', { willReadFrequently: true });
    sheet.width = Math.round(image.width * k); sheet.height = Math.round(image.height * k);
    c.imageSmoothingQuality = 'high'; c.drawImage(image, 0, 0, sheet.width, sheet.height); image.close();
    const pixels = c.getImageData(0, 0, sheet.width, sheet.height).data, bytes = new Uint8Array(start.length + pixels.length);
    bytes.set(start); bytes.set(pixels, start.length);
    photo = sheet;
    tell('picture', { name: 'show', key: kind, value: marks, x: start.length, w: sheet.width, h: sheet.height }, bytes);
  } catch { if (mine === turn && camera) tell('picture', { name: 'failed', key: kind }); }
}

// ------------------------------------------------------------------ small movements
/** Press feedback: a wave that starts where the button was pressed. */
function ripple(button, px, py) {
  const r = button.getBoundingClientRect(), w = document.createElement('i');
  w.className = 'ripple'; w.style.setProperty('--reach', `${2 * Math.hypot(Math.max(px - r.left, r.right - px), Math.max(py - r.top, r.bottom - py))}px`);
  w.style.left = `${px - r.left}px`; w.style.top = `${py - r.top}px`;
  button.append(w); w.onanimationend = () => w.remove();
}
/** Run a line once around a result that has just been recalculated. */
function beam(el) { const b = document.createElement('i'); b.className = 'beam'; b.setAttribute('aria-hidden', 'true'); el.append(b); b.onanimationend = () => b.remove(); }
/** The sheet with pages and tools on small screens. */
function menu(open) {
  const side = root.querySelector('.side'), button = side?.querySelector('.menu');
  if (!button) return;
  side.classList.toggle('open', open); button.setAttribute('aria-expanded', open); button.textContent = open ? '關閉' : '選單';
}

// ------------------------------------------------------------------ events
const fields = (form) => { const v = Object.fromEntries([...new FormData(form)].map(([k, s]) => [k, String(s)])); form.querySelectorAll('input[type=checkbox][name]').forEach((b) => { v[b.name] = String(b.checked); }); return v; };
const soon = (k, ms, f) => { clearTimeout(timers.get(k)); timers.set(k, setTimeout(f, ms)); };
const counted = (el, done) => { clearTimeout(timers.get('count')); tell('count', { key: el.dataset.line, value: el.value, checked: done }); };
const search = (el) => soon('find', 180, () => tell('find', { value: el.value }));
on('pointerdown', (e) => {
  const el = e.target.closest?.('.btn:not(.quiet)');
  if (el && !el.disabled && e.button === 0) ripple(el, e.clientX, e.clientY);
  if (!e.target.closest?.('.side')) menu(false);
});
on('pointercancel', () => document.querySelectorAll('.ripple').forEach((r) => r.remove()));             // the finger was scrolling
on('keydown', (e) => { const b = root.querySelector('.side.open .menu'); if (e.key === 'Escape' && b && !$('dialog[open]')) { menu(false); b.focus(); } });
on('click', (e) => {
  if (e.target.closest('[data-menu]')) return menu(e.target.closest('[data-menu]').getAttribute('aria-expanded') !== 'true');
  const el = e.target.closest('[data-do]');
  if (!el || el.disabled) return;
  const d = el.dataset;
  tell('do', { name: d.do, key: d.id ?? d.i ?? '', value: d.email ?? '', fields: Object.fromEntries([...root.querySelectorAll('#main input[id]')].map((i) => [i.id, i.value])) });
});
on('change', async (e) => {
  const el = e.target, d = el.dataset;
  if (d.line) return counted(el, true);
  if (d.set) return tell('set', { name: d.set, value: el.value, checked: !!el.checked });
  if (d.file) {
    const file = el.files[0];
    if (!file) return;
    const bytes = file.size > 15e6 ? none : new Uint8Array(await file.arrayBuffer());
    el.value = '';
    return tell('file', { name: d.file, key: file.name, w: file.size }, bytes);
  }
  for (const k of ['qty', 'bom', 'cfg', 'rule', 'impact', 'doc', 'role']) if (d[k] !== undefined) return tell('change', { name: k, key: d[k], value: el.value, checked: !!el.checked, fields: { field: d.field ?? '' } });
});
on('input', (e) => {
  const el = e.target;
  if (el.matches('[data-load]')) tell('load', { value: el.value });
  if (el.matches('[data-line]')) soon('count', 250, () => { if (el.isConnected) counted(el, false); });
  if (el.matches('[data-find]') && !e.isComposing) search(el);                                           // wait for the input method to finish
});
on('compositionend', (e) => { if (e.target.matches?.('[data-find]')) search(e.target); });
on('submit', (e) => { const form = e.target.closest('[data-form]'); if (!form) return; e.preventDefault(); tell('form', { name: form.dataset.form, fields: fields(form) }); });
on('focusin', (e) => { if ((e.target.matches?.('.auth input') && e.target.value === 'admin') || e.target.matches?.('[data-line]')) e.target.select(); });     // typing replaces the sample value
window.addEventListener('hashchange', () => tell('hash', { value: location.hash }));
window.addEventListener('resize', () => shown.forEach(paint));
for (const [type, yes] of [['beforeprint', true], ['afterprint', false]]) window.addEventListener(type, () => { tell('print', { checked: yes }); shown.forEach(paint); });
window.addEventListener('online', () => tell('online'));
window.addEventListener('storage', (e) => { if (e.key === 'packfit-project-v2') tell('stored', { key: e.key, value: e.newValue ?? '' }); });
const poll = () => { if (!document.hidden) tell('poll'); };
window.addEventListener('focus', poll);
setInterval(poll, 45000);
window.addEventListener('beforeunload', (e) => { stay = false; tell('leaving'); if (stay) e.preventDefault(); });

// ------------------------------------------------------------------ start
try {
  const { instance } = await WebAssembly.instantiateStreaming(fetch('packfit.wasm'), {});
  x = instance.exports;
  x.__wasm_call_ctors?.();
  app = x.app_open();
  waiting.length = 0;
  const link = location.hash.slice(1);
  tell('boot', { fields: {
    home: `${location.origin}${location.pathname}`, origin: location.origin, hash: location.hash, link: /(^|&)(access_token|error)=/.test(link) ? link : '',
    touch: String(matchMedia('(pointer:coarse)').matches), theme: shared.get('packfit-theme'), local: shared.get('packfit-project-v2'), session: shared.get('packfit-session'),
  } });
} catch (e) { console.error(e); root.textContent = '程式無法載入，請重新整理或更新瀏覽器。'; }
