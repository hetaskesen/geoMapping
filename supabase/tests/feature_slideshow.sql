begin;
insert into auth.users(id) values('c9090909-0909-4909-8909-090909090909');
select set_config('request.jwt.claim.sub','c9090909-0909-4909-8909-090909090909',true);
set local role authenticated;
-- Legacy onboarding must not suppress the new slideshow.
select public.start_tutorial(false);
select set_config('test.slideshow',public.start_feature_slideshow(false)::text,true);
select public.record_tutorial_event(current_setting('test.slideshow')::uuid,'step_viewed',2,1,1000);
select public.record_tutorial_event(current_setting('test.slideshow')::uuid,'exited',2,2,2000,'skip');
select public.start_feature_slideshow(false);
select public.start_feature_slideshow(true);
reset role;
do $$ begin
  if (select count(*) from public.tutorial_runs where user_id=auth.uid() and version=2)<>3 then raise exception 'Slideshow launches missing'; end if;
  if not exists(select 1 from public.user_events where event_name='tutorial_started' and properties->>'run_id'=current_setting('test.slideshow') and properties->>'version'='2' and properties->>'launch'='automatic' and properties->>'format'='slideshow') then raise exception 'Slideshow launch metadata incorrect'; end if;
  if not exists(select 1 from public.user_events where event_name='tutorial_exited' and properties->>'run_id'=current_setting('test.slideshow') and properties->>'version'='2' and properties->>'step'='2') then raise exception 'Slideshow exit metadata incorrect'; end if;
  if (select count(*) from public.user_events where event_name='tutorial_started' and user_id=auth.uid() and properties->>'version'='2' and properties->>'replay'='true')<>2 then raise exception 'Slideshow replays missing'; end if;
end $$;
set local role anon;
do $$ begin
  begin
    perform public.start_feature_slideshow(false);
    raise exception 'Anonymous slideshow analytics allowed';
  exception when insufficient_privilege then null; end;
end $$;
rollback;
