-- Detailed publisher boundaries must not require clipping against the world
-- rectangle just to decide whether an area can be included in a share.
begin;
do $$ declare geometry jsonb; begin
  for geometry in select value from jsonb_array_elements('[
    null, {}, {"type":"Point","coordinates":[44,36]},
    {"type":"Polygon","coordinates":[]},
    {"type":"Polygon","coordinates":[[[44,36],[45,36],[45,37],[44,36]]]},
    {"type":"MultiPolygon","coordinates":[[[[179,-1],[-179,-1],[-179,1],[179,-1]]]]},
    {"type":"Polygon","coordinates":[[[44,36],[45,36]]]},
    {"type":"Polygon","coordinates":[[[44,36],[45,36],[45,37],["bad",36]]]},
    {"type":"Polygon","coordinates":[[[400,36],[401,36],[401,37],[400,36]]]},
    {"type":"Polygon","coordinates":[[[44,96],[45,96],[45,97],[44,96]]]}
  ]'::jsonb) loop
    if private.share_area_is_mappable(geometry) is distinct from private.area_in_region(geometry,-180,-90,180,90) then
      raise exception 'Share geometry eligibility changed: %',geometry;
    end if;
  end loop;
end $$;
insert into auth.users(id) values('79797979-aaaa-4797-8797-797979797979');
update public.profiles set plan='individual' where id='79797979-aaaa-4797-8797-797979797979';
select set_config('request.jwt.claim.sub','79797979-aaaa-4797-8797-797979797979',true);
insert into public.maps(owner_id,name) values(auth.uid(),'Detailed boundary share');
insert into public.sources(map_id,title,url)
select id,'Boundary source','https://t.me/share_boundary' from public.maps where name='Detailed boundary share';
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select id,7979,1,now(),'Detailed polygon',url||'/1' from public.sources where title='Boundary source';
insert into public.events(message_id,title,latitude,longitude,location_assessment)
select m.id,'Detailed area',null,null,jsonb_build_object('precision','area','geometry_source','https://example.org/boundary',
  'geometry',jsonb_build_object('type','Polygon','coordinates',jsonb_build_array((
    select jsonb_agg(jsonb_build_array(44+cos(2*pi()*n/12000),36+sin(2*pi()*n/12000)) order by n)
    from generate_series(0,12000) n))))
from public.messages m where channel_id=7979;
select set_config('test.boundary_map',(select id::text from public.maps where name='Detailed boundary share'),true);
set local role authenticated;
set local statement_timeout='2s';
select set_config('test.boundary_token',public.create_map_share(current_setting('test.boundary_map')::uuid)::text,true);
do $$ declare payload jsonb; begin
  payload:=public.read_map_share(current_setting('test.boundary_token')::uuid);
  if jsonb_array_length(payload->'events')<>1 then raise exception 'Detailed boundary missing from signed-in share'; end if;
  if jsonb_array_length(payload->'events'->0->'location_assessment'->'geometry'->'coordinates'->0)<>12001 then
    raise exception 'Shared geometry was truncated'; end if;
end $$;
reset role;
select set_config('request.jwt.claim.sub','',true);
set local role anon;
do $$ begin
  if jsonb_array_length(public.read_map_share(current_setting('test.boundary_token')::uuid)->'events')<>1 then
    raise exception 'Detailed boundary missing from anonymous snapshot'; end if;
end $$;
rollback;
