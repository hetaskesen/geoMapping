import { sourceCategory } from './sourceAppearance.js';
export const DEFAULT_LOCATION_THRESHOLD = 80;

export function validCoordinate(value) {
  return Array.isArray(value) && value.length === 2 && value.every(Number.isFinite)
    && Math.abs(value[0]) <= 180 && Math.abs(value[1]) <= 90;
}

// Accept only explicit polygons, never infer a radius from a percentage.
export function validArea(geometry) {
  const polygon = rings => Array.isArray(rings) && rings.length > 0 && rings.every(ring =>
    Array.isArray(ring) && ring.length >= 4 && ring.every(validCoordinate)
    && ring[0][0] === ring.at(-1)[0] && ring[0][1] === ring.at(-1)[1]);
  return geometry?.type === 'Polygon' ? polygon(geometry.coordinates)
    : geometry?.type === 'MultiPolygon' && Array.isArray(geometry.coordinates)
      && geometry.coordinates.length > 0 && geometry.coordinates.every(polygon);
}

export function eventMapPoint(event, source = null) {
  return { coordinates: [event.longitude, event.latitude], label: event.title,
    color: 'primary', sourceCategory: sourceCategory(source, event), assessment: event.location_assessment,
    eventId: event.id, messageId: event.message_id, sourceId: event.messages?.source_id,
    text: event.messages?.text,
    mediaType: event.messages?.media_type,
    sourceUrl: event.messages?.url || event.source_url,
    occurredAt: event.occurred_at,
    reportedAt: event.messages?.published_at || event.reported_at };
}

export function newestFirst(left, right) {
  const timestamp = item => {
    const parsed = Date.parse(item.effective_at || item.occurredAt || item.published_at || item.reportedAt);
    return Number.isFinite(parsed) ? parsed : -Infinity;
  };
  const a = timestamp(left), b = timestamp(right);
  if (a !== b) return a < b ? 1 : -1;
  return String(right.id ?? right.messageId ?? '').localeCompare(String(left.id ?? left.messageId ?? ''), undefined, { numeric: true });
}

export function groupMapReports(points, threshold = DEFAULT_LOCATION_THRESHOLD) {
  const groups = new Map();
  points.forEach((point, index) => {
    const display = locationDisplay(point, threshold);
    if (display.mode !== 'point' && display.mode !== 'uncertain') return;
    const key = JSON.stringify(point.coordinates);
    if (!groups.has(key)) groups.set(key, { key, coordinates: point.coordinates, reports: new Map(), uncertain: false });
    const group = groups.get(key);
    group.uncertain ||= display.mode === 'uncertain';
    const reportId = String(point.messageId ?? point.sourceUrl ?? point.eventId ?? `point-${index}`);
    if (!group.reports.has(reportId)) group.reports.set(reportId, { ...point, descriptions: [], labels: [] });
    const report = group.reports.get(reportId);
    if (!report.descriptions.includes(display.description)) report.descriptions.push(display.description);
    if (!report.labels.includes(point.label)) report.labels.push(point.label);
  });
  return [...groups.values()].map(group => ({ ...group, reports: [...group.reports.values()].sort(newestFirst) }));
}

export function locationCounts(points) {
  const counts = { mapped: 0, unresolved: 0, positions: 0, messages: 0 };
  const positions = new Set();
  const messages = new Set();
  points.forEach((point, index) => {
    const display = locationDisplay(point);
    if (display.mode === 'unmapped') counts.unresolved++;
    else {
      counts.mapped++;
      positions.add(JSON.stringify(display.area || point.coordinates));
      messages.add(String(point.messageId ?? point.sourceUrl ?? point.eventId ?? `point-${index}`));
    }
  });
  counts.positions = positions.size;
  counts.messages = messages.size;
  return counts;
}

export function locationDisplay(point, threshold = DEFAULT_LOCATION_THRESHOLD) {
  const assessment = point.assessment || {};
  const percent = Number.isFinite(assessment.percent) && assessment.percent >= 0
    && assessment.percent <= 100 ? assessment.percent : null;
  const calibrated = assessment.calibrated === true;
  const telegramLocation = assessment.extraction_method === 'telegram_main_location_v1';
  const publisherCoordinates = assessment.extraction_method === 'publisher_coordinates_v1' && assessment.resolution_status === 'source_coordinates';
  const score = publisherCoordinates ? 'Location supplied by the publisher' : percent === null ? 'Location confidence not assessed'
    : `${calibrated ? 'Location confidence' : 'Location evidence score'}: ${percent}%${calibrated ? '' : ' (uncalibrated)'}`;
  const low = !publisherCoordinates && (percent === null || percent < threshold);
  const area = validArea(assessment.geometry) && typeof assessment.geometry_source === 'string'
    && assessment.geometry_source.trim() ? assessment.geometry : null;
  const coordinate = validCoordinate(point.coordinates);
  const mode = area ? 'area' : !coordinate ? 'unmapped'
    : publisherCoordinates || (assessment.precision === 'site' && calibrated && !low) ? 'point' : 'uncertain';
  const precision = typeof assessment.precision === 'string' ? assessment.precision : 'unknown';
  const notes = [score, `Location precision: ${precision}`];
  if (telegramLocation && coordinate) notes.push(`Model-supplied latitude and longitude: ${point.coordinates[1]}, ${point.coordinates[0]}`);
  if (low) notes.push(calibrated && percent !== null && percent < 50
    ? 'Location match is more likely incorrect than correct; review required.'
    : 'Location uncertain; this match may be incorrect.');
  if (mode === 'area') notes.push('Shading shows the supplied geographic area, not a probability distribution or confirmed incident extent.');
  if (mode === 'uncertain') notes.push('Candidate or representative point; exact event location is not established.');
  if (mode === 'unmapped') notes.push('No usable geography; awaiting location review.');
  if (typeof assessment.note === 'string' && assessment.note.trim()) notes.push(assessment.note);
  if (typeof assessment.evidence === 'string' && assessment.evidence.trim()) notes.push(`Source evidence: ${assessment.evidence}`);
  if (assessment.assertion) notes.push(`Report assertion: ${assessment.assertion}`);
  if (assessment.time_status) notes.push(`Timing at publication: ${assessment.time_status}`);
  if (mode === 'unmapped' && Array.isArray(assessment.candidates)) {
    const names = assessment.candidates.map(candidate => candidate.display_name).filter(name => typeof name === 'string');
    if (names.length) notes.push(`Candidates for review: ${names.join('; ')}`);
  }
  if (point.reportedAt && Number.isFinite(Date.parse(point.reportedAt))) notes.push(assessment.date_basis === 'observation_date'
    ? `Observation date: ${new Date(point.reportedAt).toLocaleDateString(undefined, { timeZone: 'UTC', year: 'numeric', month: 'long', day: 'numeric' })}`
    : assessment.date_basis === 'publication_date'
    ? `Publication date: ${new Date(point.reportedAt).toLocaleDateString(undefined, { timeZone: 'America/New_York' })}`
    : `Published: ${new Date(point.reportedAt).toLocaleString()}`);
  if (area) notes.push(`Boundary source: ${assessment.geometry_source}`);
  return { mode, area, percent, low, description: [point.label, ...notes].join('\n') };
}

export function geographicBounds(points) {
  const coordinates = [];
  for (const point of points) {
    const display = locationDisplay(point);
    if (display.area) {
      const polygons = display.area.type === 'Polygon' ? [display.area.coordinates] : display.area.coordinates;
      polygons.forEach(rings => rings.forEach(ring => coordinates.push(...ring)));
    } else if (validCoordinate(point.coordinates)) coordinates.push(point.coordinates);
  }
  if (!coordinates.length) return null;
  return coordinates.reduce((bounds, [lon, lat]) => [
    [Math.min(bounds[0][0], lon), Math.min(bounds[0][1], lat)],
    [Math.max(bounds[1][0], lon), Math.max(bounds[1][1], lat)],
  ], [[180, 90], [-180, -90]]);
}
