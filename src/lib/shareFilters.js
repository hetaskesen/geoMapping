import { historyDaysForSource } from './sourceHistory.js';

export function buildShareFilters(sources, defaultDays, overrides, free) {
  return sources.map(source => ({ source_id: source.id, days: historyDaysForSource(source.id, defaultDays, overrides, free) }));
}

export function shareFilterDescription(days) {
  if (!Array.isArray(days)) return null;
  const unique = [...new Set(days)];
  if (!unique.length) return 'No sources included';
  if (unique.length > 1) return 'Source-specific date ranges';
  return unique[0] === 0 ? 'All available history' : `Last ${unique[0]} ${unique[0] === 1 ? 'day' : 'days'}`;
}
