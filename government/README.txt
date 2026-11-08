U.S. public updates
===================

The workspace's "Get public updates" button offers three nationwide topics:
infrastructure projects, funding notices, and environmental reviews. Each topic
searches the Federal Register's official public API. These are federal notices,
not comprehensive coverage of all government announcements or spending awards.
State-specific sources can be added later; the current geography is United States.

Activation
----------
Stop the existing worker during an upgrade, then apply all migrations in order, including
supabase/migrations/20261108000000_public_updates.sql. This follow-up removes the
retired local feed's imported messages/events, replaces its provider inventory,
and converts existing subscriptions to the three nationwide topics. Also apply
supabase/migrations/20261108010000_public_update_location_retries.sql. It requeues
failed public location jobs and incomplete imports; jobs must actually process
before they count as successful. Historical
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
