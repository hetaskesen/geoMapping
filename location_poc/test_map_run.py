import copy
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from location_poc.evaluate import load_labels
from location_poc.map_run import (prepare_semantic_rows, preview_summary,
                                  publish_one, reusable_results, main, VERSION,
                                  validate_preview_result, validate_saved_run)


class SavedMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {r['message_id']: r for r in load_labels()['records']}

    def model(self, evidence, identifier=1):
        model = Mock()
        model.model = 'test-resolver'
        model.request.return_value = {'selections': [{'event_index': 0, 'place_index': 0,
            'geonames_id': identifier, 'evidence': evidence}]}
        return model

    def rows(self, identifier, geocode=None, model=None, include_planned=False):
        record = self.records[identifier]
        return prepare_semantic_rows(record, record['expected'], geocode or Mock(return_value=[]),
                                     model or self.model(record['text']), include_planned)

    def preview_result(self):
        record = self.records[224832]
        result = {k: record[k] for k in ('message_id', 'text', 'text_sha256', 'published_at')}
        result.update(status='ok', rows=self.rows(224832))
        return result

    def test_island_lookup_uses_normalized_name_and_preserves_original_evidence(self):
        candidate = {'geonames_id': 1, 'display_name': 'Qeshm Island, IR', 'feature_class': 'T',
                     'feature_code': 'ISL', 'latitude': 26.8, 'longitude': 55.9,
                     'source_url': 'https://www.geonames.org/1/'}
        record = self.records[224832]
        lookup = Mock(return_value=[candidate])
        model = self.model('Qeshm Island')
        row = self.rows(224832, lookup, model)[0]
        lookup.assert_called_once_with('Qeshm Island')
        self.assertEqual([row['latitude'], row['longitude']], [26.8, 55.9])
        assessment = row['location_assessment']
        self.assertEqual(assessment['mention'], "Iran's Qeshm Island")
        self.assertEqual(assessment['event_evidence'], record['expected']['events'][0]['evidence'])
        self.assertEqual(assessment['geographic_role'], 'event_site')
        self.assertIsNone(assessment['percent'])

    def test_country_scope_maps_as_uncertain_representative_not_precise_site(self):
        candidate = {'geonames_id': 1, 'feature_code': 'PCLI', 'feature_class': 'A',
                     'latitude': 32, 'longitude': 53, 'source_url': 'https://www.geonames.org/1/'}
        row = self.rows(224835, Mock(return_value=[candidate]), self.model('Iran'))[0]
        self.assertEqual(row['latitude'], 32)
        self.assertEqual(row['location_assessment']['precision'], 'country')
        self.assertEqual(row['location_assessment']['geographic_role'], 'affected_area')

    def test_no_geography_is_retained_without_actor_or_subject_markers(self):
        prediction = copy.deepcopy(self.records[224875]['expected'])
        prediction['events'][0]['places'] = [{'mention': 'Kurdistan Region',
            'lookup_name': 'Kurdistan Region', 'role': 'subject_area', 'precision': 'administrative_area'}]
        lookup = Mock()
        rows = prepare_semantic_rows(self.records[224875], prediction, lookup, self.model('test'))
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]['latitude'])
        self.assertEqual(rows[0]['location_assessment']['resolution_status'], 'no_geography')
        lookup.assert_not_called()
        self.assertEqual(self.rows(224858)[0]['location_assessment']['resolution_status'], 'no_geography')

    def test_statements_and_plans_do_not_become_current_incidents(self):
        self.assertEqual(self.rows(233826), [])
        self.assertEqual(self.rows(224900), [])
        self.assertEqual(len(self.rows(224900, include_planned=True)), 1)

    def test_approximate_site_cannot_be_promoted_to_city_coordinates(self):
        candidate = {'geonames_id': 1, 'feature_code': 'PPLA', 'feature_class': 'P',
                     'latitude': 36, 'longitude': 44}
        model = self.model('Erbil')
        rows = self.rows(224883, Mock(return_value=[candidate]), model)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row['latitude'] is None for row in rows))
        model.request.assert_not_called()

    def test_saved_capture_checks_ids_hashes_and_partial_status_before_resolution(self):
        labels = load_labels()
        record = self.records[224832]
        captured = {'message_id': 224832, 'status': 'ok', 'text_sha256': record['text_sha256'],
                    'prediction': record['expected']}
        run = {'engine': 'semantic', 'benchmark_version': labels['version'], 'results': [captured]}
        self.assertIn(224832, validate_saved_run(labels, run))
        captured['status'] = 'partial'
        with self.assertRaisesRegex(ValueError, 'not fully validated'):
            validate_saved_run(labels, run)
        captured['status'] = 'ok'
        captured['text_sha256'] = 'edited'
        with self.assertRaisesRegex(ValueError, 'source text mismatch'):
            validate_saved_run(labels, run)

    def test_publish_skips_changed_source_and_running_job_without_deleting_events(self):
        for text, job, outcome in [('edited', None, 'source_changed'),
                                   (self.records[224832]['text'], {'status': 'running'}, 'worker_busy')]:
            result = self.preview_result()
            db = MagicMock()
            db.execute.return_value.fetchone.side_effect = [
                {'text': text, 'published_at': datetime.fromisoformat(result['published_at'])}, job]
            self.assertEqual(publish_one(db, uuid4(), result), outcome)
            self.assertFalse(any('delete from' in call.args[0] for call in db.execute.call_args_list))

    def test_publish_is_source_scoped_and_replaces_rows_in_one_transaction(self):
        result = self.preview_result()
        source = uuid4()
        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [
            {'text': result['text'], 'published_at': datetime.fromisoformat(result['published_at'])},
            {'status': 'completed'}]
        self.assertEqual(publish_one(db, source, result), 'published')
        calls = db.execute.call_args_list
        self.assertIn('source_id=%s', calls[0].args[0])
        self.assertEqual(calls[0].args[1], (224832, source))
        self.assertIn('for update', calls[0].args[0])
        self.assertTrue(any('delete from public.events' in call.args[0] for call in calls))
        self.assertTrue(any('revision=revision+1' in call.args[0] for call in calls))
        db.transaction.return_value.__enter__.assert_called_once()

    def test_preview_validation_rejects_partial_coordinate_pair_and_modified_text(self):
        result = self.preview_result()
        result['rows'][0]['latitude'] = 40
        with self.assertRaisesRegex(ValueError, 'coordinate pair'):
            validate_preview_result(result)
        result['rows'][0]['latitude'] = None
        result['text'] += ' edited'
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            validate_preview_result(result)

    def test_summary_separates_overlapping_reports_and_unresolved_rows(self):
        result = self.preview_result()
        row = result['rows'][0]
        mapped = copy.deepcopy(row)
        mapped.update(latitude=32, longitude=53)
        mapped['location_assessment']['resolution_status'] = 'selected'
        result['rows'] = [mapped, mapped, row]
        counts = preview_summary({'results': [result]})
        self.assertEqual(counts['mapped_reports'], 2)
        self.assertEqual(counts['distinct_positions'], 1)
        self.assertEqual(counts['unmapped_reports'], 1)

    def test_resume_only_resolves_failed_messages_and_preserves_successful_rows(self):
        labels = load_labels()
        run = {'engine': 'semantic', 'model': 'test', 'benchmark_version': labels['version'],
               'results': [{'message_id': identifier, 'status': 'ok',
                            'text_sha256': self.records[identifier]['text_sha256'],
                            'prediction': self.records[identifier]['expected']} for identifier in (224832, 224858)]}
        failed = {k: self.records[224858][k] for k in ('message_id', 'text', 'text_sha256', 'published_at')}
        failed.update(status='error', error='unsupported context')
        preview = {'version': VERSION, 'extraction_model': 'test', 'resolution_model': 'test',
                   'include_planned': False, 'results': [self.preview_result(), failed]}
        self.assertEqual(set(reusable_results(preview, run, self.records, 'test', False)), {224832})
        with self.assertRaisesRegex(ValueError, 'policy differs'):
            reusable_results(preview, run, self.records, 'different', False)
        with tempfile.TemporaryDirectory() as directory:
            capture, previous, output = [Path(directory) / name for name in ('capture.json', 'previous.json', 'output.json')]
            capture.write_text(json.dumps(run))
            previous.write_text(json.dumps(preview))
            with patch('sys.argv', ['map_run', 'resolve', '--input', str(capture), '--resume', str(previous),
                                   '--output', str(output), '--model', 'test', '--gazetteer', 'test.sqlite3']), \
                    patch('location_poc.map_run.GeoNamesGeocoder'), \
                    patch('location_poc.map_run.OpenAIExtractor'), \
                    patch('location_poc.map_run.prepare_semantic_rows', return_value=[]) as resolve, \
                    patch('builtins.print'):
                main()
            resolve.assert_called_once()
            self.assertEqual(resolve.call_args.args[0]['message_id'], 224858)
            saved = json.loads(output.read_text())
            self.assertEqual(saved['results'][0], preview['results'][0])
            self.assertEqual(saved['results'][1]['status'], 'ok')


if __name__ == '__main__':
    unittest.main()
