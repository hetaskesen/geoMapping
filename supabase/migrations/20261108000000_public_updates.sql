-- Replace the retired local feed with nationwide, topic-based public updates.
-- Remove its imported messages/events while preserving the user's map/source slot.
drop function public.add_ny_government_updates(uuid);
delete from public.messages where source_id in (select id from public.sources where kind='ny_government');
delete from public.government_imports;
delete from public.government_providers;
alter table public.government_providers drop column counties;
alter table public.government_providers add column title text not null default '';
alter table public.government_providers add column description text not null default '';
alter table public.government_providers alter column title drop default;
alter table public.government_providers alter column description drop default;

alter table public.sources drop constraint sources_kind_check;
alter table public.sources drop constraint sources_url_check;
update public.sources set kind='public_updates',title='U.S. public updates',
  url='https://www.federalregister.gov/',status='pending',last_imported_at=null where kind='ny_government';
alter table public.sources add constraint sources_kind_check check(kind in ('telegram','public_updates'));
alter table public.sources add constraint sources_url_check check (
  (kind='public_updates' and url='https://www.federalregister.gov/') or
  (kind='telegram' and length(url)<=2048 and
   url ~ '^https://t\.me/([a-z][a-z0-9_]{3,31}|\+[A-Za-z0-9_-]+|joinchat/[A-Za-z0-9_-]+)$' and
   url not in ('https://t.me/share','https://t.me/proxy','https://t.me/socks','https://t.me/login','https://t.me/joinchat'))
);

insert into public.government_providers(key,title,description,url) values
('infrastructure','Infrastructure projects','Federal notices mentioning infrastructure, including project proposals and reviews.','https://www.federalregister.gov/documents/search?conditions%5Bterm%5D=infrastructure'),
('funding','Funding notices','Federal grant notices, opportunities and program updates. An opportunity does not establish an award.','https://www.federalregister.gov/documents/search?conditions%5Bterm%5D=grant'),
('environment','Environmental reviews','Environmental impact notices and reviews, including proposed projects and decisions.','https://www.federalregister.gov/documents/search?conditions%5Bterm%5D=environmental+impact');
insert into public.government_imports(source_id,provider_key)
  select s.id,p.key from public.sources s cross join public.government_providers p where s.kind='public_updates';

create function public.add_public_updates(target_map uuid, topics text[] default array['infrastructure','funding','environment']) returns uuid
language plpgsql security definer set search_path = '' as $$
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
    insert into public.sources(map_id,title,url,kind)
      values(target_map,'U.S. public updates','https://www.federalregister.gov/','public_updates') returning id into source;
  end if;
  delete from public.government_imports where source_id=source and not(provider_key=any(topics));
  -- Overlapping feeds share one document; keep it if any selected topic supplied it.
  delete from public.messages where source_id=source and not(coalesce(raw_json->'provider_keys','[]'::jsonb) ?| topics);
  insert into public.government_imports(source_id,provider_key)
    select source,key from public.government_providers where key=any(topics)
    on conflict(source_id,provider_key) do update set status='queued',next_attempt_at=now(),detail=null
      where government_imports.status not in ('queued','running');
  return source;
end;
$$;
revoke all on function public.add_public_updates(uuid,text[]) from public,anon;
grant execute on function public.add_public_updates(uuid,text[]) to authenticated;
