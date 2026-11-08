-- Stop collection/location workers before applying; restart with the new code.
-- Canonical public messages have no map owner. Map messages are cached projections
-- referencing them, so the existing private-map API and sharing stay compatible.
create table public.public_notice_feeds (
  provider_key text primary key references public.government_providers(key),
  status text not null default 'queued' check(status in ('queued','running','completed','partial','needs_review','failed')),
  document_count integer not null default 0,
  detail text,
  checked_at timestamptz,
  next_attempt_at timestamptz not null default now()
);
alter table public.public_notice_feeds enable row level security;
revoke all on public.public_notice_feeds from public,anon,authenticated;
grant all on public.public_notice_feeds to service_role;
insert into public.public_notice_feeds(provider_key,status,document_count,detail,checked_at,next_attempt_at)
select p.key,coalesce(j.status,'queued'),coalesce(j.document_count,0),j.detail,j.checked_at,
  coalesce(j.next_attempt_at,now()) from public.government_providers p
left join lateral (
  select * from public.government_imports i where i.provider_key=p.key
  order by i.checked_at desc nulls last limit 1
) j on true;
update public.public_notice_feeds set status='queued' where status='running';

alter table public.messages alter column source_id drop not null;
alter table public.messages add column shared_message_id bigint references public.messages(id) on delete cascade;
alter table public.messages add constraint canonical_public_only check (
  source_id is not null or (media_type='public_update' and shared_message_id is null)
);
create unique index canonical_public_message on public.messages(channel_id,message_id) where source_id is null;
create index shared_message_projections on public.messages(shared_message_id) where shared_message_id is not null;

create or replace function private.queue_location_job() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  -- Projections reuse canonical jobs and results; never enqueue extraction here.
  if new.shared_message_id is not null then return new; end if;
  if tg_op='UPDATE' and new.text is not distinct from old.text then return new; end if;
  delete from public.events where message_id=new.id;
  insert into public.location_jobs(message_id) values(new.id)
  on conflict(message_id) do update set revision=public.location_jobs.revision+1,
    status='queued',attempts=0,next_attempt_at=now(),error=null,updated_at=now();
  return new;
end;
$$;

-- Seed canonical records from existing imports. For identical content prefer an
-- already completed extraction, including a completed result with zero events.
create temporary table public_notice_seed as
select distinct on(m.channel_id,m.message_id) m.id as original_id,m.channel_id,m.message_id,
  m.published_at,m.text,m.url,m.media_type,m.raw_json
from public.messages m join public.sources s on s.id=m.source_id
left join public.location_jobs j on j.message_id=m.id where s.kind='public_updates'
order by m.channel_id,m.message_id,m.published_at desc,
  (j.status='completed') desc nulls last,j.updated_at desc nulls last,m.id;
-- Merge topic membership across copies rather than losing overlapping feeds.
update public_notice_seed seed set raw_json=coalesce(seed.raw_json,'{}'::jsonb) ||
  jsonb_build_object('provider_keys',coalesce((
    select jsonb_agg(distinct topic) from public.messages m
    join public.sources s on s.id=m.source_id
    cross join lateral jsonb_array_elements(coalesce(m.raw_json->'provider_keys','[]'::jsonb)) topic
    where s.kind='public_updates' and m.channel_id=seed.channel_id and m.message_id=seed.message_id
  ),'[]'::jsonb));
insert into public.messages(source_id,channel_id,message_id,published_at,text,url,media_type,raw_json)
select null,channel_id,message_id,published_at,text,url,'public_update',raw_json from public_notice_seed;
update public.location_jobs j set status=case when old.status='running' then 'queued' else old.status end,
  revision=old.revision,attempts=old.attempts,next_attempt_at=old.next_attempt_at,error=old.error,updated_at=old.updated_at
from public.messages canonical join public_notice_seed seed
  on canonical.channel_id=seed.channel_id and canonical.message_id=seed.message_id
join public.location_jobs old on old.message_id=seed.original_id
where canonical.source_id is null and j.message_id=canonical.id;
insert into public.events(message_id,title,latitude,longitude,occurred_at,location_assessment)
select canonical.id,e.title,e.latitude,e.longitude,e.occurred_at,e.location_assessment
from public_notice_seed seed join public.messages canonical
  on canonical.source_id is null and canonical.channel_id=seed.channel_id and canonical.message_id=seed.message_id
join public.location_jobs j on j.message_id=seed.original_id and j.status='completed'
join public.events e on e.message_id=seed.original_id;
update public.messages m set shared_message_id=c.id
from public.messages c,public.sources s
where c.source_id is null and m.source_id=s.id and s.kind='public_updates'
  and m.channel_id=c.channel_id and m.message_id=c.message_id;

drop table public_notice_seed;

create function private.sync_public_source(target_source uuid) returns void
language plpgsql security definer set search_path='' as $$
declare topics text[]; changed bigint[];
begin
  perform 1 from public.sources where id=target_source and kind='public_updates' for update;
  if not found then return; end if;
  select array_agg(provider_key) into topics from public.government_imports where source_id=target_source;
  topics:=coalesce(topics,array[]::text[]);
  delete from public.messages m where m.source_id=target_source and not exists(
    select 1 from public.messages c where c.id=m.shared_message_id
      and coalesce(c.raw_json->'provider_keys','[]'::jsonb) ?| topics
  );
  insert into public.messages(source_id,channel_id,message_id,published_at,text,url,media_type,raw_json,shared_message_id)
  select target_source,c.channel_id,c.message_id,c.published_at,c.text,c.url,c.media_type,c.raw_json,c.id
  from public.messages c where c.source_id is null and coalesce(c.raw_json->'provider_keys','[]'::jsonb) ?| topics
  on conflict(source_id,channel_id,message_id) do update set
    text=excluded.text,url=excluded.url,published_at=excluded.published_at,
    raw_json=excluded.raw_json,shared_message_id=excluded.shared_message_id
  where (public.messages.text,public.messages.url,public.messages.published_at,public.messages.raw_json,public.messages.shared_message_id)
    is distinct from (excluded.text,excluded.url,excluded.published_at,excluded.raw_json,excluded.shared_message_id);
  -- Copy event rows only when processing state/revision changed. An ordinary
  -- cache refresh must not churn event IDs or rewrite every cached location.
  select coalesce(array_agg(m.id),array[]::bigint[]) into changed
  from public.messages m join public.location_jobs canonical on canonical.message_id=m.shared_message_id
  left join public.location_jobs projected on projected.message_id=m.id
  where m.source_id=target_source and (projected.message_id is null
    or (projected.revision,projected.status) is distinct from (canonical.revision,canonical.status));
  delete from public.events where message_id=any(changed);
  insert into public.events(message_id,title,latitude,longitude,occurred_at,location_assessment)
  select m.id,e.title,e.latitude,e.longitude,e.occurred_at,e.location_assessment
  from public.messages m join public.events e on e.message_id=m.shared_message_id
  join public.location_jobs j on j.message_id=m.shared_message_id and j.status='completed'
  where m.id=any(changed);
  insert into public.location_jobs(message_id,revision,status,attempts,next_attempt_at,error,updated_at)
  select m.id,j.revision,j.status,j.attempts,j.next_attempt_at,j.error,j.updated_at
  from public.messages m join public.location_jobs j on j.message_id=m.shared_message_id where m.source_id=target_source
  on conflict(message_id) do update set revision=excluded.revision,status=excluded.status,
    attempts=excluded.attempts,next_attempt_at=excluded.next_attempt_at,error=excluded.error,updated_at=excluded.updated_at
  where (public.location_jobs.revision,public.location_jobs.status,public.location_jobs.attempts,public.location_jobs.next_attempt_at,public.location_jobs.error,public.location_jobs.updated_at)
    is distinct from (excluded.revision,excluded.status,excluded.attempts,excluded.next_attempt_at,excluded.error,excluded.updated_at);
  update public.government_imports i set status=f.status,document_count=f.document_count,
    detail=f.detail,checked_at=f.checked_at,next_attempt_at=f.next_attempt_at
  from public.public_notice_feeds f where i.source_id=target_source and f.provider_key=i.provider_key;
  update public.sources set status=case when exists(select 1 from public.messages where source_id=target_source)
    then 'imported' else 'pending' end,last_imported_at=(
      select max(checked_at) from public.government_imports where source_id=target_source
    ) where id=target_source;
end;
$$;
revoke all on function private.sync_public_source(uuid) from public,anon,authenticated;
grant usage on schema private to service_role;
grant execute on function private.sync_public_source(uuid) to service_role;

create function private.sync_public_subscribers() returns void
language plpgsql security definer set search_path='' as $$
declare source uuid;
begin
  for source in select id from public.sources where kind='public_updates' order by id loop
    perform private.sync_public_source(source);
  end loop;
end;
$$;
revoke all on function private.sync_public_subscribers() from public,anon,authenticated;
grant execute on function private.sync_public_subscribers() to service_role;

-- Keep progress and results in existing map projections in the same transaction.
create function private.publish_public_location_result() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  if exists(select 1 from public.messages where id=new.message_id and source_id is null)
    and new.status in ('completed','failed') then
    perform private.sync_public_subscribers();
  end if;
  return new;
end;
$$;
revoke all on function private.publish_public_location_result() from public,anon,authenticated;
create trigger publish_public_location_result after update on public.location_jobs
for each row execute function private.publish_public_location_result();

create or replace function public.add_public_updates(target_map uuid,topics text[] default array['infrastructure','funding','environment']) returns uuid
language plpgsql security definer set search_path='' as $$
declare source uuid;
begin
  perform 1 from public.maps where id=target_map and owner_id=auth.uid() for update;
  if not found then raise exception 'Map not found.' using errcode='42501'; end if;
  if topics is null or cardinality(topics)=0 or cardinality(topics)>3 or
    exists(select 1 from unnest(topics) t where t is null or not exists(select 1 from public.government_providers p where p.key=t)) then
    raise exception 'Choose at least one supported public update topic.';
  end if;
  select id into source from public.sources where map_id=target_map and kind='public_updates';
  if source is null then
    insert into public.sources(map_id,title,url,kind) values(target_map,'U.S. public updates','https://www.federalregister.gov/','public_updates') returning id into source;
  end if;
  delete from public.government_imports where source_id=source and not(provider_key=any(topics));
  insert into public.government_imports(source_id,provider_key)
    select source,key from public.government_providers where key=any(topics) on conflict do nothing;
  -- Subscribing reads the cache; it never forces another collection/model call.
  perform private.sync_public_source(source);
  return source;
end;
$$;

create or replace function public.retry_public_update_locations(target_source uuid) returns integer
language plpgsql security definer set search_path='' as $$
declare affected integer;
begin
  if not exists(select 1 from public.sources s join public.maps m on m.id=s.map_id
    where s.id=target_source and s.kind='public_updates' and m.owner_id=auth.uid()) then
    raise exception 'Public update source not found.' using errcode='42501';
  end if;
  update public.location_jobs j set status='queued',attempts=0,revision=j.revision+1,
    next_attempt_at=now(),error=null,updated_at=now()
  where j.status='failed' and j.message_id in (
    select coalesce(shared_message_id,id) from public.messages where source_id=target_source
  );
  get diagnostics affected=row_count;
  perform private.sync_public_subscribers();
  return affected;
end;
$$;
-- Replace all legacy per-map jobs with mirrors of the selected canonical job,
-- even when two old copies happened to have the same revision/status.
delete from public.location_jobs j using public.messages m
where j.message_id=m.id and m.shared_message_id is not null;
select private.sync_public_subscribers();
