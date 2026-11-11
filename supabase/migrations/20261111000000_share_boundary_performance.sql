-- Share eligibility checks the whole world, not a selected region. Avoid the
-- general rectangle intersection routine's repeated JSON array concatenation
-- for detailed publisher boundaries. Keep their full geometry in the snapshot.
create function private.share_area_is_mappable(g jsonb) returns boolean
language plpgsql immutable set search_path='' as $$
declare polygons jsonb; polygon jsonb; ring jsonb; vertex jsonb; found_ring boolean:=false;
begin
  polygons:=case when g->>'type'='Polygon' then jsonb_build_array(g->'coordinates')
    when g->>'type'='MultiPolygon' then g->'coordinates' else '[]'::jsonb end;
  -- For ordinary geographic rings, every edge lies in the world rectangle.
  -- Validate in one pass; unusual/invalid geometry retains the old behavior.
  for polygon in select value from jsonb_array_elements(polygons) loop
    for ring in select value from jsonb_array_elements(polygon) loop
      if jsonb_typeof(ring)<>'array' or jsonb_array_length(ring)<4 then
        return private.area_in_region(g,-180,-90,180,90);
      end if;
      for vertex in select value from jsonb_array_elements(ring) loop
        if jsonb_typeof(vertex)<>'array'
          or jsonb_typeof(vertex->0) is distinct from 'number'
          or jsonb_typeof(vertex->1) is distinct from 'number'
          or not ((vertex->>0)::float8 between -180 and 180)
          or not ((vertex->>1)::float8 between -90 and 90) then
          return private.area_in_region(g,-180,-90,180,90);
        end if;
      end loop;
      found_ring:=true;
    end loop;
  end loop;
  return found_ring;
exception when others then
  return private.area_in_region(g,-180,-90,180,90);
end;
$$;
revoke all on function private.share_area_is_mappable(jsonb) from public,anon,authenticated;

create or replace function private.filtered_shared_map_data(target_map uuid,source_filters jsonb,as_of timestamptz) returns jsonb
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
          and private.share_area_is_mappable(e.location_assessment->'geometry')))
),'[]'::jsonb)) from public.maps where id=target_map;
$$;
revoke all on function private.filtered_shared_map_data(uuid,jsonb,timestamptz) from public,anon,authenticated;
