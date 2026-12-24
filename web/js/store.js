// Application state and saving. Trial projects stay in this browser; company data is saved to the
// server a moment after each change, with a local draft in case the connection drops.
import * as E from './engine.js';
import * as cloud from './cloud.js';

export const S = {
  project: null, team: null,           // team: { id, name, role, revision, state, by }
  sku: '', view: '', bom: '', doc: '', customer: '', batch: '', find: '', status: '', shown: 50,
  orderName: '', lines: {}, fixed: '', impact: null, error: '',
};
const LOCAL = 'packfit-project-v2';
const draftKey = (id) => `packfit-draft-${id}`;
const put = (k, v) => { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, JSON.stringify(v)); } catch { /* storage full or blocked */ } };
const take = (k) => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } };

export const canEdit = () => !S.team || ['admin', 'manager', 'editor'].includes(S.team.role);
export const canApprove = () => !S.team || ['admin', 'manager'].includes(S.team.role);
export const isAdmin = () => S.team?.role === 'admin';
export const localProject = () => { try { return E.migrate(take(LOCAL)); } catch { return null; } };

let on = { status() {}, reloaded() {}, conflict() {}, rejected() {} };
export const listen = (handlers) => { on = { ...on, ...handlers }; };

let notes = [], timer = null, running = false, dirty = false, wait = 0;
const status = (state) => { if (S.team) { S.team.state = state; on.status(); } };
const payload = (p) => { const { log, ...data } = p; return data; };

/** Record a change: `note` becomes an entry in the activity log. */
export function commit(note = '') {
  if (note) {
    const log = S.project.log, time = new Date().toISOString();
    if (log[0]?.text === note) log[0].time = time; else log.unshift({ time, text: note });
    log.length = Math.min(log.length, 200);
    if (notes.at(-1) !== note) notes.push(note);
  }
  if (!S.team) return put(LOCAL, S.project);
  dirty = true;
  put(draftKey(S.team.id), { base: S.team.revision, data: payload(S.project), notes });
  status('dirty');
  schedule(900);
}
const schedule = (ms) => { clearTimeout(timer); timer = setTimeout(flush, ms); };

export async function flush() {
  clearTimeout(timer);
  if (!S.team || !dirty || running) return;
  running = true; dirty = false;
  const team = S.team, sent = notes; notes = [];
  status('saving');
  try {
    const r = await cloud.saveOrg(team.id, team.revision, payload(S.project), sent.join('\n'));
    if (S.team !== team) return;
    team.revision = r.revision; wait = 0;
    // The server stamps who approved and when; later local approvals are kept behind them.
    S.project.approvals = [...r.approvals, ...S.project.approvals.slice(r.approvals.length)];
    if (dirty) put(draftKey(team.id), { base: team.revision, data: payload(S.project), notes });
    else { put(draftKey(team.id), null); team.at = Date.now(); status('saved'); }
  } catch (e) {
    if (S.team !== team) return;
    notes = [...sent, ...notes];
    if (e.code === 'offline') { dirty = true; wait = Math.min(60000, (wait || 2000) * 2); status('offline'); schedule(wait); }
    else if (e.code === 'expired') { dirty = true; status('expired'); on.rejected(e); }
    else if (e.code === 'conflict') { status('conflict'); await on.conflict(e.detail, structuredClone(payload(S.project))); }
    else { notes = []; await on.rejected(e, structuredClone(payload(S.project))); }
  } finally {
    running = false;
    if (dirty && S.team?.state !== 'offline' && S.team?.state !== 'expired') schedule(300);
  }
}
export const unsaved = () => !!S.team && (dirty || running);

/** Replace what is on screen with the latest saved data. */
export async function reload() {
  const doc = await cloud.loadOrg(S.team.id);
  if (!doc) throw new cloud.CloudError('forbidden');
  dirty = false; notes = [];
  put(draftKey(S.team.id), null);
  S.project = E.migrate({ ...doc.data, company: S.team.name });
  Object.assign(S.team, { revision: doc.revision, at: Date.parse(doc.saved_at) });
  status('saved'); on.reloaded();
}

/** Pick up colleagues' changes when nothing here is waiting to be saved. */
export async function poll() {
  if (!S.team || dirty || running || document.hidden || document.querySelector('dialog[open]')) return;
  try {
    const h = await cloud.head(S.team.id);
    if (h && S.team && h.revision > S.team.revision && !dirty && !running) { await reload(); on.reloaded(h.saved_email); }
    else if (S.team?.state === 'offline') status('saved');
  } catch (e) { if (e.code === 'offline') status('offline'); else if (e.code === 'expired') { status('expired'); on.rejected(e); } }
}

/** Open a company workspace. Returns a draft that could not be merged, if there is one. */
export async function openTeam(org) {
  const doc = await cloud.loadOrg(org.id);
  if (!doc) throw new cloud.CloudError('forbidden');
  const draft = take(draftKey(org.id));
  S.team = { ...org, revision: doc.revision, state: 'saved', at: Date.parse(doc.saved_at) };
  dirty = false; notes = [];
  if (draft && draft.base === doc.revision) {
    openProject(E.migrate({ ...draft.data, company: org.name }));
    notes = draft.notes ?? []; dirty = true; schedule(300);
    return null;
  }
  openProject(E.migrate({ ...doc.data, company: org.name }));
  if (draft) put(draftKey(org.id), null);
  return draft?.data ?? null;
}
export function openLocal(project) { S.team = null; openProject(project); put(LOCAL, project); }
export function close() { clearTimeout(timer); S.project = null; S.team = null; dirty = false; notes = []; }

export function openProject(project) {
  S.project = project;
  Object.assign(S, { view: '', impact: null, error: '', batch: '', find: '', status: '', shown: 50 });
  settle();
}
/** Point selections that no longer exist at something that does. */
export function settle() {
  const p = S.project, first = p.schemes[0], has = (id) => p.schemes.some((s) => s.id === id);
  if (!E.skuOf(p, S.sku)) S.sku = (p.skus.find((s) => E.schemesFor(p, s.sku).length) ?? p.skus[0])?.sku ?? '';
  for (const k of ['bom', 'doc', 'customer']) if (!has(S[k])) S[k] = E.baseline(p, S.sku)?.id ?? first?.id ?? '';
  if (!E.find(p.cartons, 'code', S.fixed)) S.fixed = p.cartons[0]?.code ?? '';
  S.lines = Object.fromEntries(Object.entries(S.lines).filter(([c]) => E.skuOf(p, c) && E.baseline(p, c)));
}
if (typeof window !== 'undefined') {
  window.addEventListener('online', () => { if (dirty) flush(); else poll(); });
  window.addEventListener('focus', poll);
  setInterval(poll, 45000);
  window.addEventListener('beforeunload', (e) => { if (unsaved()) { flush(); e.preventDefault(); } });
}
