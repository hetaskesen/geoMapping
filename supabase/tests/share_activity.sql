begin;
insert into auth.users(id) values('90909090-aaaa-4909-8909-909090909090'),('abababab-bbbb-4aba-8aba-abababababab');
update public.profiles set plan='individual' where id='90909090-aaaa-4909-8909-909090909090';
select set_config('request.jwt.claim.sub','90909090-aaaa-4909-8909-909090909090',true);
insert into public.maps(owner_id,name) values(auth.uid(),'Share analytics');
select set_config('test.analytics_map',(select id::text from public.maps where name='Share analytics'),true);
set local role authenticated;
select set_config('test.analytics_share',public.create_map_share(current_setting('test.analytics_map')::uuid)::text,true);
select set_config('test.analytics_share_two',public.create_map_share(current_setting('test.analytics_map')::uuid)::text,true);
-- The owner preview is recorded, but separately identifiable.
select public.read_map_share(current_setting('test.analytics_share')::uuid,'11111111-aaaa-4111-8111-111111111111');
select public.read_map_share(current_setting('test.analytics_share')::uuid,'11111111-aaaa-4111-8111-111111111111');
reset role;
do $$ begin
  if (select count(*) from public.user_events where event_name='share_created' and map_id=current_setting('test.analytics_map')::uuid)<>2 then raise exception 'Share creation not captured exactly once per link'; end if;
  if (select count(*) from public.user_events where event_name='share_opened' and map_id=current_setting('test.analytics_map')::uuid)<>1 then raise exception 'Owner refresh duplicated visit'; end if;
  if not exists(select 1 from public.user_events where event_name='share_opened' and properties->>'is_owner'='true' and user_id=auth.uid()) then raise exception 'Owner preview not identified'; end if;
end $$;
select set_config('request.jwt.claim.sub','',true);
set local role anon;
select public.read_map_share(current_setting('test.analytics_share')::uuid,'22222222-bbbb-4222-8222-222222222222');
select public.read_map_share(current_setting('test.analytics_share')::uuid,'22222222-bbbb-4222-8222-222222222222');
select public.read_map_share(current_setting('test.analytics_share')::uuid,'33333333-cccc-4333-8333-333333333333');
do $$ begin
  begin
    perform public.record_share_open(gen_random_uuid(),gen_random_uuid());
    raise exception 'Invalid token counted';
  exception when insufficient_privilege then null; end;
  begin
    perform id from public.user_events;
    raise exception 'Anonymous visitor could read analytics';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
do $$ begin
  if (select count(*) from public.user_events where event_name='share_opened' and map_id=current_setting('test.analytics_map')::uuid)<>3 then raise exception 'Anonymous visits missing or duplicated'; end if;
  if (select count(*) from public.user_events where event_name='share_opened' and map_id=current_setting('test.analytics_map')::uuid and user_id is null)<>2 then raise exception 'Anonymous actors incorrectly assigned'; end if;
  if exists(select 1 from public.user_events where map_id=current_setting('test.analytics_map')::uuid and properties::text like '%'||current_setting('test.analytics_share')||'%') then raise exception 'Bearer token leaked into analytics'; end if;
end $$;
-- Becoming signed in during the same visit must not double count it.
select set_config('request.jwt.claim.sub','abababab-bbbb-4aba-8aba-abababababab',true);
set local role authenticated;
select public.read_map_share(current_setting('test.analytics_share')::uuid,'22222222-bbbb-4222-8222-222222222222');
select public.read_map_share(current_setting('test.analytics_share')::uuid,'44444444-dddd-4444-8444-444444444444');
-- The same visit ID used for a different link is a distinct link visit.
select public.read_map_share(current_setting('test.analytics_share_two')::uuid,'44444444-dddd-4444-8444-444444444444');
reset role;
do $$ begin
  if (select count(*) from public.user_events where event_name='share_opened' and map_id=current_setting('test.analytics_map')::uuid)<>5 then raise exception 'Signed-in visits or per-link deduplication failed'; end if;
  if (select count(*) from public.user_events where event_name='share_opened' and user_id=auth.uid() and properties->>'is_owner'='false')<>2 then raise exception 'Signed-in external visitors not identified'; end if;
end $$;
rollback;
