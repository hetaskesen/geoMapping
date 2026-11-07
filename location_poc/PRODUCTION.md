# Production: Telegram reports to map locations

This worker is separate from Telegram retrieval. It reads Supabase messages,
extracts evidence-linked events, resolves only supplied GeoNames candidates, and
writes events consumed by the existing workspace map. It requires no spaCy,
libpostal, Telegram session, or Telegram API credentials.

## Deploy in this order

1. Apply all pending Supabase migrations, including
   `20261031000000_location_assessment.sql` and
   `20261106000000_location_jobs.sql`. The second queues existing messages and
   automatically queues new/edited text. Applying migrations alone makes no LLM
   requests. Back up the production database before schema deployment.
2. Deploy the frontend from this commit with the existing public Supabase and
   Mapbox settings. The frontend still reads older events if migrations have not
   been applied; progress reporting becomes available after the jobs migration.
3. Create a **separate Render Background Worker**, repository root directory,
   build command `pip install -r scripts/location-worker-requirements.txt`, and
   start command `bash scripts/start_location_worker.sh`. Keep the existing
   Telegram importer running as its own service. The optional
   [`render.location-worker.yaml`](../render.location-worker.yaml) declares only
   this new worker; choose that Blueprint path explicitly if using Blueprints.
4. Attach a persistent disk mounted at `/var/data` (the example allocates 10 GB).
   Configure these server-only variables:

   | Variable | Value |
   | --- | --- |
   | `DATABASE_URL` | Supabase direct or **session** pooler URI, with worker privileges; not transaction pooling |
   | `OPENAI_API_KEY` | Your OpenAI API key |
   | `OPENAI_MODEL` | An account-accessible model supporting strict structured outputs |
   | `GEONAMES_DATABASE` | `/var/data/geonames/geonames.sqlite3` |

   The startup script downloads/imports worldwide GeoNames data **only if the
   database file is missing**. Initial provisioning takes several minutes; logs
   show import progress every 250,000 places. Subsequent starts reuse the file.
   The worker refuses a country-subset dataset in production. The existing local
   worldwide artifact is ignored by Git and is not included in the push.
5. Open the workspace, select an imported source, and check **Location processing**
   counts. Click **Refresh**, then **Load map** to view generated event locations.
   Expand **Location confidence & precision** for evidence, original source links,
   unresolved matches, and **Show location** controls. Map bounds fit geographic
   data instead of remaining fixed on the initial region.

For a limited first run, use `bash scripts/start_location_worker.sh --limit 20`
in a one-off shell/job, not as a repeatedly restarted service. Once checked, use
the persistent start command above. Each nonempty message uses one extraction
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
- Searches with more than 25 candidates remain unresolved instead of selecting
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

One advisory lock serializes the location worker separately from the Telegram
worker. Replacement processes wait. Startup requeues interrupted jobs. A message
edit immediately invalidates its old events and increments the job revision;
results from an older revision cannot commit. Deleting a source cascades through
jobs/events and cannot be undone by an in-flight extraction.

Network failures, rate limits, and API 5xx errors retry with durable delays of
60, 120, 240, and 480 seconds (or longer `Retry-After`); five attempts total.
Invalid evidence/schema and permanent API errors fail the job. API configuration
rejections pause the persistent worker without draining the backlog; correct the
key/model and restart it. One-off runs exit with an error instead. Logs
contain message IDs and sanitized error types, not credentials or message text.

After correcting a failure, a trusted operator can requeue only failed jobs:

```sql
update public.location_jobs
set status='queued', attempts=0, error=null, next_attempt_at=now(), updated_at=now()
where status='failed';
```

To refresh geography, stop the extraction worker, run
`python -m location_poc.gazetteer --global --database "$GEONAMES_DATABASE"`, then
restart it. Rebuilds replace the database atomically. If you need to reprocess
existing completed messages with a new model/dataset, explicitly requeue them;
do not silently republish old outputs with new provenance. Old anonymous shared
snapshots are frozen by design; newly shared snapshots and signed-in current
views include uncertainty metadata.

## Verification

```sh
npm test
npm run build
python -m unittest discover -s location_poc -p 'test_*.py'
```

With a migrated **disposable** PostgreSQL `DATABASE_URL`, the last command also
checks repeatability, edits during extraction, deletion during extraction,
durable retries, and owner-isolated progress. Tests mock provider calls; they
make no paid requests and do not measure geographic/model accuracy. A live
production smoke test still requires your credentials and deployed worker.
