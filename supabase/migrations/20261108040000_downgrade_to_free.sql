-- The browser may only request its own downgrade, never set an arbitrary plan.
create function public.downgrade_to_free() returns void
language plpgsql security definer set search_path='' as $$
begin
  if auth.uid() is null then raise exception 'Log in to change your plan.' using errcode='42501'; end if;
  -- Same lock as map/source creation: a concurrent insert cannot bypass limits.
  perform 1 from public.profiles where id=auth.uid() for update;
  if not found then raise exception 'Account not found.' using errcode='42501'; end if;
  if (select count(*) from public.maps where owner_id=auth.uid())>1 then
    raise exception 'Free includes one map. Keep one map before switching to Free.' using errcode='23514';
  end if;
  if exists(select 1 from public.sources s join public.maps m on m.id=s.map_id
    where m.owner_id=auth.uid() group by s.map_id having count(*)>3) then
    raise exception 'Free includes three sources. Keep up to three sources before switching to Free.' using errcode='23514';
  end if;
  update public.profiles set plan='free' where id=auth.uid();
end;
$$;
revoke all on function public.downgrade_to_free() from public,anon;
grant execute on function public.downgrade_to_free() to authenticated;
