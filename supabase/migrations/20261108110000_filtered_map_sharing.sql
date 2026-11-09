-- A link captures source IDs and day ranges, not just an unfiltered map ID.
-- Legacy links retain their existing snapshots; new links use saved filters.
alter table public.map_shares add column source_filters jsonb;

create function private.filtered_shared_map_data(target_map uuid,source_filters jsonb,as_of timestamptz) returns jsonb
language sql stable security definer set search_path='' as $$
select jsonb_build_object('name',maps.name,'filter_days',coalesce((
  select jsonb_agg(distinct f.days order by f.days) from jsonb_to_recordset(source_filters) as f(source_id uuid,days integer)
),'[]'::jsonb),'events',coalesce((
  select jsonb_agg(jsonb_build_object(
    'id',e.id,'title',e.title,'latitude',e.latitude,'longitude',e.longitude,
    'occurred_at',e.occurred_at,'source_url',m.url,'reported_at',m.published_at,'location_assessment',e.location_assessment
  ) order by coalesce(e.occurred_at,m.published_at) desc,e.id desc)
  from public.events e join public.messages m on m.id=e.message_id
  join public.sources s on s.id=m.source_id
  join jsonb_to_recordset(source_filters) as f(source_id uuid,days integer) on f.source_id=s.id
  where s.map_id=maps.id
    and (f.days=0 or coalesce(e.occurred_at,m.published_at)>=as_of-make_interval(days=>f.days))
    and coalesce(e.occurred_at,m.published_at)<=as_of
    and (private.point_in_region(e.longitude,e.latitude,-180,-90,180,90)
      or (nullif(e.location_assessment->>'geometry_source','') is not null
          and private.area_in_region(e.location_assessment->'geometry',-180,-90,180,90)))
),'[]'::jsonb)) from public.maps where id=target_map;
$$;
revoke all on function private.filtered_shared_map_data(uuid,jsonb,timestamptz) from public,anon,authenticated;

drop function public.create_map_share(uuid);
create function public.create_map_share(target_map uuid,source_filters jsonb default null) returns uuid
language plpgsql security definer set search_path='' as $$
declare owner uuid; saved_plan text; share_token uuid; filters jsonb;
begin
  if auth.uid() is null then raise exception 'Log in to share a map.' using errcode='42501'; end if;
  select owner_id into owner from public.maps where id=target_map;
  if owner is distinct from auth.uid() then raise exception 'Map not found.' using errcode='42501'; end if;
  select plan into saved_plan from public.profiles where id=owner for update;
  if saved_plan is null or saved_plan not in ('individual','business') then
    raise exception 'Map sharing requires Individual or Business Premium.' using errcode='42501'; end if;
  -- Older clients default to 14 days instead of exposing the entire history.
  filters:=coalesce(source_filters,(select coalesce(jsonb_agg(jsonb_build_object('source_id',s.id,'days',14)),'[]'::jsonb) from public.sources s where map_id=target_map));
  if jsonb_typeof(filters)<>'array' then raise exception 'Invalid share filters.' using errcode='22023'; end if;
  if exists(select 1 from jsonb_array_elements(filters) value where jsonb_typeof(value)<>'object'
      or not(value ? 'source_id') or not(value ? 'days') or jsonb_typeof(value->'source_id')<>'string' or jsonb_typeof(value->'days')<>'number') then
    raise exception 'Invalid share filters.' using errcode='22023'; end if;
  if exists(select 1 from jsonb_to_recordset(filters) as f(source_id uuid,days numeric)
    where f.days not in (0,1,3,7,14,30) or not exists(select 1 from public.sources where id=f.source_id and map_id=target_map))
    or exists(select 1 from jsonb_to_recordset(filters) as f(source_id uuid,days numeric) group by f.source_id having count(*)>1) then
    raise exception 'Choose valid date ranges for sources in this map.' using errcode='22023'; end if;
  insert into public.map_shares(map_id,snapshot,source_filters)
    values(target_map,private.filtered_shared_map_data(target_map,filters,now()),filters) returning token into share_token;
  return share_token;
end;
$$;
revoke all on function public.create_map_share(uuid,jsonb) from public,anon;
grant execute on function public.create_map_share(uuid,jsonb) to authenticated;

create or replace function public.read_map_share(share_token uuid) returns jsonb
language plpgsql stable security definer set search_path='' as $$
declare shared public.map_shares; payload jsonb;
begin
  select * into shared from public.map_shares where token=share_token;
  if not found then raise exception 'This shared map is unavailable.' using errcode='P0002'; end if;
  if auth.uid() is null then payload:=shared.snapshot;
  elsif shared.source_filters is not null then payload:=private.filtered_shared_map_data(shared.map_id,shared.source_filters,now());
  else payload:=private.shared_map_data(shared.map_id); end if;
  return payload || jsonb_build_object('shared_at',shared.created_at,'snapshot',auth.uid() is null);
end;
$$;

-- Correction submissions follow the same source/date visibility as the link.
create or replace function public.submit_location_correction(target_event bigint,issue text,note text,submission_id uuid,share_token uuid default null) returns void
language plpgsql security definer set search_path='' as $$
declare
  e public.events; m public.messages; s public.sources; owner uuid;
  shared public.map_shares; snapshot_event jsonb; use_snapshot boolean:=false;
  allowed boolean:=false; context_map uuid;
begin
  if submission_id is null or issue is null or issue not in ('wrong_country','wrong_city','wrong_position','other')
    or note is null or length(trim(note)) not between 1 and 1000 then
    raise exception 'Choose an issue and add a note of up to 1,000 characters.' using errcode='22023';
  end if;
  select * into e from public.events where id=target_event;
  if found then
    select * into m from public.messages where id=e.message_id;
    select * into s from public.sources where id=m.source_id;
    select owner_id into owner from public.maps where id=s.map_id;
    allowed:=auth.uid() is not null and owner=auth.uid();
    context_map:=s.map_id;
  end if;
  if not coalesce(allowed,false) and share_token is not null then
    select * into shared from public.map_shares where token=share_token;
    if found then
      select value into snapshot_event from jsonb_array_elements(coalesce(shared.snapshot->'events','[]'::jsonb))
        where value->>'id'=target_event::text limit 1;
      if auth.uid() is not null and e.id is not null and s.map_id=shared.map_id and (
        shared.source_filters is null or exists(
          select 1 from jsonb_to_recordset(shared.source_filters) as f(source_id uuid,days integer)
          where f.source_id=s.id and (f.days=0 or coalesce(e.occurred_at,m.published_at)>=now()-make_interval(days=>f.days))
            and coalesce(e.occurred_at,m.published_at)<=now()
        )
      ) then allowed:=true; context_map:=shared.map_id;
      elsif snapshot_event is not null then
        allowed:=true; use_snapshot:=true; context_map:=shared.map_id;
      end if;
    end if;
  end if;
  if not coalesce(allowed,false) then raise exception 'This report is unavailable. Reopen the map and try again.' using errcode='42501'; end if;
  insert into public.location_corrections(id,user_id,event_id,message_id,canonical_message_id,map_id,
    event_title,source_url,reported_latitude,reported_longitude,reported_geometry,issue,note)
  values(submission_id,auth.uid(),case when not use_snapshot then e.id end,
    case when not use_snapshot then m.id end,case when not use_snapshot then coalesce(m.shared_message_id,m.id) end,context_map,
    case when use_snapshot then snapshot_event->>'title' else e.title end,
    case when use_snapshot then snapshot_event->>'source_url' else m.url end,
    case when use_snapshot then (snapshot_event->>'latitude')::float8 else e.latitude end,
    case when use_snapshot then (snapshot_event->>'longitude')::float8 else e.longitude end,
    case when use_snapshot then snapshot_event->'location_assessment'->'geometry' else e.location_assessment->'geometry' end,
    issue,trim(note)) on conflict(id) do nothing;
end;
$$;
