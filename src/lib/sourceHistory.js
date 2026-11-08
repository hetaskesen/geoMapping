export function historyDaysForSource(sourceId, defaultDays, overrides, free) {
  const days = overrides[sourceId] ?? defaultDays;
  return free ? Math.min(days || 14, 14) : days;
}

// Apply each source's time window before pagination, so older posts from one
// source cannot crowd out another source's matching updates.
export function sourceHistoryFilter(sources, defaultDays, overrides, free, now) {
  return sources.map(source => {
    const days = historyDaysForSource(source.id, defaultDays, overrides, free);
    return days
      ? `and(source_id.eq.${source.id},effective_at.gte.${new Date(now - days * 86400000).toISOString()})`
      : `source_id.eq.${source.id}`;
  }).join(',');
}

export const DEFAULT_SOURCE_HISTORY = { historyDays: 14, sourceHistoryDays: {} };
const HISTORY_OPTIONS = new Set([0, 1, 3, 7, 14, 30]);

export function readSourceHistory(userId, storage) {
  try {
    const saved = JSON.parse((storage ?? globalThis.localStorage).getItem(`geomapper-source-history:${userId}`));
    if (!saved || typeof saved !== 'object' || Array.isArray(saved)) return {};
    return Object.fromEntries(Object.entries(saved).filter(([, value]) => value && typeof value === 'object' && !Array.isArray(value)).map(([mapId, value]) => [mapId, {
      historyDays: HISTORY_OPTIONS.has(value.historyDays) ? value.historyDays : 14,
      sourceHistoryDays: Object.fromEntries(Object.entries(value.sourceHistoryDays && typeof value.sourceHistoryDays === 'object' ? value.sourceHistoryDays : {}).filter(([, days]) => HISTORY_OPTIONS.has(days))),
    }]));
  } catch { return {}; }
}

export function saveSourceHistory(userId, preferences, storage) {
  try {
    (storage ?? globalThis.localStorage).setItem(`geomapper-source-history:${userId}`, JSON.stringify(preferences));
  } catch { /* Filters still work when browser storage is unavailable. */ }
}

export function sourceHistoryWindows(sources, defaultDays, overrides, free, now) {
  return Object.fromEntries(sources.map(source => {
    const days = historyDaysForSource(source.id, defaultDays, overrides, free);
    return [source.id, { since: days ? new Date(now - days * 86400000).toISOString() : null, until: new Date(now).toISOString() }];
  }));
}
