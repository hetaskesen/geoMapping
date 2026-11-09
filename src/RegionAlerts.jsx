import { useEffect, useRef, useState } from 'react';

export default function RegionAlerts({ bounds, state, onView, onClose, onDraw }) {
  const dialog = useRef(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);
  const act = async action => {
    if (busy) return;
    setBusy(true); setError('');
    try { await action(); }
    catch (failure) { setError(failure.message || 'Could not save the change. Please try again.'); }
    finally { setBusy(false); }
  };
  const names = new Map(state.regions.map(region => [region.id, region.name]));
  return <dialog className="modal source-dialog region-alerts-dialog" ref={dialog} aria-labelledby="region-alerts-title" onCancel={event => { if (busy) event.preventDefault(); else onClose(); }}>
    <button className="place-close" onClick={onClose} disabled={busy} aria-label="Close regions and alerts">×</button>
    <span className="eyebrow">REGIONS OF INTEREST</span><h2 id="region-alerts-title">Regions &amp; alerts</h2>
    <p>Save an area to receive in-app alerts for new mapped updates from this map’s sources. A nearby report may still have an approximate location.</p>
    <form className="watch-region-form" onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget;
      const name = new FormData(form).get('name').trim();
      if (!name || !bounds) return;
      void act(async () => { await state.save(name, bounds); form.reset(); onClose(); });
    }}><h3>Choose your area</h3><p className="muted">Draw a rectangular boundary directly on the map. Only updates inside or overlapping that boundary trigger alerts.</p>
      <button type="button" className="button outline small" disabled={busy} onClick={onDraw}>{bounds ? 'Redraw area' : 'Draw an area on the map'}</button>
      {bounds && <p className="muted">Selected boundary: {bounds.south.toFixed(2)}° to {bounds.north.toFixed(2)}° latitude, {bounds.west.toFixed(2)}° to {bounds.east.toFixed(2)}° longitude. The blue area on the map shows your selection.</p>}
      <label>Area name<input name="name" required maxLength={80} placeholder="For example, Erbil and surroundings" /></label>
      <button className="button small" disabled={busy || !bounds || Boolean(state.error)}>{busy ? 'Saving…' : 'Watch this area'}</button>
    </form>
    {(error || state.error) && <p className="form-error" role="alert">{error || state.error}</p>}{state.error && <button className="button outline small" onClick={state.refresh}>Try again</button>}
    <section className="watched-region-list"><h3>Your watched areas</h3>
      {!state.regions.length && <p className="muted">No areas saved for this map yet.</p>}
      {state.regions.map(region => <article key={region.id}><div><strong>{region.name}</strong><span className="muted">{region.enabled ? 'Alerts on' : 'Paused'}</span></div><div className="region-actions"><button onClick={() => { onView(region); onClose(); }}>View area</button><button disabled={busy} onClick={() => act(() => state.toggle(region))}>{region.enabled ? 'Pause alerts' : 'Resume alerts'}</button><button disabled={busy} onClick={() => act(() => state.remove(region))}>Remove</button></div></article>)}
    </section>
    <section className="region-alert-list"><div className="region-alert-heading"><h3>Latest alerts{state.unread > 0 && ` · ${state.unread} unread`}</h3><button disabled={busy || !state.unread} onClick={() => act(state.markAllRead)}>Mark all read</button></div>
      <p className="muted">Alerts start with new reports or observations after an area is saved. They don’t repeat when the same report is processed again. Alerts run independently of the map’s date filter. Email and push delivery are not enabled.</p>
      {!state.alerts.length && <p>No alerts yet. New matching updates will appear here.</p>}
      {state.alerts.map(alert => <article key={alert.id} className={alert.read_at ? '' : 'unread'}><span className="muted">{names.get(alert.region_id)} · {alert.source_title}</span><h4>{alert.title}</h4><p className="muted">{alert.date_basis === 'publication_date' ? 'Published (event date unknown)' : alert.date_basis === 'observation_date' ? 'Observation date' : 'Event date'}: {new Date(alert.event_date).toLocaleDateString(undefined, { ...(alert.date_basis === 'observation_date' ? { timeZone: 'UTC' } : {}), year: 'numeric', month: 'short', day: 'numeric' })}</p><div className="region-actions">{alert.source_url.startsWith('https://') && <a href={alert.source_url} target="_blank" rel="noreferrer">Original source ↗</a>}{!alert.read_at && <button disabled={busy} onClick={() => act(() => state.markRead(alert))}>Mark read</button>}</div></article>)}
      {state.alerts.length >= 100 && <p className="muted">Showing the latest 100 alerts.</p>}
    </section>
  </dialog>;
}
