-- Known event/observation dates take precedence over report publication dates.
-- A message's date is a coarse prefilter; the UI filters each event separately.
alter table public.messages add column effective_at timestamptz;
alter table public.messages add column first_imported_at timestamptz not null default now();
update public.messages m set effective_at=coalesce((select max(coalesce(e.occurred_at,m.published_at)) from public.events e where e.message_id=m.id),m.published_at);
alter table public.messages alter column effective_at set not null;
grant select(effective_at) on public.messages to authenticated;
create index messages_source_effective_date on public.messages(source_id,effective_at desc);
create function private.set_message_effective_date() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  new.effective_at:=coalesce((select max(coalesce(e.occurred_at,new.published_at)) from public.events e where e.message_id=new.id),new.published_at);
  return new;
end;
$$;
revoke all on function private.set_message_effective_date() from public,anon,authenticated;
create trigger set_message_effective_date before insert or update of published_at on public.messages
for each row execute function private.set_message_effective_date();
create function private.refresh_event_date() returns trigger
language plpgsql security definer set search_path='' as $$
declare target bigint;
begin
  target:=case when tg_op='DELETE' then old.message_id else new.message_id end;
  update public.messages m set effective_at=coalesce((select max(coalesce(e.occurred_at,m.published_at)) from public.events e where e.message_id=m.id),m.published_at) where m.id=target;
  if tg_op='UPDATE' and old.message_id<>new.message_id then
    update public.messages m set effective_at=coalesce((select max(coalesce(e.occurred_at,m.published_at)) from public.events e where e.message_id=m.id),m.published_at) where m.id=old.message_id;
  end if;
  return null;
end;
$$;
revoke all on function private.refresh_event_date() from public,anon,authenticated;
create trigger refresh_event_date after insert or update or delete on public.events for each row execute function private.refresh_event_date();
drop policy free_message_history on public.messages;
create policy free_message_history on public.messages as restrictive for select to authenticated using(
  effective_at>=now()-interval '14 days' or exists(select 1 from public.profiles where id=auth.uid() and plan in ('individual','business'))
);
create policy free_event_history on public.events as restrictive for select to authenticated using(
  coalesce(occurred_at,(select published_at from public.messages where id=events.message_id))>=now()-interval '14 days'
  or exists(select 1 from public.profiles where id=auth.uid() and plan in ('individual','business'))
);

create table public.watched_regions (
  id uuid primary key default gen_random_uuid(),
  map_id uuid not null references public.maps(id) on delete cascade,
  name text not null check(length(trim(name)) between 1 and 80),
  west double precision not null check(west between -180 and 180),
  south double precision not null check(south between -90 and 90),
  east double precision not null check(east between -180 and 180),
  north double precision not null check(north between -90 and 90),
  enabled boolean not null default true,
  created_at timestamptz not null default now(),
  check(south<north and west<>east)
);
alter table public.watched_regions enable row level security;
create policy own_watched_regions on public.watched_regions for all to authenticated
using(exists(select 1 from public.maps where id=watched_regions.map_id and owner_id=auth.uid()))
with check(exists(select 1 from public.maps where id=watched_regions.map_id and owner_id=auth.uid()));
revoke all on public.watched_regions from public,anon,authenticated;
grant select,delete on public.watched_regions to authenticated;
grant insert(map_id,name,west,south,east,north) on public.watched_regions to authenticated;
grant update(name,enabled,west,south,east,north) on public.watched_regions to authenticated;
grant all on public.watched_regions to service_role;
create index watched_regions_map on public.watched_regions(map_id) where enabled;

create table public.region_alerts (
  id uuid primary key default gen_random_uuid(),
  region_id uuid not null references public.watched_regions(id) on delete cascade,
  message_id bigint not null references public.messages(id) on delete cascade,
  event_id bigint references public.events(id) on delete set null,
  title text not null,
  source_title text not null,
  source_url text not null,
  event_date timestamptz not null,
  date_basis text not null,
  latitude double precision,
  longitude double precision,
  created_at timestamptz not null default now(),
  read_at timestamptz,
  unique(region_id,message_id)
);
alter table public.region_alerts enable row level security;
create policy own_region_alerts on public.region_alerts for all to authenticated
using(exists(select 1 from public.watched_regions where id=region_alerts.region_id))
with check(exists(select 1 from public.watched_regions where id=region_alerts.region_id));
revoke all on public.region_alerts from public,anon,authenticated;
grant select on public.region_alerts to authenticated;
grant update(read_at) on public.region_alerts to authenticated;
grant all on public.region_alerts to service_role;
create index region_alerts_region_date on public.region_alerts(region_id,created_at desc);

-- Geometric helpers support rectangles across the date line and publisher
-- polygon areas (including holes) without inventing a centroid or needing PostGIS.
create function private.point_in_region(x double precision,y double precision,w double precision,s double precision,e double precision,n double precision) returns boolean
language sql immutable set search_path='' as $$
select x is not null and y is not null and y between s and n and
(case when w<=e then x between w and e else x>=w or x<=e end);
$$;
create function private.point_in_ring(x double precision,y double precision,ring jsonb) returns boolean
language plpgsql immutable set search_path='' as $$
declare i integer; j integer; xi float8; yi float8; xj float8; yj float8; inside boolean:=false;
begin
  if jsonb_typeof(ring)<>'array' or jsonb_array_length(ring)<4 then return false; end if;
  j:=jsonb_array_length(ring)-1;
  for i in 0..jsonb_array_length(ring)-1 loop
    xi:=(ring->i->>0)::float8; yi:=(ring->i->>1)::float8;
    xj:=(ring->j->>0)::float8; yj:=(ring->j->>1)::float8;
    if abs((x-xi)*(yj-yi)-(y-yi)*(xj-xi))<0.000000001 and x between least(xi,xj) and greatest(xi,xj) and y between least(yi,yj) and greatest(yi,yj) then return true; end if;
    if (yi>y)<>(yj>y) then
      if x < (xj-xi)*(y-yi)/(yj-yi)+xi then inside:=not inside; end if;
    end if;
    j:=i;
  end loop;
  return inside;
exception when others then return false;
end;
$$;
create function private.segment_crosses_region(x1 float8,y1 float8,x2 float8,y2 float8,w float8,s float8,e float8,n float8) returns boolean
language plpgsql immutable set search_path='' as $$
declare t float8; v float8;
begin
  if private.point_in_region(x1,y1,w,s,e,n) or private.point_in_region(x2,y2,w,s,e,n) then return true; end if;
  if x1<>x2 then
    foreach v in array array[w,e] loop t:=(v-x1)/(x2-x1); if t between 0 and 1 and y1+t*(y2-y1) between s and n then return true; end if; end loop;
  end if;
  if y1<>y2 then
    foreach v in array array[s,n] loop t:=(v-y1)/(y2-y1); if t between 0 and 1 and x1+t*(x2-x1) between w and e then return true; end if; end loop;
  end if;
  return false;
end;
$$;
create function private.area_in_region(g jsonb,w float8,s float8,e float8,n float8) returns boolean
language plpgsql immutable set search_path='' as $$
declare polygons jsonb; poly jsonb; raw_poly jsonb; raw_ring jsonb; ring jsonb; a jsonb; b jsonb; i integer; x float8; y float8; previous_x float8; anchor_x float8; hole boolean;
begin
  if w>e then return private.area_in_region(g,w,s,180,n) or private.area_in_region(g,-180,s,e,n); end if;
  polygons:=case when g->>'type'='Polygon' then jsonb_build_array(g->'coordinates') when g->>'type'='MultiPolygon' then g->'coordinates' else '[]'::jsonb end;
  for raw_poly in select value from jsonb_array_elements(polygons) loop
    poly:='[]'::jsonb; anchor_x:=null;
    -- Unwrap short polygon edges around this rectangle, so a polygon crossing
    -- 180 degrees does not become a 358-degree area across the rest of the world.
    for raw_ring in select value from jsonb_array_elements(raw_poly) loop
      ring:='[]'::jsonb; previous_x:=coalesce(anchor_x,(w+e)/2);
      for a in select value from jsonb_array_elements(raw_ring) loop
        x:=(a->>0)::float8; x:=x+360*round((previous_x-x)/360);
        if anchor_x is null then anchor_x:=x; end if;
        ring:=ring || jsonb_build_array(jsonb_build_array(x,(a->>1)::float8)); previous_x:=x;
      end loop;
      poly:=poly || jsonb_build_array(ring);
    end loop;
    for ring in select value from jsonb_array_elements(poly) loop
      if jsonb_typeof(ring)='array' and jsonb_array_length(ring)>=4 then
        for i in 1..jsonb_array_length(ring)-1 loop
          a:=ring->(i-1); b:=ring->i;
          if private.segment_crosses_region((a->>0)::float8,(a->>1)::float8,(b->>0)::float8,(b->>1)::float8,w,s,e,n) then return true; end if;
        end loop;
      end if;
    end loop;
    foreach x in array array[w,e] loop foreach y in array array[s,n] loop
      if private.point_in_ring(x,y,poly->0) then
        hole:=false;
        if jsonb_array_length(poly)>1 then
          for i in 1..jsonb_array_length(poly)-1 loop if private.point_in_ring(x,y,poly->i) then hole:=true; end if; end loop;
        end if;
        if not hole then return true; end if;
      end if;
    end loop; end loop;
  end loop;
  return false;
exception when others then return false;
end;
$$;
revoke all on function private.point_in_region(float8,float8,float8,float8,float8,float8),private.point_in_ring(float8,float8,jsonb),private.segment_crosses_region(float8,float8,float8,float8,float8,float8,float8,float8),private.area_in_region(jsonb,float8,float8,float8,float8) from public,anon,authenticated;

create function private.create_region_alert() returns trigger
language plpgsql security definer set search_path='' as $$
declare m public.messages; canonical public.messages; src public.sources; r public.watched_regions; recent boolean;
begin
  select * into m from public.messages where id=new.message_id;
  if m.source_id is null then return new; end if;
  select * into src from public.sources where id=m.source_id;
  if m.shared_message_id is not null then select * into canonical from public.messages where id=m.shared_message_id; end if;
  for r in select * from public.watched_regions where map_id=src.map_id and enabled loop
    recent:=m.published_at>=r.created_at;
    -- EONET observations often have only a UTC date. Newly collected observations
    -- from that day qualify; already cached historical data does not.
    if not recent and m.raw_json->'provider_keys' ? 'nasa_eonet' then
      recent:=m.published_at>=(date_trunc('day',r.created_at at time zone 'UTC') at time zone 'UTC')
        and coalesce(canonical.first_imported_at,m.first_imported_at)>=r.created_at;
    end if;
    if recent and (private.point_in_region(new.longitude,new.latitude,r.west,r.south,r.east,r.north)
      or private.area_in_region(new.location_assessment->'geometry',r.west,r.south,r.east,r.north)) then
      insert into public.region_alerts(region_id,message_id,event_id,title,source_title,source_url,event_date,date_basis,latitude,longitude)
      values(r.id,m.id,new.id,new.title,src.title,m.url,coalesce(new.occurred_at,m.published_at),
        case when new.occurred_at is not null then coalesce(new.location_assessment->>'date_basis','event_date') else 'publication_date' end,new.latitude,new.longitude)
      on conflict(region_id,message_id) do update set event_id=excluded.event_id,title=excluded.title,source_title=excluded.source_title,
        source_url=excluded.source_url,event_date=excluded.event_date,date_basis=excluded.date_basis,latitude=excluded.latitude,longitude=excluded.longitude;
    end if;
  end loop;
  return new;
end;
$$;
revoke all on function private.create_region_alert() from public,anon,authenticated;
create trigger create_region_alert after insert or update of latitude,longitude,location_assessment,occurred_at on public.events
for each row execute function private.create_region_alert();

create policy free_region_alert_history on public.region_alerts as restrictive for select to authenticated using(
  event_date>=now()-interval '14 days' or exists(select 1 from public.profiles where id=auth.uid() and plan in ('individual','business'))
);
