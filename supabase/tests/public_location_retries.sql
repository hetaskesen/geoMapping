begin;
insert into auth.users(id) values('abababab-abab-4bab-8bab-abababababab'),('cdcdcdcd-cdcd-4dcd-8dcd-cdcdcdcdcdcd');
insert into public.maps(owner_id,name) values('abababab-abab-4bab-8bab-abababababab','Retry owner'),('cdcdcdcd-cdcd-4dcd-8dcd-cdcdcdcdcdcd','Retry other');
select set_config('request.jwt.claim.sub','abababab-abab-4bab-8bab-abababababab',true);
select public.add_public_updates(id,array['infrastructure']) from public.maps where name='Retry owner';
select set_config('request.jwt.claim.sub','cdcdcdcd-cdcd-4dcd-8dcd-cdcdcdcdcdcd',true);
select public.add_public_updates(id,array['infrastructure']) from public.maps where name='Retry other';
insert into public.sources(map_id,title,url)
  select id,'Telegram','https://t.me/test_retries' from public.maps where name='Retry owner';
insert into public.messages(source_id,channel_id,message_id,published_at,text,url,media_type,raw_json)
values(null,-1,12345678,now(),'Test public notice','https://www.federalregister.gov/retry-test','public_update','{"provider_keys":["infrastructure"]}');
update public.location_jobs set status='failed',error='original error' where message_id in (select id from public.messages where source_id is null);
select private.sync_public_subscribers();
select set_config('test.retry_source',(select s.id::text from public.sources s join public.maps m on m.id=s.map_id where m.name='Retry owner' and s.kind='public_updates'),true);
select set_config('test.other_retry_source',(select s.id::text from public.sources s join public.maps m on m.id=s.map_id where m.name='Retry other'),true);
select set_config('test.telegram_retry_source',(select s.id::text from public.sources s join public.maps m on m.id=s.map_id where m.name='Retry owner' and s.kind='telegram'),true);
set local role authenticated;
select set_config('request.jwt.claim.sub','abababab-abab-4bab-8bab-abababababab',true);
do $$ begin
  if public.retry_public_update_locations(current_setting('test.retry_source')::uuid)<>1 then raise exception 'Expected one canonical failure to retry'; end if;
  if public.retry_public_update_locations(current_setting('test.retry_source')::uuid)<>0 then raise exception 'Retry duplicated shared work'; end if;
  begin
    perform public.retry_public_update_locations(current_setting('test.other_retry_source')::uuid);
    raise exception 'Foreign source retry allowed';
  exception when insufficient_privilege then null; end;
  begin
    perform public.retry_public_update_locations(current_setting('test.telegram_retry_source')::uuid);
    raise exception 'Public retry affected Telegram';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
do $$ begin
  if not exists(select 1 from public.location_jobs j join public.messages m on m.id=j.message_id
    where m.source_id is null and j.status='queued' and j.revision=2 and j.attempts=0 and j.error is null) then
    raise exception 'Canonical failed job was not reset'; end if;
end $$;
rollback;
