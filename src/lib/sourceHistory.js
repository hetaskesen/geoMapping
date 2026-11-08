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
      ? `and(source_id.eq.${source.id},published_at.gte.${new Date(now - days * 86400000).toISOString()})`
      : `source_id.eq.${source.id}`;
  }).join(',');
}
