import json
import unittest
from unittest.mock import Mock, patch

from location_poc.llm import OpenAIExtractor, analyze, validate_extraction


class LLMTests(unittest.TestCase):
    text = "Forces from Erbil attacked a village near Duhok."

    def extraction(self):
        return {"events": [{"summary": "Reported attack near Duhok", "evidence": self.text,
                            "time_status": "unknown", "assertion": "reported", "places": [
                                {"mention": "Erbil", "evidence": "from Erbil", "role": "origin", "precision": "city"},
                                {"mention": "Duhok", "evidence": "near Duhok", "role": "event_site", "precision": "approximate"}]}]}

    def test_preserves_roles_without_selecting_incident_coordinates(self):
        lookup = Mock(return_value=[{"geonames_id": 1, "coordinates": [36, 44]}])
        result = analyze({"text": self.text, "message_id": 3}, lambda _: self.extraction(), lookup)
        places = result["events"][0]["places"]
        self.assertEqual([p["role"] for p in places], ["origin", "event_site"])
        self.assertEqual(places[1]["precision"], "approximate")
        self.assertTrue(all(p["coordinates"] is None for p in places))
        self.assertTrue(result["review_required"])
        self.assertEqual(result["message"]["message_id"], 3)

    def test_rejects_fabricated_quotes_categories_and_coordinates(self):
        for field, value in [("evidence", "in Baghdad"), ("mention", "Baghdad"),
                             ("role", "certain"), ("coordinates", [1, 2])]:
            data = self.extraction()
            data["events"][0]["places"][0][field] = value
            lookup = Mock()
            with self.assertRaises(ValueError):
                analyze({"text": self.text}, lambda _: data, lookup)
            lookup.assert_not_called()

    def test_ambiguous_missing_and_no_event(self):
        for candidates, status in [([], "not_found"), ([{}, {}], "ambiguous")]:
            result = analyze({"text": self.text}, lambda _: self.extraction(), lambda _: candidates)
            self.assertEqual(result["events"][0]["places"][0]["status"], status)
        lookup = Mock()
        analyze({"text": "Morning"}, lambda _: {"events": []}, lookup)
        lookup.assert_not_called()

    def test_event_evidence_must_exist_in_source(self):
        data = self.extraction()
        data["events"][0]["evidence"] = "invented event"
        with self.assertRaises(ValueError):
            validate_extraction(data, self.text)

    @patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key'})
    def test_invalid_nested_evidence_is_regenerated_once_and_revalidated(self):
        invalid = self.extraction()
        invalid['events'][0]['evidence'] = 'attacked a village near Duhok.'
        extractor = OpenAIExtractor('test-model')
        extractor.request = Mock(side_effect=[invalid, self.extraction()])
        self.assertEqual(extractor(self.text), self.extraction())
        self.assertEqual(extractor.request.call_count, 2)
        self.assertEqual(extractor.request.call_args.args[0], self.text)
        self.assertIn('previous extraction failed validation', extractor.request.call_args.args[2])

        extractor.request = Mock(return_value=invalid)
        with self.assertRaisesRegex(ValueError, 'Place evidence is not grounded'):
            extractor(self.text)
        self.assertEqual(extractor.request.call_count, 2)

    @patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"})
    @patch("location_poc.llm.urlopen")
    def test_transport_schema_and_fail_closed_responses(self, transport):
        response = {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(self.extraction())}]}]}
        transport.return_value.__enter__.return_value.read.return_value = json.dumps(response).encode()
        self.assertEqual(OpenAIExtractor("test-model")(self.text), self.extraction())
        payload = json.loads(transport.call_args.args[0].data)
        self.assertFalse(payload["store"])
        self.assertTrue(payload["text"]["format"]["strict"])
        for invalid in [{"status": "incomplete"}, {"status": "completed", "output": []},
                        {"status": "completed", "output": [{"type": "message", "content": [
                            {"type": "refusal", "refusal": "declined"}]}]}]:
            transport.return_value.__enter__.return_value.read.return_value = json.dumps(invalid).encode()
            with self.assertRaises(ValueError):
                OpenAIExtractor("test-model")(self.text)


if __name__ == "__main__":
    unittest.main()
