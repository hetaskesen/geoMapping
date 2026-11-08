-- Corrections are review requests, never automatic changes to event coordinates.
create table public.location_corrections (
  id uuid primary key,
  user_id uuid references public.profiles(id) on delete set null,
  event_id bigint references public.events(id) on delete set null,
  message_id bigint references public.messages(id) on delete set null,
  canonical_message_id bigint references public.messages(id) on delete set null,
  map_id uuid references public.maps(id) on delete set null,
  event_title text not null,
  source_url text,
  reported_latitude double precision,
  reported_longitude double precision,
  reported_geometry jsonb,
  issue text not null check(issue in ('wrong_country','wrong_city','wrong_position','other')),
  note text not null check(length(trim(note)) between 1 and 1000),
  status text not null default 'new' check(status in ('new','reviewing','resolved','dismissed')),
  created_at timestamptz not null default now()
);
alter table public.location_corrections enable row level security;
revoke all on public.location_corrections from public,anon,authenticated;
grant all on public.location_corrections to service_role;
create index location_corrections_review on public.location_corrections(status,created_at desc);

create function public.submit_location_correction(target_event bigint,issue text,note text,submission_id uuid,share_token uuid default null) returns void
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
      if snapshot_event is not null and (auth.uid() is null or e.id is null or s.map_id is distinct from shared.map_id) then
        allowed:=true; use_snapshot:=true; context_map:=shared.map_id;
      elsif auth.uid() is not null and e.id is not null and s.map_id=shared.map_id then
        allowed:=true; context_map:=shared.map_id;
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
revoke all on function public.submit_location_correction(bigint,text,text,uuid,uuid) from public;
grant execute on function public.submit_location_correction(bigint,text,text,uuid,uuid) to anon,authenticated;
