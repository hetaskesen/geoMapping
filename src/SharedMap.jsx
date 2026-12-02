import { useEffect, useRef, useState } from 'react';
import { recordUserEvent } from './lib/userEvents.js';
import { shareFilterDescription } from './lib/shareFilters.js';
import MapGraphic from './MapGraphic.jsx';
import { eventMapPoint } from './lib/locationDisplay.js';
import { setupError, supabase } from './lib/supabase.js';

export default function SharedMap({ token, user }) {
  const [data, setData] = useState(null);
  const viewedUser = useRef(null);
  const visitId = useRef(crypto.randomUUID());
  useEffect(() => {
    if (!user) { viewedUser.current = null; return; }
    if (!data || viewedUser.current === user.id) return;
    viewedUser.current = user.id;
    void recordUserEvent('map_viewed', `map_viewed:${crypto.randomUUID()}`, null, token);
  }, [data, user, token]);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    let retryTimer;
    if (!supabase) return;
    const load = async (retry = true) => {
      try {
        const { data, error } = await supabase.rpc('read_map_share', { share_token: token, visit_id: visitId.current });
        if (error) throw error;
        if (active) { setError(''); setData(data); }
      } catch (error) {
        if (!active) return;
        if (error.code === '57014') {
          setError(retry ? 'The shared map is taking longer to load. We’ll try again shortly.' : 'The shared map is taking longer to load. Try refreshing in a moment.');
          if (retry) retryTimer = setTimeout(() => load(false), 3000);
        } else {
          setData(null);
          setError(error.message);
        }
      }
    };
    load();
    return () => { active = false; clearTimeout(retryTimer); };
  }, [token, user?.id, revision]);
  const rememberMap = () => sessionStorage.setItem('geomapper-return-share', token);
  if (setupError || (error && !data)) return <main className="gate section-wrap"><p role="status">{error || setupError}</p><button className="button" onClick={() => setRevision(value => value + 1)}>Retry</button></main>;
  if (!data) return <main className="gate section-wrap" role="status">Loading shared map…</main>;
  const points = data.events.map(eventMapPoint);
  const filterDescription = shareFilterDescription(data.filter_days);
  return <main className="section-wrap page-content"><div className="page-heading"><span className="eyebrow">SHARED MAP</span><h1>{data.name}</h1><p>{data.snapshot ? `Snapshot shared ${new Date(data.shared_at).toLocaleString()}` : 'Current events from this shared map'} · {data.events.length} mapped locations</p>{filterDescription && <p>{filterDescription} · Event or observation dates; publication date when unknown.</p>}{data.snapshot ? <p><a href="#login" onClick={rememberMap}>Log in</a> or <a href="#signup" onClick={rememberMap}>create a free account</a> to see later updates within the shared date ranges.</p> : <button className="button small" onClick={() => setRevision(value => value + 1)}>Refresh events</button>}{error && <p role="status">{error}</p>}</div><div className="shared-map-canvas"><MapGraphic interactive points={points} shareToken={token} /></div>{!data.events.length && <p>No events have been uploaded for this view yet.</p>}<p className="muted">These are source reports. Geo Mapper does not independently verify them.</p></main>;
}
