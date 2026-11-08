begin;
insert into auth.users(id) values('56565656-5656-4565-8565-565656565656'),('67676767-6767-4676-8676-676767676767');
select set_config('request.jwt.claim.sub','56565656-5656-4565-8565-565656565656',true);
set local role authenticated;
insert into public.maps(name) values('Analytics owner');
insert into public.sources(map_id,title,url) select id,'Source','https://t.me/event_test' from public.maps;
select set_config('test.view_map',(select id::text from public.maps),true);
select public.record_user_event('signed_in','test-sign-in');
select public.record_user_event('signed_in','test-sign-in');
select public.record_user_event('map_viewed','test-view',current_setting('test.view_map')::uuid);
select public.record_user_event('map_viewed','test-view',current_setting('test.view_map')::uuid);
select public.record_user_event('map_viewed','test-second-visit',current_setting('test.view_map')::uuid);
insert into public.feedback(id,page,overall_rating,map_rating,desired_sources,maps_used,comments)
values('78787878-7878-4787-8787-787878787878','map',8,7,'4-5','1','Useful, but I need clearer controls.');
do $$ begin
  begin
    perform public.record_user_event('source_added','forged');
    raise exception 'Client forged a server event';
  exception when invalid_parameter_value then null; end;
  begin
    perform id from public.user_events;
    raise exception 'Client can read user events';
  exception when insufficient_privilege then null; end;
  begin
    perform id from public.feedback;
    raise exception 'Client can read feedback';
  exception when insufficient_privilege then null; end;
  begin
    insert into public.feedback(id,user_id,page,comments) values(gen_random_uuid(),'67676767-6767-4676-8676-676767676767','home','Fake owner');
    raise exception 'Client can impersonate feedback owner';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
insert into private.telegram_connections(owner_id,session_ciphertext) values('56565656-5656-4565-8565-565656565656','sensitive ciphertext');
do $$ begin
  if (select count(*) from public.user_events where user_id=auth.uid() and event_name='map_created')<>1
    or (select count(*) from public.user_events where user_id=auth.uid() and event_name='source_added')<>1
    or (select count(*) from public.user_events where user_id=auth.uid() and event_name='telegram_connected')<>1
    or (select count(*) from public.user_events where user_id=auth.uid() and event_name='signed_in')<>1
    or (select count(*) from public.user_events where user_id=auth.uid() and event_name='map_viewed')<>2 then
    raise exception 'Missing or duplicated activity'; end if;
  if exists(select 1 from public.user_events where properties::text like '%sensitive%' or properties::text like '%t.me%') then
    raise exception 'Private content leaked into analytics'; end if;
  if not exists(select 1 from public.feedback where id='78787878-7878-4787-8787-787878787878' and user_id=auth.uid()) then
    raise exception 'Feedback account not assigned by server'; end if;
end $$;
insert into public.map_shares(map_id,snapshot) values(current_setting('test.view_map')::uuid,'{}');
select set_config('test.view_token',(select token::text from public.map_shares where map_id=current_setting('test.view_map')::uuid),true);
select set_config('request.jwt.claim.sub','67676767-6767-4676-8676-676767676767',true);
set local role authenticated;
do $$ begin
  begin
    perform public.record_user_event('map_viewed','foreign-view',current_setting('test.view_map')::uuid);
    raise exception 'Foreign map event allowed';
  exception when insufficient_privilege then null; end;
  perform public.record_user_event('map_viewed','valid-shared-view',null,current_setting('test.view_token')::uuid);
  begin
    perform public.record_user_event('map_viewed','invalid-shared-view',null,gen_random_uuid());
    raise exception 'Invalid shared map accepted';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
do $$ begin
  if not exists(select 1 from public.user_events where event_key='valid-shared-view' and properties->>'view'='shared' and map_id=current_setting('test.view_map')::uuid) then
    raise exception 'Signed-in shared map view missing'; end if;
end $$;
select set_config('request.jwt.claim.sub','',true);
set local role anon;
insert into public.feedback(id,page,overall_rating,map_rating,maps_used,sources_used,comments) values(gen_random_uuid(),'map',8,7,'1','0','I tried the map without adding sources.');
do $$ begin
  begin
    insert into public.feedback(id,page,overall_rating) values(gen_random_uuid(),'home',11);
    raise exception 'Out of range feedback accepted';
  exception when check_violation then null; end;
  begin
    insert into public.feedback(id,page,comments) values(gen_random_uuid(),'home','   ');
    raise exception 'Missing required ratings accepted';
  exception when check_violation then null; end;
  begin
    perform id from public.feedback;
    raise exception 'Anonymous feedback exposed';
  exception when insufficient_privilege then null; end;
  begin
    perform public.record_user_event('signed_in','anonymous');
    raise exception 'Anonymous activity allowed';
  exception when insufficient_privilege then null; end;
end $$;
rollback;
