-- Run as an administrator in the Supabase SQL editor. No client read access.
-- Version 1: retired live overlay. Version 2: standalone feature slideshow.
-- Replays, completions and explicit exits for each version.
select properties->>'version' as version,
  count(*) filter(where event_name='tutorial_started') as starts,
  count(distinct user_id) filter(where event_name='tutorial_started') as users,
  count(*) filter(where event_name='tutorial_started' and properties->>'replay'='true') as replays,
  count(*) filter(where event_name='tutorial_completed') as completions,
  count(*) filter(where event_name='tutorial_exited') as exits
from public.user_events where event_name like 'tutorial_%'
group by properties->>'version';

-- Where people leave, including the exit mechanism and tutorial step.
select properties->>'version' as version, (properties->>'step')::integer as step, properties->>'step_id' as feature,
  properties->>'exit_reason' as reason, count(*) as exits
from public.user_events where event_name='tutorial_exited'
group by 1,2,3,4 order by 1,2,4;

-- Per-run progress. Active runs with old activity are possible interrupted visits:
-- browsers may drop pagehide requests on tab closure, crashes or loss of network.
select r.id, r.user_id, r.version, r.manual, r.started_at, r.status, r.last_step,
  max(e.occurred_at) as last_activity,
  max((e.properties->>'elapsed_ms')::bigint) as elapsed_ms
from public.tutorial_runs r
left join public.user_events e on e.properties->>'run_id'=r.id::text
where e.event_name like 'tutorial_%'
group by r.id order by r.started_at desc;
