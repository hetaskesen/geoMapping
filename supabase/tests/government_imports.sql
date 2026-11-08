begin;
insert into auth.users(id) values ('88888888-8888-4888-8888-888888888888'), ('99999999-9999-4999-8999-999999999999');
set local role authenticated;
select set_config('request.jwt.claim.sub','88888888-8888-4888-8888-888888888888',true);
insert into public.maps(name) values ('Government test');
select public.add_ny_government_updates(id) from public.maps;
select public.add_ny_government_updates(id) from public.maps;
do $$ begin
  if (select count(*) from public.sources)<>1 then raise exception 'Repeated request duplicated the source'; end if;
  if (select count(*) from public.government_imports)<>58 then raise exception 'Expected 58 distinct record providers'; end if;
  if (select sum(cardinality(counties)) from public.government_providers)<>62 then raise exception 'County coverage is incomplete'; end if;
  if (select kind from public.sources)<>'ny_government' then raise exception 'Source kind missing'; end if;
  begin
    update public.government_imports set status='completed';
    raise exception 'Browser forged collection' using errcode='23514';
  exception when insufficient_privilege then null; end;
  begin
    insert into public.sources(map_id,title,url) select id,'Fake government','https://example.com/' from public.maps;
    raise exception 'Browser bypassed source URL constraint';
  exception when check_violation then null; end;
end $$;
select set_config('test.government_map',(select id::text from public.maps),true);
select set_config('request.jwt.claim.sub','99999999-9999-4999-8999-999999999999',true);
do $$ begin
  if exists(select 1 from public.government_imports) then raise exception 'Other account can see jobs'; end if;
  begin
    perform public.add_ny_government_updates(current_setting('test.government_map')::uuid);
    raise exception 'Other account queued imports' using errcode='23514';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
delete from public.sources where kind='ny_government' and map_id=current_setting('test.government_map')::uuid;
do $$ begin
  if exists(select 1 from public.government_imports) then raise exception 'Deleting source left jobs'; end if;
end $$;
rollback;
