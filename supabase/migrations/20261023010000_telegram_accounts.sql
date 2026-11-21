-- Session credentials never enter an exposed schema. Ciphertext is encrypted by
-- the API/worker using a server-held key and bound to the GeoMapper owner ID.
create table private.telegram_connections (
 owner_id uuid primary key references public.profiles(id) on delete cascade,
 id uuid not null unique default gen_random_uuid(),
 session_ciphertext text not null,
 connected_at timestamptz not null default now()
);
create table private.telegram_logins (
 owner_id uuid primary key references public.profiles(id) on delete cascade,
 challenge_ciphertext text,
 expires_at timestamptz,
 attempts integer not null default 0,
 password_required boolean not null default false,
 last_requested_at timestamptz not null default now(),
 window_started_at timestamptz not null default now(),
 request_count integer not null default 1
);
revoke all on private.telegram_connections, private.telegram_logins from public, anon, authenticated;
grant usage on schema private to service_role;
grant all on private.telegram_connections, private.telegram_logins to service_role;

alter table public.telegram_imports add column connection_id uuid;
-- Existing jobs cannot silently keep using the operator's Telegram identity.
update public.telegram_imports set status='failed', error='Connect your Telegram account and add this source again.', finished_at=now()
where status in ('queued','running');

create or replace function public.add_telegram_import(target_map uuid, source_title text, source_url text, history_days integer)
returns uuid language plpgsql security definer set search_path = '' as $$
declare source uuid; job uuid; connection uuid;
begin
 -- Check map ownership before writing on the caller's behalf.
 if auth.uid() is null or not exists (select 1 from public.maps where id = target_map and owner_id = auth.uid()) then
  raise exception 'Map not found.' using errcode = '42501';
 end if;
 select id into connection from private.telegram_connections where owner_id=auth.uid() for share;
 if connection is null then
  raise exception 'Connect your Telegram account before adding a channel.';
 end if;
 if history_days is null or history_days not between 1 and 30 then
  raise exception 'Choose between 1 and 30 days.';
 end if;
 -- Public usernames or invite links. The worker checks existing access and never joins.
 if source_url is null or source_url !~ '^https://t\.me/([a-z][a-z0-9_]{3,31}|\+[A-Za-z0-9_-]+|joinchat/[A-Za-z0-9_-]+)$' then
  raise exception 'Use a Telegram channel or invite link.';
 end if;
 -- Save the source and its queued import in the same transaction.
 insert into public.sources(map_id,title,url) values(target_map,source_title,source_url) returning id into source;
 insert into public.telegram_imports(source_id,days,connection_id) values(source,history_days,connection) returning id into job;
 return job;
end;
$$;
