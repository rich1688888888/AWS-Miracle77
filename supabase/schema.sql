-- Existing classroom identities remain private; only the server can access them.
create table if not exists public.m77_accounts (
  pk text primary key,
  data jsonb not null
);
create table if not exists public.m77_dataset (
  id text primary key check (id = 'current'),
  version text not null,
  rows jsonb not null,
  published_at timestamptz
);
create table if not exists public.m77_insights (
  pk text not null,
  sk text not null,
  data jsonb not null,
  primary key (pk, sk)
);
create table if not exists public.m77_rates (
  key text primary key,
  attempts integer not null,
  expires_at bigint not null
);
create table if not exists public.m77_cache (
  key text primary key,
  data jsonb not null,
  expires_at bigint not null
);
alter table public.m77_cache enable row level security;
revoke all on public.m77_cache from public, anon, authenticated;
grant all on public.m77_cache to service_role;
alter table public.m77_accounts enable row level security;
alter table public.m77_dataset enable row level security;
alter table public.m77_insights enable row level security;
alter table public.m77_rates enable row level security;
revoke all on public.m77_accounts, public.m77_dataset, public.m77_insights, public.m77_rates from public, anon, authenticated;
grant all on public.m77_accounts, public.m77_dataset, public.m77_insights, public.m77_rates to service_role;

create or replace function public.m77_consume(p_key text, p_limit integer, p_expires bigint)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare counter integer;
begin
  insert into public.m77_rates as r (key, attempts, expires_at)
  values (p_key, 1, p_expires)
  on conflict (key) do update set
    attempts = case when r.expires_at <= extract(epoch from now()) then 1 else r.attempts + 1 end,
    expires_at = excluded.expires_at
  where r.expires_at <= extract(epoch from now()) or r.attempts < p_limit
  returning attempts into counter;
  return counter is not null;
end;
$$;
revoke all on function public.m77_consume(text, integer, bigint) from public, anon, authenticated;
grant execute on function public.m77_consume(text, integer, bigint) to service_role;

create or replace function public.m77_change_password(p_pk text, p_version integer, p_salt text, p_hash text)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare updated integer;
begin
  update public.m77_accounts set data = data || jsonb_build_object(
    'salt', p_salt, 'password_hash', p_hash, 'iterations', 600000, 'credential_version', p_version + 1)
  where pk = p_pk and (data->>'credential_version')::integer = p_version;
  get diagnostics updated = row_count;
  return updated = 1;
end;
$$;
revoke all on function public.m77_change_password(text, integer, text, text) from public, anon, authenticated;
grant execute on function public.m77_change_password(text, integer, text, text) to service_role;

create or replace function public.m77_cleanup()
returns void language plpgsql security invoker set search_path = '' as $$
begin
  delete from public.m77_rates where expires_at <= extract(epoch from now());
  delete from public.m77_cache where expires_at <= extract(epoch from now());
  delete from public.m77_accounts where pk like 'session#%' and (data->>'expires_at')::bigint <= extract(epoch from now());
  delete from public.m77_insights where (data->>'expires_at')::bigint <= extract(epoch from now());
end;
$$;
revoke all on function public.m77_cleanup() from public, anon, authenticated;
grant execute on function public.m77_cleanup() to service_role;

-- Compare-and-swap prevents a stale synchronizer from overwriting a newer publication.
create or replace function public.m77_publish_dataset(p_expected text, p_version text, p_rows jsonb, p_published_at timestamptz)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare changed integer;
begin
  if p_version !~ '^[a-f0-9]{64}$' or jsonb_typeof(p_rows) <> 'array' or jsonb_array_length(p_rows) = 0 then
    raise exception 'Invalid dataset';
  end if;
  update public.m77_dataset set version=p_version, rows=p_rows, published_at=p_published_at
  where id='current' and version=p_expected and p_published_at is not null
    and (published_at is null or p_published_at >= published_at);
  get diagnostics changed = row_count;
  return changed=1;
end;
$$;
revoke all on function public.m77_publish_dataset(text,text,jsonb,timestamptz) from public, anon, authenticated;
grant execute on function public.m77_publish_dataset(text,text,jsonb,timestamptz) to service_role;
