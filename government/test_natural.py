from datetime import datetime, timezone, timedelta
import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from government.natural import parse

NOW = datetime(2026, 11, 8, 12, tzinfo=timezone.utc)


def quake(ident='test-quake', coordinates=None, when=NOW):
    return {'type': 'FeatureCollection', 'features': [{
        'id': ident, 'properties': {'title': 'M 4.2 - Test earthquake', 'type': 'earthquake',
          'mag': 4.2, 'time': int(when.timestamp() * 1000), 'updated': 123,
          'url': 'https://earthquake.usgs.gov/earthquakes/eventpage/test-quake', 'status': 'reviewed'},
        'geometry': {'type': 'Point', 'coordinates': coordinates or [44.1, 37.2, 10]}}]}


class ParserTests(unittest.TestCase):
    def test_quake_keeps_publisher_coordinates_and_observation_date(self):
        rows, issues = parse('usgs_earthquakes', quake(), NOW)
        self.assertEqual(issues, [])
        self.assertEqual((rows[0]['events'][0]['longitude'], rows[0]['events'][0]['latitude']), (44.1, 37.2))
        self.assertEqual(rows[0]['when'], NOW)
        self.assertTrue(rows[0]['raw']['structured_public'])
        self.assertNotIn('percent', rows[0]['events'][0]['location_assessment'])

    def test_quake_filters_old_records_non_earthquakes_and_small_magnitudes(self):
        self.assertEqual(parse('usgs_earthquakes', quake(when=NOW-timedelta(days=31)), NOW)[0], [])
        data = quake(); data['features'][0]['properties']['type'] = 'explosion'
        self.assertEqual(parse('usgs_earthquakes', data, NOW)[0], [])
        data['features'][0]['properties'].update(type='earthquake', mag=1.2)
        self.assertEqual(parse('usgs_earthquakes', data, NOW)[0], [])

    def test_unsafe_links_and_nonfinite_data_are_skipped(self):
        data = quake(); data['features'][0]['properties']['url'] = 'javascript:alert(1)'
        self.assertTrue(parse('usgs_earthquakes', data, NOW)[1])
        self.assertEqual(parse('usgs_earthquakes', quake(coordinates=[float('nan'), 37]), NOW)[0], [])

    def test_eonet_uses_latest_observation_once_and_retains_closed_status(self):
        data = {'events': [{'id': 'test-eonet', 'title': 'Storm', 'link': 'https://eonet.gsfc.nasa.gov/api/v3/events/test',
          'closed': '2026-11-08', 'sources': [{'url': 'https://example.org/original'}], 'categories': [],
          'geometry': [{'date': '2026-11-07T12:00:00Z', 'type': 'Point', 'coordinates': [43, 36]},
                       {'date': '2026-11-08T12:00:00Z', 'type': 'Point', 'coordinates': [44, 37]}]}]}
        rows, issues = parse('nasa_eonet', data, NOW)
        self.assertEqual((len(rows), issues), (1, []))
        self.assertEqual(rows[0]['events'][0]['longitude'], 44)
        self.assertEqual(rows[0]['url'], 'https://example.org/original')
        self.assertIn('closed', rows[0]['events'][0]['location_assessment']['note'])
        geometry = data['events'][0]['geometry'][-1]
        geometry.update(type='Polygon', coordinates=[[[43,36],[44,36],[44,37],[43,36]]])
        event = parse('nasa_eonet', data, NOW)[0][0]['events'][0]
        self.assertIsNone(event['latitude'])
        self.assertEqual(event['location_assessment']['geometry']['type'], 'Polygon')


@unittest.skipUnless(os.getenv('DATABASE_URL'), 'Requires disposable database')
class NaturalWorkerTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg.rows import dict_row
        self.db = psycopg.connect(os.environ['DATABASE_URL'], autocommit=True, row_factory=dict_row)
        self.owners, self.maps, self.sources = [], [], []
        for _ in range(2):
            owner = uuid4(); self.owners.append(owner)
            self.db.execute('insert into auth.users(id) values(%s)', (owner,))
            self.db.execute("select set_config('request.jwt.claim.sub',%s,false)", (str(owner),))
            map_id = self.db.execute("insert into public.maps(owner_id,name) values(%s,'Natural test') returning id", (owner,)).fetchone()['id']
            self.maps.append(map_id)
            self.sources.append(self.db.execute("select public.add_public_data(%s,'usgs_earthquakes') as id", (map_id,)).fetchone()['id'])
        self.db.execute("update public.public_notice_feeds set next_attempt_at=now()+interval '1 year'")
        self.rows = parse('usgs_earthquakes', quake(when=datetime.now(timezone.utc)))[0]

    def tearDown(self):
        self.db.execute('delete from public.messages where source_id is null and channel_id=-2 and url=%s', (self.rows[0]['url'],))
        for owner in self.owners:
            self.db.execute('delete from auth.users where id=%s', (owner,))
        self.db.close()

    def process(self):
        from scripts.government_worker import process_one
        self.db.execute("update public.public_notice_feeds set next_attempt_at=now() where provider_key='usgs_earthquakes'")
        with patch('scripts.government_worker.collect_natural', return_value=(self.rows, [])), patch('builtins.print'):
            self.assertTrue(process_one(self.db))

    def test_two_maps_share_results_without_model_or_reprocessing_calls(self):
        from scripts.location_worker import process_one as locate, requeue_source
        self.process()
        self.assertEqual(self.db.execute('select count(*) as n from public.messages where channel_id=-2').fetchone()['n'], 3)
        self.assertEqual(self.db.execute('select count(*) as n from public.events e join public.messages m on m.id=e.message_id where m.channel_id=-2').fetchone()['n'], 3)
        model = Mock(side_effect=AssertionError('Structured feeds must not call the model'))
        self.assertFalse(locate(self.db, model, Mock()))
        self.assertEqual(requeue_source(self.db, self.sources[0]), 0)
        model.assert_not_called()

    def test_unchanged_feed_is_idempotent_but_coordinate_revision_updates_both_maps(self):
        self.process()
        before = self.db.execute('select e.id from public.events e join public.messages m on m.id=e.message_id where m.channel_id=-2 order by e.id').fetchall()
        self.process()
        after = self.db.execute('select e.id from public.events e join public.messages m on m.id=e.message_id where m.channel_id=-2 order by e.id').fetchall()
        self.assertEqual(before, after)
        self.rows[0]['raw']['geometry']['coordinates'][0] = 45.2
        self.rows[0]['events'][0]['longitude'] = 45.2
        self.process()
        self.assertEqual(self.db.execute('select count(*) as n from public.events e join public.messages m on m.id=e.message_id where m.channel_id=-2 and e.longitude=45.2').fetchone()['n'], 3)
        self.assertEqual(self.db.execute('select distinct j.revision from public.location_jobs j join public.messages m on m.id=j.message_id where m.channel_id=-2').fetchall(), [{'revision': 2}])

    def test_subscription_refresh_does_not_advance_feed_schedule_and_is_owner_scoped(self):
        self.process()
        due = self.db.execute("select next_attempt_at from public.public_notice_feeds where provider_key='usgs_earthquakes'").fetchone()
        self.db.execute("select public.add_public_data(%s,'usgs_earthquakes')", (self.maps[-1],))
        self.assertEqual(due, self.db.execute("select next_attempt_at from public.public_notice_feeds where provider_key='usgs_earthquakes'").fetchone())
        with self.assertRaises(Exception):
            self.db.execute("select public.add_public_data(%s,'usgs_earthquakes')", (self.maps[0],))
        with self.assertRaises(Exception):
            self.db.execute("select public.add_public_updates(%s,array['usgs_earthquakes'])", (self.maps[-1],))
