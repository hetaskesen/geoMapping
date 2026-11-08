-- Preserve older "desired sources" responses separately from actual usage.
alter table public.feedback add column sources_used text
  check(sources_used in ('0','1','2-3','4-5','6-10','10+'));
grant insert(sources_used) on public.feedback to anon,authenticated;
-- Earlier feedback stays intact; new submissions require the first two ratings.
alter table public.feedback add constraint feedback_core_ratings_required
  check(overall_rating is not null and map_rating is not null) not valid;
