"""Run against a disposable, migrated database via check_limits.py --government."""
from datetime import date
import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from government.collect import Collection
from scripts.government_worker import process_one


@unittest.skipUnless(os.getenv('DATABASE_URL'), 'Requires disposable PostgreSQL DATABASE_URL')
class GovernmentWorkerTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg.rows import dict_row
        self.db = psycopg.connect(os.environ['DATABASE_URL'], autocommit=True, row_factory=dict_row)
        self.extra_owners = []
        self.owner = uuid4()
        self.db.execute('insert into auth.users(id) values(%s)', (self.owner,))
        self.db.execute("select set_config('request.jwt.claim.sub',%s,false)", (str(self.owner),))
        self.map = self.db.execute("insert into public.maps(owner_id,name) values(%s,'Government test') returning id", (self.owner,)).fetchone()['id']
        self.source = self.db.execute('select public.add_public_updates(%s) as id', (self.map,)).fetchone()['id']
        self.db.execute("update public.public_notice_feeds set next_attempt_at=now()+interval '1 year'", ())
        self.due()
        self.doc = {'url': 'https://www.federalregister.gov/documents/record', 'title': 'Bridge project notice',
                    'record_date': date.today().isoformat(), 'date_basis': 'publication_date',
                    'text': 'Approved repairs in Riverhead.', 'kind': 'Notice',
                    'geography': 'United States', 'provider': 'infrastructure'}

    def tearDown(self):
        self.db.execute("delete from public.messages where source_id is null and url=%s", (self.doc['url'],))
        for owner in [self.owner, *self.extra_owners]:
            self.db.execute('delete from auth.users where id=%s', (owner,))
        self.db.close()

    def due(self):
        self.db.execute("update public.public_notice_feeds set next_attempt_at=now() where provider_key='infrastructure'", ())

    def process(self, documents):
        with patch('scripts.government_worker.OfficialClient', return_value=Mock()), \
                patch('scripts.government_worker.collect', return_value=Collection(documents=documents, status='partial')), \
                patch('builtins.print'):
            return process_one(self.db)

    def messages(self):
        return self.db.execute('select * from public.messages where source_id=%s order by id', (self.source,)).fetchall()

    def test_repeat_import_is_idempotent_and_queues_location_processing_once(self):
        self.assertTrue(self.process([self.doc]))
        message = self.messages()[0]
        self.assertEqual(message['media_type'], 'public_update')
        self.assertEqual(message['raw_json']['geography'], 'United States')
        self.due()
        self.assertTrue(self.process([self.doc]))
        self.assertEqual(len(self.messages()), 1)
        job = self.db.execute('select * from public.location_jobs where message_id=%s', (message['id'],)).fetchone()
        self.assertEqual(job['revision'], 1)
        self.assertEqual(job['status'], 'queued')

    def test_edited_record_invalidates_events_and_removes_obsolete_chunks(self):
        self.doc['text'] *= 1500
        self.process([self.doc])
        self.assertGreater(len(self.messages()), 1)
        self.db.execute("insert into public.events(message_id,title,latitude,longitude) values(%s,'Old',40,-73)", (self.messages()[0]['id'],))
        self.doc['text'] = 'Revised decision in Riverhead.'
        self.due()
        self.process([self.doc])
        self.assertEqual(len(self.messages()), 1)
        count = self.db.execute('select count(*) as n from public.events e join public.messages m on m.id=e.message_id where m.source_id=%s', (self.source,)).fetchone()['n']
        self.assertEqual(count, 0)

    def test_overlapping_topics_deduplicate_and_removing_topics_cleans_up(self):
        self.process([self.doc])
        self.db.execute("update public.public_notice_feeds set next_attempt_at=now() where provider_key='funding'", ())
        self.process([self.doc])
        self.assertEqual(len(self.messages()), 1)
        self.assertEqual(set(self.messages()[0]['raw_json']['provider_keys']), {'infrastructure', 'funding'})
        self.db.execute("select public.add_public_updates(%s,array['funding'])", (self.map,))
        self.assertEqual(len(self.messages()), 1)
        self.db.execute("select public.add_public_updates(%s,array['environment'])", (self.map,))
        self.assertEqual(self.messages(), [])

    def test_source_deleted_during_collection_is_not_resurrected(self):
        def remove(*args):
            self.db.execute('delete from public.sources where id=%s', (self.source,))
            return Collection(documents=[self.doc])
        with patch('scripts.government_worker.OfficialClient', return_value=Mock()), \
                patch('scripts.government_worker.collect', side_effect=remove):
            self.assertTrue(process_one(self.db))
        self.assertEqual(self.messages(), [])

    def test_failed_refresh_preserves_previous_records_and_records_failure(self):
        self.process([self.doc])
        self.due()
        with patch('scripts.government_worker.OfficialClient', side_effect=OSError('test')), patch('builtins.print'):
            self.assertTrue(process_one(self.db))
        self.assertEqual(len(self.messages()), 1)
        job = self.db.execute("select * from public.public_notice_feeds where provider_key='infrastructure'", ()).fetchone()
        self.assertEqual(job['status'], 'failed')
        self.assertGreater(job['next_attempt_at'], job['checked_at'])

    def second_subscriber(self, topics=None):
        owner = uuid4()
        self.db.execute('insert into auth.users(id) values(%s)', (owner,))
        self.extra_owners.append(owner)
        self.db.execute("select set_config('request.jwt.claim.sub',%s,false)", (str(owner),))
        map_id = self.db.execute("insert into public.maps(owner_id,name) values(%s,'Second map') returning id", (owner,)).fetchone()['id']
        source = self.db.execute('select public.add_public_updates(%s,%s) as id',
                                 (map_id, topics or ['infrastructure'])).fetchone()['id']
        return source

    def test_two_maps_make_one_model_call_and_late_subscriber_reuses_completed_job(self):
        from scripts.location_worker import process_one as locate
        self.process([self.doc])
        second = self.second_subscriber()
        model = Mock(return_value={'events': []})
        with patch('builtins.print'):
            self.assertTrue(locate(self.db, model, Mock()))
            self.assertFalse(locate(self.db, model, Mock()))
        self.assertEqual(model.call_count, 1)
        self.assertEqual(self.db.execute("select count(*) as n from public.location_jobs j join public.messages m on m.id=j.message_id where m.url=%s and j.status='completed'", (self.doc['url'],)).fetchone()['n'], 3)
        third = self.second_subscriber()
        self.assertEqual(self.db.execute("select j.status from public.location_jobs j join public.messages m on m.id=j.message_id where m.source_id=%s", (third,)).fetchone()['status'], 'completed')
        with patch('builtins.print'):
            self.assertFalse(locate(self.db, model, Mock()))
        self.assertEqual(model.call_count, 1)
        self.assertEqual(self.db.execute('select count(*) as n from public.messages where source_id=%s', (second,)).fetchone()['n'], 1)
        # New subscriptions do not advance the global collection schedule.
        self.assertFalse(process_one(self.db))

    def test_completed_locations_are_published_to_both_maps_and_survive_owner_deletion(self):
        from scripts.location_worker import complete_job
        self.process([self.doc])
        second = self.second_subscriber()
        job = self.db.execute("update public.location_jobs j set status='running' from public.messages m where m.id=j.message_id and m.source_id is null and m.url=%s returning j.*,m.text", (self.doc['url'],)).fetchone()
        complete_job(self.db, job, [{'title': 'Bridge project', 'latitude': 40, 'longitude': -73, 'location_assessment': {}}])
        self.assertEqual(self.db.execute('select count(*) as n from public.events e join public.messages m on m.id=e.message_id where m.url=%s', (self.doc['url'],)).fetchone()['n'], 3)
        self.db.execute('delete from public.sources where id=%s', (self.source,))
        self.assertEqual(self.db.execute('select count(*) as n from public.events e join public.messages m on m.id=e.message_id where m.source_id=%s', (second,)).fetchone()['n'], 1)
        self.assertEqual(self.db.execute('select count(*) as n from public.messages where source_id is null and url=%s', (self.doc['url'],)).fetchone()['n'], 1)

    def test_canonical_rows_are_private_and_source_topics_do_not_leak(self):
        self.process([self.doc])
        second = self.second_subscriber(['environment'])
        self.assertEqual(self.db.execute('select count(*) as n from public.messages where source_id=%s', (second,)).fetchone()['n'], 0)
        with self.db.transaction():
            self.db.execute('set local role authenticated')
            self.assertEqual(self.db.execute('select count(*) as n from public.messages where source_id is null').fetchone()['n'], 0)
            self.assertEqual(self.db.execute('select count(*) as n from public.messages').fetchone()['n'], 0)
            with self.assertRaises(Exception):
                with self.db.transaction():
                    self.db.execute('select * from public.public_notice_feeds')
