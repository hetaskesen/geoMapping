begin;
insert into auth.users(id) values('a9090909-0909-4909-8909-090909090909'),('b9090909-0909-4909-8909-090909090909');
select set_config('request.jwt.claim.sub','a9090909-0909-4909-8909-090909090909',true);
set local role authenticated;
select set_config('test.tutorial_run',public.start_tutorial(false)::text,true);
do $$ begin
  if public.start_tutorial(false) is not null then raise exception 'Automatic onboarding repeated'; end if;
  begin
    perform id from public.tutorial_runs;
    raise exception 'Tutorial activity is readable by clients';
  exception when insufficient_privilege then null; end;
  begin
    perform public.record_tutorial_event(current_setting('test.tutorial_run')::uuid,'completed',2,1,1000,null);
    raise exception 'Premature completion accepted';
  exception when invalid_parameter_value then null; end;
  begin
    perform public.record_tutorial_event(current_setting('test.tutorial_run')::uuid,'exited',2,1,1000,'sensitive arbitrary content');
    raise exception 'Arbitrary exit content accepted';
  exception when invalid_parameter_value then null; end;
end $$;
select public.record_tutorial_event(current_setting('test.tutorial_run')::uuid,'step_viewed',3,2,2000);
select public.record_tutorial_event(current_setting('test.tutorial_run')::uuid,'step_viewed',2,1,1000);
select public.record_tutorial_event(current_setting('test.tutorial_run')::uuid,'exited',3,3,3000,'escape');
select public.record_tutorial_event(current_setting('test.tutorial_run')::uuid,'exited',3,3,3000,'escape');
select set_config('test.tutorial_replay',public.start_tutorial(true)::text,true);
select public.record_tutorial_event(current_setting('test.tutorial_replay')::uuid,'completed',12,1,90000,'completed');
reset role;
do $$ begin
  if not exists(select 1 from public.tutorial_runs where id=current_setting('test.tutorial_run')::uuid and last_step=3 and status='exited' and last_sequence=3) then raise exception 'Exit state or out-of-order progress incorrect'; end if;
  if (select count(*) from public.user_events where event_name='tutorial_exited' and user_id=auth.uid())<>1 then raise exception 'Exit not deduplicated'; end if;
  if not exists(select 1 from public.user_events where event_name='tutorial_exited' and user_id=auth.uid() and properties->>'step'='3' and properties->>'step_id'='public-data' and properties->>'exit_reason'='escape') then raise exception 'Exit metadata missing'; end if;
  if not exists(select 1 from public.user_events where event_name='tutorial_started' and properties->>'run_id'=current_setting('test.tutorial_replay') and properties->>'replay'='true' and properties->>'launch'='manual') then raise exception 'Replay metadata missing'; end if;
  if not exists(select 1 from public.tutorial_runs where id=current_setting('test.tutorial_replay')::uuid and status='completed') then raise exception 'Completion missing'; end if;
end $$;
set local role authenticated;
select set_config('request.jwt.claim.sub','b9090909-0909-4909-8909-090909090909',true);
do $$ begin
  begin
    perform public.record_tutorial_event(current_setting('test.tutorial_run')::uuid,'step_viewed',4,4,4000);
    raise exception 'Another account can record tutorial activity';
  exception when insufficient_privilege then null; end;
  if public.start_tutorial(false) is null then raise exception 'Second account did not get onboarding'; end if;
end $$;
reset role;
set local role anon;
do $$ begin
  begin
    perform public.start_tutorial(false);
    raise exception 'Anonymous tutorial claim allowed';
  exception when insufficient_privilege then null; end;
end $$;
rollback;
