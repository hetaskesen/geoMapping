"""Extract locations for queued Supabase messages."""
import argparse
from contextlib import closing
from datetime import datetime
import os
import signal
from pathlib import Path
import sqlite3
import sys
import time
from urllib.parse import urlparse
from urllib.error import URLError
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from location_poc.gazetteer import GeoNamesGeocoder, build_database
from location_poc.llm import ExtractionAPIError, OpenAIExtractor, validate_extraction
from location_poc.production import prepare_events, telegram_rows

LOCK = 784192037
MAX_ATTEMPTS = 5


class ConfigurationRejected(RuntimeError):
    pass


def requeue_source(db, source_id):
    return db.execute("""update public.location_jobs j set status='queued', attempts=0,
        revision=revision+1, next_attempt_at=now(), error=null, updated_at=now()
        where j.message_id in (select coalesce(m.shared_message_id,m.id) from public.messages m where m.source_id=%s)
        and not exists(select 1 from public.messages c where c.id=j.message_id and c.raw_json @> '{"structured_public":true}'::jsonb)
        and j.status in ('completed','failed')""", (source_id,)).rowcount


def retry_failed_telegram(db, source_id, start, end):
    return db.execute("""update public.location_jobs j set status='queued', attempts=0,
        revision=j.revision+1, next_attempt_at=now(), error=null, updated_at=now()
        from public.messages m join public.sources s on s.id=m.source_id
        where j.message_id=m.id and j.status='failed' and s.kind='telegram'
        and s.id=%s and m.shared_message_id is null
        and not coalesce(m.raw_json @> '{"structured_public":true}'::jsonb,false)
        and m.published_at >= %s and m.published_at < %s""", (source_id, start, end)).rowcount


def timestamp_with_offset(value):
    try:
        timestamp = datetime.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError('Use an ISO 8601 timestamp with a UTC offset.') from error
    if timestamp.utcoffset() is None:
        raise argparse.ArgumentTypeError('Include a UTC offset in the timestamp.')
    return timestamp


def complete_job(db, job, rows):
    from psycopg.types.json import Jsonb
    with db.transaction():
        # Match message -> job lock order used by the edit trigger.
        current = db.execute('select text from public.messages where id=%s for update',
                             (job['message_id'],)).fetchone()
        active = db.execute("select revision,status from public.location_jobs where message_id=%s for update",
                            (job['message_id'],)).fetchone()
        if not current or not active or current['text'] != job['text'] or active['revision'] != job['revision'] or active['status'] != 'running':
            return False
        db.execute('delete from public.events where message_id=%s', (job['message_id'],))
        for row in rows:
            db.execute('''insert into public.events(message_id,title,latitude,longitude,location_assessment,occurred_at)
                values (%s,%s,%s,%s,%s,%s)''', (job['message_id'], row['title'], row['latitude'],
                                          row['longitude'], Jsonb(row['location_assessment']), row.get('occurred_at')))
        db.execute("""update public.location_jobs set status='completed',error=null,updated_at=now()
            where message_id=%s""", (job['message_id'],))
    return True


def process_one(db, model, geocode):
    # The session advisory lock serializes claim/recovery across worker instances.
    job = db.execute("""update public.location_jobs j set status='running',attempts=attempts+1,updated_at=now()
        from (select q.message_id from public.location_jobs q join public.messages original on original.id=q.message_id
              where q.status='queued' and original.shared_message_id is null
              and not coalesce(original.raw_json @> '{"structured_public":true}'::jsonb,false)
              and q.next_attempt_at<=now() order by q.next_attempt_at,q.message_id limit 1) due,
             public.messages m
        where j.message_id=due.message_id and m.id=j.message_id and j.status='queued'
        returning j.*,m.text,m.published_at,m.url,m.media_type""").fetchone()
    if not job:
        return False
    try:
        text = job['text']
        if job['media_type'] != 'public_update':
            rows = telegram_rows(model(text), model.model)
            if complete_job(db, job, rows):
                status = rows[0]['location_assessment']['resolution_status'] if rows else 'no_location'
                print(f"Location job {job['message_id']}: {status}.", flush=True)
            else:
                print(f"Location job {job['message_id']}: superseded by edit/deletion.", flush=True)
            return True
        if len(text) > 20000:
            raise ValueError('Message exceeds extraction size limit')
        # Send the whole post so the model can separate events using context.
        extraction = {'events': []}
        if text.strip():
            extraction = validate_extraction(
                model(text, published_at=job['published_at'].isoformat(), date_basis='publication_date'), text
            )

        events = extraction['events']
        place_count = sum(len(event['places']) for event in events)
        if len(events) > 30 or place_count > 100:
            raise ValueError('Extraction exceeds event limit')

        # Look up event sites and keep unresolved sites for review.
        rows = prepare_events(
            job, extraction, geocode, model,
            include_planned=True, public_updates=True,
        )
        for row in rows:
            row['location_assessment']['date_basis'] = 'publication_date'
            row['location_assessment']['extraction_method'] = 'source_indexed_v1'
        saved = complete_job(db, job, rows)
        if saved:
            mapped = sum(row['latitude'] is not None and row['longitude'] is not None for row in rows)
            reasons = {}
            for row in rows:
                status = row['location_assessment']['resolution_status']
                reasons[status] = reasons.get(status, 0) + 1
            detail = ', '.join(f'{key}={value}' for key, value in sorted(reasons.items()))
            excluded = {}
            for event in events:
                timing = event['time_status']
                if event['assertion'] == 'denied':
                    category = 'denied'
                elif timing == 'historical':
                    category = timing
                elif not any(place['role'] == 'event_site' for place in event['places']):
                    category = 'no_event_site'
                else:
                    continue
                excluded[category] = excluded.get(category, 0) + 1
            if excluded:
                detail += ' Excluded: ' + ', '.join(f'{key}={value}' for key, value in sorted(excluded.items()))
            print(f"Location job {job['message_id']}: saved {len(rows)} event locations; "
                  f"{mapped} mapped, {len(rows) - mapped} unresolved; "
                  f"{len(events)} extracted events. {detail}", flush=True)
        else:
            print(f"Location job {job['message_id']}: superseded by edit/deletion.", flush=True)
    except (ValueError, OSError, URLError) as error:
        temporary = isinstance(error, (OSError, URLError)) or (
            isinstance(error, ExtractionAPIError) and (error.status == 429 or error.status >= 500))
        # Fresh model output can recover from invalid structured responses.
        regenerable = isinstance(error, ValueError) and not isinstance(error, ExtractionAPIError)
        retry = (temporary or regenerable) and job['attempts'] < MAX_ATTEMPTS
        delay = max(60 * 2 ** (job['attempts'] - 1), getattr(error, 'retry_after', 0))
        reason = ('Temporary extraction service failure; retry scheduled.' if retry else
                  'Location extraction failed; check worker configuration or source evidence.')
        if isinstance(error, ValueError):
            reason = f'{type(error).__name__}: {str(error)[:180]}' + (' Retry scheduled.' if retry else '')
        db.execute("""update public.location_jobs set status=%s,error=%s,
            next_attempt_at=now()+(%s * interval '1 second'),updated_at=now()
            where message_id=%s and revision=%s and status='running'""",
                   ('queued' if retry else 'failed', reason, delay, job['message_id'], job['revision']))
        # Validation errors contain our diagnostic messages, not API request bodies.
        detail = f': {error}' if isinstance(error, ValueError) else ''
        print(f"Location job {job['message_id']}: {reason} ({type(error).__name__}{detail})", flush=True)
        if isinstance(error, ExtractionAPIError) and error.status in (400, 401, 403, 404):
            # Stop instead of failing the entire backlog with a broken key/model.
            raise ConfigurationRejected('Extraction API configuration rejected; correct the key/model before restarting.') from None
    return True


def run(args):
    import psycopg
    from psycopg.rows import dict_row
    database = os.environ['DATABASE_URL']
    if urlparse(database).port == 6543:
        raise ValueError('Use a direct PostgreSQL or session-pooler connection, not transaction pooling.')
    if getattr(args, 'retry_failed_source', None):
        # Only transition failed rows. The active worker can claim them as usual.
        with psycopg.connect(database) as db:
            count = retry_failed_telegram(db, args.retry_failed_source, args.from_time, args.until)
        print(f'Requeued {count} failed Telegram location jobs for source {args.retry_failed_source}.', flush=True)
        return
    model = OpenAIExtractor(os.environ['OPENAI_MODEL'])
    if getattr(args, 'bootstrap_gazetteer', False) and not Path(args.gazetteer).is_file():
        print('Preparing worldwide geographic database; Telegram imports can continue during setup.', flush=True)
        build_database(args.gazetteer)
    with closing(GeoNamesGeocoder(args.gazetteer)) as geocode:
        if not args.allow_test_gazetteer:
            try:
                coverage = geocode.db.execute("select value from metadata where key='coverage'").fetchone()
            except sqlite3.Error:
                coverage = None
            if not coverage or coverage['value'] != 'global':
                raise ValueError('Production requires a completed global gazetteer. Use --allow-test-gazetteer only for local tests.')
        with psycopg.connect(database, autocommit=True, row_factory=dict_row) as db:
            announced = False
            while not db.execute('select pg_try_advisory_lock(%s) as acquired', (LOCK,)).fetchone()['acquired']:
                if args.once or args.limit:
                    print('Another location worker holds the lock; skipping.', flush=True)
                    return
                if not announced:
                    print('Waiting for the previous location worker to release its lock.', flush=True)
                    announced = True
                time.sleep(5)
            db.execute("update public.location_jobs set status='queued' where status='running'")
            if getattr(args, 'reprocess_source', None):
                count = requeue_source(db, args.reprocess_source)
                print(f'Requeued {count} location jobs for source {args.reprocess_source}.', flush=True)
            print('Location worker ready; geographic attribution: GeoNames CC BY 4.0.', flush=True)
            processed = 0
            while True:
                try:
                    worked = process_one(db, model, geocode)
                except ConfigurationRejected:
                    if args.once or args.limit:
                        raise
                    # Keep a supervisor from restarting into the next queued job
                    # and failing the entire backlog with the same broken key.
                    print('Extraction API configuration rejected. Processing paused; correct the key/model and restart this worker.', flush=True)
                    while True:
                        time.sleep(30)
                if worked:
                    processed += 1
                    if args.once or (args.limit and processed >= args.limit):
                        return
                elif args.once or args.limit:
                    return
                else:
                    time.sleep(5)


if __name__ == '__main__':
    # The combined supervisor uses SIGTERM. Unwind database/import contexts so
    # interrupted first-time downloads don't leave large staged files on disk.
    def shutdown(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, shutdown)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gazetteer', default=os.environ.get('GEONAMES_DATABASE', '.telegram-data/geonames-worldwide.sqlite3'))
    parser.add_argument('--allow-test-gazetteer', action='store_true')
    parser.add_argument('--bootstrap-gazetteer', action='store_true', help='Download worldwide data if the database is missing')
    parser.add_argument('--once', action='store_true', help='Process at most one due message')
    parser.add_argument('--limit', type=int, help='Process at most this many due messages and exit')
    parser.add_argument('--reprocess-source', type=UUID,
                        help='Requeue completed/failed jobs for one source UUID (makes new extraction requests)')
    parser.add_argument('--retry-failed-source', type=UUID,
                        help='Queue only failed Telegram jobs for a source and exit')
    parser.add_argument('--from', dest='from_time', type=timestamp_with_offset,
                        help='Inclusive publication timestamp for --retry-failed-source')
    parser.add_argument('--until', type=timestamp_with_offset,
                        help='Exclusive publication timestamp for --retry-failed-source')
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be positive')
    if args.retry_failed_source:
        if not args.from_time or not args.until or args.from_time >= args.until:
            parser.error('--retry-failed-source requires --from and a later --until')
        if args.reprocess_source or args.once or args.limit or args.bootstrap_gazetteer:
            parser.error('--retry-failed-source only queues jobs and cannot be combined with processing options')
    elif args.from_time or args.until:
        parser.error('--from and --until require --retry-failed-source')
    os.umask(0o077)
    try:
        run(args)
    except KeyboardInterrupt:
        pass
