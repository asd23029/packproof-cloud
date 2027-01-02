// Plays the same story in the JavaScript version (commit 8b9380a) and in the Blood version and compares
// what a person gets after every step: page, dialogs, drawings, notices, files and what the browser keeps.
//   node test/pages.mjs [part ...]        Parts: start, trial, phone, files, company, camera.
import { createRequire } from 'node:module';
import { execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import os from 'node:os';

const here = path.join(path.dirname(fileURLToPath(import.meta.url)), '..'), old = path.join(os.tmpdir(), 'packfit-8b9380a');
if (!existsSync(path.join(old, 'web'))) { mkdirSync(old, { recursive: true }); execFileSync('tar', ['x', '-C', old], { input: execFileSync('git', ['-C', here, 'archive', '8b9380a'], { maxBuffer: 1 << 28 }) }); }
const require = createRequire(import.meta.url);
let playwright; try { playwright = require('playwright'); } catch { playwright = require(execFileSync('npm', ['root', '-g']).toString().trim() + '/playwright'); }

/** Runs in the page. Blanks between tags, ids of dialogs and the names of two hooks for the script say nothing to a person. */
function page_state() {
  const tidy = (html) => html.replace(/\s+/g, ' ').replace(/ ?(<[^>]*>) ?/g, '$1').replace(/ data-do="menu"| data-menu(="")?/g, '').replace(/(data-do="shoot")( data-id="\w+")?/g, '$1').replace(/<i class="(ripple|beam)"[^>]*><\/i>/g, '')
    .replace(/(id|aria-labelledby|aria-describedby)="(dialog-title|problem|ask\d+-(title|problem))"/g, '$1').replace(/ type="submit"/g, '').replace(/ style="width: 0px; height: 0px;"/g, '').replace(/<canvas([^>]*)>/g, (m, a) => `<canvas${a.replace(/ (width|height|id|role|tabindex|aria-label)="[^"]*"/g, '')}>`).replace(/<button([^>]*)>/g, (m, a) => `<button${a.match(/[\w-]+(="[^"]*")?/g)?.sort().join(' ') ?? ''}>`);
  const drawing = (c) => { const s = document.createElement('canvas'); s.width = s.height = 24; const p = s.getContext('2d'); if (c.width && c.height) p.drawImage(c, 0, 0, 24, 24); const px = p.getImageData(0, 0, 24, 24).data; return [c.getAttribute('aria-label'), ...px.map((v, i) => (i % 4 < 3 ? (v * px[i - (i % 4) + 3]) / 255 : v))]; };
  const values = (r) => [...r.querySelectorAll('input:not([type=file]),select')].map((i) => `${i.dataset.key ?? i.name ?? ''}=${i.type === 'checkbox' || i.type === 'radio' ? i.checked : i.value}${i.disabled ? ' off' : ''}`);
  const kept = {};
  for (const [k, v] of Object.entries(localStorage)) if (k !== 'packfit-session') kept[k] = v;
  const el = document.activeElement;
  return {
    title: document.title, hash: location.hash, page: tidy(document.getElementById('app').innerHTML), dialogs: [...document.querySelectorAll('dialog')].map((d) => tidy(d.innerHTML)),
    values: [...values(document.getElementById('app')), ...[...document.querySelectorAll('dialog')].flatMap(values)], toast: document.getElementById('toast').classList.contains('on') ? document.getElementById('toast').textContent : '',
    focus: el === document.body ? '' : `${el.tagName} ${el.dataset?.key ?? el.dataset?.do ?? (el.hasAttribute('data-menu') ? 'menu' : null) ?? el.name ?? (el.id === 'camera' ? '' : el.id) ?? ''} ${el.value ?? ''}`, drawings: [...document.querySelectorAll('canvas')].map(drawing), kept, theme: document.documentElement.dataset.theme ?? 'dark',
  };
}
const same = (a, b, at = '') => {
  if (at === '.drawings') {                                              // the coordinates are rounded to a hundredth of a pixel, so edges may differ by a shade
    if (a.length !== b.length) return `${at}.length`;
    for (let i = 0; i < a.length; i++) { if (a[i][0] !== b[i][0]) return `${at}.${i}.0`; let off = 0; for (let k = 1; k < a[i].length; k++) off += Math.abs(a[i][k] - b[i][k]); if (off / a[i].length > 1) return `${at}.${i}`; }
    return true;
  }
  if (a && b && typeof a === 'object' && typeof b === 'object') { for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) { const r = same(a[k], b[k], `${at}.${k}`); if (r !== true) return r; } return true; }
  return a === b || at;
};
const dig = (o, at) => at.split('.').slice(1).reduce((x, k) => x?.[k], o);
const json = (s) => { try { return JSON.parse(s); } catch { return s; } };

const click = (s) => async (p) => p.locator(s).first().click();
const go = (tab) => async (p) => { await p.evaluate((h) => { location.hash = h; }, `#/${tab}`); await p.waitForTimeout(60); };
const pick = (s, v) => async (p) => p.locator(s).first().selectOption(v);
const fill = (s, v) => async (p) => { const l = p.locator(s).first(); await l.fill(v); await l.blur(); };
const all = (...steps) => async (p) => { for (const s of steps) await s(p); };
const pause = (ms) => async (p) => p.waitForTimeout(ms);
const tap = (x, y) => async (p) => { const b = await p.locator('.shoot canvas').boundingBox(); await p.mouse.click(b.x + b.width * x, b.y + b.height * y); await p.waitForTimeout(40); };
const book = (p) => ({ name: '資料.xlsx', mimeType: '', buffer: p.saved.find((f) => f[0].includes('全部資料'))[1] });

const yes = click('dialog [value=yes]'), no = click('dialog [value=no]');
const upload = (s, files) => async (p) => p.locator(s).first().setInputFiles(typeof files === 'function' ? files(p) : files);

const TABS = ['dashboard', 'schemes', 'bom', 'orders', 'impact', 'batches', 'documents', 'erp', 'settings', 'history'];
const dims = (name, l, w, h) => all(fill(`dialog [name=${name}_l]`, l), fill(`dialog [name=${name}_w]`, w), fill(`dialog [name=${name}_h]`, h));
const stories = {
  start: [
    ['opens', async () => {}], ['order 2', click('[data-set=startOrder][value="1"]')], ['order 3', click('[data-set=startOrder][value="2"]')], ['first order', click('[data-set=startOrder][value="0"]')],
    ['typed numbers', async (p) => { await p.locator('[data-line]').first().fill('9'); await p.waitForTimeout(400); }], ['left the field', async (p) => p.locator('[data-line]').first().blur()],
    ['nothing at all', async (p) => { for (const l of await p.locator('[data-line]').all()) { await l.fill('0'); await l.blur(); } }], ['too heavy', fill('[data-line]', '999')], ['as it was', click('[data-do=resetLines]')],
    ['which carton', click('[data-do=step]')], ['another carton', click('[data-set=startBox]:not(:disabled):not(:checked)')], ['answer', click('[data-do=step][data-id="2"]')], ['back', click('[data-do=step][data-id="1"]')], ['answer again', click('[data-do=step][data-id="2"]')],
    ['sign-in page', click('[data-do=toLogin]')], ['wrong password', all(fill('[name=password]', 'nope'), click('.auth button.primary'))], ['a company account without a server', all(fill('[name=email]', 'someone@example.com'), fill('[name=password]', 'x'), click('.auth button.primary'))],
    ['home', click('[data-do=home]')], ['typed order comes along', all(click('[data-do=step][data-id="1"]'), click('[data-do=step][data-id="0"]'), fill('[data-line]', '3'), click('[data-do=begin]'), async (p) => p.waitForTimeout(100))], ['orders', go('orders')],
    ['leave', click('[data-do=leave]')], ['demo account', all(click('[data-do=toLogin]'), click('.auth button.primary'), async (p) => p.waitForTimeout(100))], ['leave the demo', click('[data-do=leave]')],
  ],
  trial: [
    ['begin', all(click('[data-do=begin]'), async (p) => p.waitForTimeout(100))], ...TABS.map((t) => [t, go(t)]),
    ['light', click('[data-do=theme]')], ['schemes', go('schemes')], ['dark', click('[data-do=theme]')], ['another item', async (p) => p.locator('[data-set=sku]').selectOption({ index: 1 })], ['first item', async (p) => p.locator('[data-set=sku]').selectOption({ index: 0 })],
    ['another scheme', click('[data-set=view]:not(:checked)')], ['freight per lot', click('[data-set=plan][value=lot]')], ['freight rate', async (p) => p.locator('[data-set=rate]:not(:checked)').last().click({ force: true })], ['full again', click('[data-set=plan][value=full]')],
    ['loaded boxes', async (p) => { if (await p.locator('[data-load]').count()) await p.locator('[data-load]').fill('3'); }], ['turned', async (p) => { const c = p.locator('canvas').first(); if (await c.count()) { await c.focus(); for (const k of ['ArrowLeft', 'ArrowLeft', 'ArrowUp']) await p.keyboard.press(k); } }],
    ['duplicate', click('[data-do=duplicate]')], ['drop test', click('[data-set=dropTest]')], ['approve?', async (p) => { if (await p.locator('[data-do=approve]:not(:disabled)').count()) await click('[data-do=approve]')(p); }], ['no', async (p) => { if (await p.locator('dialog').count()) await no(p); }],
    ['approved', async (p) => { if (await p.locator('[data-do=approve]:not(:disabled)').count()) { await click('[data-do=approve]')(p); await fill('dialog [name=note]', '通過 <b>測試</b>')(p); await yes(p); } }],
    ['duplicate once more', click('[data-do=duplicate]')], ['own carton', all(fill('#units', '6'), click('[data-do=design]'))], ['remove it', all(click('[data-do=remove]'), yes)], ['edit the BOM', all(click('[data-set=view]'), click('[data-do=editBom]'), async (p) => p.waitForTimeout(80))],
    ['name', fill('[data-bom=name]', '新名稱')], ['length', fill('[data-bom="box.l"]', '41.5')], ['no length', fill('[data-bom="box.l"]', '0')], ['weight', fill('[data-bom="c.0.weight"]', '123')], ['same weight', fill('[data-bom="c.0.weight"]', '123')], ['supplier', fill('[data-bom="c.0.supplier"]', ' 供應商甲 ')],
    ['carton', async (p) => p.locator('[data-bom=carton]').selectOption({ index: 1 })], ['new line', click('[data-do=addLine]')], ['its layer', async (p) => p.locator('[data-bom$=".layer"]').last().selectOption({ index: 1 })], ['line gone', async (p) => p.locator('[data-do=dropLine]').last().click()],
    ['orders', go('orders')], ['preset', async (p) => p.locator('[data-set=order]').nth(1).check({ force: true })], ['quantity', fill('[data-qty]', '5')], ['too many', fill('[data-qty]', '5000')], ['fewer', fill('[data-qty]', '2')], ['one more item', async (p) => { const s = p.locator('[data-set=addLineItem]'); if (await s.count()) await s.selectOption({ index: 1 }); }], ['other carton', async (p) => p.locator('[data-set=fixed]').selectOption({ index: 0 })],
    ['impact', go('impact')], ['example', click('[data-do=example]')], ['cost', fill('[data-impact=cost]', '8')], ['a wrong cost', fill('[data-impact=cost]', '-1')], ['undo', click('[data-do=undo]')], ['again', click('[data-do=example]')], ['apply', click('[data-do=apply]')],
    ['documents', go('documents')], ['number', fill('[data-field=no]', 'DOC-1')], ['expiry', fill('[data-field=expires]', '2026-01-01')], ['link', fill('[data-field=link]', 'folder/a')],
    ['batches', go('batches')], ['new batch', click('[data-do=addBatch]')], ['batch in', all(fill('dialog [name=no]', 'X1'), fill('dialog [name=qty]', '30'), fill('dialog [name=customer]', 'ACME & Co'), yes)], ['same batch', all(click('[data-do=addBatch]'), fill('dialog [name=no]', 'X1'), fill('dialog [name=qty]', '30'), yes, async (p) => p.waitForTimeout(50))], ['closed', no], ['search', async (p) => { await p.locator('[data-find]').fill('x1'); await p.waitForTimeout(300); }], ['batch gone', all(click('[data-do=dropBatch]'), yes)],
    ['settings', go('settings')], ['rate', fill('[data-cfg="freight.container"]', '81234')], ['tick', click('[data-cfg="skus.0.upright"]')], ['carton height', fill('[data-cfg="cartons.0.size.h"]', '39')], ['rule', fill('[data-rule=maxVoid]', '45')], ['a wrong rule', fill('[data-rule=maxVoid]', '450')], ['gross', fill('[data-rule=maxGross]', '20')], ['version', fill('[data-rule=version]', 'R2')],
    ['new carton', click('[data-do=addCarton]')], ['carton in use', click('[data-do=dropCarton]')], ['its removal', async (p) => p.locator('[data-do=dropCarton]').last().click()], ['new material', click('[data-do=addMaterial]')], ['material in use', click('[data-do=dropMaterial]')], ['material gone', async (p) => p.locator('[data-do=dropMaterial]').last().click()],
    ['new item', click('[data-do=addSku]')], ['too small a box', all(fill('dialog [name=sku]', 'N-1'), fill('dialog [name=name]', '新<貨>'), dims('size', '30', '20', '10'), dims('box', '28', '22', '12'), yes, async (p) => p.waitForTimeout(50))], ['item in', all(dims('box', '32', '22', '12'), click('dialog [name=upright]'), yes, async (p) => p.waitForTimeout(80))],
    ['settings again', go('settings')], ['item used', click('[data-do=dropSku]')], ['item gone', all(async (p) => p.locator('[data-do=dropSku]').last().click(), yes)], ['history', go('history')],
    ['batch case', all(go('batches'), click('[data-do=linerCase]'), yes)], ['documents of it', go('documents')], ['dashboard', go('dashboard')], ['filter', async (p) => p.locator('[data-set=status]').selectOption({ index: 1 })], ['nothing found', async (p) => { await p.locator('[data-find]').fill('zzz'); await p.waitForTimeout(300); }], ['clear', async (p) => { if (await p.locator('[data-do=clearFilter]').count()) await click('[data-do=clearFilter]')(p); }],
    ['reset', all(click('[data-do=reset]'), yes)], ['leave', click('[data-do=leave]')],
  ],
  phone: [
    ['begin', all(click('[data-do=begin]'), pause(100))], ['menu', click('.btn.menu')], ['a page', all(click('nav a[href="#/orders"]'), pause(80))], ['menu again', click('.btn.menu')], ['away by key', async (p) => p.keyboard.press('Escape')], ['once more', click('.btn.menu')], ['away by touch', async (p) => p.mouse.click(200, 800)], ['light', all(click('.btn.menu'), click('[data-do=theme]'))],
  ],
  files: [
    ['begin', all(click('[data-do=begin]'), pause(100))], ['backup', all(click('[data-do=saveFile]'), pause(200))], ['exchange page', go('erp')], ['template', click('[data-do=template]')], ['everything', click('[data-do=all]')], ['write-back', click('[data-do=csv]')],
    ['customer', all(async (p) => p.locator('[data-set=customer]').selectOption({ index: 2 }), click('[data-do=customerSheet]'))], ['approved sheets', all(go('batches'), click('[data-do=linerCase]'), yes, click('[data-do=batchSheet]'))], ['a version', all(go('schemes'), click('[data-do=sheetOf]'))],
    ['document list', all(go('documents'), click('[data-do=docIndex]'))], ['not a workbook', all(go('erp'), upload('[data-file=import]', { name: 'x.xlsx', mimeType: '', buffer: Buffer.from('hello') }), pause(200))], ['import?', all(upload('[data-file=import]', book), pause(300))], ['not now', no], ['import', all(upload('[data-file=import]', book), pause(300), yes, pause(100))],
    ['imported schemes', go('schemes')], ['a wrong backup', all(upload('[data-file=project]', { name: 'b.json', mimeType: '', buffer: Buffer.from('{"skus":1}') }), pause(150))], ['the backup', all(upload('[data-file=project]', (p) => ({ name: '備份 1.json', mimeType: '', buffer: p.saved[0][1] })), pause(200))],
    ['leave', click('[data-do=leave]')], ['carry on', all(click('[data-id=kept]'), pause(100))], ['leave again', click('[data-do=leave]')], ['start over?', all(click('[data-do=step]'), click('[data-do=step][data-id="2"]'), click('[data-id=demo]'))], ['start over', all(yes, pause(100))],
  ],
  camera: [
    ['open', all(click('[data-do=shootMine]'), pause(900))], ['close', click('[data-cam=close]')], ['sample', all(click('[data-do=shootMine]'), pause(700), click('[data-cam=sample]'), pause(1800))], ['a mark by keyboard', async (p) => { await p.locator('.shoot canvas').focus(); for (const k of ['Enter', 'ArrowRight', 'Shift+ArrowDown', 'ArrowLeft']) await p.keyboard.press(k); await p.waitForTimeout(100); }],
    ['a mark by hand', async (p) => { const b = await p.locator('.shoot canvas').boundingBox(), m = await p.evaluate(async () => (await (await fetch('img/sample.json')).json())), i = { w: 1600, h: 1200 }; await p.mouse.move(b.x + b.width / 2, b.y + b.height / 2); await p.mouse.down(); await p.mouse.move(b.x + b.width / 2 + 9, b.y + b.height / 2 + 5); await p.mouse.up(); await p.waitForTimeout(100); void m; void i; }],
    ['use it', click('[data-cam=use]')], ['more pieces', fill('[data-set=mineQty]', '9')], ['next', click('[data-do=step]')], ['answer', click('[data-do=step][data-id="2"]')], ['a photo of my own', all(click('[data-do=step][data-id="1"]'), click('[data-do=step][data-id="0"]'), click('[data-do=shootMine]'), pause(700), upload('[data-pick]', path.join(old, 'web/img/sample.jpg')), pause(900))],
    ['one corner', tap(0.3, 0.6)], ['held down', async (p) => { const b = await p.locator('.shoot canvas').boundingBox(); await p.mouse.move(b.x + b.width * 0.6, b.y + b.height * 0.6); await p.mouse.down(); await p.mouse.move(b.x + b.width * 0.62, b.y + b.height * 0.61); }], ['let go', async (p) => p.mouse.up()], ['undo', click('[data-cam=undo]')], ['three more', all(tap(0.5, 0.75), tap(0.7, 0.6), tap(0.5, 0.5))], ['cursor', async (p) => { await p.locator('.shoot canvas').focus(); for (const k of ['ArrowRight', 'ArrowUp', 'Enter']) await p.keyboard.press(k); }], ['box corners', all(tap(0.4, 0.45), tap(0.6, 0.42))], ['last corner', all(tap(0.5, 0.2), pause(700))],
    ['not a picture', all(click('[data-cam=again]'), pause(500), upload('[data-pick]', { name: 'x.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('no') }), pause(500))], ['closed by key', async (p) => p.keyboard.press('Escape')],
    ['into the system', all(click('[data-do=step]'), click('[data-do=step][data-id="2"]'), click('[data-id=mine]'), pause(100))], ['one more', all(click('[data-do=shootItem]'), pause(600), click('[data-cam=sample]'), pause(1700), click('[data-cam=use]'))], ['its number is taken', all(fill('dialog [name=sku]', 'P-1'), fill('dialog [name=name]', '紙盒'), yes)], ['in', all(fill('dialog [name=sku]', 'P-9'), yes)],
    ['a box', all(go('bom'), click('[data-do=shootBox]'), pause(600), click('[data-cam=sample]'), pause(1700), click('[data-cam=use]'))], ['in a dialog', all(go('settings'), click('[data-do=addSku]'), click('dialog [data-do=shoot]'), pause(600), click('[data-cam=sample]'), pause(1700), click('[data-cam=use]'))], ['dialog closed', no],
  ],
  company: [
    ['create an account', all(click('[data-do=toLogin]'), click('[data-id=signup]'))], ['account', all(fill('[name=email]', 'boss@example.com'), fill('[name=password]', 'long-enough-1'), click('.auth button.primary'), pause(500))],
    ['company', all(fill('[name=name]', '甲 & 乙公司'), pick('[name=seed]', 'demo'), click('form .btn'), pause(900))], ['change', all(go('bom'), fill('[data-bom=name]', '改過的名稱'), pause(50))], ['saved', pause(1400)], ['approve', all(go('schemes'), click('[data-do=duplicate]'), click('[data-set=dropTest]'), async (p) => { if (await p.locator('[data-do=approve]:not(:disabled)').count()) { await click('[data-do=approve]')(p); await yes(p); } }, pause(700))],
    ['history', all(go('history'), pause(700))], ['members', all(go('members'), pause(500))], ['invite', all(click('[data-do=invite]'), fill('dialog [name=email]', 'looker@example.com'), pick('dialog [name=role]', 'viewer'), yes, pause(600))], ['invite oneself', all(click('[data-do=invite]'), fill('dialog [name=email]', 'boss@example.com'), yes, pause(400))], ['no', no],
    ['no connection', all(go('settings'), async (p) => p.context().setOffline(true), fill('[data-cfg="freight.container"]', '70000'), pause(1300))], ['offline leave?', all(click('[data-do=leave]'), pause(100))], ['stay', no], ['back online', all(async (p) => p.context().setOffline(false), pause(900))],
    ['token ran out', all(async (p) => p.server.kill('SIGUSR2'), pause(100), fill('[data-cfg="freight.container"]', '71000'), pause(1500))],
    ['session over', all(async (p) => { await p.evaluate(() => { const s = JSON.parse(localStorage.getItem('packfit-session')); localStorage.setItem('packfit-session', JSON.stringify({ ...s, refresh: 'gone' })); }); p.server.kill('SIGUSR2'); }, pause(100), fill('[data-cfg="freight.container"]', '72000'), pause(1500))],
    ['wrong password', all(fill('dialog [name=email]', 'boss@example.com'), fill('dialog [name=password]', 'x'), yes, pause(400))], ['right password', all(fill('dialog [name=password]', 'long-enough-1'), yes, pause(900))],
    ['a colleague saves first', all(async (p) => { const o = p.other = await p.context().newPage(); await o.goto(p.url().split('#')[0]); await o.waitForSelector('.frame'); await go('settings')(o); await fill('[data-cfg="freight.m3"]', '60')(o); await o.waitForTimeout(1500); }, async (p) => { await p.route('**/packfit_documents*revision,saved_email*', (r) => r.abort()); await fill('[data-cfg="freight.container"]', '73000')(p); await p.waitForTimeout(1600); })], ['my draft', all(yes, pause(200))], ['quiet again', all(async (p) => { await p.unroute('**/packfit_documents*revision,saved_email*'); await p.other.close(); await p.bringToFront(); }, pause(300))],
    ['closed too early', all(fill('[data-cfg="freight.container"]', '74000'), async (p) => { await p.reload(); await p.waitForSelector('.frame'); await p.waitForTimeout(1500); })], ['it was kept', go('settings')],
    ['older version', all(go('history'), pause(600), async (p) => p.locator('[data-do=restore]').last().click())], ['restored', all(yes, pause(1300))], ['delete?', all(go('members'), pause(500), click('[data-do=deleteOrg]'), fill('dialog [name=name]', 'x'), yes, pause(300))], ['not yet', no],
    ['leave', all(click('[data-do=leave]'), pause(600))], ['sign out', all(click('[data-do=signOut]'), pause(200))], ['colleague', all(click('[data-id=signup]'), fill('[name=email]', 'looker@example.com'), fill('[name=password]', 'long-enough-2'), click('.auth button.primary'), pause(1000))], ...['schemes', 'bom', 'orders', 'documents', 'settings', 'members'].map((t) => [`${t} to look at`, all(go(t), pause(300))]),
    ['a viewer cannot', all(go('schemes'), async (p) => p.locator('[data-set=plan]:not(:checked)').click({ force: true }))], ['out', all(click('[data-do=leave]'), pause(500), click('[data-do=signOut]'), pause(100))], ['boss again', all(fill('[name=email]', 'boss@example.com'), fill('[name=password]', 'long-enough-1'), click('.auth button.primary'), pause(1000))], ['the colleague goes', all(go('members'), pause(500), async (p) => p.locator('[data-do=removeMember]').last().click(), yes, pause(600))],
    ['gone', all(click('[data-do=deleteOrg]'), fill('dialog [name=name]', '甲 & 乙公司'), yes, pause(700))], ['empty company', all(fill('[name=name]', '空的'), click('form .btn'), pause(800))], ['nothing in it', go('schemes')],
  ],
};

const serve = (web, port) => new Promise((ok, no2) => { const c = spawn(process.execPath, [path.join(here, 'test/devserver.mjs'), String(port), web], { stdio: ['ignore', 'pipe', 'inherit'] }); c.stdout.on('data', (d) => { if (String(d).includes('http')) ok(c); }); c.on('exit', no2); });
const picked = process.argv.slice(2), browser = await playwright.chromium.launch({ env: { ...process.env, LANG: 'C.UTF-8', LC_ALL: 'C.UTF-8' } });
let bad = 0, count = 0;
const port = 20000 + 2 * (process.pid % 20000);
const names = Object.keys(stories).filter((n) => !picked.length || picked.includes(n));
const servers = await Promise.all([serve(path.join(old, 'web'), port), serve(path.join(here, 'web'), port + 1)]);
try {
  await Promise.all(names.map(async (name) => {
    const open = async (side) => {
      const context = await browser.newContext({ reducedMotion: 'reduce', viewport: name === 'phone' ? { width: 390, height: 844 } : { width: 1200, height: 900 }, timezoneId: 'Asia/Taipei', locale: 'zh-TW', acceptDownloads: true }), p = await context.newPage();
      p.setDefaultTimeout(4000); p.failures = []; p.saved = []; p.server = servers[side]; p.on('dialog', (d) => d.accept());
      p.on('pageerror', (e) => p.failures.push(String(e))); p.on('console', (m) => { if (m.type() === 'error' && !/status of 4\d\d|ERR_INTERNET|ERR_FAILED/.test(m.text())) p.failures.push(m.text()); });
      p.on('download', async (d) => { p.coming = (p.coming ?? 0) + 1; p.saved.push([d.suggestedFilename(), readFileSync(await d.path())]); p.coming--; });
      if (name !== 'company') await p.route('**/config.json', (r) => r.fulfill({ status: 404, body: '' }));
      if (name !== 'company') await p.clock.setFixedTime(new Date('2026-12-29T02:03:04.005Z'));
      await p.goto(`http://localhost:${port + side}/`); await p.waitForSelector('.start'); await p.waitForTimeout(150);
      return p;
    };
    const pair = await Promise.all([open(0), open(1)]);
    for (const [step, f] of stories[name]) {
      const done = await Promise.all(pair.map(async (p) => { try { await f(p); await p.waitForTimeout(30); for (let n = 0; p.coming && n < 40; n++) await p.waitForTimeout(50); } catch (e) { if (process.env.SHOTS) await p.screenshot({ path: `${process.env.SHOTS}/${name}-${step.replace(/\W+/g, '_')}-${pair.indexOf(p)}.png` }); return String(e.message).split('\n')[0]; } return ''; }));
      const [a, b] = await Promise.all(pair.map(async (p) => { const s = await p.evaluate(`(${page_state})()`); for (const k of Object.keys(s.kept)) s.kept[k] = json(s.kept[k]);
        s.files = p.saved.map(([n, b]) => [n, /json$/.test(n) ? json(String(b)) : /csv$/.test(n) ? String(b) : b.length > 2000]);
        return name === 'company' ? JSON.parse(JSON.stringify(s).replace(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{22}/g, 'ID').replace(/localhost:\d+/g, 'HOST').replace(/2027\/1\/\d+ \d\d:\d\d/g, 'TIME').replace(/（\d\d:\d\d）/g, '（TIME）').replace(/2027-\d\d-\d\dT[\d:.]+(Z|\+00:00)/g, 'MOMENT')) : s; }));
      count++;
      const r = done[0] !== done[1] ? 'the step itself' : same(a, b);
      if (r !== true) {
        bad++;
        let [u, v] = r === 'the step itself' ? done : [dig(a, r), dig(b, r)].map((t) => (typeof t === 'string' ? t : JSON.stringify(t)) ?? 'nothing'), at = 0;
        while (at < Math.min(u.length, v.length) && u[at] === v[at]) at++;
        console.log(`${name} / ${step}: ${r}\n   js    ${u.slice(Math.max(0, at - 60), at + 140)}\n   blood ${v.slice(Math.max(0, at - 60), at + 140)}`);
      } else if (done[0]) { bad++; console.log(`${name} / ${step}: not played, ${done[0]}`); }
      for (const p of pair) { for (const e of p.failures) { bad++; console.log(`${name} / ${step}: ${p === pair[0] ? 'js' : 'blood'} ${e}`); } p.failures.length = 0; }
      if (bad > 20) break;
    }
  }));
} finally { await browser.close(); servers.forEach((s) => s.kill()); }
console.log(bad ? `${bad} differences in ${count} steps` : `${count} steps, the same in both`);
process.exit(bad ? 1 : 0);
