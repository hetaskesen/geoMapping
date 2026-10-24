import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock

from location_poc.pipeline import CachedGeocoder, PostalParser, process_message, telegram_messages


class PipelineTests(unittest.TestCase):
    def entity(self, text):
        return [{"text": text, "start": 0, "end": len(text), "label": "GPE"}]

    def test_preserves_message_and_lat_lon_order(self):
        message = {"text": "Erbil", "message_id": 42, "url": "https://t.me/example/42"}
        lookup = Mock(return_value=[{"coordinates": [36.19, 44.01]}])
        result = process_message(message, self.entity, lambda _: {"city": "erbil"}, lookup, "Iraq")
        self.assertEqual(result["message"], message)
        self.assertEqual(result["locations"][0]["coordinates"], [36.19, 44.01])
        lookup.assert_called_once_with("Erbil, Iraq")

    def test_ambiguous_and_missing_never_choose_a_point(self):
        for matches, status in [([], "not_found"),
                                ([{"coordinates": [1, 2]}, {"coordinates": [3, 4]}], "ambiguous")]:
            result = process_message({"text": "Springfield"}, self.entity,
                                     lambda _: {}, lambda _: matches)
            location = result["locations"][0]
            self.assertEqual(location["status"], status)
            self.assertIsNone(location["coordinates"])

    def test_no_location_makes_no_request(self):
        lookup = Mock()
        result = process_message({"text": "Good morning"}, lambda _: [], lambda _: {}, lookup)
        self.assertEqual(result["status"], "no_locations")
        lookup.assert_not_called()

    def test_failures_preserve_message_and_other_locations(self):
        def lookup(query):
            if query == "Erbil":
                raise TimeoutError("timeout")
            return []
        result = process_message({"text": "Erbil Duhok"},
                                 lambda _: self.entity("Erbil") + self.entity("Duhok"),
                                 lambda _: {}, lookup)
        self.assertEqual([x["status"] for x in result["locations"]],
                         ["geocode_error", "not_found"])
        result = process_message({"text": "Erbil"}, self.entity,
                                 Mock(side_effect=ValueError("parse failed")), Mock())
        self.assertEqual(result["locations"][0]["status"], "parse_error")

    def test_repeated_postal_components(self):
        parser = PostalParser.__new__(PostalParser)
        parser.parse = lambda _: [("first", "road"), ("second", "road")]
        self.assertEqual(parser("address"), {"road": ["first", "second"]})

    def test_cache_reuses_success_and_empty_but_not_errors(self):
        # Exercise real cache code while replacing only network transport.
        with tempfile.TemporaryDirectory() as directory:
            geocoder = CachedGeocoder.__new__(CachedGeocoder)
            geocoder.domain, geocoder.country_codes = "example.test", "iq"
            geocoder.db = sqlite3.connect(Path(directory) / "cache.sqlite3")
            geocoder.db.execute("CREATE TABLE geocodes (key TEXT PRIMARY KEY, result TEXT)")
            match = Mock(latitude=36.19, longitude=44.01, address="Erbil, Iraq", raw={})
            geocoder.lookup = Mock(return_value=[match])
            self.assertEqual(geocoder("Erbil"), geocoder("Erbil"))
            self.assertEqual(geocoder.lookup.call_count, 1)
            geocoder.lookup.return_value = []
            self.assertEqual(geocoder("Unknown"), [])
            self.assertEqual(geocoder("Unknown"), [])
            self.assertEqual(geocoder.lookup.call_count, 2)
            geocoder.lookup.side_effect = TimeoutError()
            for _ in range(2):
                with self.assertRaises(TimeoutError):
                    geocoder("Retry")
            self.assertEqual(geocoder.lookup.call_count, 4)
            geocoder.close()

    def test_read_only_pilot_input_and_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pilot.sqlite3"
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE messages (channel_id, message_id, date, text, url, edit_date)")
                db.executemany("INSERT INTO messages VALUES (1, ?, ?, ?, '', NULL)",
                               [(1, "2026-01-01", "old"), (2, "2026-01-02", "new")])
            messages = list(telegram_messages(path, 1))
            self.assertEqual(messages[0]["text"], "new")
            self.assertEqual(len(messages), 1)
            self.assertEqual(json.loads(json.dumps(messages))[0]["message_id"], 2)

    def test_photon_properties_and_query_options(self):
        geocoder = CachedGeocoder.__new__(CachedGeocoder)
        geocoder.provider, geocoder.domain, geocoder.country_codes = "photon", "example.test", None
        geocoder.db = sqlite3.connect(":memory:")
        geocoder.db.execute("CREATE TABLE geocodes (key TEXT PRIMARY KEY, result TEXT)")
        geocoder.lookup = Mock(return_value=[Mock(latitude=36.19, longitude=44.01,
            address="Erbil, Iraq", raw={"properties": {"osm_id": 123, "osm_type": "N", "city": "Erbil"}})])
        result = geocoder("Erbil")
        self.assertEqual(result[0]["osm_id"], 123)
        self.assertEqual(result[0]["address"]["city"], "Erbil")
        geocoder.lookup.assert_called_once_with("Erbil", exactly_one=False, limit=3)
        geocoder.close()


if __name__ == "__main__":
    unittest.main()
