-- Persist delayed retries across worker restarts. Queued retries continue to
-- occupy the existing per-source active-job uniqueness constraint.
alter table public.telegram_imports
 add column retry_count integer not null default 0 check (retry_count >= 0),
 add column next_attempt_at timestamptz not null default now();
create index telegram_import_due on public.telegram_imports(next_attempt_at, created_at)
 where status='queued';
