"""Collect nationwide public project notices into the existing location queue."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import signal
import sys
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from government.collect import PROVIDERS, OfficialClient, collect, message_rows
from government.natural import PROVIDERS as NATURAL_PROVIDERS, collect as collect_natural

LOCK = 784192038


def import_natural(db, job):
    from psycopg.types.json import Jsonb
    provider = NATURAL_PROVIDERS[job['provider_key']]
    rows, issues = collect_natural(provider['key'])
    with db.transaction():
        for row in rows:
            old = db.execute("select id,text,raw_json,published_at,url from public.messages where source_id is null and channel_id=-2 and message_id=%s for update", (row['ident'],)).fetchone()
            if old and old['text'] == row['text'] and old['raw_json'] == row['raw'] and old['published_at'] == row['when'] and old['url'] == row['url']:
                continue
            message = db.execute("""insert into public.messages(source_id,channel_id,message_id,published_at,text,url,media_type,raw_json)
                values(null,-2,%s,%s,%s,%s,'public_update',%s)
                on conflict(channel_id,message_id) where source_id is null do update set
                text=excluded.text,published_at=excluded.published_at,url=excluded.url,raw_json=excluded.raw_json returning id""",
                (row['ident'],row['when'],row['text'],row['url'],Jsonb(row['raw']))).fetchone()['id']
            db.execute('delete from public.events where message_id=%s', (message,))
            for event in row['events']:
                db.execute("insert into public.events(message_id,title,latitude,longitude,occurred_at,location_assessment) values(%s,%s,%s,%s,%s,%s)",
                           (message,event['title'],event['latitude'],event['longitude'],row['when'],Jsonb(event['location_assessment'])))
            db.execute("""insert into public.location_jobs(message_id,status) values(%s,'completed')
                on conflict(message_id) do update set revision=public.location_jobs.revision+1,
                status='completed',attempts=0,error=null,updated_at=now()""", (message,))
        db.execute("""update public.public_notice_feeds set status=%s,document_count=%s,detail=%s,
            checked_at=now(),next_attempt_at=now()+(%s * interval '1 second') where provider_key=%s""",
            ('partial' if issues else 'completed',len(rows),' '.join(issues) or None,provider['interval_seconds'],provider['key']))
        db.execute('select private.sync_public_subscribers()')
    print(f"Public data {provider['key']}: {len(rows)} records; publisher coordinates, no model calls.", flush=True)


def process_one(db):
    job = db.execute("""update public.public_notice_feeds j set status='running',detail=null
        from (select provider_key from public.public_notice_feeds
              where status<>'running' and next_attempt_at<=now()
              order by next_attempt_at,provider_key limit 1) due
        where j.provider_key=due.provider_key returning j.*""").fetchone()
    if not job:
        return False
    provider = NATURAL_PROVIDERS.get(job['provider_key']) or PROVIDERS[job['provider_key']]
    try:
        if job['provider_key'] in NATURAL_PROVIDERS:
            import_natural(db, job)
            return True
        # Retrieve notices published within the last 30 days.
        today = datetime.now(ZoneInfo('America/New_York')).date()
        with closing(OfficialClient(provider)) as client:
            result = collect(provider, client, today - timedelta(days=30), today)
        from psycopg.types.json import Jsonb
        with db.transaction():
            # One canonical notice/chunk across every map and overlapping topic.
            rows = list(message_rows(None, provider, result.documents))
            for item in result.documents:
                ids = [row[2] for row in rows if row[5] == item['url']]
                db.execute("delete from public.messages where source_id is null and channel_id=-1 and url=%s and not(message_id=any(%s::bigint[]))",
                           (item['url'], ids))
            for source_id, channel, ident, day, text, url, raw in rows:
                db.execute("""insert into public.messages(source_id,channel_id,message_id,published_at,text,url,media_type,raw_json)
                    values(%s,%s,%s,%s,%s,%s,'public_update',%s)
                    on conflict(channel_id,message_id) where source_id is null do update set text=excluded.text,
                    raw_json=excluded.raw_json || jsonb_build_object('provider_keys',
                    (select jsonb_agg(distinct topic) from jsonb_array_elements(
                    coalesce(public.messages.raw_json->'provider_keys','[]'::jsonb) || (excluded.raw_json->'provider_keys')) topic)),
                    url=excluded.url,published_at=excluded.published_at""",
                           (source_id, channel, ident, day, text, url, Jsonb(raw)))
            db.execute("""update public.public_notice_feeds set status=%s,document_count=%s,detail=%s,
                checked_at=now(),next_attempt_at=now()+interval '1 day' where provider_key=%s""",
                       (result.status, len(result.documents), ' '.join(result.issues)[:2000] or None,
                        job['provider_key']))
            db.execute('select private.sync_public_subscribers()')
        print(f"Government {provider['key']}: {result.status}, {len(result.documents)} records.", flush=True)
    except Exception as error:
        with db.transaction():
            db.execute("""update public.public_notice_feeds set status='failed',detail=%s,
                checked_at=now(),next_attempt_at=now()+interval '1 hour' where provider_key=%s""",
                       (f'Collection failed ({type(error).__name__}); official source needs review.', job['provider_key']))
            db.execute('select private.sync_public_subscribers()')
        print(f"Government {provider['key']}: failed ({type(error).__name__}).", flush=True)
    return True


def run(args):
    import psycopg
    from psycopg.rows import dict_row
    database = os.environ['DATABASE_URL']
    if urlsplit(database).port == 6543:
        raise ValueError('Use a direct or session-pooler connection for advisory locks.')
    with psycopg.connect(database, autocommit=True, row_factory=dict_row) as db:
        while not db.execute('select pg_try_advisory_lock(%s) as acquired', (LOCK,)).fetchone()['acquired']:
            if args.once:
                return
            time.sleep(5)
        db.execute("update public.public_notice_feeds set status='queued' where status='running'")
        while True:
            worked = process_one(db)
            if args.once:
                return
            if not worked:
                time.sleep(5)


def audit(args):
    """Read-only live collection without credentials, storage, or model calls."""
    providers = [PROVIDERS[key] for key in args.audit] if args.audit else PROVIDERS.values()
    today = datetime.now(ZoneInfo('America/New_York')).date()
    for provider in providers:
        try:
            with closing(OfficialClient(provider)) as client:
                result = collect(provider, client, today - timedelta(days=30), today)
            print(json.dumps({'provider': provider['key'], 'topic': provider['title'],
                              'status': result.status, 'records': len(result.documents),
                              'issues': result.issues}), flush=True)
        except Exception as error:
            print(json.dumps({'provider': provider['key'], 'status': 'failed',
                              'error': str(error)[:200]}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--audit', nargs='*', choices=sorted(PROVIDERS), help='Read-only collection for selected topics (all if omitted)')
    args = parser.parse_args()
    def shutdown(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, shutdown)
    try:
        audit(args) if args.audit is not None else run(args)
    except KeyboardInterrupt:
        pass
