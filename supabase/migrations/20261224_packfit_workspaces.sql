-- PackFit team workspaces for Supabase (Postgres 15+).
--
-- One company = one organisation with members, one shared project document and its history.
-- Clients may only SELECT, limited by row level security. Every write goes through the functions
-- below, which check the caller's role, refuse to overwrite newer data and keep approvals append-only.
-- Safe to run more than once.

create table if not exists public.packfit_orgs (
  id          uuid primary key default gen_random_uuid(),
  name        text not null check (char_length(btrim(name)) between 1 and 80),
  created_at  timestamptz not null default now(),
  created_by  uuid references auth.users (id) on delete set null
);

create table if not exists public.packfit_members (
  org_id     uuid not null references public.packfit_orgs (id) on delete cascade,
  user_id    uuid not null references auth.users (id) on delete cascade,
  email      text not null,
  role       text not null check (role in ('admin', 'manager', 'editor', 'viewer')),
  joined_at  timestamptz not null default now(),
  primary key (org_id, user_id)
);
create index if not exists packfit_members_user on public.packfit_members (user_id);

create table if not exists public.packfit_invites (
  org_id      uuid not null references public.packfit_orgs (id) on delete cascade,
  email       text not null check (email = lower(email) and email like '%_@_%'),
  role        text not null check (role in ('admin', 'manager', 'editor', 'viewer')),
  created_at  timestamptz not null default now(),
  primary key (org_id, email)
);

create table if not exists public.packfit_documents (
  org_id      uuid primary key references public.packfit_orgs (id) on delete cascade,
  revision    integer not null,
  data        jsonb not null,
  saved_at    timestamptz not null default now(),
  saved_email text not null
);

create table if not exists public.packfit_revisions (
  org_id      uuid not null references public.packfit_orgs (id) on delete cascade,
  revision    integer not null,
  data        jsonb not null,
  saved_at    timestamptz not null default now(),
  saved_by    uuid,
  saved_email text not null,
  primary key (org_id, revision)
);

create table if not exists public.packfit_audit (
  id      bigint generated always as identity primary key,
  org_id  uuid not null references public.packfit_orgs (id) on delete cascade,
  at      timestamptz not null default now(),
  user_id uuid,
  email   text not null,
  text    text not null
);
create index if not exists packfit_audit_org on public.packfit_audit (org_id, id desc);

-- ------------------------------------------------------------------ helpers
create or replace function public.packfit_role(p_org uuid) returns text
language sql stable security definer set search_path = '' as $$
  select role from public.packfit_members where org_id = p_org and user_id = auth.uid()
$$;

create or replace function public.packfit_require(p_org uuid, p_roles text[]) returns text
language plpgsql stable security definer set search_path = '' as $$
declare v_role text := public.packfit_role(p_org);
begin
  if v_role is null or not v_role = any (p_roles) then
    raise exception 'forbidden' using errcode = 'PT403';
  end if;
  return v_role;
end $$;

-- E-mail of the signed-in user, only once it has been confirmed.
create or replace function public.packfit_email() returns text
language plpgsql stable security definer set search_path = '' as $$
declare v_email text;
begin
  select lower(email) into v_email from auth.users where id = auth.uid() and email_confirmed_at is not null;
  if v_email is null then
    raise exception 'unconfirmed' using errcode = 'PT401';
  end if;
  return v_email;
end $$;

create or replace function public.packfit_note(p_org uuid, p_text text) returns void
language sql security definer set search_path = '' as $$
  insert into public.packfit_audit (org_id, user_id, email, text)
  select p_org, auth.uid(), public.packfit_email(), left(btrim(line), 500)
  from regexp_split_to_table(coalesce(p_text, ''), E'\n') as line where btrim(line) <> ''
$$;

create or replace function public.packfit_check_shape(p_data jsonb) returns void
language plpgsql immutable set search_path = '' as $$
declare k text;
begin
  if jsonb_typeof(p_data) is distinct from 'object' then
    raise exception 'invalid' using errcode = 'PT422';
  end if;
  foreach k in array array['skus', 'materials', 'cartons', 'schemes', 'approvals', 'batches'] loop
    if jsonb_typeof(p_data -> k) is distinct from 'array' then
      raise exception 'invalid' using errcode = 'PT422', detail = k;
    end if;
  end loop;
  if octet_length(p_data::text) > 8000000 then
    raise exception 'too_large' using errcode = 'PT413';
  end if;
end $$;

-- ------------------------------------------------------------------ organisations and members
create or replace function public.packfit_create_org(p_name text, p_data jsonb) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_org uuid; v_email text := public.packfit_email();
begin
  if (select count(*) from public.packfit_orgs where created_by = auth.uid()) >= 5 then
    raise exception 'too_many' using errcode = 'PT429';
  end if;
  perform public.packfit_check_shape(p_data);
  insert into public.packfit_orgs (name, created_by) values (btrim(p_name), auth.uid()) returning id into v_org;
  insert into public.packfit_members (org_id, user_id, email, role) values (v_org, auth.uid(), v_email, 'admin');
  insert into public.packfit_documents (org_id, revision, data, saved_email) values (v_org, 1, p_data, v_email);
  insert into public.packfit_revisions (org_id, revision, data, saved_by, saved_email) values (v_org, 1, p_data, auth.uid(), v_email);
  perform public.packfit_note(v_org, '建立公司工作區「' || btrim(p_name) || '」');
  return v_org;
end $$;

-- Turn invitations addressed to the caller's confirmed e-mail into memberships.
create or replace function public.packfit_accept_invites() returns integer
language plpgsql security definer set search_path = '' as $$
declare v_email text := public.packfit_email(); v_count integer := 0; r record;
begin
  for r in delete from public.packfit_invites where email = v_email returning org_id, role loop
    insert into public.packfit_members (org_id, user_id, email, role) values (r.org_id, auth.uid(), v_email, r.role)
    on conflict (org_id, user_id) do nothing;
    perform public.packfit_note(r.org_id, '加入工作區');
    v_count := v_count + 1;
  end loop;
  return v_count;
end $$;

create or replace function public.packfit_invite(p_org uuid, p_email text, p_role text) returns void
language plpgsql security definer set search_path = '' as $$
declare v_email text := lower(btrim(p_email));
begin
  perform public.packfit_require(p_org, array['admin']);
  if exists (select 1 from public.packfit_members where org_id = p_org and email = v_email) then
    raise exception 'already_member' using errcode = 'PT409';
  end if;
  insert into public.packfit_invites (org_id, email, role) values (p_org, v_email, p_role)
  on conflict (org_id, email) do update set role = excluded.role, created_at = now();
  perform public.packfit_note(p_org, '邀請 ' || v_email);
end $$;

create or replace function public.packfit_cancel_invite(p_org uuid, p_email text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  perform public.packfit_require(p_org, array['admin']);
  delete from public.packfit_invites where org_id = p_org and email = lower(btrim(p_email));
  perform public.packfit_note(p_org, '取消邀請 ' || lower(btrim(p_email)));
end $$;

create or replace function public.packfit_keep_admin(p_org uuid) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if not exists (select 1 from public.packfit_members where org_id = p_org and role = 'admin') then
    raise exception 'last_admin' using errcode = 'PT409';
  end if;
end $$;

create or replace function public.packfit_set_role(p_org uuid, p_user uuid, p_role text) returns void
language plpgsql security definer set search_path = '' as $$
declare v_email text;
begin
  perform public.packfit_require(p_org, array['admin']);
  perform 1 from public.packfit_orgs where id = p_org for update;
  update public.packfit_members set role = p_role where org_id = p_org and user_id = p_user returning email into v_email;
  if v_email is null then raise exception 'not_found' using errcode = 'PT404'; end if;
  perform public.packfit_keep_admin(p_org);
  perform public.packfit_note(p_org, '將 ' || v_email || ' 的角色改為 ' || p_role);
end $$;

-- Admins may remove anyone, members may leave.
create or replace function public.packfit_remove_member(p_org uuid, p_user uuid) returns void
language plpgsql security definer set search_path = '' as $$
declare v_email text;
begin
  if p_user = auth.uid() then
    perform public.packfit_require(p_org, array['admin', 'manager', 'editor', 'viewer']);
  else
    perform public.packfit_require(p_org, array['admin']);
  end if;
  perform 1 from public.packfit_orgs where id = p_org for update;
  select email into v_email from public.packfit_members where org_id = p_org and user_id = p_user;
  if v_email is null then raise exception 'not_found' using errcode = 'PT404'; end if;
  perform public.packfit_note(p_org, '移除成員 ' || v_email);
  delete from public.packfit_members where org_id = p_org and user_id = p_user;
  perform public.packfit_keep_admin(p_org);
end $$;

-- Deletes the company's data for good. The name must be typed in full.
create or replace function public.packfit_delete_org(p_org uuid, p_name text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  perform public.packfit_require(p_org, array['admin']);
  delete from public.packfit_orgs where id = p_org and name = btrim(p_name);
  if not found then raise exception 'name_mismatch' using errcode = 'PT422'; end if;
end $$;

-- ------------------------------------------------------------------ the shared document
-- Saves a new revision. `p_base` is the revision the caller edited; a newer one means someone else
-- saved in between and nothing is written (409). Returns { revision, approvals }.
create or replace function public.packfit_save(p_org uuid, p_base integer, p_data jsonb, p_note text default null)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  v_role text := public.packfit_require(p_org, array['admin', 'manager', 'editor']);
  v_email text := public.packfit_email();
  v_doc public.packfit_documents;
  v_last public.packfit_revisions;
  v_old jsonb; v_new jsonb; v_item jsonb; v_match jsonb; v_out jsonb := '[]';
  v_today date := (now() at time zone 'Asia/Taipei')::date;
  n_old integer; n_new integer; i integer;
begin
  perform public.packfit_check_shape(p_data);
  select * into v_doc from public.packfit_documents where org_id = p_org for update;
  if v_doc.revision <> p_base then
    raise exception 'conflict' using errcode = 'PT409', detail = v_doc.saved_email;
  end if;

  -- Approvals are append-only, and only managers add them.
  v_old := v_doc.data -> 'approvals'; v_new := p_data -> 'approvals';
  n_old := jsonb_array_length(v_old); n_new := jsonb_array_length(v_new);
  if n_new < n_old then raise exception 'approvals_changed' using errcode = 'PT422'; end if;
  for i in 0 .. n_new - 1 loop
    v_item := v_new -> i;
    if i < n_old then
      if v_item <> v_old -> i then raise exception 'approvals_changed' using errcode = 'PT422'; end if;
    else
      if v_role not in ('admin', 'manager') then raise exception 'approve_forbidden' using errcode = 'PT403'; end if;
      -- Only the first approval of an item may take effect in the past (specifications already in use).
      if (v_item ->> 'effective')::date < v_today
         and jsonb_path_exists(v_out, '$[*] ? (@.sku == $s)', jsonb_build_object('s', v_item ->> 'sku')) then
        raise exception 'backdated' using errcode = 'PT422';
      end if;
      v_item := v_item || jsonb_build_object('by', v_email, 'at', to_jsonb(now()));
    end if;
    v_out := v_out || jsonb_build_array(v_item);
  end loop;

  -- A scheme may only be marked approved while it still equals its latest approved snapshot.
  for v_item in select value from jsonb_array_elements(p_data -> 'schemes') where value ->> 'status' = 'approved' loop
    select value -> 'snapshot' -> 'scheme' into v_match
      from jsonb_array_elements(v_out) with ordinality as a(value, n)
      where value ->> 'scheme' = v_item ->> 'id' order by n desc limit 1;
    if v_match is distinct from v_item then
      raise exception 'approved_without_record' using errcode = 'PT422', detail = v_item ->> 'id';
    end if;
  end loop;

  p_data := jsonb_set(p_data, '{approvals}', v_out);
  update public.packfit_documents set revision = p_base + 1, data = p_data, saved_at = now(), saved_email = v_email where org_id = p_org;

  -- One history entry per person per ten minutes; the newest hundred are kept. Approved
  -- specifications stay in the document itself and are never pruned.
  select * into v_last from public.packfit_revisions where org_id = p_org order by revision desc limit 1;
  if v_last.saved_by = auth.uid() and v_last.saved_at > now() - interval '10 minutes' and v_last.revision > 1 and n_new = n_old then
    delete from public.packfit_revisions where org_id = p_org and revision = v_last.revision;
  end if;
  insert into public.packfit_revisions (org_id, revision, data, saved_by, saved_email) values (p_org, p_base + 1, p_data, auth.uid(), v_email);
  delete from public.packfit_revisions where org_id = p_org and revision in
    (select revision from public.packfit_revisions where org_id = p_org order by revision desc offset 100);

  perform public.packfit_note(p_org, p_note);
  return jsonb_build_object('revision', p_base + 1, 'approvals', v_out);
end $$;

-- ------------------------------------------------------------------ access
alter table public.packfit_orgs      enable row level security;
alter table public.packfit_members   enable row level security;
alter table public.packfit_invites   enable row level security;
alter table public.packfit_documents enable row level security;
alter table public.packfit_revisions enable row level security;
alter table public.packfit_audit     enable row level security;

do $$
declare t text;
begin
  foreach t in array array['orgs', 'members', 'documents', 'revisions', 'audit', 'invites'] loop
    execute format('drop policy if exists packfit_read on public.packfit_%I', t);
    execute format('revoke all on public.packfit_%I from anon, authenticated', t);
    execute format('grant select on public.packfit_%I to authenticated', t);
  end loop;
end $$;
create policy packfit_read on public.packfit_orgs      for select to authenticated using (public.packfit_role(id) is not null);
create policy packfit_read on public.packfit_members   for select to authenticated using (public.packfit_role(org_id) is not null);
create policy packfit_read on public.packfit_documents for select to authenticated using (public.packfit_role(org_id) is not null);
create policy packfit_read on public.packfit_revisions for select to authenticated using (public.packfit_role(org_id) is not null);
create policy packfit_read on public.packfit_audit     for select to authenticated using (public.packfit_role(org_id) is not null);
create policy packfit_read on public.packfit_invites   for select to authenticated using (public.packfit_role(org_id) = 'admin');

do $$
declare f regprocedure;
begin
  for f in select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid = p.pronamespace
           where n.nspname = 'public' and p.proname like 'packfit\_%' loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
  end loop;
end $$;
grant execute on function
  public.packfit_role(uuid), public.packfit_create_org(text, jsonb), public.packfit_accept_invites(),
  public.packfit_invite(uuid, text, text), public.packfit_cancel_invite(uuid, text), public.packfit_set_role(uuid, uuid, text),
  public.packfit_remove_member(uuid, uuid), public.packfit_delete_org(uuid, text), public.packfit_save(uuid, integer, jsonb, text)
  to authenticated;
