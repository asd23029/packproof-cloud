// Company accounts and shared data: a small client for Supabase Auth and the packfit_* functions.
// The browser only holds the public key; every rule is enforced by the database (supabase/migrations).

const SESSION = 'packfit-session';
let config = null;
let session = null;

const TEXT = {
  demo: '示範帳號與密碼皆為 admin',
  off: '目前無法登入公司帳號，請稍後再試',
  offline: '無法連線，請檢查網路',
  conflict: '其他成員已更新資料',
  forbidden: '權限不足，請洽公司管理者',
  approve_forbidden: '僅主管或管理者可核准',
  backdated: '生效日不可早於今天',
  approvals_changed: '核准紀錄無法修改',
  approved_without_record: '方案內容已變動，請重新核准',
  unconfirmed: '請先完成信箱驗證',
  already_member: '這個信箱已是成員',
  last_admin: '至少保留一位管理者',
  too_large: '資料須小於 8 MB，請刪除不用的草稿',
  too_many: '每個帳號最多五家公司',
  name_mismatch: '公司名稱不符',
  invalid: '格式不正確，未儲存',
  not_found: '找不到資料，請重新整理',
  expired: '登入已過期',
  missing: '資料庫尚未設定，請洽系統管理者',
  credentials: '帳號或密碼不正確，或信箱尚未驗證',
  weak: '密碼至少 10 個字元，請避免常見密碼',
  limited: '嘗試次數過多，請稍後再試',
  unknown: '未完成，請稍後再試',
};
export class CloudError extends Error {
  constructor(code, detail = '') { super(TEXT[code] ?? TEXT.unknown); this.code = code; this.detail = detail; }
}

/** Reads /config.json. Returns whether company accounts are available on this deployment. */
export async function configure() {
  try {
    const c = await (await fetch('config.json', { cache: 'no-store' })).json();
    if (!/^(https:\/\/[a-z0-9.-]+|http:\/\/localhost:\d+)$/i.test(c.url ?? '') || !c.key) return false;
    let role = '';
    try { role = JSON.parse(atob(c.key.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).role; } catch { /* publishable keys are not tokens */ }
    if (role === 'service_role' || c.key.startsWith('sb_secret_')) { console.error('PackFit: a secret key must never be used here.'); return false; }
    config = c;
    // Offer company accounts only once the tables exist: a missing table answers 404, an existing one refuses.
    const probe = await fetch(`${c.url}/rest/v1/packfit_orgs?select=id&limit=1`, { headers: { apikey: c.key } });
    if (probe.status === 404) { config = null; return false; }
    session = read();
    return true;
  } catch { return false; }
}

const read = () => { try { return JSON.parse(localStorage.getItem(SESSION)); } catch { return null; } };
function keep(s) {
  session = s;
  try { if (s) localStorage.setItem(SESSION, JSON.stringify(s)); else localStorage.removeItem(SESSION); } catch { /* memory only */ }
}
export const user = () => session?.user ?? null;

async function request(path, { method = 'POST', body, token, headers = {} } = {}) {
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 25000);
  let r;
  try {
    r = await fetch(config.url + path, { method, signal: stop.signal, body: body === undefined ? undefined : JSON.stringify(body),
      headers: { apikey: config.key, 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...headers } });
  } catch { throw new CloudError('offline'); } finally { clearTimeout(timer); }
  const text = await r.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { /* not JSON */ }
  if (r.ok) return data;
  if (r.status >= 500) throw new CloudError('offline');
  const code = data?.message;
  if (TEXT[code]) throw new CloudError(code, data.details ?? '');
  if (r.status === 429) throw new CloudError('limited');
  if (r.status === 404 || data?.code === 'PGRST202' || data?.code === 'PGRST205') throw new CloudError('missing');
  throw Object.assign(new CloudError(r.status === 401 ? 'expired' : 'unknown'), { status: r.status, reply: data });
}

const store = (d) => keep({ access: d.access_token, refresh: d.refresh_token, until: Date.now() + (d.expires_in ?? 3600) * 1000, user: { id: d.user.id, email: d.user.email } });

/** A valid access token. Tabs share one refresh, because each refresh token works only once. */
async function token() {
  if (!session) throw new CloudError('expired');
  if (session.until - Date.now() > 60000) return session.access;
  const renew = async () => {
    const latest = read();
    if (latest && latest.until - Date.now() > 60000) { session = latest; return latest.access; }
    try { store(await request('/auth/v1/token?grant_type=refresh_token', { body: { refresh_token: (latest ?? session).refresh } })); }
    catch (e) { if (e.code === 'offline') throw e; keep(null); throw new CloudError('expired'); }
    return session.access;
  };
  return navigator.locks ? navigator.locks.request('packfit-auth', renew) : renew();
}
async function rest(path, opts = {}) {
  const used = await token();
  try { return await request(`/rest/v1/${path}`, { ...opts, token: used }); }
  catch (e) {
    if (e.code !== 'expired') throw e;
    // The server ended the session early (clock drift, password change): renew once, then sign in again.
    const latest = read();
    if (latest?.access === used) keep({ ...latest, until: 0 });
    try { return await request(`/rest/v1/${path}`, { ...opts, token: await token() }); }
    catch (again) { if (again.code === 'expired') keep(null); throw again; }
  }
}
const rpc = (name, args = {}) => rest(`rpc/packfit_${name}`, { body: args });
const get = (path) => rest(path, { method: 'GET' });

// ------------------------------------------------------------------ account
const home = () => `${location.origin}${location.pathname}`;
export async function signIn(email, password) {
  try { store(await request('/auth/v1/token?grant_type=password', { body: { email, password } })); }
  catch (e) { throw e.code === 'offline' || e.code === 'limited' ? e : new CloudError('credentials'); }
}
/** Returns true when the account is usable at once, false when a confirmation mail was sent. */
export async function signUp(email, password) {
  let d;
  try { d = await request(`/auth/v1/signup?redirect_to=${encodeURIComponent(home())}`, { body: { email, password } }); }
  catch (e) { throw e.status === 422 || e.status === 400 ? new CloudError('weak') : e; }
  if (!d?.access_token) return false;
  store(d);
  return true;
}
export const recover = (email) => request(`/auth/v1/recover?redirect_to=${encodeURIComponent(home())}`, { body: { email } });
export async function setPassword(password) {
  try { await request('/auth/v1/user', { method: 'PUT', body: { password }, token: await token() }); }
  catch (e) { throw e.status === 422 ? new CloudError('weak') : e; }
}
export async function signOut() {
  const access = session?.access;
  keep(null);
  if (access) await request('/auth/v1/logout', { token: access }).catch(() => {});
}
/** Completes a link from a confirmation or password mail. Returns 'recovery', 'signup', 'error' or ''. */
export async function finishLink() {
  const p = new URLSearchParams(location.hash.slice(1));
  if (!p.has('access_token') && !p.has('error')) return '';
  history.replaceState(null, '', home());
  if (p.has('error')) return 'error';
  try {
    const u = await request('/auth/v1/user', { method: 'GET', token: p.get('access_token') });
    store({ access_token: p.get('access_token'), refresh_token: p.get('refresh_token'), expires_in: +p.get('expires_in') || 3600, user: u });
    return p.get('type') === 'recovery' ? 'recovery' : 'signup';
  } catch { return 'error'; }
}

// ------------------------------------------------------------------ companies
export async function myOrgs() {
  await rpc('accept_invites');
  const rows = await get(`packfit_members?select=role,org_id,packfit_orgs(name)&user_id=eq.${session.user.id}`);
  return rows.map((r) => ({ id: r.org_id, role: r.role, name: r.packfit_orgs.name })).sort((a, b) => a.name.localeCompare(b.name, 'zh-TW'));
}
/** `key` names the request: sent again with the same key it is answered, not carried out twice. */
export const createOrg = (name, data, key) => rpc('create_org', { p_name: name, p_data: data, p_request: key });
export const loadOrg = async (id) => (await get(`packfit_documents?select=revision,data,saved_at,saved_email&org_id=eq.${id}`))[0] ?? null;
export const head = async (id) => (await get(`packfit_documents?select=revision,saved_email&org_id=eq.${id}`))[0] ?? null;
export const saveOrg = (id, base, data, note, key) => rpc('save', { p_org: id, p_base: base, p_data: data, p_note: note, p_request: key });
export const members = (id) => get(`packfit_members?select=user_id,email,role,joined_at&org_id=eq.${id}&order=joined_at`);
export const invites = (id) => get(`packfit_invites?select=email,role,created_at&org_id=eq.${id}&order=created_at`);
export const invite = (id, email, role) => rpc('invite', { p_org: id, p_email: email, p_role: role });
export const cancelInvite = (id, email) => rpc('cancel_invite', { p_org: id, p_email: email });
export const setRole = (id, who, role) => rpc('set_role', { p_org: id, p_user: who, p_role: role });
export const removeMember = (id, who) => rpc('remove_member', { p_org: id, p_user: who });
export const deleteOrg = (id, name) => rpc('delete_org', { p_org: id, p_name: name });
export const audit = (id) => get(`packfit_audit?select=at,email,text&org_id=eq.${id}&order=id.desc&limit=200`);
export const revisions = (id) => get(`packfit_revisions?select=revision,saved_at,saved_email&org_id=eq.${id}&order=revision.desc&limit=100`);
export const revision = async (id, n) => (await get(`packfit_revisions?select=data&org_id=eq.${id}&revision=eq.${n}`))[0]?.data ?? null;
