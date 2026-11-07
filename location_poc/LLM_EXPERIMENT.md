# Event extraction experiment

This CLI remains an offline-output comparison tool. The separate
[production worker](PRODUCTION.md) performs candidate selection and Supabase writes.

This first stage compares an LLM's event interpretation with the existing spaCy
place extractor. It is an experiment, not an accuracy claim or an event importer.
It uses the OpenAI Responses API with strict structured output:
https://developers.openai.com/api/docs/guides/structured-outputs

## Run a small comparison

Use an existing Python environment with the light requirements and spaCy model
installed (see README.md). Prepare the GeoNames database using the existing
gazetteer command if it is not already present:

```sh
.venv/bin/python -m location_poc.gazetteer --countries IQ,SY,TR,SA,IR
```

Set `OPENAI_API_KEY` securely in your shell environment, and set `OPENAI_MODEL`
to a model available in your account that supports structured outputs. Do not
commit credentials. No new Python dependencies are needed for the LLM adapter.

```sh
.venv/bin/python -m location_poc.llm --model "$OPENAI_MODEL" \
  --text 'Forces from Erbil attacked a village near Duhok.' \
  --compare --output .telegram-data/llm-example-v1.jsonl

.venv/bin/python -m location_poc.llm --model "$OPENAI_MODEL" \
  --database .telegram-data/kurdish-front-news.sqlite3 --limit 5 \
  --compare --output .telegram-data/llm-comparison-v1.jsonl
```

Each message's full text is sent to OpenAI and incurs API usage. The request uses
`store: false`; this does not imply zero provider retention. Gazetteer queries run
locally. Output files are created exclusively, preserving existing experiments.
A failed run may leave completed records in its output file; use a new filename
for another run. The CLI stops on extraction failure rather than silently falling
back. It does not retry API requests automatically.

Each record contains events, exact supporting quotes, temporal/assertion labels,
place roles, and geographic candidates. Unsupported quotes and unexpected fields
are rejected. Summaries and role decisions still need human checking. Repeated
mentions are preserved as text evidence; numeric offsets are not inferred.

All extracted place coordinates remain null, including unique gazetteer matches:
finding a city record does not establish the incident site. Candidate records
contain the gazetteer's latitude/longitude coordinates and IDs. The `baseline`
field retains the existing pipeline output, which may select a unique match;
it is included for comparison only. Neither output is uploaded to the map.

## Review before adding candidate selection

Start with 30–50 representative messages across languages, ambiguous names,
multiple events, historical reports, denials, origins and destinations. Label the
events, exact place mentions, roles, expected GeoNames IDs (or unresolved), and
supported geographic precision. Keep future evaluation messages separate from
the examples used to adjust prompts; group reposts of an event together.

Compare missed/extra events, missed/extra mentions, wrong roles, whether the right
place appears in candidates, and incorrect precision. Output differences alone
are not an accuracy metric. This version supports inspection, not automatic
scoring against a labeled dataset. The next stage is a labeled evaluation runner,
followed by candidate selection using explicit geographic context. Do not convert
model certainty or candidate counts into accuracy percentages.

Run offline regression checks with:

```sh
python3 -m unittest discover -s location_poc -p 'test_*.py'
```
