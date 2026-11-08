-- Free history is enforced on messages and their events; Premium retains history.
begin;
insert into auth.users(id) values ('33333333-3333-4333-8333-333333333333');
set local role authenticated;
select set_config('request.jwt.claim.sub', '33333333-3333-4333-8333-333333333333', true);
insert into public.maps(name) values ('History test');
insert into public.sources(map_id,title,url)
select id,'History source','https://t.me/history_test' from public.maps;
reset role;
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select id,333,n,now() - n * interval '1 day','Notice','https://t.me/history_test/' || n
from public.sources cross join (values (1),(13),(15),(30)) ages(n)
where url = 'https://t.me/history_test';
insert into public.events(message_id,title,latitude,longitude)
select id,'Test event',35,44 from public.messages where channel_id=333;
set local role authenticated;
do $$ begin
  if (select count(*) from public.messages) <> 2 or (select count(*) from public.events) <> 2 then
    raise exception 'Free history must hide messages and events older than 14 days';
  end if;
end $$;
reset role;
update public.profiles set plan='individual' where id='33333333-3333-4333-8333-333333333333';
set local role authenticated;
do $$ begin
  if (select count(*) from public.messages) <> 4 or (select count(*) from public.events) <> 4 then
    raise exception 'Premium must retain full history';
  end if;
end $$;
rollback;
