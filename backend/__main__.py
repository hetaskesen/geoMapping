"""Local development API and administrative commands."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
from wsgiref.simple_server import make_server

from .store import APIError, authenticate, connect, dispatch, import_pilot, initialize, provision

ROOT = Path(__file__).resolve().parents[1]


def application(database):
    def app(environ, start_response):
        status, db = 200, None
        try:
            method, path = environ['REQUEST_METHOD'], environ['PATH_INFO']
            if method == 'GET' and path == '/api/health':
                result = {'status': 'ok'}
            else:
                header = environ.get('HTTP_AUTHORIZATION', '')
                if not header.startswith('Bearer ') or len(header) > 512:
                    raise APIError(401, 'A valid bearer token is required.')
                db = connect(database)
                # Serialize writes so concurrent creation cannot bypass plan limits.
                if method in ('POST', 'PATCH', 'DELETE'):
                    db.execute('BEGIN IMMEDIATE')
                account = authenticate(db, header[7:])
                body = {}
                if method in ('POST', 'PATCH'):
                    if environ.get('CONTENT_TYPE', '').split(';')[0].strip() != 'application/json':
                        raise APIError(415, 'Use application/json.')
                    try:
                        length = int(environ.get('CONTENT_LENGTH') or 0)
                    except ValueError:
                        raise APIError(400, 'Invalid Content-Length.') from None
                    if not 1 <= length <= 16384:
                        raise APIError(413, 'JSON body must contain 1–16384 bytes.')
                    try:
                        body = json.loads(environ['wsgi.input'].read(length))
                    except (ValueError, UnicodeError):
                        raise APIError(400, 'Invalid JSON.') from None
                    if not isinstance(body, dict):
                        raise APIError(400, 'JSON body must be an object.')
                status, result = dispatch(db, account, method, path, body)
                db.commit()
        except APIError as error:
            status, result = error.status, {'error': str(error)}
        except sqlite3.Error:
            status, result = 503, {'error': 'Database operation failed.'}
        finally:
            if db is not None:
                db.close()
        payload = json.dumps(result).encode()
        reasons = {200: 'OK', 201: 'Created', 400: 'Bad Request', 401: 'Unauthorized',
                   403: 'Forbidden', 404: 'Not Found', 409: 'Conflict',
                   413: 'Content Too Large', 415: 'Unsupported Media Type', 503: 'Service Unavailable'}
        start_response(f'{status} {reasons[status]}', [('Content-Type', 'application/json'),
            ('Content-Length', str(len(payload))), ('Cache-Control', 'no-store'),
            ('X-Content-Type-Options', 'nosniff')])
        return [payload]
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=Path(os.environ.get('GEOMAPPER_DATABASE', ROOT / '.backend-data/geomapping.sqlite3')))
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('init')
    account = commands.add_parser('create-account', help='Print a local account token once')
    account.add_argument('--name', required=True)
    account.add_argument('--plan', choices=['free', 'individual', 'business'], default='free')
    serve = commands.add_parser('serve', help='Local development server only')
    serve.add_argument('--port', type=int, default=8000)
    ingest = commands.add_parser('import-pilot')
    ingest.add_argument('--source-id', required=True)
    ingest.add_argument('--pilot-database', type=Path, default=ROOT / '.telegram-data/kurdish-front-news.sqlite3')
    args = parser.parse_args()
    os.umask(0o077)
    initialize(args.database)
    if args.command == 'serve':
        with make_server('127.0.0.1', args.port, application(args.database)) as server:
            print(f'Local development API: http://127.0.0.1:{args.port}', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        return
    db = connect(args.database)
    try:
        if args.command == 'create-account':
            account_id, token = provision(db, args.name, args.plan)
            print(json.dumps({'account_id': account_id, 'token': token}))
        elif args.command == 'import-pilot':
            print(f'Imported {import_pilot(db, args.source_id, args.pilot_database)} messages.')
        else:
            print(f'Database ready: {args.database}')
    except (APIError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')
    finally:
        db.close()


if __name__ == '__main__':
    main()
