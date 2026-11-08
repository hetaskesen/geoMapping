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
