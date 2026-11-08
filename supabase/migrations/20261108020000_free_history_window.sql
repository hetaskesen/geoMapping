-- Limit Free workspace history by source publication date. Workers retain full
-- history; Premium owners can read it. Existing ownership policies still apply.
create policy free_message_history on public.messages as restrictive
for select to authenticated using (
  published_at >= now() - interval '14 days'
  or exists (
    select 1 from public.profiles
    where id = (select auth.uid()) and plan in ('individual', 'business')
  )
);
