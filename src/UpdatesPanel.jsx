import { useEffect, useState } from 'react';
import { supabase } from './lib/supabase.js';
import { eventMapPoint, locationDisplay } from './lib/locationDisplay.js';
import { groupUpdatesByDay, mergeUpdates, UPDATE_SECTIONS, updateSection } from './lib/updates.js';

const PAGE_SIZE = 100;
const SECTION_NOTES = {
  all: 'All imported posts, including messages without a map location.',
  mapped: 'Locations are reported candidates or supplied areas; exact sites may be unknown.',
  review: 'Unresolved location, timing or assertion details, plus processing failures.',
  general: 'Messages retained without a mapped event location.',
  processing: 'Imported messages awaiting location processing.',
};

export default function UpdatesPanel({ sources, historyFilter, refreshKey, onRefresh, onShowLocation }) {
  const [section, setSection] = useState('all');
  const [sourceId, setSourceId] = useState('all');
  const [pages, setPages] = useState(1);
  const [result, setResult] = useState({ posts: [], loading: true, error: '', more: false, updatedAt: null });
  const scope = sources.map(source => source.id).sort().join(',');
  useEffect(() => {
    let active = true;
    let pending = false;
    const load = async () => {
      if (pending) return;
      pending = true;
      try {
        const posts = [];
        let more = false;
        if (scope && historyFilter) {
          for (let offset = 0; offset < pages * PAGE_SIZE; offset += PAGE_SIZE) {
            const { data, error } = await supabase.from('messages')
              .select('id,source_id,text,published_at,url,media_type,events(id,message_id,title,latitude,longitude,location_assessment),location_jobs(status,error)')
              .in('source_id', scope.split(',')).or(historyFilter).order('published_at', { ascending: false })
              .order('id', { ascending: false }).range(offset, offset + PAGE_SIZE - 1);
            if (error) throw error;
            if (!active) return;
            posts.push(...data);
            more = data.length === PAGE_SIZE;
            if (!more) break;
          }
        }
        if (active) setResult({ posts: mergeUpdates(posts), loading: false, error: '', more, updatedAt: new Date() });
      } catch (error) {
        if (active) setResult(previous => ({ ...previous, loading: false, error: error.message }));
      } finally {
        pending = false;
      }
    };
    load();
    const timer = setInterval(() => { if (!document.hidden) load(); }, 15000);
    return () => { active = false; clearInterval(timer); };
  }, [scope, pages, refreshKey, historyFilter]);

  const sourceNames = new Map(sources.map(source => [source.id, source.title]));
  const sourcePosts = result.posts.filter(post => sourceId === 'all' || post.source_id === sourceId);
  const visible = sourcePosts.filter(post => section === 'all' || updateSection(post) === section);
  const days = groupUpdatesByDay(visible);
  return <aside className="updates-panel" aria-label="Daily source updates">
    <header className="updates-header"><div><span className="eyebrow">YOUR SOURCES</span><h2>Daily updates</h2></div>
      <button className="secondary-link" onClick={onRefresh}>Refresh</button></header>
    <label className="updates-source-filter">Source<select value={sourceId} onChange={event => setSourceId(event.target.value)}>
      <option value="all">All sources</option>{sources.map(source => <option key={source.id} value={source.id}>{source.title}</option>)}
    </select></label>
    <div className="updates-sections" role="group" aria-label="Update sections">{UPDATE_SECTIONS.map(([key, title]) =>
      <button key={key} aria-pressed={section === key} onClick={() => setSection(key)}>{title}
        <span>{sourcePosts.filter(post => key === 'all' || updateSection(post) === key).length}</span></button>)}</div>
    <p className="updates-caption">Newest first · Public notices use publication dates</p>
    <p className="updates-caption">{SECTION_NOTES[section]}</p>
    {result.error && <p className="form-error" role="alert">Updates could not refresh: {result.error}</p>}
    <div className="updates-scroll" tabIndex={0} aria-label="Messages by sent date" aria-busy={result.loading}>
      {result.loading && <p role="status">Loading updates…</p>}
      {!result.loading && !visible.length && <p className="updates-empty">{sources.length ? 'No messages in this section among the loaded updates.' : 'Add a source to see its updates here.'}</p>}
      {days.map(day => <section className="updates-day" key={day.key} aria-label={day.label}>
        <h3>{day.label}<span>{day.posts.length} messages</span></h3>
        {day.posts.map(post => {
          const bucket = updateSection(post);
          const job = Array.isArray(post.location_jobs) ? post.location_jobs[0] : post.location_jobs;
          const mapped = (post.events || []).filter(event => locationDisplay(eventMapPoint(event)).mode !== 'unmapped');
          const label = UPDATE_SECTIONS.find(([key]) => key === bucket)[1];
          return <article key={post.id} className="update-card">
            <div className="update-meta"><strong>{sourceNames.get(post.source_id) || 'Source'}</strong>
              <time dateTime={post.published_at}>{post.media_type === 'public_update' ? ((post.events || []).some(event => event.location_assessment?.date_basis === 'observation_date') ? 'Observation date' : 'Publication date') : Number.isFinite(Date.parse(post.published_at)) ? new Date(post.published_at).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }) : 'Unknown time'}</time></div>
            <span className={`update-badge update-${bucket}`}>{label}</span>
            {(post.events || []).some(event => event.location_assessment?.time_status === 'planned') && <p className="update-note">Includes planned or proposed activity; approval or completion is not established.</p>}
            <p className="update-text">{post.media_type === 'public_update' ? (post.text?.split(/\n/)[0] || 'Public notice') : (post.text || 'Media post without a text caption.')}</p>
            {bucket === 'general' && <p className="update-note">No mapped event location is recorded for this message.</p>}
            {job?.status === 'failed' && <p className="update-note">Location processing needs attention. {job.error}</p>}
            {bucket === 'review' && job?.status !== 'failed' && <p className="update-note">Some location, assertion or timing details need review.</p>}
            <div className="update-actions">
              {mapped.map(event => <button key={event.id} onClick={() => onShowLocation(eventMapPoint({ ...event, messages: post }))}>
                Show {event.location_assessment?.mention || 'location'}</button>)}
              {post.url?.startsWith('https://') && <a href={post.url} target="_blank" rel="noreferrer">Original source ↗</a>}
            </div>
          </article>;
        })}
      </section>)}
      {result.more && <button className="button outline small updates-more" disabled={result.loading} onClick={() => {
        setResult(previous => ({ ...previous, loading: true })); setPages(value => value + 1);
      }}>Load older updates</button>}
    </div>
    <footer className="updates-footer">{result.posts.length} messages loaded{result.updatedAt && ` · Updated ${result.updatedAt.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}`}</footer>
  </aside>;
}
