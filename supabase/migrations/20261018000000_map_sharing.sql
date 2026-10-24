-- Share links are bearer capabilities. Public visitors see the frozen snapshot;
-- authenticated viewers can see the map's current events through the same link.
create table public.map_shares (
  token uuid primary key default gen_random_uuid(),
  map_id uuid not null references public.maps(id) on delete cascade,
  created_at timestamptz not null default now(),
  snapshot jsonb not null
);
alter table public.map_shares enable row level security;
revoke all on public.map_shares from anon, authenticated;
grant all on public.map_shares to service_role;

-- Only safe, intentionally shared fields enter the snapshot or shared response.
create function private.shared_map_data(target_map uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object('name', maps.name, 'events', coalesce((
    select jsonb_agg(jsonb_build_object(
      'id', e.id, 'title', e.title, 'latitude', e.latitude, 'longitude', e.longitude,
      'occurred_at', e.occurred_at, 'source_url', m.url
    ) order by e.id)
    from public.events e join public.messages m on m.id = e.message_id
    join public.sources s on s.id = m.source_id where s.map_id = maps.id
  ), '[]'::jsonb)) from public.maps where maps.id = target_map;
$$;
revoke all on function private.shared_map_data(uuid) from public, anon, authenticated;

create function public.create_map_share(target_map uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare
  owner uuid;
  saved_plan text;
  share_token uuid;
begin
  if auth.uid() is null then
    raise exception 'Log in to share a map.' using errcode = '42501';
  end if;
  select owner_id into owner from public.maps where id = target_map;
  if owner is distinct from auth.uid() then
    raise exception 'Map not found.' using errcode = '42501';
  end if;
  -- Serialize against plan changes so a downgrade cannot race link creation.
  select plan into saved_plan from public.profiles where id = owner for update;
  if saved_plan is null or saved_plan not in ('individual', 'business') then
    raise exception 'Map sharing requires Individual or Business Premium.' using errcode = '42501';
  end if;
  insert into public.map_shares(map_id, snapshot)
    values (target_map, private.shared_map_data(target_map)) returning token into share_token;
  return share_token;
end;
$$;
revoke all on function public.create_map_share(uuid) from public, anon;
grant execute on function public.create_map_share(uuid) to authenticated;

create function public.read_map_share(share_token uuid) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
declare
  shared public.map_shares;
  payload jsonb;
begin
  select * into shared from public.map_shares where token = share_token;
  if not found then
    raise exception 'This shared map is unavailable.' using errcode = 'P0002';
  end if;
  if auth.uid() is null then
    payload := shared.snapshot;
  else
    payload := private.shared_map_data(shared.map_id);
  end if;
  return payload || jsonb_build_object('shared_at', shared.created_at, 'snapshot', auth.uid() is null);
end;
$$;
revoke all on function public.read_map_share(uuid) from public;
grant execute on function public.read_map_share(uuid) to anon, authenticated;
