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

Raw message text/JSON is reserved for workers. Browsers can read message IDs and
source IDs for event ownership, and their own extracted events. No events are
generated merely by saving a source. PostGIS, ingestion workers, real frontend
login, billing, team membership, and immutable share snapshots are later work.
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
```

The SQL test rolls back its fixtures and checks ownership, anonymous access,
Free limits, paid maps, plan escalation, worker-only writes, and raw-text access.

## Application integration

Use Supabase Auth for signup/login, then its Data API with the user's access
token and the project publishable key. The publishable key can be used in the
browser; secret/service-role keys belong only in a worker or server environment.
Never put them in `VITE_` variables. The existing SQLite API and Telegram pilot
continue to use local databases. This migration does not move their data or
switch React away from localStorage.

Pending integration includes Supabase Auth, database persistence for maps and
sources, and a server-only Telegram importer with upserts keyed by
`(source_id, channel_id, message_id)`. Extraction requires event invalidation
when messages change. Sharing requires immutable event revisions and frozen
share snapshots.

References: [RLS](https://supabase.com/docs/guides/database/postgres/row-level-security),
[Auth profiles](https://supabase.com/docs/guides/auth/managing-user-data),
[migrations](https://supabase.com/docs/guides/local-development/database-migrations).
