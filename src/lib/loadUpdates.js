import { filterPostByEventDate } from './eventDates.js';
import { mergeUpdates, UPDATE_SECTIONS, updateMatchesSection } from './updates.js';

const SUMMARY_SIZE = 500;
const PAGE_SIZE = 100;
const SUMMARY_FIELDS = 'id,source_id,published_at,effective_at,events(occurred_at,latitude,longitude,location_assessment),location_jobs(status)';
const POST_FIELDS = 'id,source_id,text,published_at,effective_at,url,media_type,events(id,message_id,title,occurred_at,latitude,longitude,location_assessment),location_jobs(status,error)';

// Read lightweight metadata for exact window/filter counts, then fetch full text
// only for the visible page. Filtering must happen before the 100-post page cut.
export async function loadUpdates(client, { sourceIds, sourceId, historyFilter, historyWindows, section, pages, active = () => true }) {
  const summaries = [];
  if (sourceIds.length && historyFilter) {
    for (let offset = 0; ; offset += SUMMARY_SIZE) {
      let query = client.from('messages').select(SUMMARY_FIELDS).in('source_id', sourceIds).or(historyFilter);
      if (sourceId !== 'all') query = query.eq('source_id', sourceId);
      const { data, error } = await query.order('effective_at', { ascending: false }).order('id', { ascending: false }).range(offset, offset + SUMMARY_SIZE - 1);
      if (error) throw error;
      if (!active()) return null;
      summaries.push(...data);
      if (data.length < SUMMARY_SIZE) break;
    }
  }
  const unique = mergeUpdates(summaries.map(post => filterPostByEventDate(post, historyWindows)).filter(Boolean));
  const counts = Object.fromEntries(UPDATE_SECTIONS.map(([key]) => [key, unique.filter(post => updateMatchesSection(post, key)).length]));
  const matching = unique.filter(post => updateMatchesSection(post, section));
  const selected = matching.slice(0, pages * PAGE_SIZE);
  const posts = [];
  for (let offset = 0; offset < selected.length; offset += PAGE_SIZE) {
    const { data, error } = await client.from('messages').select(POST_FIELDS)
      .in('id', selected.slice(offset, offset + PAGE_SIZE).map(post => post.id))
      .order('effective_at', { ascending: false }).order('id', { ascending: false });
    if (error) throw error;
    if (!active()) return null;
    posts.push(...data);
  }
  return { posts: mergeUpdates(posts.map(post => filterPostByEventDate(post, historyWindows)).filter(Boolean)), counts, matching: matching.length, more: matching.length > selected.length };
}
