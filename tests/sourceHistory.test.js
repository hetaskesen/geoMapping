import test from 'node:test';
import assert from 'node:assert/strict';
import { historyDaysForSource, sourceHistoryFilter } from '../src/lib/sourceHistory.js';

const a = '11111111-1111-4111-8111-111111111111';
const b = '22222222-2222-4222-8222-222222222222';
const now = Date.parse('2026-11-08T12:00:00Z');

test('a source can use a shorter range while other sources inherit the shared range', () => {
  assert.equal(historyDaysForSource(a, 14, { [a]: 3 }, true), 3);
  assert.equal(historyDaysForSource(b, 14, { [a]: 3 }, true), 14);
  const filter = sourceHistoryFilter([{ id: a }, { id: b }], 14, { [a]: 3 }, true, now);
  assert.ok(filter.includes(`and(source_id.eq.${a},published_at.gte.2026-11-05T12:00:00.000Z)`));
  assert.ok(filter.includes(`and(source_id.eq.${b},published_at.gte.2026-10-25T12:00:00.000Z)`));
});

test('Free clamps inherited and individual Premium history settings after a downgrade', () => {
  assert.equal(historyDaysForSource(a, 30, {}, true), 14);
  assert.equal(historyDaysForSource(a, 7, { [a]: 0 }, true), 14);
  assert.equal(historyDaysForSource(a, 7, { [a]: 30 }, true), 14);
  assert.equal(historyDaysForSource(a, 7, { [a]: 1 }, true), 1);
});

test('Premium can mix all history with a dated source; applying all sources resets overrides', () => {
  const sources = [{ id: a }, { id: b }];
  const filter = sourceHistoryFilter(sources, 7, { [a]: 0 }, false, now);
  assert.ok(filter.startsWith(`source_id.eq.${a},`));
  assert.ok(filter.includes(`and(source_id.eq.${b},published_at.gte.2026-11-01T12:00:00.000Z)`));
  assert.equal(sourceHistoryFilter(sources, 0, {}, false, now), `source_id.eq.${a},source_id.eq.${b}`);
  assert.equal(sourceHistoryFilter([], 14, {}, true, now), '');
});
