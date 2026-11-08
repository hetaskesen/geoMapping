do $$ begin
  if (select count(*) from public.messages where source_id is null and message_id=777333)<>1 then
    raise exception 'Upgrade did not deduplicate existing public notices'; end if;
  if (select count(*) from public.messages m join public.location_jobs j on j.message_id=m.id
      where m.message_id=777333 and j.status='completed' and j.revision=7
      and (m.source_id is null or m.source_id in (select s.id from public.sources s join public.maps p on p.id=s.map_id where p.name in ('Cache upgrade A','Cache upgrade B'))))<>3 then
    raise exception 'Upgrade lost completed extraction or queued another paid call'; end if;
  if (select count(*) from public.events e join public.messages m on m.id=e.message_id where m.message_id=777333 and (m.source_id is null or m.source_id in (select s.id from public.sources s join public.maps p on p.id=s.map_id where p.name in ('Cache upgrade A','Cache upgrade B'))))<>3 then
    raise exception 'Upgrade did not reuse existing mapped locations'; end if;
  if exists(select 1 from public.messages where source_id is null and message_id=777333
    and not(raw_json->'provider_keys' ?& array['infrastructure','funding'])) then
    raise exception 'Upgrade lost overlapping topic membership'; end if;
end $$;
delete from auth.users where id in ('eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','ffffffff-ffff-4fff-8fff-ffffffffffff');
do $$ begin
  if not exists(select 1 from public.messages where source_id is null and message_id=777333) then
    raise exception 'Removing map owners deleted reusable public cache'; end if;
end $$;
delete from public.messages where source_id is null and message_id=777333;
