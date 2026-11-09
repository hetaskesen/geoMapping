begin;
insert into auth.users(id) values('78787878-aaaa-4787-8787-787878787878'),('89898989-bbbb-4898-8898-898989898989');
update public.profiles set plan='individual' where id='78787878-aaaa-4787-8787-787878787878';
select set_config('request.jwt.claim.sub','78787878-aaaa-4787-8787-787878787878',true);
insert into public.maps(owner_id,name) values(auth.uid(),'Filtered share');
insert into public.sources(map_id,title,url)
select id,'Source '||n,'https://t.me/share_filter_'||n from public.maps cross join generate_series(1,3) n where name='Filtered share';
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select s.id,7878,n,case when n=1 then now()-interval '10 days' else now()-interval '2 days' end,'Test',s.url||'/'||n
from public.sources s cross join generate_series(1,5) n where s.title='Source 1';
insert into public.events(message_id,title,latitude,longitude,occurred_at)
select m.id,case m.message_id when 1 then 'Recent event in older report' when 2 then 'Old event in recent report' when 3 then 'Publication fallback' when 4 then 'Future event' else 'Unmapped' end,
case when m.message_id=5 then null else 36 end,case when m.message_id=5 then null else 44 end,
case m.message_id when 1 then now()-interval '2 days' when 2 then now()-interval '10 days' when 4 then now()+interval '1 day' else null end
from public.messages m where m.channel_id=7878;
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select s.id,7879,n,now(),'B',s.url||'/'||n from public.sources s cross join generate_series(1,2) n where s.title='Source 2';
insert into public.events(message_id,title,latitude,longitude,occurred_at)
select id,case message_id when 1 then 'B older than one day' else 'B recent' end,36,44,
case message_id when 1 then now()-interval '2 days' else now()-interval '12 hours' end from public.messages where channel_id=7879;
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select id,7880,1,now(),'Omitted source',url||'/1' from public.sources where title='Source 3';
insert into public.events(message_id,title,latitude,longitude) select id,'Omitted source',36,44 from public.messages where channel_id=7880;
select set_config('test.share_map',(select id::text from public.maps where name='Filtered share'),true);
select set_config('test.share_filters',(select jsonb_agg(jsonb_build_object('source_id',id,'days',case title when 'Source 1' then 3 else 1 end))::text from public.sources where title in ('Source 1','Source 2')),true);
set local role authenticated;
select set_config('test.filtered_token',public.create_map_share(current_setting('test.share_map')::uuid,current_setting('test.share_filters')::jsonb)::text,true);
do $$ declare payload jsonb; begin
  payload:=public.read_map_share(current_setting('test.filtered_token')::uuid);
  if jsonb_array_length(payload->'events')<>3 or payload->'filter_days'<>'[1,3]'::jsonb then raise exception 'Per-source date ranges not applied'; end if;
  if exists(select 1 from jsonb_array_elements(payload->'events') e where e->>'title' in ('Old event in recent report','Future event','Unmapped','B older than one day','Omitted source')) then raise exception 'Filtered-out event exposed'; end if;
  begin
    perform public.create_map_share(current_setting('test.share_map')::uuid,'[{"source_id":"00000000-0000-4000-8000-000000000000","days":3}]');
    raise exception 'Foreign source accepted';
  exception when invalid_parameter_value then null; end;
  begin
    perform public.create_map_share(current_setting('test.share_map')::uuid,jsonb_build_array(jsonb_build_object('source_id',(current_setting('test.share_filters')::jsonb->0->>'source_id'),'days',2)));
    raise exception 'Invalid range accepted';
  exception when invalid_parameter_value then null; end;
end $$;
reset role;
-- New observations in the original sources appear for signed-in viewers; a new
-- source added to the owner's map is not silently exposed by an existing link.
insert into public.sources(map_id,title,url) values(current_setting('test.share_map')::uuid,'New source','https://t.me/share_new_source');
insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
select id,7881,1,now(),'New update',url||'/new' from public.sources where title in ('Source 1','New source');
insert into public.events(message_id,title,latitude,longitude)
select m.id,case s.title when 'Source 1' then 'New included update' else 'New excluded source' end,36,44 from public.messages m join public.sources s on s.id=m.source_id where m.channel_id=7881;
select set_config('test.excluded_event',(select id::text from public.events where title='New excluded source'),true);
select set_config('request.jwt.claim.sub','',true);
set local role anon;
do $$ declare payload jsonb; begin
  payload:=public.read_map_share(current_setting('test.filtered_token')::uuid);
  if jsonb_array_length(payload->'events')<>3 or payload->>'snapshot'<>'true' then raise exception 'Snapshot changed after link creation'; end if;
end $$;
reset role;
select set_config('request.jwt.claim.sub','89898989-bbbb-4898-8898-898989898989',true);
set local role authenticated;
do $$ declare payload jsonb; begin
  payload:=public.read_map_share(current_setting('test.filtered_token')::uuid);
  if jsonb_array_length(payload->'events')<>4 or payload->>'snapshot'<>'false' then raise exception 'Signed-in filtered updates missing'; end if;
  if exists(select 1 from jsonb_array_elements(payload->'events') e where e->>'title'='New excluded source') then raise exception 'New source leaked through saved filters'; end if;
  begin
    perform public.submit_location_correction(current_setting('test.excluded_event')::bigint,'other','Not in this filtered share',gen_random_uuid(),current_setting('test.filtered_token')::uuid);
    raise exception 'Correction accepted for an unseen source';
  exception when insufficient_privilege then null; end;
end $$;
rollback;
