# Supabase backend foundation

The migration introduces `profiles → maps → sources → messages → events`.
Profiles reference Supabase Auth users. A signup trigger creates a Free profile;
existing users are backfilled. Maps and sources belong to their owner. Database
triggers serialize creation per owner to enforce one map and three sources per
map on Free. Paid plans allow additional maps and sources. Only trusted backend
code can change a plan or import messages/events.

Authenticated clients can edit their name, create/rename/delete maps, and
add/rename/delete Telegram sources. Row level security isolates owners. Telegram
URLs must be canonical: `https://t.me/lowercase_channel`, `https://t.me/+Invite`,
or `https://t.me/joinchat/Invite`. Normalize URLs before inserting; the existing
Python `telegram_url` helper implements this. Inserts with another owner ID,
plan changes, source reassignment, and ingestion status changes are not granted
to browser clients. Deleting a map or source cascades to messages and events.

Raw message JSON is reserved for workers. Owners can read imported message text,
dates and links, message IDs and source IDs, and their own extracted events. No events are
generated merely by saving a source. PostGIS, automatic event extraction, billing, and team membership are later work.
Business currently has the same single-owner access as Individual.

## Deployment

Migrations live under `supabase/migrations/`. The Supabase GitHub integration
requires working directory `.` when linked to the repository root. With
production deployment enabled, merges to the configured production branch
apply migrations.

For a direct CLI workflow, install the Supabase CLI, then run from the repository
root:

```sh
supabase init
supabase login
supabase link --project-ref YOUR_PROJECT_REF
supabase db push --dry-run
supabase db push
```

Choose either CLI deployment or the configured GitHub deployment for the first
application. Avoid separately pasting the SQL into the dashboard: that bypasses
CLI migration history.

For local testing (requires Docker):

```sh
supabase start
supabase db reset --local
# DATABASE_URL is the local database URL printed by supabase status.
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/tests/ownership.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/tests/limits.sql
```

The SQL test rolls back its fixtures and checks ownership, anonymous access,
Free limits, paid maps, plan escalation, worker-only writes, and raw-text access.
The quota test additionally covers multi-row atomic rejection, freeing a source
slot after deletion, forbidden row reassignment, worker inserts, and both paid plans.

With local PostgreSQL binaries (`pg_config`, `initdb`, `pg_ctl`, and `psql`), run:

```sh
python3 supabase/tests/check_limits.py
```

This creates a disposable local database, applies migrations with a minimal auth
schema, runs both SQL regressions, and tests six simultaneous authenticated map
and source inserts. It does not contact your hosted project. Actual Supabase Auth
and Data API integration should additionally be checked in your local Supabase stack.

Free quotas are enforced by `maps_limit` and `sources_limit` database triggers,
using the saved profile plan. The owner profile is locked before counting rows so
concurrent insert requests cannot bypass the quota. Browsers have no permission
to change plans, map ownership, or a source's map. The initial migration already
includes these rules; no additional migration is required.

## Application integration

Use Supabase Auth for signup/login, then its Data API with the user's access
token and the project publishable key. The publishable key can be used in the
browser; secret/service-role keys belong only in a worker or server environment.
Never put them in `VITE_` variables. The existing SQLite API and Telegram pilot
continue to use local databases. This migration does not move their data. React now uses Supabase Auth and the
Data API for profiles, maps, sources, and reading stored events.

The server-side Telegram importer upserts by `(source_id, channel_id, message_id)`.
Automatic extraction still requires event invalidation when messages change.

References: [RLS](https://supabase.com/docs/guides/database/postgres/row-level-security),
[Auth profiles](https://supabase.com/docs/guides/auth/managing-user-data),
[migrations](https://supabase.com/docs/guides/local-development/database-migrations).

## Telegram accounts and website imports

Apply all migrations, including `20261023000000_telegram_imports.sql` and
`20261023010000_telegram_accounts.sql`, using the deployment workflow above.
The workspace sidebar has a **Connect Telegram** form. Each GeoMapper user enters
their phone number (with country code), the code sent by Telegram, and their
Telegram two-step verification password if enabled. Telegram often delivers the
code in its own app rather than by SMS. Existing Telegram accounts are required;
this flow does not create new accounts.

After connecting, add a public broadcast-channel URL or a private-channel invite
URL and choose 1–30 days. Private channels must already be joined in Telegram.
The worker checks invite access without joining or accepting invitations. Groups
are not supported. Open a saved source to see import progress and the latest 100
messages. Imported messages do not yet generate map events. Requests use the
submission time as their fixed end, do not download media, and fail atomically
if they exceed 20,000 messages or ten minutes. Remove/re-add a failed source to
retry; removing a source also deletes its stored messages/events.

### Server setup

The website needs a persistent connection API and import worker. From the repo
root, install dependencies and create a server-only environment file:

```sh
.venv/bin/python -m pip install -r scripts/telegram-worker-requirements.txt
cp backend/telegram.env.example .telegram.env.local
.venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Fill `.telegram.env.local` using the comments in
[`backend/telegram.env.example`](../backend/telegram.env.example). Set
`TELEGRAM_SESSION_KEY` to the generated key. Obtain the application API ID/hash
at https://my.telegram.org. Users share these application credentials but each
has their own Telegram authorization/session. Use your Supabase project URL,
publishable key, and a **direct PostgreSQL or session-pooler** database connection
with permission to read/write the private session tables and import tables.
Transaction pooling is unsupported because both services use session locks.

Load this file in each terminal, then run the two processes:

```sh
set -a
. ./.telegram.env.local
set +a
# Terminal 1 (after loading the environment):
.venv/bin/python -m uvicorn backend.telegram_api:app --host 127.0.0.1 --port 8001
# Terminal 2 (also load the environment first):
.venv/bin/python scripts/telegram_worker.py
```

Vite proxies `/api/telegram` to `127.0.0.1:8001` during development. In production,
route `/api/telegram/*` to the API behind HTTPS, or set the public browser variable
`VITE_TELEGRAM_API_URL=https://YOUR_API_DOMAIN` before building. Set
`GEOMAPPER_ORIGINS` to the exact allowed website origins, separated by commas.
Run both processes as supervised services. The worker supports `--once` for one
queued import and allows one worker per database. Without it, imports stay queued.
During a deployment overlap, a replacement worker waits for the database lock
and retries every five seconds instead of crashing. `--once` exits successfully
without processing if another worker holds the lock. A persistent wait means
another session still owns the lock: check for a local worker, duplicate Render
service, or extra instance. Use a direct connection or the Supabase **session**
pooler (shared pooler port 5432), not the transaction pooler (port 6543).
Waiting workers do not reset running imports or process jobs until they acquire
the lock. Stop an unwanted worker normally; do not clear the lock while it is active.
The services do not automatically load `.env.local` or `.telegram.env.local`.

### Location confidence and map precision

Apply `20261031000000_location_assessment.sql` before deploying the updated map UI.
Events accept optional `location_assessment` JSON and nullable coordinate pairs.
Unresolved events need no fabricated point; they remain in the map's expandable
location review list. Existing events show as unassessed, uncertain points.
New shared snapshots and current shared views preserve assessment metadata;
older frozen snapshots remain unassessed.

Example metadata (illustrative score, not a measured probability):

```json
{
  "percent": 65,
  "calibrated": false,
  "precision": "city",
  "note": "City identified; exact event site is unknown."
}
```

`percent` concerns whether this is the event location, not report truthfulness.
Uncalibrated values display as **location evidence scores**, never probabilities.
Set `calibrated: true` only with a documented, validated calibration procedure;
an LLM's self-reported confidence is insufficient. Missing scores stay unassessed.
The map's adjustable review threshold defaults to 80%; this is a display policy,
not a measured accuracy target. Only calibrated scores at or above the threshold
with `precision: "site"` use a supported-site point. Other points have a dashed
outline and an explicit uncertainty note. City centroids never become exact sites
merely because their score is high.

For shading, supply `geometry` as a GeoJSON Polygon or MultiPolygon in longitude,
latitude order, together with `geometry_source` identifying the boundary evidence.
No percentage is converted to a radius. The map shades supplied boundaries and
explains they are neither probability distributions nor confirmed incident extents.
Validate boundaries in the producer; browser checks cover basic coordinates and
closed rings, not topology or geographic correctness. Assessment notes and boundary
sources are visible to shared-map viewers; include only intended public text.

The local POC still writes JSONL only. The existing Telegram worker can also run location extraction in the same
service when OpenAI and GeoNames settings are present, writing Supabase events. Apply `20261106000000_location_jobs.sql`
and follow [production location setup](../location_poc/PRODUCTION.md) to run it.
Message edits invalidate old events and queue a new extraction revision. The
Telegram importer continues to save messages only. Reviewed geographic boundaries
and calibrated percentages remain separate work.

### Session storage and disconnect

The API validates each GeoMapper bearer token with Supabase Auth. Login actions
are serialized per owner. Code requests are limited to one per minute and five
per hour per GeoMapper account; verification allows five attempts and expires
after ten minutes. The worker clears expired encrypted login challenges. Codes
and passwords are never stored. Pending challenges encrypt the phone number,
code hash, and temporary session together. Completed sessions use authenticated
Fernet encryption bound to the GeoMapper owner ID, in the unexposed `private`
schema. Browsers cannot read or modify session records. Keep the encryption key
outside the database and out of all `VITE_` variables; the API and worker must
share the same key. Losing/changing it requires users to reconnect.

**Disconnect Telegram** deletes local session/challenge material, cancels pending
imports, and attempts to revoke the authorization with Telegram. If Telegram is
unreachable, the UI explains how to end the session in Telegram Settings → Devices.
Existing imported messages remain until the user removes their source/map. The
worker rechecks the connection ID before committing messages, so disconnecting
or reconnecting during an import prevents results from the old connection from
being saved. There is no fallback to the operator's Telegram account or local
pilot session. Previously queued shared-reader jobs are failed by the migration.

### Verification

```sh
npm run lint
npm run build
npm test
# Uses disposable local PostgreSQL; Telegram calls are mocked, no real login:
.venv/bin/python supabase/tests/check_limits.py --telegram
```

The Telegram checks cover encryption/tampering, owner isolation, login and two-step
verification, request/attempt limits, expiry, private-channel membership, fixed
time windows, disconnect while importing, and deletion when revocation fails.
A live smoke test still requires deploying the API/worker and connecting an
actual Telegram account. See Telethon's [session documentation](https://docs.telethon.dev/en/stable/concepts/sessions.html)
and [client reference](https://docs.telethon.dev/en/stable/modules/client.html).

Telegram worker automatic retries require migration
`20261030000000_telegram_retries.sql`. Temporary failures retry five times with
exponential backoff; rate limits respect Telegram's longer wait. Delayed jobs
remain queued and survive restarts. Permanent errors and exhausted retries stay
failed. Run the worker under a process supervisor for recovery after process or
database connection failures.
