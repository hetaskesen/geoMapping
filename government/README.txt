U.S. public updates
===================

The workspace's "Get public updates" button offers three nationwide topics:
infrastructure projects, funding notices, and environmental reviews. Each topic
searches the Federal Register's official public API. These are federal notices,
not comprehensive coverage of all government announcements or spending awards.
State-specific sources can be added later; the current geography is United States.

Activation
----------
Stop the existing collection and location workers before upgrading. Apply every
migration in order, including 20261108030000_shared_public_notices.sql, then deploy
and restart both workers with this revision. The earlier migrations remain needed.
Do not run an older worker against the new schema.

The shared-cache migration imports existing per-map notices into canonical public
messages (source_id is NULL). It merges topic membership and reuses a completed
extraction when available, copying its events and job status instead of requesting
another model call. Canonical content is server-only. Ordinary map messages are
cached projections linked by shared_message_id; they keep current map APIs, plan
history limits, ownership policies, and share links working.

public_notice_feeds schedules each nationwide topic once daily, independent of
subscriber count. government_imports now stores map topic subscriptions and a
copy of the shared feed's progress. Adding, editing or refreshing a subscription
reads the existing cache without advancing the collection schedule. Only canonical
public messages enter extraction; completion publishes the same results to every
subscribed map. Removing a map or topic never deletes the canonical cache.

Reimporting unchanged content does not requeue extraction. Changed text invalidates
old results and queues one canonical revision. The retry button requeues a failed
canonical job once for every subscriber. Explicit worker --reprocess-source maps
the source's projected messages to their canonical jobs; this deliberately makes
new extraction requests. Telegram processing remains private and independent.

Install scripts/telegram-worker-requirements.txt and restart the existing
scripts/telegram_worker.py service. It supervises public collection independently
of Telegram. Alternatively run python scripts/government_worker.py with a direct
or session-pooler DATABASE_URL. Model/gazetteer settings are required separately
for location extraction. Editing these files does not deploy or migrate a hosted
project.

In a saved map, click "Get public updates", choose topics, then import. All topics
together occupy one source slot and require no Telegram login. Click the same
button to change topics. Removing a topic removes records supplied only by that
topic. Notices matching multiple topics share one canonical record and retain all topic keys.

Collection
----------
The registry is government/public_sources.json. Matching provider labels/URLs are
seeded by the migration. Searches use the last 30 publication days, newest first,
and follows pagination to completion, requesting 100 notices per page. There is
no default three-page cutoff. Daily checks run
while the worker is running; failures retry after one hour. The source panel shows
individual topic status, limits and incomplete text retrieval. Feed counts may
overlap. These keyword searches do not establish exhaustive topic coverage.
Searches are restricted to Notices from relevant federal departments (transport,
energy, commerce, environment, interior and housing, depending on the topic).
Titles/abstracts also pass a topic relevance filter before full-text retrieval.

The importer retrieves full notice HTML when supplied by the API, retaining the
official title and abstract when full text is unavailable. It reports this as a
partial import. Requests use allowlisted HTTPS, bounded response sizes, host pacing
and robots policies. No PDF, OCR, meeting-record or video collection is included.

Original links, document numbers, document types, publication dates, text scope,
and topic provenance are retained. Dates are publication days; noon New York time
is a storage/sort anchor, not an asserted publication timestamp. The UI displays
the day without inventing a publication time. Edits invalidate old extracted events,
and shrinking documents remove obsolete chunks. Remote deletions are not detected.

Text flows through the existing daily-update and location pipeline. Proposals,
funding opportunities, awards and completion must remain distinct. Recipient or
agency headquarters must not be substituted for project sites. Reports without
usable project geography remain in Daily updates; national policy does not get
an invented map point. Proposed activities are visibly identified.

Public extraction uses numbered passages and word spans. The model returns
references; code copies names and evidence from the original text, then applies
strict validation. It does not ask the model to retype long evidence quotations.
Invalid references regenerate up to three times; validation and temporary service
errors retry durably up to five worker attempts. Exhausted failures stay visible,
not relabeled as successful "no location" results. Unresolved geography remains a
separate valid outcome. Explicit adjacent state qualifiers and EIS record headers
narrow public geographic lookups; unrelated agency addresses do not supply context.

After deploying the corrected worker and applying the retry migration, queued
failures process automatically. The source panel's "Retry failed location jobs"
button also retries failures without reimporting or changing successful jobs.
New errors retain specific diagnostics. Verify the actual source's queued,
running and failed counts after replay; local tests do not establish that the
deployed dataset has finished processing or that external services cannot fail.

Checks
------
python -m unittest government.test_collect scripts.test_combined_worker -v
python -m unittest location_poc.test_public_extraction location_poc.test_us_context -v
python supabase/tests/check_limits.py --government
npm test
npm run build

Read-only live audit, with no database writes or model calls:
python scripts/government_worker.py --audit infrastructure funding environment

Official API documentation:
https://www.federalregister.gov/developers/documentation/api/v1

Shared natural-event feeds
--------------------------
Apply 20261108070000_shared_natural_events.sql and restart the public collection
and location workers with the new code. Existing sources and notices are retained.
The Add public data menu offers USGS magnitude 2.5+ earthquakes and NASA EONET
natural events. Each feed takes one source slot; every map reads the same cache.
The existing combined Render worker starts collection automatically.

USGS uses its past-30-days GeoJSON summary, checked every 15 minutes. EONET v3
uses status=all and days=30, checked hourly. Dates are observation dates, which
can be approximate. For moving NASA events the newest dated geometry is used;
polygon areas are retained without inventing a centroid. Original links point to
the publisher/reference source. EONET is curated and not exhaustive.

These records use canonical channel_id=-2, separate from Federal Register chunks
(channel_id=-1). Publisher geometry is validated and inserted directly as events.
Structured records never enter the extraction queue; source reprocessing skips
them too. Identical refreshes preserve event IDs. Revised geometry replaces the
cached event and propagates to all subscribers without model calls. Collection
failure preserves existing data and retries after one hour. Adding a subscription
never advances the global feed schedule.

python -m unittest government.test_natural -v
python supabase/tests/check_limits.py --government --telegram

Kurdistan outline
-----------------
src/data/kurdistan-outline.json is an outline-only contextual map layer. It is a
generalized hand trace of the main contiguous Kurdish-inhabited shading on the
public-domain CIA 1992 reference reproduced at:
https://commons.wikimedia.org/wiki/File:Kurdish-inhabited_area_by_CIA_(1992)_box_inset_removed.jpg
It is georeferenced using named cities and is approximate, historical geography;
it is not a surveyed or current administrative boundary. Detached settlement
areas are not joined to invent a larger continuous territory. The UI exposes its
source/date, lets users hide the outline, and offers a View region action.
Regenerate the checked-in GeoJSON with scripts/build_kurdistan_outline.py (NumPy
is required only for regeneration). No map download or model call is needed at
runtime for this layer.

Event-date filtering and watched regions
---------------------------------------
Apply 20261108090000_event_dates_and_region_alerts.sql before deploying this UI.
It preserves existing records, adds a cached messages.effective_at date and its
explicit browser column grant, and keeps it up to date as events change. Known
occurred_at dates take precedence; records without them retain published_at as an
explicit fallback. Structured observations already supply occurred_at. Telegram
and Federal Register extraction do not invent event dates when none are known.
The cache is only a coarse query prefilter: the browser also filters each event,
so an old event in a mixed report cannot enter a recent-event view. Future-dated
events are excluded from past-day views. Free history policies use the same date
semantics. Older report publication dates do not hide known recent events.

In an owned map, pan and zoom to frame an area, open Regions & alerts, give it a
name, and choose Watch this area. These rectangular regions are stored server-side
in watched_regions. They support crossing the international date line. The map
shows their outlines, and the panel can pause/resume, remove, or return to an area.

region_alerts are produced by server-side event triggers, independently of whether
the owner has the app open. Matching uses points or actual publisher polygon/area
intersection, including polygon holes. Candidate locations are still approximate;
matching does not verify an incident. Only the owning account can read its areas
and alerts. First_imported_at is server-only and prevents old cached NASA data
from producing a backlog when a source is added later. For NASA date-only records,
a newly collected observation from the watch's UTC day qualifies. Otherwise source
reports/observations must be dated after the region was saved. Alerts are unique
per watched region and source message, including after reprocessing; revisions do
not reset a read alert to unread. Paused areas do not produce alerts or backfill
missed reports on resume. Alerts do not follow the browser's current date filter;
Free account history still applies server-side. This release has in-app delivery
only, refreshed every 15 seconds while an owned map is open, with the latest 100
alerts displayed and a separate full unread count. It does not send email/push.

python supabase/tests/check_limits.py --government --telegram
npm test

Location correction reports
---------------------------
Apply 20261108100000_location_corrections.sql before deploying the Incorrect region
buttons. Each mapped report in a marker/area popup or Daily updates can submit a
wrong-country, wrong-city, wrong-position or other issue with a required note
(up to 1,000 characters). Reports are saved in public.location_corrections with
server-derived event/message/map references, canonical message reference when
available, title, original link and the displayed coordinates/geometry. The
administrator can review them in Supabase Table Editor and set status to new,
reviewing, resolved or dismissed. Submission does not automatically change a
location or trigger paid extraction.

Only an owner or a viewer with a valid share link can submit. Anonymous viewers
can report only events in that link's frozen snapshot; signed-in shared viewers
can also report current events from that shared map. Deleted/reprocessed events
in frozen snapshots remain reportable with their original location context.
Application users cannot read other submissions or change their review status.
Retrying the same form does not create a duplicate. Context remains available
for review if live event/message/map records are later deleted.

Filtered share links
--------------------
Apply 20261108110000_filtered_map_sharing.sql before deploying the updated sharing
UI. New links capture source IDs and each source's day range from the current
workspace filters. Snapshots contain only mapped points/areas within those ranges,
using occurred_at when known and published_at otherwise, and excluding future
events. Signed-in refreshes retain those saved source IDs and rolling day ranges;
new sources added to the owner's map do not silently enter an existing link.
The shared page displays the saved date range. Location corrections through a
share link follow the same visibility rules. Existing legacy links retain their
original snapshot/behavior because their creation-time filters were never stored;
create a new link to use the current filters. Older clients creating a link
without explicit filters default to 14 days, rather than exposing all history.

Share activity analytics
------------------------
Apply 20261108120000_share_activity.sql before deploying the updated shared page.
public.user_events now records:
- share_created: one server-triggered event for each successfully created link,
  attributed to the map owner, with map_id and an internal share_id.
- share_opened: a successful shared-page load, including anonymous visitors
  (user_id is NULL). Signed-in actors are assigned server-side. Properties mark
  authenticated status and is_owner so owner previews can be excluded.

The updated page supplies a random visit ID to read_map_share. Retries, in-app
Refresh events, and auth-state changes in the same mounted page reuse it and do
not add another share_opened event. Opening the link again, a new tab, or a browser
reload counts as a new visit. These are page visits, not unique-person counts or
raw mouse clicks before the page loads. Existing map_viewed events remain a
separate signed-in activity metric; do not sum them with share_opened for traffic.

Analytics store an internal share ID rather than the bearer token. They collect
no IP addresses, full URLs, browser fingerprints or source content. Application
users cannot read the analytics table. Existing links get IDs and can track new
visits after deployment; historical creations/visits are not backfilled. Analytics
failure does not block loading the shared map.

Example administrator query for per-link activity:
select share_id,
  count(*) filter(where event_name='share_created') as links_created,
  count(*) filter(where event_name='share_opened' and properties->>'is_owner'='false') as visitor_opens,
  count(*) filter(where event_name='share_opened' and user_id is null) as anonymous_opens
from public.user_events
where event_name in ('share_created','share_opened') and share_id is not null
group by share_id;

Automatic complimentary testing access
-------------------------------------
Apply 20261108130000_automatic_testing_premium.sql before deploying this sign-in
flow. On SIGNED_IN and INITIAL_SESSION the app calls grant_testing_access before
loading the profile. Existing Free users who have not previously received a
complimentary grant become Individual Premium. The timestamp records testing
access separately from any future paid billing. Repeated sessions are idempotent;
Business plans and explicit later downgrades are preserved. The manual testing
button still permits a user to opt back in while enrollment is enabled.

Sign-in and signup pages explain that Premium is complimentary during testing,
requires no card, and never causes an automatic charge. If activation fails,
sign-in still works and a message directs the user to the manual Plans button.

To stop new automatic/manual complimentary enrollment from Supabase Table Editor,
set public.testing_settings.premium_enabled=false on its single row. Existing
Premium testers retain their access; this setting does not charge or downgrade
anyone. Update testing-period UI copy when the enrollment program ends. Website
users cannot edit this operator setting or choose arbitrary plan values.
