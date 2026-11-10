import test from 'node:test';
import assert from 'node:assert/strict';
import { clusterMapLocations } from '../src/lib/markerClusters.js';
const group = (key, x, y, count = 1) => ({ key, coordinates: [x, y], reports: Array.from({ length: count }, (_, i) => ({ id: `${key}-${i}` })) });
const project = ([x, y]) => ({ x, y });
test('nearby locations combine and preserve report totals across bucket boundaries', () => {
  const result = clusterMapLocations([group('a', 59, 0, 3), group('b', 61, 0, 2), group('c', 200, 0)], project);
  assert.equal(result.length, 2);
  assert.equal(result[0].locations.length, 2);
  assert.equal(result[0].reports.length, 5);
  assert.equal(result[1].key, 'c');
});
test('zooming in separates nearby locations without changing their reports', () => {
  const groups = [group('a', 0, 0), group('b', 30, 0)];
  assert.equal(clusterMapLocations(groups, project).length, 1);
  const expanded = clusterMapLocations(groups, ([x, y]) => ({ x: x * 4, y: y * 4 }));
  assert.deepEqual(expanded, groups);
});
test('empty and single-location inputs remain unchanged', () => {
  assert.deepEqual(clusterMapLocations([], project), []);
  const single = group('a', 0, 0, 8);
  assert.deepEqual(clusterMapLocations([single], project), [single]);
});
