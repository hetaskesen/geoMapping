begin;
insert into auth.users(id) values('abababab-abab-4bab-8bab-abababababab'),('cdcdcdcd-cdcd-4dcd-8dcd-cdcdcdcdcdcd');
insert into public.maps(owner_id,name) values('abababab-abab-4bab-8bab-abababababab','Retry owner'),('cdcdcdcd-cdcd-4dcd-8dcd-cdcdcdcdcdcd','Retry other');
insert into public.sources(map_id,title,url,kind)
  select id,'Public','https://www.federalregister.gov/','public_updates' from public.maps where name in ('Retry owner','Retry other');
insert into public.sources(map_id,title,url)
  select id,'Telegram','https://t.me/test_retries' from public.maps where name='Retry owner';
insert into public.messages(source_id,channel_id,message_id,published_at,text,url,media_type)
  select s.id,-1,1,now(),'Test public notice',s.url,'public_update' from public.sources s
  join public.maps m on m.id=s.map_id where m.name in ('Retry owner','Retry other');
update public.location_jobs set status='failed',error='original error';
insert into public.messages(source_id,channel_id,message_id,published_at,text,url,media_type)
  select s.id,-1,2,now(),'Already processed',s.url,'public_update' from public.sources s
  join public.maps m on m.id=s.map_id where m.name='Retry owner' and s.kind='public_updates';
update public.location_jobs set status='completed' where status='queued';
select set_config('test.retry_source',(select s.id::text from public.sources s join public.maps m on m.id=s.map_id where m.name='Retry owner' and s.kind='public_updates'),true);
select set_config('test.other_retry_source',(select s.id::text from public.sources s join public.maps m on m.id=s.map_id where m.name='Retry other'),true);
select set_config('test.telegram_retry_source',(select s.id::text from public.sources s join public.maps m on m.id=s.map_id where m.name='Retry owner' and s.kind='telegram'),true);
set local role authenticated;
select set_config('request.jwt.claim.sub','abababab-abab-4bab-8bab-abababababab',true);
do $$ begin
  if public.retry_public_update_locations(current_setting('test.retry_source')::uuid)<>1 then raise exception 'Expected one failed public job to retry'; end if;
  if public.retry_public_update_locations(current_setting('test.retry_source')::uuid)<>0 then raise exception 'Retry duplicated queued work'; end if;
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
  if (select count(*) from public.location_jobs where status='failed')<>2 then raise exception 'Unrelated jobs changed'; end if;
  if (select count(*) from public.location_jobs where status='completed')<>1 then raise exception 'Successful job changed'; end if;
  if not exists(select 1 from public.location_jobs where status='queued' and revision=2 and attempts=0 and error is null) then raise exception 'Failed job was not reset'; end if;
end $$;
rollback;
