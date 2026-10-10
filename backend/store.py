"""SQLite persistence and account-scoped application operations."""
import hashlib
from pathlib import Path
import re
import secrets
import sqlite3
from urllib.parse import urlsplit
from uuid import uuid4


class APIError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version not in (0, 1):
            raise RuntimeError(f'Unsupported database version: {version}')
        db.execute('PRAGMA journal_mode = WAL')
        if version == 0:
            db.executescript('BEGIN IMMEDIATE;\n' + Path(__file__).with_name('schema.sql').read_text() + '\nCOMMIT;')
    finally:
        db.close()


def label(value, field, limit=80):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise APIError(400, f'{field} must contain 1–{limit} characters.')
    return value.strip()


def telegram_url(value):
    value = label(value, 'url', 2048)
    try:
        url = urlsplit(value)
        valid = (url.scheme in ('http', 'https') and
                 url.hostname in ('t.me', 'www.t.me', 'telegram.me', 'www.telegram.me') and
                 not url.username and not url.password and not url.port)
    except ValueError:
        valid = False
    if not valid:
        raise APIError(400, 'Enter a Telegram channel, group, or invite URL.')
    path = url.path.rstrip('/')
    # Public channel links and invites are stored; no automatic joining occurs.
    if not re.fullmatch(r'/(?:[A-Za-z][A-Za-z0-9_]{3,31}|\+[A-Za-z0-9_-]+|joinchat/[A-Za-z0-9_-]+)', path):
        raise APIError(400, 'Use a channel or invite link, not an individual post or Telegram action link.')
    if path.lower() in ('/share', '/proxy', '/socks', '/login', '/joinchat'):
        raise APIError(400, 'Use a Telegram channel or invite link.')
    if not path.startswith(('/+', '/joinchat/')):
        path = path.lower()
    return 'https://t.me' + path


def provision(db, name, plan='free'):
    token = secrets.token_urlsafe(32)
    account_id = str(uuid4())
    with db:
        db.execute('INSERT INTO accounts VALUES (?, ?, ?, ?)',
                   (account_id, label(name, 'name'), plan, hashlib.sha256(token.encode()).hexdigest()))
    return account_id, token


def authenticate(db, token):
    row = db.execute('SELECT id, name, plan FROM accounts WHERE token_hash = ?',
                     (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    if row is None:
        raise APIError(401, 'A valid bearer token is required.')
    return dict(row)


def owned_map(db, account, map_id):
    row = db.execute('SELECT * FROM maps WHERE id = ? AND owner_id = ?',
                     (map_id, account['id'])).fetchone()
    if row is None:
        raise APIError(404, 'Map not found.')
    return dict(row)


def items(db, sql, parameters=()):
    return [dict(row) for row in db.execute(sql, parameters)]


def dispatch(db, account, method, path, body):
    parts = path.strip('/').split('/')
    if parts == ['api', 'me'] and method == 'GET':
        return 200, account
    if parts == ['api', 'maps']:
        if method == 'GET':
            return 200, {'items': items(db, 'SELECT * FROM maps WHERE owner_id = ? ORDER BY created_at, id', (account['id'],))}
        if method == 'POST':
            name = label(body.get('name'), 'name')
            if account['plan'] == 'free' and db.execute('SELECT 1 FROM maps WHERE owner_id = ?', (account['id'],)).fetchone():
                raise APIError(403, 'The Free plan allows one map.')
            map_id = str(uuid4())
            db.execute('INSERT INTO maps(id, owner_id, name) VALUES (?, ?, ?)', (map_id, account['id'], name))
            return 201, owned_map(db, account, map_id)
    if len(parts) >= 3 and parts[:2] == ['api', 'maps']:
        map_id = parts[2]
        mapped = owned_map(db, account, map_id)
        if len(parts) == 3:
            if method == 'GET':
                return 200, mapped
            if method == 'PATCH':
                db.execute('UPDATE maps SET name = ? WHERE id = ?', (label(body.get('name'), 'name'), map_id))
                return 200, owned_map(db, account, map_id)
        if len(parts) == 4 and parts[3] == 'sources':
            if method == 'GET':
                return 200, {'items': items(db, 'SELECT * FROM sources WHERE map_id = ? ORDER BY rowid', (map_id,))}
            if method == 'POST':
                title, url = label(body.get('title'), 'title'), telegram_url(body.get('url'))
                if db.execute('SELECT 1 FROM sources WHERE map_id = ? AND url = ?', (map_id, url)).fetchone():
                    raise APIError(409, 'This source is already on this map.')
                if account['plan'] == 'free' and db.execute('SELECT count(*) FROM sources WHERE map_id = ?', (map_id,)).fetchone()[0] >= 3:
                    raise APIError(403, 'The Free plan allows three sources per map.')
                source_id = str(uuid4())
                db.execute('INSERT INTO sources(id, map_id, title, url) VALUES (?, ?, ?, ?)', (source_id, map_id, title, url))
                return 201, dict(db.execute('SELECT * FROM sources WHERE id = ?', (source_id,)).fetchone())
        if len(parts) == 5 and parts[3] == 'sources' and method == 'DELETE':
            if not db.execute('DELETE FROM sources WHERE id = ? AND map_id = ?', (parts[4], map_id)).rowcount:
                raise APIError(404, 'Source not found.')
            return 200, {'deleted': True}
        if len(parts) == 4 and parts[3] == 'events' and method == 'GET':
            return 200, {'items': items(db, '''SELECT e.*, m.source_id, m.url AS source_url
                FROM events e JOIN messages m ON m.id = e.message_id
                JOIN sources s ON s.id = m.source_id WHERE s.map_id = ?
                ORDER BY e.id LIMIT 500''', (map_id,)), 'limit': 500}
    raise APIError(404, 'Endpoint not found.')


def import_pilot(db, source_id, pilot_path):
    source = db.execute('SELECT * FROM sources WHERE id = ?', (source_id,)).fetchone()
    if source is None or source['url'] != 'https://t.me/kurdishfrontnews':
        raise APIError(400, 'Select a saved KurdishFrontNews source ID.')
    # Read-only connection prevents an incorrect path from creating an empty pilot DB.
    pilot = sqlite3.connect(Path(pilot_path).resolve().as_uri() + '?mode=ro', uri=True)
    count = 0
    try:
        with db:
            for row in pilot.execute('SELECT channel_id, message_id, date, text, edit_date, url, media_type, raw_json FROM messages'):
                db.execute('''INSERT INTO messages(source_id, channel_id, message_id, published_at, text, edited_at, url, media_type, raw_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(source_id, channel_id, message_id) DO UPDATE SET
                    published_at=excluded.published_at, text=excluded.text, edited_at=excluded.edited_at,
                    url=excluded.url, media_type=excluded.media_type, raw_json=excluded.raw_json''', (source_id, *row))
                count += 1
            db.execute("UPDATE sources SET status = 'imported', last_imported_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?", (source_id,))
    finally:
        pilot.close()
    return count
