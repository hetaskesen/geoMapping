"""Download country GeoNames dumps and resolve exact/alternate names offline."""
import argparse
import io
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
from urllib.request import urlopen
import zipfile


def normalize(text):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                            if not unicodedata.combining(c)).split())


def import_country(db, stream):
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
    return count


class GeoNamesGeocoder:
    def __init__(self, path, country_codes=None):
        self.db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        self.db.row_factory = sqlite3.Row
        self.countries = [s.strip().upper() for s in country_codes.split(",")] if country_codes else []

    def close(self):
        self.db.close()

    def __call__(self, query):
        # Exact name lookup; do not turn an unmatched facility into a city point.
        parts = [normalize(p) for p in query.split(",")]
        rows = self.db.execute("""SELECT DISTINCT p.* FROM places p
            JOIN names n ON p.id = n.place_id WHERE n.name = ? ORDER BY p.id""", (parts[0],)).fetchall()
        context_ids = None
        if len(parts) > 1:
            context_rows = self.db.execute("""SELECT DISTINCT p.country FROM places p
                JOIN names n ON p.id = n.place_id WHERE n.name = ? AND p.code = 'PCLI'""",
                (parts[-1],)).fetchall()
            context_ids = {r["country"] for r in context_rows}
            if not context_ids:
                # Unsupported context must not be silently ignored.
                raise ValueError("GeoNames --context must be a country name in the downloaded data")
        results = []
        for row in rows:
            if self.countries and row["country"] not in self.countries:
                continue
            if context_ids is not None and row["country"] not in context_ids:
                continue
            results.append({"display_name": f'{row["name"]}, {row["country"]}',
                            "latitude": row["latitude"], "longitude": row["longitude"],
                            "coordinates": [row["latitude"], row["longitude"]],
                            "geonames_id": row["id"], "feature_class": row["feature"],
                            "feature_code": row["code"], "country_code": row["country"],
                            "source_url": f'https://www.geonames.org/{row["id"]}/'})
        return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--countries", default="IQ,SY,TR,SA,IR")
    parser.add_argument("--database", default=".telegram-data/geonames.sqlite3")
    args = parser.parse_args()
    countries = [c.strip().upper() for c in args.countries.split(",")]
    if not all(re.fullmatch("[A-Z]{2}", c) for c in countries):
        parser.error("Country codes must be two letters")
    Path(args.database).parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(args.database) as db:
        db.executescript("""CREATE TABLE IF NOT EXISTS places (
            id INTEGER PRIMARY KEY, name TEXT, latitude REAL, longitude REAL,
            feature TEXT, code TEXT, country TEXT, admin1 TEXT);
            CREATE TABLE IF NOT EXISTS names (name TEXT, place_id INTEGER, PRIMARY KEY(name, place_id));
            CREATE INDEX IF NOT EXISTS names_place ON names(place_id);""")
        for country in countries:
            url = f"https://download.geonames.org/export/dump/{country}.zip"
            with urlopen(url, timeout=60) as response:
                payload = response.read()
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                with archive.open(country + ".txt") as raw:
                    with db:
                        count = import_country(db, io.TextIOWrapper(raw, encoding="utf-8"))
            print(json.dumps({"country": country, "places_imported": count, "source": url}), flush=True)


if __name__ == "__main__":
    main()
