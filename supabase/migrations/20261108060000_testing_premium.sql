-- Record complimentary access separately from any future payment/subscription.
alter table public.profiles add column testing_premium_granted_at timestamptz;
create function public.activate_testing_premium() returns void
language plpgsql security definer set search_path='' as $$
begin
  if auth.uid() is null then raise exception 'Log in to activate testing access.' using errcode='42501'; end if;
  perform 1 from public.profiles where id=auth.uid() for update;
  if not found then raise exception 'Account not found.' using errcode='42501'; end if;
  update public.profiles set plan='individual',testing_premium_granted_at=coalesce(testing_premium_granted_at,now())
    where id=auth.uid() and plan='free';
end;
$$;
revoke all on function public.activate_testing_premium() from public,anon;
grant execute on function public.activate_testing_premium() to authenticated;
-- When complimentary enrollment ends, revoke this grant and update the UI.
-- Existing tester accounts are never enrolled in paid billing by this function.
