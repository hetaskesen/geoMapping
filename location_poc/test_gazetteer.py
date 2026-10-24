import io
from pathlib import Path
import sqlite3
import tempfile
import unittest

from location_poc.gazetteer import GeoNamesGeocoder, import_country, normalize
from location_poc.context import check_parent_context


class GazetteerTests(unittest.TestCase):
    def test_alternate_names_country_filters_and_ambiguity(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "places.sqlite3"
            with sqlite3.connect(path) as db:
                db.executescript("""CREATE TABLE places(id INTEGER PRIMARY KEY, name,
                    latitude, longitude, feature, code, country, admin1);
                    CREATE TABLE names(name, place_id, PRIMARY KEY(name, place_id));""")
                def line(identifier, name, aliases, country, code="PPL"):
                    return "\t".join([str(identifier), name, name, aliases, "1", "2", "P", code,
                                     country, "", "01", "", "", "", "0", "", "", "", "2026-01-01"]) + "\n"
                import_country(db, io.StringIO(line(1, "Example", "Alias", "IQ") +
                                              line(2, "Example", "", "SY") +
                                              line(3, "Iraq", "", "IQ", "PCLI")))
            geocoder = GeoNamesGeocoder(path)
            self.assertEqual(len(geocoder("Example")), 2)
            self.assertEqual(geocoder("Alias")[0]["geonames_id"], 1)
            self.assertEqual(len(geocoder("Example, Iraq")), 1)
            self.assertEqual(geocoder("Unknown"), [])
            with self.assertRaises(ValueError):
                geocoder("Example, unsupported-context")
            geocoder.close()
            geocoder = GeoNamesGeocoder(path, "sy")
            self.assertEqual(geocoder("Example")[0]["country_code"], "SY")
            geocoder.close()

    def test_diacritic_normalization(self):
        self.assertEqual(normalize("İstanbul"), "istanbul")
        self.assertEqual(normalize(" Rimêlan "), "rimelan")

    def test_explicit_parent_rejects_wrong_country(self):
        wrong = {"country_code": "TR", "coordinates": [1, 2]}
        result = {"message": {"text": "Duhok’s Badinan region"}, "locations": [
            {"text": "Duhok", "start": 0, "end": 5,
             "candidates": [{"country_code": "IQ"}], "status": "ambiguous"},
            {"text": "Badinan", "start": 8, "end": 15,
             "candidates": [wrong], "coordinates": [1, 2], "status": "matched"}]}
        check_parent_context(result)
        child = result["locations"][1]
        self.assertEqual(child["status"], "context_conflict")
        self.assertIsNone(child["coordinates"])
        self.assertEqual(child["rejected_candidates"], [wrong])
