"""Import an explicit worldwide production or country-subset test gazetteer."""
import argparse
from contextlib import closing
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import shutil
import tempfile
from datetime import datetime, timezone
import unicodedata
from urllib.request import urlopen
import zipfile


def normalize(text):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                            if not unicodedata.combining(c)).split())


def import_country(db, stream, progress=None):
    count = 0
    for line in stream:
        fields = line.rstrip("\n").split("\t")
        if len(fields) < 19:
            continue
        identifier, name, ascii_name, aliases, lat, lon, feature, code, country = fields[:9]
        db.execute("INSERT OR REPLACE INTO places VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (int(identifier), name, float(lat), float(lon), feature, code,
                    country, fields[10]))
        db.execute("DELETE FROM names WHERE place_id = ?", (int(identifier),))
        names = {normalize(value) for value in [name, ascii_name, *aliases.split(",")] if value}
        db.executemany("INSERT OR IGNORE INTO names VALUES (?, ?)",
                       [(value, int(identifier)) for value in names])
        count += 1
        if progress and count % 250000 == 0:
            progress(count)
    return count


def initialize(db):
    db.executescript("""CREATE TABLE IF NOT EXISTS places (
        id INTEGER PRIMARY KEY, name TEXT, latitude REAL, longitude REAL,
        feature TEXT, code TEXT, country TEXT, admin1 TEXT);
        CREATE TABLE IF NOT EXISTS names (name TEXT, place_id INTEGER, PRIMARY KEY(name, place_id));
        CREATE INDEX IF NOT EXISTS names_place ON names(place_id);
        CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT);""")


def import_archive(db, dataset):
    url = f"https://download.geonames.org/export/dump/{dataset}.zip"
    print(json.dumps({"stage": "downloading", "source": url}), flush=True)
    # Worldwide archives must not be buffered entirely in RAM. ZipFile needs
    # seekable input, so download to a temporary disk file before streaming rows.
    with tempfile.TemporaryFile() as payload:
        with urlopen(url, timeout=120) as response:
            shutil.copyfileobj(response, payload, length=1024 * 1024)
        payload.seek(0)
        with zipfile.ZipFile(payload) as archive:
            with archive.open(dataset + ".txt") as raw:
                with db:
                    count = import_country(db, io.TextIOWrapper(raw, encoding="utf-8"),
                        progress=lambda n: print(json.dumps({"stage": "importing", "places": n}), flush=True))
    print(json.dumps({"dataset": dataset, "places_imported": count, "source": url}), flush=True)
    return count


def build_database(path, countries=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Build a global snapshot separately. Failed downloads/imports leave the old
    # working gazetteer untouched; replacement also removes deleted source rows.
    staged = None
    if countries is None:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix="geonames-global-", suffix=".sqlite3", delete=False) as temporary:
            staged = Path(temporary.name)
    try:
        with closing(sqlite3.connect(staged or path)) as db:
            initialize(db)
            for dataset in countries or ["allCountries"]:
                import_archive(db, dataset)
            with db:
                db.execute("INSERT OR REPLACE INTO metadata VALUES ('coverage', ?)",
                           ("global" if countries is None else "country_subset",))
                db.execute("INSERT OR REPLACE INTO metadata VALUES ('imported_at', ?)",
                           (datetime.now(timezone.utc).isoformat(),))
        if staged:
            os.replace(staged, path)
    finally:
        if staged:
            staged.unlink(missing_ok=True)


class GeoNamesGeocoder:
    def __init__(self, path, country_codes=None):
        self.db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        self.db.row_factory = sqlite3.Row
        self.countries = [s.strip().upper() for s in country_codes.split(",")] if country_codes else []
        # Temporary overlay: preserve the read-only GeoNames snapshot and keep
        # reviewed additions across atomic worldwide dataset replacements.
        self.db.executescript("""CREATE TEMP TABLE supplemental_places (
            id INTEGER PRIMARY KEY, name TEXT, latitude REAL, longitude REAL,
            feature TEXT, code TEXT, country TEXT, admin1 TEXT);
            CREATE TEMP TABLE supplemental_names (name TEXT, place_id INTEGER,
                PRIMARY KEY(name, place_id));
""")
        self.supplements = {}
        catalog = json.loads(Path(__file__).with_name('reviewed_places.json').read_text())
        for entry in catalog['places']:
            identifier = entry['id']
            if type(identifier) is not int or identifier >= 0:
                raise ValueError('Supplemental places require stable negative local IDs')
            lat, lon = entry['latitude'], entry['longitude']
            if not (-90 <= lat <= 90 and -180 <= lon <= 180) or not entry['source_url'].startswith('https://'):
                raise ValueError('Invalid supplemental place coordinates or source')
            self.db.execute('INSERT INTO supplemental_places VALUES (?,?,?,?,?,?,?,?)',
                (identifier, entry['name'], lat, lon, entry['feature'], entry['code'],
                 entry['country'], entry['admin1']))
            self.supplements[identifier] = entry
            self.db.executemany('INSERT OR IGNORE INTO supplemental_names VALUES (?,?)',
                [(normalize(name), identifier) for name in [entry['name'], *entry['aliases']]])
        for entry in catalog['aliases']:
            # An alias must refer to a downloaded, type/country-checked record.
            target = self.db.execute('SELECT * FROM main.places WHERE id=?', (entry['geonames_id'],)).fetchone()
            if target and target['country'] == entry['country'] and target['code'] == entry['code']:
                self.db.executemany('INSERT OR IGNORE INTO supplemental_names VALUES (?,?)',
                    [(normalize(name), target['id']) for name in entry['names']])

    def close(self):
        self.db.close()

    def _lookup(self, query, parameters):
        # Query each indexed name table independently. Joining UNION views can
        # materialize the worldwide gazetteer and turn tiny lookups into scans.
        rows = []
        for places, names in [('main.places', 'main.names'),
                              ('main.places', 'supplemental_names'),
                              ('supplemental_places', 'supplemental_names')]:
            sql = query.replace('lookup_places', places).replace('lookup_names', names)
            rows.extend(self.db.execute(sql, parameters).fetchall())
        return list({tuple(row): row for row in rows}.values())

    def __call__(self, query):
        # Exact name lookup; do not turn an unmatched facility into a city point.
        parts = [normalize(p) for p in query.split(",")]
        # Treat a possessive as country context only when its owner is a
        # downloaded country name. Keep names such as "King's Island" intact.
        possessive = re.fullmatch(r"(.+?)[’']s\s+(.+)", parts[0]) if len(parts) == 1 else None
        if possessive:
            countries = self._lookup("""SELECT DISTINCT p.country FROM lookup_places p
                JOIN lookup_names n ON p.id = n.place_id WHERE n.name = ? AND p.code = 'PCLI'""",
                (possessive[1],))
            if countries:
                parts = [possessive[2], possessive[1]]
        rows = self._lookup("""SELECT DISTINCT p.* FROM lookup_places p
            JOIN lookup_names n ON p.id = n.place_id WHERE n.name = ? ORDER BY p.id""", (parts[0],))
        # Every explicit qualifier constrains the result. Our stored hierarchy
        # supports countries and ADM1 membership; lower levels must abstain
        # until their membership codes are available, never widen to a country.
        contexts = []
        for qualifier in parts[1:]:
            context_rows = self._lookup("""SELECT DISTINCT p.country,p.admin1,p.code FROM lookup_places p
                JOIN lookup_names n ON p.id = n.place_id WHERE n.name = ? AND (p.code = 'PCLI' OR p.code = 'ADM1')""",
                (qualifier,))
            if not context_rows:
                bare = re.sub(r'\s+(province|governorate|state|region)$', '', qualifier)
                if bare != qualifier:
                    context_rows = self._lookup("""SELECT DISTINCT p.country,p.admin1,p.code FROM lookup_places p
                        JOIN lookup_names n ON p.id = n.place_id WHERE n.name = ? AND p.code = 'ADM1'""",
                        (bare,))
            if not context_rows:
                return []
            contexts.append(context_rows)
        results = []
        for row in rows:
            if self.countries and row["country"] not in self.countries:
                continue
            if not all(any(row['country'] == parent['country'] and
                           (parent['code'] == 'PCLI' or row['admin1'] == parent['admin1'])
                           for parent in parents) for parents in contexts):
                continue
            supplement = self.supplements.get(row['id'])
            results.append({"display_name": f'{row["name"]}, {row["country"]}',
                            "latitude": row["latitude"], "longitude": row["longitude"],
                            "coordinates": [row["latitude"], row["longitude"]],
                            "geonames_id": row["id"], "feature_class": row["feature"],
                            "feature_code": row["code"], "country_code": row["country"],
                            "admin1_code": row["admin1"],
                            "source_url": supplement['source_url'] if supplement else f'https://www.geonames.org/{row["id"]}/',
                            **({'gazetteer_source': 'reviewed_supplement',
                                'coordinate_precision': supplement['coordinate_precision'],
                                'coordinate_note': supplement['note']} if supplement else {})})
        return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--global", dest="worldwide", action="store_true", help="Build worldwide production coverage")
    scope.add_argument("--countries", help="Comma-separated country codes for smaller test datasets")
    parser.add_argument("--database", help="Destination SQLite file; worldwide and test defaults use separate files")
    args = parser.parse_args()
    countries = [c.strip().upper() for c in args.countries.split(",")] if args.countries is not None else None
    if countries is not None and not all(re.fullmatch("[A-Z]{2}", c) for c in countries):
        parser.error("Country codes must be two letters")
    destination = args.database or (".telegram-data/geonames-worldwide.sqlite3" if args.worldwide else ".telegram-data/geonames.sqlite3")
    build_database(destination, countries)


if __name__ == "__main__":
    main()
