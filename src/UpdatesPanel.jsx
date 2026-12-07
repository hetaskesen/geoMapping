import LocationCorrection from './LocationCorrection.jsx';
import { useEffect, useState } from 'react';
import { supabase } from './lib/supabase.js';
import { eventMapPoint, locationDisplay } from './lib/locationDisplay.js';
import { groupUpdatesByDay, UPDATE_SECTIONS, updateSection } from './lib/updates.js';

import { loadUpdates } from './lib/loadUpdates.js';
const SECTION_NOTES = {
  all: 'All source updates in your selected date ranges.',
  mapped: 'Updates with a map location. Some also need review.',
  review: 'Updates with unresolved location, assertion or timing details.',
  general: 'Messages retained without a mapped event location.',
  processing: 'Imported messages awaiting location processing.',
  failed: 'Updates that location processing could not place on the map.',
};

export default function UpdatesPanel({ sources, historyFilter, historyWindows, refreshKey, onRefresh, onShowLocation }) {
  const [correctionReport, setCorrectionReport] = useState(null);
  const [section, setSection] = useState('all');
  const [sourceId, setSourceId] = useState('all');
  const [pages, setPages] = useState(1);
  const [result, setResult] = useState({ posts: [], loading: true, error: '', more: false, updatedAt: null, counts: {}, matching: 0 });
  const scope = sources.map(source => source.id).sort().join(',');
  useEffect(() => {
    let active = true;
    let pending = false;
    const load = async () => {
      if (pending) return;
      pending = true;
      try {
        const next = await loadUpdates(supabase, { sourceIds: scope ? scope.split(',') : [], sourceId, historyFilter, historyWindows, section, pages, active: () => active });
        if (active && next) setResult(previous => ({
          ...next,
          posts: JSON.stringify(previous.posts) === JSON.stringify(next.posts) ? previous.posts : next.posts,
          loading: false, error: '', updatedAt: new Date(),
        }));
      } catch (error) {
        if (active) setResult(previous => ({ ...previous, loading: false, error: error.code === '57014'
          ? 'Updates are taking longer to load. We’ll check again shortly.'
          : 'Could not refresh updates. We’ll check again shortly.' }));
      } finally {
        pending = false;
      }
    };
    load();
    const resume = () => { if (!document.hidden) load(); };
    document.addEventListener('visibilitychange', resume);
    const timer = setInterval(() => { if (!document.hidden) load(); }, 15000);
    return () => { active = false; clearInterval(timer); document.removeEventListener('visibilitychange', resume); };
  }, [scope, pages, refreshKey, historyFilter, historyWindows, sourceId, section]);

  const sourceNames = new Map(sources.map(source => [source.id, source.title]));
  const days = groupUpdatesByDay(result.posts);
  return <aside className="updates-panel" aria-label="Daily source updates">
    <header className="updates-header"><div><span className="eyebrow">YOUR SOURCES</span><h2>Daily updates</h2></div>
      <button className="secondary-link" onClick={onRefresh} disabled={result.loading}>{result.loading ? 'Checking…' : 'Refresh'}</button></header>
    <label className="updates-source-filter">Source<select value={sourceId} onChange={event => { setPages(1); setSourceId(event.target.value); }}>
      <option value="all">All sources</option>{sources.map(source => <option key={source.id} value={source.id}>{source.title}</option>)}
    </select></label>
    <div className="updates-sections" role="group" aria-label="Update sections">{UPDATE_SECTIONS.map(([key, title]) =>
      <button key={key} aria-pressed={section === key} onClick={() => { setPages(1); setSection(key); }}>{title}
        <span>{result.counts[key] ?? '…'}</span></button>)}</div>
    <p className="updates-caption">Newest first · Event or observation date; publication date when unknown</p>
    <p className="updates-caption">{SECTION_NOTES[section]}</p>
    <p className="updates-caption">{result.updatedAt ? `Last checked ${result.updatedAt.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}` : 'Waiting for first check…'}</p>
    {result.error && <p className="updates-caption" role="status">{result.error}</p>}
    {!result.loading && !result.error && result.counts.all > 0 && <p className="updates-caption" role="status">
      {result.counts.processing > 0 ? `${result.counts.processing} updates waiting for or undergoing location processing. This panel checks automatically. If updates remain queued, location processing may be unavailable.`
        : 'Location processing has finished for the updates in this date range.'}
      {result.counts.review > 0 && ' Open Needs review to inspect unresolved location, assertion or timing details.'}
      {result.counts.failed > 0 && section !== 'failed' && ' Open Location unavailable to read those updates.'}
      {result.counts.mapped === 0 && ' No map locations are available in this date range.'}
    </p>}
    <div className="updates-scroll" tabIndex={0} aria-label="Messages by sent date" aria-busy={result.loading}>
      {result.loading && !result.posts.length && <p role="status">Loading updates…</p>}
      {!result.loading && !result.error && !result.posts.length && <div className="updates-empty">
        <p>{!sources.length ? 'Add a source to see its updates here.'
          : result.counts.all > 0 ? 'No updates match this section. Try All updates or choose another source.'
            : 'No imported updates are available for this source and date range. Select a source in the sidebar to check collection progress, or widen its history range.'}</p>
        {sources.length > 0 && (section !== 'all' || sourceId !== 'all') && <button className="button outline small" onClick={() => { setPages(1); setSection('all'); setSourceId('all'); }}>Show all sources and updates</button>}
      </div>}
      {days.map(day => <section className="updates-day" key={day.key} aria-label={day.label}>
        <h3>{day.label}<span>{day.posts.length} messages</span></h3>
        {day.posts.map(post => {
          const bucket = updateSection(post);
          const job = Array.isArray(post.location_jobs) ? post.location_jobs[0] : post.location_jobs;
          const mapped = (post.events || []).filter(event => locationDisplay(eventMapPoint(event)).mode !== 'unmapped');
          const unresolved = (post.events || []).find(event => event.location_assessment?.extraction_method === 'telegram_main_location_v1'
            && event.latitude == null && event.longitude == null)?.location_assessment;
          const label = UPDATE_SECTIONS.find(([key]) => key === bucket)[1];
          return <article key={post.id} className="update-card">
            <div className="update-meta"><strong>{sourceNames.get(post.source_id) || 'Source'}</strong>
              <time dateTime={post.effective_at || post.published_at}>{post.media_type === 'public_update' ? ((post.events || []).some(event => event.location_assessment?.date_basis === 'observation_date') ? 'Observation date' : (post.events || []).some(event => event.occurred_at) ? 'Event date' : 'Published (event date unknown)') : Number.isFinite(Date.parse(post.published_at)) ? `${(post.events || []).some(event => event.occurred_at) ? 'Event' : 'Published'} ${new Date(post.effective_at || post.published_at).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}` : 'Unknown time'}</time></div>
            <span className={`update-badge update-${bucket}`}>{label}</span>
            {(post.events || []).some(event => event.location_assessment?.time_status === 'planned') && <p className="update-note">Includes planned or proposed activity; approval or completion is not established.</p>}
            <p className="update-text">{post.media_type === 'public_update' ? (post.text?.split(/\n/)[0] || 'Public notice') : (post.text || 'Media post without a text caption.')}</p>
            {(post.events || []).length > 0 && !(post.events || []).some(event => event.occurred_at) && <p className="update-note">Event date unknown · using publication date.</p>}
            {bucket === 'general' && <p className="update-note">No mapped event location is recorded for this message.</p>}
            {bucket === 'processing' && <p className="update-note">{job?.status === 'running' ? 'Finding event locations now.' : 'Waiting for location processing.'} This panel updates automatically.</p>}
            {bucket === 'review' && <p className="update-note">Some location, assertion or timing details need review.</p>}
            {unresolved && <p className="update-note">{unresolved.mention} ({unresolved.precision}) · Coordinates unavailable</p>}
            <div className="update-actions">
              {mapped.map(event => <span key={event.id} className="update-location-actions"><button onClick={() => onShowLocation(eventMapPoint({ ...event, messages: post }))}>Show {event.location_assessment?.mention || 'location'}</button><button className="location-correction-trigger" aria-label={`Incorrect region for ${event.location_assessment?.mention || event.title}`} onClick={() => setCorrectionReport(eventMapPoint({ ...event, messages: post }))}>Incorrect region</button></span>)}
              {post.url?.startsWith('https://') && <a href={post.url} target="_blank" rel="noreferrer">Original source ↗</a>}
            </div>
          </article>;
        })}
      </section>)}
      {result.more && <button className="button outline small updates-more" disabled={result.loading} onClick={() => {
        setResult(previous => ({ ...previous, loading: true })); setPages(value => value + 1);
      }}>Show more updates</button>}
    </div>
    {correctionReport && <LocationCorrection report={correctionReport} onClose={() => setCorrectionReport(null)} />}
    <footer className="updates-footer">{result.posts.length} of {result.matching} matching updates loaded</footer>
  </aside>;
}
