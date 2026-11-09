begin;
insert into auth.users(id) values('bcbcbcbc-aaaa-4bcb-8bcb-bcbcbcbcbcbc'),('cdcdcdcd-bbbb-4cdc-8cdc-cdcdcdcdcdcd'),('dededede-cccc-4ded-8ded-dededededede');
select set_config('request.jwt.claim.sub','bcbcbcbc-aaaa-4bcb-8bcb-bcbcbcbcbcbc',true);
set local role authenticated;
do $$ begin
  if not public.grant_testing_access() then raise exception 'First sign-in did not receive testing Premium'; end if;
  if public.grant_testing_access() then raise exception 'Session restore duplicated the grant'; end if;
  if not exists(select 1 from public.profiles where plan='individual' and testing_premium_granted_at is not null) then raise exception 'Testing plan not saved'; end if;
  begin
    update public.testing_settings set premium_enabled=false;
    raise exception 'Browser could change enrollment policy';
  exception when insufficient_privilege then null; end;
end $$;
select public.downgrade_to_free();
do $$ begin
  if public.grant_testing_access() or (select plan from public.profiles)<>'free' then raise exception 'Explicit downgrade was overridden'; end if;
end $$;
reset role;
update public.profiles set plan='business' where id='cdcdcdcd-bbbb-4cdc-8cdc-cdcdcdcdcdcd';
select set_config('request.jwt.claim.sub','cdcdcdcd-bbbb-4cdc-8cdc-cdcdcdcdcdcd',true);
set local role authenticated;
do $$ begin
  if public.grant_testing_access() or (select plan from public.profiles)<>'business' then raise exception 'Business plan changed'; end if;
end $$;
reset role;
update public.testing_settings set premium_enabled=false;
select set_config('request.jwt.claim.sub','dededede-cccc-4ded-8ded-dededededede',true);
set local role authenticated;
do $$ begin
  if public.grant_testing_access() or (select plan from public.profiles)<>'free' then raise exception 'Disabled enrollment still upgraded'; end if;
  begin
    perform public.activate_testing_premium();
    raise exception 'Manual button bypassed disabled enrollment';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
select set_config('request.jwt.claim.sub','',true);
set local role anon;
do $$ begin
  begin
    perform public.grant_testing_access();
    raise exception 'Anonymous grant accepted';
  exception when insufficient_privilege then null; end;
end $$;
rollback;
