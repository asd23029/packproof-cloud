-- Repeated requests. When an answer is lost on the way back, the browser sends the same request again
-- with the same key; the functions below recognise it and answer again without writing twice.
-- Safe to run more than once, and after running 20261224 again.

create table if not exists public.packfit_requests (
  user_id   uuid not null references auth.users (id) on delete cascade,
  id        uuid not null,
  org_id    uuid references public.packfit_orgs (id) on delete cascade,
  revision  integer,
  digest    text,
  at        timestamptz not null default now(),
  primary key (user_id, id)
);
create index if not exists packfit_requests_org on public.packfit_requests (org_id);
alter table public.packfit_requests enable row level security;
revoke all on public.packfit_requests from public, anon, authenticated;      -- used by the functions only

-- ------------------------------------------------------------------ companies
drop function if exists public.packfit_create_org(text, jsonb);
create or replace function public.packfit_create_org(p_name text, p_data jsonb, p_request uuid default null) returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_org uuid; v_email text := public.packfit_email();
begin
  if p_request is not null then
    -- A second copy arriving at the same time waits here until the first one is finished.
    insert into public.packfit_requests (user_id, id) values (auth.uid(), p_request) on conflict do nothing;
    if not found then
      select org_id into v_org from public.packfit_requests where user_id = auth.uid() and id = p_request;
      return v_org;
    end if;
  end if;
  if (select count(*) from public.packfit_orgs where created_by = auth.uid()) >= 5 then
    raise exception 'too_many' using errcode = 'PT429';
  end if;
  perform public.packfit_check_shape(p_data);
  insert into public.packfit_orgs (name, created_by) values (btrim(p_name), auth.uid()) returning id into v_org;
  insert into public.packfit_members (org_id, user_id, email, role) values (v_org, auth.uid(), v_email, 'admin');
  insert into public.packfit_documents (org_id, revision, data, saved_email) values (v_org, 1, p_data, v_email);
  insert into public.packfit_revisions (org_id, revision, data, saved_by, saved_email) values (v_org, 1, p_data, auth.uid(), v_email);
  perform public.packfit_note(v_org, '建立公司工作區「' || btrim(p_name) || '」');
  update public.packfit_requests set org_id = v_org where user_id = auth.uid() and id = p_request;
  return v_org;
end $$;

-- Deleting a company that is already gone is done, not an error.
create or replace function public.packfit_delete_org(p_org uuid, p_name text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if not exists (select 1 from public.packfit_orgs where id = p_org) then return; end if;
  perform public.packfit_require(p_org, array['admin']);
  delete from public.packfit_orgs where id = p_org and name = btrim(p_name);
  if not found then raise exception 'name_mismatch' using errcode = 'PT422'; end if;
end $$;

-- ------------------------------------------------------------------ members: only a real change is logged
create or replace function public.packfit_invite(p_org uuid, p_email text, p_role text) returns void
language plpgsql security definer set search_path = '' as $$
declare v_email text := lower(btrim(p_email));
begin
  perform public.packfit_require(p_org, array['admin']);
  if exists (select 1 from public.packfit_members where org_id = p_org and email = v_email) then
    raise exception 'already_member' using errcode = 'PT409';
  end if;
  insert into public.packfit_invites as i (org_id, email, role) values (p_org, v_email, p_role)
  on conflict (org_id, email) do update set role = excluded.role, created_at = now() where i.role <> excluded.role;
  if found then perform public.packfit_note(p_org, '邀請 ' || v_email); end if;
end $$;

create or replace function public.packfit_cancel_invite(p_org uuid, p_email text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  perform public.packfit_require(p_org, array['admin']);
  delete from public.packfit_invites where org_id = p_org and email = lower(btrim(p_email));
  if found then perform public.packfit_note(p_org, '取消邀請 ' || lower(btrim(p_email))); end if;
end $$;

create or replace function public.packfit_set_role(p_org uuid, p_user uuid, p_role text) returns void
language plpgsql security definer set search_path = '' as $$
declare v_email text; v_role text;
begin
  perform public.packfit_require(p_org, array['admin']);
  perform 1 from public.packfit_orgs where id = p_org for update;
  select email, role into v_email, v_role from public.packfit_members where org_id = p_org and user_id = p_user;
  if v_email is null then raise exception 'not_found' using errcode = 'PT404'; end if;
  if v_role = p_role then return; end if;
  update public.packfit_members set role = p_role where org_id = p_org and user_id = p_user;
  perform public.packfit_keep_admin(p_org);
  perform public.packfit_note(p_org, '將 ' || v_email || ' 的角色改為 ' || p_role);
end $$;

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
  if v_email is null then return; end if;
  perform public.packfit_note(p_org, '移除成員 ' || v_email);
  delete from public.packfit_members where org_id = p_org and user_id = p_user;
  perform public.packfit_keep_admin(p_org);
end $$;

-- ------------------------------------------------------------------ the shared document
-- Saves a new revision. `p_base` is the revision the caller edited; a newer one means someone else
-- saved in between and nothing is written (409). Returns { revision, approvals }. `p_request` marks the
-- request: the same one arriving again gets the answer of the first and writes nothing.
drop function if exists public.packfit_save(uuid, integer, jsonb, text);
create or replace function public.packfit_save(p_org uuid, p_base integer, p_data jsonb, p_note text default null, p_request uuid default null)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  v_role text := public.packfit_require(p_org, array['admin', 'manager', 'editor']);
  v_email text := public.packfit_email();
  v_doc public.packfit_documents;
  v_last public.packfit_revisions;
  v_old jsonb; v_new jsonb; v_item jsonb; v_match jsonb; v_out jsonb := '[]';
  v_today date := (now() at time zone 'Asia/Taipei')::date;
  n_old integer; n_new integer; i integer; v_digest text := md5(p_data::text); v_done public.packfit_requests;
begin
  perform public.packfit_check_shape(p_data);
  select * into v_doc from public.packfit_documents where org_id = p_org for update;
  if p_request is not null then
    select * into v_done from public.packfit_requests where user_id = auth.uid() and id = p_request;
    if found then
      if v_done.org_id is distinct from p_org or v_done.digest is distinct from v_digest then
        raise exception 'invalid' using errcode = 'PT422', detail = 'request';
      end if;
      -- Approvals are append-only, so those of the first answer are the first ones of today's list.
      select coalesce(jsonb_agg(value order by n), '[]') into v_out
        from jsonb_array_elements(v_doc.data -> 'approvals') with ordinality as a(value, n) where n <= jsonb_array_length(p_data -> 'approvals');
      return jsonb_build_object('revision', v_done.revision, 'approvals', v_out);
    end if;
  end if;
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
  if p_request is not null then
    insert into public.packfit_requests (user_id, id, org_id, revision, digest) values (auth.uid(), p_request, p_org, p_base + 1, v_digest);
    delete from public.packfit_requests where user_id = auth.uid() and at < now() - interval '7 days';
  end if;
  return jsonb_build_object('revision', p_base + 1, 'approvals', v_out);
end $$;

-- ------------------------------------------------------------------ access
revoke all on function public.packfit_create_org(text, jsonb, uuid), public.packfit_save(uuid, integer, jsonb, text, uuid) from public, anon, authenticated;
grant execute on function public.packfit_create_org(text, jsonb, uuid), public.packfit_save(uuid, integer, jsonb, text, uuid) to authenticated;
