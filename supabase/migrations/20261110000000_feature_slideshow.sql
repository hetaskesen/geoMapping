-- Version 2 is a standalone slideshow. Preserve historical overlay analytics.
alter table public.tutorial_runs drop constraint tutorial_runs_version_check;
alter table public.tutorial_runs add constraint tutorial_runs_version_check check(version in (1,2));

drop index public.tutorial_first_run;
create unique index tutorial_first_run on public.tutorial_runs(user_id,version) where not manual and version=1;

create function public.start_feature_slideshow(manual_start boolean default false) returns uuid
language plpgsql security definer set search_path='' as $$
declare tutorial public.tutorial_runs; replay boolean;
begin
  if auth.uid() is null then raise exception 'Sign in first.' using errcode='42501'; end if;
  if manual_start is null then raise exception 'Missing launch mode.' using errcode='22023'; end if;
  perform pg_advisory_xact_lock(hashtextextended(auth.uid()::text||':tutorial',0));
  select exists(select 1 from public.tutorial_runs where user_id=auth.uid() and version=2) into replay;
  -- The frontend gates onboarding by an empty map list, independently of analytics.
  -- Repeated visits before map creation are real slideshow visits, not suppressed.
  insert into public.tutorial_runs(user_id,version,manual)
    values(auth.uid(),2,manual_start) returning * into tutorial;
  insert into public.user_events(user_id,event_name,event_key,properties) values
    (auth.uid(),'tutorial_started','tutorial:'||tutorial.id||':start',jsonb_build_object(
      'run_id',tutorial.id,'version',2,'format','slideshow','total_steps',12,'step',1,
      'launch',case when manual_start then 'manual' else 'automatic' end,'replay',replay)),
    (auth.uid(),'tutorial_step_viewed','tutorial:'||tutorial.id||':0',jsonb_build_object(
      'run_id',tutorial.id,'version',2,'format','slideshow','total_steps',12,'step',1,'step_id','welcome','elapsed_ms',0));
  return tutorial.id;
end;
$$;
revoke all on function public.start_feature_slideshow(boolean) from public,anon;
grant execute on function public.start_feature_slideshow(boolean) to authenticated;

create or replace function public.record_tutorial_event(run_id uuid,action text,step_number integer,sequence_number integer,elapsed_ms bigint,exit_reason text default null) returns void
language plpgsql security definer set search_path='' as $$
declare tutorial public.tutorial_runs; step_ids text[] := array['welcome','maps','public-data','government','telegram','history','locations','updates','regions','alerts','sharing','finish'];
begin
  if auth.uid() is null then raise exception 'Sign in first.' using errcode='42501'; end if;
  if action is null or action not in ('step_viewed','next','back','completed','exited')
    or step_number is null or step_number not between 1 and 12
    or sequence_number is null or sequence_number < 1
    or elapsed_ms is null or elapsed_ms < 0 or elapsed_ms > 604800000
    or (action='completed' and step_number<>12)
    or (action='exited' and (exit_reason is null or exit_reason not in ('close','escape','skip','page_exit','signed_out')))
    then raise exception 'Invalid tutorial event.' using errcode='22023'; end if;
  select * into tutorial from public.tutorial_runs where id=run_id and user_id=auth.uid() for update;
  if not found then raise exception 'Tutorial unavailable.' using errcode='42501'; end if;
  insert into public.user_events(user_id,event_name,event_key,properties)
  values(auth.uid(),'tutorial_'||action,'tutorial:'||run_id||':'||sequence_number,
    jsonb_build_object('run_id',run_id,'version',tutorial.version,'total_steps',12,'step',step_number,'step_id',step_ids[step_number],
      'sequence',sequence_number,'elapsed_ms',elapsed_ms,'exit_reason',case when action='exited' then exit_reason else null end))
  on conflict on constraint user_events_user_id_event_key_key do nothing;
  -- Network requests can arrive out of order; never rewind stored progress.
  update public.tutorial_runs set last_step=step_number,last_sequence=sequence_number,
    status=case when action in ('completed','exited') then action else status end
    where id=run_id and last_sequence<sequence_number;
end;
$$;
