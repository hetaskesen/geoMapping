-- A statewide government feed occupies one source slot and needs no Telegram login.
alter table public.sources add column kind text not null default 'telegram'
  check (kind in ('telegram','ny_government'));
alter table public.sources drop constraint sources_url_check;
alter table public.sources add constraint sources_url_check check (
  (kind='ny_government' and url='https://www.ny.gov/counties') or
  (kind='telegram' and length(url)<=2048 and
   url ~ '^https://t\.me/([a-z][a-z0-9_]{3,31}|\+[A-Za-z0-9_-]+|joinchat/[A-Za-z0-9_-]+)$' and
   url not in ('https://t.me/share','https://t.me/proxy','https://t.me/socks','https://t.me/login','https://t.me/joinchat'))
);

create table public.government_providers (
  key text primary key,
  counties text[] not null,
  url text not null
);
alter table public.government_providers enable row level security;
create policy read_government_providers on public.government_providers for select to authenticated using (true);
revoke all on public.government_providers from public, anon, authenticated;
grant select on public.government_providers to authenticated;
grant all on public.government_providers to service_role;

create table public.government_imports (
  source_id uuid not null references public.sources(id) on delete cascade,
  provider_key text not null references public.government_providers(key),
  status text not null default 'queued' check (status in ('queued','running','completed','partial','needs_review','failed')),
  document_count integer not null default 0 check (document_count>=0),
  detail text,
  checked_at timestamptz,
  next_attempt_at timestamptz not null default now(),
  primary key(source_id,provider_key)
);
create index government_imports_due on public.government_imports(next_attempt_at);
alter table public.government_imports enable row level security;
create policy own_government_imports on public.government_imports for select to authenticated
  using (exists(select 1 from public.sources s where s.id=source_id));
revoke all on public.government_imports from public, anon, authenticated;
grant select on public.government_imports to authenticated;
grant all on public.government_imports to service_role;
-- Lets the update list distinguish record dates from publication timestamps.
grant select(media_type) on public.messages to authenticated;

create function public.add_ny_government_updates(target_map uuid) returns uuid
language plpgsql security definer set search_path = '' as $$
declare source uuid;
begin
  -- Serialize requests and keep the existing plan quota enforcement.
  perform 1 from public.maps where id=target_map and owner_id=auth.uid() for update;
  if not found then raise exception 'Map not found.' using errcode='42501'; end if;
  select id into source from public.sources where map_id=target_map and kind='ny_government';
  if source is null then
    insert into public.sources(map_id,title,url,kind)
    values(target_map,'New York government updates','https://www.ny.gov/counties','ny_government') returning id into source;
  end if;
  insert into public.government_imports(source_id,provider_key)
    select source,key from public.government_providers
    on conflict(source_id,provider_key) do update set status='queued', next_attempt_at=now(), detail=null
      where government_imports.status not in ('queued','running');
  return source;
end;
$$;
revoke all on function public.add_ny_government_updates(uuid) from public, anon;
grant execute on function public.add_ny_government_updates(uuid) to authenticated;

-- County inventory; connection health is reported by the worker, never assumed.
insert into public.government_providers(key,counties,url) values
('albany',array['Albany'],'https://www.albanycountyny.gov/'),
('allegany',array['Allegany'],'https://www.alleganyco.gov/meeting-minutes/'),
('broome',array['Broome'],'https://broomecountyny.gov/'),
('cattaraugus',array['Cattaraugus'],'https://www.cattco.gov/'),
('cayuga',array['Cayuga'],'https://www.cayugacounty.gov/'),
('chautauqua',array['Chautauqua'],'https://chautauquacountyny.gov/'),
('chemung',array['Chemung'],'https://www.chemungcountyny.gov/709/Agendas-Minutes'),
('chenango',array['Chenango'],'https://www.chenangocountyny.gov/'),
('clinton',array['Clinton'],'https://www.clintoncountyny.gov/'),
('columbia',array['Columbia'],'https://www.columbiacountyny.gov/165/Board-Minutes'),
('cortland',array['Cortland'],'https://www.cortlandcountyny.gov/390/Agendas-Minutes'),
('delaware',array['Delaware'],'https://www.co.delaware.ny.us/'),
('dutchess',array['Dutchess'],'https://www.dutchessny.gov/Departments/County-Legislature/County-Legislature.htm'),
('erie',array['Erie'],'https://www4.erie.gov/legislature/legislature/session-agendas-minutes'),
('essex',array['Essex'],'https://www.co.essex.ny.us/BdOfSupervisors/ListMinutes.aspx'),
('franklin',array['Franklin'],'https://www.franklincountyny.gov/'),
('fulton',array['Fulton'],'https://www.fultoncountyny.gov/'),
('genesee',array['Genesee'],'https://www.geneseeny.gov/'),
('greene',array['Greene'],'https://greenecountyny.iqm2.com/Citizens/Default.aspx'),
('hamilton',array['Hamilton'],'https://www.hamiltoncountyny.gov/government/board-supervisors/agenda-archives'),
('herkimer',array['Herkimer'],'https://www.herkimercountyny.gov/minutes/'),
('jefferson',array['Jefferson'],'https://www.jeffersoncountyny.gov/'),
('lewis',array['Lewis'],'https://lewiscountyny.gov/departments/board-of-legislators/bol-agendas-and-minutes/'),
('livingston',array['Livingston'],'https://www.livingstoncountyny.gov/agendacenter'),
('madison',array['Madison'],'https://www.madisoncounty.ny.gov/2696/Agendas-Minutes'),
('monroe',array['Monroe'],'https://www.monroecounty.gov/legislature-agendasandminutes'),
('montgomery',array['Montgomery'],'https://www.montgomerycountyny.gov/systems/proceedings/packetlist.asp'),
('nassau',array['Nassau'],'https://www.nassaucountyny.gov/AgendaCenter'),
('niagara',array['Niagara'],'https://www.niagaracounty.gov/government/legislature/agendas_legislative_meetings/index.php'),
('nyc',array['Bronx','Kings','New York','Queens','Richmond'],'https://legistar.council.nyc.gov/Calendar.aspx'),
('oneida',array['Oneida'],'https://oneidacountyny.gov/departments/board-of-legislators/agenda-minutes-communications-and-schedules/'),
('onondaga',array['Onondaga'],'https://onondaga.gov/legislature/legislative-session/session-agendas-notices/'),
('ontario',array['Ontario'],'https://www.ontariocountyny.gov/'),
('orange',array['Orange'],'https://www.orangecountyny.gov/'),
('orleans',array['Orleans'],'https://www.orleanscountyny.gov/government/county_legislature/agendas___resolutions.php'),
('oswego',array['Oswego'],'https://www.oswegocountyny.gov/government/county_legislature/meeting_agendas.php'),
('otsego',array['Otsego'],'https://www.otsegocountyny.gov/legislature/board_of_representatives_/documents.php'),
('putnam',array['Putnam'],'https://www.putnamcountyny.gov/'),
('rensselaer',array['Rensselaer'],'https://www.rensco.com/129/Agendas-Minutes'),
('rockland',array['Rockland'],'https://www.rocklandcountyny.gov/'),
('saratoga',array['Saratoga'],'https://www.saratogacountyny.gov/'),
('schenectady',array['Schenectady'],'https://www.schenectadycountyny.gov/'),
('schoharie',array['Schoharie'],'https://www.schohariecounty-ny.gov/departments/board_of_supervisors/current_minutes,_local_laws___resolutions.php'),
('schuyler',array['Schuyler'],'https://www.schuylercounty.us/254/Legislative-Agendas-Minutes'),
('seneca',array['Seneca'],'https://www.senecacountyny.gov/agendacenter'),
('st-lawrence',array['St. Lawrence'],'https://www.stlawco.gov/Departments/BoardOfLegislators/MeetingMinutes'),
('steuben',array['Steuben'],'https://www.steubencountyny.gov/agendacenter'),
('suffolk',array['Suffolk'],'https://www.scnylegislature.us/765/General-Meetings-Agendas-Minutes'),
('sullivan',array['Sullivan'],'https://www.sullivanny.gov/'),
('tioga',array['Tioga'],'https://www.tiogacountyny.gov/document-library?cat=Minutes & Agendas'),
('tompkins',array['Tompkins'],'https://tompkinscountyny.iqm2.com/Citizens/Default.aspx'),
('ulster',array['Ulster'],'https://legislature.ulstercountyny.gov/meetings/tag/legislative-sessions/list/'),
('warren',array['Warren'],'https://www.warrencountyny.gov/mma'),
('washington',array['Washington'],'https://www.washingtoncountyny.gov/'),
('wayne',array['Wayne'],'https://www.waynecountyny.gov/129/Agendas-Minutes'),
('westchester',array['Westchester'],'https://www.westchesterlegislatorsny.gov/'),
('wyoming',array['Wyoming'],'https://www.wyomingcountyny.gov/agendacenter'),
('yates',array['Yates'],'https://www.yatescountyny.gov/');
