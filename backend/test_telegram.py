"""Telegram account tests. Network calls are mocked; never log in a real user.

Unit tests: .venv/bin/python -m unittest backend.test_telegram
Database/API integration: DATABASE_URL=... .venv/bin/python -m unittest backend.test_telegram
The database must be a migrated disposable test database.
"""
import asyncio
from datetime import datetime, timedelta, timezone
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch, AsyncMock, Mock
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from fastapi.testclient import TestClient
import psycopg
from telethon import errors
from telethon.tl.types import Channel, ChatInviteAlready

from backend import telegram_api as api
from backend.telegram_sessions import encrypt, decrypt
from scripts.telegram_worker import collect, run, schedule_refreshes, retry_delay

OWNER = UUID('88888888-8888-4888-8888-888888888888')
OTHER = UUID('99999999-9999-4999-8999-999999999999')


class EncryptionTests(unittest.TestCase):
    def test_sessions_are_encrypted_authenticated_and_bound_to_owner(self):
        with patch.dict(os.environ, {'TELEGRAM_SESSION_KEY': Fernet.generate_key().decode()}):
            ciphertext = encrypt(OWNER, {'session': 'secret-session'})
            self.assertNotIn('secret-session', ciphertext)
            self.assertEqual(decrypt(OWNER, ciphertext), {'session': 'secret-session'})
            with self.assertRaises(ValueError):
                decrypt(OTHER, ciphertext)
            with self.assertRaises(InvalidToken):
                decrypt(OWNER, ciphertext[:-4] + 'xxxx')


class RetryTests(unittest.TestCase):
    def test_backoff_limits_and_permanent_errors(self):
        self.assertEqual([retry_delay(OSError('offline'), n) for n in range(6)],
                         [60, 120, 240, 480, 960, None])
        self.assertEqual(retry_delay(asyncio.TimeoutError(), 0), 60)
        self.assertEqual(retry_delay(errors.ServerError(None, 'temporary'), 0), 60)
        self.assertEqual(retry_delay(errors.FloodWaitError(None, capture=7200), 0), 7200)
        self.assertIsNone(retry_delay(ValueError('Reconnect'), 0))
        self.assertIsNone(retry_delay(RuntimeError('configuration'), 0))


class WorkerLockTests(unittest.IsolatedAsyncioTestCase):
    async def test_replacement_does_not_touch_jobs_until_lock_is_acquired(self):
        db = Mock()
        db.execute.return_value.fetchone.side_effect = [
            {'pg_try_advisory_lock': False},
            {'pg_try_advisory_lock': False},
            {'pg_try_advisory_lock': True},
            None,  # No queued job after acquiring the lock.
        ]
        async def waiting(seconds):
            self.assertEqual(seconds, 5)
            self.assertTrue(all('pg_try_advisory_lock' in call.args[0]
                                for call in db.execute.call_args_list))
        with patch.dict(os.environ, {'DATABASE_URL': 'postgresql://test'}), \
                patch('psycopg.connect') as connect, \
                patch('scripts.telegram_worker.asyncio.sleep', side_effect=waiting) as sleep, \
                patch('builtins.print'):
            connect.return_value.__enter__.return_value = db
            # Exit after takeover, scheduling, and the first empty queue poll.
            async def stop_after_poll(seconds):
                if sleep.await_count <= 2:
                    await waiting(seconds)
                else:
                    raise asyncio.CancelledError
            sleep.side_effect = stop_after_poll
            with self.assertRaises(asyncio.CancelledError):
                await run(SimpleNamespace(once=False, refresh_interval=300))
        statements = [call.args[0] for call in db.execute.call_args_list]
        self.assertTrue(all('pg_try_advisory_lock' in sql for sql in statements[:3]))
        self.assertIn("status='queued' where status='running'", statements[3])

    async def test_once_skips_all_job_mutations_when_lock_is_busy(self):
        db = Mock()
        db.execute.return_value.fetchone.return_value = {'pg_try_advisory_lock': False}
        with patch.dict(os.environ, {'DATABASE_URL': 'postgresql://test'}), \
                patch('psycopg.connect') as connect, \
                patch('scripts.telegram_worker.asyncio.sleep', new_callable=AsyncMock) as sleep, \
                patch('builtins.print'):
            connect.return_value.__enter__.return_value = db
            await run(SimpleNamespace(once=True, refresh_interval=300))
        db.execute.assert_called_once()
        self.assertIn('pg_try_advisory_lock', db.execute.call_args.args[0])
        sleep.assert_not_awaited()


class AuthenticationTests(unittest.IsolatedAsyncioTestCase):
    async def test_identity_comes_from_supabase_and_invalid_tokens_are_rejected(self):
        headers = api.HTTPAuthorizationCredentials(scheme='Bearer', credentials='test-token')
        remote = AsyncMock()
        remote.get.return_value = Mock(status_code=200, json=lambda: {'id': str(OWNER)})
        context = AsyncMock()
        context.__aenter__.return_value = remote
        with patch.dict(os.environ, {'SUPABASE_URL': 'https://project.example', 'SUPABASE_PUBLISHABLE_KEY': 'public-key'}), patch.object(api.httpx, 'AsyncClient', return_value=context):
            self.assertEqual(await api.owner(headers), OWNER)
            remote.get.assert_awaited_once_with('https://project.example/auth/v1/user', headers={'apikey': 'public-key', 'Authorization': 'Bearer test-token'})
            remote.get.return_value = Mock(status_code=401)
            with self.assertRaises(api.HTTPException) as rejected:
                await api.owner(headers)
            self.assertEqual(rejected.exception.status_code, 401)


class FakeTelegram:
    def __init__(self, session='', two_factor=False):
        self.session = SimpleNamespace(save=lambda: session or 'new-session')
        self.two_factor = two_factor
        self.connect = AsyncMock()
        self.disconnect = AsyncMock()
        self.send_code_request = AsyncMock(return_value=SimpleNamespace(phone_code_hash='code-hash'))
        self.log_out = AsyncMock(return_value=True)

    async def sign_in(self, **kwargs):
        if 'password' in kwargs:
            if kwargs['password'] != 'correct-password':
                raise errors.PasswordHashInvalidError(None)
        elif kwargs.get('code') != '12345':
            raise errors.PhoneCodeInvalidError(None)
        elif self.two_factor:
            raise errors.SessionPasswordNeededError(None)
        return SimpleNamespace(bot=False)


class HistoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_access_requires_membership_and_uses_fixed_window(self):
        end = datetime.now(timezone.utc)
        channel = Channel(id=1234, title='Private', photo=None, date=end, broadcast=True)
        def message(number, date):
            return SimpleNamespace(id=number, date=date, message=f'post {number}', edit_date=None,
                                   media=None, to_json=lambda: '{}')
        class Client:
            async def __call__(self, request):
                return ChatInviteAlready(channel)
            async def is_user_authorized(self): return True
            async def is_bot(self): return False
            async def iter_messages(self, *args, **kwargs):
                for item in [message(4,end+timedelta(seconds=1)), message(3,end),
                             message(2,end-timedelta(days=7)), message(1,end-timedelta(days=8))]:
                    yield item
        job = {'url': 'https://t.me/+invite', 'created_at': end, 'days': 7, 'source_id': OWNER}
        rows = await collect(Client(), job)
        self.assertEqual([row[2] for row in rows], [3, 2])
        self.assertEqual(rows[0][6], 'https://t.me/c/1234/3')
        class NotMember(Client):
            async def __call__(self, request): return SimpleNamespace()
        with self.assertRaisesRegex(ValueError, 'Join this channel'):
            await collect(NotMember(), job)


@unittest.skipUnless(os.environ.get('DATABASE_URL'), 'Requires migrated disposable DATABASE_URL')
class AccountIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {'TELEGRAM_SESSION_KEY': Fernet.generate_key().decode()})
        self.environment.start()
        self.db = psycopg.connect(os.environ['DATABASE_URL'], autocommit=True)
        self.db.execute('delete from auth.users where id in (%s,%s)', (OWNER, OTHER))
        self.db.execute('insert into auth.users(id) values(%s),(%s)', (OWNER, OTHER))
        self.current_owner = OWNER
        async def identity(): return self.current_owner
        api.app.dependency_overrides[api.owner] = identity
        self.http = TestClient(api.app, raise_server_exceptions=True)
        self.factory = patch.object(api, 'telegram_client', side_effect=lambda session='': FakeTelegram(session))
        self.factory.start()
        self.map_id = self.db.execute("insert into public.maps(owner_id,name) values(%s,'Test map') returning id", (OWNER,)).fetchone()[0]

    def tearDown(self):
        self.factory.stop()
        api.app.dependency_overrides.clear()
        self.http.close()
        self.db.execute('delete from auth.users where id in (%s,%s)', (OWNER, OTHER))
        self.db.close()
        self.environment.stop()

    def connect(self, two_factor=False):
        if two_factor:
            self.factory.stop()
            self.factory = patch.object(api, 'telegram_client', side_effect=lambda session='': FakeTelegram(session, two_factor=True))
            self.factory.start()
        sent = self.http.post('/api/telegram/code', json={'phone': '+12025550123'})
        self.assertEqual(sent.status_code, 200, sent.text)
        verified = self.http.post('/api/telegram/verify', json={'code': '12345'})
        self.assertEqual(verified.status_code, 200, verified.text)
        return verified.json()

    def queue(self):
        self.db.execute("select set_config('request.jwt.claim.sub',%s,false)", (str(OWNER),))
        return self.db.execute(
            "select public.add_telegram_import(%s,'Channel','https://t.me/test_channel',7)", (self.map_id,)).fetchone()[0]

    def test_code_password_connection_isolation_and_disconnect(self):
        self.assertEqual(self.connect(two_factor=True), {'step': 'password'})
        self.assertFalse(self.http.get('/api/telegram/connection').json()['connected'])
        wrong = self.http.post('/api/telegram/verify', json={'password': 'wrong'})
        self.assertEqual(wrong.status_code, 400)
        result = self.http.post('/api/telegram/verify', json={'password': 'correct-password'})
        self.assertEqual(result.json(), {'step': 'connected'})
        ciphertext = self.db.execute('select session_ciphertext from private.telegram_connections where owner_id=%s', (OWNER,)).fetchone()[0]
        self.assertEqual(decrypt(OWNER, ciphertext)['session'], 'new-session')
        self.assertIsNone(self.db.execute('select challenge_ciphertext from private.telegram_logins where owner_id=%s', (OWNER,)).fetchone()[0])
        job = self.queue()
        self.current_owner = OTHER
        self.assertFalse(self.http.get('/api/telegram/connection').json()['connected'])
        self.http.delete('/api/telegram/connection')
        self.assertIsNotNone(self.db.execute('select id from private.telegram_connections where owner_id=%s', (OWNER,)).fetchone())
        self.current_owner = OWNER
        disconnected = self.http.delete('/api/telegram/connection')
        self.assertEqual(disconnected.json(), {'connected': False, 'revoked': True})
        self.assertIsNone(self.db.execute('select id from private.telegram_connections where owner_id=%s', (OWNER,)).fetchone())
        self.assertEqual(self.db.execute('select status from public.telegram_imports where id=%s', (job,)).fetchone()[0], 'failed')

    def test_expiry_attempt_limits_rate_limits_and_safe_validation(self):
        self.http.post('/api/telegram/code', json={'phone': '+12025550123'})
        self.assertEqual(self.http.post('/api/telegram/code', json={'phone': '+12025550123'}).status_code, 429)
        for _ in range(5):
            self.assertEqual(self.http.post('/api/telegram/verify', json={'code': '99999'}).status_code, 400)
        exhausted = self.http.post('/api/telegram/verify', json={'code': '12345'})
        self.assertEqual(exhausted.status_code, 400)
        self.db.execute("update private.telegram_logins set attempts=0, expires_at=now()-interval '1 second' where owner_id=%s", (OWNER,))
        self.assertEqual(self.http.post('/api/telegram/verify', json={'code': '12345'}).status_code, 400)
        response = self.http.post('/api/telegram/verify', json={'password': 'private-password' * 100})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn('private-password', response.text)

    def test_worker_uses_owner_session_and_drops_result_after_disconnect(self):
        self.connect()
        job = self.queue()
        recorded = []
        async def collected(client, item):
            recorded.append(item['owner_id'])
            # Disconnect during the fetch, before the worker's write transaction.
            self.db.execute('delete from private.telegram_connections where owner_id=%s', (OWNER,))
            self.db.execute("update public.telegram_imports set status='failed' where id=%s", (job,))
            return [(item['source_id'],1234,1,item['created_at'],'private report',None,'https://t.me/test_channel/1',None,'{}')]
        with patch('scripts.telegram_worker.telegram_client', side_effect=lambda session: FakeTelegram(session)) as clients, patch('scripts.telegram_worker.collect', side_effect=collected):
            asyncio.run(run(SimpleNamespace(once=True)))
        clients.assert_called_once_with('new-session')
        self.assertEqual(recorded, [OWNER])
        self.assertEqual(self.db.execute('select count(*) from public.messages where source_id=(select source_id from public.telegram_imports where id=%s)', (job,)).fetchone()[0], 0)

    def test_worker_saves_messages_using_the_connection_bound_to_the_job(self):
        self.connect()
        job_id = self.queue()
        async def collected(client, item):
            return [(item['source_id'],1234,1,item['created_at'],'report',None,'https://t.me/test_channel/1',None,'{}')]
        with patch('scripts.telegram_worker.telegram_client', side_effect=lambda session: FakeTelegram(session)) as clients, patch('scripts.telegram_worker.collect', side_effect=collected):
            asyncio.run(run(SimpleNamespace(once=True)))
        clients.assert_called_once_with('new-session')
        self.assertEqual(self.db.execute('select status,message_count from public.telegram_imports where id=%s', (job_id,)).fetchone(), ('completed',1))
        self.assertEqual(self.db.execute('select text from public.messages where source_id=(select source_id from public.telegram_imports where id=%s)', (job_id,)).fetchone()[0], 'report')

    def test_interrupted_job_recovers_and_refresh_is_deduplicated(self):
        self.connect()
        job_id = self.queue()
        self.db.execute("update public.telegram_imports set status='running' where id=%s", (job_id,))
        async def collected(client, item):
            return [(item['source_id'],1234,1,item['created_at'],'updated report',None,'https://t.me/test_channel/1',None,'{}')]
        with patch('scripts.telegram_worker.telegram_client', side_effect=lambda session: FakeTelegram(session)), patch('scripts.telegram_worker.collect', side_effect=collected):
            asyncio.run(run(SimpleNamespace(once=True)))
            self.assertEqual(self.db.execute('select status from public.telegram_imports where id=%s', (job_id,)).fetchone()[0], 'completed')
            self.db.execute("update public.telegram_imports set finished_at=now()-interval '10 minutes' where id=%s", (job_id,))
            schedule_refreshes(self.db, 300)
            schedule_refreshes(self.db, 300)
            self.assertEqual(self.db.execute("select count(*) from public.telegram_imports where status='queued' and source_id=(select source_id from public.telegram_imports where id=%s)", (job_id,)).fetchone()[0], 1)
            asyncio.run(run(SimpleNamespace(once=True)))
        self.assertEqual(self.db.execute('select count(*) from public.messages where source_id=(select source_id from public.telegram_imports where id=%s)', (job_id,)).fetchone()[0], 1)
        schedule_refreshes(self.db, 300)
        self.assertEqual(self.db.execute('select count(*) from public.telegram_imports where source_id=(select source_id from public.telegram_imports where id=%s)', (job_id,)).fetchone()[0], 2)

    def test_automatic_refresh_pauses_inactive_testers_and_resumes_after_activity(self):
        self.connect()
        job_id = self.queue()
        self.db.execute("update public.profiles set testing_premium_granted_at=now()-interval '4 days' where id=%s", (OWNER,))
        self.db.execute("""update public.telegram_imports set status='completed', finished_at=now()-interval '10 minutes'
            where id=%s""", (job_id,))
        self.db.execute("""insert into public.user_events(user_id,event_name,occurred_at,properties) values
            (%s,'signed_in',now()-interval '73 hours','{}'),
            (%s,'map_viewed',now(),'{"view":"shared"}')""", (OWNER, OWNER))

        schedule_refreshes(self.db, 300)
        self.assertEqual(self.db.execute("""select count(*) from public.telegram_imports where status='queued'
            and source_id=(select source_id from public.telegram_imports where id=%s)""", (job_id,)).fetchone()[0], 0)

        self.db.execute("""insert into public.user_events(user_id,event_name,properties)
            values (%s,'map_viewed','{"view":"owned"}')""", (OWNER,))
        schedule_refreshes(self.db, 300)
        self.assertEqual(self.db.execute("""select count(*) from public.telegram_imports where status='queued'
            and source_id=(select source_id from public.telegram_imports where id=%s)""", (job_id,)).fetchone()[0], 1)

    def test_temporary_failure_waits_then_recovers_on_restart(self):
        self.connect()
        job_id = self.queue()
        with patch('scripts.telegram_worker.telegram_client', side_effect=lambda session: FakeTelegram(session)), patch('scripts.telegram_worker.collect', side_effect=OSError('offline')) as collector:
            asyncio.run(run(SimpleNamespace(once=True)))
            row = self.db.execute('select status,retry_count,next_attempt_at > now(),finished_at from public.telegram_imports where id=%s', (job_id,)).fetchone()
            self.assertEqual(row, ('queued', 1, True, None))
            asyncio.run(run(SimpleNamespace(once=True)))
            self.assertEqual(collector.call_count, 1)
        self.db.execute("update public.telegram_imports set next_attempt_at=now()-interval '1 second' where id=%s", (job_id,))
        with patch('scripts.telegram_worker.telegram_client', side_effect=lambda session: FakeTelegram(session)), patch('scripts.telegram_worker.collect', return_value=[]):
            asyncio.run(run(SimpleNamespace(once=True)))
        self.assertEqual(self.db.execute('select status,retry_count from public.telegram_imports where id=%s', (job_id,)).fetchone(), ('completed', 1))

    def test_disconnect_deletes_session_even_when_telegram_unreachable(self):
        self.connect()
        failed = FakeTelegram()
        failed.connect.side_effect = OSError('offline')
        with patch.object(api, 'telegram_client', return_value=failed):
            response = self.http.delete('/api/telegram/connection')
        self.assertEqual(response.json(), {'connected': False, 'revoked': False})
        self.assertIsNone(self.db.execute('select id from private.telegram_connections where owner_id=%s', (OWNER,)).fetchone())


if __name__ == '__main__':
    unittest.main()
