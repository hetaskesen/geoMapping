import assert from 'node:assert/strict';
import test from 'node:test';
import { sourceCategory, sourceCategories, reportMarkerAppearance } from '../src/lib/sourceAppearance.js';
import { eventMapPoint } from '../src/lib/locationDisplay.js';

test('public sources have distinct colors matching their provider', () => {
  assert.equal(sourceCategory({kind:'public_data',url:'https://earthquake.usgs.gov/'}), 'usgs');
  assert.equal(sourceCategory({kind:'public_data',url:'https://eonet.gsfc.nasa.gov/'}), 'nasa');
  assert.equal(sourceCategory({kind:'public_updates'}), 'government');
  assert.equal(new Set(Object.values(sourceCategories).map(item => item.color)).size, 4);
  assert.equal(sourceCategory({url:'https://usgs.gov.fake.test'}), 'telegram');
});
test('shared events infer provider color from original URLs without source records', () => {
  assert.equal(eventMapPoint({source_url:'https://earthquake.usgs.gov/earthquakes/eventpage/demo'}).sourceCategory, 'usgs');
  assert.equal(eventMapPoint({messages:{url:'https://www.federalregister.gov/documents/demo'}}).sourceCategory, 'government');
  assert.equal(eventMapPoint({}).sourceCategory, 'telegram');
});
test('co-located reports keep all source colors instead of selecting one arbitrarily', () => {
  const mixed = reportMarkerAppearance([{sourceCategory:'usgs'}, {sourceCategory:'nasa'}, {sourceCategory:'usgs'}]);
  assert.deepEqual(mixed.categories, ['usgs','nasa']);
  assert.match(mixed.background, /conic-gradient/);
  assert.ok(mixed.background.includes(sourceCategories.usgs.color));
  assert.ok(mixed.background.includes(sourceCategories.nasa.color));
  assert.equal(reportMarkerAppearance([{sourceCategory:'usgs'}]).background, sourceCategories.usgs.color);
});
