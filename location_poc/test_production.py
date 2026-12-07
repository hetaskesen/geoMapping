import os
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
from urllib.error import URLError
from uuid import uuid4

from location_poc.production import prepare_events
from location_poc.llm import OpenAIExtractor, TELEGRAM_LOCATION_SCHEMA, validate_extraction
from scripts.location_worker import ConfigurationRejected, process_one, requeue_source, run, timestamp_with_offset


TEXT = 'Explosion in Erbil, Iraq.'
CANDIDATE = {'geonames_id': 1, 'display_name': 'Erbil, IQ', 'feature_class': 'P',
             'feature_code': 'PPLA', 'latitude': 36.19, 'longitude': 44.01,
             'country_code': 'IQ', 'source_url': 'https://www.geonames.org/1/'}


def extraction():
    return {'events': [{'summary': 'Reported explosion in Erbil', 'evidence': TEXT,
                       'assertion': 'reported', 'time_status': 'current', 'places': [
                           {'mention': 'Erbil', 'evidence': 'in Erbil', 'role': 'event_site', 'precision': 'city'}]}]}


def model():
    result = Mock(return_value=extraction())
    result.model = 'test-model'
    result.request.return_value = {'selections': [{'event_index': 0, 'place_index': 0,
                                                  'geonames_id': 1, 'evidence': 'in Erbil'}]}
    return result


class ResolverTests(unittest.TestCase):
    def test_supplemental_field_keeps_approximate_precision_and_local_identity(self):
        data = extraction()
        data['events'][0]['places'][0]['precision'] = 'site'
        candidate = dict(CANDIDATE, geonames_id=-1, feature_class='S', feature_code='GASF',
                         gazetteer_source='reviewed_supplement', coordinate_precision='approximate',
                         coordinate_note='Approximate field location.', source_url='https://example.org/field')
        resolver = model()
        resolver.request.return_value['selections'][0]['geonames_id'] = -1
        row = prepare_events({'text': TEXT}, data, lambda _: [candidate], resolver)[0]
        assessment = row['location_assessment']
        self.assertEqual(assessment['precision'], 'approximate')
        self.assertIsNone(assessment['geonames_id'])
        self.assertEqual(assessment['gazetteer_id'], -1)
        self.assertEqual(assessment['gazetteer_source'], 'reviewed_supplement')
        self.assertIn('Approximate field location.', assessment['note'])

    def test_public_notice_uses_explicit_state_before_candidate_cap(self):
        text = 'EIS No. 20260140, Draft, NOAA, WI,\nProposed Green Bay National Estuarine Research Reserve.'
        data = {'events': [{'summary': 'EPA announced a draft review.', 'evidence': text,
            'assertion': 'reported', 'time_status': 'current', 'places': [
                {'mention': 'Green Bay', 'evidence': text, 'role': 'event_site', 'precision': 'natural_feature'}]}]}
        candidate = dict(CANDIDATE, display_name='Green Bay, US', country_code='US',
                         feature_class='H', feature_code='BAY')
        resolver = model()
        resolver.request.return_value['selections'][0]['evidence'] = 'Green Bay'
        lookup = Mock(return_value=[candidate])
        row = prepare_events({'text': text}, data, lookup, resolver, public_updates=True)[0]
        lookup.assert_called_once_with('Green Bay, Wisconsin')
        self.assertEqual(row['location_assessment']['mention'], 'Green Bay')
        self.assertEqual(row['location_assessment']['resolution_status'], 'selected')

    def test_planned_government_activity_can_be_included_with_explicit_note(self):
        data = extraction()
        data['events'][0]['time_status'] = 'planned'
        row = prepare_events({'text': TEXT}, data, lambda _: [CANDIDATE], model(), include_planned=True)[0]
        self.assertEqual(row['location_assessment']['time_status'], 'planned')
        self.assertIn('approval or completion is not established', row['location_assessment']['note'])

    def test_qeshm_island_strike_resolves_natural_feature_not_same_named_city(self):
        text = "Tasnim: Two missiles have struck Iran's Qeshm Island."
        data = {'events': [{'summary': 'Missiles struck Qeshm Island', 'evidence': text,
                'assertion': 'reported', 'time_status': 'current', 'places': [
                    {'mention': 'Qeshm Island', 'evidence': 'Qeshm Island',
                     'role': 'event_site', 'precision': 'natural_feature'}]}]}
        validate_extraction(data, text)
        island = dict(CANDIDATE, display_name='Qeshm Island, IR', country_code='IR',
                      feature_class='T', feature_code='ISL', latitude=26.8, longitude=55.9)
        resolver = model()
        resolver.request.return_value['selections'][0]['evidence'] = 'Qeshm Island'
        row = prepare_events({'text': text}, data,
                             lambda _: [island, dict(CANDIDATE, geonames_id=2)], resolver)[0]
        self.assertEqual([row['latitude'], row['longitude']], [26.8, 55.9])
        self.assertEqual(row['location_assessment']['compatible_candidate_count'], 1)
        self.assertEqual(row['location_assessment']['precision'], 'natural_feature')
        self.assertIsNone(row['location_assessment']['percent'])

    def test_selected_city_is_a_representative_point_without_invented_confidence(self):
        row = prepare_events({'text': TEXT}, extraction(), lambda _: [CANDIDATE], model())[0]
        self.assertEqual([row['latitude'], row['longitude']], [36.19, 44.01])
        self.assertEqual(row['location_assessment']['precision'], 'city')
        self.assertIsNone(row['location_assessment']['percent'])
        self.assertFalse(row['location_assessment']['calibrated'])

    def test_unrelated_place_types_do_not_exhaust_candidate_limit(self):
        candidates = [CANDIDATE] + [dict(CANDIDATE, geonames_id=i + 2,
                      feature_class='S', feature_code='BLDG') for i in range(30)]
        resolver = model()
        row = prepare_events({'text': TEXT}, extraction(), lambda _: candidates, resolver)[0]
        self.assertEqual(row['latitude'], CANDIDATE['latitude'])
        assessment = row['location_assessment']
        self.assertEqual(assessment['candidate_count'], 31)
        self.assertEqual(assessment['compatible_candidate_count'], 1)
        self.assertEqual(assessment['resolution_status'], 'selected')

    def test_unresolved_reasons_distinguish_missing_type_and_ambiguity(self):
        for candidates, reason in [([], 'no_candidates'),
                ([dict(CANDIDATE, feature_code='BLDG')], 'incompatible_type'),
                ([dict(CANDIDATE, geonames_id=i) for i in range(26)], 'too_many_candidates')]:
            row = prepare_events({'text': TEXT}, extraction(), lambda _: candidates, model())[0]
            self.assertEqual(row['location_assessment']['resolution_status'], reason)

    def test_origins_denials_historical_and_planned_events_cannot_generate_pins(self):
        for field, value in [('assertion', 'denied'), ('time_status', 'historical'), ('time_status', 'planned')]:
            data = extraction()
            data['events'][0][field] = value
            lookup = Mock()
            self.assertEqual(prepare_events({'text': TEXT}, data, lookup, model()), [])
            lookup.assert_not_called()
        data = extraction()
        data['events'][0]['places'][0]['role'] = 'origin'
        self.assertEqual(prepare_events({'text': TEXT}, data, Mock(), model()), [])

    def test_approximate_area_and_facility_type_conflicts_remain_unmapped(self):
        for precision in ('approximate', 'site', 'administrative_area'):
            data = extraction()
            data['events'][0]['places'][0]['precision'] = precision
            row = prepare_events({'text': TEXT}, data, lambda _: [CANDIDATE], model())[0]
            self.assertIsNone(row['latitude'])
            self.assertIsNone(row['longitude'])

    def test_fabricated_ids_and_evidence_and_missing_selections_are_rejected(self):
        for response in [
            {'selections': []},
            {'selections': [{'event_index': 0, 'place_index': 0, 'geonames_id': 999, 'evidence': 'in Erbil'}]},
            {'selections': [{'event_index': 0, 'place_index': 0, 'geonames_id': 1, 'evidence': 'in Baghdad'}]},
        ]:
            resolver = model()
            resolver.request.return_value = response
            with self.assertRaises(ValueError):
                prepare_events({'text': TEXT}, extraction(), lambda _: [CANDIDATE], resolver)

    def test_missing_or_excessive_candidates_abstain_without_model_resolution(self):
        for candidates in ([], [dict(CANDIDATE, geonames_id=i) for i in range(26)]):
            resolver = model()
            row = prepare_events({'text': TEXT}, extraction(), lambda _: candidates, resolver)[0]
            self.assertIsNone(row['latitude'])
            resolver.request.assert_not_called()


class ConfigurationTests(unittest.TestCase):
    def test_failed_source_retry_uses_only_database_and_exits_after_queueing(self):
        db = Mock()
        source = uuid4()
        start = timestamp_with_offset('2026-11-18T00:00:00-05:00')
        end = timestamp_with_offset('2026-12-02T00:00:00-05:00')
        with patch.dict(os.environ, {'DATABASE_URL': 'postgresql://test:5432/test'}), \
                patch('psycopg.connect') as connect, \
                patch('scripts.location_worker.OpenAIExtractor') as extractor, \
                patch('scripts.location_worker.GeoNamesGeocoder') as geocoder, \
                patch('builtins.print'):
            connect.return_value.__enter__.return_value = db
            run(SimpleNamespace(retry_failed_source=source, from_time=start, until=end))
        db.execute.assert_called_once()
        query, params = db.execute.call_args.args
        self.assertEqual(params, (source, start, end))
        self.assertIn("j.status='failed'", query)
        self.assertIn('m.published_at >= %s and m.published_at < %s', query)
        extractor.assert_not_called()
        geocoder.assert_not_called()

    @patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'})
    def test_telegram_location_failure_retries_then_stops_at_attempt_limit(self):
        resolver = OpenAIExtractor('test-model')
        resolver.request = Mock(return_value={'location_name': 'Erbil, Iraq', 'granularity': 'city',
                                              'latitude': 36.19, 'longitude': None})
        db = Mock()
        for attempt, expected in [(1, 'queued'), (5, 'failed')]:
            db.execute.return_value.fetchone.return_value = {
                'message_id': uuid4(), 'revision': 1, 'text': TEXT, 'attempts': attempt,
                'media_type': None,
            }
            with patch('builtins.print'):
                self.assertTrue(process_one(db, resolver, Mock()))
            params = db.execute.call_args.args[1]
            self.assertEqual(params[0], expected)
            self.assertEqual(params[2], 60 * 2 ** (attempt - 1))

    @patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'})
    def test_telegram_job_saves_only_the_main_location(self):
        resolver = OpenAIExtractor('test-model')
        db = Mock()
        job = {'message_id': 1, 'text': TEXT, 'media_type': 'photo'}
        db.execute.return_value.fetchone.return_value = job
        for name, granularity, lat, lon in [
            ('Erbil, Iraq', 'city', 36.19, 44.01),
            ('Erbil, Iraq', 'city', None, None),
            (None, None, None, None),
        ]:
            with self.subTest(name=name, latitude=lat):
                resolver.request = Mock(return_value=dict(location_name=name, granularity=granularity,
                                                          latitude=lat, longitude=lon))
                geocode = Mock()
                with patch('scripts.location_worker.complete_job') as save, patch('builtins.print'):
                    self.assertTrue(process_one(db, resolver, geocode))
                self.assertEqual(resolver.request.call_args.args[:2], (f'Post:\n{TEXT}', TELEGRAM_LOCATION_SCHEMA))
                geocode.assert_not_called()
                rows = save.call_args.args[2]
                self.assertEqual(len(rows), int(name is not None))
                if name:
                    self.assertEqual((rows[0]['latitude'], rows[0]['longitude']), (lat, lon))
                    self.assertEqual(rows[0]['location_assessment']['precision'], granularity)
                    self.assertEqual(rows[0]['location_assessment']['mention'], name)

    def test_reprocessing_is_scoped_to_source_and_finished_jobs(self):
        db = Mock()
        source = uuid4()
        db.execute.return_value.rowcount = 7
        self.assertEqual(requeue_source(db, source), 7)
        query, params = db.execute.call_args.args
        self.assertEqual(params, (source,))
        self.assertIn('m.source_id=%s', query)
        self.assertIn("j.status in ('completed','failed')", query)

    def test_configuration_rejection_pauses_instead_of_failing_more_queued_messages(self):
        db = Mock()
        db.execute.return_value.fetchone.return_value = {'acquired': True}
        with patch.dict(os.environ, {'DATABASE_URL': 'postgresql://test:5432/test', 'OPENAI_MODEL': 'test-model'}), \
                patch('scripts.location_worker.OpenAIExtractor'), \
                patch('scripts.location_worker.GeoNamesGeocoder'), \
                patch('psycopg.connect') as connect, \
                patch('scripts.location_worker.process_one', side_effect=ConfigurationRejected) as process, \
                patch('scripts.location_worker.time.sleep', side_effect=KeyboardInterrupt) as sleep, \
                patch('builtins.print'):
            connect.return_value.__enter__.return_value = db
            with self.assertRaises(KeyboardInterrupt):
                run(SimpleNamespace(gazetteer='test.sqlite3', allow_test_gazetteer=True, once=False, limit=None))
        process.assert_called_once()
        sleep.assert_called_once_with(30)


@unittest.skipUnless(os.getenv('DATABASE_URL'), 'Requires migrated disposable PostgreSQL DATABASE_URL')
class WorkerIntegrationTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg.rows import dict_row
        self.db = psycopg.connect(os.environ['DATABASE_URL'], autocommit=True, row_factory=dict_row)
        self.owner = uuid4()
        self.db.execute('insert into auth.users(id) values (%s)', (self.owner,))
        self.map = self.db.execute("insert into public.maps(owner_id,name) values (%s,'Location test') returning id", (self.owner,)).fetchone()['id']
        self.source = self.db.execute("insert into public.sources(map_id,title,url) values (%s,'News','https://t.me/test_news') returning id", (self.map,)).fetchone()['id']
        self.message = self.db.execute("""insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
            values (%s,1,1,now(),%s,'https://t.me/test_news/1') returning id""", (self.source, TEXT)).fetchone()['id']

    def tearDown(self):
        self.db.execute('reset role')
        self.db.execute('delete from auth.users where id=%s', (self.owner,))
        self.db.close()

    def job(self):
        return self.db.execute('select * from public.location_jobs where message_id=%s', (self.message,)).fetchone()

    def test_processing_is_repeatable_and_unchanged_imports_do_not_requeue(self):
        resolver = Mock(return_value=dict(location_name='Erbil, Iraq', granularity='city',
                                          latitude=36.19, longitude=44.01), model='test-model')
        self.assertTrue(process_one(self.db, resolver, lambda _: [CANDIDATE]))
        self.assertEqual(self.job()['status'], 'completed')
        self.assertFalse(process_one(self.db, resolver, lambda _: [CANDIDATE]))
        self.db.execute('update public.messages set text=text where id=%s', (self.message,))
        self.assertEqual(self.job()['revision'], 1)
        self.assertEqual(self.job()['status'], 'completed')
        self.assertEqual(self.db.execute('select count(*) as n from public.events where message_id=%s', (self.message,)).fetchone()['n'], 1)
        resolver.assert_called_once()

    def test_public_update_includes_planned_activity_and_date_provenance(self):
        self.db.execute("update public.messages set media_type='public_update' where id=%s", (self.message,))
        resolver = model()
        data = extraction()
        data['events'][0]['time_status'] = 'planned'
        resolver.return_value = data
        process_one(self.db, resolver, lambda _: [CANDIDATE])
        assessment = self.db.execute('select location_assessment from public.events where message_id=%s', (self.message,)).fetchone()['location_assessment']
        self.assertEqual(assessment['time_status'], 'planned')
        self.assertEqual(assessment['date_basis'], 'publication_date')
        self.assertEqual(resolver.call_args.kwargs['date_basis'], 'publication_date')

    def test_edit_invalidates_old_events_and_blocks_inflight_stale_results(self):
        resolver = Mock(return_value=dict(location_name='Erbil, Iraq', granularity='city',
                                          latitude=36.19, longitude=44.01), model='test-model')
        process_one(self.db, resolver, lambda _: [CANDIDATE])
        self.db.execute('update public.messages set text=%s where id=%s', (TEXT + ' Updated.', self.message))
        self.assertEqual(self.db.execute('select count(*) as n from public.events where message_id=%s', (self.message,)).fetchone()['n'], 0)
        def edit_while_reading(text, **kwargs):
            self.db.execute('update public.messages set text=%s where id=%s', ('New evidence.', self.message))
            return dict(location_name='Erbil, Iraq', granularity='city', latitude=36.19, longitude=44.01)
        resolver.side_effect = edit_while_reading
        process_one(self.db, resolver, lambda _: [CANDIDATE])
        self.assertEqual(self.job()['status'], 'queued')
        self.assertEqual(self.job()['revision'], 3)
        self.assertEqual(self.db.execute('select count(*) as n from public.events where message_id=%s', (self.message,)).fetchone()['n'], 0)

    def test_deletion_during_extraction_does_not_resurrect_events(self):
        resolver = Mock(return_value=dict(location_name='Erbil, Iraq', granularity='city',
                                          latitude=36.19, longitude=44.01), model='test-model')
        def delete_while_reading(text, **kwargs):
            self.db.execute('delete from public.sources where id=%s', (self.source,))
            return dict(location_name='Erbil, Iraq', granularity='city', latitude=36.19, longitude=44.01)
        resolver.side_effect = delete_while_reading
        process_one(self.db, resolver, lambda _: [CANDIDATE])
        self.assertIsNone(self.job())

    def test_temporary_errors_retry_durably_and_stop_after_five_attempts(self):
        resolver = Mock(return_value=dict(location_name='Erbil, Iraq', granularity='city',
                                          latitude=36.19, longitude=44.01), model='test-model')
        resolver.side_effect = URLError('offline')
        for attempt in range(1, 6):
            process_one(self.db, resolver, Mock())
            self.assertEqual(self.job()['attempts'], attempt)
            self.assertEqual(self.job()['status'], 'queued' if attempt < 5 else 'failed')
            self.db.execute('update public.location_jobs set next_attempt_at=now() where message_id=%s', (self.message,))

    def test_public_reference_errors_retry_and_preserve_diagnostic(self):
        self.db.execute("update public.messages set media_type='public_update' where id=%s", (self.message,))
        resolver = model()
        resolver.side_effect = ValueError('Public evidence passage index is out of range')
        process_one(self.db, resolver, Mock())
        self.assertEqual(self.job()['status'], 'queued')
        self.assertIn('Public evidence passage index is out of range', self.job()['error'])
        self.db.execute('update public.location_jobs set next_attempt_at=now() where message_id=%s', (self.message,))
        resolver.side_effect = None
        process_one(self.db, resolver, lambda _: [CANDIDATE])
        self.assertEqual(self.job()['status'], 'completed')

    def test_job_progress_is_owner_scoped_and_browser_cannot_forge_status(self):
        import psycopg
        self.db.execute("select set_config('request.jwt.claim.sub',%s,false)", (str(self.owner),))
        self.db.execute('set role authenticated')
        self.assertEqual(self.db.execute('select count(*) as n from public.location_jobs').fetchone()['n'], 1)
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            self.db.execute("update public.location_jobs set status='completed'")
        self.db.execute("select set_config('request.jwt.claim.sub',%s,false)", (str(uuid4()),))
        self.assertEqual(self.db.execute('select count(*) as n from public.location_jobs').fetchone()['n'], 0)
        summary = self.db.execute('select public.location_job_summary(%s) as value', (self.source,)).fetchone()['value']
        self.assertEqual(sum(summary.values()), 0)
