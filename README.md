# Geo Mapper

Current State: A responsive React UI

A Supabase backend schema with Auth profiles, owned maps/sources, worker messages,
events, row level security, and Free-plan limits is defined in
[`supabase/`](supabase/README.md), alongside deployment and database test
instructions. React integration is pending.

A local Python API and SQLite foundation is implemented in [`backend/`](backend/README.md).
It supports account-scoped maps and Telegram sources, Free-plan limits, and
repeatable imports of the Telegram pilot database. It is not connected to the
React demo. The backend guide documents setup, endpoints, and tests.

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
- `/#signup` and `/#login`: local demo workspace entry
- `/#workspace`: editable map name, Telegram source-link form, source list and details, empty event state, zoom, and tutorial
- `/#colors`: unlinked design test page with three palette presets, individual color pickers, live app preview, reset, and CSS export
- `/#settings`: local display name and current plan
- `/#plans`: signed-in demo plan switching between Free, Individual Premium, and Business Premium

Colors, demo profile, map name, sources, and contact drafts persist in localStorage on the current browser. Open `/#colors` directly to experiment without changing code; color customization is hidden from navigation, settings, and the footer. Default palettes are defined in `src/App.jsx`; styles use shared CSS variables.

This is a frontend prototype. Authentication, contact delivery, subscriptions, automatic place extraction, and sharing are not connected. Public pages use a Mapbox basemap with clearly labeled example reports; the workspace uses a pannable, zoomable Mapbox map with no fabricated events. Signed-in users land in the workspace when opening the app without a hash. Workspace, Settings, and Plans use account navigation; the logo opens the public home page. Demo plan selection persists with the local profile. Premium demos allow unlimited saved source links; switching back to Free preserves existing links but blocks additions at three or more. Billing, multiple maps, sharing, and collaboration remain unimplemented. The workspace starts with no events and saves source URLs only; adding a link does not fetch content or create a map point. The Free plan retains the three-source limit. The initial source form accepts Telegram links only; existing saved non-Telegram links are preserved and can be removed. Earlier text-source drafts remain untouched in their original localStorage key; URL sources use `textmapper-source-links`. This is before the text scrapping which will be done later on with actual sources.

## Checks

```sh
npm run build
npm run lint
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

## Telegram retrieval pilot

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
records the fixed start time and last completed scan.

This small pilot rescans the entire saved date range on refresh. Incremental
synchronization and deletion handling are deferred; deleted posts may remain in
the database. Large histories need a different synchronization strategy. Telegram
rate-limit waits are respected. Access failures do not trigger automatic joining.

Live retrieval requires local authentication and has not yet been verified for
this project. Technical access does not establish permission to reuse content;
[Telegram's content terms](https://telegram.org/tos/content-licensing) still apply.
