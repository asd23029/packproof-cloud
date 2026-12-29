// Page templates. Each function returns HTML for the current state; app.js handles the events.
import * as E from './engine.js';
import { FREIGHT_CASES, ORDERS, SOURCES } from './data.js';
import { topView, COLORS } from './draw.js';
import { S, canEdit, canApprove, isAdmin } from './store.js';
import { icon, esc, n0, n1, n2, opts, passTag, pct, seg, signed, skeleton, table, tag, zhDate, zhTime } from './ui.js';
import { user } from './cloud.js';

export const ROLES = { admin: '管理者', manager: '主管', editor: '編輯', viewer: '檢視' };
export const GROUPS = [
  ['', [['dashboard', '總覽']]],
  ['選案', [['schemes', '方案比較'], ['bom', '包裝 BOM'], ['orders', '混裝選箱'], ['impact', '換料影響']]],
  ['出貨', [['batches', '出貨批號查詢'], ['documents', '合規文件']]],
  ['資料', [['erp', '匯入匯出'], ['settings', '參數設定'], ['history', '操作紀錄'], ['members', '成員']]],
];
export const TITLES = Object.fromEntries(GROUPS.flatMap((g) => g[1]));

const size = (d) => esc(E.dimLabel(d));
const edit = () => (canEdit() ? '' : ' disabled');
const head = (title, text = '', side = '') => `<div class="head"><div><h1>${title}</h1>${text ? `<p>${text}</p>` : ''}</div>${side}</div>`;
export const colors = () => Object.fromEntries(S.project.skus.map((s, i) => [s.sku, COLORS[i % COLORS.length]]));
export const presets = () => ORDERS.filter((o) => o.lines.every(([c]) => E.skuOf(S.project, c) && E.baseline(S.project, c)));
const schemeOptions = (list) => list.map((s) => [s.id, `${E.skuOf(S.project, s.sku).name}　${s.name}`]);
const doneTag = (d) => tag(d.state === 'ok' ? 'ok' : d.state === 'expired' ? 'fail' : 'todo', { ok: '已備妥', missing: '缺件', expired: '已過期' }[d.state]);
const cap = () => `${+(E.rulesOf(S.project).maxVoid * 100).toFixed(1)}%`, floor = () => `${+(E.rulesOf(S.project).recyclableScreen * 100).toFixed(1)}%`;
/** What page 3D views need; filled while a page is rendered and mounted afterwards. */
export let views = [];
export const resetViews = () => { views = []; };

const nothing = () => `<div class="block empty"><p>還沒有品項</p>${canEdit() ? '<p class="row center"><button class="btn primary" data-do="addSku">新增品項</button><a class="btn" href="#/erp">匯入 Excel</a></p>' : '<p class="small">由編輯或管理者建立。</p>'}</div>`;

export const page = {};

// ------------------------------------------------------------------ dashboard
page.dashboard = () => {
  const p = S.project, rules = E.rulesOf(p), today = E.isoDate();
  const add = canEdit() ? '<button class="btn primary" data-do="addSku">新增品項</button>' : '';
  if (!p.skus.length) return head('總覽', '', add) + nothing();
  const use = new Set(p.skus.map((s) => E.baseline(p, s.sku)).filter((s) => s && s.status !== 'draft').map((s) => s.id));
  const all = p.schemes.map((s) => E.evaluate(p, s)), inUse = all.filter((e) => use.has(e.scheme.id));
  const gaps = inUse.filter((e) => E.documents(p, e.scheme).some((d) => d.state !== 'ok')).length;
  const q = S.find.trim().toLowerCase();
  const rows = all.filter((e) => (!q || `${e.sku.sku} ${e.sku.name} ${e.scheme.name} ${e.scheme.id}`.toLowerCase().includes(q))
    && (!S.status || e.scheme.status === S.status || (S.status === 'todo' && (!e.pass || e.void > rules.maxVoid))));
  const dates = [...new Set(E.MILESTONES.map((m) => m[0]))];
  return `${head('總覽', '', add)}
  <dl class="kpis"><div><dt>輸歐品項</dt><dd class="big">${n0(p.skus.length)}</dd></div><div><dt>可回收占比未達 ${floor()}</dt><dd class="big">${n0(inUse.filter((e) => !e.pass).length)}</dd></div>
    <div><dt>空隙率超過 ${cap()}</dt><dd class="big">${n0(inUse.filter((e) => e.void > rules.maxVoid).length)}</dd></div><div><dt>文件未齊</dt><dd class="big">${n0(gaps)}</dd></div></dl>
  <p class="small muted under">後三項只計使用中的 ${n0(inUse.length)} 個方案</p>
  <section class="block"><div class="figure-title"><h2>方案</h2><div class="row filter"><label class="field">搜尋<input type="search" data-find data-key="find" value="${esc(S.find)}" placeholder="料號、品名或方案"></label>
    <label class="field">狀態<select data-set="status" data-key="status">${opts([['', '全部'], ...Object.entries(E.STATUS), ['todo', '材質或空隙率未達標']], S.status)}</select></label></div></div>
  ${rows.length ? table(['料號', '品名', '方案', '狀態', ['可回收占比', 'num'], '材質', ['空隙率', 'num'], ['每台合計', 'num']], rows.slice(0, S.shown).map((e) => `<tr><td>${esc(e.sku.sku)}</td><td>${esc(e.sku.name)}</td>
    <td><a href="#/schemes" data-do="view" data-id="${esc(e.scheme.id)}">${esc(e.scheme.name)}</a></td><td>${E.STATUS[e.scheme.status]}</td><td class="num">${pct(e.share)}</td><td>${passTag(e.pass)}</td>
    <td class="num">${e.void === null ? '依訂單' : pct(e.void)}</td><td class="num">${e.units ? `${n1(e.total)} 元` : '依訂單'}</td></tr>`)) : '<p class="empty">沒有符合的方案<button class="btn quiet" data-do="clearFilter">清除條件</button></p>'}
  ${rows.length > S.shown ? `<p class="under"><button class="btn" data-do="more">顯示更多（共 ${n0(rows.length)} 筆）</button></p>` : ''}</section>
  <section class="block"><h2>PPWR 時程</h2><p>部分日期會隨配套法規順延。</p>
    <ol class="time">${dates.map((d) => `<li class="${d <= today ? 'past' : ''}"><h3>${zhDate(d)}${d <= today ? '　已適用' : ''}</h3><ul>${
      E.MILESTONES.filter((m) => m[0] === d).map((m) => `<li>${esc(m[1])}<small>${m[2]}</small></li>`).join('')}</ul></li>`).join('')}</ol></section>`;
};

// ------------------------------------------------------------------ schemes
page.schemes = () => {
  const p = S.project;
  if (!p.skus.length) return head('方案比較') + nothing();
  const sku = E.skuOf(p, S.sku), list = E.schemesFor(p, S.sku), rate = p.freight.container, known = FREIGHT_CASES.some((c) => c.value === rate);
  const rates = seg('rate', [...FREIGHT_CASES.map((c) => [c.value, `${n0(c.value)} 元`, c.label]), ...(known ? [] : [[rate, `${n0(rate)} 元`, '目前']])], rate, '每櫃海運費');
  const top = head('方案比較', '', `<div class="row"><label class="field">品項<select data-set="sku" data-key="sku">${opts(p.skus.map((s) => [s.sku, `${s.sku}　${s.name}`]), S.sku)}</select></label>${canEdit() ? '<button class="btn" data-do="addSku">新增品項</button>' : ''}</div>`);
  if (!list.length) return `${top}<div class="block empty"><p>${esc(sku.name)}還沒有方案</p>${canEdit() ? '<p class="row center"><button class="btn primary" data-do="addScheme">建立方案</button></p>' : ''}</div>`;
  const evs = list.map((s) => E.evaluate(p, s)), best = E.bestScheme(evs), base = E.evaluate(p, E.baseline(p, S.sku));
  if (!list.some((s) => s.id === S.view)) S.view = (best ?? evs[0]).scheme.id;
  const ev = evs.find((e) => e.scheme.id === S.view), s = ev.scheme, color = colors()[S.sku];
  const full = { l: Math.max(...evs.map((e) => e.carton?.size.l ?? 0)), w: Math.max(...evs.map((e) => e.carton?.size.w ?? 0)) };
  const ship = base.units && E.shipping(p, best ?? base);
  const cls = (e) => `${e === best && evs.length > 1 ? 'best' : ''} ${e === ev ? 'on' : ''}`;
  const line = (title, f, c = '') => `<tr class="${c}"><th scope="row">${title}</th>${evs.map((e) => `<td class="${cls(e)}">${f(e)}</td>`).join('')}</tr>`;
  const version = (x) => { const a = E.lastApproval(p, x.id); return x.status === 'approved' && a ? `V${a.version}，${a.effective} 起` : E.STATUS[x.status]; };
  const compare = `<section class="block"><div class="scroll"><table class="compare" style="min-width:${128 + 158 * evs.length}px${evs.length < 3 ? ';width:auto' : ''}"><thead><tr><td></td>${evs.map((e) => `<td class="${cls(e)}">
      <button class="title" data-do="view" data-id="${esc(e.scheme.id)}" aria-pressed="${e === ev}"><span>${esc(e.scheme.name)}</span><small>${version(e.scheme)}${e === best && evs.length > 1 ? '，成本最低' : ''}</small></button>
      ${e.units ? `${topView(e.carton.size, e.placements, full, color)}<span class="size">外箱 ${size(e.carton.size)}</span>` : ''}</td>`).join('')}</tr></thead><tbody>
    ${line('彩盒（公分）', (e) => size(e.scheme.box))}${line('銷售包裝重', (e) => `${n0(e.weight)} 公克`)}${line('可回收占比', (e) => pct(e.share))}${line('材質', (e) => passTag(e.pass))}
    ${line('空隙率', (e) => (e.void === null ? '依訂單' : pct(e.void)))}${line('每櫃台數', (e) => (e.units ? `${n0(e.perContainer)} 台` : '依訂單'))}
    ${line('包材費', (e) => `${n1(e.packaging)} 元`)}${line('海運費', (e) => (e.units ? `${n1(e.freight)} 元` : '依訂單'))}${line('每台合計', (e) => (e.units ? `${n1(e.total)} 元` : '依訂單'), 'sum')}</tbody></table></div>
    ${best && best.scheme.id !== base.scheme.id && base.units && base.total > best.total ? `<div class="verdict"><p>${esc(best.scheme.name)}</p><p><b>${n2(base.total - best.total)}</b> 元　每台省</p><p><b>${n0((base.total - best.total) * sku.annual)}</b> 元　全年省</p>${sku.annual ? `<p><b>${n1(ship.from)} → ${n1(ship.to)}</b> 櫃　每年平均</p>` : ''}</div>` : ''}
    ${ship && sku.annual ? `<div class="row rates"><span>出貨安排</span>${seg('plan', [['full', '每批裝滿一櫃'], ['lot', `維持每批 ${n0(ship.lot)} 台`]], ship.plan, '出貨安排')}</div>` : ''}
    <div class="row rates"><span>每櫃海運費</span>${rates}<button class="btn quiet" data-do="print">列印</button></div></section>`;
  const color3d = { id: 'c0', group: 'scheme', carton: ev.carton?.size, placements: ev.placements, colors: colors(), full: ev.carton?.size };
  if (ev.units) views.push(color3d);
  const left = `<section class="block"><h2>3D 裝箱</h2>${ev.units ? `<canvas id="c0" tabindex="0" role="img" aria-label="${esc(s.name)}的 3D 裝箱圖，可用方向鍵旋轉"></canvas>
      <p class="small muted">每箱 ${ev.units} 台，外箱 ${size(ev.carton.size)} 公分，長寬高各留 2 公分。拖曳可旋轉。</p>`
    : `<p class="empty">${s.carton ? `彩盒放不進外箱${canEdit() ? '。<a href="#/bom" data-do="editBom">改選外箱</a>' : ''}` : '隨混裝訂單出貨。<a href="#/orders">依訂單選箱</a>'}</p>`}
      ${canEdit() ? `<div class="actions"><div class="row"><label class="field narrow">每箱件數<input type="number" min="1" max="200" step="1" id="units" value="${ev.units || 4}"></label>
        <button class="btn" data-do="design">設計外箱</button></div>
        <div class="row"><button class="btn" data-do="editBom">編輯 BOM</button><button class="btn" data-do="duplicate">複製</button>${s.status === 'draft' && list.length > 1 && !E.lastApproval(p, s.id) ? '<button class="btn quiet" data-do="remove">刪除</button>' : ''}</div></div>` : ''}</section>`;
  const word = { ok: '通過', todo: '待確認', fail: '不符', info: '參考' };
  const stop = E.blockers(p, ev), past = p.approvals.filter((a) => a.scheme === s.id).reverse();
  const right = `<section class="block"><h2>歐盟包裝法規（PPWR）初步檢核</h2><p class="muted">${esc(sku.name)}｜${ev.units ? `同款整箱，每箱 ${ev.units} 台` : '依訂單混裝'}</p><ul class="checks">${ev.checks.map((c) => `<li><span class="mark ${c.state}">${icon(c.state)}</span><b>${c.title}<span class="sr">，${word[c.state]}</span></b><span class="small muted">${c.article}</span><p>${esc(c.detail)}</p></li>`).join('')}</ul>
      <div class="actions"><label class="check"><input type="checkbox" data-set="dropTest" data-key="dropTest"${s.dropTest ? ' checked' : ''}${s.status === 'approved' || !canEdit() ? ' disabled' : ''}>已通過落摔測試</label>
      ${s.status === 'approved' ? `<p>已核准，修改後須重新核准。<a href="#/erp">匯出 ERP 寫回檔</a></p>`
    : canApprove() ? `<button class="btn primary" data-do="approve"${stop.length ? ' disabled' : ''}>核准</button>${stop.length ? `<p class="small muted">待完成：${esc(stop.join('；'))}</p>` : ''}` : '<p class="small muted">由主管或管理者核准</p>'}</div></section>`;
  const record = past.length ? `<section class="block"><h2>核准版本</h2>${table(['版本', '生效日', '核准者', '核准時間', '說明', ['每台合計', 'num'], ''], past.map((a) => `<tr><td>V${a.version}</td><td>${a.effective}</td><td>${esc(a.by)}</td><td>${zhTime(a.at)}</td><td class="wrap">${esc(a.note)}</td><td class="num">${a.snapshot.result.units ? `${n1(a.snapshot.result.total)} 元` : '依訂單'}</td><td><button class="btn quiet" data-do="sheetOf" data-i="${p.approvals.indexOf(a)}">下載資料表</button></td></tr>`))}</section>` : '';
  return `${top}${compare}<div class="row pick"><h2>方案明細</h2>${seg('view', evs.map((e) => [e.scheme.id, e.scheme.name]), S.view, '方案明細')}</div>
  <div class="two">${left}${right}</div>${base.units && ev.units ? `<div class="two">${savingsBlock(ev)}${loadingBlock(evs)}</div>${sku.annual ? shippingBlock(evs, ev) : ''}` : ''}${record}`;
};

function savingsBlock(ev) {
  const p = S.project, x = E.savings(p, ev);
  if (ev.scheme.id === x.base.scheme.id) return '<section class="block"><h2>節省來源</h2><p class="muted">選擇其他方案，查看差額來自哪裡</p></section>';
  const f = E.firstYear(p, ev), parts = [['縮小外箱', x.carton], ['縮小彩盒', x.box], ['包材單價', x.price]];
  let run = x.base.total, high = Math.max(x.base.total, ev.total);
  for (const [, v] of parts) { run -= v; high = Math.max(high, run); }
  const y = (v) => (v / (high * 1.16)) * 100;
  const bar = (from, to, cls, text, label) => `<div><div class="plot"><div class="bar ${cls}" style="bottom:${y(Math.min(from, to))}%;height:${Math.max(y(Math.abs(to - from)), 0.6)}%"></div><span class="value" style="bottom:${y(Math.max(from, to))}%">${text}</span></div><span>${label}</span></div>`;
  const cols = [bar(0, x.base.total, '', n1(x.base.total), esc(x.base.scheme.name))];
  let at = x.base.total;
  for (const [name, v] of parts) { cols.push(bar(at, at - v, v > 0.005 ? 'down' : v < -0.005 ? 'up' : '', signed(-v, 2), name)); at -= v; }
  cols.push(bar(0, ev.total, '', n1(ev.total), esc(ev.scheme.name.split(' ').slice(0, 2).join(' '))));
  return `<section class="block"><h2>節省來源</h2><p>每台費用（元）</p><div class="falls">${cols.join('')}</div>
    <table class="spaced"><tbody><tr><td>全年${f.annual < 0 ? '增加' : '節省'}（${n0(ev.sku.annual)} 台）</td><td class="num">${n0(Math.abs(f.annual))} 元</td></tr>
      <tr class="muted"><td>扣除年度訂閱費 ${n0(p.fees.subscription)} 元</td><td class="num">${n0(f.next)} 元</td></tr></tbody></table>
    <p class="small muted under">${E.shipping(p, ev).plan === 'lot' ? `海運費以每批 ${n0(ev.sku.lot)} 台實際用的櫃數計算。` : '海運費以每批裝滿一櫃計算，餘數併入下一批。'}系統費 ${n0(f.fee)} 元${f.breakEven ? `，出貨 ${n0(f.breakEven)} 台回本` : '無法回收'}。</p></section>`;
}
/** Containers a year by plan, and the saving of `ev` split into freight and packaging; better scheduling is kept apart. */
function shippingBlock(evs, ev) {
  const p = S.project, i = p.skus.indexOf(ev.sku), list = evs.filter((e) => e.units), x = E.shipping(p, ev), own = ev.scheme.id === E.baseline(p, ev.sku.sku).id;
  const yuan = (v) => `${v < 0 ? '多付 ' : ''}${n0(Math.abs(v))} 元`, plan = x.plan === 'lot' ? `維持每批 ${n0(x.lot)} 台` : '每批裝滿一櫃';
  const say = own ? `現在每批 ${n0(x.lot)} 台，一年平均 ${n1(x.was)} 櫃。`
    : x.kept - x.full < 0.05 ? `一年平均由 ${n1(x.was)} 櫃變成 ${n1(x.full)} 櫃。`
      : `維持每批 ${n0(x.lot)} 台要 ${n1(x.kept)} 櫃，改成每批 ${n0(ev.perContainer)} 台只要 ${n1(x.full)} 櫃。`;
  return `<div class="two"><section class="block"><h2>全年櫃數</h2><p>${say}</p>${canEdit() ? `<div class="row"><label class="field narrow">現在每批出貨（台）<input type="number" min="1" step="1" data-cfg="skus.${i}.lot" data-key="lot" value="${x.lot}"></label></div>` : ''}
    ${table(['方案', ['維持批量', 'num'], ['每批裝滿', 'num']], list.map((e) => { const y = E.shipping(p, e); return `<tr class="${e === ev ? 'picked' : ''}"><td>${esc(e.scheme.name)}</td><td class="num">${n1(y.kept)} 櫃</td><td class="num">${n1(y.full)} 櫃</td></tr>`; }))}
    <p class="small muted under">一年平均值。每批不足一櫃，仍以整櫃計。</p></section>
  <section class="block"><h2>換包裝省多少</h2>${own ? '<p class="muted">選擇其他方案，查看換包裝省下多少</p>' : `<p>換成${esc(ev.scheme.name)}，${plan}</p>
    <table class="spaced"><tbody><tr><td>海運費，${n1(x.from)} → ${n1(x.to)} 櫃</td><td class="num">${yuan(x.pack)}</td></tr><tr><td>包材費</td><td class="num">${yuan(x.material)}</td></tr><tr class="total"><td>換包裝全年省</td><td class="num">${yuan(x.pack + x.material)}</td></tr></tbody></table>`}
    ${x.schedule > 0.5 ? `<p class="notice">不換包裝，只把每批改成裝滿，就能由 ${n1(x.was)} 櫃降到 ${n1(x.filled)} 櫃，少付 ${n0(x.schedule)} 元。${x.plan === 'full' ? '這筆是排程省下的，沒有算進上面的金額。' : '這是另一個做法，不能和上面的金額相加。'}</p>` : ''}</section></div>`;
}
function loadingBlock(evs) {
  return `<section class="block"><h2>裝載檢驗</h2><div class="scroll"><table class="snug"><thead>
    <tr><th rowspan="2">方案</th><th colspan="2" class="num">可用體積</th><th colspan="2" class="num">整齊堆疊</th><th rowspan="2" class="num">棧板<br>每層</th></tr>
    <tr><th class="num">台／櫃</th><th class="num">元／台</th><th class="num">台／櫃</th><th class="num">元／台</th></tr></thead><tbody>${evs.filter((e) => e.units).map((e) => {
    const x = E.loading(S.project, e);
    return `<tr><td>${esc(e.scheme.name)}</td><td class="num">${n0(e.perContainer)}</td><td class="num">${n1(e.total)}</td><td class="num">${n0(x.stacked)}</td><td class="num">${x.stacked ? n1(x.total) : ''}</td><td class="num">${x.pallet} 台</td></tr>`;
  }).join('')}</tbody></table></div><p class="small muted under">40 呎高櫃，內徑 12.03×2.35×2.69 公尺。棧板 120×80 公分。</p></section>`;
}

// ------------------------------------------------------------------ packaging BOM
page.bom = () => {
  const p = S.project, s = E.find(p.schemes, 'id', S.bom);
  if (!s) return head('包裝 BOM') + nothing();
  const ev = E.evaluate(p, s), mats = p.materials.map((m) => [m.code, m.name]), off = edit();
  const num = (path, v, step, label) => `<input type="number" min="0" step="${step}" data-bom="${path}" data-key="${path}" value="${v}" aria-label="${label}"${off}>`;
  const text = (path, v, label, w) => `<input type="text" style="--w:${w / 15}em" data-bom="${path}" data-key="${path}" value="${esc(v)}" aria-label="${label}"${off}>`;
  const pick = (path, list, v, label) => `<select data-bom="${path}" data-key="${path}" aria-label="${label}"${off}>${opts(list, v)}</select>`;
  return `${head('包裝 BOM', '', `<label class="field wide">方案<select data-set="bom" data-key="bom">${opts(schemeOptions(p.schemes), s.id)}</select></label>`)}
  ${s.status === 'approved' && canEdit() ? `<p class="notice">已核准為 V${E.lastApproval(p, s.id)?.version ?? 1}。修改後須重新核准，原版本會保留。</p>` : ''}
  <section class="block"><div class="row"><label class="field wide">方案名稱<input type="text" data-bom="name" data-key="name" value="${esc(s.name)}"${off}></label>
    <label class="field wide">外箱<select data-bom="carton" data-key="carton"${off}><option value="">依混裝訂單選箱</option>${opts(p.cartons.map((c) => [c.code, `${c.name} ${E.dimLabel(c.size)}`]), s.carton)}</select></label>
    <label class="field">每箱件數（0 為自動）${num('units', s.units, 1, '每箱件數')}</label></div>
    <fieldset class="row dims"><legend>彩盒（公分）</legend>${[['l', '長'], ['w', '寬'], ['h', '高']].map(([k, t]) => `<label class="field">${t}${num(`box.${k}`, s.box[k], 'any', `彩盒${t}`)}</label>`).join('')}${canEdit() ? '<button class="btn" data-do="shootBox">拍照量彩盒</button>' : ''}</fieldset></section>
  <section class="block"><h2>包材明細</h2>${table(['包材料號', '名稱', '材質', '用途', ['單重（公克）', 'num'], ['用量', 'num'], ['單價（元）', 'num'], '版本', '供應商', '材質證明', ''], s.components.map((c, i) => `<tr><td>${text(`c.${i}.item`, c.item, '包材料號', 130)}</td><td>${text(`c.${i}.name`, c.name, '名稱', 108)}</td>
      <td>${pick(`c.${i}.material`, mats, c.material, '材質')}</td><td>${pick(`c.${i}.layer`, Object.entries(E.LAYERS), c.layer, '用途')}</td>
      <td>${num(`c.${i}.weight`, c.weight, 'any', '單件重')}</td><td>${num(`c.${i}.qty`, c.qty, 'any', '用量')}</td><td>${num(`c.${i}.cost`, c.cost, 'any', '單價')}</td>
      <td>${text(`c.${i}.version`, c.version, '版本', 46)}</td><td>${text(`c.${i}.supplier`, c.supplier, '供應商', 84)}</td><td>${text(`c.${i}.report`, c.report, '材質證明編號', 84)}</td>
      <td>${canEdit() ? `<button class="btn quiet" data-do="dropLine" data-i="${i}" aria-label="刪除 ${esc(c.name)}">刪除</button>` : ''}</td></tr>`), 'edit')}
    ${canEdit() ? '<p class="under"><button class="btn" data-do="addLine">新增包材</button></p>' : ''}</section>
  <section class="block"><h2>彙總</h2><div class="two top"><div><p>可回收占比 <strong>${pct(ev.share)}</strong>　${passTag(ev.pass)}</p>
      <div class="share" role="img" aria-label="可回收 ${pct(ev.share)}，門檻 ${floor()}"><div style="width:${ev.share * 100}%"></div><i style="left:${E.rulesOf(p).recyclableScreen * 100}%"></i><span style="left:${E.rulesOf(p).recyclableScreen * 100}%">門檻 ${floor()}</span></div>
      <p class="small muted">綠色可回收，橘色不可回收或待確認</p></div>
    ${table(['用途', ['每台重量', 'num'], ['可回收', 'num']], Object.entries(ev.layers).map(([k, v]) => `<tr><td>${E.LAYERS[k]}</td><td class="num">${n1(v.weight)} 公克</td><td class="num">${v.weight ? pct(v.recyclable / v.weight) : ''}</td></tr>`))}</div>
    <p class="under">每台包材費 <strong>${n1(ev.packaging)} 元</strong>${ev.units ? `，海運費 <strong>${n1(ev.freight)} 元</strong>` : ''}。EPR 另計 ${n2(ev.epr)} 元。</p></section>`;
};

// ------------------------------------------------------------------ mixed orders
page.orders = () => {
  const p = S.project, ready = p.skus.filter((s) => E.baseline(p, s.sku)), pre = presets();
  const intro = '找出裝得下、不超重、費用最低的外箱。';
  if (!ready.length || !p.cartons.length) return head('混裝選箱', intro) + nothing();
  const shown = Object.keys(S.lines).filter((c) => E.skuOf(p, c)), order = shown.map((c) => [c, S.lines[c]]).filter((x) => x[1] > 0), rest = ready.filter((s) => !shown.includes(s.sku));
  const fixed = E.find(p.cartons, 'code', S.fixed) ?? p.cartons[0], col = colors(), rules = E.rulesOf(p);
  const picker = `<section class="block">${pre.length ? seg('order', [...pre.map((o) => [o.name, o.name]), ['custom', '自訂訂單']], S.orderName, '訂單') : ''}
    <div class="row spaced">${shown.map((c) => `<label class="field">${esc(E.skuOf(p, c).name)}<input type="number" min="0" max="200" step="1" data-qty="${esc(c)}" data-key="q.${esc(c)}" value="${S.lines[c]}"></label>`).join('')}
    ${rest.length ? `<label class="field">新增品項<select data-set="addLineItem" data-key="addLineItem"><option value="">選擇品項</option>${opts(rest.map((s) => [s.sku, `${s.sku}　${s.name}`]))}</select></label>` : ''}
    ${canEdit() ? '<button class="btn" data-do="shootItem">拍照新增商品</button>' : ''}
    <label class="field wide">現行外箱規格<select data-set="fixed" data-key="fixed">${opts(p.cartons.map((c) => [c.code, `${c.name} ${E.dimLabel(c.size)}`]), fixed.code)}</select></label></div></section>`;
  if (!order.length) return `${head('混裝選箱', intro)}${picker}<div class="block empty">輸入數量，開始試排</div>`;
  const lines = E.orderLines(p, order), all = E.cartonCandidates(p, lines), best = all.find((c) => c.fits), now = E.tryCarton(p, lines, fixed);
  const total = order.reduce((t, x) => t + x[1], 0);
  const kg = (c) => (c.gross === null ? '未填重量' : `${n1(c.gross)} 公斤`);
  const card = (c, title, id) => `<figure><figcaption class="figure-title"><h2>${title}</h2><span class="muted">${size(c.carton.size)} 公分</span></figcaption>
    ${c.placements ? `<canvas id="${id}" tabindex="0" role="img" aria-label="${title}的 3D 裝箱圖，可用方向鍵旋轉"></canvas><p class="big">空隙率 ${pct(c.void)}</p>
    <dl class="facts"><dt>上限 ${cap()}</dt><dd>${c.void > rules.maxVoid ? tag('fail', '超過') : tag('ok', '符合')}</dd><dt>每箱海運費</dt><dd>${n0(c.freight)} 元</dd><dt>毛重</dt><dd>${c.gross > rules.maxGross ? tag('fail', `${kg(c)}，超過 ${rules.maxGross} 公斤`) : kg(c)}</dd><dt>棧板每層</dt><dd>${c.pallet} 箱</dd></dl>`
    : `<p class="empty">${c.why.text}</p>`}</figure>`;
  const full = Object.fromEntries(['l', 'w', 'h'].map((k) => [k, Math.max(fixed.size[k], best?.carton.size[k] ?? 0)]));
  views.push(...[[now, 'c0'], [best, 'c1']].filter(([c]) => c?.placements).map(([c, id]) => ({ id, group: 'orders', carton: c.carton.size, placements: c.placements, colors: col, full })));
  const rows = pre.map((o) => { const ls = E.orderLines(p, o.lines), b = E.cartonCandidates(p, ls).find((c) => c.fits); return b && E.tryCarton(p, ls, fixed).fits ? { o, b, v: E.voidRatio(E.litres(fixed.size), E.orderContent(ls)) } : null; }).filter(Boolean);
  const mean = (f) => rows.reduce((t, r) => t + f(r), 0) / rows.length;
  return `${head('混裝選箱', intro)}${picker}
  <section class="block"><div class="pair">${card(now, '現行外箱', 'c0')}${best ? card(best, '建議外箱', 'c1') : `<p class="empty">${all.some((c) => c.why?.code === 'weight') ? `一箱超過 ${rules.maxGross} 公斤，至少拆成 ${E.boxesNeeded(p, lines)} 箱。` : '沒有裝得下的外箱。請拆單，或<a href="#/settings">新增外箱</a>。'}</p>`}</div>
    <div class="row spaced"><ul class="legend grow">${order.map(([c]) => `<li><i style="background:${col[c]}"></i>${esc(E.skuOf(p, c).name)}</li>`).join('')}</ul>
    <label class="field grow"><span>裝入 <output id="shown">${total}</output>／${total} 件</span><input type="range" min="0" max="${total}" value="${total}" data-load></label></div></section>
  <section class="block"><h2>候選外箱</h2><p>${best ? `${E.explain(all)}依外箱單價加海運費排序。` : '依外箱單價加海運費排序。'}</p>${table(['外箱', ['尺寸（公分）', 'num'], '結果', ['空隙率', 'num'], ['毛重', 'num'], ['外箱', 'num'], ['海運費', 'num'], ['合計', 'num'], ['棧板每層', 'num']], all.map((c) => `<tr class="${c === best ? 'picked' : ''}"><td>${esc(c.carton.name)}${c === best ? '（建議）' : ''}</td><td class="num">${size(c.carton.size)}</td><td>${c.fits ? '可用' : c.why.text}</td><td class="num">${c.fits ? pct(c.void) : ''}</td><td class="num">${c.fits || c.why.code === 'weight' ? kg(c) : ''}</td><td class="num">${n0(c.cost)} 元</td><td class="num">${n0(c.freight)} 元</td><td class="num">${n0(Math.round(c.cost) + Math.round(c.freight))} 元</td><td class="num">${c.pallet} 箱</td></tr>`))}</section>
  ${rows.length > 1 ? `<section class="block"><h2>情境訂單</h2><p>目標空隙率 ${+(rules.targetVoid * 100).toFixed(1)}% 以下</p>${table(['訂單', '內容', ['現行外箱', 'num'], ['建議外箱', 'num'], ['建議尺寸', 'num'], ['每箱海運費', 'num']],
    [...rows.map(({ o, b, v }) => `<tr><td>${o.name}</td><td class="wrap">${o.lines.map(([c, q]) => `${esc(E.skuOf(p, c).name)} ${q}`).join('、')}</td><td class="num">${pct(v)}</td><td class="num">${pct(b.void)}</td><td class="num">${size(b.carton.size)}</td><td class="num">${n0(now.freight)} → ${n0(b.freight)} 元</td></tr>`),
      `<tr class="total"><td>平均</td><td></td><td class="num">${pct(mean((r) => r.v))}</td><td class="num">${pct(mean((r) => r.b.void))}</td><td></td><td class="num">${n0(now.freight)} → ${n0(mean((r) => r.b.freight))} 元</td></tr>`])}</section>` : ''}`;
};

// ------------------------------------------------------------------ change impact
page.impact = () => {
  const p = S.project, items = new Map(p.schemes.flatMap((s) => s.components.map((c) => [c.item, c])));
  if (!items.size) return head('換料影響') + nothing();
  if (!S.impact || !items.has(S.impact.item)) S.impact = { item: items.has('PK-IN-DF12') ? 'PK-IN-DF12' : [...items.keys()][0], draft: {} };
  const cur = items.get(S.impact.item), next = { ...cur, ...S.impact.draft };
  const change = Object.fromEntries(['supplier', 'material', 'weight', 'cost'].filter((k) => next[k] !== cur[k]).map((k) => [k, next[k]]));
  const hits = E.previewChange(p, cur.item, change), changed = Object.keys(change).length > 0;
  const arrow = (a, b, f) => (f(a) === f(b) ? f(a) : `${f(a)} → <strong>${f(b)}</strong>`);
  return `${head('換料影響', '換料前，先看哪些方案受影響。')}
  <section class="block"><div class="row"><label class="field wide">包材<select data-set="item" data-key="item">${opts([...items].sort((a, b) => a[0].localeCompare(b[0])).map(([k, c]) => [k, `${k}　${c.name}`]), cur.item)}</select></label>
    <label class="field">供應商<input type="text" data-impact="supplier" data-key="i.s" value="${esc(next.supplier)}"></label>
    <label class="field">材質<select data-impact="material" data-key="i.m">${opts(p.materials.map((m) => [m.code, m.name]), next.material)}</select></label>
    <label class="field">單件重（公克）<input type="number" min="0" step="any" data-impact="weight" data-key="i.w" value="${next.weight}"></label>
    <label class="field">單價（元）<input type="number" min="0" step="any" data-impact="cost" data-key="i.c" value="${next.cost}"></label></div>
    <div class="row spaced"><button class="btn primary" data-do="apply"${changed && canEdit() ? '' : ' disabled'}>套用</button>
      ${changed ? '<button class="btn" data-do="undo">復原</button>' : !S.team && items.get('PK-IN-DF12')?.version === 'v1' ? '<button class="btn" data-do="example">帶入範例</button>' : ''}</div></section>
  <section class="block"><h2>${changed ? '受影響的方案' : '使用這項包材的方案'}</h2>${changed ? `<p>套用後，已核准的方案須重新核准。${'supplier' in change || 'material' in change ? '材質證明也須更新。' : ''}</p>` : ''}
  ${table(['品項', '方案', '狀態', ['銷售包裝重（公克）', 'num'], ['可回收占比', 'num'], '材質', [`每台${hits.some((h) => h.before.units) ? '合計' : '包材費'}（元）`, 'num'], ['全年影響', 'num']], hits.map(({ before: a, after: b }) => {
    const money = (b.total - a.total) * a.sku.annual, kg = ((b.weight - a.weight) * a.sku.annual) / 1000;
    return `<tr><td>${esc(a.sku.name)}</td><td>${esc(a.scheme.name)}</td><td>${E.STATUS[a.scheme.status]}</td><td class="num">${arrow(a.weight, b.weight, n0)}</td><td class="num">${arrow(a.share, b.share, pct)}</td><td>${a.pass === b.pass ? passTag(a.pass) : `${passTag(a.pass)} → ${passTag(b.pass)}`}</td><td class="num">${arrow(a.total, b.total, n1)}</td>
      <td class="num">${changed ? `${signed(money, 0)} 元<br>${signed(kg, 0)} 公斤` : ''}</td></tr>`; }))}</section>`;
};

// ------------------------------------------------------------------ shipped batches
page.batches = () => {
  const p = S.project, q = S.find.trim().toLowerCase();
  const tools = `<div class="row">${!S.team ? '<button class="btn" data-do="linerCase">載入換料案例</button>' : ''}${canEdit() && p.skus.length ? '<button class="btn primary" data-do="addBatch">登錄批號</button>' : ''}</div>`;
  const rows = p.batches.map((b, i) => ({ b, i, a: E.versionAt(p, b.sku, b.date) })).filter(({ b }) => !q || `${b.no} ${b.sku} ${b.customer} ${E.skuOf(p, b.sku)?.name ?? ''}`.toLowerCase().includes(q)).sort((x, y) => y.b.date.localeCompare(x.b.date));
  const top = head('出貨批號查詢', '查出每一批出貨時的包裝規格。', tools);
  if (!p.batches.length) return `${top}<div class="block empty">還沒有批號。逐筆登錄，或<a href="#/erp">匯入 Excel</a>。</div>`;
  const hit = rows.find(({ b }) => b.no === S.batch) ?? (rows.length === 1 ? rows[0] : null);
  return `${top}<section class="block"><label class="field search">搜尋<input type="search" data-find data-key="find" value="${esc(S.find)}" placeholder="批號、料號、品名或客戶"></label>
  ${rows.length ? table(['批號', '出貨日', '品項', ['數量', 'num'], '客戶', '包裝版本', ''], rows.slice(0, S.shown).map(({ b, a }) => `<tr class="${hit?.b === b ? 'picked' : ''}"><td>${esc(b.no)}</td><td>${b.date}</td><td>${esc(E.skuOf(p, b.sku)?.name ?? b.sku)}</td><td class="num">${n0(b.qty)}</td><td>${esc(b.customer)}</td>
    <td>${a ? `${esc(a.snapshot.scheme.name)} V${a.version}` : tag('fail', '無核准版本')}</td><td><button class="btn quiet" data-do="batch" data-id="${esc(b.no)}">查看</button></td></tr>`)) : `<p class="empty">${q ? '找不到批號<button class="btn quiet" data-do="clearFilter">清除條件</button>' : '還沒有出貨批號，登錄後可查當時的包裝版本。'}</p>`}
  ${rows.length > S.shown ? `<p class="under"><button class="btn" data-do="more">顯示更多（共 ${n0(rows.length)} 筆）</button></p>` : ''}</section>${hit ? batchDetail(hit) : ''}`;
};
function batchDetail({ b, a, i }) {
  const p = S.project;
  if (!a) return `<section class="block"><h2>批號 ${esc(b.no)}</h2><p>出貨時沒有核准版本。請核准當時的方案，生效日設在 ${b.date} 以前。</p></section>`;
  const q = E.snapshotProject(p, a), s = a.snapshot.scheme, ev = E.evaluate(q, s), docs = E.documents(q, s, E.isoDate());
  return `<section class="block"><div class="figure-title"><h2>批號 ${esc(b.no)}</h2><div class="row"><button class="btn primary" data-do="batchSheet" data-i="${i}">下載資料表</button>${canEdit() ? `<button class="btn quiet" data-do="dropBatch" data-i="${i}">刪除</button>` : ''}</div></div>
    <p>${b.date} 出貨，適用<strong>${esc(s.name)} V${a.version}</strong>（${a.effective} 起）${a.by ? `，由${/^[!-~]/.test(a.by) ? ` ${esc(a.by)} ` : esc(a.by)}核准` : ''}</p>
    <dl class="kpis flat"><div><dt>銷售包裝重</dt><dd class="big">${n0(ev.weight)} 公克</dd></div><div><dt>可回收占比</dt><dd class="big">${pct(ev.share)}</dd></div><div><dt>外箱</dt><dd class="big">${ev.carton ? size(ev.carton.size) : '依訂單'}</dd></div><div><dt>空隙率</dt><dd class="big">${ev.void === null ? '依訂單' : pct(ev.void)}</dd></div></dl>
    <div class="two top spaced">${table(['包材', '材質', ['每台重量', 'num'], '供應商'], s.components.map((c) => `<tr><td>${esc(c.name)} ${esc(c.version)}</td><td>${esc(E.find(q.materials, 'code', c.material).name)}</td><td class="num">${n1(c.weight * c.qty)} 公克</td><td>${esc(c.supplier)}</td></tr>`))}
    ${table(['合規文件', '狀態'], docs.map((d) => { const more = [d.key.startsWith('item:') ? d.scope : '', d.no].filter(Boolean).join('，'); return `<tr><td class="wrap">${d.title}${more ? `<br><small class="muted">${esc(more)}</small>` : ''}</td><td>${doneTag(d)}</td></tr>`; }))}</div></section>`;
}

// ------------------------------------------------------------------ supporting documents
page.documents = () => {
  const p = S.project, s = E.find(p.schemes, 'id', S.doc);
  if (!s) return head('合規文件') + nothing();
  const list = E.documents(p, s), off = edit(), field = (d, k, type = 'text', w = 120) => `<input type="${type}" style="--w:${w / 15}em" data-doc="${esc(d.key)}" data-field="${k}" data-key="d.${esc(d.key)}.${k}" value="${esc(d[k] ?? '')}" aria-label="${d.title}${{ no: '編號', date: '日期', expires: '到期日', link: '連結' }[k]}"${off}>`;
  const open = list.filter((d) => d.state !== 'ok').length;
  const use = p.skus.map((x) => E.baseline(p, x.sku)).filter((x) => x && x.status !== 'draft').map((x) => ({ x, n: E.documents(p, x).filter((d) => d.state !== 'ok').length })).filter((r) => r.n);
  return `${head('合規文件', '登錄編號與存放位置，追蹤缺件與到期。', `<label class="field wide">方案<select data-set="doc" data-key="doc">${opts(schemeOptions(p.schemes), s.id)}</select></label>`)}
  <section class="block"><div class="figure-title"><h2>${open ? `${open} 份待處理` : '已備齊'}</h2><button class="btn" data-do="docIndex">匯出清單</button></div>
  ${table(['文件', '編號', '日期', '到期日', '存放位置', '狀態'], list.map((d) => `<tr><td class="wrap">${d.title}${d.article ? `　<small class="muted">${d.article}</small>` : ''}${d.key.startsWith('item:') ? `<br><small class="muted">${esc(d.scope)}</small>` : ''}</td><td>${field(d, 'no')}</td><td>${field(d, 'date', 'date')}</td><td>${field(d, 'expires', 'date')}</td><td>${field(d, 'link', 'text', 180)}</td><td>${doneTag(d)}</td></tr>`), 'edit')}
  ${s.status === 'approved' ? '<p class="small muted under">補登的文件，從下一個核准版本起適用。</p>' : ''}</section>
  ${use.length ? `<section class="block"><h2>使用中的方案</h2>${table(['品項', '方案', ['待處理', 'num'], ''], use.slice(0, 100).map(({ x, n }) => `<tr><td>${esc(E.skuOf(p, x.sku).name)}</td><td>${esc(x.name)}</td><td class="num">${n} 份</td><td><button class="btn quiet" data-do="doc" data-id="${esc(x.id)}">處理</button></td></tr>`))}</section>` : ''}`;
};

// ------------------------------------------------------------------ data
page.erp = () => {
  const p = S.project, approved = p.schemes.filter((s) => s.status === 'approved'), mixed = E.itemConflicts(approved);
  return `${head('匯入匯出')}<div class="two"><section class="block"><h2>匯入</h2><p>下載範本，填好後匯入。${S.team ? '品項與方案會被取代，核准版本與批號保留。' : '目前的資料會被取代。'}</p>
      <div class="stack"><button class="btn" data-do="template">下載範本</button>${canEdit() ? '<label class="btn primary">選擇檔案<input class="sr" type="file" accept=".xlsx" data-file="import"></label>' : '<p class="small muted">你的角色只能匯出</p>'}${S.error ? `<p class="error" role="alert">${esc(S.error)}</p>` : ''}</div></section>
    <section class="block"><h2>匯出</h2><div class="stack"><button class="btn" data-do="csv"${approved.length ? '' : ' disabled'}>ERP 寫回檔（${n0(approved.length)} 個已核准方案）</button><button class="btn" data-do="all"${p.skus.length ? '' : ' disabled'}>全部資料</button>
      ${mixed.length ? `<p class="notice">${esc(mixed.join('、'))} 在不同方案的規格不同。ERP 一個料號只有一種規格，請先分成不同料號或版本。</p>` : ''}
      ${p.schemes.length ? `<label class="field">客戶資料表<select data-set="customer" data-key="customer">${opts(schemeOptions(p.schemes), S.customer)}</select></label><button class="btn" data-do="customerSheet">下載資料表</button>` : ''}</div></section></div>
  <section class="block"><h2>交換欄位</h2>${table(['ERP 資料', '欄位', '用途', '方向'], [['料號主檔', '料號、品名、產品尺寸、重量', '試排外箱', '匯入'], ['包材主檔', '包材料號、材質、單重、供應商、單價', '計算重量、材質與包材費', '匯入'], ['包裝 BOM', '品號、包材料號與外箱、用量、版次、生效日', '寫回核准版本', '匯出'], ['出貨單', '批號、料號、出貨日、數量', '對應包裝版本', '匯入']].map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`))}</section>
  ${p.sample ? `<section class="block"><h2>Odoo 實測</h2><p>2026 年 12 月 27 日，把 A 公司資料放進 Odoo 19 測試環境，讀出、改用方案 C、核准再寫回。</p>
    ${table(['核對項目', '結果'], [['寫回的 BOM', '新增 1 版，舊版保留'], ['6 項用料的用量、單重、單價', '與 PackFit 相同'], ['每台銷售包裝', '340 公克'], ['每台包材費', '42 元'], ['開 2,948 台製令', '帶出 737 個方案 C 外箱']].map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`))}
    <img class="shot" src="img/odoo.webp" width="1180" height="505" loading="lazy" alt="Odoo 製令畫面，用料為方案 C 的六項包材"></section>` : ''}`;
};

page.settings = () => {
  const p = S.project, off = edit(), rules = E.rulesOf(p), label = (t) => (t ? ` aria-label="${esc(t)}"` : '');
  const num = (path, v, t) => `<input type="number" min="0" step="any" data-cfg="${path}" data-key="${path}" value="${v}"${label(t)}${off}>`;
  const text = (path, v, t) => `<input type="text" style="--w:9.8em" data-cfg="${path}" data-key="${path}" value="${esc(v)}"${label(t)}${off}>`;
  const box = (path, v, t) => `<label class="tick"><input type="checkbox" data-cfg="${path}" data-key="${path}"${v ? ' checked' : ''}${label(t)}${off}></label>`;
  const rule = (k, t) => `<label class="field">${t}（%）<input type="number" min="1" max="100" step="any" data-rule="${k}" data-key="rule.${k}" value="${+(rules[k] * 100).toFixed(2)}"${off}></label>`;
  const drop = (what, i, name) => (canEdit() ? `<button class="btn quiet" data-do="${what}" data-i="${i}" aria-label="刪除 ${esc(name)}">刪除</button>` : '');
  return `${head('參數設定', '修改後立即重算，已核准的版本不受影響。')}
  <section class="block first"><h2>費用</h2><div class="row"><label class="field">每櫃海運費（元）${num('freight.container', p.freight.container)}</label><label class="field">每櫃體積（立方公尺）${num('freight.m3', p.freight.m3)}</label>
    <label class="field">年訂閱費（元）${num('fees.subscription', p.fees.subscription)}</label><label class="field">建置費（元）${num('fees.setup', p.fees.setup)}</label></div></section>
  <section class="block"><h2>檢核門檻</h2><div class="row"><label class="field">規則版本<input type="text" data-rule="version" data-key="rule.version" value="${esc(rules.version)}"${off}></label>${rule('maxVoid', '空隙率上限')}${rule('targetVoid', '混裝目標')}${rule('recyclableScreen', '可回收內部門檻')}<label class="field">每箱毛重上限（公斤）<input type="number" min="1" max="1000" step="any" data-rule="maxGross" data-key="rule.maxGross" value="${rules.maxGross}"${off}></label></div></section>
  <section class="block"><h2>品項</h2>${table(['料號', '品名', ['每年輸歐（台）', 'num'], '須直立', '上方不壓貨', '食品接觸', ''], p.skus.slice(0, S.shown).map((s, i) => `<tr><td>${esc(s.sku)}</td><td>${text(`skus.${i}.name`, s.name, `${s.sku} 品名`)}</td><td>${num(`skus.${i}.annual`, s.annual, `${s.sku} 每年輸歐`)}</td><td>${box(`skus.${i}.upright`, s.upright, `${s.sku} 須直立`)}</td><td>${box(`skus.${i}.topClear`, s.topClear, `${s.sku} 上方不壓貨`)}</td><td>${box(`skus.${i}.food`, s.food, `${s.sku} 食品接觸`)}</td><td>${drop('dropSku', i, s.name)}</td></tr>`), 'edit')}
    ${p.skus.length > S.shown ? `<p class="under"><button class="btn" data-do="more">顯示更多（共 ${n0(p.skus.length)} 筆）</button></p>` : ''}${canEdit() ? '<p class="under"><button class="btn" data-do="addSku">新增品項</button></p>' : ''}</section>
  <section class="block"><h2>外箱</h2><p>「專用」外箱不列入混裝選箱。</p>${table(['代碼', '名稱', ['長', 'num'], ['寬', 'num'], ['高', 'num'], ['重量（公克）', 'num'], ['單價（元）', 'num'], '專用', ''], p.cartons.map((c, i) => `<tr><td>${esc(c.code)}</td><td>${text(`cartons.${i}.name`, c.name, `${c.code} 名稱`)}</td>${['l', 'w', 'h'].map((k) => `<td>${num(`cartons.${i}.size.${k}`, c.size[k], `${c.code} ${{ l: '長', w: '寬', h: '高' }[k]}`)}</td>`).join('')}<td>${num(`cartons.${i}.weight`, c.weight, `${c.code} 重量`)}</td><td>${num(`cartons.${i}.cost`, c.cost, `${c.code} 單價`)}</td><td>${box(`cartons.${i}.custom`, c.custom, `${c.code} 專用`)}</td><td>${drop('dropCarton', i, c.name)}</td></tr>`), 'edit')}
    ${canEdit() ? '<p class="under"><button class="btn" data-do="addCarton">新增外箱</button></p>' : ''}</section>
  <section class="block"><h2>材質</h2>${table(['代碼', '名稱', '類別', '可回收', ['EPR 費率（元／公斤）', 'num'], ''], p.materials.map((m, i) => `<tr><td>${esc(m.code)}</td><td>${text(`materials.${i}.name`, m.name, `${m.code} 名稱`)}</td><td><select data-cfg="materials.${i}.family" data-key="materials.${i}.family" aria-label="${esc(m.code)} 類別"${off}>${opts([...Object.entries(E.FAMILIES), ...(E.FAMILIES[m.family] ? [] : [[m.family, m.family]])], m.family)}</select></td><td>${box(`materials.${i}.recyclable`, m.recyclable, `${m.code} 可回收`)}</td><td>${num(`materials.${i}.epr`, m.epr, `${m.code} EPR 費率`)}</td><td>${drop('dropMaterial', i, m.name)}</td></tr>`), 'edit')}
    ${canEdit() ? '<p class="under"><button class="btn" data-do="addMaterial">新增材質</button></p>' : ''}</section>
  ${p.sample ? `<section class="block"><h2>資料來源</h2><p>A 公司為虛構個案，數值參考下列公開資料。彩盒單價、年出貨量與建置費為團隊設定。</p>${table(['參數', '設定值', '公開資料', '來源'], SOURCES.map(([k, v, t, name, url]) => `<tr><td>${k}</td><td class="wrap">${v}</td><td class="wrap">${t}</td><td class="wrap"><a href="${url}" target="_blank" rel="noopener noreferrer">${name}</a></td></tr>`), 'sources')}</section>` : ''}`;
};

/** `remote` = { audit, revisions } once loaded for a company; undefined while loading. */
page.history = (remote) => {
  if (!S.team) {
    const log = S.project.log;
    return `${head('操作紀錄')}<section class="block first">${log.length ? table(['時間', '內容'], log.slice(0, 200).map((x) => `<tr><td>${zhTime(x.time)}</td><td class="wrap">${esc(x.text)}</td></tr>`)) : '<p class="empty">還沒有紀錄。修改資料後會列在這裡。</p>'}</section>`;
  }
  if (!remote) return `${head('操作紀錄')}<div class="block">${skeleton('正在讀取操作紀錄')}</div>`;
  return `${head('操作紀錄', '由伺服器記錄，無法修改或刪除。')}<section class="block first"><h2>紀錄</h2>${table(['時間', '帳號', '內容'], remote.audit.map((x) => `<tr><td>${zhTime(x.at)}</td><td>${esc(x.email)}</td><td class="wrap">${esc(x.text)}</td></tr>`))}</section>
  <section class="block"><h2>歷史版本</h2><p>保留最近 100 次儲存。還原不影響核准版本與批號。</p>${table(['儲存時間', '帳號', ''], remote.revisions.map((r, i) => `<tr><td>${zhTime(r.saved_at)}</td><td>${esc(r.saved_email)}</td><td>${i === 0 ? '目前版本' : canEdit() ? `<button class="btn quiet" data-do="restore" data-id="${r.revision}">還原</button>` : ''}</td></tr>`))}</section>`;
};

page.members = (remote) => {
  if (!S.team) return head('成員') + '<div class="block empty">登入公司帳號後，可邀請同事</div>';
  if (!remote) return `${head('成員')}<div class="block">${skeleton('正在讀取成員', 3)}</div>`;
  const me = user()?.id, roles = Object.entries(ROLES);
  return `${head('成員', '', isAdmin() ? '<button class="btn primary" data-do="invite">邀請</button>' : '')}
  <section class="block first">${table(['帳號', '角色', '加入時間', ''], remote.members.map((m) => `<tr><td>${esc(m.email)}${m.user_id === me ? '（你）' : ''}</td><td>${isAdmin() ? `<select data-role="${m.user_id}" aria-label="${esc(m.email)} 的角色">${opts(roles, m.role)}</select>` : ROLES[m.role]}</td><td>${zhTime(m.joined_at)}</td>
    <td>${isAdmin() || m.user_id === me ? `<button class="btn quiet" data-do="removeMember" data-id="${m.user_id}" data-email="${esc(m.email)}">${m.user_id === me ? '離開' : '移除'}</button>` : ''}</td></tr>`))}</section>
  ${isAdmin() && remote.invites.length ? `<section class="block"><h2>等待加入</h2><p>請對方用受邀信箱建立帳號，登入後自動加入。</p>${table(['信箱', '角色', '邀請時間', ''], remote.invites.map((i) => `<tr><td>${esc(i.email)}</td><td>${ROLES[i.role]}</td><td>${zhTime(i.created_at)}</td><td><button class="btn quiet" data-do="cancelInvite" data-id="${esc(i.email)}">取消邀請</button></td></tr>`))}</section>` : ''}
  <section class="block"><h2>角色權限</h2>${table(['', ...roles.map((r) => r[1])], [['檢視與匯出', 1, 1, 1, 1], ['編輯與匯入', 1, 1, 1, 0], ['核准', 1, 1, 0, 0], ['管理成員', 1, 0, 0, 0]].map((r) => `<tr><td>${r[0]}</td>${r.slice(1).map((v) => `<td>${v ? `${icon('ok')}<span class="sr">可以</span>` : `<span class="muted">${icon('info')}</span><span class="sr">不行</span>`}</td>`).join('')}</tr>`))}</section>
  ${isAdmin() ? '<section class="block"><h2>刪除公司</h2><p>刪除後無法復原。請先<a href="#/erp">下載全部資料</a>。</p><p class="under"><button class="btn danger" data-do="deleteOrg">刪除公司</button></p></section>' : ''}`;
};
