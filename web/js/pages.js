// Page templates. Each function returns HTML for the current state; app.js handles the events.
import * as E from './engine.js';
import { FREIGHT_CASES, ORDERS, SOURCES } from './data.js';
import { topView, COLORS } from './draw.js';
import { S, canEdit, canApprove, isAdmin } from './store.js';
import { esc, n0, n1, n2, opts, passTag, pct, seg, signed, skeleton, table, tag, zhDate, zhTime } from './ui.js';
import { user } from './cloud.js';

export const ROLES = { admin: '管理者', manager: '主管', editor: '編輯', viewer: '檢視' };
export const GROUPS = [
  ['', [['dashboard', '合規儀表板']]],
  ['選案', [['schemes', '新品包裝方案'], ['bom', '包裝 BOM'], ['orders', '混裝訂單裝箱'], ['impact', '變更影響']]],
  ['出貨與佐證', [['batches', '批號查詢'], ['documents', '佐證文件']]],
  ['資料', [['erp', 'ERP 匯入匯出'], ['settings', '參數與費率'], ['history', '操作紀錄'], ['members', '成員與權限']]],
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

const nothing = () => `<div class="block empty"><p>還沒有品項。</p>${canEdit() ? '<p class="row center"><button class="btn primary" data-do="addSku">新增品項</button><a class="btn" href="#/erp">用 Excel 匯入</a></p>' : '<p>請編輯或管理者先建立資料。</p>'}</div>`;

export const page = {};

// ------------------------------------------------------------------ dashboard
page.dashboard = () => {
  const p = S.project, rules = E.rulesOf(p), today = E.isoDate();
  const add = canEdit() ? '<button class="btn primary" data-do="addSku">新增品項</button>' : '';
  if (!p.skus.length) return head('合規儀表板', '', add) + nothing();
  const use = new Set(p.skus.map((s) => E.baseline(p, s.sku)).filter((s) => s && s.status !== 'draft').map((s) => s.id));
  const all = p.schemes.map((s) => E.evaluate(p, s)), inUse = all.filter((e) => use.has(e.scheme.id));
  const gaps = inUse.filter((e) => E.documents(p, e.scheme).some((d) => d.state !== 'ok')).length;
  const q = S.find.trim().toLowerCase();
  const rows = all.filter((e) => (!q || `${e.sku.sku} ${e.sku.name} ${e.scheme.name} ${e.scheme.id}`.toLowerCase().includes(q))
    && (!S.status || e.scheme.status === S.status || (S.status === 'todo' && (!e.pass || e.void > rules.maxVoid))));
  const dates = [...new Set(E.MILESTONES.map((m) => m[0]))];
  return `${head('合規儀表板', '', add)}
  <dl class="kpis"><div><dt>輸歐品項</dt><dd class="big">${n0(p.skus.length)}</dd></div><div><dt>可回收占比低於 ${floor()}</dt><dd class="big">${n0(inUse.filter((e) => !e.pass).length)}</dd></div>
    <div><dt>整箱空隙率超過 ${cap()}</dt><dd class="big">${n0(inUse.filter((e) => e.void > rules.maxVoid).length)}</dd></div><div><dt>佐證文件不齊</dt><dd class="big">${n0(gaps)}</dd></div></dl>
  <p class="small muted under">後三項計算使用中的 ${n0(inUse.length)} 個方案。</p>
  <section class="block"><div class="figure-title"><h2>方案</h2><div class="row filter"><label class="field">搜尋<input type="search" data-find data-key="find" value="${esc(S.find)}" placeholder="料號、品名或方案"></label>
    <label class="field">狀態<select data-set="status" data-key="status">${opts([['', '全部'], ...Object.entries(E.STATUS), ['todo', '材質或空隙率待處理']], S.status)}</select></label></div></div>
  ${rows.length ? table(['料號', '品名', '方案', '狀態', ['可回收占比', 'num'], '材質篩選', ['空隙率', 'num'], ['每台合計', 'num']], rows.slice(0, S.shown).map((e) => `<tr><td>${esc(e.sku.sku)}</td><td>${esc(e.sku.name)}</td>
    <td><a href="#/schemes" data-do="view" data-id="${esc(e.scheme.id)}">${esc(e.scheme.name)}</a></td><td>${E.STATUS[e.scheme.status]}</td><td class="num">${pct(e.share)}</td><td>${passTag(e.pass)}</td>
    <td class="num">${e.void === null ? '依訂單' : pct(e.void)}</td><td class="num">${e.units ? `${n1(e.total)} 元` : '依訂單'}</td></tr>`)) : '<p class="empty">沒有符合條件的方案。</p>'}
  ${rows.length > S.shown ? `<p class="under"><button class="btn" data-do="more">再顯示 50 筆（共 ${n0(rows.length)} 筆）</button></p>` : ''}</section>
  <section class="block"><h2>PPWR 主要時程</h2><p>標示、可回收設計、再生料與空隙率的日期，會依配套法規生效時間順延。</p>
    <ol class="time">${dates.map((d) => `<li class="${d <= today ? 'past' : ''}"><h3>${zhDate(d)}${d <= today ? '　已適用' : ''}</h3><ul>${
      E.MILESTONES.filter((m) => m[0] === d).map((m) => `<li>${esc(m[1])}<small>${m[2]}</small></li>`).join('')}</ul></li>`).join('')}</ol></section>`;
};

// ------------------------------------------------------------------ schemes
page.schemes = () => {
  const p = S.project;
  if (!p.skus.length) return head('新品包裝方案') + nothing();
  const sku = E.skuOf(p, S.sku), list = E.schemesFor(p, S.sku), rate = p.freight.container, known = FREIGHT_CASES.some((c) => c.value === rate);
  const rates = seg('rate', [...FREIGHT_CASES.map((c) => [c.value, `${n0(c.value)} 元`, c.label]), ...(known ? [] : [[rate, `${n0(rate)} 元`, '目前設定']])], rate, '每 40 呎櫃海運費');
  const top = head('新品包裝方案', '', `<div class="row"><label class="field">品項<select data-set="sku" data-key="sku">${opts(p.skus.map((s) => [s.sku, `${s.sku}　${s.name}`]), S.sku)}</select></label>${canEdit() ? '<button class="btn" data-do="addSku">新增品項</button>' : ''}</div>`);
  if (!list.length) return `${top}<div class="block empty"><p>${esc(sku.name)}還沒有包裝方案。</p>${canEdit() ? '<p class="row center"><button class="btn primary" data-do="addScheme">建立第一個方案</button></p>' : ''}</div>`;
  const evs = list.map((s) => E.evaluate(p, s)), best = E.bestScheme(evs), base = E.evaluate(p, E.baseline(p, S.sku));
  if (!list.some((s) => s.id === S.view)) S.view = (best ?? evs[0]).scheme.id;
  const ev = evs.find((e) => e.scheme.id === S.view), s = ev.scheme, color = colors()[S.sku];
  const full = { l: Math.max(...evs.map((e) => e.carton?.size.l ?? 0)), w: Math.max(...evs.map((e) => e.carton?.size.w ?? 0)) };
  const cls = (e) => `${e === best && evs.length > 1 ? 'best' : ''} ${e === ev ? 'on' : ''}`;
  const line = (title, f, c = '') => `<tr class="${c}"><th scope="row">${title}</th>${evs.map((e) => `<td class="${cls(e)}">${f(e)}</td>`).join('')}</tr>`;
  const version = (x) => { const a = E.lastApproval(p, x.id); return x.status === 'approved' && a ? `V${a.version}，${a.effective} 生效` : E.STATUS[x.status]; };
  const compare = `<section class="block"><div class="scroll"><table class="compare" style="min-width:${128 + 158 * evs.length}px${evs.length < 3 ? ';width:auto' : ''}"><thead><tr><td></td>${evs.map((e) => `<td class="${cls(e)}">
      <button class="title" data-do="view" data-id="${esc(e.scheme.id)}" aria-pressed="${e === ev}"><span>${esc(e.scheme.name)}</span><small>${version(e.scheme)}${e === best && evs.length > 1 ? '，合計最低' : ''}</small></button>
      ${e.units ? `${topView(e.carton.size, e.placements, full, color)}<span class="size">外箱 ${size(e.carton.size)}</span>` : ''}</td>`).join('')}</tr></thead><tbody>
    ${line('彩盒（公分）', (e) => size(e.scheme.box))}${line('銷售包裝總重', (e) => `${n0(e.weight)} 公克`)}${line('可回收占比', (e) => pct(e.share))}${line('材質篩選', (e) => passTag(e.pass))}
    ${line('空隙率', (e) => (e.void === null ? '依訂單' : pct(e.void)))}${line('每櫃裝載', (e) => (e.units ? `${n0(e.perContainer)} 台` : '依訂單'))}
    ${line('每台包材費', (e) => `${n1(e.packaging)} 元`)}${line('每台海運費', (e) => (e.units ? `${n1(e.freight)} 元` : '依訂單'))}${line('每台合計', (e) => (e.units ? `${n1(e.total)} 元` : '依訂單'), 'sum')}</tbody></table></div>
    ${best && best.scheme.id !== base.scheme.id && base.units && base.total > best.total ? `<p class="verdict"><strong>${esc(best.scheme.name)}</strong>與${esc(base.scheme.name)}相比，每台省 ${n2(base.total - best.total)} 元，全年 ${n0(sku.annual)} 台約省 ${n0((base.total - best.total) * sku.annual)} 元。</p>` : ''}
    <div class="row rates"><span>每 40 呎櫃海運費</span>${rates}<button class="btn quiet" data-do="print">列印比較表</button></div></section>`;
  const color3d = { id: 'c0', group: 'scheme', carton: ev.carton?.size, placements: ev.placements, colors: colors(), full: ev.carton?.size };
  if (ev.units) views.push(color3d);
  const left = `<section class="block"><h2>3D 裝箱</h2>${ev.units ? `<canvas id="c0" tabindex="0" role="img" aria-label="${esc(s.name)}的 3D 裝箱圖，可用方向鍵旋轉"></canvas>
      <p class="small muted">每箱 ${ev.units} 台，外箱 ${size(ev.carton.size)} 公分，箱內長、寬、高各留 2 公分。拖曳圖形可以旋轉。</p>`
    : `<p class="empty">${s.carton ? '彩盒放不進指定的外箱，請到「包裝 BOM」改選外箱。' : '這個方案沒有指定外箱，隨混裝訂單出貨，請到「<a href="#/orders">混裝訂單裝箱</a>」依訂單選箱。'}</p>`}
      ${canEdit() ? `<div class="actions"><div class="row"><label class="field narrow">每箱件數<input type="number" min="1" max="200" step="1" id="units" value="${ev.units || 4}"></label>
        <button class="btn" data-do="design">依彩盒尺寸設計外箱</button></div>
        <div class="row"><button class="btn" data-do="editBom">編輯包裝 BOM</button><button class="btn" data-do="duplicate">複製成新草稿</button>${s.status === 'draft' && list.length > 1 && !E.lastApproval(p, s.id) ? '<button class="btn quiet" data-do="remove">刪除草稿</button>' : ''}</div></div>` : ''}</section>`;
  const word = { ok: ['✓', '符合'], todo: ['!', '待處理'], fail: ['✕', '不符合'], info: ['–', '參考'] };
  const stop = E.blockers(p, ev), past = p.approvals.filter((a) => a.scheme === s.id).reverse();
  const right = `<section class="block"><h2>PPWR 預評</h2><ul class="checks">${ev.checks.map((c) => `<li><span class="mark ${c.state}" aria-hidden="true">${word[c.state][0]}</span><b>${c.title}<span class="sr">，${word[c.state][1]}</span></b><span class="small muted">${c.article}</span><p>${esc(c.detail)}</p></li>`).join('')}</ul>
      <div class="actions"><label class="check"><input type="checkbox" data-set="dropTest" data-key="dropTest"${s.dropTest ? ' checked' : ''}${s.status === 'approved' || !canEdit() ? ' disabled' : ''}>已通過落摔測試</label>
      ${s.status === 'approved' ? `<p>已核准，可到「<a href="#/erp">ERP 匯入匯出</a>」下載寫回檔。修改內容後需重新核准。</p>`
    : canApprove() ? `<button class="btn primary" data-do="approve"${stop.length ? ' disabled' : ''}>核准這個方案</button>${stop.length ? `<p class="small muted">核准前需要處理：${esc(stop.join('；'))}。</p>` : ''}` : '<p class="small muted">由主管或管理者核准。</p>'}</div></section>`;
  const record = past.length ? `<section class="block"><h2>核准版本</h2>${table(['版本', '生效日', '核准者', '核准時間', '說明', ['每台合計', 'num'], ''], past.map((a) => `<tr><td>V${a.version}</td><td>${a.effective}</td><td>${esc(a.by)}</td><td>${zhTime(a.at)}</td><td class="wrap">${esc(a.note)}</td><td class="num">${a.snapshot.result.units ? `${n1(a.snapshot.result.total)} 元` : '依訂單'}</td><td><button class="btn quiet" data-do="sheetOf" data-i="${p.approvals.indexOf(a)}">客戶資料表</button></td></tr>`))}</section>` : '';
  return `${top}${compare}<div class="row pick"><h2>檢視方案</h2>${seg('view', evs.map((e) => [e.scheme.id, e.scheme.name]), S.view, '檢視方案')}</div>
  <div class="two">${left}${right}</div>${base.units && ev.units ? `<div class="two">${savingsBlock(ev)}${loadingBlock(evs)}</div>` : ''}${record}`;
};

function savingsBlock(ev) {
  const p = S.project, x = E.savings(p, ev);
  if (ev.scheme.id === x.base.scheme.id) return '<section class="block"><h2>節省來源</h2><p class="muted">這是使用中的方案。切換到其他方案，可以看到差額來自外箱、彩盒或包材。</p></section>';
  const f = E.firstYear(p, ev), parts = [['縮小外箱', x.carton], ['縮小彩盒', x.box], ['包材單價', x.price]];
  let run = x.base.total, high = Math.max(x.base.total, ev.total);
  for (const [, v] of parts) { run -= v; high = Math.max(high, run); }
  const y = (v) => (v / (high * 1.16)) * 100;
  const bar = (from, to, cls, text, label) => `<div><div class="plot"><div class="bar ${cls}" style="bottom:${y(Math.min(from, to))}%;height:${Math.max(y(Math.abs(to - from)), 0.6)}%"></div><span class="value" style="bottom:${y(Math.max(from, to))}%">${text}</span></div><span>${label}</span></div>`;
  const cols = [bar(0, x.base.total, '', n1(x.base.total), esc(x.base.scheme.name))];
  let at = x.base.total;
  for (const [name, v] of parts) { cols.push(bar(at, at - v, v > 0.005 ? 'down' : v < -0.005 ? 'up' : '', signed(-v, 2), name)); at -= v; }
  cols.push(bar(0, ev.total, '', n1(ev.total), esc(ev.scheme.name.split(' ').slice(0, 2).join(' '))));
  return `<section class="block"><h2>節省來源</h2><p>${esc(ev.scheme.name)}，每台費用（元）</p><div class="falls">${cols.join('')}</div>
    <table class="spaced"><tbody><tr><td>全年${f.annual < 0 ? '增加' : '節省'}（${n0(ev.sku.annual)} 台）</td><td class="num">${n0(Math.abs(f.annual))} 元</td></tr>
      <tr><td>扣除第一年訂閱與建置費 ${n0(f.fee)} 元後</td><td class="num">${n0(f.net)} 元</td></tr>
      <tr><td>回收第一年費用所需的出貨量</td><td class="num">${f.breakEven ? `${n0(f.breakEven)} 台` : '無法回收'}</td></tr></tbody></table></section>`;
}
function loadingBlock(evs) {
  return `<section class="block"><h2>裝載方式檢驗</h2><p>左側以可用體積估算，右側按貨櫃內徑整齊堆疊。</p><div class="scroll"><table class="snug"><thead>
    <tr><th rowspan="2">方案</th><th colspan="2" class="num">可用體積</th><th colspan="2" class="num">整齊堆疊</th><th rowspan="2" class="num">棧板<br>每層</th></tr>
    <tr><th class="num">台／櫃</th><th class="num">元／台</th><th class="num">台／櫃</th><th class="num">元／台</th></tr></thead><tbody>${evs.filter((e) => e.units).map((e) => {
    const x = E.loading(S.project, e);
    return `<tr><td>${esc(e.scheme.name)}</td><td class="num">${n0(e.perContainer)}</td><td class="num">${n1(e.total)}</td><td class="num">${n0(x.stacked)}</td><td class="num">${x.stacked ? n1(x.total) : ''}</td><td class="num">${x.pallet} 台</td></tr>`;
  }).join('')}</tbody></table></div><p class="small muted under">40 呎高櫃內徑 12.03×2.35×2.69 公尺，外箱維持直立。棧板為 120×80 公分，外箱不超出邊緣。</p></section>`;
}

// ------------------------------------------------------------------ packaging BOM
page.bom = () => {
  const p = S.project, s = E.find(p.schemes, 'id', S.bom);
  if (!s) return head('包裝 BOM') + nothing();
  const ev = E.evaluate(p, s), mats = p.materials.map((m) => [m.code, m.name]), off = edit();
  const num = (path, v, step, label) => `<input type="number" min="0" step="${step}" data-bom="${path}" data-key="${path}" value="${v}" aria-label="${label}"${off}>`;
  const text = (path, v, label, w) => `<input type="text" style="--w:${w}px" data-bom="${path}" data-key="${path}" value="${esc(v)}" aria-label="${label}"${off}>`;
  const pick = (path, list, v, label) => `<select data-bom="${path}" data-key="${path}" aria-label="${label}"${off}>${opts(list, v)}</select>`;
  return `${head('包裝 BOM', '依銷售、集合與運輸用途登錄包材的材質、重量、用量、版本與材質證明編號。', `<label class="field wide">方案<select data-set="bom" data-key="bom">${opts(schemeOptions(p.schemes), s.id)}</select></label>`)}
  ${s.status === 'approved' && canEdit() ? `<p class="notice">這個方案已核准為 V${E.lastApproval(p, s.id)?.version ?? 1}。修改後會改為「待重新確認」，核准的版本仍會保留。</p>` : ''}
  <section class="block"><div class="row"><label class="field wide">方案名稱<input type="text" data-bom="name" data-key="name" value="${esc(s.name)}"${off}></label>${[['l', '長'], ['w', '寬'], ['h', '高']].map(([k, t]) => `<label class="field">彩盒${t}（公分）${num(`box.${k}`, s.box[k], 'any', `彩盒${t}`)}</label>`).join('')}
    <label class="field wide">外箱<select data-bom="carton" data-key="carton"${off}><option value="">依混裝訂單選箱</option>${opts(p.cartons.map((c) => [c.code, `${c.name} ${E.dimLabel(c.size)}`]), s.carton)}</select></label>
    <label class="field">每箱件數（0 為自動）${num('units', s.units, 1, '每箱件數')}</label></div></section>
  <section class="block"><h2>包材明細</h2>${table(['包材料號', '名稱', '材質', '用途', ['單重（公克）', 'num'], ['用量', 'num'], ['單價（元）', 'num'], '版本', '供應商', '材質證明', ''], s.components.map((c, i) => `<tr><td>${text(`c.${i}.item`, c.item, '包材料號', 122)}</td><td>${text(`c.${i}.name`, c.name, '名稱', 108)}</td>
      <td>${pick(`c.${i}.material`, mats, c.material, '材質')}</td><td>${pick(`c.${i}.layer`, Object.entries(E.LAYERS), c.layer, '用途')}</td>
      <td>${num(`c.${i}.weight`, c.weight, 'any', '單件重')}</td><td>${num(`c.${i}.qty`, c.qty, 'any', '用量')}</td><td>${num(`c.${i}.cost`, c.cost, 'any', '單價')}</td>
      <td>${text(`c.${i}.version`, c.version, '版本', 46)}</td><td>${text(`c.${i}.supplier`, c.supplier, '供應商', 84)}</td><td>${text(`c.${i}.report`, c.report, '材質證明編號', 84)}</td>
      <td>${canEdit() ? `<button class="btn quiet" data-do="dropLine" data-i="${i}" aria-label="刪除 ${esc(c.name)}">刪除</button>` : ''}</td></tr>`), 'edit')}
    ${canEdit() ? '<p class="under"><button class="btn" data-do="addLine">新增包材</button></p>' : ''}</section>
  <section class="block"><h2>彙總結果</h2><div class="two top"><div><p>銷售包裝可回收占比 <strong>${pct(ev.share)}</strong>　${passTag(ev.pass)}</p>
      <div class="share" role="img" aria-label="可回收 ${pct(ev.share)}，門檻 ${floor()}"><div style="width:${ev.share * 100}%"></div><i style="left:${E.rulesOf(p).recyclableScreen * 100}%"></i><span style="left:${E.rulesOf(p).recyclableScreen * 100}%">門檻 ${floor()}</span></div>
      <p class="small muted">綠色為可回收，橘色為不可回收或待確認的材料。</p></div>
    ${table(['用途', ['每台重量', 'num'], ['可回收', 'num']], Object.entries(ev.layers).map(([k, v]) => `<tr><td>${E.LAYERS[k]}</td><td class="num">${n1(v.weight)} 公克</td><td class="num">${v.weight ? pct(v.recyclable / v.weight) : ''}</td></tr>`))}</div>
    <p class="under">每台包材費 <strong>${n1(ev.packaging)} 元</strong>${ev.units ? `，海運費 <strong>${n1(ev.freight)} 元</strong>` : ''}。EPR 費用另計，依目前費率為 ${n2(ev.epr)} 元。</p></section>`;
};

// ------------------------------------------------------------------ mixed orders
page.orders = () => {
  const p = S.project, ready = p.skus.filter((s) => E.baseline(p, s.sku)), pre = presets();
  const intro = '先放體積大的商品，再把小件排進旁邊的空位，從候選外箱找出放得下且運費最低的一種。每件商品的底部都要有完整支撐，需直立或上方不壓貨的品項在「參數與費率」設定。';
  if (!ready.length || !p.cartons.length) return head('混裝訂單裝箱', intro) + nothing();
  const shown = Object.keys(S.lines).filter((c) => E.skuOf(p, c)), order = shown.map((c) => [c, S.lines[c]]).filter((x) => x[1] > 0), rest = ready.filter((s) => !shown.includes(s.sku));
  const fixed = E.find(p.cartons, 'code', S.fixed) ?? p.cartons[0], col = colors(), rules = E.rulesOf(p);
  const picker = `<section class="block">${pre.length ? seg('order', [...pre.map((o) => [o.name, o.name]), ['custom', '自訂訂單']], S.orderName, '訂單') : ''}
    <div class="row spaced">${shown.map((c) => `<label class="field">${esc(E.skuOf(p, c).name)}<input type="number" min="0" max="200" step="1" data-qty="${esc(c)}" data-key="q.${esc(c)}" value="${S.lines[c]}"></label>`).join('')}
    ${rest.length ? `<label class="field">加入品項<select data-set="addLineItem" data-key="addLineItem"><option value="">選擇品項</option>${opts(rest.map((s) => [s.sku, `${s.sku}　${s.name}`]))}</select></label>` : ''}
    <label class="field wide">目前使用的外箱<select data-set="fixed" data-key="fixed">${opts(p.cartons.map((c) => [c.code, `${c.name} ${E.dimLabel(c.size)}`]), fixed.code)}</select></label></div></section>`;
  if (!order.length) return `${head('混裝訂單裝箱', intro)}${picker}<div class="block empty">輸入至少一個品項的數量。</div>`;
  const lines = E.orderLines(p, order), all = E.cartonCandidates(p, lines), best = all.find((c) => c.fits), content = E.orderContent(lines), placed = E.packCached(lines, fixed.size);
  const now = { carton: fixed, placements: placed, fits: !!placed, void: E.voidRatio(E.litres(fixed.size), content), freight: E.cartonFreight(p, fixed), pallet: E.palletLayer(fixed.size) };
  const total = order.reduce((t, x) => t + x[1], 0);
  const card = (c, title, id) => `<figure><figcaption class="figure-title"><h2>${title}</h2><span class="muted">${size(c.carton.size)} 公分</span></figcaption>
    ${c.fits ? `<canvas id="${id}" tabindex="0" role="img" aria-label="${title}的 3D 裝箱圖，可用方向鍵旋轉"></canvas><p class="big">空隙率 ${pct(c.void)}</p>
    <dl class="facts"><dt>PPWR 上限 ${cap()}</dt><dd>${c.void > rules.maxVoid ? tag('fail', '超過') : tag('ok', '符合')}</dd><dt>每箱海運費</dt><dd>${n0(c.freight)} 元</dd><dt>棧板每層</dt><dd>${c.pallet} 箱</dd></dl>`
    : '<p class="empty">裝不下這筆訂單。</p>'}</figure>`;
  const full = Object.fromEntries(['l', 'w', 'h'].map((k) => [k, Math.max(fixed.size[k], best?.carton.size[k] ?? 0)]));
  views.push(...[[now, 'c0'], [best, 'c1']].filter(([c]) => c?.fits).map(([c, id]) => ({ id, group: 'orders', carton: c.carton.size, placements: c.placements, colors: col, full })));
  const rows = pre.map((o) => { const ls = E.orderLines(p, o.lines), b = E.cartonCandidates(p, ls).find((c) => c.fits); return b && E.packCached(ls, fixed.size) ? { o, b, v: E.voidRatio(E.litres(fixed.size), E.orderContent(ls)) } : null; }).filter(Boolean);
  const mean = (f) => rows.reduce((t, r) => t + f(r), 0) / rows.length;
  return `${head('混裝訂單裝箱', intro)}${picker}
  <section class="block"><div class="pair">${card(now, '目前外箱', 'c0')}${best ? card(best, '建議外箱', 'c1') : '<p class="empty">候選外箱都裝不下這筆訂單，請拆單，或到「參數與費率」新增外箱。</p>'}</div>
    <div class="row spaced"><ul class="legend grow">${order.map(([c]) => `<li><i style="background:${col[c]}"></i>${esc(E.skuOf(p, c).name)}</li>`).join('')}</ul>
    <label class="field grow"><span>裝載順序 <output id="shown">${total}</output>／${total} 件</span><input type="range" min="0" max="${total}" value="${total}" data-load></label></div></section>
  <section class="block"><h2>候選外箱</h2>${table(['外箱', ['尺寸（公分）', 'num'], '試排結果', ['空隙率', 'num'], ['每箱海運費', 'num'], ['棧板每層', 'num']], all.map((c) => `<tr class="${c === best ? 'picked' : ''}"><td>${esc(c.carton.name)}${c === best ? '（建議）' : ''}</td><td class="num">${size(c.carton.size)}</td><td>${c.fits ? '放得下' : '放不下'}</td><td class="num">${c.fits ? pct(c.void) : ''}</td><td class="num">${n0(c.freight)} 元</td><td class="num">${c.pallet} 箱</td></tr>`))}</section>
  ${rows.length > 1 ? `<section class="block"><h2>三筆情境訂單</h2><p>混裝訂單的目標空隙率為 ${+(rules.targetVoid * 100).toFixed(1)}% 以下。</p>${table(['訂單', '內容', ['目前外箱', 'num'], ['建議外箱', 'num'], ['建議尺寸', 'num'], ['每箱海運費', 'num']],
    [...rows.map(({ o, b, v }) => `<tr><td>${o.name}</td><td class="wrap">${o.lines.map(([c, q]) => `${esc(E.skuOf(p, c).name)} ${q}`).join('、')}</td><td class="num">${pct(v)}</td><td class="num">${pct(b.void)}</td><td class="num">${size(b.carton.size)}</td><td class="num">${n0(now.freight)} → ${n0(b.freight)} 元</td></tr>`),
      `<tr class="total"><td>平均</td><td></td><td class="num">${pct(mean((r) => r.v))}</td><td class="num">${pct(mean((r) => r.b.void))}</td><td></td><td class="num">${n0(now.freight)} → ${n0(mean((r) => r.b.freight))} 元</td></tr>`])}</section>` : ''}`;
};

// ------------------------------------------------------------------ change impact
page.impact = () => {
  const p = S.project, items = new Map(p.schemes.flatMap((s) => s.components.map((c) => [c.item, c])));
  if (!items.size) return head('變更影響') + nothing();
  if (!S.impact || !items.has(S.impact.item)) S.impact = { item: items.has('PK-IN-DF12') ? 'PK-IN-DF12' : [...items.keys()][0], draft: {} };
  const cur = items.get(S.impact.item), next = { ...cur, ...S.impact.draft };
  const change = Object.fromEntries(['supplier', 'material', 'weight', 'cost'].filter((k) => next[k] !== cur[k]).map((k) => [k, next[k]]));
  const hits = E.previewChange(p, cur.item, change), changed = Object.keys(change).length > 0;
  const arrow = (a, b, f) => (f(a) === f(b) ? f(a) : `${f(a)} → <strong>${f(b)}</strong>`);
  return `${head('變更影響', '更換供應商、材質、重量或單價前，先從包材料號反查受影響的品項，並重算重量、占比與成本。')}
  <section class="block"><div class="row"><label class="field wide">包材<select data-set="item" data-key="item">${opts([...items].sort((a, b) => a[0].localeCompare(b[0])).map(([k, c]) => [k, `${k}　${c.name}`]), cur.item)}</select></label>
    <label class="field">供應商<input type="text" data-impact="supplier" data-key="i.s" value="${esc(next.supplier)}"></label>
    <label class="field">材質<select data-impact="material" data-key="i.m">${opts(p.materials.map((m) => [m.code, m.name]), next.material)}</select></label>
    <label class="field">單件重（公克）<input type="number" min="0" step="any" data-impact="weight" data-key="i.w" value="${next.weight}"></label>
    <label class="field">單價（元）<input type="number" min="0" step="any" data-impact="cost" data-key="i.c" value="${next.cost}"></label></div>
    <div class="row spaced"><button class="btn primary" data-do="apply"${changed && canEdit() ? '' : ' disabled'}>套用變更</button>
      ${changed ? '<button class="btn" data-do="undo">復原欄位</button>' : !S.team && items.get('PK-IN-DF12')?.version === 'v1' ? '<button class="btn" data-do="example">帶入換料案例（改向供應商乙訂購）</button>' : ''}</div></section>
  <section class="block"><h2>${changed ? '受影響的方案' : '使用這項包材的方案'}</h2>${changed ? `<p>套用後包材改為新版，已核准的方案會改為「待重新確認」。${'supplier' in change || 'material' in change ? '原材質證明不再適用，需補新的編號。' : ''}</p>` : ''}
  ${table(['品項', '方案', '狀態', ['銷售包裝重（公克）', 'num'], ['可回收占比', 'num'], '材質篩選', [`每台${hits.some((h) => h.before.units) ? '合計' : '包材費'}（元）`, 'num'], ['全年影響', 'num']], hits.map(({ before: a, after: b }) => {
    const money = (b.total - a.total) * a.sku.annual, kg = ((b.weight - a.weight) * a.sku.annual) / 1000;
    return `<tr><td>${esc(a.sku.name)}</td><td>${esc(a.scheme.name)}</td><td>${E.STATUS[a.scheme.status]}</td><td class="num">${arrow(a.weight, b.weight, n0)}</td><td class="num">${arrow(a.share, b.share, pct)}</td><td>${a.pass === b.pass ? passTag(a.pass) : `${passTag(a.pass)} → ${passTag(b.pass)}`}</td><td class="num">${arrow(a.total, b.total, n1)}</td>
      <td class="num">${changed ? `${signed(money, 0)} 元<br>${signed(kg, 0)} 公斤` : ''}</td></tr>`; }))}</section>`;
};

// ------------------------------------------------------------------ shipped batches
page.batches = () => {
  const p = S.project, q = S.find.trim().toLowerCase();
  const tools = `<div class="row">${!S.team ? '<button class="btn" data-do="linerCase">載入換料案例（B01～B05）</button>' : ''}${canEdit() && p.skus.length ? '<button class="btn primary" data-do="addBatch">登錄出貨批號</button>' : ''}</div>`;
  const rows = p.batches.map((b, i) => ({ b, i, a: E.versionAt(p, b.sku, b.date) })).filter(({ b }) => !q || `${b.no} ${b.sku} ${b.customer} ${E.skuOf(p, b.sku)?.name ?? ''}`.toLowerCase().includes(q)).sort((x, y) => y.b.date.localeCompare(x.b.date));
  const top = head('批號查詢', '客戶詢問某一批產品時，輸入批號就能查到出貨當時生效的包裝規格與佐證，直接匯出回覆。', tools);
  if (!p.batches.length) return `${top}<div class="block empty">還沒有出貨批號。可以逐筆登錄，或在 Excel 範本的「出貨批號」工作表一次匯入。</div>`;
  const hit = rows.find(({ b }) => b.no === S.batch) ?? (rows.length === 1 ? rows[0] : null);
  return `${top}<section class="block"><label class="field search">搜尋<input type="search" data-find data-key="find" value="${esc(S.find)}" placeholder="批號、料號、品名或客戶"></label>
  ${rows.length ? table(['批號', '出貨日', '品項', ['數量', 'num'], '客戶', '當時的規格', ''], rows.slice(0, S.shown).map(({ b, a }) => `<tr class="${hit?.b === b ? 'picked' : ''}"><td>${esc(b.no)}</td><td>${b.date}</td><td>${esc(E.skuOf(p, b.sku)?.name ?? b.sku)}</td><td class="num">${n0(b.qty)}</td><td>${esc(b.customer)}</td>
    <td>${a ? `${esc(a.snapshot.scheme.name)} V${a.version}` : tag('fail', '沒有核准版本')}</td><td><button class="btn quiet" data-do="batch" data-id="${esc(b.no)}">查看</button></td></tr>`)) : '<p class="empty">找不到符合的批號。</p>'}
  ${rows.length > S.shown ? `<p class="under"><button class="btn" data-do="more">再顯示 50 筆（共 ${n0(rows.length)} 筆）</button></p>` : ''}</section>${hit ? batchDetail(hit) : ''}`;
};
function batchDetail({ b, a, i }) {
  const p = S.project;
  if (!a) return `<section class="block"><h2>批號 ${esc(b.no)}</h2><p>${b.date} 出貨時，這個品項還沒有核准的包裝版本。請主管核准當時使用的方案，並把生效日設在出貨日之前。</p></section>`;
  const q = E.snapshotProject(p, a), s = a.snapshot.scheme, ev = E.evaluate(q, s), docs = E.documents(q, s, E.isoDate());
  return `<section class="block"><div class="figure-title"><h2>批號 ${esc(b.no)}</h2><div class="row"><button class="btn primary" data-do="batchSheet" data-i="${i}">下載客戶包材資料表</button>${canEdit() ? `<button class="btn quiet" data-do="dropBatch" data-i="${i}">刪除這筆批號</button>` : ''}</div></div>
    <p>${b.date} 出貨時生效的是<strong>${esc(s.name)} V${a.version}</strong>，${a.effective} 起適用，${a.by ? `由${/^[!-~]/.test(a.by) ? ` ${esc(a.by)} ` : esc(a.by)}核准` : '已核准'}${a.note ? `（${esc(a.note)}）` : ''}。</p>
    <dl class="kpis flat"><div><dt>銷售包裝總重</dt><dd class="big">${n0(ev.weight)} 公克</dd></div><div><dt>可回收占比</dt><dd class="big">${pct(ev.share)}</dd></div><div><dt>外箱</dt><dd class="big">${ev.carton ? size(ev.carton.size) : '依訂單'}</dd></div><div><dt>空隙率</dt><dd class="big">${ev.void === null ? '依訂單' : pct(ev.void)}</dd></div></dl>
    <div class="two top spaced">${table(['包材', '材質', ['每台重量', 'num'], '供應商'], s.components.map((c) => `<tr><td>${esc(c.name)} ${esc(c.version)}</td><td>${esc(E.find(q.materials, 'code', c.material).name)}</td><td class="num">${n1(c.weight * c.qty)} 公克</td><td>${esc(c.supplier)}</td></tr>`))}
    ${table(['佐證文件', '狀態'], docs.map((d) => { const more = [d.key.startsWith('item:') ? d.scope : '', d.no].filter(Boolean).join('，'); return `<tr><td class="wrap">${d.title}${more ? `<br><small class="muted">${esc(more)}</small>` : ''}</td><td>${doneTag(d)}</td></tr>`; }))}</div></section>`;
}

// ------------------------------------------------------------------ supporting documents
page.documents = () => {
  const p = S.project, s = E.find(p.schemes, 'id', S.doc);
  if (!s) return head('佐證文件') + nothing();
  const list = E.documents(p, s), off = edit(), field = (d, k, type = 'text', w = 120) => `<input type="${type}" style="--w:${w}px" data-doc="${esc(d.key)}" data-field="${k}" data-key="d.${esc(d.key)}.${k}" value="${esc(d[k] ?? '')}" aria-label="${d.title}${{ no: '編號', date: '日期', expires: '到期日', link: '連結' }[k]}"${off}>`;
  const open = list.filter((d) => d.state !== 'ok').length;
  const use = p.skus.map((x) => E.baseline(p, x.sku)).filter((x) => x && x.status !== 'draft').map((x) => ({ x, n: E.documents(p, x).filter((d) => d.state !== 'ok').length })).filter((r) => r.n);
  return `${head('佐證文件', '依方案列出材質證明、測試報告、技術文件與符合性聲明，並標示缺件與過期項目。這裡登錄編號與存放位置，檔案留在公司原有的文件系統。', `<label class="field wide">方案<select data-set="doc" data-key="doc">${opts(schemeOptions(p.schemes), s.id)}</select></label>`)}
  <section class="block"><div class="figure-title"><h2>${open ? `還有 ${open} 份待處理` : '文件已備齊'}</h2><button class="btn" data-do="docIndex">匯出文件清單（.xlsx）</button></div>
  ${table(['文件', '編號', '日期', '到期日', '存放位置或連結', '狀態'], list.map((d) => `<tr><td class="wrap">${d.title}${d.article ? `　<small class="muted">${d.article}</small>` : ''}${d.key.startsWith('item:') ? `<br><small class="muted">${esc(d.scope)}</small>` : ''}</td><td>${field(d, 'no')}</td><td>${field(d, 'date', 'date')}</td><td>${field(d, 'expires', 'date')}</td><td>${field(d, 'link', 'text', 180)}</td><td>${doneTag(d)}</td></tr>`), 'edit')}
  ${s.status === 'approved' ? '<p class="small muted under">核准版本會保留核准當時的文件編號。之後補登的文件，從下一個核准版本起適用。</p>' : ''}</section>
  ${use.length ? `<section class="block"><h2>使用中方案的缺件</h2>${table(['品項', '方案', ['待處理', 'num'], ''], use.slice(0, 100).map(({ x, n }) => `<tr><td>${esc(E.skuOf(p, x.sku).name)}</td><td>${esc(x.name)}</td><td class="num">${n} 份</td><td><button class="btn quiet" data-do="doc" data-id="${esc(x.id)}">處理</button></td></tr>`))}</section>` : ''}`;
};

// ------------------------------------------------------------------ data
page.erp = () => {
  const p = S.project, approved = p.schemes.filter((s) => s.status === 'approved');
  return `${head('ERP 匯入匯出')}<div class="two"><section class="block"><h2>匯入</h2><p>下載 Excel 範本，填入料號主檔、包裝 BOM、外箱規格及材質，也可加上出貨批號與佐證文件。${S.team ? '匯入後以檔案內容取代目前的品項與方案，核准版本與已登錄的批號會保留。' : '匯入後會取代目前的資料。'}</p>
      <div class="stack"><button class="btn" data-do="template">下載範本（.xlsx）</button>${canEdit() ? '<label class="btn primary">選取填好的檔案<input class="sr" type="file" accept=".xlsx" data-file="import"></label>' : '<p class="small muted">你的角色只能檢視與匯出。</p>'}${S.error ? `<p class="error" role="alert">${esc(S.error)}</p>` : ''}</div></section>
    <section class="block"><h2>匯出</h2><div class="stack"><button class="btn" data-do="csv"${approved.length ? '' : ' disabled'}>ERP 寫回用 CSV（${n0(approved.length)} 個已核准方案）</button><button class="btn" data-do="all"${p.skus.length ? '' : ' disabled'}>全部試算資料（.xlsx）</button>
      ${p.schemes.length ? `<label class="field">客戶包材資料表<select data-set="customer" data-key="customer">${opts(schemeOptions(p.schemes), S.customer)}</select></label><button class="btn" data-do="customerSheet">下載客戶包材資料表（.xlsx）</button>` : ''}</div></section></div>
  <section class="block"><h2>與 ERP 交換的資料</h2>${table(['ERP 資料', '交換欄位', 'PackFit 用途', '方向'], [['料號主檔', '料號、品名、產品尺寸、重量', '建立新品並試排箱型', '匯入'], ['包材主檔', '包材料號、材質、單重、供應商、單價', '彙總重量、檢核材質並計算包材費', '匯入'], ['包裝 BOM', '品號、包材料號、用量、版本、生效日', '寫回核准版本，供採購與出貨取用', '匯出'], ['出貨單', '批號、料號、出貨日、數量', '對應出貨批次與當時的包裝版本', '匯入']].map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`))}</section>`;
};

page.settings = () => {
  const p = S.project, off = edit(), rules = E.rulesOf(p), label = (t) => (t ? ` aria-label="${esc(t)}"` : '');
  const num = (path, v, t) => `<input type="number" min="0" step="any" data-cfg="${path}" data-key="${path}" value="${v}"${label(t)}${off}>`;
  const text = (path, v, t) => `<input type="text" style="--w:130px" data-cfg="${path}" data-key="${path}" value="${esc(v)}"${label(t)}${off}>`;
  const box = (path, v, t) => `<input type="checkbox" data-cfg="${path}" data-key="${path}"${v ? ' checked' : ''}${label(t)}${off}>`;
  const rule = (k, t) => `<label class="field">${t}（%）<input type="number" min="1" max="100" step="any" data-rule="${k}" data-key="rule.${k}" value="${+(rules[k] * 100).toFixed(2)}"${off}></label>`;
  const drop = (what, i, name) => (canEdit() ? `<button class="btn quiet" data-do="${what}" data-i="${i}" aria-label="刪除 ${esc(name)}">刪除</button>` : '');
  return `${head('參數與費率', '修改後，所有方案會立即重新計算。已核准的版本保留核准當時的參數。')}
  <section class="block first"><h2>運費與系統費用</h2><div class="row"><label class="field">每 40 呎櫃海運費（元）${num('freight.container', p.freight.container)}</label><label class="field">每櫃可用體積（立方公尺）${num('freight.m3', p.freight.m3)}</label>
    <label class="field">年度訂閱費（元）${num('fees.subscription', p.fees.subscription)}</label><label class="field">首次建置費（元）${num('fees.setup', p.fees.setup)}</label></div></section>
  <section class="block"><h2>檢核門檻</h2><p>法規或公司標準調整時，在這裡更新版本與數值。</p><div class="row"><label class="field">規則版本<input type="text" data-rule="version" data-key="rule.version" value="${esc(rules.version)}"${off}></label>${rule('maxVoid', '空隙率上限')}${rule('targetVoid', '混裝目標空隙率')}${rule('recyclableScreen', '可回收占比內部門檻')}</div></section>
  <section class="block"><h2>品項</h2>${table(['料號', '品名', ['每年輸歐（台）', 'num'], '須直立', '上方不壓貨', '食品接觸', ''], p.skus.slice(0, S.shown).map((s, i) => `<tr><td>${esc(s.sku)}</td><td>${text(`skus.${i}.name`, s.name, `${s.sku} 品名`)}</td><td>${num(`skus.${i}.annual`, s.annual, `${s.sku} 每年輸歐`)}</td><td>${box(`skus.${i}.upright`, s.upright, `${s.sku} 須直立`)}</td><td>${box(`skus.${i}.topClear`, s.topClear, `${s.sku} 上方不壓貨`)}</td><td>${box(`skus.${i}.food`, s.food, `${s.sku} 食品接觸`)}</td><td>${drop('dropSku', i, s.name)}</td></tr>`), 'edit')}
    ${p.skus.length > S.shown ? `<p class="under"><button class="btn" data-do="more">再顯示 50 筆（共 ${n0(p.skus.length)} 筆）</button></p>` : ''}${canEdit() ? '<p class="under"><button class="btn" data-do="addSku">新增品項</button></p>' : ''}</section>
  <section class="block"><h2>外箱規格</h2><p>勾選「專用」的外箱只給指定方案使用，不列入混裝訂單的候選。</p>${table(['代碼', '名稱', ['長', 'num'], ['寬', 'num'], ['高', 'num'], ['重量（公克）', 'num'], ['單價（元）', 'num'], '專用', ''], p.cartons.map((c, i) => `<tr><td>${esc(c.code)}</td><td>${text(`cartons.${i}.name`, c.name, `${c.code} 名稱`)}</td>${['l', 'w', 'h'].map((k) => `<td>${num(`cartons.${i}.size.${k}`, c.size[k], `${c.code} ${{ l: '長', w: '寬', h: '高' }[k]}`)}</td>`).join('')}<td>${num(`cartons.${i}.weight`, c.weight, `${c.code} 重量`)}</td><td>${num(`cartons.${i}.cost`, c.cost, `${c.code} 單價`)}</td><td>${box(`cartons.${i}.custom`, c.custom, `${c.code} 專用`)}</td><td>${drop('dropCarton', i, c.name)}</td></tr>`), 'edit')}
    ${canEdit() ? '<p class="under"><button class="btn" data-do="addCarton">新增外箱</button></p>' : ''}</section>
  <section class="block"><h2>材質</h2>${table(['代碼', '名稱', '類別', '可回收', ['EPR 費率（元／公斤）', 'num'], ''], p.materials.map((m, i) => `<tr><td>${esc(m.code)}</td><td>${text(`materials.${i}.name`, m.name, `${m.code} 名稱`)}</td><td><select data-cfg="materials.${i}.family" data-key="materials.${i}.family" aria-label="${esc(m.code)} 類別"${off}>${opts([...Object.entries(E.FAMILIES), ...(E.FAMILIES[m.family] ? [] : [[m.family, m.family]])], m.family)}</select></td><td>${box(`materials.${i}.recyclable`, m.recyclable, `${m.code} 可回收`)}</td><td>${num(`materials.${i}.epr`, m.epr, `${m.code} EPR 費率`)}</td><td>${drop('dropMaterial', i, m.name)}</td></tr>`), 'edit')}
    ${canEdit() ? '<p class="under"><button class="btn" data-do="addMaterial">新增材質</button></p>' : ''}</section>
  ${p.sample ? `<section class="block"><h2>情境資料的來源</h2><p>A 公司是虛構個案，數值依企業與官方公開資料設定或核對。彩盒單價、年出貨量與建置費為團隊設定。</p>${table(['參數', '本站設定', '公開資料', '來源'], SOURCES.map(([k, v, t, name, url]) => `<tr><td>${k}</td><td class="wrap">${v}</td><td class="wrap">${t}</td><td class="wrap"><a href="${url}" target="_blank" rel="noopener noreferrer">${name}</a></td></tr>`), 'sources')}</section>` : ''}`;
};

/** `remote` = { audit, revisions } once loaded for a company; undefined while loading. */
page.history = (remote) => {
  if (!S.team) {
    const log = S.project.log;
    return `${head('操作紀錄', '試用資料存在這台電腦的瀏覽器。')}<section class="block first">${log.length ? table(['時間', '內容'], log.slice(0, 200).map((x) => `<tr><td>${zhTime(x.time)}</td><td class="wrap">${esc(x.text)}</td></tr>`)) : '<p class="empty">核准方案、修改 BOM 或匯入資料後，會記錄在這裡。</p>'}</section>`;
  }
  if (!remote) return `${head('操作紀錄')}<div class="block">${skeleton('正在讀取操作紀錄')}</div>`;
  return `${head('操作紀錄', '由伺服器記錄時間與帳號，任何角色都不能修改或刪除。')}<section class="block first"><h2>紀錄</h2>${table(['時間', '帳號', '內容'], remote.audit.map((x) => `<tr><td>${zhTime(x.at)}</td><td>${esc(x.email)}</td><td class="wrap">${esc(x.text)}</td></tr>`))}</section>
  <section class="block"><h2>歷史版本</h2><p>保留最近 100 次儲存，同一人十分鐘內的修改合併為一筆。還原時，核准版本與出貨批號維持現況。</p>${table(['儲存時間', '帳號', ''], remote.revisions.map((r, i) => `<tr><td>${zhTime(r.saved_at)}</td><td>${esc(r.saved_email)}</td><td>${i === 0 ? '目前版本' : canEdit() ? `<button class="btn quiet" data-do="restore" data-id="${r.revision}">還原</button>` : ''}</td></tr>`))}</section>`;
};

page.members = (remote) => {
  if (!S.team) return head('成員與權限') + '<div class="block empty">登入公司帳號後，可以邀請同事並設定權限。</div>';
  if (!remote) return `${head('成員與權限')}<div class="block">${skeleton('正在讀取成員', 3)}</div>`;
  const me = user()?.id, roles = Object.entries(ROLES);
  return `${head('成員與權限', '', isAdmin() ? '<button class="btn primary" data-do="invite">邀請成員</button>' : '')}
  <section class="block first"><h2>成員</h2>${table(['帳號', '角色', '加入時間', ''], remote.members.map((m) => `<tr><td>${esc(m.email)}${m.user_id === me ? '（你）' : ''}</td><td>${isAdmin() ? `<select data-role="${m.user_id}" aria-label="${esc(m.email)} 的角色">${opts(roles, m.role)}</select>` : ROLES[m.role]}</td><td>${zhTime(m.joined_at)}</td>
    <td>${isAdmin() || m.user_id === me ? `<button class="btn quiet" data-do="removeMember" data-id="${m.user_id}" data-email="${esc(m.email)}">${m.user_id === me ? '離開公司' : '移除'}</button>` : ''}</td></tr>`))}</section>
  ${isAdmin() && remote.invites.length ? `<section class="block"><h2>等待加入</h2><p>請對方用受邀的信箱在這個網站建立帳號，驗證信箱後登入就會自動加入。</p>${table(['信箱', '角色', '邀請時間', ''], remote.invites.map((i) => `<tr><td>${esc(i.email)}</td><td>${ROLES[i.role]}</td><td>${zhTime(i.created_at)}</td><td><button class="btn quiet" data-do="cancelInvite" data-id="${esc(i.email)}">取消邀請</button></td></tr>`))}</section>` : ''}
  <section class="block"><h2>角色能做的事</h2>${table(['', ...roles.map((r) => r[1])], [['檢視、試排、查批號與匯出', 1, 1, 1, 1], ['修改 BOM、參數、文件與批號，匯入 Excel', 1, 1, 1, 0], ['核准包裝版本', 1, 1, 0, 0], ['邀請、移除成員與變更角色', 1, 0, 0, 0]].map((r) => `<tr><td>${r[0]}</td>${r.slice(1).map((v) => `<td>${v ? '可以' : '<span class="muted">不行</span>'}</td>`).join('')}</tr>`))}</section>
  ${isAdmin() ? '<section class="block"><h2>刪除公司資料</h2><p>刪除後，品項、核准版本、批號與紀錄都無法復原。請先到「ERP 匯入匯出」下載全部資料。</p><p class="under"><button class="btn danger" data-do="deleteOrg">刪除公司工作區</button></p></section>' : ''}`;
};
