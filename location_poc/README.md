# Telegram → locations → coordinates POC

For the deployable Supabase event writer, see [production setup](PRODUCTION.md).
Local experiments below remain available with small geographic test datasets.

For the experimental LLM event/role extractor and side-by-side spaCy comparison,
see [LLM experiment](LLM_EXPERIMENT.md). This is a separate review workflow;
it does not publish incident coordinates.

## Confidence scores and broader cases

Each location also emits `location_assessment` for the map UI: the current-event
evidence percentage, `calibrated: false`, a conservative precision label, and
explanatory notes. It contains no invented boundary or uncertainty radius.
See [map display and storage](../supabase/README.md#location-confidence-and-map-precision).
The POC remains separate from event storage; this metadata is not automatically
uploaded. Pipeline coordinates are latitude/longitude; GeoJSON and the map use
longitude/latitude.

Every CLI output includes a message `confidence.percent` and per-location
`coordinate_match_percent` and `current_event_location_percent`, plus reasons.
These are **heuristic evidence scores, not measured likelihoods**; all include
`calibrated: false` and a version. The message score is the strongest selected
current-event location score, not the probability that every location is right.
Without a selected coordinate the score is null (unassessed), not 0%.

The initial scoring rules in `confidence.py` award 60 points for a single selected
lookup match, 10 for an exact GeoNames name/alias, and 10 for explicit parent-country
agreement. A description/feature mismatch subtracts 30. Event evidence is checked
in the mention's sentence: an event word allows up to 55 points, and an `in`, `at`,
or `near` relation allows the coordinate score. Unknown roles are capped at 35;
background/affiliation at 10; comparative notes at 20; origins/destinations at 25; historical references at
15; denial/uncertainty at 25. These initial weights are design choices, not learned
from data. Every output still requires review. Sentence splitting and keyword
checks are intentionally simple and can miss negation or link the wrong event.

Useful improvements to evaluate on unseen messages:

- Expand alternate names/transliterations using reviewed GeoNames IDs; avoid
  assigning coordinates from an unverified spelling substitution.
- Separate villages/cities/provinces and facilities; preserve a location's
  precision (a city centroid is not an airport or incident coordinate).
- Extract parent relationships beyond possessives, including `village in region
  of province`, with country/admin-area checks and candidate ranking.
- Handle multiple events, actor locations, origins/destinations, historical
  comparisons, hypothetical plans, denials, and quotations independently.
- Add multilingual NER and compare it against the current dictionary approach
  on Kurdish, Arabic, Turkish, and mixed-language messages.
- Treat captionless media and OCR/transcription as a separate input stage;
  the current text-only pipeline cannot extract locations from images/videos.
- Resolve `here`, `nearby`, and replies only using identified preceding-message
  evidence; do not assume every channel post belongs to one region.

To turn scores into likelihoods, label a representative sample with the correct
place ID, location role, precision, and whether each chosen coordinate is correct.
Use separate training/calibration/test sets split by time and event (reposts of
one event must stay together). Assess extraction recall, resolution accuracy,
abstention rate, and score calibration separately. Fit a calibrator on held-out
labels and check reliability by language/place type before presenting values as
probabilities. See [probability calibration](https://scikit-learn.org/stable/modules/calibration.html).

## Regional dictionary + offline GeoNames experiment

Inspection of the newest 40 saved messages found specific place mentions that
the small English model missed. `--regional` adds exact token phrases from that
sample (see `regional.py`) and preserves the method for each extraction. It is
a small seed vocabulary, not a complete gazetteer or a trained model.

GeoNames offers a worldwide dump with canonical and alternate names,
coordinates, and feature types under CC BY 4.0. See the
[source and license](https://www.geonames.org/about.html). Download once:

```sh
.venv/bin/python -m location_poc.gazetteer --countries IQ,SY,TR,SA,IR
.venv/bin/python -m location_poc --regional --geocoder geonames --skip-postal \
  --limit 40 --output .telegram-data/regional-test.jsonl
```

The second command is entirely offline, uses no API key, and does not send
messages or place names to a service. Exact canonical/alternate-name lookup
normalizes case and diacritics, retaining all candidates and their GeoNames IDs.
It does not substitute a city point for a missing airport/base/village. Coverage
depends on the selected dataset. Local tests use a small country subset; production
uses the complete worldwide dataset. Imports require an explicit `--countries`
or `--global` choice, preventing accidental worldwide downloads during testing.
`--country-codes` optionally restricts lookup results and should be omitted
for global retrieval; geographic context belongs in candidate resolution.
The local default stays `.telegram-data/geonames.sqlite3`. To prepare production:

```sh
.venv/bin/python -m location_poc.gazetteer --global
```

This creates `.telegram-data/geonames-worldwide.sqlite3` separately. The extraction
CLIs accept `GEONAMES_DATABASE` as their default path, with `--gazetteer` overriding
it. In production, provision the global file on persistent server storage, set
`GEONAMES_DATABASE` to its absolute path, and omit `--country-codes`. Local tests
need neither the global file nor this environment variable. To build directly on
server storage, use `--global --database /YOUR/PERSISTENT/DIRECTORY/geonames.sqlite3`.
Stop/restart extraction readers after an atomic dataset replacement so they open
the new snapshot. Do not rebuild the global dataset on each worker start. The
Telegram message-import worker does not yet use the gazetteer; this setting is
for the extraction CLIs and their future production worker integration.

The worldwide import uses `allCountries.zip`, streams downloads to disk, and
builds a replacement database before swapping it in; a failed global rebuild
preserves the previous production database. Allow multiple GB of disk space and time for
the full import. Coverage metadata is written only on successful completion.
This imports the names/aliases supplied in the main dump, not the separate
language-tagged `alternateNamesV2` dataset. Worldwide coverage does not guarantee
every facility, informal name, or transliteration is present. GeoNames supplies
points, not the area boundaries needed for shading.
`--context` supports a country name found in the dataset.

Each mention includes `context_text` (its paragraph) and a simple `relation_hint`
such as `near`, `from`, `toward`, or `affiliation`. These are lexical clues, not
event classification. With `--regional --geocoder geonames`, an explicit
possessive such as `Duhok’s Badinan` constrains the child to the parent's country
only when all parent candidates agree on that country. Conflicting candidates
remain in `rejected_candidates`, with `context_conflict` and null coordinates.
Other parent relationships are not yet resolved automatically. Output always
requires review; `historical_marker` only checks an explicit `Archives:` prefix.
Birthplaces, headquarters, political references, and historical comparisons
must not become current incident pins just because they have coordinates.

Examples from inspection:

| Message | Small English model | Regional dictionary adds |
| --- | --- | --- |
| 33300, logging report | Badinan | Duhok, Berwari Bala, Gire Biye, Serzer |
| 33296, deforestation | Berwari Bala, Duhok, Afrin, plus broader mentions | Kesta |
| 33281, district mayor | Incorrect candidates: The New Region, Yazidi | Nineveh, Sinjar |
| 33280, airport explosion | No places | Taftanaz Airport, Idlib |
| 33279, arrests | No places | Hasakah |

The dictionary was built from these examples, so these improvements are **not
held-out accuracy measurements**. Test future messages separately. Misclassified
spaCy entities remain visible; an exact gazetteer lookup usually leaves them
unresolved. Unresolved names may indicate missing data, a spelling variant, or
a false positive. They do not prove that a place does not exist.

## Quick first test with Photon

Docker is optional. To test extraction and coordinates without installing the
large native libpostal library, run these commands from the repository root:

```sh
.venv/bin/python -m pip install -r location_poc/requirements-light.txt
.venv/bin/python -m spacy download en_core_web_sm
.venv/bin/python -m location_poc --geocoder photon --skip-postal \
  --text 'Reports from Erbil, Iraq.' --user-agent 'geomapping-poc/0.1'
```

This explicitly skips address parsing: `address` is `{}` and `models.parser` is
`skipped`. After full installation below, omit `--skip-postal` to include libpostal.
Test five existing Telegram messages with:

```sh
.venv/bin/python -m location_poc --geocoder photon --skip-postal \
  --database .telegram-data/kurdish-front-news.sqlite3 --limit 5 \
  --user-agent 'geomapping-poc/0.1' --output .telegram-data/photon-test.jsonl
```

Open the JSONL file in your editor. Check that entity offsets match the message,
that candidate display names match its geographic context, and that coordinates
refer to the intended place. `ambiguous` means review candidates; `no_locations`
means spaCy detected no place; `geocode_error` means the lookup failed.
The short sentence `Reports from Erbil.` was missed by the small English model
in a live test; `Reports from Erbil, Iraq.` detected both place mentions. This
shows why testing the actual channel text matters.
Coordinates are latitude first; Mapbox expects longitude first when adding pins.

Photon's [public demo](https://github.com/komoot/photon#demo-server) allows reasonable
usage but may throttle or ban extensive traffic and has no availability guarantee.
Use small manual batches, one process at a time; recurring imports need your own
host via `--domain`. Photon uses different query parameters: `--country-codes`
is supported only for Nominatim in this POC. `--context` works with either provider.

This command reads the SQLite output of `scripts/pull_telegram.py`, runs **spaCy
NER → libpostal/pypostal → geopy/Nominatim**, and writes one JSON object per message.
It can also process `--text`. Extraction and address parsing run locally; only
the detected place text plus explicit `--context` goes to the geocoder.
It does not require Telegram credentials again or change the input database.
It does not yet write events to Supabase/the local API or add pins to React.

## Setup

The Python binding is installed as `postal`, not `pypostal`. First install the
native C library and its model data following the
[official pypostal instructions](https://github.com/openvenues/pypostal#installation).
This requires build tools and several GB of disk space. Then, from the repo root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r location_poc/requirements.txt
.venv/bin/python -m spacy download en_core_web_sm
```

Alternatively, the Dockerfile installs both the native library and Python models:

```sh
docker build -f location_poc/Dockerfile -t geomapping-locations .
docker run --rm geomapping-locations \
  --text 'Reports from Erbil.' --context Iraq --country-codes iq \
  --user-agent 'geomapping-poc/0.1 (your-real-contact@example.com)'
```

Replace the example contact with your own. For database input, mount the existing
`.telegram-data` directory at `/app/.telegram-data` (the cache needs write access).
Use one container/process at a time so that the rate limit applies to all requests.

## Run against pulled Telegram messages

```sh
.venv/bin/python -m location_poc \
  --database .telegram-data/kurdish-front-news.sqlite3 --limit 10 \
  --country-codes iq,sy,tr \
  --user-agent 'geomapping-poc/0.1 (your-real-contact@example.com)' \
  --output .telegram-data/locations.jsonl
```

Output files must be new, to avoid overwriting previous results. Omit `--output`
to print to the terminal. `--context Iraq` appends Iraq to every extracted entity;
only use it when that context is known. Country codes filter matches and can
exclude legitimate mentions of other countries. Neither option is inferred from
the channel name. `--model` selects another installed spaCy pipeline.

Illustrative output shape (coordinates below are an example, not a live result):

```json
{
  "message": {"text": "Reports from Erbil.", "message_id": 42, "url": "https://t.me/example/42"},
  "locations": [{
    "text": "Erbil", "start": 13, "end": 18, "label": "GPE",
    "address": {"city": "erbil"}, "query": "Erbil, Iraq",
    "status": "matched", "coordinates": [36.19, 44.01],
    "candidates": [{"display_name": "Erbil, Iraq", "latitude": 36.19,
                    "longitude": 44.01, "coordinates": [36.19, 44.01]}]
  }],
  "coordinate_order": "latitude, longitude",
  "attribution": "© OpenStreetMap contributors (ODbL)"
}
```

Each location retains its original character offsets, libpostal fields (such as
`road`, `house_number`, `city`, `country`), search query, and up to three candidate
results including OSM IDs. Repeated address field labels become lists.
No matches produce `not_found`; multiple candidates produce `ambiguous` with
null coordinates; parser/network failures remain attached to the location.
Messages without detected entities produce `no_locations`.

A single result means one search candidate, **not verified event location**.
Place mentions can describe origins, destinations, or background context. City
coordinates represent the place, not an exact incident position. Human review
is needed before publishing. Geopy is a geocoding client, not an ML model.

## Limits and geocoding policy

The [public Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)
permits limited, one-time, single-machine batches, requires an identifying user
agent and attribution, and caps aggregate traffic at one request per second.
This POC uses a 1.1-second interval, persistent caching (including no matches),
one worker, and a maximum of 50 input messages per public-service run. Do not run
copies concurrently or automate repeated public-service batches. Do not submit
personal/confidential location text. For recurring Telegram processing use your
own Nominatim instance with `--domain your-nominatim-host`; public-service jobs
running regularly or longer than a day require at most four requests per minute.

The default English spaCy model recognizes `GPE`, `LOC`, and `FAC` entities.
It can miss street addresses, small villages, transliterations, Kurdish, Arabic,
and Turkish mentions. Libpostal parses an extracted span; it cannot recover an
address that NER missed or invent its surrounding city. Benchmark representative
channel messages before choosing a larger/language-specific model or substituting
GLiNER through the extractor interface in `pipeline.py`. Adjacent entities are
currently separate mentions, not automatically combined into one address.

## Verification

```sh
python3 -m unittest location_poc.test_pipeline -v
```

Tests use mocked NER/parser/network results and real SQLite storage to verify
message preservation, ambiguity, failures, caching, and read-only Telegram input.
They do not measure model accuracy or prove live geocoding. Run the `--text`
example after installing models for a live smoke test.
