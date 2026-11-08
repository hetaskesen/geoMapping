-- Pre-migration fixture: two private maps already paid to import the same notice.
insert into auth.users(id) values('eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee'),('ffffffff-ffff-4fff-8fff-ffffffffffff');
insert into public.maps(owner_id,name) values
('eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee','Cache upgrade A'),('ffffffff-ffff-4fff-8fff-ffffffffffff','Cache upgrade B');
select set_config('request.jwt.claim.sub','eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',false);
select public.add_public_updates(id,array['infrastructure']) from public.maps where name='Cache upgrade A';
select set_config('request.jwt.claim.sub','ffffffff-ffff-4fff-8fff-ffffffffffff',false);
select public.add_public_updates(id,array['funding']) from public.maps where name='Cache upgrade B';
insert into public.messages(source_id,channel_id,message_id,published_at,text,url,media_type,raw_json)
select s.id,-1,777333,now(),'Existing processed bridge notice','https://www.federalregister.gov/cache-upgrade',
'public_update',jsonb_build_object('provider_keys',jsonb_build_array(i.provider_key))
from public.sources s join public.maps m on m.id=s.map_id join public.government_imports i on i.source_id=s.id
where m.name in ('Cache upgrade A','Cache upgrade B');
update public.location_jobs j set status='completed',revision=7,attempts=1
from public.messages m join public.sources s on s.id=m.source_id join public.maps p on p.id=s.map_id
where j.message_id=m.id and p.name='Cache upgrade A';
insert into public.events(message_id,title,latitude,longitude,location_assessment)
select m.id,'Already located bridge',40,-73,'{"date_basis":"publication_date"}'
from public.messages m join public.sources s on s.id=m.source_id join public.maps p on p.id=s.map_id
where p.name='Cache upgrade A';
