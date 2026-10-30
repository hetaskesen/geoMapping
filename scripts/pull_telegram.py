"""Retrieve KurdishFrontNews history from a fixed seven-day starting window."""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import getpass
import fcntl
from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3

DATA = Path(__file__).resolve().parents[1] / '.telegram-data'
SOURCE = 'KurdishFrontNews'


@contextmanager
def exclusive_run(path):
    # Keep this file: unlinking a lock file permits two different lock inodes.
    with open(path, 'a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('A Telegram pilot is already running.') from None
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def open_store(path):
    db = sqlite3.connect(path)
    db.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
    db.execute('''CREATE TABLE IF NOT EXISTS messages (
        channel_id INTEGER, message_id INTEGER, date TEXT, text TEXT,
        edit_date TEXT, url TEXT, media_type TEXT, raw_json TEXT,
        PRIMARY KEY (channel_id, message_id))''')
    return db


def get_cutoff(db, now):
    row = db.execute("SELECT value FROM settings WHERE key = 'since'").fetchone()
    if row:
        return datetime.fromisoformat(row[0])
    since = now - timedelta(days=7)
    with db:
        db.execute("INSERT INTO settings VALUES ('since', ?)", (since.isoformat(),))
    return since


async def scan(client, channel, db, since):
    count = 0
    async for message in client.iter_messages(channel, limit=None, wait_time=1):
        if message.date < since:
            break
        with db:
            db.execute('INSERT OR REPLACE INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (
                channel.id, message.id, message.date.isoformat(), message.message or '',
                message.edit_date.isoformat() if message.edit_date else None,
                f'https://t.me/{SOURCE}/{message.id}',
                type(message.media).__name__ if message.media else None,
                message.to_json(),
            ))
        count += 1
    with db:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('last_completed_scan', ?)",
                   (datetime.now(timezone.utc).isoformat(),))
    print(f'Scan complete: {count} messages available since {since.isoformat()}.', flush=True)


async def run(args):
    from telethon import TelegramClient, errors
    from telethon.tl.types import Channel

    api_id = os.environ.get('TELEGRAM_API_ID') or input('Telegram API ID: ').strip()
    api_hash = os.environ.get('TELEGRAM_API_HASH') or getpass.getpass('Telegram API hash: ')
    if not api_id.isdecimal() or int(api_id) <= 0 or not api_hash:
        raise ValueError('A positive API ID and an API hash are required.')
    os.umask(0o077)
    DATA.mkdir(mode=0o700, exist_ok=True)
    db = open_store(DATA / 'kurdish-front-news.sqlite3')
    client = TelegramClient(str(DATA / 'reader'), int(api_id), api_hash)
    try:
        await client.start()
        if await client.is_bot():
            raise ValueError('History retrieval requires a user account, not a bot.')
        channel = await client.get_entity(SOURCE)
        if not isinstance(channel, Channel) or not channel.broadcast:
            raise ValueError('Source did not resolve to a broadcast channel.')
        since = get_cutoff(db, datetime.now(timezone.utc))
        print(f'Source: {SOURCE}; fixed start: {since.isoformat()}', flush=True)
        while True:
            try:
                await scan(client, channel, db, since)
            except errors.FloodWaitError as error:
                print(f'Telegram requests a {error.seconds}s pause; retrying afterward.', flush=True)
                await asyncio.sleep(error.seconds)
                continue
            if not args.watch:
                break
            await asyncio.sleep(args.interval)
    finally:
        await client.disconnect()
        db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--watch', action='store_true', help='Repeat scans while running')
    parser.add_argument('--interval', type=int, default=300, help='Seconds between scans (minimum 60)')
    args = parser.parse_args()
    if args.interval < 60:
        parser.error('--interval must be at least 60 seconds')
    try:
        os.umask(0o077)
        DATA.mkdir(mode=0o700, exist_ok=True)
        with exclusive_run(DATA / 'reader.lock'):
            asyncio.run(run(args))
    except KeyboardInterrupt:
        print('Stopped. Saved messages will be reused on the next run.')
    except ImportError:
        parser.exit(1, 'Install scripts/telegram-requirements.txt first; see README.md.\n')


if __name__ == '__main__':
    main()
