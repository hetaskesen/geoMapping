"""Import history using each map owner's encrypted Telegram connection."""
import argparse
import asyncio
from datetime import timedelta
import os
from pathlib import Path
import sys

# Support both direct script execution and python -m scripts.telegram_worker.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.telegram_sessions import decrypt, telegram_client


async def collect(client, job):
    from telethon.tl.types import Channel
    from telethon.tl.functions.messages import CheckChatInviteRequest
    from telethon.tl.types import ChatInviteAlready
    path = job['url'].removeprefix('https://t.me/')
    if path.startswith(('+', 'joinchat/')):
        invite = path[1:] if path.startswith('+') else path.split('/', 1)[1]
        result = await client(CheckChatInviteRequest(invite))
        if not isinstance(result, ChatInviteAlready):
            raise ValueError('Join this channel in Telegram first, then try again.')
        channel = result.chat
    else:
        channel = await client.get_entity(path)
    if not isinstance(channel, Channel) or not channel.broadcast:
        raise ValueError('Use a Telegram broadcast channel, not a group.')
    if not await client.is_user_authorized() or await client.is_bot():
        raise ValueError('Reconnect your Telegram account.')
    since = job['created_at'] - timedelta(days=job['days'])
    messages = []
    async for message in client.iter_messages(channel, limit=None, wait_time=1):
        if message.date < since:
            break
        if message.date > job['created_at']:
            continue
        if len(messages) >= 20000:
            raise ValueError('This window exceeds 20,000 messages. Choose fewer days.')
        messages.append((job['source_id'], channel.id, message.id, message.date,
                         message.message or '', message.edit_date,
                         (f'https://t.me/{channel.username}/{message.id}' if channel.username else f'https://t.me/c/{channel.id}/{message.id}'),
                         type(message.media).__name__ if message.media else None,
                         message.to_json()))
    return messages


def schedule_refreshes(db, interval):
    # The worker advisory lock serializes scheduling; the partial unique index
    # also protects against a concurrently submitted import.
    db.execute("""insert into public.telegram_imports(source_id, days, connection_id)
        select j.source_id, j.days, j.connection_id
        from public.telegram_imports j
        join public.sources s on s.id=j.source_id
        join public.maps m on m.id=s.map_id
        join public.profiles p on p.id=m.owner_id
        join private.telegram_connections c on c.owner_id=m.owner_id and c.id=j.connection_id
        where j.status='completed'
          and j.finished_at <= now() - (%s * interval '1 second')
          and (p.testing_premium_granted_at is null or exists (
              select 1 from public.user_events e
              where e.user_id=m.owner_id
                and e.occurred_at >= now() - interval '72 hours'
                and (e.event_name='signed_in'
                     or (e.event_name='map_viewed' and e.properties->>'view'='owned'))
          ))
          and not exists (select 1 from public.telegram_imports newer
              where newer.source_id=j.source_id
                and (newer.created_at > j.created_at or newer.status in ('queued','running')))
        on conflict (source_id) where status in ('queued','running') do nothing""", (interval,))


MAX_RETRIES = 5


async def acquire_worker_lock(db, once=False):
    """Keep a replacement worker alive while the previous instance shuts down."""
    waiting = False
    while True:
        if db.execute('select pg_try_advisory_lock(784192036)').fetchone()['pg_try_advisory_lock']:
            print('Telegram worker lock acquired; processing imports.', flush=True)
            return True
        if once:
            print('Another Telegram worker holds the lock; skipping this run.', flush=True)
            return False
        if not waiting:
            print('Another Telegram worker holds the lock; waiting and retrying every 5 seconds. '
                  'If this persists, check for another worker and use a direct or session-pooler DATABASE_URL.',
                  flush=True)
            waiting = True
        await asyncio.sleep(5)


def retry_delay(error, retry_count):
    """Return a durable retry delay only for known temporary failures."""
    from telethon import errors
    if retry_count >= MAX_RETRIES:
        return None
    delay = min(60 * 2 ** retry_count, 3600)
    if isinstance(error, errors.FloodWaitError):
        return max(delay, error.seconds)
    if isinstance(error, (OSError, asyncio.TimeoutError, errors.ServerError)):
        return delay
    return None


async def run(args):
    import psycopg
    from psycopg.rows import dict_row
    from telethon import errors
    interval = getattr(args, "refresh_interval", 300)
    if interval < 60:
        raise ValueError("Refresh interval must be at least 60 seconds.")
    with psycopg.connect(os.environ['DATABASE_URL'], autocommit=True, row_factory=dict_row) as db:
        # One worker per database/session. Lock releases automatically on a crash.
        if not await acquire_worker_lock(db, once=args.once):
            return
        db.execute("update public.telegram_imports set status='queued' where status='running'")
        while True:
            schedule_refreshes(db, interval)
            db.execute("update private.telegram_logins set challenge_ciphertext=null where expires_at < now() and challenge_ciphertext is not null")
            job = db.execute('''select j.*, s.url, m.owner_id from public.telegram_imports j
                join public.sources s on s.id=j.source_id join public.maps m on m.id=s.map_id
                where j.status='queued' and j.next_attempt_at <= now()
                order by j.next_attempt_at, j.created_at limit 1''').fetchone()
            if not job:
                if args.once:
                    break
                await asyncio.sleep(5)
                continue
            db.execute("update public.telegram_imports set status='running', error=null where id=%s", (job['id'],))
            client = None
            try:
                connection = db.execute('select * from private.telegram_connections where owner_id=%s and id=%s',
                                        (job['owner_id'], job['connection_id'])).fetchone()
                if not connection:
                    raise ValueError('Connect your Telegram account and add this source again.')
                session = decrypt(job['owner_id'], connection['session_ciphertext'])['session']
                client = telegram_client(session)
                await asyncio.wait_for(client.connect(), timeout=30)
                messages = await asyncio.wait_for(collect(client, job), timeout=600)
                with db.transaction():
                    # Do not resurrect a source deleted while Telegram was being read.
                    exists = db.execute('select id from public.sources where id=%s for update', (job['source_id'],)).fetchone()
                    current = db.execute('select id from private.telegram_connections where owner_id=%s and id=%s for share',
                                         (job['owner_id'], job['connection_id'])).fetchone()
                    active = db.execute("select id from public.telegram_imports where id=%s and status='running' for update", (job['id'],)).fetchone()
                    if exists and current and active:
                        with db.cursor() as cursor:
                            cursor.executemany('''insert into public.messages
                                (source_id,channel_id,message_id,published_at,text,edited_at,url,media_type,raw_json)
                                values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                                on conflict(source_id,channel_id,message_id) do update set
                                text=excluded.text, edited_at=excluded.edited_at, raw_json=excluded.raw_json,
                                url=excluded.url, media_type=excluded.media_type''', messages)
                        db.execute("update public.sources set status='imported',last_imported_at=now() where id=%s", (job['source_id'],))
                        db.execute("update public.telegram_imports set status='completed', message_count=%s, finished_at=now() where id=%s", (len(messages), job['id']))
            except Exception as error:
                if isinstance(error, errors.FloodWaitError):
                    reason = f'Telegram rate limit. Try again after {error.seconds} seconds.'
                elif isinstance(error, ValueError):
                    reason = str(error)
                elif isinstance(error, asyncio.TimeoutError):
                    reason = 'Import timed out. Try a smaller number of days.'
                else:
                    reason = 'Import failed. Check channel access and worker configuration.'
                delay = retry_delay(error, job['retry_count'])
                with db.transaction():
                    # Preserve a concurrent disconnect/cancellation. A delayed
                    # retry keeps the same job and original history window.
                    if delay is not None:
                        db.execute("""update public.telegram_imports set status='queued',
                            error=%s, retry_count=retry_count+1,
                            next_attempt_at=now() + (%s * interval '1 second'), finished_at=null
                            where id=%s and status='running'""", (reason, delay, job['id']))
                    else:
                        failed = db.execute("""update public.telegram_imports set status='failed',
                            error=%s,finished_at=now() where id=%s and status='running'
                            returning source_id""", (reason, job['id'])).fetchone()
                        if failed:
                            db.execute("update public.sources set status='failed' where id=%s", (job['source_id'],))
                suffix = f" Retrying in {delay}s." if delay is not None else " No automatic retries remaining or error requires attention."
                print(f"Import {job['id']}: {reason}{suffix}", flush=True)
            finally:
                if client:
                    try:
                        await asyncio.wait_for(client.disconnect(), timeout=30)
                    except Exception:
                        print("Telegram disconnect failed; continuing worker.", flush=True)
            if args.once:
                break


async def run_configured_worker(args):
    location_settings = ('OPENAI_API_KEY', 'OPENAI_MODEL', 'GEONAMES_DATABASE')
    if not args.imports_only:
        missing = ', '.join(key for key in location_settings if not os.environ.get(key))
        if missing:
            print(f'Location extraction disabled; missing settings: {missing}. Telegram and public update imports will continue.', flush=True)
        from scripts.combined_worker import run_combined
        await run_combined(args)
    else:
        await run(args)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true', help='Process at most one request')
    parser.add_argument('--refresh-interval', type=int, default=300, help='Seconds between completed imports and refresh (minimum 60)')
    parser.add_argument('--imports-only', action='store_true', help='Run only Telegram retrieval, without location extraction')
    args = parser.parse_args()
    if args.refresh_interval < 60:
        parser.error('Refresh interval must be at least 60 seconds.')
    os.umask(0o077)
    asyncio.run(run_configured_worker(args))
