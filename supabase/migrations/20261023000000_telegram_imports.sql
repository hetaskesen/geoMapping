-- Browser requests; only the trusted worker may write results.
create table public.telegram_imports (
 id uuid primary key default gen_random_uuid(),
 source_id uuid not null references public.sources(id) on delete cascade,
 days integer not null check (days between 1 and 30),
 status text not null default 'queued' check (status in ('queued','running','completed','failed')),
 message_count integer not null default 0,
 error text,
 created_at timestamptz not null default now(),
 finished_at timestamptz
);
create unique index telegram_import_active on public.telegram_imports(source_id) where status in ('queued','running');
alter table public.telegram_imports enable row level security;
create policy own_imports on public.telegram_imports for select to authenticated
using (exists (select 1 from public.sources where sources.id = source_id));
revoke all on public.telegram_imports from anon, authenticated;
grant select on public.telegram_imports to authenticated;
grant all on public.telegram_imports to service_role;

-- Adding the source and requesting its first import are one transaction.
create function public.add_telegram_import(target_map uuid, source_title text, source_url text, history_days integer)
returns uuid language plpgsql security definer set search_path = '' as $$
declare source uuid; job uuid;
begin
 if auth.uid() is null or not exists (select 1 from public.maps where id = target_map and owner_id = auth.uid()) then
  raise exception 'Map not found.' using errcode = '42501';
 end if;
 if history_days is null or history_days not between 1 and 30 then
  raise exception 'Choose between 1 and 30 days.';
 end if;
 if source_url is null or source_url !~ '^https://t\.me/[a-z][a-z0-9_]{3,31}$' then
  raise exception 'Imports require a public Telegram channel link.';
 end if;
 insert into public.sources(map_id,title,url) values(target_map,source_title,source_url) returning id into source;
 insert into public.telegram_imports(source_id,days) values(source,history_days) returning id into job;
 return job;
end;
$$;
revoke all on function public.add_telegram_import(uuid,text,text,integer) from public, anon;
grant execute on function public.add_telegram_import(uuid,text,text,integer) to authenticated;
-- Owners can review imported posts; existing message RLS isolates each map.
grant select(text, published_at, url) on public.messages to authenticated;
