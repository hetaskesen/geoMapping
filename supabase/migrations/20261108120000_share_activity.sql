-- Use an internal share ID in analytics, never the bearer token from the URL.
alter table public.map_shares add column id uuid not null default gen_random_uuid() unique;
alter table public.user_events add column share_id uuid references public.map_shares(id) on delete set null;
alter table public.user_events alter column user_id drop not null;
alter table public.user_events drop constraint user_events_event_name_check;
alter table public.user_events add constraint user_events_event_name_check check(event_name in (
  'map_created','source_added','telegram_connected','signed_in','map_viewed','share_created','share_opened'
));
alter table public.user_events add constraint anonymous_share_events_only check(user_id is not null or event_name='share_opened');
create unique index user_events_share_visit on public.user_events(share_id,event_key) where event_name='share_opened';

create function private.capture_share_created() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  insert into public.user_events(user_id,event_name,map_id,share_id)
    select owner_id,'share_created',new.map_id,new.id from public.maps where id=new.map_id;
  return new;
end;
$$;
revoke all on function private.capture_share_created() from public,anon,authenticated;
create trigger capture_share_created after insert on public.map_shares
for each row execute function private.capture_share_created();

create function public.record_share_open(share_token uuid,visit_id uuid) returns void
language plpgsql security definer set search_path='' as $$
declare shared public.map_shares; owner uuid;
begin
  if visit_id is null then raise exception 'Missing visit ID.' using errcode='22023'; end if;
  select * into shared from public.map_shares where token=share_token;
  if not found then raise exception 'Shared map not found.' using errcode='42501'; end if;
  select owner_id into owner from public.maps where id=shared.map_id;
  insert into public.user_events(user_id,event_name,map_id,share_id,event_key,properties)
  values(auth.uid(),'share_opened',shared.map_id,shared.id,'share_opened:'||shared.id::text||':'||visit_id::text,
    jsonb_build_object('authenticated',auth.uid() is not null,'is_owner',coalesce(owner=auth.uid(),false)))
  on conflict(share_id,event_key) where event_name='share_opened' do nothing;
end;
$$;
revoke all on function public.record_share_open(uuid,uuid) from public;
grant execute on function public.record_share_open(uuid,uuid) to anon,authenticated;

-- Count successful page-load requests once per visit, not every refresh.
drop function public.read_map_share(uuid);
create function public.read_map_share(share_token uuid,visit_id uuid default null) returns jsonb
language plpgsql volatile security definer set search_path='' as $$
declare shared public.map_shares; payload jsonb;
begin
  select * into shared from public.map_shares where token=share_token;
  if not found then raise exception 'This shared map is unavailable.' using errcode='P0002'; end if;
  if auth.uid() is null then payload:=shared.snapshot;
  elsif shared.source_filters is not null then payload:=private.filtered_shared_map_data(shared.map_id,shared.source_filters,now());
  else payload:=private.shared_map_data(shared.map_id); end if;
  if visit_id is not null then
    begin
      perform public.record_share_open(share_token,visit_id);
    exception when others then null; -- Analytics must not block the shared map.
    end;
  end if;
  return payload || jsonb_build_object('shared_at',shared.created_at,'snapshot',auth.uid() is null);
end;
$$;

revoke all on function public.read_map_share(uuid,uuid) from public;
grant execute on function public.read_map_share(uuid,uuid) to anon,authenticated;
