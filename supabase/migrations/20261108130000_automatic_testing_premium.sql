-- Operator-controlled complimentary enrollment; this never creates paid billing.
create table public.testing_settings (
  id boolean primary key default true check(id),
  premium_enabled boolean not null default true
);
insert into public.testing_settings default values;
alter table public.testing_settings enable row level security;
revoke all on public.testing_settings from public,anon,authenticated;
grant all on public.testing_settings to service_role;

create function public.grant_testing_access() returns boolean
language plpgsql security definer set search_path='' as $$
declare changed integer;
begin
  if auth.uid() is null then raise exception 'Log in to activate testing access.' using errcode='42501'; end if;
  if not coalesce((select premium_enabled from public.testing_settings where id),false) then return false; end if;
  perform 1 from public.profiles where id=auth.uid() for update;
  if not found then raise exception 'Account not found.' using errcode='42501'; end if;
  -- Grant once. An explicit later downgrade remains the user's choice.
  update public.profiles set plan='individual',testing_premium_granted_at=now()
    where id=auth.uid() and plan='free' and testing_premium_granted_at is null;
  get diagnostics changed=row_count;
  return changed>0;
end;
$$;
revoke all on function public.grant_testing_access() from public,anon;
grant execute on function public.grant_testing_access() to authenticated;

create or replace function public.activate_testing_premium() returns void
language plpgsql security definer set search_path='' as $$
begin
  if auth.uid() is null then raise exception 'Log in to activate testing access.' using errcode='42501'; end if;
  perform 1 from public.profiles where id=auth.uid() for update;
  if not found then raise exception 'Account not found.' using errcode='42501'; end if;
  if not coalesce((select premium_enabled from public.testing_settings where id),false) then
    raise exception 'Complimentary enrollment has ended.' using errcode='42501'; end if;
  update public.profiles set plan='individual',testing_premium_granted_at=coalesce(testing_premium_granted_at,now())
    where id=auth.uid() and plan='free';
end;
$$;
