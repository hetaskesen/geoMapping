import { useCallback, useEffect, useState } from 'react';
import { supabase } from './supabase.js';

export function useRegionAlerts(mapId) {
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState({ mapId: null, regions: [], alerts: [], unread: 0, error: '' });
  const refresh = useCallback(() => setRevision(value => value + 1), []);
  useEffect(() => {
    if (!mapId || !supabase) return;
    let active = true;
    let pending = false;
    const load = async () => {
      if (pending) return;
      pending = true;
      try {
        const regions = await supabase.from('watched_regions').select('*').eq('map_id', mapId).order('created_at');
        if (regions.error) throw regions.error;
        const ids = regions.data.map(region => region.id);
        let alerts = [], unread = 0;
        if (ids.length) {
          const [recent, count] = await Promise.all([
            supabase.from('region_alerts').select('*').in('region_id', ids).order('created_at', { ascending: false }).limit(100),
            supabase.from('region_alerts').select('id', { count: 'exact', head: true }).in('region_id', ids).is('read_at', null),
          ]);
          if (recent.error || count.error) throw recent.error || count.error;
          alerts = recent.data; unread = count.count || 0;
        }
        if (active) setResult({ mapId, regions: regions.data, alerts, unread, error: '' });
      } catch { if (active) setResult(previous => ({ ...(previous.mapId === mapId ? previous : { regions: [], alerts: [], unread: 0 }), mapId, error: 'Regions and alerts are temporarily unavailable. Please try again.' })); }
      finally { pending = false; }
    };
    load();
    const resume = () => { if (!document.hidden) load(); };
    const timer = setInterval(resume, 15000);
    document.addEventListener('visibilitychange', resume);
    return () => { active = false; clearInterval(timer); document.removeEventListener('visibilitychange', resume); };
  }, [mapId, revision]);
  const regions = result.mapId === mapId ? result.regions : [];
  const mutate = async query => {
    const { error } = await query;
    if (error) throw error;
    refresh();
  };
  return {
    regions, alerts: result.mapId === mapId ? result.alerts : [], unread: result.mapId === mapId ? result.unread : 0,
    error: result.mapId === mapId ? result.error : '', refresh,
    save: (name, bounds) => mutate(supabase.from('watched_regions').insert({ map_id: mapId, name, ...bounds })),
    toggle: region => mutate(supabase.from('watched_regions').update({ enabled: !region.enabled }).eq('id', region.id)),
    remove: region => mutate(supabase.from('watched_regions').delete().eq('id', region.id)),
    markRead: alert => mutate(supabase.from('region_alerts').update({ read_at: new Date().toISOString() }).eq('id', alert.id)),
    markAllRead: () => regions.length ? mutate(supabase.from('region_alerts').update({ read_at: new Date().toISOString() }).in('region_id', regions.map(region => region.id)).is('read_at', null)) : Promise.resolve(),
  };
}
