import test from 'node:test';
import assert from 'node:assert/strict';
import { reportPresentation } from '../src/lib/reportPresentation.js';

const iceberg = { mediaType: 'public_update', text: 'Iceberg B22K', labels: ['Iceberg B22K'],
  reportedAt: '2026-10-30T00:00:00Z', assessment: { date_basis: 'observation_date' } };

test('existing iceberg observations show the category and UTC observation day without an invented time', () => {
  const result = reportPresentation(iceberg);
  assert.equal(result.title, 'Iceberg B22K · Sea and lake ice');
  assert.equal(result.observationLabel, 'Latest reported position');
  assert.match(result.date, /30/);
  assert.doesNotMatch(result.date, /29|:|AM|PM/);
});

test('publisher categories work for new imports and shared snapshots without message text', () => {
  const result = reportPresentation({ labels: ['Storm example'], reportedAt: iceberg.reportedAt,
    assessment: { date_basis: 'observation_date', categories: ['Severe Storms'], geometry: { type: 'Polygon' } } });
  assert.equal(result.title, 'Storm example · Severe Storms');
  assert.equal(result.observationLabel, 'Latest reported area');
});

test('ordinary reports keep their title and invalid dates do not throw', () => {
  const result = reportPresentation({ labels: ['A source report'], reportedAt: 'unknown' });
  assert.equal(result.observation, false);
  assert.equal(result.title, 'A source report');
  assert.equal(result.date, 'Date unavailable');
});
