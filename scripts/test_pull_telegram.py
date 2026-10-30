"""Offline regression tests for durable Telegram pilot scans."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from scripts.pull_telegram import exclusive_run, get_cutoff, open_store, scan


class ScanTests(unittest.IsolatedAsyncioTestCase):
    async def test_restart_reuses_cutoff_and_upserts_edits_and_new_posts(self):
        now = datetime.now(timezone.utc)
        channel = SimpleNamespace(id=123)
        def post(number, text):
            return SimpleNamespace(id=number, date=now, message=text,
                                   edit_date=now, media=None, to_json=lambda: '{}')
        class Client:
            def __init__(self, posts, interrupt=False):
                self.posts, self.interrupt = posts, interrupt
            async def iter_messages(self, *args, **kwargs):
                for item in self.posts:
                    yield item
                if self.interrupt:
                    raise OSError('interrupted')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'messages.sqlite3'
            db = open_store(path)
            since = get_cutoff(db, now)
            with self.assertRaises(OSError):
                await scan(Client([post(1, 'original')], True), channel, db, since)
            self.assertIsNone(db.execute("select value from settings where key='last_completed_scan'").fetchone())
            db.close()
            db = open_store(path)
            self.assertEqual(get_cutoff(db, now + timedelta(days=1)), since)
            self.assertEqual(db.execute('select count(*) from messages').fetchone()[0], 1)
            await scan(Client([post(2, 'new'), post(1, 'edited')]), channel, db, since)
            await scan(Client([post(2, 'new'), post(1, 'edited')]), channel, db, since)
            self.assertEqual(db.execute('select message_id,text from messages order by message_id').fetchall(), [(1, 'edited'), (2, 'new')])
            self.assertIsNotNone(db.execute("select value from settings where key='last_completed_scan'").fetchone())
            db.close()

    async def test_overlapping_runs_rejected_and_lock_released(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'reader.lock'
            with exclusive_run(path):
                with self.assertRaisesRegex(RuntimeError, 'already running'):
                    with exclusive_run(path):
                        self.fail('Second run acquired lock')
            with exclusive_run(path):
                pass
