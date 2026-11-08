-- USGS/NASA coordinates are collected once globally and never sent to an LLM.
insert into public.government_providers(key,title,description,url) values
('usgs_earthquakes','Earthquakes · USGS','Worldwide magnitude 2.5+ earthquakes. Publisher coordinates, revised as new observations arrive.','https://earthquake.usgs.gov/'),
('nasa_eonet','Natural events · NASA EONET','Worldwide natural events with publisher-supplied locations.','https://eonet.gsfc.nasa.gov/');
insert into public.public_notice_feeds(provider_key) values('usgs_earthquakes'),('nasa_eonet');
alter table public.sources drop constraint sources_kind_check;
alter table public.sources add constraint sources_kind_check check(kind in ('telegram','public_updates','public_data'));
alter table public.sources drop constraint sources_url_check;
alter table public.sources add constraint sources_url_check check(
 (kind='public_updates' and url='https://www.federalregister.gov/') or
 (kind='public_data' and url in ('https://earthquake.usgs.gov/','https://eonet.gsfc.nasa.gov/')) or
 (kind='telegram' and length(url)<=2048 and
  url ~ '^https://t\.me/([a-z][a-z0-9_]{3,31}|\+[A-Za-z0-9_-]+|joinchat/[A-Za-z0-9_-]+)$' and
  url not in ('https://t.me/share','https://t.me/proxy','https://t.me/socks','https://t.me/login','https://t.me/joinchat'))
);
create or replace function private.queue_location_job() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  if new.shared_message_id is not null or new.raw_json @> '{"structured_public":true}'::jsonb then return new; end if;
  if tg_op='UPDATE' and new.text is not distinct from old.text then return new; end if;
  delete from public.events where message_id=new.id;
  insert into public.location_jobs(message_id) values(new.id)
  on conflict(message_id) do update set revision=public.location_jobs.revision+1,
    status='queued',attempts=0,next_attempt_at=now(),error=null,updated_at=now();
  return new;
end;
$$;
create or replace function private.sync_public_source(target_source uuid) returns void
language plpgsql security definer set search_path='' as $$
declare topics text[]; changed bigint[];
begin
  perform 1 from public.sources where id=target_source and kind in ('public_updates','public_data') for update;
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

create or replace function private.sync_public_subscribers() returns void
language plpgsql security definer set search_path='' as $$
declare source uuid;
begin
  for source in select id from public.sources where kind in ('public_updates','public_data') order by id loop
    perform private.sync_public_source(source);
  end loop;
end;
$$;

create or replace function private.publish_public_location_result() returns trigger
language plpgsql security definer set search_path='' as $$
begin
  if exists(select 1 from public.messages where id=new.message_id and source_id is null
    and not coalesce(raw_json @> '{"structured_public":true}'::jsonb,false))
    and new.status in ('completed','failed') then perform private.sync_public_subscribers(); end if;
  return new;
end;
$$;
create function public.add_public_data(target_map uuid,selected_provider text) returns uuid
language plpgsql security definer set search_path='' as $$
declare source uuid; feed public.government_providers;
begin
  perform 1 from public.maps where id=target_map and owner_id=auth.uid() for update;
  if not found then raise exception 'Map not found.' using errcode='42501'; end if;
  if selected_provider is null or selected_provider not in ('usgs_earthquakes','nasa_eonet') then
    raise exception 'Choose a supported public data source.'; end if;
  select * into strict feed from public.government_providers where key=selected_provider;
  select id into source from public.sources where map_id=target_map and kind='public_data' and url=feed.url;
  if source is null then
    insert into public.sources(map_id,title,url,kind) values(target_map,feed.title,feed.url,'public_data') returning id into source;
  end if;
  insert into public.government_imports(source_id,provider_key) values(source,selected_provider) on conflict do nothing;
  perform private.sync_public_source(source);
  return source;
end;
$$;
revoke all on function public.add_public_data(uuid,text) from public,anon;
grant execute on function public.add_public_data(uuid,text) to authenticated;
create or replace function public.add_public_updates(target_map uuid,topics text[] default array['infrastructure','funding','environment']) returns uuid
language plpgsql security definer set search_path='' as $$
declare source uuid;
begin
  perform 1 from public.maps where id=target_map and owner_id=auth.uid() for update;
  if not found then raise exception 'Map not found.' using errcode='42501'; end if;
  if topics is null or cardinality(topics)=0 or cardinality(topics)>3 or
    exists(select 1 from unnest(topics) t where t is null or not exists(select 1 from public.government_providers p where p.key=t and p.key in ('infrastructure','funding','environment'))) then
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


select private.sync_public_subscribers();
