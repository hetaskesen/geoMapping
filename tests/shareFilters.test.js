import test from 'node:test';
import assert from 'node:assert/strict';
import { buildShareFilters, shareFilterDescription } from '../src/lib/shareFilters.js';

test('share links capture per-source ranges rather than all map history', () => {
  assert.deepEqual(buildShareFilters([{ id: 'a' }, { id: 'b' }], 3, { b: 7 }, false), [
    { source_id: 'a', days: 3 }, { source_id: 'b', days: 7 },
  ]);
  assert.deepEqual(buildShareFilters([{ id: 'a' }], 0, {}, false), [{ source_id: 'a', days: 0 }]);
  assert.deepEqual(buildShareFilters([{ id: 'a' }], 0, {}, true), [{ source_id: 'a', days: 14 }]);
});

test('shared view describes uniform, mixed, and legacy date settings', () => {
  assert.equal(shareFilterDescription([3]), 'Last 3 days');
  assert.equal(shareFilterDescription([1,1]), 'Last 1 day');
  assert.equal(shareFilterDescription([0]), 'All available history');
  assert.equal(shareFilterDescription([3,7]), 'Source-specific date ranges');
  assert.equal(shareFilterDescription(undefined), null);
});
