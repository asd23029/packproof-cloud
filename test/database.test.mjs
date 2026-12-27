// Runs the real migration in an embedded Postgres and tries to break the permission rules.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { PGlite } from '@electric-sql/pglite';

const sql = fs.readdirSync(new URL('../supabase/migrations/', import.meta.url)).sort()
  .map((f) => fs.readFileSync(new URL(`../supabase/migrations/${f}`, import.meta.url), 'utf8'));
const id = (n) => `00000000-0000-4000-8000-00000000000${n}`;
const USERS = { boss: 1, manager: 2, editor: 3, viewer: 4, stranger: 5, unconfirmed: 6 };

async function setup() {
  const db = new PGlite();
  // The parts of a Supabase project that the migration relies on, including its open default grants.
  await db.exec(`create role anon; create role authenticated; create schema auth;
    create table auth.users (id uuid primary key, email text, email_confirmed_at timestamptz);
    create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
    grant usage on schema auth, public to anon, authenticated; grant execute on function auth.uid() to anon, authenticated;
    alter default privileges in schema public grant all on tables to anon, authenticated;
    alter default privileges in schema public grant all on functions to anon, authenticated;`);
  for (const [name, n] of Object.entries(USERS))
    await db.query('insert into auth.users values ($1, $2, $3)', [id(n), `${name}@a.example`, name === 'unconfirmed' ? null : new Date()]);
  for (const text of [...sql, ...sql]) await db.exec(text);        // twice: the migration must be repeatable
  const as = async (who, text, params = []) => {
    await db.exec(`set role ${who === 'anon' ? 'anon' : 'authenticated'}`);
    await db.query("select set_config('request.jwt.claim.sub', $1, false)", [who === 'anon' ? '' : id(USERS[who])]);
    try { return (await db.query(text, params)).rows; } finally { await db.exec('reset role'); }
  };
  const denied = (who, text, params, pattern) => assert.rejects(as(who, text, params), pattern);
  return { db, as, denied };
}

const scheme = (over = {}) => ({ id: 'X-S0', sku: 'X', name: '方案', box: { l: 1, w: 1, h: 1 }, components: [], status: 'draft', ...over });
const doc = (over = {}) => ({ skus: [], materials: [], cartons: [], schemes: [], approvals: [], batches: [], ...over });
const approval = (s, over = {}) => ({ sku: s.sku, scheme: s.id, version: 1, effective: '2099-01-01', snapshot: { scheme: s }, ...over });

async function company() {
  const t = await setup();
  const [{ org }] = await t.as('boss', 'select packfit_create_org($1, $2) as org', ['甲公司', doc()]);
  for (const role of ['manager', 'editor', 'viewer']) {
    await t.as('boss', 'select packfit_invite($1, $2, $3)', [org, ` ${role.toUpperCase()}@a.example `, role]);
    assert.equal((await t.as(role, 'select packfit_accept_invites() as n'))[0].n, 1);
  }
  const save = async (who, base, data, note = null, key = null) => (await t.as(who, 'select packfit_save($1, $2, $3, $4, $5) as r', [org, base, data, note, key]))[0].r;
  return { ...t, org, save };
}

test('outsiders see and change nothing', async () => {
  const { as, denied, org } = await company();
  for (const t of ['orgs', 'members', 'documents', 'revisions', 'audit', 'invites']) {
    assert.equal((await as('stranger', `select * from packfit_${t}`)).length, 0, t);
    await denied('anon', `select * from packfit_${t}`, [], /permission denied/);
  }
  await denied('stranger', 'select packfit_save($1, 1, $2)', [org, doc()], /forbidden/);
  await denied('stranger', 'select packfit_invite($1, $2, $3)', [org, 'stranger@a.example', 'admin'], /forbidden/);
  await denied('stranger', 'select packfit_delete_org($1, $2)', [org, '甲公司'], /forbidden/);
  await denied('anon', 'select packfit_create_org($1, $2)', ['x', doc()], /permission denied/);
  assert.equal((await as('stranger', 'select packfit_accept_invites() as n'))[0].n, 0);
});

test('members cannot write around the functions', async () => {
  const { denied, org } = await company();
  for (const who of ['editor', 'boss']) {
    await denied(who, "update packfit_members set role = 'admin'", [], /permission denied/);
    await denied(who, 'update packfit_documents set revision = 9', [], /permission denied/);
    await denied(who, 'delete from packfit_audit', [], /permission denied/);
    await denied(who, "insert into packfit_audit (org_id, email, text) values ($1, 'x', 'x')", [org], /permission denied/);
    await denied(who, 'select packfit_note($1, $2)', [org, '偽造紀錄'], /permission denied/);
  }
});

test('an unconfirmed address gets no access', async () => {
  const { as, denied, org } = await company();
  await as('boss', 'select packfit_invite($1, $2, $3)', [org, 'unconfirmed@a.example', 'admin']);
  await denied('unconfirmed', 'select packfit_accept_invites()', [], /unconfirmed/);
  await denied('unconfirmed', 'select packfit_create_org($1, $2)', ['x', doc()], /unconfirmed/);
});

test('roles: viewers read, editors edit, admins manage people', async () => {
  const { as, denied, org, save } = await company();
  assert.equal((await as('viewer', 'select data from packfit_documents')).length, 1);
  await assert.rejects(save('viewer', 1, doc()), /forbidden/);
  assert.equal((await save('editor', 1, doc({ skus: [{ sku: 'X' }] }), '新增品項 X')).revision, 2);
  const [log] = await as('viewer', 'select email, text from packfit_audit order by id desc limit 1');
  assert.deepEqual(log, { email: 'editor@a.example', text: '新增品項 X' });
  for (const who of ['editor', 'manager']) {
    await denied(who, 'select packfit_invite($1, $2, $3)', [org, 'x@a.example', 'admin'], /forbidden/);
    await denied(who, 'select packfit_set_role($1, $2, $3)', [org, id(USERS[who]), 'admin'], /forbidden/);
    await denied(who, 'select packfit_remove_member($1, $2)', [org, id(USERS.boss)], /forbidden/);
    assert.equal((await as(who, 'select * from packfit_invites')).length, 0);
  }
  await denied('boss', 'select packfit_set_role($1, $2, $3)', [org, id(USERS.boss), 'viewer'], /last_admin/);
  await denied('boss', 'select packfit_remove_member($1, $2)', [org, id(USERS.boss)], /last_admin/);
  await as('boss', 'select packfit_set_role($1, $2, $3)', [org, id(USERS.manager), 'admin']);
  await as('boss', 'select packfit_remove_member($1, $2)', [org, id(USERS.boss)]);
  assert.equal((await as('boss', 'select * from packfit_documents')).length, 0);
});

test('two people editing at once never overwrite each other', async () => {
  const { as, save } = await company();
  await save('editor', 1, doc({ skus: [{ sku: 'A' }] }));
  await assert.rejects(save('manager', 1, doc({ skus: [{ sku: 'B' }] })), (e) => /conflict/.test(e.message) && e.detail === 'editor@a.example');
  assert.deepEqual((await as('viewer', 'select revision, data from packfit_documents'))[0].data.skus, [{ sku: 'A' }]);
});

test('approvals: managers only, stamped by the server, never rewritten', async () => {
  const { save } = await company();
  const s = scheme({ status: 'approved' }), a = approval(s, { by: '別人', at: '2000-01-01' });
  await assert.rejects(save('editor', 1, doc({ schemes: [s], approvals: [a] })), /approve_forbidden/);
  await assert.rejects(save('manager', 1, doc({ schemes: [s] })), /approved_without_record/);
  const r = await save('manager', 1, doc({ schemes: [s], approvals: [a] }));
  assert.equal(r.approvals[0].by, 'manager@a.example');
  assert.ok(Date.now() - new Date(r.approvals[0].at) < 60000);
  const kept = r.approvals;
  await assert.rejects(save('boss', 2, doc({ schemes: [s] })), /approvals_changed/);
  await assert.rejects(save('boss', 2, doc({ schemes: [s], approvals: [{ ...kept[0], effective: '2020-01-01' }] })), /approvals_changed/);
  await assert.rejects(save('editor', 2, doc({ schemes: [{ ...s, name: '偷改' }], approvals: kept })), /approved_without_record/);
  assert.equal((await save('editor', 2, doc({ schemes: [{ ...s, name: '改版', status: 'needs_review' }], approvals: kept }))).revision, 3);
  const next = scheme({ name: '改版', status: 'approved' });
  await assert.rejects(save('manager', 3, doc({ schemes: [next], approvals: [...kept, approval(next, { version: 2, effective: '2020-01-01' })] })), /backdated/);
  assert.equal((await save('manager', 3, doc({ schemes: [next], approvals: [...kept, approval(next, { version: 2 })] }))).approvals.length, 2);
});

test('history is kept, coalesced and bad documents are refused', async () => {
  const { as, save, db } = await company();
  let rev = 1;
  for (let i = 0; i < 4; i++) rev = (await save('editor', rev, doc({ skus: [{ sku: String(i) }] }))).revision;
  await save('manager', rev, doc());
  assert.deepEqual((await as('viewer', 'select revision from packfit_revisions order by revision')).map((x) => x.revision), [1, 5, 6]);
  await assert.rejects(save('editor', 6, { skus: [] }), /invalid/);
  await assert.rejects(save('editor', 6, []), /invalid/);
  await assert.rejects(save('editor', 6, doc({ pad: 'x'.repeat(8e6) })), /too_large/);
  await db.close();
});

test('deleting a company needs its exact name', async () => {
  const { as, denied, org } = await company();
  await denied('manager', 'select packfit_delete_org($1, $2)', [org, '甲公司'], /forbidden/);
  await denied('boss', 'select packfit_delete_org($1, $2)', [org, '乙公司'], /name_mismatch/);
  await as('boss', 'select packfit_delete_org($1, $2)', [org, '甲公司']);
  assert.equal((await as('viewer', 'select * from packfit_revisions')).length, 0);
});

test('a request that arrives twice is carried out once', async () => {
  const { as, denied, save, org } = await company(), key = (n) => `10000000-0000-4000-8000-00000000000${n}`;
  const count = async (t) => (await as('boss', `select count(*)::int as n from packfit_${t}`))[0].n;
  // a company
  const make = async (who, k) => (await as(who, 'select packfit_create_org($1, $2, $3) as org', ['乙公司', doc(), k]))[0].org;
  const made = await make('boss', key(1));
  assert.equal(await make('boss', key(1)), made);
  assert.equal(await count('orgs'), 2);
  assert.notEqual(await make('stranger', key(1)), made);                     // a key belongs to the person who sent it
  // an approval
  const s = scheme({ status: 'approved' }), one = doc({ schemes: [s], approvals: [approval(s)] });
  const first = await save('manager', 1, one, '核准', key(2)), logged = await count('audit');
  assert.deepEqual(await save('manager', 1, one, '核准', key(2)), first);
  assert.equal(await count('audit'), logged);
  // still answered after a colleague has saved, with the approvals of that moment
  const next = scheme({ name: '改版', status: 'approved' });
  await save('boss', 2, doc({ schemes: [next], approvals: [...first.approvals, approval(next, { version: 2 })] }));
  assert.deepEqual(await save('manager', 1, one, '核准', key(2)), first);
  assert.equal((await as('viewer', 'select revision from packfit_documents'))[0].revision, 3);
  await assert.rejects(save('manager', 1, doc(), '核准', key(2)), /invalid/);  // same key, other content
  await assert.rejects(save('manager', 1, one, '核准', key(3)), /conflict/);   // same content, new request
  await denied('boss', 'select * from packfit_requests', [], /permission denied/);
  // members
  for (let i = 0; i < 2; i++) {
    await as('boss', 'select packfit_invite($1, $2, $3)', [org, 'new@a.example', 'viewer']);
    await as('boss', 'select packfit_set_role($1, $2, $3)', [org, id(USERS.editor), 'viewer']);
  }
  for (let i = 0; i < 2; i++) await as('boss', 'select packfit_cancel_invite($1, $2)', [org, 'new@a.example']);
  for (let i = 0; i < 2; i++) await as('boss', 'select packfit_remove_member($1, $2)', [org, id(USERS.editor)]);
  assert.deepEqual((await as('boss', 'select text from packfit_audit where org_id = $1 order by id desc limit 4', [org])).map((x) => x.text),
    ['移除成員 editor@a.example', '取消邀請 new@a.example', '將 editor@a.example 的角色改為 viewer', '邀請 new@a.example']);
  for (let i = 0; i < 2; i++) await as('boss', 'select packfit_delete_org($1, $2)', [made, '乙公司']);
});
