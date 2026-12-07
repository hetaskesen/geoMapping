import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from location_poc.llm import OpenAIExtractor, TELEGRAM_LOCATION_SCHEMA, main, validate_extraction, validate_telegram_location


class LLMTests(unittest.TestCase):
    text = "Forces from Erbil attacked a village near Duhok."

    def extraction(self):
        return {"events": [{"summary": "Reported attack near Duhok", "evidence": self.text,
                            "time_status": "unknown", "assertion": "reported", "places": [
                                {"mention": "Erbil", "evidence": "from Erbil", "role": "origin", "precision": "city"},
                                {"mention": "Duhok", "evidence": "near Duhok", "role": "event_site", "precision": "approximate"}]}]}

    def test_rejects_invalid_telegram_location_results(self):
        location = dict(location_name="Duhok, Iraq", latitude=36.86, longitude=43, granularity="city")
        for change in [dict(latitude=None), dict(latitude=91), dict(latitude=True),
                       dict(longitude=float("nan")), dict(granularity="village"),
                       dict(location_name=" "), dict(location_name=None), dict(extra="field")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_telegram_location({**location, **change})

    def test_event_evidence_must_exist_in_source(self):
        data = self.extraction()
        data["events"][0]["evidence"] = "invented event"
        with self.assertRaises(ValueError):
            validate_extraction(data, self.text)

    @patch("location_poc.llm.OpenAIExtractor")
    def test_cli_writes_exactly_the_four_fields_including_nulls(self, extractor):
        location = dict.fromkeys(("location_name", "latitude", "longitude", "granularity"))
        extractor.return_value.return_value = location
        with TemporaryDirectory() as folder:
            output = Path(folder) / "locations.jsonl"
            with patch("sys.argv", ["llm", "--text", self.text, "--model", "test", "--output", str(output)]):
                main()
            self.assertEqual(output.read_text().splitlines(), [json.dumps(location)])
        extractor.return_value.assert_called_once_with(self.text)

    @patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"})
    @patch("location_poc.llm.urlopen")
    def test_transport_schema_and_fail_closed_responses(self, transport):
        location = dict(location_name="Duhok, Iraq", latitude=None, longitude=None, granularity="city")
        response = {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(location)}]}]}
        transport.return_value.__enter__.return_value.read.return_value = json.dumps(response).encode()
        self.assertEqual(OpenAIExtractor("test-model")(self.text), location)
        payload = json.loads(transport.call_args.args[0].data)
        self.assertEqual(payload["input"], f"Post:\n{self.text}")
        self.assertEqual(payload["text"]["format"]["schema"], TELEGRAM_LOCATION_SCHEMA)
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
