-- Run in the Supabase SQL editor. This report only reads data.
-- Edit the signup dates or UUID lists in the testers section to change the cohort.
-- The result is one row per tester, with group totals repeated for easy filtering.
-- Review feedback and location notes for personal details before sharing.
with testers as (
  select a.id, a.created_at as signup, a.confirmed_at, a.last_sign_in_at,
         coalesce(a.invited_at, a.created_at) as starts_at
  from auth.users a
  left join public.profiles p on p.id = a.id
  where a.created_at >= timestamptz '2026-11-09 00:00 America/New_York'
    and a.created_at < now()  -- Replace now() here to set a signup cutoff.
    and a.deleted_at is null
    and not a.is_anonymous
    -- Optional: and a.id in ('tester-uuid')
    -- Optional: and a.id not in ('internal-account-uuid')
    and coalesce(a.email, '') !~*
      '(^|[.+_-])(test[0-9]*|dev|demo|qa|smoke|fixture)([.+_@-]|$)|@(example\.(com|org|net)|localhost|[^@]+\.test)$'
    and coalesce(p.name, '') !~*
      '(^|[[:space:]._-])(test[0-9]*|dev|demo|qa|smoke|fixture)([[:space:]._-]|$)'
    and coalesce(a.raw_app_meta_data->>'role', '') not in ('admin', 'developer', 'test')
    and coalesce(a.raw_app_meta_data->>'test_account', '') <> 'true'
    and not coalesce(a.is_super_admin, false)
),
windows as (
  select *, least(now(), starts_at + interval '168 hours') as ends_at,
         case when now() >= starts_at + interval '168 hours'
           then 'Full week' else 'Partial week' end as week
  from testers
  where starts_at < now()
),
week_events as (
  select e.*
  from public.user_events e
  join windows w on w.id = e.user_id
  where e.occurred_at >= w.starts_at and e.occurred_at < w.ends_at
),
inventory as (
  select owner_id as user_id, id, created_at, 'map_created' as action, null::text as kind
  from public.maps
  union all
  select m.owner_id, s.id, s.created_at, 'source_added', s.kind
  from public.sources s
  join public.maps m on m.id = s.map_id
),
-- Keep recorded creations even after deletion. Add surviving rows only when
-- their creation event is missing, so each object is counted once.
creations as (
  select user_id, event_name as action, occurred_at, properties->>'kind' as kind,
         true as recorded,
         case when event_name = 'map_created' then map_id is null else source_id is null end as deleted
  from week_events
  where event_name in ('map_created', 'source_added')
  union all
  select i.user_id, i.action, i.created_at, i.kind, false, false
  from inventory i
  join windows w on w.id = i.user_id
  where i.created_at >= w.starts_at and i.created_at < w.ends_at
    and not exists (
      select 1 from week_events e
      where e.user_id = i.user_id and e.event_name = i.action
        and i.id = case when i.action = 'map_created' then e.map_id else e.source_id end
    )
),
weekly_feedback as (
  select f.user_id, f.created_at, f.page, f.overall_rating, f.map_rating,
         f.telegram_rating, f.desired_sources, f.maps_used, f.sources_used, f.comments
  from public.feedback f
  join windows w on w.id = f.user_id
  where f.created_at >= w.starts_at and f.created_at < w.ends_at
),
weekly_corrections as (
  select l.user_id, l.created_at, l.issue, l.status, l.note
  from public.location_corrections l
  join windows w on w.id = l.user_id
  where l.created_at >= w.starts_at and l.created_at < w.ends_at
),
activity as (
  select user_id, occurred_at from week_events
  union all select user_id, occurred_at from creations where not recorded
  union all select user_id, created_at from weekly_feedback
  union all select user_id, created_at from weekly_corrections
  union all
  select r.user_id, r.started_at from public.tutorial_runs r
  join windows w on w.id = r.user_id
  where r.started_at >= w.starts_at and r.started_at < w.ends_at
  union all
  select id, last_sign_in_at from windows
  where last_sign_in_at >= starts_at and last_sign_in_at < ends_at
),
per_tester as (
  select left(md5('geomapper-first-week:' || w.id::text), 12) as tester_id,
         w.week, (w.signup at time zone 'America/New_York')::date as signup_date,
         w.confirmed_at is not null as confirmed,
         c.maps_created, c.sources_added, a.active_days, a.latest_activity,
         i.current_maps, i.current_sources,
         c.recorded_map_creations, c.recorded_source_additions,
         c.deleted_maps, c.deleted_sources, c.source_types,
         array(select distinct event_name from week_events where user_id = w.id order by event_name)
           as tracked_features,
         array(select concat_ws(' / ', e.event_name, e.properties->>'step_id', e.properties->>'exit_reason')
               from week_events e where e.user_id = w.id
                 and e.event_name in ('tutorial_completed', 'tutorial_exited')
               order by e.occurred_at) as tutorial_outcomes,
         array(select to_jsonb(f) - 'user_id' from weekly_feedback f where f.user_id = w.id) as feedback,
         array(select to_jsonb(l) - 'user_id' from weekly_corrections l where l.user_id = w.id) as location_reports
  from windows w
  cross join lateral (
    select count(*) filter (where action = 'map_created') as maps_created,
           count(*) filter (where action = 'source_added') as sources_added,
           count(*) filter (where action = 'map_created' and recorded) as recorded_map_creations,
           count(*) filter (where action = 'source_added' and recorded) as recorded_source_additions,
           count(*) filter (where action = 'map_created' and deleted) as deleted_maps,
           count(*) filter (where action = 'source_added' and deleted) as deleted_sources,
           array_agg(kind order by kind) filter (where action = 'source_added') as source_types
    from creations where user_id = w.id
  ) c
  cross join lateral (
    select count(*) filter (where action = 'map_created') as current_maps,
           count(*) filter (where action = 'source_added') as current_sources
    from inventory where user_id = w.id
  ) i
  cross join lateral (
    select count(distinct (occurred_at at time zone 'America/New_York')::date) as active_days,
           max(occurred_at) at time zone 'America/New_York' as latest_activity
    from activity where user_id = w.id
  ) a
)
select *,
       count(*) over (partition by week) as group_signups,
       count(*) filter (where maps_created > 0) over (partition by week) as group_map_creators,
       count(*) filter (where sources_added > 0) over (partition by week) as group_source_adders,
       count(*) filter (where active_days > 1) over (partition by week) as group_returned
from per_tester
order by week, signup_date, tester_id;
