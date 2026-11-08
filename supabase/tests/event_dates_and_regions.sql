begin;
insert into auth.users(id) values('23232323-2323-4232-8232-232323232323'),('34343434-3434-4343-8343-343434343434');
select set_config('request.jwt.claim.sub','23232323-2323-4232-8232-232323232323',true);
set local role authenticated;
insert into public.maps(name) values('Region test');
insert into public.sources(map_id,title,url) select id,'Regional source','https://t.me/region_test' from public.maps;
insert into public.watched_regions(map_id,name,west,south,east,north) select id,'Erbil area',43,35,45,38 from public.maps;
reset role;
update public.watched_regions set created_at=now()-interval '1 minute' where name='Erbil area';
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select id,2323,n,now(),'New report','https://t.me/region_test/'||n from public.sources cross join generate_series(1,4) n where url='https://t.me/region_test';
insert into public.events(message_id,title,latitude,longitude,occurred_at)
select id,'Recent event',36,44,now()-interval '1 day' from public.messages where channel_id=2323 and message_id=1;
insert into public.events(message_id,title,latitude,longitude,occurred_at)
select id,'Old event in new report',36,44,now()-interval '30 days' from public.messages where channel_id=2323 and message_id=2;
insert into public.events(message_id,title,latitude,longitude)
select id,'Outside region',50,10 from public.messages where channel_id=2323 and message_id=3;
-- The box is inside a publisher area; no fabricated centroid is needed.
insert into public.events(message_id,title,latitude,longitude,location_assessment)
select id,'Area warning',null,null,'{"precision":"area","geometry_source":"https://example.org/area","geometry":{"type":"Polygon","coordinates":[[[42,34],[46,34],[46,39],[42,39],[42,34]]]}}'
from public.messages where channel_id=2323 and message_id=4;
do $$ begin
  if (select count(*) from public.region_alerts)<>3 then raise exception 'Expected point and area alerts, not outside-point alert'; end if;
  if not exists(select 1 from public.messages where channel_id=2323 and message_id=2 and effective_at=now()-interval '30 days') then raise exception 'Event date did not replace publication fallback'; end if;
end $$;
set local role authenticated;
do $$ begin
  if exists(select 1 from public.messages where url='https://t.me/region_test/2') then raise exception 'Free account could read old event via fresh publication'; end if;
  if (select count(*) from public.region_alerts)<>2 then raise exception 'Free alert history not enforced'; end if;
end $$;
update public.region_alerts set read_at=now();
reset role;
-- Reprocessing must not create a new alert or reset its read state.
delete from public.events where message_id in(select id from public.messages where channel_id=2323 and message_id=1);
insert into public.events(message_id,title,latitude,longitude,occurred_at)
select id,'Reprocessed event',36,44,now()-interval '1 day' from public.messages where channel_id=2323 and message_id=1;
do $$ begin
  if (select count(*) from public.region_alerts)<>3 then raise exception 'Reprocessing duplicated an alert'; end if;
  if exists(select 1 from public.region_alerts where title='Reprocessed event' and read_at is null) then raise exception 'Reprocessing reset read state'; end if;
end $$;
-- Existing/historical reports do not flood a newly watched area.
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select id,2323,5,now()-interval '2 days','Imported history','https://t.me/region_test/5' from public.sources where url='https://t.me/region_test';
insert into public.events(message_id,title,latitude,longitude) select id,'Historical import',36,44 from public.messages where channel_id=2323 and message_id=5;
update public.watched_regions set enabled=false where name='Erbil area';
insert into public.events(message_id,title,latitude,longitude) select id,'Paused',36,44 from public.messages where channel_id=2323 and message_id=3;
do $$ begin
  if (select count(*) from public.region_alerts)<>3 then raise exception 'Historical or paused alert created'; end if;
  if not private.point_in_region(179,0,170,-10,-170,10) or private.point_in_region(0,0,170,-10,-170,10) then raise exception 'Date-line point check failed'; end if;
  if private.area_in_region('{"type":"Polygon","coordinates":[[[0,0],[10,0],[10,10],[0,10],[0,0]],[[2,2],[8,2],[8,8],[2,8],[2,2]]]}',3,3,4,4) then raise exception 'Area hole created a false alert'; end if;
  if not private.area_in_region('{"type":"Polygon","coordinates":[[[0,0],[10,0],[10,10],[0,10],[0,0]]]}',3,3,4,4) then raise exception 'Enclosing polygon missed'; end if;
  if private.area_in_region('{"type":"Polygon","coordinates":[[[179,-1],[-179,-1],[-179,1],[179,1],[179,-1]]]}',-1,-1,1,1) then raise exception 'Date-line polygon covered the rest of the world'; end if;
  if private.area_in_region('{"type":"Polygon","coordinates":[[[178,-2],[-178,-2],[-178,2],[178,2],[178,-2]],[[-179,-1],[179,-1],[179,1],[-179,1],[-179,-1]]]}',179.2,-0.5,179.8,0.5) then raise exception 'Date-line polygon hole caused a false alert'; end if;
  if not private.area_in_region('{"type":"Polygon","coordinates":[[[179,-1],[-179,-1],[-179,1],[179,1],[179,-1]]]}',178,-2,180,2) then raise exception 'Date-line polygon missed'; end if;
end $$;
-- An old publication can contain a recent event; only the recent event is visible.
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select id,2323,6,now()-interval '60 days','Older report with supplied dates','https://t.me/region_test/6' from public.sources where url='https://t.me/region_test';
insert into public.events(message_id,title,latitude,longitude,occurred_at)
select id,'Recent observation in older report',36,44,now()-interval '1 day' from public.messages where channel_id=2323 and message_id=6;
insert into public.events(message_id,title,latitude,longitude,occurred_at)
select id,'Old event in the same report',36,44,now()-interval '30 days' from public.messages where channel_id=2323 and message_id=6;
set local role authenticated;
do $$ begin
  if not exists(select 1 from public.messages where url='https://t.me/region_test/6') then raise exception 'Recent event hidden by older publication date'; end if;
  if (select count(*) from public.events e join public.messages m on m.id=e.message_id where m.url='https://t.me/region_test/6')<>1 then raise exception 'Per-event Free history was not respected'; end if;
end $$;
reset role;
delete from public.events where title='Recent observation in older report';
set local role authenticated;
do $$ begin
  if exists(select 1 from public.messages where url='https://t.me/region_test/6') then raise exception 'Deleted recent event left a stale effective date'; end if;
end $$;
reset role;
-- Date-only NASA observations collected after watching count on that UTC day;
-- old cached observations projected into a map do not generate a backlog.
update public.watched_regions set enabled=true where name='Erbil area';
insert into public.sources(map_id,title,url,kind) select id,'NASA','https://eonet.gsfc.nasa.gov/','public_data' from public.maps where name='Region test';
insert into public.messages(source_id,channel_id,message_id,published_at,text,url,media_type,raw_json,first_imported_at)
values(null,-2,232301,date_trunc('day',now() at time zone 'UTC') at time zone 'UTC','Cached NASA','https://example.org/cached','public_update','{"provider_keys":["nasa_eonet"],"structured_public":true}',now()-interval '2 days'),
(null,-2,232302,date_trunc('day',now() at time zone 'UTC') at time zone 'UTC','New NASA','https://example.org/new','public_update','{"provider_keys":["nasa_eonet"],"structured_public":true}',now());
insert into public.messages(source_id,channel_id,message_id,published_at,text,url,media_type,raw_json,shared_message_id)
select s.id,c.channel_id,c.message_id,c.published_at,c.text,c.url,c.media_type,c.raw_json,c.id
from public.sources s cross join public.messages c where s.url='https://eonet.gsfc.nasa.gov/' and c.source_id is null and c.message_id in (232301,232302);
insert into public.events(message_id,title,latitude,longitude,occurred_at,location_assessment)
select id,text,36,44,published_at,'{"date_basis":"observation_date"}' from public.messages where source_id is not null and channel_id=-2 and message_id in (232301,232302);
do $$ begin
  if exists(select 1 from public.region_alerts where title='Cached NASA') then raise exception 'Cached NASA observation created backlog'; end if;
  if not exists(select 1 from public.region_alerts where title='New NASA' and date_basis='observation_date') then raise exception 'New date-only NASA observation missed'; end if;
end $$;
select set_config('test.region_map',(select id::text from public.maps where name='Region test'),true);
select set_config('request.jwt.claim.sub','34343434-3434-4343-8343-343434343434',true);
set local role authenticated;
do $$ begin
  if exists(select 1 from public.watched_regions) or exists(select 1 from public.region_alerts) then raise exception 'Foreign region data exposed'; end if;
  begin
    insert into public.watched_regions(map_id,name,west,south,east,north) values(current_setting('test.region_map')::uuid,'Foreign',43,35,45,38);
    raise exception 'Foreign watch allowed';
  exception when insufficient_privilege then null; end;
  begin
    insert into public.region_alerts(region_id,message_id,title,source_title,source_url,event_date,date_basis) values(gen_random_uuid(),1,'Fake','Fake','https://example.org',now(),'event_date');
    raise exception 'Browser forged an alert';
  exception when insufficient_privilege then null; end;
end $$;
rollback;
