begin;
insert into auth.users(id) values('45454545-aaaa-4454-8454-454545454545'),('56565656-bbbb-4565-8565-565656565656');
select set_config('request.jwt.claim.sub','45454545-aaaa-4454-8454-454545454545',true);
insert into public.maps(owner_id,name) values(auth.uid(),'Correction test');
insert into public.sources(map_id,title,url) select id,'Correction source','https://t.me/correction_test' from public.maps where name='Correction test';
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select id,4545,1,now(),'Test report','https://t.me/correction_test/1' from public.sources where url='https://t.me/correction_test';
insert into public.events(message_id,title,latitude,longitude)
select id,'Reported place',36,44 from public.messages where channel_id=4545;
select set_config('test.correction_event',(select e.id::text from public.events e join public.messages m on m.id=e.message_id where m.channel_id=4545),true);
insert into public.map_shares(map_id,snapshot) select id,private.shared_map_data(id) from public.maps where name='Correction test';
select set_config('test.correction_share',(select token::text from public.map_shares where map_id=(select id from public.maps where name='Correction test')),true);
set local role authenticated;
select public.submit_location_correction(current_setting('test.correction_event')::bigint,'wrong_city','This should be Sulaymaniyah.','67676767-cccc-4676-8676-676767676767');
select public.submit_location_correction(current_setting('test.correction_event')::bigint,'wrong_city','Retry of the same submission.','67676767-cccc-4676-8676-676767676767');
do $$ begin
  begin
    perform id from public.location_corrections;
    raise exception 'Browser can read corrections';
  exception when insufficient_privilege then null; end;
  begin
    perform public.submit_location_correction(current_setting('test.correction_event')::bigint,'wrong_city','   ',gen_random_uuid());
    raise exception 'Empty note accepted';
  exception when invalid_parameter_value then null; end;
end $$;
reset role;
do $$ begin
  if (select count(*) from public.location_corrections)<>1 then raise exception 'Retry duplicated the correction'; end if;
  if not exists(select 1 from public.location_corrections where event_title='Reported place' and reported_latitude=36 and reported_longitude=44 and note='This should be Sulaymaniyah.' and status='new') then
    raise exception 'Correction context not preserved'; end if;
end $$;
select set_config('request.jwt.claim.sub','56565656-bbbb-4565-8565-565656565656',true);
set local role authenticated;
do $$ begin
  begin
    perform public.submit_location_correction(current_setting('test.correction_event')::bigint,'wrong_country','Foreign map',gen_random_uuid());
    raise exception 'Foreign map accepted without a share token';
  exception when insufficient_privilege then null; end;
end $$;
select public.submit_location_correction(current_setting('test.correction_event')::bigint,'wrong_position','Shared map position looks wrong.',gen_random_uuid(),current_setting('test.correction_share')::uuid);
reset role;
select set_config('request.jwt.claim.sub','',true);
set local role anon;
select public.submit_location_correction(current_setting('test.correction_event')::bigint,'wrong_country','Country looks incorrect in this shared snapshot.',gen_random_uuid(),current_setting('test.correction_share')::uuid);
do $$ begin
  begin
    perform public.submit_location_correction(current_setting('test.correction_event')::bigint,'other','Invalid capability',gen_random_uuid(),gen_random_uuid());
    raise exception 'Invalid share accepted';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
-- A new event absent from the public snapshot must not be accessible to visitors.
insert into public.events(message_id,title,latitude,longitude)
select id,'Later private update',37,45 from public.messages where channel_id=4545;
select set_config('test.correction_new',(select id::text from public.events where title='Later private update'),true);
set local role anon;
do $$ begin
  begin
    perform public.submit_location_correction(current_setting('test.correction_new')::bigint,'other','New event not visible to visitor',gen_random_uuid(),current_setting('test.correction_share')::uuid);
    raise exception 'Anonymous visitor could report unseen later updates';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
-- Reprocessing/deletion can replace live IDs. Frozen snapshots remain reportable.
delete from public.events where id=current_setting('test.correction_event')::bigint;
set local role anon;
select public.submit_location_correction(current_setting('test.correction_event')::bigint,'wrong_city','The original snapshot still shows the wrong city.',gen_random_uuid(),current_setting('test.correction_share')::uuid);
reset role;
do $$ begin
  if not exists(select 1 from public.location_corrections where event_id is null and note='The original snapshot still shows the wrong city.' and event_title='Reported place' and reported_latitude=36) then
    raise exception 'Stale snapshot context was not saved'; end if;
  if (select count(*) from public.location_corrections)<>4 then raise exception 'Unexpected correction count'; end if;
end $$;
rollback;
