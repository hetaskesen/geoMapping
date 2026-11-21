-- Durable per-message extraction. Writes are server-only; owners can read progress.
create table public.location_jobs (
  message_id bigint primary key references public.messages(id) on delete cascade,
  revision bigint not null default 1,
  status text not null default 'queued' check (status in ('queued','running','completed','failed')),
  attempts integer not null default 0,
  next_attempt_at timestamptz not null default now(),
  error text,
  updated_at timestamptz not null default now()
);
create index location_jobs_due on public.location_jobs(next_attempt_at, message_id) where status='queued';
alter table public.location_jobs enable row level security;
create policy own_location_jobs on public.location_jobs for select to authenticated
  using (exists(select 1 from public.messages m where m.id=location_jobs.message_id));
revoke all on public.location_jobs from public, anon, authenticated;
grant select on public.location_jobs to authenticated;
grant all on public.location_jobs to service_role;

create function private.queue_location_job() returns trigger

language plpgsql security definer set search_path = '' as $$
begin
  if tg_op = 'UPDATE' and new.text is not distinct from old.text then return new; end if;
  -- An edited source invalidates every previously extracted event immediately.
  delete from public.events where message_id=new.id;
  insert into public.location_jobs(message_id) values(new.id)
  on conflict (message_id) do update set revision=public.location_jobs.revision+1,
    status='queued', attempts=0, next_attempt_at=now(), error=null, updated_at=now();
  return new;
end;
$$;
revoke all on function private.queue_location_job() from public, anon, authenticated;
create trigger queue_location_job after insert or update of text on public.messages
  for each row execute function private.queue_location_job();
-- Queue already-imported messages once. Extraction starts only when its worker runs.
insert into public.location_jobs(message_id) select id from public.messages on conflict do nothing;

create function public.location_job_summary(target_source uuid) returns jsonb
language sql stable security invoker set search_path = '' as $$
  select jsonb_build_object(
    'queued', count(*) filter(where j.status='queued'),
    'running', count(*) filter(where j.status='running'),
    'completed', count(*) filter(where j.status='completed'),
    'failed', count(*) filter(where j.status='failed')
  ) from public.location_jobs j join public.messages m on m.id=j.message_id
  where m.source_id=target_source;
$$;
revoke all on function public.location_job_summary(uuid) from public, anon;
grant execute on function public.location_job_summary(uuid) to authenticated;
