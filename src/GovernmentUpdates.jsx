import { useEffect, useRef, useState } from 'react';
import { supabase } from './lib/supabase.js';
import registry from '../government/public_sources.json';

const LABELS = { queued: 'Queued', running: 'Checking notices', completed: 'Checked', partial: 'Partial import', needs_review: 'Needs review', failed: 'Import failed' };

export function PublicUpdatesDialog({ sourceId, onSubmit, onClose, busy }) {
  const dialog = useRef(null);
  const [topics, setTopics] = useState(registry.providers.map(provider => provider.key));
  const [loading, setLoading] = useState(Boolean(sourceId));
  const [error, setError] = useState('');
  useEffect(() => {
    dialog.current.showModal();
  }, []);
  useEffect(() => {
    let active = true;
    if (sourceId) supabase.from('government_imports').select('provider_key').eq('source_id', sourceId).then(result => {
      if (!active) return;
      if (result.error) setError(result.error.message);
      else setTopics(result.data.map(job => job.provider_key));
      setLoading(false);
    });
    return () => { active = false; };
  }, [sourceId]);
  return <dialog className="modal source-dialog public-updates-dialog" ref={dialog} onCancel={onClose} aria-labelledby="public-updates-title">
    <form onSubmit={async event => {
      event.preventDefault();
      setError('');
      try { await onSubmit(topics); } catch (failure) { setError(failure.message); }
    }}>
      <button type="button" className="place-close" onClick={onClose} aria-label="Close public updates">×</button>
      <span className="eyebrow">UNITED STATES · NATIONWIDE</span>
      <h2 id="public-updates-title">Get public updates</h2>
      <p>Follow all topics or choose the ones you need. Notices come from the Federal Register.</p>
      <fieldset disabled={loading || busy}><legend>Topics</legend>
        <label className="public-topic-option">
          <input type="checkbox" checked={topics.length === registry.providers.length} onChange={event => setTopics(event.target.checked ? registry.providers.map(provider => provider.key) : [])} />
          <span><strong>All topics</strong><small>Infrastructure, funding and environment</small></span>
        </label>
        {registry.providers.map(provider => <label className="public-topic-option" key={provider.key}>
          <input type="checkbox" checked={topics.includes(provider.key)} onChange={event => setTopics(previous => event.target.checked ? [...previous, provider.key] : previous.filter(key => key !== provider.key))} />
          <span><strong>{provider.title}</strong><small>{provider.description}</small></span>
        </label>)}
      </fieldset>
      <p className="muted">Uses one source slot. Includes the last 30 days of notices, checked daily. Notices with a usable location appear on the map; all notices appear in Daily updates.</p>
      {sourceId && <p className="muted">Remove a topic to hide its notices from this map.</p>}
      {error && <p className="form-error" role="alert">{error}</p>}
      <button className="button" disabled={busy || loading || !topics.length}>{busy ? 'Saving…' : 'Save topics'}</button>
    </form>
  </dialog>;
}

export default function GovernmentUpdates({ sourceId, onRefresh }) {
  const [result, setResult] = useState({ jobs: [], error: '', locations: null });
  const [retrying, setRetrying] = useState(false);
  const [retryMessage, setRetryMessage] = useState('');
  const retryLocations = async () => {
    setRetrying(true); setRetryMessage('');
    try {
      const { data, error } = await supabase.rpc('retry_public_update_locations', { target_source: sourceId });
      if (error) throw error;
      setRetryMessage(`${data} ${data === 1 ? 'update' : 'updates'} queued for another location check.`);
    } catch { setRetryMessage('Could not queue another location check. Please try again.'); }
    finally { setRetrying(false); }
  };
  useEffect(() => {
    let active = true;
    let pending = false;
    const load = async () => {
      if (pending) return;
      pending = true;
      try {
        const [jobs, locations] = await Promise.all([
          supabase.from('government_imports').select('provider_key,status,document_count,detail,checked_at').eq('source_id', sourceId),
          supabase.rpc('location_job_summary', { target_source: sourceId }),
        ]);
        if (active) setResult({ jobs: jobs.data || [], locations: locations.data, error: jobs.error?.message || locations.error?.message || '' });
      } catch (error) {
        if (active) setResult(previous => ({ ...previous, error: error.message }));
      } finally { pending = false; }
    };
    load();
    const timer = setInterval(load, 5000);
    return () => { active = false; clearInterval(timer); };
  }, [sourceId]);
  const jobs = new Map(result.jobs.map(job => [job.provider_key, job]));
  const providers = registry.providers.filter(provider => jobs.has(provider.key));
  return <section className="government-coverage" aria-label="U.S. public update sources">
    <p>Federal Register notices, collected once and shared across maps.</p>
    <p>New notices are checked daily. Your date filter controls which notices you see. A proposal is not an approval; a grant opportunity is not an award.</p>
    {result.error && <p role="alert">{result.error}</p>}
    <p role="status">{result.jobs.filter(job => job.checked_at).length} / {providers.length} topic feeds checked. Counts below may overlap when a notice matches multiple topics.</p>
    {result.locations && <p>Location processing: {result.locations.queued} queued · {result.locations.running} processing · {result.locations.completed} processed</p>}
    {result.locations?.failed > 0 && <button className="button outline small" disabled={retrying} onClick={retryLocations}>{retrying ? 'Queuing updates…' : 'Recheck unavailable locations'}</button>}
    {retryMessage && <p role="status">{retryMessage}</p>}
    <button className="button outline small" disabled={!providers.length} onClick={() => onRefresh([...jobs.keys()])}>Refresh public updates</button>
    <p className="muted">Nationwide policies and updates without usable geography stay in Daily updates. Partial imports may omit notices or include only official titles and abstracts.</p>
    <div className="public-source-list" tabIndex={0} aria-label="Sources by topic">{providers.map(provider => {
      const job = jobs.get(provider.key);
      return <details key={provider.key}>
        <summary>{provider.title} <span>{LABELS[job.status]}</span></summary>
        <p>{provider.description}</p>
        {job.checked_at && <p>Last checked: {new Date(job.checked_at).toLocaleString()} · {job.document_count} notices in latest check</p>}
        {job.detail && <p>{job.detail}</p>}
        <a href={provider.url} target="_blank" rel="noreferrer">Browse official notices ↗</a>
      </details>;
    })}</div>
  </section>;
}
