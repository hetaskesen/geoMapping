-- Run against a migrated local Supabase database: psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/tests/ownership.sql
begin;
insert into auth.users(id) values
('11111111-1111-4111-8111-111111111111'),
('22222222-2222-4222-8222-222222222222');
set local role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111111', true);
insert into public.maps(name) values ('Owner map');
insert into public.sources(map_id, title, url)
select id, 'Source ' || n, 'https://t.me/news_' || n from public.maps cross join generate_series(1,3) n;
do $$
begin
  begin
    insert into public.maps(name) values ('Excess map');
    raise exception 'Map limit was bypassed';
  exception when check_violation then null;
  end;
  begin
    insert into public.sources(map_id,title,url) select id,'Fourth','https://t.me/news_4' from public.maps;
    raise exception 'Source limit was bypassed';
  exception when check_violation then null;
  end;
  begin
    update public.profiles set plan = 'business';
    raise exception 'Plan escalation allowed';
  exception when insufficient_privilege then null;
  end;
  begin
    insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
    select id,1,1,now(),'Fake','fake' from public.sources limit 1;
    raise exception 'Browser ingestion allowed';
  exception when insufficient_privilege then null;
  end;
end;
$$;
reset role;
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select id,1,1,now(),'Private text','https://t.me/news_1/1' from public.sources where url = 'https://t.me/news_1';
insert into public.events(message_id,title,latitude,longitude)
select id,'Located report',35,44 from public.messages where channel_id = 1 and source_id in
(select id from public.sources where map_id in (select id from public.maps where owner_id = '11111111-1111-4111-8111-111111111111'));
set local role authenticated;
do $$ begin
  if (select count(*) from public.events) <> 1 then raise exception 'Owner cannot read event'; end if;
  begin
    perform raw_json from public.messages;
    raise exception 'Raw JSON exposed';
  exception when insufficient_privilege then null;
  end;
end $$;
select set_config('request.jwt.claim.sub', '22222222-2222-4222-8222-222222222222', true);
do $$ begin
  if exists(select 1 from public.maps) or exists(select 1 from public.sources)
    or exists(select 1 from public.events) or exists(select 1 from public.messages) then
    raise exception 'Cross-account data exposed';
  end if;
end $$;
reset role;
update public.profiles set plan = 'individual' where id = '22222222-2222-4222-8222-222222222222';
set local role authenticated;
insert into public.maps(name) values ('Paid map one'), ('Paid map two');
set local role anon;
do $$ begin
  begin
    perform id from public.maps;
    raise exception 'Anonymous data exposed';
  exception when insufficient_privilege then null;
  end;
end $$;
rollback;
