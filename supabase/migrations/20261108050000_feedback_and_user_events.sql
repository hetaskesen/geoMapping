create table public.feedback (
  id uuid primary key,
  user_id uuid references public.profiles(id) on delete set null default auth.uid(),
  created_at timestamptz not null default now(),
  page text not null check(length(page) between 1 and 40),
  overall_rating integer check(overall_rating between 1 and 10),
  map_rating integer check(map_rating between 1 and 10),
  telegram_rating integer check(telegram_rating between 1 and 10),
  desired_sources text check(desired_sources in ('1','2-3','4-5','6-10','10+')),
  maps_used text check(maps_used in ('0','1','2-3','4-5','6-10','10+')),
  comments text not null default '' check(length(comments)<=4000),
  check(overall_rating is not null or map_rating is not null or telegram_rating is not null
    or desired_sources is not null or maps_used is not null or length(trim(comments))>0)
);
alter table public.feedback enable row level security;
revoke all on public.feedback from public,anon,authenticated;
grant all on public.feedback to service_role;
-- Insert-only column grants: visitors can send feedback but cannot read submissions,
-- impersonate another user, or choose the server timestamp.
grant insert(id,page,overall_rating,map_rating,telegram_rating,desired_sources,maps_used,comments)
  on public.feedback to anon,authenticated;
create policy submit_feedback on public.feedback for insert to anon,authenticated
with check(user_id is not distinct from auth.uid());

create table public.user_events (
  id bigint generated always as identity primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  event_name text not null check(event_name in ('map_created','source_added','telegram_connected','signed_in','map_viewed')),
  map_id uuid references public.maps(id) on delete set null,
  source_id uuid references public.sources(id) on delete set null,
  occurred_at timestamptz not null default now(),
  event_key text,
  properties jsonb not null default '{}'::jsonb,
  unique(user_id,event_key)
);
create index user_events_user_time on public.user_events(user_id,occurred_at desc);
create index user_events_name_time on public.user_events(event_name,occurred_at desc);
alter table public.user_events enable row level security;
revoke all on public.user_events from public,anon,authenticated;
grant all on public.user_events to service_role;
grant usage,select on sequence public.user_events_id_seq to service_role;

create function private.capture_user_event() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  if tg_table_schema='private' and tg_table_name='telegram_connections' then
    insert into public.user_events(user_id,event_name) values(new.owner_id,'telegram_connected');
  elsif tg_table_name='maps' then
    insert into public.user_events(user_id,event_name,map_id) values(new.owner_id,'map_created',new.id);
  elsif tg_table_name='sources' then
    insert into public.user_events(user_id,event_name,map_id,source_id,properties)
      select m.owner_id,'source_added',new.map_id,new.id,jsonb_build_object('kind',new.kind)
      from public.maps m where m.id=new.map_id;
  end if;
  return new;
end;
$$;
revoke all on function private.capture_user_event() from public,anon,authenticated;
create trigger capture_map_created after insert on public.maps for each row execute function private.capture_user_event();
create trigger capture_source_added after insert on public.sources for each row execute function private.capture_user_event();
create trigger capture_telegram_connected after insert or update of session_ciphertext on private.telegram_connections
for each row execute function private.capture_user_event();

create function public.record_user_event(event_name text,event_key text,target_map uuid default null,share_token uuid default null) returns void
language plpgsql security definer set search_path='' as $$
declare viewed_map uuid := target_map;
begin
  if auth.uid() is null then raise exception 'Log in to record activity.' using errcode='42501'; end if;
  if event_name not in ('signed_in','map_viewed') or event_name is null or event_key is null or length(event_key) not between 1 and 100 then
    raise exception 'Unsupported activity.' using errcode='22023';
  end if;
  if event_name='map_viewed' and share_token is not null then
    select map_id into viewed_map from public.map_shares where token=share_token;
    if not found then raise exception 'Shared map not found.' using errcode='42501'; end if;
  elsif event_name='map_viewed' and not exists(select 1 from public.maps where id=target_map and owner_id=auth.uid()) then
    raise exception 'Map not found.' using errcode='42501';
  end if;
  if event_name='signed_in' and (target_map is not null or share_token is not null) then raise exception 'Sign-in has no map.'; end if;
  insert into public.user_events(user_id,event_name,map_id,event_key,properties)
    values(auth.uid(),event_name,viewed_map,event_key,case when event_name='map_viewed' then jsonb_build_object('view',case when share_token is null then 'owned' else 'shared' end) else '{}'::jsonb end) on conflict on constraint user_events_user_id_event_key_key do nothing;
end;
$$;
revoke all on function public.record_user_event(text,text,uuid,uuid) from public,anon;
grant execute on function public.record_user_event(text,text,uuid,uuid) to authenticated;
