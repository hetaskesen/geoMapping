import io
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from location_poc.gazetteer import GeoNamesGeocoder, build_database, import_country, initialize, main, normalize
from location_poc.context import check_parent_context


class GazetteerTests(unittest.TestCase):
    def test_reviewed_supplement_preserves_ambiguity_and_country_context(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'places.sqlite3'
            with sqlite3.connect(path) as db:
                initialize(db)
                db.executemany('INSERT INTO places VALUES (?,?,?,?,?,?,?,?)', [
                    (1, 'Iraq', 33, 44, 'A', 'PCLI', 'IQ', ''),
                    (2, 'Sudan', 14, 36, 'A', 'PCLI', 'SD', ''),
                    (3, 'Khor Mor', 14, 36, 'H', 'STMI', 'SD', ''),
                    (165509, 'Ras al Ayn', 36.85, 40.07, 'P', 'PPLA2', 'SY', '01')])
                db.executemany('INSERT INTO names VALUES (?,?)',
                               [('iraq', 1), ('sudan', 2), ('khor mor', 3)])
            with closing(GeoNamesGeocoder(path)) as geocoder:
                self.assertEqual(len(geocoder('Khor Mor')), 2)
                field = geocoder('Khormor, Iraq')[0]
                self.assertEqual(field['feature_code'], 'GASF')
                self.assertEqual(field['coordinate_precision'], 'approximate')
                self.assertNotIn('geonames.org', field['source_url'])
                self.assertEqual(geocoder('Khormor, Sudan'), [])
                self.assertEqual(geocoder('Khormor, unknown province'), [])
                self.assertEqual(geocoder('Serê Kaniyê')[0]['geonames_id'], 165509)
            with closing(GeoNamesGeocoder(path, 'SY')) as geocoder:
                self.assertEqual(geocoder('Khormor'), [])
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM places').fetchone()[0], 4)

    def test_test_and_production_commands_use_separate_destinations(self):
        with patch('sys.argv', ['gazetteer', '--countries', 'IQ,SY']), patch('location_poc.gazetteer.build_database') as build:
            main()
            build.assert_called_once_with('.telegram-data/geonames.sqlite3', ['IQ', 'SY'])
        with patch('sys.argv', ['gazetteer', '--global']), patch('location_poc.gazetteer.build_database') as build:
            main()
            build.assert_called_once_with('.telegram-data/geonames-worldwide.sqlite3', None)
        with patch('sys.argv', ['gazetteer']), patch('sys.stderr', new_callable=io.StringIO):
            with self.assertRaises(SystemExit):
                main()

    def test_worldwide_default_replaces_subset_and_preserves_foreign_aliases(self):
        def row(identifier, name, aliases, country):
            return '\t'.join([str(identifier), name, name, aliases, '1', '2', 'P', 'PPL',
                              country, '', '01', '', '', '', '0', '', '', '', '2026-01-01']) + '\n'
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, 'w') as archive:
            archive.writestr('allCountries.txt', row(1, 'Kyiv', 'Київ', 'UA')
                            + row(2, 'Kinshasa', '', 'CD') + row(3, 'Erbil', 'هەولێر', 'IQ'))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'places.sqlite3'
            path.write_bytes(b'old snapshot')
            with patch('location_poc.gazetteer.urlopen', return_value=io.BytesIO(payload.getvalue())) as download, patch('builtins.print'):
                build_database(path)
            self.assertTrue(download.call_args.args[0].endswith('/allCountries.zip'))
            geocoder = GeoNamesGeocoder(path)
            self.assertEqual(geocoder('Київ')[0]['country_code'], 'UA')
            self.assertEqual(geocoder('Kinshasa')[0]['country_code'], 'CD')
            self.assertEqual(geocoder('هەولێر')[0]['country_code'], 'IQ')
            geocoder.close()
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("select value from metadata where key='coverage'").fetchone()[0], 'global')

    def test_failed_global_rebuild_keeps_previous_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'places.sqlite3'
            path.write_bytes(b'working snapshot')
            with patch('location_poc.gazetteer.urlopen', side_effect=OSError('offline')), patch('builtins.print'):
                with self.assertRaises(OSError):
                    build_database(path)
            self.assertEqual(path.read_bytes(), b'working snapshot')
            self.assertEqual(list(Path(directory).glob('geonames-global-*')), [])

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
                                              line(3, "Iraq", "", "IQ", "PCLI") +
                                              line(4, "King's Island", "", "IQ", "ISL")))
            geocoder = GeoNamesGeocoder(path)
            self.assertEqual(len(geocoder("Example")), 2)
            self.assertEqual(geocoder("Alias")[0]["geonames_id"], 1)
            self.assertEqual(len(geocoder("Example, Iraq")), 1)
            for query in ("Iraq's Example", 'Iraq’s Example'):
                self.assertEqual([c['geonames_id'] for c in geocoder(query)], [1])
            self.assertEqual(geocoder("King's Island")[0]['geonames_id'], 4)
            self.assertEqual(geocoder("Iraq's Unknown"), [])
            self.assertEqual(geocoder("Unknown"), [])
            self.assertEqual(geocoder("Example, unsupported-context"), [])
            geocoder.close()
            geocoder = GeoNamesGeocoder(path, "sy")
            self.assertEqual(geocoder("Example")[0]["country_code"], "SY")
            self.assertEqual(geocoder("Iraq's Example"), [])
            geocoder.close()

    def test_diacritic_normalization(self):
        self.assertEqual(normalize("İstanbul"), "istanbul")
        self.assertEqual(normalize(" Rimêlan "), "rimelan")

    def test_country_and_administrative_qualifiers_are_all_enforced(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'places.sqlite3'
            with sqlite3.connect(path) as db:
                initialize(db)
                for identifier, name, code, country, admin1 in [
                        (1, 'Tallu', 'PPL', 'IQ', '21'),
                        (2, 'Tallu', 'PPL', 'IQ', '11'),
                        (3, 'Tallu', 'PPL', 'SY', '01'),
                        (4, 'Halabja', 'ADM1', 'IQ', '21'),
                        (5, 'Iraq', 'PCLI', 'IQ', ''),
                        (6, 'Syria', 'PCLI', 'SY', ''),
                        (7, 'Local District', 'ADM2', 'IQ', '21')]:
                    db.execute('insert into places values (?,?,?,?,?,?,?,?)',
                               (identifier, name, 1, 2, 'A' if code.startswith(('ADM', 'PCLI')) else 'P',
                                code, country, admin1))
                    db.execute('insert into names values (?,?)', (normalize(name), identifier))
            geocoder = GeoNamesGeocoder(path)
            try:
                for query in ('Tallu, Halabja', 'Tallu, Halabja Province', 'Tallu, Halabja Governorate, Iraq'):
                    self.assertEqual([c['geonames_id'] for c in geocoder(query)], [1])
                self.assertEqual(geocoder('Tallu, Halabja, Syria'), [])
                self.assertEqual(geocoder('Tallu, Local District, Iraq'), [])
                self.assertEqual(geocoder('Tallu, Unknown Province, Iraq'), [])
            finally:
                geocoder.close()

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
