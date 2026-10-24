-- Run against a migrated local Supabase database; all fixtures roll back.
begin;
insert into auth.users(id) values ('33333333-3333-4333-8333-333333333333');
set local role authenticated;
select set_config('request.jwt.claim.sub', '33333333-3333-4333-8333-333333333333', true);
-- A multi-row request must not leave even one row behind if it exceeds quota.
do $$ begin
  begin
    insert into public.maps(name) values ('First'), ('Second');
    raise exception 'Multi-row map quota was bypassed';
  exception when check_violation then null;
  end;
  if exists(select 1 from public.maps) then raise exception 'Rejected map request left rows behind'; end if;
end $$;
insert into public.maps(name) values ('Free map');
do $$ begin
  begin
    insert into public.sources(map_id,title,url)
      select id, 'News ' || n, 'https://t.me/limit_news_' || n
      from public.maps cross join generate_series(1,4) n;
    raise exception 'Multi-row source quota was bypassed';
  exception when check_violation then null;
  end;
  if exists(select 1 from public.sources) then raise exception 'Rejected source request left rows behind'; end if;
end $$;
insert into public.sources(map_id,title,url)
  select id, 'News ' || n, 'https://t.me/limit_news_' || n
  from public.maps cross join generate_series(1,3) n;
-- A failed fourth insert leaves exactly three rows; removing one frees a slot.
do $$ begin
  begin
    insert into public.sources(map_id,title,url) select id,'Fourth','https://t.me/limit_news_4' from public.maps;
    raise exception 'Fourth source was accepted';
  exception when check_violation then null;
  end;
  if (select count(*) from public.sources) <> 3 then raise exception 'Quota failure changed saved sources'; end if;
  begin
    update public.sources set map_id = map_id;
    raise exception 'Browser source reassignment allowed';
  exception when insufficient_privilege then null;
  end;
  begin
    update public.maps set owner_id = owner_id;
    raise exception 'Browser map reassignment allowed';
  exception when insufficient_privilege then null;
  end;
end $$;
delete from public.sources where url = 'https://t.me/limit_news_1';
insert into public.sources(map_id,title,url) select id,'Replacement','https://t.me/limit_news_4' from public.maps;
-- A worker's trusted credentials do not bypass the Free insert quotas either.
reset role;
set local role service_role;
do $$ begin
  begin
    insert into public.maps(owner_id,name) values ('33333333-3333-4333-8333-333333333333','Worker extra');
    raise exception 'Worker bypassed Free map quota';
  exception when check_violation then null;
  end;
  begin
    insert into public.sources(map_id,title,url)
      select id,'Worker extra','https://t.me/limit_news_5' from public.maps
      where owner_id = '33333333-3333-4333-8333-333333333333';
    raise exception 'Worker bypassed Free source quota';
  exception when check_violation then null;
  end;
end $$;
reset role;
-- Both paid plans remain unrestricted by Free quotas.
update public.profiles set plan = 'individual' where id = '33333333-3333-4333-8333-333333333333';
set local role authenticated;
insert into public.maps(name) values ('Individual extra');
insert into public.sources(map_id,title,url) select id,'Individual extra','https://t.me/limit_news_5' from public.maps where name = 'Free map';
reset role;
update public.profiles set plan = 'business' where id = '33333333-3333-4333-8333-333333333333';
set local role authenticated;
insert into public.maps(name) values ('Business extra');
insert into public.sources(map_id,title,url) select id,'Business extra','https://t.me/limit_news_6' from public.maps where name = 'Free map';
rollback;
