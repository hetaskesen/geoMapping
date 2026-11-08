import test from 'node:test';
import assert from 'node:assert/strict';
import { filterPostByEventDate } from '../src/lib/eventDates.js';
import { sourceHistoryWindows } from '../src/lib/sourceHistory.js';
import { normalizeMapBounds, regionBounds, regionsGeoJSON } from '../src/lib/regions.js';

const windows = { a: { since: '2026-11-01T00:00:00Z', until: '2026-11-08T12:00:00Z' } };

test('known event dates override publication dates in both directions', () => {
  assert.equal(filterPostByEventDate({ source_id: 'a', published_at: '2026-11-08T00:00:00Z', events: [{ occurred_at: '2026-10-01T00:00:00Z' }] }, windows), null);
  const result = filterPostByEventDate({ source_id: 'a', published_at: '2026-01-01T00:00:00Z', events: [{ occurred_at: '2026-11-05T00:00:00Z' }] }, windows);
  assert.equal(result.effective_at, '2026-11-05T00:00:00Z');
});

test('mixed reports keep only matching events and fall back honestly when dates are unknown', () => {
  const result = filterPostByEventDate({ source_id: 'a', published_at: '2026-11-04T00:00:00Z', events: [
    { occurred_at: '2026-11-03T00:00:00Z' }, { occurred_at: '2026-10-01T00:00:00Z' }, {},
    { occurred_at: '2027-01-01T00:00:00Z' },
  ] }, windows);
  assert.equal(result.events.length, 2);
  assert.equal(result.effective_at, '2026-11-04T00:00:00Z');
  assert.equal(filterPostByEventDate({ source_id: 'a', published_at: 'invalid', events: [] }, windows), null);
});

test('all-history still excludes future events and preserves the Free limit', () => {
  const now = Date.parse('2026-11-08T12:00:00Z');
  assert.equal(sourceHistoryWindows([{ id: 'a' }], 0, {}, false, now).a.since, null);
  assert.equal(sourceHistoryWindows([{ id: 'a' }], 0, {}, true, now).a.since, '2026-10-25T12:00:00.000Z');
});

test('viewport regions normalize world wrapping and render date-line rectangles using the short route', () => {
  const box = { getWest: () => 170, getEast: () => 190, getSouth: () => -10, getNorth: () => 10 };
  const region = normalizeMapBounds(box);
  assert.deepEqual(region, { west: 170, east: -170, south: -10, north: 10 });
  assert.deepEqual(regionBounds(region), [[170,-10],[190,10]]);
  const geometry = regionsGeoJSON([{ ...region, name: 'Pacific', enabled: true }]).features[0].geometry;
  assert.deepEqual(geometry.coordinates[0][0], geometry.coordinates[0].at(-1));
  assert.deepEqual(normalizeMapBounds({ ...box, getWest: () => -250, getEast: () => 250 }), { west: -180, east: 180, south: -10, north: 10 });
});
