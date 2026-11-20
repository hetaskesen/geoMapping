import test from 'node:test';
import assert from 'node:assert/strict';
import { groupMapReports, locationCounts } from '../src/lib/locationDisplay.js';
import { groupUpdatesByDay, mergeUpdates, updateSection } from '../src/lib/updates.js';

const mapped = (messageId, reportedAt, coordinates = [44, 36]) => ({
  messageId, reportedAt, coordinates, label: `Report ${messageId}`, assessment: { precision: 'city' },
});
const completed = events => ({ events, location_jobs: { status: 'completed' } });
const event = (status, latitude = null, longitude = null) => ({
  latitude, longitude, location_assessment: { resolution_status: status, precision: 'city' },
});

test('a marker counts distinct messages and keeps newest sent first, even with multiple events', () => {
  const oldest = mapped(1, '2026-11-01T10:00:00Z');
  const newest = mapped(2, '2026-11-07T10:00:00Z');
  const groups = groupMapReports([oldest, newest, { ...newest, label: 'Another event in message 2' }]);
  assert.equal(groups.length, 1);
  assert.equal(groups[0].reports.length, 2);
  assert.deepEqual(groups[0].reports.map(report => report.messageId), [2, 1]);
  assert.equal(groups[0].reports[0].labels.length, 2);
  assert.equal(groups[0].uncertain, true);
  assert.equal(locationCounts([oldest, newest, newest]).messages, 2);
});

test('neighboring coordinates and missing geography are not merged into an invented area', () => {
  const groups = groupMapReports([mapped(1, '2026-11-01', [44, 36]),
    mapped(2, '2026-11-01', [44.001, 36]), mapped(3, '2026-11-01', [null, null])]);
  assert.equal(groups.length, 2);
});

test('shared snapshots deduplicate by original report URL when message IDs are absent', () => {
  const point = { coordinates: [44, 36], sourceUrl: 'https://t.me/source/12', reportedAt: '2026-11-01' };
  assert.equal(groupMapReports([{ ...point, label: 'First event' }, { ...point, label: 'Second event' }])[0].reports.length, 1);
});

test('sections distinguish no geography from failed resolution and processing', () => {
  assert.equal(updateSection(completed([])), 'general');
  assert.equal(updateSection(completed([event('no_geography')])), 'general');
  assert.equal(updateSection(completed([event('no_candidates')])), 'review');
  assert.equal(updateSection(completed([event('selected', 36, 44)])), 'mapped');
  assert.equal(updateSection({ events: [], location_jobs: [{ status: 'running' }] }), 'processing');
  assert.equal(updateSection({ events: [], location_jobs: { status: 'failed' } }), 'failed');
  assert.equal(updateSection({ events: [] }), 'processing');
});

test('partially located messages and uncertain assertions remain in review', () => {
  assert.equal(updateSection(completed([event('selected', 36, 44), event('no_candidates')])), 'review');
  const uncertain = event('selected', 36, 44);
  uncertain.location_assessment.assertion = 'uncertain';
  assert.equal(updateSection(completed([uncertain])), 'review');
});

test('daily updates use viewer-local dates and sent timestamps, not load order', () => {
  const early = { id: 1, published_at: '2026-11-06T10:00:00Z' };
  const later = { id: 2, published_at: '2026-11-06T11:00:00Z' };
  const nextDay = { id: 3, published_at: '2026-11-07T15:00:00Z' };
  const days = groupUpdatesByDay([early, nextDay, later, { id: 4, published_at: null }]);
  assert.deepEqual(days[0].posts.map(post => post.id), [3]);
  assert.deepEqual(days[1].posts.map(post => post.id), [2, 1]);
  assert.equal(days.at(-1).key, 'undated');
});

test('overlapping refresh pages deduplicate messages and retain the latest fetched record', () => {
  const original = { id: 1, published_at: '2026-11-07T10:00:00Z', text: 'Old' };
  const revised = { ...original, text: 'Edited' };
  assert.deepEqual(mergeUpdates([original, revised]), [revised]);
});

test('public notice publication dates remain in New York even for viewers across the date boundary', () => {
  const previousZone = process.env.TZ;
  process.env.TZ = 'Asia/Tokyo';
  try {
    const date = '2026-11-07T17:00:00Z';
    assert.equal(groupUpdatesByDay([{ id: 1, published_at: date, media_type: 'public_update' }])[0].key, '2026-11-07');
    assert.equal(groupUpdatesByDay([{ id: 1, published_at: date }])[0].key, '2026-11-08');
  } finally {
    if (previousZone === undefined) delete process.env.TZ;
    else process.env.TZ = previousZone;
  }
});
