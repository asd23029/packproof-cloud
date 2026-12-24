// Start-up, routing and event handling.
import * as E from './engine.js';
import * as cloud from './cloud.js';
import { scenario, linerCase, ORDERS, FIXED_CARTON } from './data.js';
import { mount3d, COLORS } from './draw.js';
import { applyImport, customerSheet, documentIndex, exportWorkbook, ImportProblem, readWorkbook, writeBackCsv } from './erp.js';
import { GROUPS, ROLES, TITLES, colors, page, presets, resetViews, views } from './pages.js';
import { S, canApprove, canEdit, close, commit, flush, isAdmin, listen, localProject, openLocal, openProject, openTeam, reload, settle, unsaved } from './store.js';
import { ask, beam, download, esc, n0, opts, pct, ripple, skeleton, toast, zhTime } from './ui.js';

const root = document.getElementById('app');
const DEMO = 'admin';      // Account and password of the demonstration. Public by design: it opens local scenario data, never the database.
const G = { ready: false, demo: false, start: 'demo', auth: 'signin', orgs: null, opening: '', busy: false, error: '', info: '', remote: null };
const scheme = (id) => E.find(S.project.schemes, 'id', id);
const size = (d) => esc(E.dimLabel(d));

// ------------------------------------------------------------------ start page
function startPage() {
  const p = scenario(), all = E.cartonCandidates(p, E.orderLines(p, ORDERS[0].lines));
  const now = all.find((c) => c.carton.code === FIXED_CARTON), best = all.find((c) => c.fits);
  const side = (c, title, id) => `<figure><figcaption><h2>${title}</h2><p class="muted">${size(c.carton.size)} 公分</p><p class="big">空隙率 ${pct(c.void)}</p></figcaption>
    <canvas id="${id}" tabindex="0" role="img" aria-label="${title}的 3D 裝箱圖，可用方向鍵旋轉"></canvas></figure>`;
  document.title = 'PackFit｜出口包裝減量與 PPWR 合規預評';
  root.innerHTML = `<div class="start"><main class="start-text"><p class="name">PackFit</p>${G.auth === 'password' ? passwordForm() : cloud.user() ? orgPicker() : welcome()}</main>
    <section class="start-view" aria-label="裝箱示範"><p>同一筆訂單，裝進兩種外箱：</p><div class="pair">${side(now, '目前的固定外箱', 's0')}${side(best, '試排後的外箱', 's1')}</div>
      <ul class="legend">${ORDERS[0].lines.map(([c, q]) => `<li><i style="background:${COLORS[p.skus.findIndex((x) => x.sku === c)]}"></i>${esc(E.skuOf(p, c).name)} ${q}</li>`).join('')}</ul>
      <p class="small muted">拖曳圖形可以旋轉。每箱海運費由 ${n0(now.freight)} 元降為 ${n0(best.freight)} 元。</p></section></div>`;
  const col = Object.fromEntries(p.skus.map((s, i) => [s.sku, COLORS[i]]));
  [[now, 's0'], [best, 's1']].forEach(([c, id]) => mount3d(document.getElementById(id), { id, group: 'start', carton: c.carton.size, placements: c.placements, colors: col, full: now.carton.size }));
}
const messages = () => `${G.error ? `<p class="error" role="alert">${esc(G.error)}</p>` : ''}${G.info ? `<p class="notice" role="status">${esc(G.info)}</p>` : ''}`;
const busy = () => (G.busy ? ' disabled' : '');

function welcome() {
  const kept = localProject();
  const choice = (v, title, text) => `<label><input type="radio" name="start" data-set="start" value="${v}"${G.start === v ? ' checked' : ''}><strong>${title}</strong><span>${text}</span></label>`;
  return `<h1>在新品建檔時<br>比較包裝方案</h1><p>依包裝 BOM 彙總材質與重量，試排外箱並檢核 PPWR 要求，再比較各方案的包材費與海運費。</p>
    <fieldset class="choice"><legend class="sr">使用方式</legend>${choice('demo', '立即體驗（情境個案）', '載入 A 公司的三個品項，不需註冊。')}
      ${choice('login', '登入公司帳號', `示範帳號與密碼都是 ${DEMO}。公司成員請用自己的信箱登入。`)}
      ${kept ? choice('saved', '繼續上次的試算', `${esc(kept.company)}，${n0(kept.schemes.length)} 個方案，存在這台電腦。`) : ''}</fieldset>
    ${G.start === 'login' ? authForm() : `<div><button class="btn primary" data-do="begin">開始使用</button></div>${messages()}<p class="small muted">試用時，計算都在你的瀏覽器裡完成，資料不會上傳。</p>`}`;
}
function authForm() {
  const t = { signin: ['登入', '登入'], signup: ['建立帳號', '建立帳號'], recover: ['重設密碼', '寄送重設信'] }[G.auth];
  const other = (m, text) => `<button type="button" class="btn quiet" data-do="auth" data-id="${m}">${text}</button>`;
  return `<form class="stack auth" data-form="${G.auth}"><h2>${t[0]}</h2>${G.auth === 'signin' ? `<label class="field">帳號<input type="text" name="email" inputmode="email" autocapitalize="none" spellcheck="false" autocomplete="username" value="${DEMO}" required></label>`
    : '<label class="field">公司信箱<input type="email" name="email" autocomplete="username" required></label>'}
    ${G.auth === 'recover' ? '' : `<label class="field">密碼${G.auth === 'signup' ? '（至少 10 個字元）' : ''}<input type="password" name="password" autocomplete="${G.auth === 'signup' ? 'new-password' : 'current-password'}" minlength="${G.auth === 'signup' ? 10 : 1}"${G.auth === 'signin' ? ` value="${DEMO}"` : ''} required></label>`}
    ${messages()}<button class="btn primary"${busy()}>${t[1]}</button>${G.auth === 'signin' ? `<p class="small muted">用 ${DEMO} 登入會開啟 A 公司示範資料，資料存在這台電腦，不會上傳。</p>` : ''}${G.auth === 'signin' && !G.ready ? '' : `<p class="row">${G.auth === 'signin' ? `${other('signup', '建立帳號')}${other('recover', '忘記密碼')}` : other('signin', '回到登入')}</p>`}</form>`;
}
const passwordForm = () => `<h1>設定新密碼</h1><form class="stack auth" data-form="password"><label class="field">新密碼（至少 10 個字元）<input type="password" name="password" autocomplete="new-password" minlength="10" required></label>${messages()}<button class="btn primary"${busy()}>儲存新密碼</button></form>`;
function orgPicker() {
  if (G.opening) return `<h1>${esc(G.opening)}</h1>${skeleton('正在載入公司資料')}`;
  const list = G.orgs;
  return `<h1>${list?.length ? '選擇公司' : '建立公司工作區'}</h1><p>目前登入 ${esc(cloud.user().email)}。</p>${messages()}
    ${list === null ? (G.error ? '' : skeleton('正在讀取公司清單', 2)) : list.length ? `<div class="stack">${list.map((o) => `<button class="btn org" data-do="org" data-id="${o.id}"${busy()}><strong>${esc(o.name)}</strong><span>${ROLES[o.role]}</span></button>`).join('')}</div>`
    : '<p>你還沒有加入任何公司。若同事已邀請你，請確認邀請的信箱和登入的信箱相同；第一次使用則由你建立公司，再邀請同事加入。</p>'}
    ${list ? `<form class="stack auth" data-form="createOrg"><h2>${list.length ? '或建立新的公司' : ''}</h2><label class="field">公司名稱<input name="name" maxlength="80" required></label>
      <label class="field">起始資料<select name="seed"><option value="blank">空白，之後用 Excel 匯入</option><option value="demo">A 公司情境資料，先熟悉操作</option></select></label><button class="btn${list.length ? '' : ' primary'}"${busy()}>建立</button></form>` : ''}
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
    if (draft) keepDraft(draft, '上次離線時的修改和同事的更新衝突，沒有自動套用。');
  } catch (e) { close(); G.busy = false; G.opening = ''; G.error = e.message; render(); }
}

// ------------------------------------------------------------------ rendering
const current = () => { const k = location.hash.replace(/^#\//, ''); return page[k] ? k : 'dashboard'; };
const go = (k) => { if (current() === k && location.hash) render(true); else location.hash = `#/${k}`; };
const STATE = { saved: '已儲存', dirty: '儲存中', saving: '儲存中', offline: '離線，恢復連線後會自動儲存', expired: '登入已過期，修改尚未儲存', conflict: '需要處理衝突' };
function showStatus() {
  const el = root.querySelector('#status');
  if (!el) return;
  el.textContent = S.team ? STATE[S.team.state] + (S.team.state === 'saved' && S.team.at ? `（${zhTime(S.team.at).split(' ').at(-1)}）` : '') : G.demo ? `${DEMO} 已登入示範資料，資料存在這台電腦` : '試用中，資料存在這台電腦';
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
    root.innerHTML = `<a class="skip" href="#main">跳到內容</a><div class="frame"><header class="side"><div class="name">PackFit<small id="company"></small></div><nav aria-label="功能">${GROUPS.map(([g, list]) => `${g ? `<p>${g}</p>` : ''}${list.filter(([k]) => k !== 'members' || G.ready).map(([k, t]) => `<a href="#/${k}">${t}</a>`).join('')}`).join('')}</nav>
      <div class="tools"><p id="status" role="status"></p><p id="who"></p><button class="btn quiet" data-do="saveFile">下載備份檔</button><label class="btn quiet" id="load">載入備份檔<input class="sr" type="file" accept=".json" data-file="project"></label><button class="btn quiet" data-do="reset" id="reset">還原情境資料</button><button class="btn quiet" data-do="leave" id="leave"></button></div></header><main id="main" tabindex="-1"></main></div>`;
  }
  const q = (s) => root.querySelector(s);
  q('#company').textContent = S.project.company;
  q('#who').textContent = S.team ? `${cloud.user()?.email ?? ''}，${ROLES[S.team.role]}` : '';
  q('#load').hidden = q('#reset').hidden = !!S.team;
  q('#leave').textContent = S.team ? '切換公司或登出' : '離開';
  root.querySelectorAll('nav a').forEach((a) => {
    if (a.hash !== `#/${now}`) return a.removeAttribute('aria-current');
    a.setAttribute('aria-current', 'page');
    const bar = a.parentElement;
    if (bar.scrollWidth > bar.clientWidth) bar.scrollLeft = a.offsetLeft - 40;
  });
  showStatus();
  const main = q('#main');
  main.innerHTML = html;
  document.title = `${TITLES[now]}｜PackFit`;
  mounted = views.map((v) => mount3d(document.getElementById(v.id), v));
  main.querySelectorAll('.scroll').forEach((x) => { if (x.scrollWidth > x.clientWidth) { x.tabIndex = 0; x.setAttribute('role', 'region'); x.setAttribute('aria-label', '可左右捲動的表格'); } });
  const verdict = main.querySelector('.verdict'), text = verdict?.textContent;
  if (verdict && told.sku === S.sku && told.text !== text) beam(verdict);
  if (now === 'schemes') told = { sku: S.sku, text };
  const again = key ? main.querySelector(`[data-key="${CSS.escape(key)}"]`) : radio ? main.querySelector(`input[name="${radio}"]:checked`) : null;
  if (again) { again.focus({ preventScroll: true }); if (caret !== null) again.setSelectionRange(caret, caret); }
  else if (top) { main.focus({ preventScroll: true }); window.scrollTo(0, 0); }
  if (top && (now === 'history' || now === 'members') && S.team) loadRemote(now);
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
  return ask({ title: '有修改沒有儲存', cancel: '不用保留', ok: '下載我的修改', body: `<p>${esc(text)}</p><p>下載後可以在試用模式載入備份檔，對照內容再重新輸入。</p>` })
    .then((ok) => { if (ok) download(JSON.stringify({ ...data, log: [] }, null, 1), `packfit_未儲存的修改_${E.isoDate()}.json`, 'application/json'); });
}
listen({
  status: showStatus,
  reloaded(by) { if (!S.project) return; render(); if (by) toast(`已載入 ${by} 的更新`); },
  async conflict(by, mine) {
    await reload().catch((e) => toast(e.message));
    await keepDraft(mine, `${by || '其他成員'} 在你編輯時更新了資料。為了避免覆蓋，系統已載入最新內容，你最後的修改沒有套用。`);
  },
  async rejected(e, mine) {
    if (e.code === 'expired') { toast(e.message); return signInAgain(); }
    await reload().catch(() => {});
    toast(e.message);
    if (mine && e.code !== 'approve_forbidden') await keepDraft(mine, `${e.message} 系統已載入最新內容。`);
  },
});
let asking = false;
async function signInAgain() {
  if (asking) return;
  asking = true;
  const email = cloud.user()?.email ?? '';
  const ok = await ask({ title: '請重新登入', ok: '登入', body: `<p>登入時間已過，你的修改還留在這台電腦，登入後會繼續儲存。</p><label class="field">公司信箱<input type="email" name="email" value="${esc(email)}" autocomplete="username" required></label><label class="field">密碼<input type="password" name="password" autocomplete="current-password" required autofocus></label>`,
    async check(v) { try { await cloud.signIn(v.email.trim(), v.password); return ''; } catch (e) { return e.message; } } });
  asking = false;
  if (ok) { S.team.state = 'saved'; if (unsaved()) flush(); else render(true); }
}

// ------------------------------------------------------------------ project actions
function review(s, tested = true) {
  if (tested) E.retest(S.project, s);
  if (s.status === 'approved') { s.status = 'needs_review'; toast('方案已改為「待重新確認」'); }
}
const pickOrder = (name) => { S.orderName = name; S.lines = Object.fromEntries(ORDERS.find((o) => o.name === name).lines); };
function pickFirstOrder() {
  const pre = presets()[0], first = S.project.skus.find((s) => E.baseline(S.project, s.sku));
  S.fixed = E.find(S.project.cartons, 'code', FIXED_CARTON)?.code ?? S.project.cartons[0]?.code ?? '';
  if (pre) pickOrder(pre.name); else { S.orderName = 'custom'; S.lines = first ? { [first.sku]: 1 } : {}; }
}
const freeId = (sku) => { let i = 0; while (scheme(`${sku}-S${i}`) || S.project.approvals.some((a) => a.scheme === `${sku}-S${i}`)) i++; return `${sku}-S${i}`; };
const freeCode = (list, prefix) => { let i = 1; while (E.find(list, 'code', `${prefix}${i}`)) i++; return `${prefix}${i}`; };
const positive = (v) => Number.isFinite(+v) && +v > 0;
const dimsField = (name, title, value = {}) => `<fieldset class="row"><legend>${title}（公分）</legend>${[['l', '長'], ['w', '寬'], ['h', '高']].map(([k, t]) => `<label class="field">${t}<input type="number" name="${name}_${k}" min="0.1" step="any" value="${value[k] ?? ''}" required></label>`).join('')}</fieldset>`;
const dims = (v, name) => ({ l: +v[`${name}_l`], w: +v[`${name}_w`], h: +v[`${name}_h`] });
const newScheme = (sku, name, box, carton) => ({ id: freeId(sku), sku, name, box, carton, units: 0, status: 'draft', dropTest: false,
  components: [{ item: `PK-BX-${sku}`, name: '彩盒', material: S.project.materials[0].code, layer: 'sales', weight: 0, qty: 1, cost: 0, version: 'v1', supplier: '', report: '' }] });
const cartonField = () => `<label class="field">外箱<select name="carton"><option value="">依混裝訂單選箱</option>${opts(S.project.cartons.map((c) => [c.code, `${c.name} ${E.dimLabel(c.size)}`]))}</select></label>`;
const report = (p, id, about) => customerSheet(p, E.find(p.schemes, 'id', id), about);
const versionLines = (a, b) => [['核准版本', `V${a.version}`], ['生效日', a.effective], ...(b ? [['出貨批號', b.no], ['出貨日', b.date], ['數量', b.qty]] : [])];

const act = {
  // start
  begin() {
    G.demo = false;
    if (G.start === 'saved') openLocal(localProject() ?? scenario()); else openLocal(scenario());
    pickFirstOrder(); go('schemes');
  },
  auth(el) { G.auth = el.dataset.id; G.error = G.info = ''; render(); root.querySelector('.auth input')?.focus(); },
  org(el) { enter(G.orgs.find((o) => o.id === el.dataset.id)); },
  async signOut() { await cloud.signOut(); G.orgs = null; G.error = G.info = ''; G.auth = 'signin'; render(); },
  async leave() {
    if (S.team) { await flush(); if (unsaved() && !await ask({ title: '還有修改沒有儲存', body: '<p>目前連不上伺服器。離開後，修改會留在這台電腦，下次開啟這家公司時再繼續儲存。</p>', ok: '離開' })) return; }
    const team = !!S.team || !!cloud.user(), login = team || G.demo;
    G.demo = false;
    close(); history.replaceState(null, '', location.pathname); root.innerHTML = ''; G.start = login ? 'login' : 'saved';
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
  async reset() { if (await ask({ title: '還原情境資料？', body: '<p>目前的修改會被 A 公司的情境資料取代。</p>', ok: '還原', danger: true })) { openLocal(scenario()); pickFirstOrder(); render(true); toast('已還原情境資料'); } },
  async linerCase() { if (await ask({ title: '載入換料案例？', body: '<p>目前的試用資料會換成方案 C 量產後，內襯由供應商甲改向乙訂購的案例，並附上 B01 到 B05 五個批號。</p>', ok: '載入' })) { openLocal(linerCase()); S.batch = 'B02'; pickFirstOrder(); render(); } },
  more() { S.shown += 50; render(); },
  // schemes
  view(el) { S.view = el.dataset.id; S.sku = scheme(S.view).sku; if (current() === 'schemes') render(); },
  editBom() { S.bom = S.view; go('bom'); },
  async addSku() {
    const v = await ask({ title: '新增品項', ok: '新增', body: `<div class="row"><label class="field">料號<input name="sku" maxlength="40" required></label><label class="field wide">品名<input name="name" maxlength="80" required></label></div>${dimsField('size', '產品尺寸')}
      <div class="row"><label class="field">產品重（公克）<input type="number" name="weight" min="0" step="any" value="0" required></label><label class="field">每年輸歐（台）<input type="number" name="annual" min="0" step="1" value="0" required></label></div>${dimsField('box', '彩盒外尺寸')}${cartonField()}
      <label class="check"><input type="checkbox" name="upright">裝箱時須直立</label><label class="check"><input type="checkbox" name="topClear">上方不可壓其他商品</label><label class="check"><input type="checkbox" name="food">包裝會接觸食品</label>`,
      check(x) {
        if (E.skuOf(S.project, x.sku.trim())) return `料號 ${x.sku.trim()} 已經存在。`;
        const a = [x.size_l, x.size_w, x.size_h].map(Number).sort((m, n) => m - n), b = [x.box_l, x.box_w, x.box_h].map(Number).sort((m, n) => m - n);
        return a.some((m, i) => m > b[i]) ? '彩盒尺寸小於產品尺寸，請確認。' : '';
      } });
    if (!v) return;
    const sku = v.sku.trim();
    S.project.skus.push({ sku, name: v.name.trim(), size: dims(v, 'size'), weight: +v.weight, annual: Math.round(+v.annual), channel: '', food: v.food, upright: v.upright, topClear: v.topClear });
    const s = newScheme(sku, '現行方案', dims(v, 'box'), v.carton);
    S.project.schemes.push(s); S.sku = sku; S.view = S.bom = S.doc = s.id;
    commit(`新增品項 ${sku} ${v.name.trim()}`); go('bom'); toast('已新增品項，接著填寫包材明細');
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
    update(`為 ${s.name} 設計外箱 ${E.dimLabel(box)}，每箱 ${units} 件`); toast(`外箱改為 ${E.dimLabel(box)} 公分，重量與單價為估計值`);
  },
  duplicate() {
    const from = scheme(S.view), s = structuredClone(from);
    Object.assign(s, { name: `${s.name}（複製）`, id: freeId(s.sku), status: 'draft', dropTest: false });
    S.project.schemes.push(s); S.view = s.id; update(`複製 ${from.name} 為 ${s.id}`); toast(`已建立草稿 ${s.id}`);
  },
  async remove() {
    const s = scheme(S.view);
    if (!await ask({ title: `刪除草稿「${s.name}」？`, ok: '刪除', danger: true })) return;
    S.project.schemes = S.project.schemes.filter((x) => x !== s); delete S.project.docs[s.id]; S.view = ''; update(`刪除草稿 ${s.name}（${s.id}）`);
  },
  async approve() {
    const s = scheme(S.view), sku = E.skuOf(S.project, s.sku), from = E.earliest(S.project, s.sku), gaps = E.documents(S.project, s).filter((d) => d.state !== 'ok');
    const v = await ask({ title: `核准 ${sku.name} 的${s.name}`, ok: '核准', body: `<p>核准後會保留為 V${1 + S.project.approvals.filter((a) => a.scheme === s.id).length}，內容不能再更改。${from === '2000-01-01' ? '這是這個品項的第一個核准版本，生效日可以填過去的日期。' : ''}</p>
      ${gaps.length ? `<p class="notice">還有 ${gaps.length} 份佐證文件缺件或過期：${esc([...new Set(gaps.map((d) => d.title))].join('、'))}。</p>` : ''}
      <label class="field">生效日<input type="date" name="effective" value="${E.isoDate()}" min="${from}" required></label><label class="field">核准說明<input name="note" maxlength="200" placeholder="例如：通過落摔測試，配合彩盒庫存用完換版"></label>` });
    if (!v) return;
    const a = E.approve(S.project, s.id, { effective: v.effective, note: v.note.trim(), by: cloud.user()?.email && S.team ? cloud.user().email : '試用者' });
    commit(`核准 ${sku.name} ${s.name} V${a.version}，${v.effective} 生效`); render();
    if (S.team) { await flush(); if (S.team?.state === 'saved') toast(`已核准 V${a.version}`); render(); } else toast(`已核准 V${a.version}，可下載 ERP 寫回檔`);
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
    if (used) return toast(`${used.name}正在使用這個外箱，請先改選其他外箱`);
    S.project.cartons.splice(+el.dataset.i, 1); update(`刪除外箱 ${c.name}`);
  },
  addMaterial() { const code = freeCode(S.project.materials, 'M'); S.project.materials.push({ code, name: '新材質', family: 'other', recyclable: false, epr: 0 }); update(`新增材質 ${code}`); },
  dropMaterial(el) {
    const m = S.project.materials[+el.dataset.i], used = S.project.schemes.find((s) => s.components.some((c) => c.material === m.code)) ?? S.project.cartons.find((c) => c.material === m.code);
    if (used || S.project.materials.length === 1) return toast(used ? `${used.name}正在使用這種材質` : '至少保留一種材質');
    S.project.materials.splice(+el.dataset.i, 1); update(`刪除材質 ${m.name}`);
  },
  async dropSku(el) {
    const s = S.project.skus[+el.dataset.i];
    if (S.project.approvals.some((a) => a.sku === s.sku) || S.project.batches.some((b) => b.sku === s.sku)) return toast('這個品項已有核准版本或出貨批號，需保留供日後查詢');
    if (!await ask({ title: `刪除 ${s.sku} ${s.name}？`, body: '<p>這個品項的草稿方案會一併刪除。</p>', ok: '刪除', danger: true })) return;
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
    const v = await ask({ title: '登錄出貨批號', ok: '登錄', body: `<div class="row"><label class="field">批號<input name="no" maxlength="40" required></label><label class="field">出貨日<input type="date" name="date" value="${E.isoDate()}" required></label></div><label class="field">品項<select name="sku">${opts(S.project.skus.map((s) => [s.sku, `${s.sku}　${s.name}`]), S.sku)}</select></label>
      <div class="row"><label class="field">數量<input type="number" name="qty" min="1" step="1" required></label><label class="field wide">客戶<input name="customer" maxlength="80"></label></div>`, check: (x) => (S.project.batches.some((b) => b.no === x.no.trim()) ? `批號 ${x.no.trim()} 已經登錄。` : '') });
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
    const v = await ask({ title: '邀請成員', ok: '邀請', body: `<label class="field">公司信箱<input type="email" name="email" required></label><label class="field">角色<select name="role">${opts(Object.entries(ROLES), 'editor')}</select></label><p class="small muted">系統不會寄信。請把網址 ${esc(location.origin)} 傳給對方，用這個信箱建立帳號即可加入。</p>`,
      async check(x) { try { await cloud.invite(S.team.id, x.email, x.role); return ''; } catch (e) { return e.message; } } });
    if (v) { toast(`已邀請 ${v.email}`); loadRemote('members'); }
  },
  async cancelInvite(el) { try { await cloud.cancelInvite(S.team.id, el.dataset.id); toast('已取消邀請'); } catch (e) { toast(e.message); } loadRemote('members'); },
  async removeMember(el) {
    const me = el.dataset.id === cloud.user().id;
    if (!await ask({ title: me ? '離開這家公司？' : `移除 ${el.dataset.email}？`, body: '<p>之後無法再讀取公司資料，過去的操作紀錄會保留。</p>', ok: me ? '離開' : '移除', danger: true })) return;
    try { await cloud.removeMember(S.team.id, el.dataset.id); if (me) { close(); root.innerHTML = ''; history.replaceState(null, '', location.pathname); loadOrgs(false); } else loadRemote('members'); } catch (e) { toast(e.message); }
  },
  async restore(el) {
    if (!await ask({ title: '還原到這個版本？', body: '<p>品項、方案與參數會回到當時的內容，核准版本與出貨批號維持現況。目前的內容也會留在歷史版本。</p>', ok: '還原' })) return;
    try {
      const old = await cloud.revision(S.team.id, +el.dataset.id), now = S.project;
      const p = E.migrate({ ...old, company: now.company, log: now.log, approvals: now.approvals, batches: now.batches, schemes: old.schemes.map((s) => (s.status === 'approved' && !E.same(E.approvalsOf(now, s.sku).at(-1)?.snapshot.scheme, s) ? { ...s, status: 'needs_review' } : s)) });
      openProject(p); commit('還原到較早的版本'); await flush(); render(true); toast('已還原');
    } catch (e) { toast(e.message ?? '這個版本無法還原'); }
  },
  async deleteOrg() {
    const v = await ask({ title: '刪除公司工作區', ok: '永久刪除', danger: true, body: `<p>所有資料會永久刪除。請輸入公司名稱「${esc(S.team.name)}」確認。</p><label class="field">公司名稱<input name="name" required></label>`,
      async check(x) { try { await cloud.deleteOrg(S.team.id, x.name); return ''; } catch (e) { return e.message; } } });
    if (v) { close(); root.innerHTML = ''; history.replaceState(null, '', location.pathname); loadOrgs(false); }
  },
};

const set = {
  start(v) { G.start = v; G.error = G.info = ''; render(); root.querySelector(`input[name=start][value="${v}"]`)?.focus(); },
  sku(v) { S.sku = v; S.view = ''; render(); }, view(v) { S.view = v; render(); }, bom(v) { S.bom = v; render(); }, doc(v) { S.doc = v; render(); }, status(v) { S.status = v; S.shown = 50; render(); },
  rate(v) { if (!canEdit()) { render(); return toast('你的角色不能修改運費'); } S.project.freight.container = +v; update(`每 40 呎櫃海運費改為 ${n0(+v)} 元`); },
  order(v) { if (v === 'custom') S.orderName = v; else pickOrder(v); render(); },
  addLineItem(v) { if (v) { S.lines = { ...S.lines, [v]: 1 }; S.orderName = 'custom'; } render(); },
  fixed(v) { S.fixed = v; render(); }, item(v) { S.impact = { item: v, draft: {} }; render(); }, customer(v) { S.customer = v; },
  dropTest(_, el) { const s = scheme(S.view); if (el.checked) s.dropTest = true; else E.retest(S.project, s); update(`${s.name}${el.checked ? '登錄通過' : '取消'}落摔測試`); },
};

const forms = {
  async signin(v) {
    if (v.email.trim().toLowerCase() === DEMO) {
      if (v.password !== DEMO) throw new cloud.CloudError('demo');
      const kept = localProject();
      G.busy = false; G.demo = true;
      openLocal(kept && (kept.sample !== undefined || kept.log?.length) ? kept : scenario());    // an untouched older scenario is replaced by the current one
      pickFirstOrder(); go('schemes'); return;
    }
    if (!G.ready) throw new cloud.CloudError('off');
    await cloud.signIn(v.email.trim(), v.password); G.busy = false; await loadOrgs();
  },
  async signup(v) { if (await cloud.signUp(v.email.trim(), v.password)) { G.busy = false; return loadOrgs(); } G.auth = 'signin'; G.info = '驗證信已寄出，請到信箱點選連結後再登入。'; },
  async recover(v) { await cloud.recover(v.email.trim()); G.auth = 'signin'; G.info = '如果這個信箱有帳號，會收到重設密碼的信。'; },
  async password(v) { await cloud.setPassword(v.password); G.auth = 'signin'; G.busy = false; await loadOrgs(); toast('密碼已更新'); },
  async createOrg(v) { const data = v.seed === 'demo' ? scenario() : blank(); delete data.log; const id = await cloud.createOrg(v.name.trim(), { ...data, company: v.name.trim() }); G.busy = false; await enter({ id, name: v.name.trim(), role: 'admin' }); },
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
      if (file.size > 15e6) throw new ImportProblem('檔案超過 15 MB，請刪除範本以外的內容後再匯入。');
      const bytes = new Uint8Array(await file.arrayBuffer());
      if (kind === 'project') {
        let p; try { p = E.migrate(JSON.parse(new TextDecoder().decode(bytes))); } catch { throw new ImportProblem('這不是 PackFit 備份檔，請選取由「下載備份檔」存下的 .json。'); }
        openLocal(p); commit(`載入備份檔 ${file.name}`);
      } else {
        const parts = readWorkbook(bytes), r = applyImport(S.project, parts, { keep: !!S.team, mayApprove: canApprove(), by: S.team ? cloud.user().email : '試用者' });
        if (!await ask({ title: '匯入這份資料？', ok: '匯入', body: `<p>檔案有 ${n0(parts.skus.length)} 個品項、${n0(parts.schemes.length)} 個方案、${n0(parts.batches.length)} 筆批號，會取代目前的 ${n0(S.project.skus.length)} 個品項與 ${n0(S.project.schemes.length)} 個方案。</p>${r.approved ? `<p>其中 ${n0(r.approved)} 個方案在檔案裡標示已核准，匯入後會建立核准版本。</p>` : ''}${r.waiting ? `<p>${n0(r.waiting)} 個方案的內容和核准版本不同，會列為「待重新確認」。</p>` : ''}` })) { el.value = ''; return; }
        const company = S.team ? S.project.company : '匯入的資料';
        openProject({ ...r.project, company }); commit(`匯入 ${file.name}，${parts.skus.length} 個品項、${parts.schemes.length} 個方案`);
      }
      pickFirstOrder(); render(true); toast('已匯入資料');
    } catch (e) {
      if (!(e instanceof ImportProblem)) console.error(e);
      const text = e instanceof ImportProblem ? e.message : '匯入時發生問題，請確認檔案是用範本填寫的。';
      if (kind === 'import') { S.error = text; render(); } else toast(text);
    }
  },
};

document.addEventListener('pointerdown', (e) => { const el = e.target.closest?.('.btn:not(.quiet)'); if (el && !el.disabled && e.button === 0) ripple(el, e.clientX, e.clientY); });
document.addEventListener('pointercancel', () => document.querySelectorAll('.ripple').forEach((x) => x.remove()));   // the finger was scrolling
document.addEventListener('click', (e) => { const el = e.target.closest('[data-do]'); if (el && !el.disabled) act[el.dataset.do](el); });
document.addEventListener('change', (e) => {
  const el = e.target, d = el.dataset;
  if (d.set) return set[d.set](el.value, el);
  for (const k of ['qty', 'bom', 'cfg', 'rule', 'impact', 'doc', 'role', 'file']) if (d[k] !== undefined) return change[k](el, d[k]);
});
let typing;
const search = (el) => { clearTimeout(typing); typing = setTimeout(() => { S.find = el.value; S.shown = 50; render(); }, 180); };
document.addEventListener('input', (e) => {
  if (e.target.matches('[data-load]')) { document.getElementById('shown').textContent = e.target.value; mounted.forEach((m) => { m.view.show = +e.target.value; m.draw(); }); }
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
  catch (err) { if (!(err instanceof cloud.CloudError)) console.error(err); G.busy = false; G.error = err instanceof cloud.CloudError ? err.message : '沒有完成，請再試一次。'; render(); const mail = root.querySelector('.auth [name=email]'); if (mail && v.email) { mail.value = v.email; const pass = root.querySelector('.auth [name=password]'); if (pass) pass.value = ''; } }
});
document.addEventListener('focusin', (e) => { if (e.target.matches?.('.auth input') && e.target.value === DEMO) e.target.select(); });     // typing replaces the demonstration account
window.addEventListener('hashchange', () => { S.error = ''; S.find = ''; S.status = ''; S.shown = 50; if (S.project && location.hash.startsWith('#/')) render(true); });

G.start = localProject() ? 'saved' : 'demo';
render();
G.ready = await cloud.configure();
if (G.ready) {
  const link = await cloud.finishLink();
  if (link === 'recovery') G.auth = 'password';
  else if (link === 'error') { G.start = 'login'; G.error = '這個連結已失效，請重新登入或再寄一次。'; }
  if (cloud.user()) G.start = 'login';
  if (!S.project && cloud.user() && G.auth !== 'password') await loadOrgs();
  else if (!S.project) {                                    // keep what was typed while the settings were loading
    const typed = [...root.querySelectorAll('.auth input')].map((x) => x.value), at = document.activeElement?.name;
    render();
    root.querySelectorAll('.auth input').forEach((x, i) => { if (typed[i] !== undefined) x.value = typed[i]; if (x.name === at) x.focus(); });
  }
}
