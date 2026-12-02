import { eventMapPoint, locationDisplay, newestFirst } from './locationDisplay.js';

export const UPDATE_SECTIONS = [
  ['all', 'All updates'], ['mapped', 'On map'], ['review', 'Needs review'],
  ['general', 'General updates'], ['processing', 'Processing'], ['failed', 'Location unavailable'],
];

export function updateSection(post) {
  const events = post.events || [];
  const job = Array.isArray(post.location_jobs) ? post.location_jobs[0] : post.location_jobs;
  if (job?.status === 'failed') return 'failed';
  if (!job || job.status === 'queued' || job.status === 'running') return 'processing';
  // A completed report can still need review for timing or what it claims.
  const needsReview = events.some(event => {
    const assessment = event.location_assessment || {};
    if (assessment.assertion === 'uncertain' || assessment.time_status === 'unknown') return true;

    // Some reports are expected to have no geography.
    if (assessment.resolution_status === 'no_geography') return false;
    return locationDisplay(eventMapPoint(event)).mode === 'unmapped';
  });
  if (needsReview) return 'review';
  if (events.some(event => locationDisplay(eventMapPoint(event)).mode !== 'unmapped')) return 'mapped';
  return 'general';
}

export function updateMatchesSection(post, section) {
  if (section === 'all') return true;
  // A report can have a usable location and still need review for other details.
  if (section === 'mapped') return (post.events || []).some(event => locationDisplay(eventMapPoint(event)).mode !== 'unmapped');
  return updateSection(post) === section;
}

export function groupUpdatesByDay(posts) {
  const days = new Map();
  for (const post of [...posts].sort(newestFirst)) {
    const date = new Date(post.effective_at || post.published_at);
    const valid = Number.isFinite(Date.parse(post.effective_at || post.published_at));
    const observation = (post.events || []).some(event => event.location_assessment?.date_basis === 'observation_date');
    const record = post.media_type === 'public_update';
    const timeZone = observation ? 'UTC' : 'America/New_York';
    const parts = valid && record ? Object.fromEntries(new Intl.DateTimeFormat('en-US', {
      timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
    }).formatToParts(date).map(part => [part.type, part.value])) : null;
    const key = valid ? parts ? `${parts.year}-${parts.month}-${parts.day}`
      : `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}` : 'undated';
    if (!days.has(key)) days.set(key, { key, label: valid
      ? date.toLocaleDateString(undefined, { weekday: 'short', year: 'numeric', month: 'short', day: 'numeric', ...(record ? { timeZone } : {}) })
      : 'Date unavailable', posts: [] });
    days.get(key).posts.push(post);
  }
  return [...days.values()];
}

export function mergeUpdates(posts) {
  return [...new Map(posts.map(post => [String(post.id), post])).values()].sort(newestFirst);
}
