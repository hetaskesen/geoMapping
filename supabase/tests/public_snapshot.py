"""Replay a read-only public-notice snapshot in the disposable migration database.

Only official public content is copied. Accounts/map names are synthetic; no
hosted credentials, Telegram sessions, or private messages enter the fixture.
"""
import json
from uuid import uuid4


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def records(rows):
    return literal(json.dumps(rows)) + '::jsonb'


def seed_snapshot(sql, snapshot):
    for map_id in {row['map_id'] for row in snapshot['sources']}:
        owner = str(uuid4())
        sql(f"insert into auth.users(id) values({literal(owner)}); "
            f"insert into public.maps(id,owner_id,name) values({literal(map_id)},{literal(owner)},'Public snapshot test');")
    source_columns = 'id,map_id,title,url,status,last_imported_at,created_at,kind'
    sql(f"insert into public.sources({source_columns}) select {source_columns} "
        f"from jsonb_populate_recordset(null::public.sources,{records(snapshot['sources'])});")
    columns = 'id,source_id,channel_id,message_id,published_at,text,edited_at,url,media_type,raw_json'
    sql(f"insert into public.messages({columns}) overriding system value select {columns} "
        f"from jsonb_populate_recordset(null::public.messages,{records(snapshot['messages'])}); "
        "select setval(pg_get_serial_sequence('public.messages','id'),greatest((select max(id) from public.messages),1));")
    for table, columns in [
        ('events', 'message_id,title,latitude,longitude,occurred_at,location_assessment'),
        ('location_jobs', 'message_id,revision,status,attempts,next_attempt_at,error,updated_at'),
        ('government_imports', 'source_id,provider_key,status,document_count,detail,checked_at,next_attempt_at'),
    ]:
        suffix = ''
        if table == 'location_jobs':
            suffix = ' on conflict(message_id) do update set ' + ','.join(f'{col}=excluded.{col}' for col in columns.split(',')[1:])
        sql(f"insert into public.{table}({columns}) select {columns} from jsonb_populate_recordset(null::public.{table},{records(snapshot[table])}){suffix};")


def verify_snapshot(sql, snapshot):
    ids = ','.join(str(int(row['id'])) for row in snapshot['messages']) or 'null'
    expected_completed = sum(row['status'] == 'completed' for row in snapshot['location_jobs'])
    expected_events = len(snapshot['events'])
    sql(f"""do $$ begin
      if (select count(*) from public.messages m join public.location_jobs j on j.message_id=m.shared_message_id
          where m.id in ({ids}) and j.status='completed') <> {expected_completed} then
        raise exception 'Snapshot completed results were not preserved'; end if;
      if (select count(*) from public.events e join public.messages m on m.id=e.message_id
          where m.id in ({ids})) <> {expected_events} then
        raise exception 'Snapshot extracted event count changed'; end if;
      if exists(select 1 from public.messages m join public.messages c on c.id=m.shared_message_id
          where m.id in ({ids}) and m.text is distinct from c.text) then
        raise exception 'Snapshot canonical text differs'; end if;
      if exists(
        (select message_id,title,latitude,longitude,occurred_at,location_assessment
          from public.events where message_id in ({ids})
         except all select message_id,title,latitude,longitude,occurred_at,location_assessment
          from jsonb_populate_recordset(null::public.events,{records(snapshot['events'])}))
        union all
        (select message_id,title,latitude,longitude,occurred_at,location_assessment
          from jsonb_populate_recordset(null::public.events,{records(snapshot['events'])})
         except all select message_id,title,latitude,longitude,occurred_at,location_assessment
          from public.events where message_id in ({ids}))
      ) then raise exception 'Snapshot location results changed'; end if;
    end $$;""")
    print(f'Hosted public snapshot replay: {len(snapshot["messages"])} chunks, {expected_completed} completed jobs, {expected_events} event records preserved')
    # Keep the rest of the suite isolated from this real-data fixture.
    for map_id in {row['map_id'] for row in snapshot['sources']}:
        sql(f"delete from auth.users where id=(select owner_id from public.maps where id={literal(map_id)});")
    sql('delete from public.messages where source_id is null;')
