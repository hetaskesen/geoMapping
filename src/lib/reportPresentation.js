export function reportPresentation(report) {
  const observation = report.assessment?.date_basis === 'observation_date';
  const baseTitle = report.mediaType === 'public_update'
    ? (report.text?.split(/\n/)[0] || report.labels?.[0] || report.label || '')
    : (report.labels?.join('\n') || report.label || '');
  const categories = (report.assessment?.categories || []).filter(value => typeof value === 'string' && value.trim());
  // Existing NASA imports predate category metadata; iceberg titles are explicit.
  if (observation && !categories.length && /^iceberg\b/i.test(baseTitle)) categories.push('Sea and lake ice');
  const title = observation && categories.length ? `${baseTitle} · ${categories.join(', ')}` : baseTitle;
  const validDate = Number.isFinite(Date.parse(report.occurredAt || report.reportedAt));
  const date = !validDate ? 'Date unavailable' : observation
    ? new Date(report.occurredAt || report.reportedAt).toLocaleDateString(undefined, { timeZone: 'UTC', year: 'numeric', month: 'long', day: 'numeric' })
    : report.assessment?.date_basis === 'publication_date'
      ? new Date(report.occurredAt || report.reportedAt).toLocaleDateString(undefined, { timeZone: 'America/New_York' })
      : new Date(report.occurredAt || report.reportedAt).toLocaleString();
  return { observation, title, date, dateLabel: report.occurredAt ? 'Event date' : 'Published (event date unknown)', observationLabel: report.assessment?.geometry ? 'Latest reported area' : 'Latest reported position' };
}
