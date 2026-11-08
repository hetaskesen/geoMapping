import json
import unittest
from unittest.mock import Mock, patch

from location_poc.llm import OpenAIExtractor, validate_extraction
from location_poc.public_extraction import extract_public, materialize, passages


def reference(**changes):
    event = {'summary': 'EPA announced a project review in Green Bay.',
             'passage_ids': [0], 'time_status': 'current', 'assertion': 'reported',
             'places': [{'passage_id': 0, 'first_word': 4, 'last_word': 5,
                         'role': 'event_site', 'precision': 'natural_feature'}]}
    event.update(changes)
    return {'events': [event]}


class PublicExtractionTests(unittest.TestCase):
    text = 'EPA announced availability for Green Bay, Wisconsin.\nComment deadline: December 21, 2026.'

    def test_quotes_and_mentions_are_copied_from_original_source(self):
        model = Mock()
        model.request.return_value = reference()
        result = extract_public(self.text, model, '2026-11-08')
        event = result['events'][0]
        self.assertEqual(event['places'][0]['mention'], 'Green Bay')
        self.assertEqual(event['evidence'], self.text)
        self.assertEqual(validate_extraction(result, self.text), result)
        self.assertIn('[4]Green [5]Bay,', json.loads(model.request.call_args.args[0])['passages'][0]['text'])

    def test_unicode_newlines_tables_and_repeated_whitespace_remain_verbatim(self):
        for separator in ['\n', '\n\n', '\t', '\u00a0', '   ']:
            text = 'EPA announced availability for Green' + separator + 'Bay, Wisconsin.'
            result = materialize(reference(), text, passages(text))
            self.assertEqual(result['events'][0]['places'][0]['mention'], 'Green' + separator + 'Bay')
            validate_extraction(result, text)

    def test_event_envelope_contains_each_referenced_place_passage(self):
        text = 'EPA announced a review.\n' + 'Background material. ' * 90 + '\nGreen Bay, Wisconsin.'
        source = passages(text)
        index = len(source) - 1
        words = [text[start:end] for start, end in source[index]['words']]
        start = words.index('Green')
        data = reference(places=[{'passage_id': index, 'first_word': start, 'last_word': start + 1,
                                  'role': 'event_site', 'precision': 'natural_feature'}])
        result = materialize(data, text, source)
        validate_extraction(result, text)
        self.assertIn('Green Bay', result['events'][0]['evidence'])

    def test_invalid_indices_regenerate_without_dropping_updates(self):
        model = Mock()
        model.request.side_effect = [reference(passage_ids=[999]), reference()]
        self.assertEqual(len(extract_public(self.text, model)['events']), 1)
        self.assertEqual(model.request.call_count, 2)
        model.request.side_effect = None
        model.request.return_value = reference(passage_ids=[999])
        with self.assertRaisesRegex(ValueError, 'out of range'):
            extract_public(self.text, model)
        self.assertEqual(model.request.call_count, 5)

    def test_negative_bool_and_out_of_range_word_references_are_rejected(self):
        for first, last in [(-1, 1), (True, 2), (4, 999), (5, 4)]:
            data = reference(places=[{'passage_id': 0, 'first_word': first, 'last_word': last,
                                      'role': 'event_site', 'precision': 'city'}])
            with self.assertRaises(ValueError):
                materialize(data, self.text, passages(self.text))

    @patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'})
    def test_only_public_updates_use_indexed_protocol(self):
        extractor = OpenAIExtractor('test-model')
        extractor.request = Mock(return_value=reference())
        result = extractor(self.text, published_at='2026-11-08', date_basis='publication_date')
        self.assertEqual(result['events'][0]['places'][0]['mention'], 'Green Bay')
        self.assertNotIn('evidence', extractor.request.call_args.args[1]['properties']['events']['items']['properties'])

    def test_passages_cover_long_documents_without_loss(self):
        text = ('A long project notice\n\n' * 1000) + 'Final project text.'
        source = passages(text)
        self.assertEqual(''.join(text[item['start']:item['end']] for item in source), text)
        self.assertTrue(all(item['end'] - item['start'] <= 1200 for item in source))


if __name__ == '__main__':
    unittest.main()
