import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from location_poc.evaluate import (align_source_quote, capture_one, context_for, load_labels,
                                   revalidate_run, score, summary, validate_result,
                                   validate_semantic_response, write_new)


class EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.labels = load_labels()

    def subset(self, *ids):
        labels = copy.deepcopy(self.labels)
        labels['records'] = [r for r in labels['records'] if r['message_id'] in ids]
        return labels

    def prediction(self, record):
        return {'message_id': record['message_id'], 'text_sha256': record['text_sha256'],
                'status': 'ok', 'prediction': copy.deepcopy(record['expected'])}

    def test_all_77_annotations_have_valid_quotes_offsets_and_links(self):
        self.assertEqual(len(self.labels['records']), 77)
        self.assertEqual(summary(self.labels)['expected_developments'], 70)
        self.assertEqual(sum(r['expected']['post_kind'] == 'media' for r in self.labels['records']), 6)

    def test_same_evidence_wrong_type_is_matched_and_scored_as_wrong_classification(self):
        labels = self.subset(224832)
        predicted = self.prediction(labels['records'][0])
        predicted['prediction']['events'][0]['event_type'] = 'meeting'
        report = score(labels, {'results': [predicted]})
        self.assertEqual(report['event_recall'], 1)
        self.assertEqual(report['dimensions']['event_type']['accuracy'], 0)
        self.assertEqual(report['dimensions']['role']['accuracy'], 1)

    def test_extra_and_missing_events_are_not_hidden_by_classification_accuracy(self):
        labels = self.subset(224832, 224869)
        attack, editorial = labels['records']
        missed = self.prediction(attack)
        missed['prediction']['events'] = []
        extra = self.prediction(editorial)
        extra['prediction']['events'] = [{'evidence': editorial['text'], 'places': []}]
        report = score(labels, {'results': [missed, extra]})
        self.assertEqual(report['event_recall'], 0)
        self.assertEqual(report['event_precision'], 0)
        self.assertEqual(report['details'][0]['missed_events'], ['224832:1'])
        self.assertEqual(report['details'][1]['extra_event_indices'], [0])

    def test_partial_duplicate_unknown_and_stale_runs_are_rejected(self):
        record = self.labels['records'][0]
        predicted = self.prediction(record)
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            score(self.labels, {'results': [predicted]})
        partial = score(self.labels, {'results': [predicted]}, allow_partial=True)
        self.assertEqual(partial['posts_scored'], 1)
        self.assertEqual(len(partial['omitted_post_ids']), 76)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            score(self.labels, {'results': [predicted, predicted]}, allow_partial=True)
        predicted['message_id'] = -1
        with self.assertRaisesRegex(ValueError, 'Unknown'):
            score(self.labels, {'results': [predicted]}, allow_partial=True)
        predicted['message_id'] = record['message_id']
        predicted['text_sha256'] = 'stale'
        with self.assertRaisesRegex(ValueError, 'different source'):
            score(self.labels, {'results': [predicted]}, allow_partial=True)

    def test_merged_two_site_report_matches_at_most_one_expected_event(self):
        labels = self.subset(224883)
        record = labels['records'][0]
        predicted = self.prediction(record)
        predicted['prediction']['events'] = [dict(predicted['prediction']['events'][0], evidence=record['text'])]
        report = score(labels, {'results': [predicted]})
        self.assertEqual(report['event_recall'], 0.5)
        self.assertEqual(len(report['details'][0]['missed_events']), 1)

    def test_production_missing_taxonomy_is_unavailable_and_resolution_error_preserves_extraction(self):
        labels = self.subset(224832)
        record = labels['records'][0]
        event = copy.deepcopy(record['expected']['events'][0])
        event['summary'] = 'Reported island attack'
        for key in ('key', 'evidence_span', 'event_type', 'topic', 'kind'):
            event.pop(key)
        for place in event['places']:
            for key in ('span', 'lookup_name'):
                place.pop(key)
            place['evidence'] = event['evidence']
        model = Mock(return_value={'events': [event]})
        model.model = 'test'
        request = model.request
        result = capture_one(record, labels['records'], 'production', model,
                             Mock(side_effect=ValueError('lookup failed')))
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['raw_extraction']['events'], [event])
        self.assertEqual(result['trace'][0]['stage'], 'gazetteer')
        self.assertIs(model.request, request)
        report = score(labels, {'results': [result]})
        self.assertEqual(report['event_recall'], 1)
        self.assertIsNone(report['dimensions']['topic']['accuracy'])
        self.assertEqual(report['dimensions']['topic']['unavailable'], 1)
        self.assertEqual(report['totals']['stage_errors'], 1)

    def test_semantic_requests_include_reply_context_but_no_expected_labels(self):
        record = self.subset(224831)['records'][0]
        response = copy.deepcopy(record['expected'])
        model = Mock()
        model.request.return_value = response
        result = capture_one(record, self.labels['records'], 'semantic', model)
        self.assertEqual(result['status'], 'ok')
        payload = json.loads(model.request.call_args.args[0])
        self.assertEqual(set(payload), {'text', 'published_at', 'context'})
        self.assertEqual(payload['context'][0]['telegram_message_id'], 33891)
        self.assertNotIn('expected', payload)
        self.assertNotIn('lookup_name', payload)

    def test_context_does_not_borrow_unrelated_neighbor_posts(self):
        record = self.subset(224835)['records'][0]
        self.assertEqual(context_for(record, self.labels['records']), [])

    def test_quote_alignment_preserves_actual_source_and_rejects_changed_words(self):
        source = 'Thousands of Syrian\u00a0 troops are set to deploy.'
        aligned = align_source_quote('"Thousands of Syrian troops are set to deploy."', source)
        self.assertEqual(aligned[0], source)
        self.assertEqual(aligned[1], [0, len(source)])
        self.assertEqual(set(aligned[2]), {'quote_wrapper', 'unicode_whitespace'})
        self.assertIsNone(align_source_quote('Thousands of Syrian troops have deployed.', source))

    def test_context_event_is_quarantined_without_losing_current_post_events(self):
        record = self.subset(224883)['records'][0]
        response = copy.deepcopy(record['expected'])
        for event in response['events']:
            event['evidence'] = '"' + event['evidence'] + '"'
        other = self.subset(224894)['records'][0]
        response['events'].append(copy.deepcopy(other['expected']['events'][0]))
        original = copy.deepcopy(response)
        prediction, issues, repairs = validate_semantic_response(
            response, record, context_for(record, self.labels['records']))
        self.assertEqual(len(prediction['events']), 2)
        self.assertEqual(issues[0]['code'], 'context_only_event')
        self.assertEqual(issues[0]['context_message_ids'], [other['telegram_message_id']])
        self.assertEqual(len(repairs), 2)
        self.assertEqual(response, original)

    def test_invalid_event_does_not_discard_valid_sibling_and_is_visible_in_score(self):
        labels = self.subset(234876)
        record = labels['records'][0]
        response = copy.deepcopy(record['expected'])
        response['events'][0]['evidence'] = 'A fabricated deployment quote'
        captured = self.prediction(record)
        captured.update(status='error', error='previous strict validation failed', raw_extraction=response)
        run = {'engine': 'semantic', 'results': [captured]}
        revised = revalidate_run(labels, run)
        result = revised['results'][0]
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(len(result['prediction']['events']), 1)
        self.assertEqual(result['validation_issues'][0]['code'], 'unsupported_evidence')
        self.assertEqual(run['results'][0]['status'], 'error')
        report = score(labels, revised)
        self.assertEqual(report['totals']['partial_posts'], 1)
        self.assertEqual(report['totals']['rejected_events'], 1)
        self.assertEqual(report['event_recall'], 0.5)

    def test_observed_pilot_recovers_source_formatting_without_accepting_context_incident(self):
        path = Path(__file__).with_name('evaluation') / 'kfn_pilot_observed.json'
        observed = json.loads(path.read_text())
        revised = revalidate_run(self.labels, observed)
        report = score(self.labels, revised, allow_partial=True)
        self.assertEqual(report['totals']['matched_events'], 7)
        self.assertEqual(report['totals']['predicted_events'], 10)
        self.assertEqual(report['totals']['format_repairs'], 3)
        self.assertEqual(report['totals']['stage_errors'], 0)
        attacks = next(r for r in revised['results'] if r['message_id'] == 224883)
        self.assertEqual(attacks['validation_issues'][0]['code'], 'context_only_event')
        self.assertEqual(len(attacks['prediction']['events']), 2)
        # Validation repairs must never silently relabel semantic mistakes.
        self.assertEqual(attacks['prediction']['events'][0]['event_type'], 'air_activity')
        self.assertEqual(observed['results'][3]['status'], 'error')

    def test_invalid_evidence_and_overwriting_previous_runs_are_rejected(self):
        record = self.labels['records'][0]
        data = copy.deepcopy(record['expected'])
        data['events'][0]['evidence'] = 'fabricated quote'
        with self.assertRaisesRegex(ValueError, 'source quote'):
            validate_result(data, record['text'])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'run.json'
            write_new(path, {'first': True})
            with self.assertRaises(FileExistsError):
                write_new(path, {'replacement': True})
            self.assertEqual(json.loads(path.read_text()), {'first': True})


if __name__ == '__main__':
    unittest.main()
