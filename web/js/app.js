// Start-up, routing and event handling.
import * as E from './engine.js';
import { shoot } from './camera.js';
import * as cloud from './cloud.js';
import { scenario, linerCase, ORDERS, FIXED_CARTON } from './data.js';
import { mount3d, load, redrawAll, COLORS } from './draw.js';
import { applyImport, customerSheet, documentIndex, exportWorkbook, ImportProblem, readWorkbook, writeBackCsv } from './erp.js';
import { GROUPS, ROLES, TITLES, colors, page, presets, resetViews, views } from './pages.js';
import { S, canApprove, canEdit, close, commit, flush, isAdmin, listen, localProject, openLocal, openProject, openTeam, reload, settle, unsaved } from './store.js';
import { ask, beam, download, esc, n0, opts, pct, ripple, skeleton, toast, zhTime } from './ui.js';

if (window.top !== window.self) throw new Error('PackFit does not run inside another page');     // a static host cannot send frame-ancestors
const root = document.getElementById('app');
const setTheme = (t) => { document.documentElement.dataset.theme = t; document.querySelector('meta[name=theme-color]').content = t === 'light' ? '#ffffff' : '#000000'; };
try { if (localStorage.getItem('packfit-theme') === 'light') setTheme('light'); } catch { /* private window */ }
const DEMO = 'admin';      // Account and password of the demonstration. Public by design: it opens local scenario data, never the database.
const G = { ready: false, demo: false, start: 'home', step: 0, order: 0, lines: {}, mine: null, box: FIXED_CARTON, auth: 'signin', orgs: null, opening: '', busy: false, error: '', info: '', remote: null };
const scheme = (id) => E.find(S.project.schemes, 'id', id);
const size = (d) => esc(E.dimLabel(d));

// ------------------------------------------------------------------ start page
const demo = scenario(), dots = { ...Object.fromEntries(demo.skus.map((s, i) => [s.sku, COLORS[i]])), mine: COLORS[0] };
let drawn = '';
/** One question per screen: which order, which carton, then the answer. The drawing shows the real packing. */
function startPage(typing = false) {
  const mine = G.order === 'mine' ? G.mine : null, order = mine ? { name: '我的貨', lines: [['mine', mine.qty]] } : { ...ORDERS[G.order], lines: linesOf(G.order) }, cost = (c) => n0(c.freight), total = order.lines.reduce((t, x) => t + x[1], 0);
  const all = E.cartonCandidates(demo, mine ? [{ label: 'mine', box: mine.size, qty: mine.qty, upright: false, topClear: false }] : E.orderLines(demo, order.lines)), made = mine && !all.some((c) => c.fits) && custom(mine);
  if (made) all.unshift(made);
  const best = total ? all.find((c) => c.fits) : undefined, fixed = all.find((c) => c.carton.code === FIXED_CARTON), now = fixed.fits ? fixed : best ?? fixed, picked = all.find((c) => c.carton.code === G.box && c.fits) ?? (mine ? best : null) ?? now;
  const inside = G.auth === 'password' || cloud.user() || G.start === 'login', step = inside ? 2 : best ? G.step : 0, shown = [mine ? best ?? now : now, picked, best][step];
  const body = G.auth === 'password' ? passwordForm() : cloud.user() ? orgPicker() : G.start === 'login' ? authForm() : [askOrder, askCarton, answer][step]({ order, mine, all, now, best, picked, cost, total });
  document.title = 'PackFit｜裝箱省成本，合規更輕鬆';
  const boxed = (c, id, name) => `<figure><canvas id="${id}" tabindex="0" role="img" aria-label="${esc(order.name)}裝入${name} ${size(c.carton.size)} 公分，${c.fits ? `空隙率 ${pct(c.void)}` : c.why.text}，可用方向鍵旋轉"></canvas>
      <figcaption><b>${name}</b> ${size(c.carton.size)} 公分<br>${!total ? '還沒有貨' : c.fits ? `<span>外箱空隙率 ${pct(c.void)}</span>　<span>海運費 ${cost(c)} 元</span>` : c.why.text}</figcaption></figure>`;
  const called = (c) => (c.carton.code === 'MADE' ? '訂做外箱' : c === now && !mine ? '現行外箱' : c === best ? '建議外箱' : '外箱'), both = !inside && step === 2 && best !== now, views = both ? [now, best] : [shown];
  const html = `<div class="start"><header class="bar"><p class="name">PackFit</p>
      ${inside ? '' : `<ol class="steps" aria-label="第 ${step + 1} 步，共 3 步">${[0, 1, 2].map((n) => `<li class="${n <= step ? 'on' : ''}"></li>`).join('')}</ol>`}
      ${inside ? '' : '<button class="btn quiet" data-do="toLogin">登入</button>'}</header>
    <section class="stage${both ? ' both' : ''}" aria-label="裝箱示意">${views.map((c, i) => boxed(c, `s${i}`, called(c))).join('')}</section>
    <main class="ask">${body}</main></div>`;
  if (typing) {                                                     // the field being typed in stays, everything that depends on it is replaced
    const fresh = Object.assign(document.createElement('template'), { innerHTML: html }).content;
    for (const s of ['.stage', '.after', '.reset']) { const old = root.querySelector(s), next = fresh.querySelector(s); if (old.outerHTML !== next.outerHTML) old.replaceWith(next); }
    root.querySelector('.go .primary').disabled = !best;             // the button itself stays, or a tap that ends the typing would be lost
  } else root.innerHTML = html;
  const full = Object.fromEntries(['l', 'w', 'h'].map((k) => [k, Math.max(now.carton.size[k], shown.carton.size[k])]));
  const drawings = views.map((c, i) => mount3d(document.getElementById(`s${i}`), { id: `s${i}`, group: 'start', carton: c.carton.size, placements: c.placements ?? [], colors: dots, full }));
  const key = `${G.order}${mine ? E.dimLabel(mine.size) : ''}*${order.lines.map((x) => x[1])}${shown.carton.code}`;
  if (drawn !== key) load(drawings.at(-1));
  drawn = key;
}
/** A carton made to measure, for goods that fit none of the stock sizes. */
function custom({ size: box, qty }) {
  const d = E.fitCarton(box, qty), placements = E.gridPlacements(box, E.usable(d), qty, 'mine');
  if (placements.length < qty || Math.max(d.l, d.w) > 120 || Math.min(d.l, d.w) > 80 || d.h > 100) return null;
  const carton = { code: 'MADE', name: '訂做外箱', size: d };
  return { carton, placements, fits: true, why: null, void: E.voidRatio(E.litres(d), E.litres(box) * qty), freight: E.cartonFreight(demo, carton) };
}
/** The goods of a sample order, with the numbers the person has typed over them. */
const linesOf = (i) => G.lines[i] ?? ORDERS[i].lines;
const amount = (v) => Math.max(0, Math.min(200, Math.round(+v) || 0));
const figure = (value, unit) => `<p class="count"><b>${value}</b> ${unit}</p>`;
const pick = (name, label, list, value) => `<fieldset class="pick-box"><legend>${label}</legend>${list.map(([v, t, small = '', off = false]) => `<label><input type="radio" name="${name}" data-set="${name}" value="${esc(v)}"${String(v) === String(value) ? ' checked' : ''}${off ? ' disabled' : ''}><span>${t}</span>${small ? `<small>${small}</small>` : ''}</label>`).join('')}</fieldset>`;
const enterDemo = (primary) => (lastWork() ? `<button class="btn${primary ? ' primary' : ''}" data-do="begin" data-id="kept">繼續上次</button>` : `<button class="btn${primary ? ' primary' : ''}" data-do="begin" data-id="demo">立即體驗</button>`);
const askOrder = ({ order, mine, all, best, total }) => `<div><h1><span>裝箱省成本</span>　<span>合規更輕鬆</span></h1><p class="lead">輸入商品尺寸與出貨數量，PackFit 會比較不同的裝箱方案，協助您降低運輸成本，並預先檢核歐盟包裝法規、整理所需文件。</p></div>
  <div class="controls">${pick('startOrder', '請選擇出貨訂單', [...ORDERS.map((o, i) => [i, o.name]), ...(G.mine ? [['mine', '我的貨']] : [])], G.order)}
    ${mine ? `<div class="mine"><p><i style="background:${dots.mine}"></i>${size(mine.size)} 公分</p><label class="field">一箱幾件<input type="number" min="1" max="200" step="1" inputmode="numeric" data-set="mineQty" data-key="mineQty" value="${mine.qty}"></label></div>`
    : `<div class="amounts">${order.lines.map(([c, q]) => `<label class="field"><span><i style="background:${dots[c]}"></i>${esc(E.skuOf(demo, c).name)}</span><input type="number" min="0" max="200" step="1" inputmode="numeric" data-line="${esc(c)}" value="${q}"></label>`).join('')}</div>`}
    <div class="after">${best ? '' : `<p class="notice" role="status">${!total ? '請至少填一件。' : all.some((c) => c.why?.code === 'weight') ? `一箱超過 ${E.RULES.maxGross} 公斤，請減少件數。` : '一箱裝不下，請減少件數。'}</p>`}</div>
    <div class="reset">${G.lines[G.order] ? '<button class="btn quiet" data-do="resetLines">恢復原本件數</button>' : ''}</div>
    <button class="btn camera" data-do="shootMine">${G.mine ? '重新拍照量測' : '拍照量測尺寸'}</button>
    ${messages()}<div class="go"><button class="btn primary" data-do="step" data-id="1"${best ? '' : ' disabled'}>下一步</button>${enterDemo(false)}</div></div>`;
const askCarton = ({ mine, all, now, best, picked, cost }) => `<div><h1>用哪個外箱？</h1>${figure(pct(picked.void), '空隙率')}</div>
  <div class="controls">${pick('startBox', '外箱（公分）', [...all].sort((a, b) => E.litres(b.carton.size) - E.litres(a.carton.size)).map((c) => [c.carton.code, size(c.carton.size), !c.fits ? c.why.text : c === best ? `${c.carton.code === 'MADE' ? '訂做' : '建議'}　${cost(c)} 元` : c === now && !mine ? `現行　${cost(c)} 元` : `${cost(c)} 元`, !c.fits]), picked.carton.code)}
    <div class="go"><button class="btn primary" data-do="step" data-id="2">下一步</button><button class="btn" data-do="step" data-id="0">上一步</button></div></div>`;
const answer = ({ mine, all, now, best }) => { const saved = Math.round(now.freight) - Math.round(best.freight); return `<div><h1>${best.carton.code === 'MADE' ? '建議訂做' : '選好了'}</h1>${saved ? figure(n0(saved), '元　每箱省下的海運費') : figure(pct(best.void), '空隙率')}</div>
  <div class="controls">
    ${best.carton.code === 'MADE' ? '' : `<p>${E.explain(all)}</p>`}
    <p class="muted">${mine ? '帶入系統，和其他貨品一起試排' : '進到系統還能比較包材方案、檢查歐盟包裝規定、查每批貨用了哪一版包材。先用 A 公司的資料試，免註冊。'}</p>
    <div class="go">${mine ? '<button class="btn primary" data-do="begin" data-id="mine">帶入混裝選箱</button>' : enterDemo(true)}<button class="btn" data-do="step" data-id="1">上一步</button></div>${!mine && lastWork() ? '<button class="btn quiet" data-do="begin" data-id="demo">重新開始</button>' : ''}</div>`; };
const messages = () => `${G.error ? `<p class="error" role="alert">${esc(G.error)}</p>` : ''}${G.info ? `<p class="notice" role="status">${esc(G.info)}</p>` : ''}`;
const busy = () => (G.busy ? ' disabled' : '');

/** Unfinished trial work on this computer; an untouched scenario is nothing to go back to. */
const lastWork = () => { const p = localProject(); return p?.log?.length ? p : null; };
function authForm() {
  const [title, action] = { signin: ['登入', '登入'], signup: ['建立帳號', '建立帳號'], recover: ['重設密碼', '寄送重設信'] }[G.auth], signin = G.auth === 'signin';
  const other = (m, text) => `<button type="button" class="btn quiet" data-do="auth" data-id="${m}">${text}</button>`;
  return `<h1>${title}</h1><form class="stack auth" data-form="${G.auth}">${signin ? `<label class="field">帳號<input type="text" name="email" inputmode="email" autocapitalize="none" spellcheck="false" autocomplete="username" value="${DEMO}" required></label>`
    : '<label class="field">公司信箱<input type="email" name="email" autocomplete="username" required></label>'}
    ${G.auth === 'recover' ? '' : `<label class="field">密碼${signin ? '' : '（至少 10 個字元）'}<input type="password" name="password" autocomplete="${signin ? 'current-password' : 'new-password'}" minlength="${signin ? 1 : 10}"${signin ? ` value="${DEMO}"` : ''} required></label>`}
    ${messages()}<button class="btn primary"${busy()}>${action}</button>${signin ? `<p class="small muted">示範帳號與密碼皆為 ${DEMO}，資料只存在這台電腦。</p>` : ''}
    <p class="row">${signin ? `${G.ready ? `${other('signup', '建立帳號')}${other('recover', '忘記密碼')}` : ''}<button type="button" class="btn quiet" data-do="home">返回</button>` : other('signin', '返回登入')}</p></form>`;
}
const passwordForm = () => `<h1>設定新密碼</h1><form class="stack auth" data-form="password"><label class="field">新密碼（至少 10 個字元）<input type="password" name="password" autocomplete="new-password" minlength="10" required></label>${messages()}<button class="btn primary"${busy()}>儲存</button></form>`;
function orgPicker() {
  if (G.opening) return `<h1>${esc(G.opening)}</h1>${skeleton('正在載入公司資料')}`;
  const list = G.orgs;
  return `<h1>${list?.length ? '選擇公司' : '建立公司'}</h1><p class="muted">${esc(cloud.user().email)}</p>${messages()}
    ${list === null ? (G.error ? '' : skeleton('正在讀取公司清單', 2)) : list.length ? `<div class="stack">${list.map((o) => `<button class="btn org" data-do="org" data-id="${o.id}"${busy()}><strong>${esc(o.name)}</strong><span>${ROLES[o.role]}</span></button>`).join('')}</div>`
    : '<p>受邀加入者，請改用受邀信箱登入。</p>'}
    ${list ? `<form class="stack auth" data-form="createOrg">${list.length ? '<h2>建立公司</h2>' : ''}<label class="field">公司名稱<input name="name" maxlength="80" required></label>
      <label class="field">起始資料<select name="seed"><option value="blank">空白</option><option value="demo">A 公司示範資料</option></select></label><button class="btn${list.length ? '' : ' primary'}"${busy()}>建立</button></form>` : ''}
    <p class="row"><button class="btn quiet" data-do="signOut">登出</button></p>`;
}
const blank = () => ({ ...scenario(), sample: false, skus: [], schemes: [], approvals: [], batches: [], docs: {}, log: [], cartons: scenario().cartons.filter((c) => /模組/.test(c.name)) });
async function loadOrgs(auto = true) {
  G.orgs = null; render();
  try {
    G.orgs = await cloud.myOrgs(); G.error = '';
    if (auto && G.orgs.length === 1) return enter(G.orgs[0]);
  } catch (e) { G.orgs = e.code === 'missing' ? null : []; G.error = e.message; if (e.code === 'expired') G.start = 'login'; }
  render();
}
async function enter(org) {
  G.busy = true; G.opening = org.name; render();
  try {
    const draft = await openTeam(org);
    G.busy = false; G.opening = ''; pickFirstOrder(); go('dashboard');
    if (draft) keepDraft(draft, '離線時的修改與同事的更新衝突，未套用。');
  } catch (e) { close(); G.busy = false; G.opening = ''; G.error = e.message; render(); }
}

// ------------------------------------------------------------------ rendering
const current = () => { const k = location.hash.replace(/^#\//, ''); return page[k] ? k : 'dashboard'; };
const go = (k) => { if (current() === k && location.hash) render(true); else location.hash = `#/${k}`; };
const STATE = { saved: '已儲存', dirty: '儲存中', saving: '儲存中', offline: '離線，連線後自動儲存', expired: '登入過期，尚未儲存', conflict: '資料有衝突' };
function showStatus() {
  const el = root.querySelector('#status');
  if (!el) return;
  el.textContent = S.team ? STATE[S.team.state] + (S.team.state === 'saved' && S.team.at ? `（${zhTime(S.team.at).split(' ').at(-1)}）` : '') : G.demo ? `${DEMO} 已登入，存在本機` : '試用中，存在本機';
  el.className = `status ${S.team?.state === 'offline' || S.team?.state === 'expired' || S.team?.state === 'conflict' ? 'warn' : ''}`;
}
let mounted = [], told = {};
function render(top = false) {
  if (!S.project) return startPage();
  const el = document.activeElement, key = el?.dataset?.key ?? null, radio = el?.type === 'radio' ? el.name : null, caret = key && el.type === 'search' ? el.selectionStart : null;
  const now = current();
  resetViews(); settle();
  const html = page[now](G.remote);
  if (!root.querySelector('.frame')) {
    root.innerHTML = `<a class="skip" href="#main">跳到內容</a><div class="frame"><header class="side"><div class="name">PackFit<small id="company"></small></div><p id="status" class="status" role="status"></p><button class="btn menu" data-do="menu" aria-expanded="false" aria-controls="sheet">選單</button><div class="sheet" id="sheet"><nav aria-label="功能">${GROUPS.map(([g, list]) => `${g ? `<p>${g}</p>` : ''}${list.filter(([k]) => k !== 'members' || G.ready).map(([k, t]) => `<a href="#/${k}">${t}</a>`).join('')}`).join('')}</nav>
      <div class="tools"><p id="who"></p><button class="btn quiet" data-do="saveFile">下載備份</button><label class="btn quiet" id="load">載入備份<input class="sr" type="file" accept=".json" data-file="project"></label><button class="btn quiet" data-do="reset" id="reset">重設資料</button><button class="btn quiet" data-do="theme" id="theme"></button><button class="btn quiet" data-do="leave" id="leave"></button></div></div></header><main id="main" tabindex="-1"></main></div>`;
  }
  const q = (s) => root.querySelector(s);
  q('#company').textContent = S.project.company;
  q('#who').textContent = S.team ? `${cloud.user()?.email ?? ''}，${ROLES[S.team.role]}` : '';
  q('#load').hidden = q('#reset').hidden = !!S.team;
  q('#theme').textContent = document.documentElement.dataset.theme === 'light' ? '深色' : '淺色';
  q('#leave').textContent = S.team ? '切換公司或登出' : '離開';
  root.querySelectorAll('nav a').forEach((a) => {
    if (a.hash !== `#/${now}`) return a.removeAttribute('aria-current');
    a.setAttribute('aria-current', 'page');
  });
  if (top) menu(false);
  showStatus();
  const main = q('#main');
  main.innerHTML = html;
  document.title = `${TITLES[now]}｜PackFit`;
  mounted = views.map((v) => mount3d(document.getElementById(v.id), v));
  const used = {}, name = (x) => { const t = `${(x.closest('.block')?.querySelector('h2') ?? main.querySelector('h1')).textContent}表格`, n = (used[t] = (used[t] ?? 0) + 1); return `${t}${n > 1 ? ` ${n}` : ''}，可左右捲動`; };
  main.querySelectorAll('.scroll').forEach((x) => { if (x.scrollWidth > x.clientWidth) { x.tabIndex = 0; x.setAttribute('role', 'region'); x.setAttribute('aria-label', name(x)); } });
  const verdict = main.querySelector('.verdict'), text = verdict?.textContent;
  if (verdict && told.sku === S.sku && told.text !== text) beam(verdict);
  if (now === 'schemes') told = { sku: S.sku, text };
  const again = key ? main.querySelector(`[data-key="${CSS.escape(key)}"]`) : radio ? main.querySelector(`input[name="${radio}"]:checked`) : null;
  if (again) { again.focus({ preventScroll: true }); if (caret !== null) again.setSelectionRange(caret, caret); }
  else if (top) { main.focus({ preventScroll: true }); window.scrollTo(0, 0); }
  if (top && (now === 'history' || now === 'members') && S.team) loadRemote(now);
}
/** The sheet with pages and tools on small screens. */
function menu(open) {
  const side = root.querySelector('.side'), button = side?.querySelector('.menu');
  if (!button) return;
  side.classList.toggle('open', open); button.setAttribute('aria-expanded', open); button.textContent = open ? '關閉' : '選單';
}
const update = (note) => { commit(note); render(); };
async function loadRemote(kind) {
  const id = S.team.id;
  G.remote = null;
  if (unsaved()) await flush();
  try {
    const r = kind === 'history' ? { audit: await cloud.audit(id), revisions: await cloud.revisions(id) } : { members: await cloud.members(id), invites: isAdmin() ? await cloud.invites(id) : [] };
    if (S.team?.id !== id || current() !== kind) return;
    G.remote = r;
    if (kind === 'members') { const me = r.members.find((m) => m.user_id === cloud.user().id); if (me) S.team.role = me.role; }
    render(); G.remote = null;
  } catch (e) { toast(e.message); }
}

// ------------------------------------------------------------------ saving problems
function keepDraft(data, text) {
  return ask({ title: '修改未儲存', cancel: '不保留', ok: '下載我的修改', body: `<p>${esc(text)}</p><p>可先下載，再對照補上。</p>` })
    .then((ok) => { if (ok) download(JSON.stringify({ ...data, log: [] }, null, 1), `packfit_未儲存的修改_${E.isoDate()}.json`, 'application/json'); });
}
listen({
  status: showStatus,
  reloaded(by) { if (!S.project) return; render(); if (by) toast(`已載入 ${by} 的更新`); },
  async conflict(by, mine) {
    await reload().catch((e) => toast(e.message));
    await keepDraft(mine, `${by || '其他成員'} 剛更新資料，已載入最新內容。你最後的修改未套用。`);
  },
  async rejected(e, mine) {
    if (e.code === 'expired') { toast(e.message); return signInAgain(); }
    await reload().catch(() => {});
    toast(e.message);
    if (mine && e.code !== 'approve_forbidden') await keepDraft(mine, `${e.message}。已載入最新內容。`);
  },
});
let asking = false;
async function signInAgain() {
  if (asking) return;
  asking = true;
  const email = cloud.user()?.email ?? '';
  const ok = await ask({ title: '重新登入', ok: '登入', body: `<p>修改仍在這台電腦，登入後繼續儲存。</p><label class="field">公司信箱<input type="email" name="email" value="${esc(email)}" autocomplete="username" required></label><label class="field">密碼<input type="password" name="password" autocomplete="current-password" required autofocus></label>`,
    async check(v) { try { await cloud.signIn(v.email.trim(), v.password); return ''; } catch (e) { return e.message; } } });
  asking = false;
  if (ok) { S.team.state = 'saved'; if (unsaved()) flush(); else render(true); }
}

// ------------------------------------------------------------------ project actions
function review(s, tested = true) {
  if (tested) E.retest(S.project, s);
  if (s.status === 'approved') { s.status = 'needs_review'; toast('方案須重新核准'); }
}
/** The order chosen on the start page goes along into the trial. */
const carryOrder = () => {
  const o = ORDERS[G.order];
  if (!o || !presets().includes(o)) return;
  S.orderName = G.lines[G.order] ? 'custom' : o.name; S.lines = Object.fromEntries(linesOf(G.order));
};
const pickOrder = (name) => { S.orderName = name; S.lines = Object.fromEntries(ORDERS.find((o) => o.name === name).lines); };
function pickFirstOrder() {
  const pre = presets()[0], first = S.project.skus.find((s) => E.baseline(S.project, s.sku));
  S.fixed = E.find(S.project.cartons, 'code', FIXED_CARTON)?.code ?? S.project.cartons[0]?.code ?? '';
  if (pre) pickOrder(pre.name); else { S.orderName = 'custom'; S.lines = first ? { [first.sku]: 1 } : {}; }
}
const freeId = (sku) => { let i = 0; while (scheme(`${sku}-S${i}`) || S.project.approvals.some((a) => a.scheme === `${sku}-S${i}`)) i++; return `${sku}-S${i}`; };
const freeCode = (list, prefix) => { let i = 1; while (E.find(list, 'code', `${prefix}${i}`)) i++; return `${prefix}${i}`; };
const positive = (v) => Number.isFinite(+v) && +v > 0;
const dimsField = (name, title, value = {}) => `<fieldset class="row dims"><legend>${title}（公分）　<button type="button" class="btn quiet" data-do="shoot">拍照</button></legend>${[['l', '長'], ['w', '寬'], ['h', '高']].map(([k, t]) => `<label class="field">${t}<input type="number" name="${name}_${k}" min="0.1" step="any" value="${value[k] ?? ''}" required></label>`).join('')}</fieldset>`;
const dims = (v, name) => ({ l: +v[`${name}_l`], w: +v[`${name}_w`], h: +v[`${name}_h`] });
const newScheme = (sku, name, box, carton) => ({ id: freeId(sku), sku, name, box, carton, units: 0, status: 'draft', dropTest: false,
  components: [{ item: `PK-BX-${sku}`, name: '彩盒', material: S.project.materials[0].code, layer: 'sales', weight: 0, qty: 1, cost: 0, version: 'v1', supplier: '', report: '' }] });
/** Goods measured with the camera become an item with a draft scheme, so every page can use them. */
function addPhotographed({ sku, name, size: box, qty }, only = false) {
  S.project.skus.push({ sku, name, size: { ...box }, weight: 0, annual: 0, channel: '', food: false, upright: false, topClear: false });
  S.project.schemes.push(newScheme(sku, '現行方案', { ...box }, ''));
  S.lines = { ...(only ? {} : S.lines), [sku]: qty }; S.orderName = 'custom'; commit(`拍照新增品項 ${sku} ${name}，${E.dimLabel(box)} 公分`);
}
const cartonField = () => `<label class="field">外箱<select name="carton"><option value="">依混裝訂單選箱</option>${opts(S.project.cartons.map((c) => [c.code, `${c.name} ${E.dimLabel(c.size)}`]))}</select></label>`;
const report = (p, id, about) => customerSheet(p, E.find(p.schemes, 'id', id), about);
const versionLines = (a, b) => [['核准版本', `V${a.version}`], ['生效日', a.effective], ...(b ? [['出貨批號', b.no], ['出貨日', b.date], ['數量', b.qty]] : [])];

const act = {
  // start
  async begin(el) {
    const kept = lastWork(), again = el.dataset.id === 'demo';
    if (again && kept && !await ask({ title: '重新開始？', body: '<p>上次的修改會清除。</p>', ok: '重新開始', danger: true })) return;
    G.demo = false; openLocal(again || !kept ? scenario() : kept);
    pickFirstOrder();
    if (el.dataset.id !== 'mine') { carryOrder(); return go('schemes'); }
    const code = freeCode(S.project.skus.map((x) => ({ code: x.sku })), 'P-');
    addPhotographed({ sku: code, name: '我的貨', size: G.mine.size, qty: G.mine.qty }, true); go('orders');
  },
  async shootMine() {
    const r = await shoot();
    if (r) { G.mine = { size: { l: r.l, w: r.w, h: r.h }, qty: G.mine?.qty ?? 4 }; G.order = 'mine'; G.box = ''; G.step = 0; render(); }
    root.querySelector(r ? '.mine input' : '[data-do=shootMine]')?.focus({ preventScroll: true });
  },
  resetLines() { delete G.lines[G.order]; render(); root.querySelector('[data-set="startOrder"]:checked').focus({ preventScroll: true }); },
  step(el) { G.step = +el.dataset.id; G.error = G.info = ''; render(); root.querySelector('.ask input:checked, .ask .btn.primary')?.focus({ preventScroll: true }); window.scrollTo(0, 0); },
  menu(el) { menu(el.getAttribute('aria-expanded') !== 'true'); },
  clearFilter() { S.find = ''; S.status = ''; S.shown = 50; render(); root.querySelector('[data-find]')?.focus(); },
  theme() { const light = document.documentElement.dataset.theme !== 'light'; setTheme(light ? 'light' : 'dark'); try { localStorage.setItem('packfit-theme', light ? 'light' : 'dark'); } catch { /* private window */ } render(); redrawAll(); },
  toLogin() { G.start = 'login'; G.auth = 'signin'; G.error = G.info = ''; render(); root.querySelector('.auth button.primary')?.focus(); },
  home() { G.start = 'home'; G.error = G.info = ''; render(); },
  auth(el) { G.auth = el.dataset.id; G.error = G.info = ''; render(); root.querySelector('.auth input')?.focus(); },
  org(el) { enter(G.orgs.find((o) => o.id === el.dataset.id)); },
  async signOut() { await cloud.signOut(); G.orgs = null; G.error = G.info = ''; G.auth = 'signin'; render(); },
  async leave() {
    if (S.team) { await flush(); if (unsaved() && !await ask({ title: '修改尚未儲存', body: '<p>目前離線。修改會留在這台電腦，下次開啟時繼續儲存。</p>', ok: '離開' })) return; }
    const team = !!S.team || !!cloud.user(), login = team || G.demo;
    G.demo = false;
    close(); history.replaceState(null, '', location.pathname); root.innerHTML = ''; G.start = login ? 'login' : 'home';
    if (team) loadOrgs(false); else render();
  },
  // files
  saveFile() { download(JSON.stringify(S.project, null, 1), `packfit_${S.project.company}_${E.isoDate()}.json`, 'application/json'); },
  template() { download(exportWorkbook(scenario()), 'packfit_匯入範本.xlsx'); },
  all() { download(exportWorkbook(S.project), `packfit_全部資料_${E.isoDate()}.xlsx`); },
  csv() { download(writeBackCsv(S.project), `packfit_ERP寫回_${E.isoDate()}.csv`, 'text/csv;charset=utf-8'); },
  customerSheet() { const s = scheme(S.customer); download(report(S.project, s.id), `${s.id}_包材資料表.xlsx`); },
  sheetOf(el) { const a = S.project.approvals[+el.dataset.i]; download(report(E.snapshotProject(S.project, a), a.scheme, versionLines(a)), `${a.scheme}_V${a.version}_包材資料表.xlsx`); },
  batchSheet(el) {
    const b = S.project.batches[+el.dataset.i], a = E.versionAt(S.project, b.sku, b.date);
    download(report(E.snapshotProject(S.project, a), a.scheme, versionLines(a, b)), `${b.no}_包材資料表.xlsx`);
  },
  docIndex() { const s = scheme(S.doc); download(documentIndex(S.project, s), `${s.id}_佐證文件清單.xlsx`); },
  print() { window.print(); },
  async reset() { if (await ask({ title: '重設資料？', body: '<p>所有修改會清除，回到 A 公司示範資料。</p>', ok: '重設', danger: true })) { openLocal(scenario()); pickFirstOrder(); render(true); toast('已重設'); } },
  async linerCase() { if (await ask({ title: '載入換料案例？', body: '<p>方案 C 量產後，內襯改向供應商乙訂購，含批號 B01 至 B05。目前的資料會被取代。</p>', ok: '載入' })) { openLocal(linerCase()); commit('載入換料案例'); S.batch = 'B02'; pickFirstOrder(); render(); } },
  more() { S.shown += 50; render(); },
  // camera
  async shoot(el) {
    const r = await shoot(), box = el.closest('fieldset');
    if (r) for (const k of ['l', 'w', 'h']) box.querySelector(`[name$=_${k}]`).value = r[k];
    el.focus();
  },
  async shootItem() {
    const r = await shoot();
    if (!r) return;
    const v = await ask({ title: '加入這件貨', ok: '加入', body: `<div class="row"><label class="field">料號<input name="sku" value="${freeCode(S.project.skus.map((x) => ({ code: x.sku })), 'P-')}" maxlength="40" required></label><label class="field wide">品名<input name="name" maxlength="80" required autofocus></label></div>${dimsField('box', '外尺寸', r)}<label class="field">件數<input type="number" name="qty" min="1" max="200" step="1" value="1" required></label>`,
      check: (x) => (E.skuOf(S.project, x.sku.trim()) ? { name: 'sku', text: `料號 ${x.sku.trim()} 已存在` } : '') });
    if (v) { addPhotographed({ sku: v.sku.trim(), name: v.name.trim(), size: dims(v, 'box'), qty: Math.round(+v.qty) }); render(); toast('已加入'); }
  },
  async shootBox() {
    const r = await shoot();
    if (!r) return;
    const s = scheme(S.bom); s.box = { l: r.l, w: r.w, h: r.h }; review(s); update(`修改 ${s.name}（${s.id}）的包裝 BOM`); toast(`彩盒改為 ${E.dimLabel(s.box)} 公分`);
  },
  // schemes
  view(el) { S.view = el.dataset.id; S.sku = scheme(S.view).sku; if (current() === 'schemes') render(); },
  editBom() { S.bom = S.view; go('bom'); },
  async addSku() {
    const v = await ask({ title: '新增品項', ok: '新增', body: `<div class="row"><label class="field">料號<input name="sku" maxlength="40" required></label><label class="field wide">品名<input name="name" maxlength="80" required></label></div>${dimsField('size', '產品尺寸')}
      <div class="row"><label class="field">產品重（公克）<input type="number" name="weight" min="0" step="any" value="0" required></label><label class="field">每年輸歐（台）<input type="number" name="annual" min="0" step="1" value="0" required></label></div>${dimsField('box', '彩盒外尺寸')}${cartonField()}
      <label class="check"><input type="checkbox" name="upright">須直立</label><label class="check"><input type="checkbox" name="topClear">上方不壓貨</label><label class="check"><input type="checkbox" name="food">接觸食品</label>`,
      check(x) {
        if (E.skuOf(S.project, x.sku.trim())) return { name: 'sku', text: `料號 ${x.sku.trim()} 已存在` };
        const a = [x.size_l, x.size_w, x.size_h].map(Number).sort((m, n) => m - n), b = [x.box_l, x.box_w, x.box_h].map(Number).sort((m, n) => m - n);
        return a.some((m, i) => m > b[i]) ? { name: 'box_l', text: '彩盒須大於產品尺寸' } : '';
      } });
    if (!v) return;
    const sku = v.sku.trim();
    S.project.skus.push({ sku, name: v.name.trim(), size: dims(v, 'size'), weight: +v.weight, annual: Math.round(+v.annual), channel: '', food: v.food, upright: v.upright, topClear: v.topClear });
    const s = newScheme(sku, '現行方案', dims(v, 'box'), v.carton);
    S.project.schemes.push(s); S.sku = sku; S.view = S.bom = S.doc = s.id;
    commit(`新增品項 ${sku} ${v.name.trim()}`); go('bom'); toast('已新增，請填寫包材');
  },
  async addScheme() {
    const v = await ask({ title: '建立方案', ok: '建立', body: `<label class="field">方案名稱<input name="name" value="現行方案" maxlength="60" required></label>${dimsField('box', '彩盒外尺寸')}${cartonField()}` });
    if (!v) return;
    const s = newScheme(S.sku, v.name.trim(), dims(v, 'box'), v.carton);
    S.project.schemes.push(s); S.view = S.bom = s.id; commit(`為 ${S.sku} 建立方案 ${s.name}`); go('bom');
  },
  design() {
    const s = scheme(S.view), units = Math.max(1, Math.min(200, Math.round(+document.getElementById('units').value) || 1));
    const box = E.fitCarton(s.box, units), area = 2 * (box.l + box.w) * (box.w + box.h) / 1e4, code = `CT-${s.id}`, paper = E.find(S.project.materials, 'code', 'CORR') ?? S.project.materials[0];
    S.project.cartons = S.project.cartons.filter((c) => c.code !== code);
    S.project.cartons.push({ code, name: `${s.id} 專用箱`, size: box, weight: Math.round(area * 880), cost: Math.round(area * 32), material: paper.code, custom: true });
    s.carton = code; s.units = units; review(s);
    update(`為 ${s.name} 設計外箱 ${E.dimLabel(box)}，每箱 ${units} 件`); toast(`外箱 ${E.dimLabel(box)} 公分，重量與單價為估計`);
  },
  duplicate() {
    const from = scheme(S.view), s = structuredClone(from);
    Object.assign(s, { name: `${s.name}（複製）`, id: freeId(s.sku), status: 'draft', dropTest: false });
    S.project.schemes.push(s); S.view = s.id; update(`複製 ${from.name} 為 ${s.id}`); toast('已複製為草稿');
  },
  async remove() {
    const s = scheme(S.view);
    if (!await ask({ title: `刪除「${s.name}」？`, ok: '刪除', danger: true })) return;
    S.project.schemes = S.project.schemes.filter((x) => x !== s); delete S.project.docs[s.id]; S.view = ''; update(`刪除草稿 ${s.name}（${s.id}）`);
  },
  async approve() {
    const s = scheme(S.view), sku = E.skuOf(S.project, s.sku), from = E.earliest(S.project, s.sku), gaps = E.documents(S.project, s).filter((d) => d.state !== 'ok');
    const v = await ask({ title: `核准${s.name}`, ok: '核准', body: `<p>將存為 V${1 + S.project.approvals.filter((a) => a.scheme === s.id).length}，之後無法更改。${from === '2000-01-01' ? '首次核准可填過去的生效日。' : ''}</p>
      ${gaps.length ? `<p class="notice">${gaps.length} 份文件未齊：${esc([...new Set(gaps.map((d) => d.title))].join('、'))}</p>` : ''}
      <label class="field">生效日<input type="date" name="effective" value="${E.isoDate()}" min="${from}" required></label><label class="field">說明<input name="note" maxlength="200" placeholder="例如：通過落摔測試"></label>` });
    if (!v) return;
    const a = E.approve(S.project, s.id, { effective: v.effective, note: v.note.trim(), by: cloud.user()?.email && S.team ? cloud.user().email : '試用者' });
    commit(`核准 ${sku.name} ${s.name} V${a.version}，${v.effective} 生效`); render();
    if (S.team) { await flush(); if (S.team?.state === 'saved') toast(`已核准 V${a.version}`); render(); } else toast(`已核准 V${a.version}`);
  },
  // BOM and parameters
  addLine() {
    const s = scheme(S.bom); let i = 1; while (E.find(s.components, 'item', `PK-${s.sku}-${i}`)) i++;
    s.components.push({ item: `PK-${s.sku}-${i}`, name: '', material: S.project.materials[0].code, layer: 'sales', weight: 0, qty: 1, cost: 0, version: 'v1', supplier: '', report: '' });
    review(s); update(`在 ${s.name} 新增包材`);
  },
  dropLine(el) {
    const s = scheme(S.bom);
    if (s.components.length === 1) return toast('至少保留一項包材');
    const [c] = s.components.splice(+el.dataset.i, 1); review(s); update(`從 ${s.name} 刪除包材 ${c.item}`);
  },
  addCarton() { const code = freeCode(S.project.cartons, 'CT-N'); S.project.cartons.push({ code, name: '新外箱', size: { l: 50, w: 40, h: 40 }, weight: 816, cost: 33, material: (E.find(S.project.materials, 'code', 'CORR') ?? S.project.materials[0]).code, custom: false }); update(`新增外箱 ${code}`); },
  dropCarton(el) {
    const c = S.project.cartons[+el.dataset.i], used = S.project.schemes.find((s) => s.carton === c.code);
    if (used) return toast(`${used.name}使用中，請先改選外箱`);
    S.project.cartons.splice(+el.dataset.i, 1); update(`刪除外箱 ${c.name}`);
  },
  addMaterial() { const code = freeCode(S.project.materials, 'M'); S.project.materials.push({ code, name: '新材質', family: 'other', recyclable: false, epr: 0 }); update(`新增材質 ${code}`); },
  dropMaterial(el) {
    const m = S.project.materials[+el.dataset.i], used = S.project.schemes.find((s) => s.components.some((c) => c.material === m.code)) ?? S.project.cartons.find((c) => c.material === m.code);
    if (used || S.project.materials.length === 1) return toast(used ? `${used.name}使用中，無法刪除` : '至少保留一種材質');
    S.project.materials.splice(+el.dataset.i, 1); update(`刪除材質 ${m.name}`);
  },
  async dropSku(el) {
    const s = S.project.skus[+el.dataset.i];
    if (S.project.approvals.some((a) => a.sku === s.sku) || S.project.batches.some((b) => b.sku === s.sku)) return toast('已有核准版本或批號，無法刪除');
    if (!await ask({ title: `刪除 ${s.sku} ${s.name}？`, body: '<p>草稿方案會一併刪除。</p>', ok: '刪除', danger: true })) return;
    S.project.schemes.filter((x) => x.sku === s.sku).forEach((x) => delete S.project.docs[x.id]);
    S.project.schemes = S.project.schemes.filter((x) => x.sku !== s.sku); S.project.skus = S.project.skus.filter((x) => x !== s); update(`刪除品項 ${s.sku} ${s.name}`);
  },
  // change impact
  example() { S.impact = { item: 'PK-IN-DF12', draft: { supplier: '供應商乙', weight: 96, cost: 7.2 } }; render(); },
  undo() { S.impact.draft = {}; render(); },
  apply() {
    const { item, draft } = S.impact, ids = E.applyChange(S.project, item, draft), what = { supplier: '供應商', material: '材質', weight: '單件重', cost: '單價' };
    S.impact.draft = {}; update(`${item} 變更：${Object.entries(draft).map(([k, v]) => `${what[k]}改為 ${k === 'material' ? E.find(S.project.materials, 'code', v).name : v}`).join('、')}，更新 ${ids.length} 個方案`); toast(`已更新 ${ids.length} 個方案`);
  },
  // batches and documents
  batch(el) { S.batch = el.dataset.id; render(); document.querySelector('#main > .block:last-child')?.scrollIntoView({ block: 'nearest' }); },
  async addBatch() {
    const v = await ask({ title: '登錄批號', ok: '登錄', body: `<div class="row"><label class="field">批號<input name="no" maxlength="40" required></label><label class="field">出貨日<input type="date" name="date" value="${E.isoDate()}" required></label></div><label class="field">品項<select name="sku">${opts(S.project.skus.map((s) => [s.sku, `${s.sku}　${s.name}`]), S.sku)}</select></label>
      <div class="row"><label class="field">數量<input type="number" name="qty" min="1" step="1" required></label><label class="field wide">客戶<input name="customer" maxlength="80"></label></div>`, check: (x) => (S.project.batches.some((b) => b.no === x.no.trim()) ? { name: 'no', text: `批號 ${x.no.trim()} 已存在` } : '') });
    if (!v) return;
    S.project.batches.push({ no: v.no.trim(), sku: v.sku, date: v.date, qty: Math.round(+v.qty), customer: v.customer.trim() }); S.batch = v.no.trim(); S.find = ''; update(`登錄出貨批號 ${S.batch}`);
  },
  async dropBatch(el) {
    const b = S.project.batches[+el.dataset.i];
    if (await ask({ title: `刪除批號 ${b.no}？`, ok: '刪除', danger: true })) { S.project.batches.splice(+el.dataset.i, 1); S.batch = ''; update(`刪除出貨批號 ${b.no}`); }
  },
  doc(el) { S.doc = el.dataset.id; render(); window.scrollTo(0, 0); },
  // company
  async invite() {
    const v = await ask({ title: '邀請成員', ok: '邀請', body: `<label class="field">公司信箱<input type="email" name="email" required></label><label class="field">角色<select name="role">${opts(Object.entries(ROLES), 'editor')}</select></label><p class="small muted">系統不會寄信。請將 ${esc(location.origin)} 傳給對方，用此信箱建立帳號。</p>`,
      async check(x) { try { await cloud.invite(S.team.id, x.email, x.role); return ''; } catch (e) { return e.message; } } });
    if (v) { toast(`已邀請 ${v.email}`); loadRemote('members'); }
  },
  async cancelInvite(el) { try { await cloud.cancelInvite(S.team.id, el.dataset.id); toast('已取消邀請'); } catch (e) { toast(e.message); } loadRemote('members'); },
  async removeMember(el) {
    const me = el.dataset.id === cloud.user().id;
    if (!await ask({ title: me ? '離開這家公司？' : `移除 ${el.dataset.email}？`, body: '<p>將無法讀取公司資料，操作紀錄會保留。</p>', ok: me ? '離開' : '移除', danger: true })) return;
    try { await cloud.removeMember(S.team.id, el.dataset.id); if (me) { close(); root.innerHTML = ''; history.replaceState(null, '', location.pathname); loadOrgs(false); } else loadRemote('members'); } catch (e) { toast(e.message); }
  },
  async restore(el) {
    if (!await ask({ title: '還原這個版本？', body: '<p>品項、方案與參數會回到當時。核准版本與批號不變。</p>', ok: '還原' })) return;
    try {
      const old = await cloud.revision(S.team.id, +el.dataset.id), now = S.project;
      const p = E.migrate({ ...old, company: now.company, log: now.log, approvals: now.approvals, batches: now.batches, schemes: old.schemes.map((s) => (s.status === 'approved' && !E.same(E.approvalsOf(now, s.sku).at(-1)?.snapshot.scheme, s) ? { ...s, status: 'needs_review' } : s)) });
      openProject(p); commit('還原到較早的版本'); await flush(); render(true); toast('已還原');
    } catch (e) { toast(e.message ?? '這個版本無法還原'); }
  },
  async deleteOrg() {
    const v = await ask({ title: '刪除公司', ok: '永久刪除', danger: true, body: `<p>輸入「${esc(S.team.name)}」確認永久刪除。</p><label class="field">公司名稱<input name="name" required></label>`,
      async check(x) { try { await cloud.deleteOrg(S.team.id, x.name); return ''; } catch (e) { return e.message; } } });
    if (v) { close(); root.innerHTML = ''; history.replaceState(null, '', location.pathname); loadOrgs(false); }
  },
};

const again = (name, v) => { render(); root.querySelector(`input[name=${name}][value="${v}"]`)?.focus({ preventScroll: true }); };
const set = {
  startOrder(v) { G.order = v === 'mine' ? v : +v; G.box = v === 'mine' ? '' : FIXED_CARTON; again('startOrder', v); }, startBox(v) { G.box = v; again('startBox', v); },
  mineQty(v) { G.mine.qty = Math.max(1, amount(v)); G.box = ''; render(); },
  sku(v) { S.sku = v; S.view = ''; render(); }, view(v) { S.view = v; render(); }, bom(v) { S.bom = v; render(); }, doc(v) { S.doc = v; render(); }, status(v) { S.status = v; S.shown = 50; render(); },
  plan(v) {
    if (!canEdit()) { render(); return toast('你的角色無法修改'); }
    const sku = E.skuOf(S.project, S.sku);
    if (v === 'lot' && !sku.lot) sku.lot = E.evaluate(S.project, E.baseline(S.project, S.sku)).perContainer;
    S.project.freight.plan = v; update(v === 'lot' ? '海運費改依現在的批量計算' : '海運費改依每批裝滿計算');
  },
  rate(v) { if (!canEdit()) { render(); return toast('你的角色無法修改'); } S.project.freight.container = +v; update(`每 40 呎櫃海運費改為 ${n0(+v)} 元`); },
  order(v) { if (v === 'custom') S.orderName = v; else pickOrder(v); render(); },
  addLineItem(v) { if (v) { S.lines = { ...S.lines, [v]: 1 }; S.orderName = 'custom'; } render(); },
  fixed(v) { S.fixed = v; render(); }, item(v) { S.impact = { item: v, draft: {} }; render(); }, customer(v) { S.customer = v; },
  dropTest(_, el) { const s = scheme(S.view); if (el.checked) s.dropTest = true; else E.retest(S.project, s); update(`${s.name}${el.checked ? '登錄通過' : '取消'}落摔測試`); },
};

const forms = {
  async signin(v) {
    if (v.email.trim().toLowerCase() === DEMO) {
      if (v.password !== DEMO) throw new cloud.CloudError('demo');
      const kept = lastWork();
      G.busy = false; G.demo = true;
      openLocal(kept ?? scenario());
      pickFirstOrder(); go('schemes'); return;
    }
    if (!G.ready) throw new cloud.CloudError('off');
    await cloud.signIn(v.email.trim(), v.password); G.busy = false; await loadOrgs();
  },
  async signup(v) { if (await cloud.signUp(v.email.trim(), v.password)) { G.busy = false; return loadOrgs(); } G.auth = 'signin'; G.info = '驗證信已寄出，點選連結後即可登入。'; },
  async recover(v) { await cloud.recover(v.email.trim()); G.auth = 'signin'; G.info = '若帳號存在，將收到重設信。'; },
  async password(v) { await cloud.setPassword(v.password); G.auth = 'signin'; G.busy = false; await loadOrgs(); toast('密碼已更新'); },
  async createOrg(v) {
    const data = v.seed === 'demo' ? scenario() : blank(), what = `${v.name.trim()} ${v.seed}`; delete data.log;
    if (G.create?.what !== what) G.create = { what, key: crypto.randomUUID() };      // pressing the button again after a lost answer is the same request
    const id = await cloud.createOrg(v.name.trim(), { ...data, company: v.name.trim() }, G.create.key); G.create = null; G.busy = false; await enter({ id, name: v.name.trim(), role: 'admin' });
  },
};

// ------------------------------------------------------------------ events
/** Read a control as the type of the value it replaces; null when the entry is not acceptable. */
function read(el, old, above) {
  if (el.type === 'checkbox') return el.checked;
  if (typeof old !== 'number') return el.value.trim();
  const v = el.value.trim() === '' ? NaN : Number(el.value);
  if (!(above ? positive(v) : Number.isFinite(v) && v >= 0)) { toast(above ? '請輸入大於 0 的數字' : '請輸入 0 以上的數字'); return null; }
  return v;
}
function assign(obj, path, el, above) {
  const keys = path.split('.'), last = keys.pop(), owner = keys.reduce((o, k) => o[k], obj), v = read(el, owner[last], above);
  if (v === null || v === owner[last]) return false;
  owner[last] = v;
  return true;
}
const change = {
  qty(el, code) { S.lines = { ...S.lines, [code]: Math.max(0, Math.min(200, Math.round(+el.value) || 0)) }; S.orderName = 'custom'; render(); },
  bom(el, path) {
    const s = scheme(S.bom), spec = () => JSON.stringify([s.box, s.carton, s.components.map((c) => [c.item, c.material, c.layer, c.weight, c.qty])]), before = spec();
    if (!assign(path.startsWith('c.') ? { c: s.components } : s, path, el, path.startsWith('box.'))) return render();
    s.units = Math.round(s.units);
    if (path !== 'name' || s.status === 'approved') review(s, before !== spec());
    update(`修改 ${s.name}（${s.id}）的包裝 BOM`);
  },
  cfg(el, path) { if (assign(S.project, path, el, /freight|size/.test(path))) update('修改參數與費率'); else render(); },
  rule(el, key) {
    const r = S.project.rules;
    if (key === 'version') r.version = el.value.trim() || r.version;
    else if (key === 'maxGross') { const v = +el.value; if (!(v > 0 && v <= 1000)) { toast('請輸入 1 到 1,000 公斤'); return render(); } r.maxGross = v; }
    else { const v = +el.value; if (!(v > 0 && v <= 100)) { toast('請輸入 1 到 100 之間的百分比'); return render(); } r[key] = v / 100; }
    update(`修改檢核門檻，規則版本 ${r.version}`);
  },
  impact(el, key) { const v = read(el, key === 'weight' || key === 'cost' ? 0 : ''); if (v !== null) S.impact.draft = { ...S.impact.draft, [key]: v }; render(); },
  doc(el, key) {
    const s = scheme(S.doc), field = el.dataset.field, v = el.value.trim();
    if (key.startsWith('item:') && field === 'no') {
      const c = E.find(s.components, 'item', key.slice(5));
      c.report = v; review(s, false);
    } else { const d = ((S.project.docs[s.id] ??= {})[key] ??= { no: '', date: '', expires: '', link: '' }); d[field] = v; }
    update(`更新 ${s.name}（${s.id}）的佐證文件`);
  },
  async role(el, id) { try { await cloud.setRole(S.team.id, id, el.value); toast('已變更角色'); } catch (e) { toast(e.message); } loadRemote('members'); },
  async file(el, kind) {
    const file = el.files[0];
    if (!file) return;
    try {
      if (file.size > 15e6) throw new ImportProblem('檔案須小於 15 MB');
      const bytes = new Uint8Array(await file.arrayBuffer());
      if (kind === 'project') {
        let p; try { p = E.migrate(JSON.parse(new TextDecoder().decode(bytes))); } catch { throw new ImportProblem('請選擇 PackFit 備份檔（.json）'); }
        openLocal(p); commit(`載入備份檔 ${file.name}`);
      } else {
        const parts = readWorkbook(bytes, S.project.materials), r = applyImport(S.project, parts, { keep: !!S.team, mayApprove: canApprove(), by: S.team ? cloud.user().email : '試用者' });
        if (!await ask({ title: '匯入資料？', ok: '匯入', body: `<p>檔案含 ${n0(parts.skus.length)} 個品項、${n0(parts.schemes.length)} 個方案、${n0(parts.batches.length)} 筆批號，將取代目前的 ${n0(S.project.skus.length)} 個品項與 ${n0(S.project.schemes.length)} 個方案。</p>${r.approved ? `<p>${n0(r.approved)} 個方案會建立核准版本。</p>` : ''}${r.waiting ? `<p>${n0(r.waiting)} 個方案須重新核准。</p>` : ''}` })) { el.value = ''; return; }
        const company = S.team ? S.project.company : '匯入的資料';
        openProject({ ...r.project, company }); commit(`匯入 ${file.name}，${parts.skus.length} 個品項、${parts.schemes.length} 個方案`);
      }
      pickFirstOrder(); render(true); toast('已匯入');
    } catch (e) {
      if (!(e instanceof ImportProblem)) console.error(e);
      const text = e instanceof ImportProblem ? e.message : '無法匯入，請使用範本填寫';
      if (kind === 'import') { S.error = text; render(); } else toast(text);
    }
  },
};

document.addEventListener('pointerdown', (e) => { const el = e.target.closest?.('.btn:not(.quiet)'); if (el && !el.disabled && e.button === 0) ripple(el, e.clientX, e.clientY); });
document.addEventListener('pointerdown', (e) => { if (!e.target.closest?.('.side')) menu(false); });
document.addEventListener('keydown', (e) => { const b = root.querySelector('.side.open .menu'); if (e.key === 'Escape' && b && !document.querySelector('dialog[open]')) { menu(false); b.focus(); } });
document.addEventListener('pointercancel', () => document.querySelectorAll('.ripple').forEach((x) => x.remove()));   // the finger was scrolling
document.addEventListener('click', (e) => { const el = e.target.closest('[data-do]'); if (el && !el.disabled) act[el.dataset.do](el); });
document.addEventListener('change', (e) => {
  const el = e.target, d = el.dataset;
  if (d.line) { count(el); el.value = amount(el.value); return; }
  if (d.set) return set[d.set](el.value, el);
  for (const k of ['qty', 'bom', 'cfg', 'rule', 'impact', 'doc', 'role', 'file']) if (d[k] !== undefined) return change[k](el, d[k]);
});
/** Typed quantities on the start page: recount shortly after the last key, tidy the number when the person leaves the field. */
let counting;
const count = (el) => {
  clearTimeout(counting);
  const now = linesOf(G.order), next = now.map(([c, q]) => [c, c === el.dataset.line ? amount(el.value) : q]);
  if (next.every((x, i) => x[1] === now[i][1])) return;
  const same = next.every((x, i) => x[1] === ORDERS[G.order].lines[i][1]);
  if (same) delete G.lines[G.order]; else G.lines[G.order] = next;
  G.box = FIXED_CARTON; startPage(true);
};
const countSoon = (el) => { clearTimeout(counting); counting = setTimeout(() => { if (el.isConnected) count(el); }, 250); };
let typing;
const search = (el) => { clearTimeout(typing); typing = setTimeout(() => { S.find = el.value; S.shown = 50; render(); }, 180); };
document.addEventListener('input', (e) => {
  if (e.target.matches('[data-load]')) { document.getElementById('shown').textContent = e.target.value; mounted.forEach((m) => { m.view.show = +e.target.value; m.draw(); }); }
  if (e.target.matches('[data-line]')) countSoon(e.target);
  if (e.target.matches('[data-find]') && !e.isComposing) search(e.target);          // wait for the input method to finish
});
document.addEventListener('compositionend', (e) => { if (e.target.matches?.('[data-find]')) search(e.target); });
document.addEventListener('submit', async (e) => {
  const form = e.target.closest('[data-form]');
  if (!form) return;
  e.preventDefault();
  if (G.busy) return;
  const v = Object.fromEntries(new FormData(form));
  G.busy = true; G.error = G.info = '';
  form.querySelector('button.btn:not(.quiet)').disabled = true;
  try { await forms[form.dataset.form](v); G.busy = false; if (!S.project) render(); }
  catch (err) { if (!(err instanceof cloud.CloudError)) console.error(err); G.busy = false; G.error = err instanceof cloud.CloudError ? err.message : '未完成，請再試一次'; render(); const mail = root.querySelector('.auth [name=email]'); if (mail && v.email) { mail.value = v.email; const pass = root.querySelector('.auth [name=password]'); if (pass) pass.value = ''; } }
});
document.addEventListener('focusin', (e) => { if ((e.target.matches?.('.auth input') && e.target.value === DEMO) || e.target.matches?.('[data-line]')) e.target.select(); });     // typing replaces the sample value
window.addEventListener('hashchange', () => { S.error = ''; S.find = ''; S.status = ''; S.shown = 50; if (S.project && location.hash.startsWith('#/')) render(true); });

render();
G.ready = await cloud.configure();
if (G.ready) {
  const link = await cloud.finishLink();
  if (link === 'recovery') G.auth = 'password';
  else if (link === 'error') { G.start = 'login'; G.error = '連結已失效，請重新登入或再寄一次'; }
  if (cloud.user()) G.start = 'login';
  if (!S.project && cloud.user() && G.auth !== 'password') await loadOrgs();
  else if (!S.project && G.start !== 'home') {              // the start page does not depend on the settings, so it is left alone; the sign-in page keeps what was typed
    const typed = [...root.querySelectorAll('.auth input')].map((x) => x.value), at = document.activeElement?.name;
    render();
    root.querySelectorAll('.auth input').forEach((x, i) => { if (typed[i] !== undefined) x.value = typed[i]; if (x.name === at) x.focus(); });
  }
}
