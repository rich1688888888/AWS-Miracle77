create table if not exists public.m77_recovery (
 pk text primary key, digest text not null, version integer not null, expires timestamptz not null
);
alter table public.m77_recovery enable row level security;
revoke all on public.m77_recovery from public,anon,authenticated;
grant select,delete on public.m77_recovery to service_role;
create or replace function public.m77_redeem(p_pk text,p_digest text,p_salt text,p_hash text)
returns boolean language plpgsql security invoker set search_path='' as $$
declare v integer;
begin
 delete from public.m77_recovery where pk=p_pk and digest=p_digest and expires>clock_timestamp() returning version into v;
 if not found or not exists(select 1 from public.m77_accounts where pk=p_pk and data->>'enabled'='true' and data->>'kind'='student') then return false; end if;
 return public.m77_change_password(p_pk,v,p_salt,p_hash);
end; $$;
revoke all on function public.m77_redeem(text,text,text,text) from public,anon,authenticated;
grant execute on function public.m77_redeem(text,text,text,text) to service_role;
