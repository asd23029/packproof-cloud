// Local stand-in for Render + Supabase: serves web/ and runs the real migration in an embedded
// Postgres, so company accounts can be tried and tested without any cloud service.
//   node test/devserver.mjs [port [folder]]        Accounts are confirmed at once; data lives in memory.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { PGlite } from '@electric-sql/pglite';

const here = path.dirname(fileURLToPath(import.meta.url)), WEB = path.join(here, '../web'), dir = path.join(here, '../supabase/migrations');
// Same policy as deploy/nginx.conf.template.
const CSP = "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'";
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.wasm': 'application/wasm' };

export async function serve(port = 8600, web = WEB) {
  const db = new PGlite(), tokens = new Map(), passwords = new Map();
  await db.exec(`create role anon; create role authenticated; create schema auth;
    create table auth.users (id uuid primary key default gen_random_uuid(), email text unique, email_confirmed_at timestamptz);
    create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
    grant usage on schema auth, public to anon, authenticated; grant execute on function auth.uid() to anon, authenticated;`);
  for (const f of fs.readdirSync(dir).sort()) await db.exec(fs.readFileSync(path.join(dir, f), 'utf8'));
  let queue = Promise.resolve();
  const as = (uid, sql, params) => (queue = queue.catch(() => {}).then(async () => {
    await db.query("select set_config('request.jwt.claim.sub', $1, false)", [uid ?? '']);
    await db.exec(`set role ${uid ? 'authenticated' : 'anon'}`);
    try { return (await db.query(sql, params)).rows; } finally { await db.exec('reset role'); }
  }));
  const session = (user, life = 3600) => {
    const access = crypto.randomUUID(), refresh = crypto.randomUUID();
    tokens.set(access, { user, until: Date.now() + life * 1000 }); tokens.set(refresh, { user });
    return { access_token: access, refresh_token: refresh, expires_in: life, user };
  };
  const auth = async (route, url, body, caller) => {
    if (route === 'signup') {
      const [u] = (await db.query('insert into auth.users (email, email_confirmed_at) values (lower($1), now()) on conflict do nothing returning id, email', [body.email])).rows;
      if (!u) return [422, { message: 'exists' }];
      passwords.set(u.email, body.password); return [200, session(u)];
    }
    if (route === 'token') {
      if (url.searchParams.get('grant_type') === 'refresh_token') { const t = tokens.get(body.refresh_token); tokens.delete(body.refresh_token); return t ? [200, session(t.user)] : [400, { message: 'bad' }]; }
      const [u] = (await db.query('select id, email from auth.users where email = lower($1)', [body.email])).rows;
      return u && passwords.get(u.email) === body.password ? [200, session(u)] : [400, { message: 'bad' }];
    }
    if (route === 'user') return caller ? [200, caller] : [401, {}];
    return [200, {}];
  };
  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, `http://localhost:${port}`), send = (code, data, type = 'application/json') => { res.writeHead(code, { 'Content-Type': type, 'Cache-Control': 'no-store', 'Content-Security-Policy': CSP }); res.end(type === 'application/json' && !Buffer.isBuffer(data) ? JSON.stringify(data) : data); };
    if (server.down && url.pathname.includes('/v1/')) return req.socket.destroy();
    let text = ''; for await (const part of req) text += part;
    const body = text ? JSON.parse(text) : {}, token = tokens.get((req.headers.authorization ?? '').replace('Bearer ', '')), caller = token && token.until > Date.now() ? token.user : null;
    try {
      if (url.pathname === '/config.json') return send(200, { url: `http://localhost:${port}`, key: 'local' });
      if (url.pathname.startsWith('/auth/v1/')) return send(...await auth(url.pathname.slice(9), url, body, caller));
      if (url.pathname.startsWith('/rest/v1/')) {
        if (!caller) return send(401, { message: 'JWT expired' });
        const name = url.pathname.slice(9), q = url.searchParams;
        if (name.startsWith('rpc/')) {
          const fn = name.slice(4), keys = Object.keys(body), rows = await as(caller.id, `select public.${fn}(${keys.map((k, i) => `${k} => $${i + 1}`).join(', ')}) as r`, Object.values(body));
          return send(200, rows[0].r);
        }
        const nested = /,packfit_orgs\(name\)/.test(q.get('select')), where = [...q].filter(([, v]) => v.startsWith('eq.')), order = q.get('order')?.replace('.', ' ');
        const cols = nested ? "role, org_id, (select json_build_object('name', o.name) from packfit_orgs o where o.id = org_id) as packfit_orgs" : q.get('select');
        return send(200, await as(caller.id, `select ${cols} from ${name}${where.length ? ` where ${where.map(([k], i) => `${k} = $${i + 1}`).join(' and ')}` : ''}${order ? ` order by ${order}` : ''}${q.get('limit') ? ` limit ${+q.get('limit')}` : ''}`, where.map(([, v]) => v.slice(3))));
      }
      const file = path.join(web, url.pathname === '/' ? 'index.html' : url.pathname);
      if (!file.startsWith(web) || !fs.existsSync(file)) return send(404, 'not found', 'text/plain');
      return send(200, fs.readFileSync(file), TYPES[path.extname(file)] ?? 'application/octet-stream');
    } catch (e) {
      const code = /^PT(\d{3})$/.exec(e.code ?? '')?.[1];
      if (!code) console.error(req.url, e.message);
      return send(code ? +code : e.code === '42501' ? 403 : 400, { code: e.code, message: e.message, details: e.detail });
    }
  });
  await new Promise((ok) => server.listen(port, ok));
  server.expire = () => tokens.forEach((t) => { if (t.until) t.until = 0; });
  return server;
}
if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const port = +process.argv[2] || 8600, s = await serve(port, process.argv[3] && path.resolve(process.argv[3]));
  process.on('SIGUSR1', () => { s.down = !s.down; console.log('down', s.down); });
  process.on('SIGUSR2', () => { s.expire(); console.log('expired'); });
  console.log(`http://localhost:${port}`);
}
