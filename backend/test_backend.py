from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from backend.__main__ import application
from backend.store import connect, import_pilot, initialize, provision


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'app.sqlite3'
        initialize(self.path)
        self.db = connect(self.path)
        self.addCleanup(self.db.close)
        _, self.token = provision(self.db, 'Owner')
        _, self.other = provision(self.db, 'Other')
        self.app = application(self.path)

    def request(self, method, path, body=None, token=None, raw=None):
        payload = raw if raw is not None else json.dumps(body or {}).encode()
        response = []
        output = self.app({'REQUEST_METHOD': method, 'PATH_INFO': path,
            'HTTP_AUTHORIZATION': f'Bearer {token or self.token}', 'CONTENT_TYPE': 'application/json',
            'CONTENT_LENGTH': str(len(payload)), 'wsgi.input': io.BytesIO(payload)},
            lambda status, headers: response.append(status))
        return int(response[0].split()[0]), json.loads(b''.join(output))

    def create_map(self):
        status, result = self.request('POST', '/api/maps', {'name': 'My map'})
        self.assertEqual(status, 201)
        return '/api/maps/' + result['id']

    def test_ownership_and_authentication(self):
        path = self.create_map()
        self.assertEqual(self.request('GET', path, token='invalid')[0], 401)
        for method, suffix in [('GET', ''), ('PATCH', ''), ('POST', '/sources'), ('GET', '/events'), ('DELETE', '/sources/missing')]:
            self.assertEqual(self.request(method, path + suffix, {'name': 'Changed'}, token=self.other)[0], 404)
        self.assertEqual(self.request('GET', '/api/maps', token=self.other)[1]['items'], [])

    def test_free_limits_and_canonical_duplicates(self):
        path = self.create_map()
        self.assertEqual(self.request('POST', '/api/maps', {'name': 'Second'})[0], 403)
        for index in range(3):
            self.assertEqual(self.request('POST', path + '/sources', {'title': 'News', 'url': f'https://t.me/news_{index}'})[0], 201)
        self.assertEqual(self.request('POST', path + '/sources', {'title': 'Again', 'url': 'http://telegram.me/NEWS_0/'})[0], 409)
        self.assertEqual(self.request('POST', path + '/sources', {'title': 'Fourth', 'url': 'https://t.me/news_4'})[0], 403)
        source = self.request('GET', path + '/sources')[1]['items'][0]
        self.assertEqual(self.request('DELETE', path + '/sources/' + source['id'])[0], 200)
        self.assertEqual(self.request('POST', path + '/sources', {'title': 'Fourth', 'url': 'https://t.me/news_4'})[0], 201)

    def test_request_cannot_override_free_plan(self):
        path = self.create_map()
        for index in range(3):
            self.assertEqual(self.request('POST', path + '/sources', {
                'title': 'News', 'url': f'https://t.me/news_{index}',
                'plan': 'business', 'owner_id': 'another-account',
            })[0], 201)
        self.assertEqual(self.request('POST', '/api/maps', {
            'name': 'Extra', 'plan': 'business',
        })[0], 403)
        self.assertEqual(self.request('POST', path + '/sources', {
            'title': 'Extra', 'url': 'https://t.me/news_extra', 'plan': 'business',
        })[0], 403)
        self.assertEqual(self.request('GET', '/api/me')[1]['plan'], 'free')

    def test_concurrent_map_creation_cannot_exceed_quota(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda index: self.request('POST', '/api/maps', {
                'name': f'Map {index}',
            })[0], range(6)))
        self.assertEqual(sorted(results), [201, 403, 403, 403, 403, 403])
        self.assertEqual(len(self.request('GET', '/api/maps')[1]['items']), 1)

    def test_concurrent_source_creation_cannot_exceed_quota(self):
        path = self.create_map()
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda index: self.request('POST', path + '/sources', {
                'title': f'Source {index}', 'url': f'https://t.me/news_{index}',
            })[0], range(6)))
        self.assertEqual(sorted(results), [201, 201, 201, 403, 403, 403])
        self.assertEqual(len(self.request('GET', path + '/sources')[1]['items']), 3)

    def test_validation_and_persistence(self):
        self.assertEqual(self.request('POST', '/api/maps', raw=b'{')[0], 400)
        self.assertEqual(self.request('POST', '/api/maps', raw=b'[]')[0], 400)
        path = self.create_map()
        for url in ['https://example.com/test', 'https://t.me/news/123', 'https://t.me:bad/news', 'https://t.me/share?url=test']:
            self.assertEqual(self.request('POST', path + '/sources', {'title': 'Bad', 'url': url})[0], 400)
        self.assertEqual(self.request('PATCH', path, {'name': 'Renamed'})[0], 200)
        initialize(self.path)
        self.app = application(self.path)
        self.assertEqual(self.request('GET', path)[1]['name'], 'Renamed')

    def test_import_is_idempotent_and_preserves_references(self):
        path = self.create_map()
        _, source = self.request('POST', path + '/sources', {'title': 'News', 'url': 'https://t.me/KurdishFrontNews'})
        pilot_path = Path(self.temp.name) / 'pilot.sqlite3'
        pilot = sqlite3.connect(pilot_path)
        self.addCleanup(pilot.close)
        pilot.execute('CREATE TABLE messages(channel_id, message_id, date, text, edit_date, url, media_type, raw_json)')
        pilot.execute("INSERT INTO messages VALUES (1, 2, '2026-09-01T00:00:00+00:00', 'First', NULL, 'https://t.me/KurdishFrontNews/2', NULL, '{}')")
        pilot.commit()
        self.assertEqual(import_pilot(self.db, source['id'], pilot_path), 1)
        message_id = self.db.execute('SELECT id FROM messages').fetchone()[0]
        self.assertEqual(self.request('GET', path + '/events')[1]['items'], [])
        with self.db:
            self.db.execute('INSERT INTO events(message_id, title, latitude, longitude) VALUES (?, ?, ?, ?)', (message_id, 'Located report', 35, 44))
        pilot.execute("UPDATE messages SET text = 'Edited'")
        pilot.commit()
        import_pilot(self.db, source['id'], pilot_path)
        self.assertEqual(self.db.execute('SELECT count(*) FROM messages').fetchone()[0], 1)
        self.assertEqual(self.db.execute('SELECT text FROM messages').fetchone()[0], 'Edited')
        self.assertEqual(len(self.request('GET', path + '/events')[1]['items']), 1)
        self.request('DELETE', path + '/sources/' + source['id'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM messages').fetchone()[0], 0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM events').fetchone()[0], 0)

    def test_premium_allows_multiple_maps_and_more_sources(self):
        for plan in ('individual', 'business'):
            _, premium = provision(self.db, 'Premium', plan)
            for index in range(2):
                status, mapped = self.request('POST', '/api/maps', {'name': str(index)}, token=premium)
                self.assertEqual(status, 201)
                for source in range(4):
                    self.assertEqual(self.request('POST', '/api/maps/' + mapped['id'] + '/sources', {
                        'title': 'News', 'url': f'https://t.me/news_{source}',
                    }, token=premium)[0], 201)


if __name__ == '__main__':
    unittest.main()
