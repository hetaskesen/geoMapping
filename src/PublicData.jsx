import { useEffect, useRef, useState } from 'react';
import registry from '../government/natural_sources.json';
import { supabase } from './lib/supabase.js';

export function PublicDataDialog({ sources, sourceLimit, busy, onAdd, onGovernment, onClose }) {
  const dialog = useRef(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);
  const full = sources.length >= sourceLimit;
  return <dialog className="modal source-dialog public-data-dialog" ref={dialog} aria-labelledby="public-data-title" onCancel={onClose}>
    <button className="place-close" aria-label="Close public data" onClick={onClose}>×</button>
    <span className="eyebrow">SHARED PUBLIC SOURCES</span><h2 id="public-data-title">Add public data</h2>
    <p>Follow official feeds alongside your Telegram sources. Each feed uses one source slot.</p>
    {registry.providers.map(provider => {
      const exists = sources.some(source => source.kind === 'public_data' && source.url === provider.url);
      return <section className="public-data-option" key={provider.key}><h3>{provider.title}</h3><p>{provider.description}</p><button className="button outline small" disabled={busy || (full && !exists)} onClick={async () => { setError(''); try { await onAdd(provider.key); } catch { setError('Could not save this source. Please try again.'); } }}>{busy ? 'Saving…' : exists ? 'Open source' : 'Add source'}</button></section>;
    })}
    <section className="public-data-option"><h3>U.S. public notices</h3><p>Federal Register infrastructure, funding and environmental notices.</p><button className="button outline small" disabled={busy || (full && !sources.some(source => source.kind === 'public_updates'))} onClick={onGovernment}>Choose topics</button></section>
    {full && <p className="muted">Your source slots are full. Remove a source to add another feed.</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
  </dialog>;
}

export default function PublicDataDetails({ source }) {
  const provider = registry.providers.find(provider => provider.url === source.url);
  const [result, setResult] = useState({ job: null, error: '' });
  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const { data, error } = await supabase.from('government_imports').select('status,document_count,detail,checked_at').eq('source_id', source.id).single();
        if (active) setResult({ job: data, error: error?.message || '' });
      } catch { if (active) setResult(previous => ({ ...previous, error: 'Could not load feed status.' })); }
    };
    load();
    const timer = setInterval(load, 15000);
    return () => { active = false; clearInterval(timer); };
  }, [source.id]);
  return <section className="public-data-details"><p>{provider?.description}</p><p>Locations come directly from the publisher. Dates show observations, which may be approximate. A natural event and a nearby Telegram report are separate reports.</p>
    <p className="muted">{provider?.key === 'usgs_earthquakes' ? 'Checked every 15 minutes.' : 'Checked hourly.'} Includes observations from the last 30 days; your date filters control what appears.</p>
    {result.error && <p role="alert">{result.error}</p>}
    {result.job && <p role="status">{result.job.status === 'completed' ? 'Feed checked' : result.job.status === 'failed' ? 'Feed check failed; retry scheduled' : result.job.status === 'partial' ? 'Some records need review' : 'Waiting for the next shared feed check'}{result.job.checked_at && ` · ${result.job.document_count} records · ${new Date(result.job.checked_at).toLocaleString()}`}</p>}
    {result.job?.detail && <p className="muted">{result.job.detail}</p>}
  </section>;
}
