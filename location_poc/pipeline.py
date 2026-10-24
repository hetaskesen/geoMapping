"""Local NER/address parsing with cached, sequential Nominatim lookups."""
import json
import math
import re
from pathlib import Path
import sqlite3


class SpacyExtractor:
    def __init__(self, model="en_core_web_sm"):
        import spacy
        self.nlp = spacy.load(model)

    def __call__(self, text):
        # Offsets always refer to the original message, including Unicode text.
        return [{"text": ent.text, "start": ent.start_char, "end": ent.end_char,
                 "label": ent.label_}
                for ent in self.nlp(text).ents if ent.label_ in {"GPE", "LOC", "FAC"}]


class PostalParser:
    def __init__(self):
        from postal.parser import parse_address
        self.parse = parse_address

    def __call__(self, text):
        fields = {}
        for value, label in self.parse(text):
            # Keep repeated libpostal components rather than silently losing them.
            if label in fields:
                old = fields[label]
                fields[label] = (old if isinstance(old, list) else [old]) + [value]
            else:
                fields[label] = value
        return fields


class CachedGeocoder:
    def __init__(self, cache_path, user_agent, domain="nominatim.openstreetmap.org",
                 country_codes=None, provider="nominatim"):
        from geopy.extra.rate_limiter import RateLimiter
        from geopy.geocoders import Nominatim, Photon
        self.provider = provider
        self.domain = domain
        self.country_codes = country_codes
        Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(cache_path)
        self.db.execute("CREATE TABLE IF NOT EXISTS geocodes (key TEXT PRIMARY KEY, result TEXT)")
        locator_class = Photon if provider == "photon" else Nominatim
        locator = locator_class(user_agent=user_agent, domain=domain, timeout=15)
        self.lookup = RateLimiter(locator.geocode, min_delay_seconds=1.1,
                                  max_retries=0, swallow_exceptions=False)

    def close(self):
        self.db.close()

    def __call__(self, query):
        provider = getattr(self, "provider", "nominatim")
        key = json.dumps([provider, self.domain, self.country_codes, query], ensure_ascii=False)
        row = self.db.execute("SELECT result FROM geocodes WHERE key = ?", (key,)).fetchone()
        if row:
            return json.loads(row[0])
        options = {"exactly_one": False, "limit": 3}
        if provider == "nominatim":
            options["addressdetails"] = True
        if self.country_codes:
            options["country_codes"] = self.country_codes
        matches = self.lookup(query, **options) or []
        results = []
        for match in matches:
            lat, lon = float(match.latitude), float(match.longitude)
            if not (math.isfinite(lat) and math.isfinite(lon)
                    and -90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("Geocoder returned invalid coordinates")
            raw = match.raw.get("properties", {}) if provider == "photon" else match.raw
            results.append({"display_name": match.address, "latitude": lat,
                            "longitude": lon, "coordinates": [lat, lon],
                            "osm_type": raw.get("osm_type"),
                            "osm_id": raw.get("osm_id"),
                            "address": raw if provider == "photon" else raw.get("address", {})})
        # Empty matches are cached; service failures are not.
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO geocodes VALUES (?, ?)",
                            (key, json.dumps(results, ensure_ascii=False)))
        return results


def process_message(message, extract, parse, geocode, context=None):
    result = {"message": dict(message), "locations": [],
              "attribution": "© OpenStreetMap contributors (ODbL)",
              "coordinate_order": "latitude, longitude"}
    entities = extract(message.get("text") or "")
    for entity in entities:
        location = {**entity, "address": {}, "query": entity["text"],
                    "coordinates": None, "candidates": [], "status": "pending"}
        text = message.get("text") or ""
        start, end = entity["start"], entity["end"]
        # Keep the paragraph as evidence for human event/parent-place review.
        left = text.rfind("\n\n", 0, start)
        right = text.find("\n\n", end)
        location["context_text"] = text[0 if left < 0 else left + 2:
                                        len(text) if right < 0 else right]
        before, after = text[max(0, start - 45):start], text[end:end + 20]
        relation = re.search(r"\b(near|from|toward|towards|in|at|of)\s+(?:the\s+)?$", before, re.I)
        location["relation_hint"] = relation.group(1).lower() if relation else None
        if re.match(r"[-–](?:backed|affiliated)", after, re.I):
            location["relation_hint"] = "affiliation"
        try:
            location["address"] = parse(entity["text"])
        except Exception as error:
            location.update(status="parse_error", error=str(error))
            result["locations"].append(location)
            continue
        # Use the original entity rather than dropping components unsupported by
        # Nominatim's structured query format. Context is explicit, never inferred.
        if context:
            location["query"] += ", " + context
        try:
            candidates = geocode(location["query"])
            location["candidates"] = candidates
            if len(candidates) == 1:
                location.update(status="matched", coordinates=candidates[0]["coordinates"])
            elif candidates:
                location["status"] = "ambiguous"
            else:
                location["status"] = "not_found"
        except Exception as error:
            location.update(status="geocode_error", error=str(error))
        result["locations"].append(location)
    result["status"] = "processed" if entities else "no_locations"
    return result


def telegram_messages(path, limit):
    """Read the existing pilot database without changing it or loading raw JSON."""
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    db.row_factory = sqlite3.Row
    try:
        rows = db.execute("""SELECT channel_id, message_id, date, text, url, edit_date
                             FROM messages ORDER BY date DESC, channel_id, message_id DESC LIMIT ?""",
                          (limit,))
        for row in rows:
            yield dict(row)
    finally:
        db.close()
