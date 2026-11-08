New York government updates
===========================

Scope: 62 counties, represented by 57 county providers and one NYC Council
provider shared by Bronx, Kings, New York, Queens and Richmond. NYC records are
imported once. Town, village, community board and borough records are excluded.

Activation
----------
1. Apply supabase/migrations/20261107000000_government_updates.sql to the same
   Supabase project as the workspace (after all preceding migrations).
2. Install scripts/telegram-worker-requirements.txt in the worker environment.
3. Restart the existing scripts/telegram_worker.py service. Its supervisor now
   includes government collection, independent of Telegram and model credentials.
   Alternatively run: python scripts/government_worker.py
4. In a saved workspace map, choose "Get government updates". This creates one
   source slot and 58 provider jobs without connecting a Telegram account.
   Selecting the source shows all 62 county statuses and official record links.

No hosted migration, deployment or map import is performed merely by editing
these files. The worker needs DATABASE_URL (direct PostgreSQL or session pooler,
not port 6543 transaction pooling). Existing model/gazetteer settings are still
required for location extraction; record collection itself does not call a model.

Collection behavior
-------------------
The server-controlled ny_counties.json inventory supplies official county and
meeting-record URLs. It does not assert verified complete coverage. The matching
public.government_providers SQL inventory supplies UI metadata. Update both when
changing provider keys, counties or primary URLs; tests check their URL parity.

The collector follows bounded, allowlisted HTTPS meeting links, observes robots
policies and paces requests per host. PDFs require extractable text; OCR, video
transcription, login-protected portals, JavaScript-only interfaces and arbitrary
external hosts are not supported. Unreviewed external record hosts are reported
instead of followed. Add an exact allowed_hosts entry after verifying a portal
from its official county website. seed_urls can target multiple record indexes.

NYC first tries the legislative API. Live testing found a token requirement, so
it falls back to the public NYC Council calendar and its linked documents.
HTML discovery is always partial or needs_review, never proof of complete
coverage. API checks are also bounded and report when their meeting limit is hit.

The window is the last 90 days through the next 30 days, based on explicit
meeting/record dates in document links or their table/list rows. Undated records
are not assigned today's date. published_at is a sort anchor at noon New York
time for the record date, explicitly identified as such in provenance and the UI;
it does not establish when the record was first published. Original URLs, record
type, date basis, county scope and document chunk number are retained in raw_json.

Limits per county check: 25 fetched record/navigation pages, 30 documents, 180
seconds plus completion of an in-flight request, 12 MB per response, 300 PDF pages.
Limits and inaccessible records are visible in the county coverage details.
Successful checks repeat daily; failures retry after one hour. The source panel
can queue another check. A stopped worker does not collect updates.

Documents feed existing messages/location_jobs/events. Stable URL+chunk IDs make
reimports idempotent; edits invalidate old events and remove obsolete trailing
chunks. Original text remains reviewable even without a geographic match.
Remote document deletions are not synchronized. Previously imported records
remain available after a failed or incomplete refresh.

Plans/proposals are included for government records and visibly identified.
Extraction preserves recorded actions and must not infer approval, an affected
address, or a meeting venue as the project location. Coordinates still come only
from supplied geographic candidates. County scope is provenance, not location
evidence. Countywide updates may have no map point; boundaries are not inferred.

Verification
------------
python -m unittest government.test_collect scripts.test_combined_worker -v
python supabase/tests/check_limits.py --government
npm test
npm run build

Read-only live check (no DB or model needed):
python scripts/government_worker.py --audit nassau suffolk nyc
Pass --audit without county keys to check every provider (can take considerable
time). This reports coverage issues without storing documents or changing maps.

Live validation on 2026-11-07 retrieved 7 Nassau, 4 Suffolk and 12 shared NYC
records in bounded checks before subsequent prioritization changes. These are
partial checks, not a statewide completeness claim. The official websites were
also checked statewide; several reject automated access or time out.
