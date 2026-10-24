"""Authenticated Telegram account connection API; run with uvicorn."""
import asyncio
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone, timedelta
import os
from uuid import UUID

import httpx
import psycopg
from psycopg.rows import dict_row
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, SecretStr
from telethon import errors

from .telegram_sessions import decrypt, encrypt, telegram_client


@asynccontextmanager
async def lifespan(app):
    # Fail fast on missing credentials/encryption configuration.
    for key in ('DATABASE_URL', 'SUPABASE_URL', 'SUPABASE_PUBLISHABLE_KEY',
                'TELEGRAM_API_ID', 'TELEGRAM_API_HASH', 'TELEGRAM_SESSION_KEY'):
        if not os.environ.get(key):
            raise RuntimeError(f'Set server environment variable {key}.')
    encrypt('startup', {})
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(CORSMiddleware,
                   allow_origins=[x.strip() for x in os.environ.get('GEOMAPPER_ORIGINS', 'http://localhost:5173').split(',') if x.strip()],
                   allow_methods=['GET', 'POST', 'DELETE'], allow_headers=['Authorization', 'Content-Type'])
bearer = HTTPBearer()


@app.middleware('http')
async def protect_responses(request: Request, call_next):
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    # Pydantic's default errors echo input, which may include login secrets.
    return JSONResponse(status_code=422, content={'detail': 'Check the phone number, code, or password format.'})


@app.exception_handler(Exception)
async def failed_request(request, exc):
    return JSONResponse(status_code=503, content={'detail': 'Telegram connection service is unavailable. Try again.'}, headers={'Cache-Control': 'no-store'})


async def owner(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    # Verify with Supabase Auth, never trust a decoded, unsigned JWT or client user ID.
    async with httpx.AsyncClient(timeout=10) as client:
        result = await client.get(os.environ['SUPABASE_URL'].rstrip('/') + '/auth/v1/user',
                                  headers={'apikey': os.environ['SUPABASE_PUBLISHABLE_KEY'],
                                           'Authorization': f'Bearer {credentials.credentials}'})
    if result.status_code != 200:
        raise HTTPException(401, 'Sign into GeoMapper again.')
    try:
        return UUID(result.json()['id'])
    except (KeyError, ValueError):
        raise HTTPException(401, 'Invalid GeoMapper account.') from None


@contextmanager
def database(owner_id, lock=True):
    # A session lock serializes login/disconnect operations for one owner across
    # API instances. Imports use a connection-generation check before writing.
    with psycopg.connect(os.environ['DATABASE_URL'], autocommit=True, row_factory=dict_row) as db:
        if lock and not db.execute('select pg_try_advisory_lock(hashtextextended(%s, 1)) as locked', (str(owner_id),)).fetchone()['locked']:
            raise HTTPException(409, 'Another Telegram action is in progress. Try again.')
        yield db


class Phone(BaseModel):
    phone: str = Field(pattern=r'^\+[1-9][0-9]{6,14}$', max_length=16)


class Verification(BaseModel):
    code: str | None = Field(default=None, pattern=r'^[0-9]{4,8}$')
    password: SecretStr | None = Field(default=None, max_length=256)


def telegram_error(error):
    if isinstance(error, errors.FloodWaitError):
        return HTTPException(429, f'Telegram asks you to wait {error.seconds} seconds before trying again.')
    if isinstance(error, (errors.PhoneCodeInvalidError, errors.PasswordHashInvalidError)):
        return HTTPException(400, 'The Telegram code or password is incorrect.')
    if isinstance(error, errors.PhoneCodeExpiredError):
        return HTTPException(400, 'The code expired. Start again to request a new one.')
    if isinstance(error, errors.PhoneNumberInvalidError):
        return HTTPException(400, 'Enter a valid phone number including the country code.')
    return HTTPException(400, 'Telegram could not complete this request. Check your account and try again.')


@app.get('/api/telegram/connection')
async def status(owner_id=Depends(owner)):
    with database(owner_id, lock=False) as db:
        connection = db.execute('select connected_at from private.telegram_connections where owner_id=%s', (owner_id,)).fetchone()
    return {'connected': bool(connection), 'connected_at': connection['connected_at'].isoformat() if connection else None}


@app.post('/api/telegram/code')
async def request_code(body: Phone, owner_id=Depends(owner)):
    with database(owner_id) as db:
        if db.execute('select 1 from private.telegram_connections where owner_id=%s', (owner_id,)).fetchone():
            raise HTTPException(409, 'Disconnect your current Telegram account first.')
        now = datetime.now(timezone.utc)
        previous = db.execute('select * from private.telegram_logins where owner_id=%s', (owner_id,)).fetchone()
        if previous and (now - previous['last_requested_at'] < timedelta(seconds=60) or
                         (now - previous['window_started_at'] < timedelta(hours=1) and previous['request_count'] >= 5)):
            raise HTTPException(429, 'Too many code requests. Wait before trying again.')
        # Reserve the request before contacting Telegram, including failed sends.
        db.execute('''insert into private.telegram_logins(owner_id) values(%s)
            on conflict(owner_id) do update set challenge_ciphertext=null, expires_at=null,
            attempts=0, password_required=false, last_requested_at=now(),
            request_count=case when telegram_logins.window_started_at < now()-interval '1 hour' then 1 else telegram_logins.request_count+1 end,
            window_started_at=case when telegram_logins.window_started_at < now()-interval '1 hour' then now() else telegram_logins.window_started_at end''', (owner_id,))
        client = telegram_client()
        try:
            async with asyncio.timeout(45):
                await client.connect()
                sent = await client.send_code_request(body.phone)
                challenge = encrypt(owner_id, {'phone': body.phone, 'hash': sent.phone_code_hash, 'session': client.session.save()})
                db.execute("update private.telegram_logins set challenge_ciphertext=%s, expires_at=now()+interval '10 minutes' where owner_id=%s", (challenge, owner_id))
            return {'step': 'code'}
        except errors.RPCError as error:
            raise telegram_error(error) from None
        finally:
            await client.disconnect()


@app.post('/api/telegram/verify')
async def verify(body: Verification, owner_id=Depends(owner)):
    with database(owner_id) as db:
        pending = db.execute('select * from private.telegram_logins where owner_id=%s', (owner_id,)).fetchone()
        if not pending or not pending['challenge_ciphertext'] or not pending['expires_at'] or pending['expires_at'] < datetime.now(timezone.utc) or pending['attempts'] >= 5:
            # Clear expired challenge material; retain rate-limit counters.
            db.execute('update private.telegram_logins set challenge_ciphertext=null where owner_id=%s', (owner_id,))
            raise HTTPException(400, 'Login expired or too many attempts. Request a new code.')
        if pending['password_required'] and not body.password:
            return {'step': 'password'}
        if not pending['password_required'] and not body.code:
            raise HTTPException(400, 'Enter the code Telegram sent you.')
        db.execute('update private.telegram_logins set attempts=attempts+1 where owner_id=%s', (owner_id,))
        challenge = decrypt(owner_id, pending['challenge_ciphertext'])
        client = telegram_client(challenge['session'])
        try:
            async with asyncio.timeout(45):
                await client.connect()
                try:
                    if pending['password_required']:
                        user = await client.sign_in(password=body.password.get_secret_value())
                    else:
                        user = await client.sign_in(phone=challenge['phone'], code=body.code, phone_code_hash=challenge['hash'])
                except errors.SessionPasswordNeededError:
                    challenge['session'] = client.session.save()
                    db.execute('update private.telegram_logins set password_required=true, challenge_ciphertext=%s where owner_id=%s', (encrypt(owner_id, challenge), owner_id))
                    return {'step': 'password'}
                if user.bot:
                    raise HTTPException(400, 'Connect a Telegram user account, not a bot.')
                with db.transaction():
                    db.execute('insert into private.telegram_connections(owner_id,session_ciphertext) values(%s,%s)',
                               (owner_id, encrypt(owner_id, {'session': client.session.save()})))
                    db.execute('update private.telegram_logins set challenge_ciphertext=null, expires_at=null where owner_id=%s', (owner_id,))
            return {'step': 'connected'}
        except errors.RPCError as error:
            raise telegram_error(error) from None
        finally:
            await client.disconnect()


@app.delete('/api/telegram/connection')
async def disconnect(owner_id=Depends(owner)):
    with database(owner_id) as db:
        with db.transaction():
            connection = db.execute('delete from private.telegram_connections where owner_id=%s returning session_ciphertext', (owner_id,)).fetchone()
            db.execute('update private.telegram_logins set challenge_ciphertext=null, expires_at=null where owner_id=%s', (owner_id,))
            db.execute("""update public.telegram_imports j set status='failed',error='Telegram disconnected.',finished_at=now()
                from public.sources s join public.maps m on m.id=s.map_id
                where j.source_id=s.id and m.owner_id=%s and j.status in ('queued','running')""", (owner_id,))
        # Local deletion commits first, even if Telegram is unreachable.
        revoked = not bool(connection)
        if connection:
            client = None
            try:
                client = telegram_client(decrypt(owner_id, connection['session_ciphertext'])['session'])
                async with asyncio.timeout(15):
                    await client.connect()
                    revoked = bool(await client.log_out())
            except Exception:
                revoked = False
            finally:
                if client:
                    await client.disconnect()
    return {'connected': False, 'revoked': revoked}
