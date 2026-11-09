-- Account-scoped onboarding and content-free engagement analytics.
create table public.tutorial_runs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  version integer not null default 1 check(version=1),
  manual boolean not null,
  started_at timestamptz not null default now(),
  last_step integer not null default 1 check(last_step between 1 and 12),
  last_sequence integer not null default 0,
  status text not null default 'active' check(status in ('active','completed','exited'))
);
create unique index tutorial_first_run on public.tutorial_runs(user_id,version) where not manual;
alter table public.tutorial_runs enable row level security;
revoke all on public.tutorial_runs from public,anon,authenticated;
grant all on public.tutorial_runs to service_role;

alter table public.user_events drop constraint user_events_event_name_check;
alter table public.user_events add constraint user_events_event_name_check check(event_name in (
  'map_created','source_added','telegram_connected','signed_in','map_viewed','share_created','share_opened',
  'tutorial_started','tutorial_step_viewed','tutorial_next','tutorial_back','tutorial_completed','tutorial_exited'
));

create function public.start_tutorial(manual_start boolean default false) returns uuid
language plpgsql security definer set search_path='' as $$
declare tutorial public.tutorial_runs; replay boolean;
begin
  if auth.uid() is null then raise exception 'Sign in first.' using errcode='42501'; end if;
  if manual_start is null then raise exception 'Missing launch mode.' using errcode='22023'; end if;
  -- Serialize launch claims per account, including simultaneous devices.
  perform pg_advisory_xact_lock(hashtextextended(auth.uid()::text||':tutorial',0));
  if not manual_start and exists(select 1 from public.tutorial_runs where user_id=auth.uid() and version=1) then return null; end if;
  select exists(select 1 from public.tutorial_runs where user_id=auth.uid() and version=1) into replay;
  insert into public.tutorial_runs(user_id,manual) values(auth.uid(),manual_start) returning * into tutorial;
  insert into public.user_events(user_id,event_name,event_key,properties) values
    (auth.uid(),'tutorial_started','tutorial:'||tutorial.id||':start',jsonb_build_object('run_id',tutorial.id,'version',1,'total_steps',12,'step',1,'launch',case when manual_start then 'manual' else 'automatic' end,'replay',replay)),
    (auth.uid(),'tutorial_step_viewed','tutorial:'||tutorial.id||':0',jsonb_build_object('run_id',tutorial.id,'version',1,'total_steps',12,'step',1,'step_id','welcome','elapsed_ms',0));
  return tutorial.id;
end;
$$;

create function public.record_tutorial_event(run_id uuid,action text,step_number integer,sequence_number integer,elapsed_ms bigint,exit_reason text default null) returns void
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
    jsonb_build_object('run_id',run_id,'version',1,'total_steps',12,'step',step_number,'step_id',step_ids[step_number],
      'sequence',sequence_number,'elapsed_ms',elapsed_ms,'exit_reason',case when action='exited' then exit_reason else null end))
  on conflict on constraint user_events_user_id_event_key_key do nothing;
  -- Network requests can arrive out of order; never rewind stored progress.
  update public.tutorial_runs set last_step=step_number,last_sequence=sequence_number,
    status=case when action in ('completed','exited') then action else status end
    where id=run_id and last_sequence<sequence_number;
end;
$$;
revoke all on function public.start_tutorial(boolean) from public,anon;
revoke all on function public.record_tutorial_event(uuid,text,integer,integer,bigint,text) from public,anon;
grant execute on function public.start_tutorial(boolean) to authenticated;
grant execute on function public.record_tutorial_event(uuid,text,integer,integer,bigint,text) to authenticated;
