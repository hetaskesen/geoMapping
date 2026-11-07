# Geo Mapper

Current State: React UI with Supabase Auth and account-scoped maps/sources

A Supabase backend schema with Auth profiles, owned maps/sources, worker messages,
events, row level security, and Free-plan limits is defined in
[`supabase/`](supabase/README.md), alongside deployment and database test
instructions. React uses Supabase Auth and the Data API for profiles, maps, sources, and stored events.

A local Python API and SQLite foundation is implemented in [`backend/`](backend/README.md).
It supports account-scoped maps and Telegram sources, Free-plan limits, and
repeatable imports of the Telegram pilot database. It is not connected to the
React application. The backend guide documents setup, endpoints, and tests.

## Run locally

```sh
npm install
npm run dev
```

## Mapbox setup

Copy `.env.example` to `.env.local` and set `VITE_MAPBOX_ACCESS_TOKEN` to your
own public (`pk.`) token from [Mapbox](https://account.mapbox.com/access-tokens/).
Restart the Vite server after changing it. Configure the same environment variable
when building for deployment; Vite embeds it at build time. Browser tokens are
public: restrict the token to your local and deployed URLs in Mapbox. Never use a
secret (`sk.`) token in a `VITE_` variable.

The maps use [Mapbox GL JS](https://docs.mapbox.com/mapbox-gl-js/example/simple-map/)
and the Light basemap, initially centered on the Kurdish region. Workspace maps
support pan, zoom, compass, and scale; resize automatically when the sidebar or
window changes; and retain Mapbox attribution. A missing token or map load failure
shows a setup/error message. Loading geographic tiles requires a configured token,
a network connection, and WebGL. Report collection and automatic event locations
remain separate pending integrations.

To conserve trial usage, every map waits for **Load map** before initializing.
Browsing a page alone makes no Mapbox map requests. Each initialization counts as
one map load; leaving and returning to a page requires loading its map again.
Pan and zoom within a session do not count as additional loads. Sessions last up
to 12 hours, after which Mapbox counts another load.

As checked on October 1, 2026, the [card-free trial](https://docs.mapbox.com/accounts/guides/signup/)
allows **5,000 web map loads per month**.

## Pages

- `/#home`: overview, Mapbox basemap with sample reports, and contact draft form
- `/#why-us`: manual workflow and planned automated workflow comparison
- `/#pricing`: Free, Individual Premium, and Business Premium plans, plus shared-map access rules
- `/#signup` and `/#login`: Supabase email/password authentication
- `/#workspace`: editable map name, Telegram source-link form, source list and details, empty event state, zoom, and tutorial
- `/#colors`: unlinked design test page with three palette presets, individual color pickers, live app preview, reset, and CSS export
- `/#settings`: account display name and database plan
- `/#plans`: current account plan and upcoming Premium options

Colors and contact drafts remain in localStorage on the current browser. Maps,
sources, and profile names are saved to Supabase for the authenticated account.
Earlier demo records are preserved in localStorage but are not automatically
imported. Plan selection comes from the database; browsers cannot change plans.
Premium billing, sharing, and collaboration remain unimplemented.

## Supabase website setup

Apply the existing migration as described in `supabase/README.md`. Add
`VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` to `.env.local` for local
use and to the Render Static Site environment for deployment. Restart Vite after
local changes and rebuild/redeploy after hosted changes. Only publishable (or
legacy anon) keys belong in the browser; never use secret/service-role credentials.

In Supabase Authentication > URL Configuration, set Site URL to your deployed
website origin and allow that origin plus your local development origin (usually
`http://localhost:5173`). Signup uses email/password; with confirmation enabled,
confirm the email before logging in. Existing demo credentials are not accounts.

Create the first map in the workspace, rename it (blur the input or press Enter),
and add Telegram sources. Refreshing the browser or signing in on another device
loads the same account's data. Free quotas are enforced by database triggers.
The workspace reads stored events in pages and displays longitude/latitude pins;
its Refresh button reloads stored events. Telegram imports collect messages; the
combined production worker resolves event locations when configured.
Saving a source requires its import and extraction jobs to run before pins appear.

Manual integration check: sign up, confirm email, log in, create/rename a map,
add three sources, reload, and verify persistence. Confirm a fourth source is
blocked; delete a source and add another. Save a profile name, log out and back
in, and verify it persists. A second account must start with its own empty map
list. Test an invalid password and a missing environment configuration for clear
errors. For existing uploaded events, verify pins and counts after Refresh.

## Checks

```sh
npm run build
npm run lint
npm test
```

## Confirmed product decisions

- Telegram only for the initial release.
- Free: retain the existing one-map, three-source preview.
- Individual Premium: a single-user plan with unlimited Telegram sources and unlimited maps, including the ability to create share links.
- Business Premium: base fee plus a per-user charge, with collaboration across different maps and the ability to create share links. Paid pricing is shown as coming soon.
- Shared maps: only Premium owners can create share links. Visitors see events through the latest update at the moment that link was created. Signing up for a free account unlocks all later updates for now; viewers do not need Premium.
- Paid subscriptions, team collaboration, server-side access enforcement, and actual map sharing are not implemented. The Sharing dialog previews the access model only.

## Deferred implementation

Premium amounts and billing periods are undecided and shown as coming soon. When sharing is connected, each link needs an immutable cutoff identifying the latest update at creation. Enforce Premium ownership for link creation and viewer authentication for later updates on the server, not just in the UI. Existing links must retain their cutoff as scraping adds new events.

## Telegram account connections

The workspace supports connecting each user’s Telegram account and importing
1–30 days from public channels or private channels they already belong to.
Run the connection API and worker using the [server setup guide](supabase/README.md#telegram-accounts-and-website-imports).
The worker queues another rolling 1–30 day import five minutes after a successful
import completes (`--refresh-interval`, minimum 60 seconds). Keep the worker running
for periodic refresh; `--once` handles at most one job. Temporary network errors, timeouts, Telegram server errors, and rate limits are
retried automatically up to five times (60, 120, 240, 480, and 960 seconds;
Telegram's requested wait is always respected). Retry timing survives restarts.
Access/configuration errors and exhausted retries require attention.
Apply `20261030000000_telegram_retries.sql` before starting the updated worker. Disconnecting stops future refreshes.
A database advisory lock prevents overlapping workers and releases on process exit;
restart the worker to requeue interrupted jobs. Message upserts make replay safe.
Use a process supervisor to restart the worker after crashes. Refresh rescans the
selected window, updates edits, and retains older rows; it does not detect deletions.

## Production event locations

The existing Telegram worker also runs location extraction when OpenAI and
GeoNames settings are present. It connects imported Supabase messages to event
storage and the map. See [production deployment](location_poc/PRODUCTION.md) for
migrations, the Render worker/disk configuration, and server-only settings.
Worldwide geographic coverage is required in production; local experiments can
keep the smaller test database. The worker writes candidate locations and review
metadata, with unassessed confidence. Automated geographic resolution is not
independent verification of an incident. Area shading requires supplied boundaries.

## Telegram retrieval pilot

The location extraction proof of concept is in
[`location_poc/`](location_poc/README.md). It reads this pilot's SQLite output and
runs spaCy → libpostal → geopy/Nominatim to produce message/location/coordinate
JSONL with ambiguous matches retained for review. Setup and usage are documented
there; it is separate from the React UI and backend event storage.

The local Python script targets `https://t.me/KurdishFrontNews`. Its first authenticated
run fixes a start time seven days earlier in UTC. Later runs preserve that date and
fetch through the present. Results are separate from the React UI; no location
extraction or map events are generated.

Requires Python 3.10+ and your own API ID/hash from
[Telegram API development tools](https://my.telegram.org).

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r scripts/telegram-requirements.txt
.venv/bin/python scripts/pull_telegram.py
```

Enter API ID/hash and Telegram account login details in your local terminal. The
hash prompt is hidden. Alternatively supply `TELEGRAM_API_ID` and
`TELEGRAM_API_HASH` environment variables (never `VITE_` variables). The script does
not load `.env` files. Use a user account, not a bot. Session credentials and the
SQLite database are stored in the gitignored `.telegram-data/` directory; do not
share that directory.

For automatic refreshes every five minutes while the process remains running:

```sh
.venv/bin/python scripts/pull_telegram.py --watch
```

The `kurdish-front-news.sqlite3` database contains a `messages` table with channel
and message IDs, UTC timestamps, text/captions, edit dates, original links, media
types, and raw Telegram message JSON. Media files are not downloaded. Each scan
upserts by channel/message ID to prevent duplicates and update edits. Interrupted
scans retain saved rows and restart scanning on the next run. The `settings` table
records the fixed start time and last completed scan. A local file lock rejects
concurrent pilot runs before opening the Telegram session (Unix systems).

Offline checks: `.venv/bin/python -m unittest scripts.test_pull_telegram backend.test_telegram`.
Worker scheduling/recovery integration tests require a migrated disposable
`DATABASE_URL`; they are skipped when it is absent.

This small pilot rescans the entire saved date range on refresh. Incremental
synchronization and deletion handling are deferred; deleted posts may remain in
the database. Large histories need a different synchronization strategy. Telegram
rate-limit waits are respected. Access failures do not trigger automatic joining.

Live retrieval requires local authentication and has not yet been verified for
this project. Technical access does not establish permission to reuse content;
[Telegram's content terms](https://telegram.org/tos/content-licensing) still apply.
