-- Supabase Auth owns identity. Plans are changed only by trusted backend code.
create schema if not exists private;
revoke all on schema private from public;

create table public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  name text not null default 'New user' check (length(trim(name)) between 1 and 80),
  plan text not null default 'free' check (plan in ('free', 'individual', 'business')),
  created_at timestamptz not null default now()
);
create table public.maps (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null default auth.uid() references public.profiles(id) on delete cascade,
  name text not null check (length(trim(name)) between 1 and 80),
  created_at timestamptz not null default now()
);
create index maps_owner on public.maps(owner_id);
create table public.sources (
  id uuid primary key default gen_random_uuid(),
  map_id uuid not null references public.maps(id) on delete cascade,
  title text not null check (length(trim(title)) between 1 and 80),
  url text not null check (length(url) <= 2048 and url ~ '^https://t\.me/([a-z][a-z0-9_]{3,31}|\+[A-Za-z0-9_-]+|joinchat/[A-Za-z0-9_-]+)$'
    and url not in ('https://t.me/share', 'https://t.me/proxy', 'https://t.me/socks', 'https://t.me/login', 'https://t.me/joinchat')),
  status text not null default 'pending' check (status in ('pending', 'imported', 'failed')),
  last_imported_at timestamptz,
  created_at timestamptz not null default now(),
  unique(map_id, url)
);
create table public.messages (
  id bigint generated always as identity primary key,
  source_id uuid not null references public.sources(id) on delete cascade,
  channel_id bigint not null,
  message_id bigint not null,
  published_at timestamptz not null,
  text text not null,
  edited_at timestamptz,
  url text not null,
  media_type text,
  raw_json jsonb,
  unique(source_id, channel_id, message_id)
);
create table public.events (
  id bigint generated always as identity primary key,
  message_id bigint not null references public.messages(id) on delete cascade,
  title text not null check (length(trim(title)) between 1 and 200),
  latitude double precision not null check (latitude between -90 and 90),
  longitude double precision not null check (longitude between -180 and 180),
  occurred_at timestamptz,
  created_at timestamptz not null default now()
);
create index events_message on public.events(message_id);

create function private.create_profile() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles(id) values (new.id);
  return new;
end;
$$;
create trigger create_profile after insert on auth.users
for each row execute function private.create_profile();
-- Include accounts that were created before this migration.
insert into public.profiles(id) select id from auth.users on conflict do nothing;

-- Lock the owner's profile to serialize concurrent creates across all their maps.
-- Clients cannot move rows between owners/maps, so inserts cover quota changes.
create function private.check_limits() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  owner uuid;
  owner_plan text;
begin
  if tg_table_name = 'maps' then
    owner := new.owner_id;
  else
    select owner_id into owner from public.maps where id = new.map_id;
  end if;
  select plan into owner_plan from public.profiles where id = owner for update;
  if owner_plan = 'free' then
    if tg_table_name = 'maps' then
      if exists (select 1 from public.maps where owner_id = owner) then
        raise exception 'The Free plan allows one map.' using errcode = '23514';
      end if;
    elsif (select count(*) from public.sources where map_id = new.map_id) >= 3 then
      raise exception 'The Free plan allows three sources per map.' using errcode = '23514';
    end if;
  end if;
  return new;
end;
$$;
create trigger maps_limit before insert on public.maps
for each row execute function private.check_limits();
create trigger sources_limit before insert on public.sources
for each row execute function private.check_limits();

alter table public.profiles enable row level security;
alter table public.maps enable row level security;
alter table public.sources enable row level security;
alter table public.messages enable row level security;
alter table public.events enable row level security;

create policy own_profile_read on public.profiles for select to authenticated using (id = (select auth.uid()));
create policy own_profile_update on public.profiles for update to authenticated using (id = (select auth.uid())) with check (id = (select auth.uid()));
create policy own_maps on public.maps for all to authenticated using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));
create policy own_sources on public.sources for all to authenticated
using (exists (select 1 from public.maps where maps.id = sources.map_id and owner_id = (select auth.uid())))
with check (exists (select 1 from public.maps where maps.id = sources.map_id and owner_id = (select auth.uid())));
-- Workers write raw messages and extracted events; browsers only read events.
create policy own_messages_read on public.messages for select to authenticated
using (exists (select 1 from public.sources where sources.id = messages.source_id));
create policy own_events_read on public.events for select to authenticated
using (exists (select 1 from public.messages where messages.id = events.message_id));

-- Explicit column grants prevent plan changes, row reassignment, and fake ingestion.
revoke all on public.profiles, public.maps, public.sources, public.messages, public.events from anon, authenticated;
grant select on public.profiles, public.maps, public.sources, public.events to authenticated;
grant update(name) on public.profiles, public.maps to authenticated;
grant insert(name) on public.maps to authenticated;
grant delete on public.maps, public.sources to authenticated;
grant insert(map_id, title, url) on public.sources to authenticated;
grant update(title) on public.sources to authenticated;
-- Needed for the events ownership policy; raw message contents remain private.
grant select(id, source_id) on public.messages to authenticated;
grant all on public.profiles, public.maps, public.sources, public.messages, public.events to service_role;
grant usage, select on sequence public.messages_id_seq, public.events_id_seq to service_role;
revoke all on function private.create_profile(), private.check_limits() from public;
