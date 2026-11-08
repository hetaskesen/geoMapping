begin;
insert into auth.users(id) values('89898989-8989-4989-8989-898989898989'),('90909090-9090-4090-8090-909090909090');
select set_config('request.jwt.claim.sub','89898989-8989-4989-8989-898989898989',true);
set local role authenticated;
select public.activate_testing_premium();
select public.activate_testing_premium();
do $$ begin
  if not exists(select 1 from public.profiles where plan='individual' and testing_premium_granted_at is not null) then
    raise exception 'Testing access was not activated'; end if;
  begin
    update public.profiles set testing_premium_granted_at=now();
    raise exception 'Browser forged testing access';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
do $$ begin
  if (select plan from public.profiles where id='90909090-9090-4090-8090-909090909090')<>'free' then
    raise exception 'Testing access changed another account'; end if;
end $$;
update public.profiles set plan='business' where id=auth.uid();
set local role authenticated;
select public.activate_testing_premium();
do $$ begin
  if (select plan from public.profiles)<>'business' then raise exception 'Business was downgraded'; end if;
end $$;
reset role;
select set_config('request.jwt.claim.sub','',true);
set local role anon;
do $$ begin
  begin
    perform public.activate_testing_premium();
    raise exception 'Anonymous activation allowed';
  exception when insufficient_privilege then null; end;
end $$;
rollback;
