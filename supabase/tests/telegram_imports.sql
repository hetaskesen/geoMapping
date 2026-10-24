begin;
insert into auth.users(id) values ('66666666-6666-4666-8666-666666666666'), ('77777777-7777-4777-8777-777777777777');
insert into private.telegram_connections(owner_id,session_ciphertext) values ('66666666-6666-4666-8666-666666666666','test-ciphertext');
set local role authenticated;
select set_config('request.jwt.claim.sub', '66666666-6666-4666-8666-666666666666', true);
insert into public.maps(name) values ('Import test');
select public.add_telegram_import(id, 'Channel', 'https://t.me/test_channel', 7) from public.maps;
do $$
declare map uuid;
begin
 select id into map from public.maps limit 1;
 if (select count(*) from public.telegram_imports where days=7 and status='queued') <> 1 then
  raise exception 'Import was not queued';
 end if;
 begin
  perform public.add_telegram_import(map,'Bad days','https://t.me/test_other',31);
  raise exception 'Invalid days accepted' using errcode='23514';
 exception when raise_exception then null;
 end;
 begin
  perform public.add_telegram_import(map,'Bad URL','https://example.com/private',7);
  raise exception 'External link accepted' using errcode='23514';
 exception when raise_exception then null;
 end;
 if (select count(*) from public.sources) <> 1 then raise exception 'Invalid request left a source'; end if;
 begin
  perform session_ciphertext from private.telegram_connections;
  raise exception 'Browser can read Telegram credentials';
 exception when insufficient_privilege then null;
 end;
 begin
  update public.telegram_imports set status='completed';
  raise exception 'Browser may forge completion';
 exception when insufficient_privilege then null;
 end;
end $$;
select public.add_telegram_import(id,'Private channel','https://t.me/+private',1) from public.maps;
reset role;
do $$ begin
 if exists(select 1 from public.telegram_imports j join public.sources s on s.id=j.source_id join public.maps m on m.id=s.map_id
 where j.connection_id is distinct from (select id from private.telegram_connections where owner_id=m.owner_id)) then
 raise exception 'Import not bound to owner connection'; end if;
end $$;
select set_config('test.import_map', (select id::text from public.maps where name='Import test'), true);
set local role authenticated;
select set_config('request.jwt.claim.sub', '77777777-7777-4777-8777-777777777777', true);
do $$ begin
 if exists(select 1 from public.telegram_imports) then raise exception 'Cross-account job visible'; end if;
 begin
  perform public.add_telegram_import(current_setting('test.import_map')::uuid,'Foreign','https://t.me/foreign_channel',7);
  raise exception 'Cross-account import allowed';
 exception when insufficient_privilege then null;
 end;
end $$;
insert into public.maps(name) values ('Disconnected map');
do $$ begin
 begin
  perform public.add_telegram_import((select id from public.maps limit 1),'No connection','https://t.me/test_news',7);
  raise exception 'Disconnected user queued an import' using errcode='23514';
 exception when raise_exception then null;
 end;
 if exists(select 1 from public.sources) then raise exception 'Disconnected request left a source'; end if;
end $$;
rollback;
