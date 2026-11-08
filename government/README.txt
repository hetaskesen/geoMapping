U.S. public updates
===================

The workspace's "Get public updates" button offers three nationwide topics:
infrastructure projects, funding notices, and environmental reviews. Each topic
searches the Federal Register's official public API. These are federal notices,
not comprehensive coverage of all government announcements or spending awards.
State-specific sources can be added later; the current geography is United States.

Activation
----------
Apply all migrations in order, including
supabase/migrations/20261108000000_public_updates.sql. This follow-up removes the
retired local feed's imported messages/events, replaces its provider inventory,
and converts existing subscriptions to the three nationwide topics. Historical
migrations remain unchanged so existing installations can upgrade safely.

Install scripts/telegram-worker-requirements.txt and restart the existing
scripts/telegram_worker.py service. It supervises public collection independently
of Telegram. Alternatively run python scripts/government_worker.py with a direct
or session-pooler DATABASE_URL. Model/gazetteer settings are required separately
for location extraction. Editing these files does not deploy or migrate a hosted
project.

In a saved map, click "Get public updates", choose topics, then import. All topics
together occupy one source slot and require no Telegram login. Click the same
button to change topics. Removing a topic removes records supplied only by that
topic. Notices matching multiple topics are stored once and retain all topic keys.

Collection
----------
The registry is government/public_sources.json. Matching provider labels/URLs are
seeded by the migration. Searches use the last 30 publication days, newest first,
with a maximum of three pages of 20 notices per topic per check. Daily checks run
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

Checks
------
python -m unittest government.test_collect scripts.test_combined_worker -v
python supabase/tests/check_limits.py --government
npm test
npm run build

Read-only live audit, with no database writes or model calls:
python scripts/government_worker.py --audit infrastructure funding environment

Official API documentation:
https://www.federalregister.gov/developers/documentation/api/v1
