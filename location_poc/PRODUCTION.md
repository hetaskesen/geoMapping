# Production: Telegram reports to map locations

One Render worker service runs both Telegram retrieval and location extraction.
The existing `python scripts/telegram_worker.py` command automatically enables
both when `OPENAI_API_KEY`, `OPENAI_MODEL`, and `GEONAMES_DATABASE` are set.
Independent child processes preserve separate queues, database locks, and retry
behavior. Extraction needs no spaCy or libpostal.

## Deploy in this order

1. Apply all pending Supabase migrations, including
   `20261031000000_location_assessment.sql` and
   `20261106000000_location_jobs.sql`. The second queues existing messages and
   automatically queues new/edited text. Applying migrations alone makes no LLM
   requests. Back up the production database before schema deployment.
2. Deploy the frontend from this commit with the existing public Supabase and
   Mapbox settings. The frontend still reads older events if migrations have not
   been applied; progress reporting becomes available after the jobs migration.
3. Update the **existing Telegram Background Worker** (`geoMapper_Worker`), with
   repository root directory, build command
   `pip install -r scripts/telegram-worker-requirements.txt`, and start command
   `python scripts/telegram_worker.py`. No fourth service is required. Keep its
   existing Telegram API credentials and session encryption key. The optional
   [`render.worker.yaml`](../render.worker.yaml) shows the combined service;
   match the existing service name before adopting it as a Blueprint. Do not
   create an additional worker from the example.
4. Attach a persistent disk mounted at `/var/data` (the example allocates 10 GB).
   Configure these server-only variables:

   | Variable | Value |
   | --- | --- |
   | `DATABASE_URL` | Supabase direct or **session** pooler URI, with worker privileges; not transaction pooling |
   | `OPENAI_API_KEY` | Your OpenAI API key |
   | `OPENAI_MODEL` | An account-accessible model supporting strict structured outputs |
   | `GEONAMES_DATABASE` | `/var/data/geonames/geonames.sqlite3` |

   The location child downloads/imports worldwide GeoNames data **only if the
   database file is missing**. Initial provisioning takes several minutes; logs
   show import progress every 250,000 places. Subsequent starts reuse the file.
   The worker refuses a country-subset dataset in production. The existing local
   worldwide artifact is ignored by Git and is not included in the push.
5. Open the workspace, select an imported source, and check **Location processing**
   counts. Click **Refresh**, then **Load map** to view generated event locations.
   Expand **Location confidence & precision** for evidence, original source links,
   unresolved matches, and **Show location** controls. Map bounds fit geographic
   data instead of remaining fixed on the initial region.

For a one-shot combined smoke test, use `python scripts/telegram_worker.py --once`
in the existing service shell. It processes at most one import, then one location
job. For an extraction-only check, use
`python scripts/location_worker.py --bootstrap-gazetteer --limit 20` in that shell.
Do not run finite commands as repeatedly restarted services. For local import-only
tests, use `python scripts/telegram_worker.py --imports-only`.
Each nonempty message uses one extraction
request and, when geographic candidates exist, a second resolution request. All
pending historical imports are eligible, not just newly imported posts. API usage
is billed by your provider. Set a provider-side project budget appropriate for
your backlog. Empty media captions require no model request and generate no events.

No new web endpoints or user-provided API keys are needed. The browser receives
public event metadata only. Messages are sent to the configured OpenAI API by the
server. See [the API experiment](LLM_EXPERIMENT.md) for data-handling details and
the [official structured-output documentation](https://developers.openai.com/api/docs/guides/structured-outputs).

## What the map means

- A selected city/facility uses gazetteer coordinates as an **uncertain candidate
  or representative point**, never a verified incident position.
- Unresolved or approximate descriptions stay in the review list, with null
  coordinates. `near Duhok` cannot become an exact point for Duhok.
- The model can choose only IDs supplied for that mention. Quoted evidence must
  occur in the original message. These checks do not establish semantic accuracy.
- Searches with more than 25 type-compatible candidates remain unresolved instead of selecting
  from an arbitrary truncated list. Feature-type conflicts also remain unresolved.
- Explicitly denied, historical, and planned events are excluded from the current
  event map. Unknown timing and uncertain assertions remain visibly flagged.
  Interpret “current” relative to publication; the source publication date is shown.
- Confidence percentages remain **unassessed** in this worker. No calibration has
  been established. The earlier lexical POC still exports heuristic evidence scores.
- Shading is supported when another reviewed producer supplies a Polygon or
  MultiPolygon plus boundary provenance. GeoNames is point data; this worker does
  not manufacture boundaries, radii, or calibrated probabilities.
- Attribution: [GeoNames, CC BY 4.0](https://www.geonames.org/).

## Recovery and updates

After a resolver update, reprocess a source using its `sources.id` UUID:

```sh
python scripts/location_worker.py --reprocess-source SOURCE_UUID --limit 100
```

Run this in the existing worker environment after stopping the running worker
(otherwise its advisory lock causes the finite command to skip). Then restart
the regular worker to finish any queued work. This requeues completed and failed
jobs for that source and makes new extraction requests. The processing limit
applies to the whole due queue, so other queued sources may run first.

Logs distinguish extracted events, mapped rows, and unresolved rows, with
resolution reasons. A saved row can have null coordinates and produce no dot.
Multiple reports can also occupy the same point. The map status shows mapped
reports, distinct locations, and unresolved rows; expand the location review list
to inspect each report. A completed job producing zero rows can mean no events
were extracted, or every extracted event lacked an eligible current event site.

The shared service supervises two child processes. If one exits, only that child
restarts with bounded backoff; the other continues. On service shutdown, both
children are stopped and their database sessions close. One advisory lock
serializes each queue independently. Replacement processes wait. Startup requeues interrupted jobs. A message
edit immediately invalidates its old events and increments the job revision;
results from an older revision cannot commit. Deleting a source cascades through
jobs/events and cannot be undone by an in-flight extraction.

Network failures, rate limits, and API 5xx errors retry with durable delays of
60, 120, 240, and 480 seconds (or longer `Retry-After`); five attempts total.
Invalid evidence/schema and permanent API errors fail the job. API configuration
rejections pause the persistent worker without draining the backlog; correct the
key/model and redeploy/restart the existing combined service. Telegram imports
continue while location processing is paused. One-off runs exit with an error instead. Logs
contain message IDs and sanitized error types, not credentials or message text.

After correcting a failure, a trusted operator can requeue only failed jobs:

```sql
update public.location_jobs
set status='queued', attempts=0, error=null, next_attempt_at=now(), updated_at=now()
where status='failed';
```

To refresh geography, stop the combined service (or use imports-only mode), run
`python -m location_poc.gazetteer --global --database "$GEONAMES_DATABASE"`, then
restart the combined service. Rebuilds replace the database atomically. If you need to reprocess
existing completed messages with a new model/dataset, explicitly requeue them;
do not silently republish old outputs with new provenance. Old anonymous shared
snapshots are frozen by design; newly shared snapshots and signed-in current
views include uncertainty metadata.

## Verification

```sh
npm test
npm run build
python -m unittest discover -s location_poc -p 'test_*.py'
python -m unittest scripts.test_combined_worker backend.test_telegram
```

With a migrated **disposable** PostgreSQL `DATABASE_URL`, the last command also
checks repeatability, edits during extraction, deletion during extraction,
durable retries, and owner-isolated progress. Tests mock provider calls; they
make no paid requests and do not measure geographic/model accuracy. A live
production smoke test still requires your credentials and deployed worker.
