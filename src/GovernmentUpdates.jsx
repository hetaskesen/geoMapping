import { useEffect, useState } from 'react';
import { supabase } from './lib/supabase.js';
import registry from '../government/ny_counties.json';

const LABELS = { queued: 'Queued', running: 'Checking records', completed: 'API checked', partial: 'Partial coverage', needs_review: 'Needs review', failed: 'Collection failed' };

export default function GovernmentUpdates({ sourceId, onRefresh }) {
  const [result, setResult] = useState({ jobs: [], error: '', locations: null });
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
      } finally { pending = false; }
    };
    load();
    const timer = setInterval(load, 5000);
    return () => { active = false; clearInterval(timer); };
  }, [sourceId]);
  const jobs = new Map(result.jobs.map(job => [job.provider_key, job]));
  const counties = registry.providers.flatMap(provider => provider.counties.map(county => ({ county, provider, job: jobs.get(provider.key) })))
    .sort((a, b) => a.county.localeCompare(b.county));
  const checked = counties.filter(({ job }) => job?.checked_at).length;
  return <section className="government-coverage" aria-label="New York government coverage">
    <p>All 62 New York counties · NYC Council records cover the five NYC counties and are imported once.</p>
    <p>Collects dated agendas, minutes and resolutions from the last 90 days, plus upcoming agendas within 30 days. Checks repeat daily while the worker runs.</p>
    <p>Dates refer to meetings or records, rather than when they were published. A proposal does not establish approval. Countywide policies may have no map point.</p>
    {result.error && <p role="alert">{result.error}</p>}
    <p role="status">{checked} / 62 counties checked · {result.jobs.reduce((sum, job) => sum + job.document_count, 0)} records found in latest checks</p>
    {result.locations && <p>Location processing: {result.locations.queued} queued · {result.locations.running} processing · {result.locations.completed} processed · {result.locations.failed} failed</p>}
    <button className="button outline small" onClick={onRefresh}>Check government updates again</button>
    <p className="muted">Partial coverage and needs review mean records may be missing. An empty result does not mean there were no government updates.</p>
    <div className="government-county-list" tabIndex={0} aria-label="Coverage by county">{counties.map(({ county, provider, job }) =>
      <details key={county}>
        <summary>{county} <span>{LABELS[job?.status] || 'Awaiting queue'}</span></summary>
        <p>{provider.key === 'nyc' ? 'Shared NYC Council coverage. Borough and community boards are not included.' : 'County-level meeting record discovery; towns and villages are not included.'}</p>
        {job?.checked_at && <p>Last checked: {new Date(job.checked_at).toLocaleString()} · {job.document_count} records</p>}
        {job?.detail && <p>{job.detail}</p>}
        <a href={provider.url} target="_blank" rel="noreferrer">Official records website ↗</a>
      </details>)}</div>
  </section>;
}
