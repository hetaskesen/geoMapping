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


async def run(args):
    import psycopg
    from psycopg.rows import dict_row
    from telethon import errors
    with psycopg.connect(os.environ['DATABASE_URL'], autocommit=True, row_factory=dict_row) as db:
        # One worker per database/session. Lock releases automatically on a crash.
        if not db.execute('select pg_try_advisory_lock(784192036)').fetchone()['pg_try_advisory_lock']:
            raise RuntimeError('A Telegram worker is already running.')
        db.execute("update public.telegram_imports set status='queued' where status='running'")
        while True:
            db.execute("update private.telegram_logins set challenge_ciphertext=null where expires_at < now() and challenge_ciphertext is not null")
            job = db.execute('''select j.*, s.url, m.owner_id from public.telegram_imports j
                join public.sources s on s.id=j.source_id join public.maps m on m.id=s.map_id
                where j.status='queued' order by j.created_at limit 1''').fetchone()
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
                    if exists and current:
                        with db.cursor() as cursor:
                            cursor.executemany('''insert into public.messages
                                (source_id,channel_id,message_id,published_at,text,edited_at,url,media_type,raw_json)
                                values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                                on conflict(source_id,channel_id,message_id) do update set
                                text=excluded.text, edited_at=excluded.edited_at, raw_json=excluded.raw_json''', messages)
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
                with db.transaction():
                    db.execute("update public.telegram_imports set status='failed',error=%s,finished_at=now() where id=%s", (reason, job['id']))
                    db.execute("update public.sources set status='failed' where id=%s", (job['source_id'],))
                print(f"Import {job['id']}: {reason}", flush=True)
            finally:
                if client:
                    await client.disconnect()
            if args.once:
                break


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true', help='Process at most one request')
    os.umask(0o077)
    asyncio.run(run(parser.parse_args()))
