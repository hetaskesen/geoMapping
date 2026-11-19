create index feedback_user_id on public.feedback(user_id) where user_id is not null;

create function public.has_submitted_feedback() returns boolean
language sql stable security definer set search_path='' as $$
  select exists (
    select 1 from public.feedback where user_id = (select auth.uid())
  );
$$;
revoke all on function public.has_submitted_feedback() from public, anon;
grant execute on function public.has_submitted_feedback() to authenticated;
