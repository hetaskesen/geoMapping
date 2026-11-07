-- Optional extraction metadata. Existing events remain explicitly unassessed.
alter table public.events
  add column location_assessment jsonb check (
    location_assessment is null or jsonb_typeof(location_assessment) = 'object'
  );
-- Unresolved reports and area-only locations must not require a fake centroid.
alter table public.events alter column latitude drop not null;
alter table public.events alter column longitude drop not null;
alter table public.events add constraint events_coordinate_pair
  check ((latitude is null) = (longitude is null));

-- Preserve uncertainty metadata in new snapshots and current shared views.
create or replace function private.shared_map_data(target_map uuid) returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object('name', maps.name, 'events', coalesce((
    select jsonb_agg(jsonb_build_object(
      'id', e.id, 'title', e.title, 'latitude', e.latitude, 'longitude', e.longitude,
      'occurred_at', e.occurred_at, 'source_url', m.url, 'reported_at', m.published_at,
      'location_assessment', e.location_assessment
    ) order by e.id)
    from public.events e join public.messages m on m.id = e.message_id
    join public.sources s on s.id = m.source_id where s.map_id = maps.id
  ), '[]'::jsonb)) from public.maps where maps.id = target_map;
$$;
