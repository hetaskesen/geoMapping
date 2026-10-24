# Backend foundation

The Supabase schema and deployment guide are in
[`supabase/`](../supabase/README.md). This Python API uses SQLite for local
development.

Python 3.10+, standard library only. This local development API is separate from
the browser demo. Run commands from the project root:

```sh
python3 -m backend init
python3 -m backend create-account --name 'Local developer'
python3 -m backend serve
```

Account creation prints a secret bearer token once; only its SHA-256 hash is
stored. Keep it in your local terminal, never in source files or `VITE_` variables.
CLI provisioning is a development mechanism, not production login. Test paid
accounts with `--plan individual` or `--plan business`; API clients cannot change
plans. Business collaboration is not implemented.

The server binds to `127.0.0.1:8000`. Data lives in the gitignored
`.backend-data/geomapping.sqlite3`. Override with `GEOMAPPER_DATABASE` or
`python3 -m backend --database /path/to/file.sqlite3 ...`. Initialization preserves
data. Schema version 1 is recorded in SQLite `user_version`; future changes need
explicit versioned migrations.

## API contract

All endpoints except health require `Authorization: Bearer <token>`.
POST/PATCH require `Content-Type: application/json`. Errors return
`{"error":"description"}` and an HTTP error status. Lists return `{"items":[]}`.
Use returned IDs in subsequent requests.

| Method | Path | Body / result |
| --- | --- | --- |
| GET | `/api/health` | Process health, not database connectivity |
| GET | `/api/me` | Account ID, name, plan |
| GET | `/api/maps` | Owned maps |
| POST | `/api/maps` | `{"name":"My map"}` |
| GET | `/api/maps/{id}` | Owned map |
| PATCH | `/api/maps/{id}` | `{"name":"New name"}` |
| GET | `/api/maps/{id}/sources` | Sources and import status |
| POST | `/api/maps/{id}/sources` | `{"title":"News","url":"https://t.me/KurdishFrontNews"}` |
| DELETE | `/api/maps/{id}/sources/{sourceId}` | Removes source and its messages/events |
| GET | `/api/maps/{id}/events` | First 500 events ordered by ID, with original source links |

Free accounts get one map and three sources per map. Limits are checked inside
the creation transaction. Other accounts cannot access owned maps. Saved sources
start `pending`; saving a link does not fetch posts or join groups. Public channel
names are normalized for duplicate detection; invite tokens retain their case.
Individual post links are rejected.

## Import the Telegram pilot

Create a map and save the KurdishFrontNews source through the API, then run:

```sh
python3 -m backend import-pilot --source-id SOURCE_ID
```

The importer reads `.telegram-data/kurdish-front-news.sqlite3` without modifying
it or contacting Telegram. Override with `--pilot-database`. This administrative
command requires local database access. Imports are atomic and repeatable:
`(source_id, channel_id, message_id)` identifies messages; edits preserve internal
IDs. Deleted Telegram posts are not detected.

Messages retain text, timestamps, original links, media type, and raw JSON.
Raw messages are not exposed by the API. Events reference messages and require
valid coordinates. Imports never invent map points. A separate
[`location extraction POC`](../location_poc/README.md) reads the pilot database
and produces JSONL using spaCy, libpostal, and Nominatim; it is not yet connected
to these event rows.
A future worker must invalidate or recompute events when source text changes;
the importer currently preserves event rows.

## Connecting and extending

React still uses localStorage. Replace map/source persistence with these endpoints
when connecting the frontend, and feed events into the actual map. Use a same-origin
`/api` proxy; cross-origin browser access is not enabled. Demo profiles and selected
plans must not be trusted as authenticated accounts.

Before hosting: implement real login/sessions and revocation, a production HTTP
server, incremental ingestion jobs, extraction status/retries, event pagination,
and database migrations/backups. SQLite is the local starting point; migration to
PostgreSQL/PostGIS is not implemented.

Sharing remains pending. Implement Premium owner authorization and immutable
snapshot/revision cutoffs before exposing share links. Publication dates alone
would leak late imports or later edits. Anonymous visitors should read the frozen
revision; authenticated viewers may read later updates under the product rules.

Run checks with:

```sh
python3 -m unittest discover -s backend -p 'test_*.py' -v
```
