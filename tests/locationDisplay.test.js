import test from 'node:test';
import assert from 'node:assert/strict';
import { eventMapPoint, geographicBounds, locationDisplay, locationCounts } from '../src/lib/locationDisplay.js';

const boundary = { type: 'Polygon', coordinates: [[[43, 35], [44, 35], [44, 36], [43, 35]]] };
const point = assessment => ({ label: 'Reported event', coordinates: [44, 36], assessment });

test('counts distinguish stored reports, shared positions and unresolved locations', () => {
  assert.deepEqual(locationCounts([point(), point(),
    { coordinates: [null, null] }, { coordinates: [15, 30] }]),
  { mapped: 3, positions: 2, unresolved: 1, messages: 3 });
});

test('missing and heuristic scores never imply precise site certainty', () => {
  for (const assessment of [undefined, { percent: 99, calibrated: false, precision: 'site' }]) {
    const result = locationDisplay(point(assessment));
    assert.equal(result.mode, 'uncertain');
    assert.match(result.description, /exact event location is not established/);
  }
  assert.match(locationDisplay(point({ percent: 99 })).description, /uncalibrated/);
});

test('threshold changes calibrated site display without turning city centroids into sites', () => {
  const assessment = { percent: 85, calibrated: true, precision: 'site' };
  assert.equal(locationDisplay(point(assessment), 80).mode, 'point');
  assert.equal(locationDisplay(point(assessment), 90).mode, 'uncertain');
  assert.equal(locationDisplay(point({ ...assessment, precision: 'city' })).mode, 'uncertain');
});

test('low confidence cannot invent a geographic area or a probability claim', () => {
  const draft = locationDisplay(point({ percent: 20, calibrated: false }));
  assert.equal(draft.area, null);
  assert.equal(draft.mode, 'uncertain');
  assert.doesNotMatch(draft.description, /more likely incorrect/);
  assert.match(locationDisplay(point({ percent: 20, calibrated: true })).description, /more likely incorrect/);
});

test('provided area needs valid closed coordinates and a boundary source, not a centroid', () => {
  const area = { label: 'Regional report', assessment: { percent: 90, precision: 'administrative_area',
    geometry: boundary, geometry_source: 'Reviewed boundary dataset' } };
  assert.equal(locationDisplay(area).mode, 'area');
  assert.match(locationDisplay(area).description, /not a probability distribution/);
  assert.equal(locationDisplay({ ...area, assessment: { geometry: boundary } }).mode, 'unmapped');
  const invalid = { ...area, assessment: { ...area.assessment,
    geometry: { type: 'Polygon', coordinates: [[[43, 35], [44, 35], [44, 36]]] } } };
  assert.equal(locationDisplay(invalid).mode, 'unmapped');
});

test('null coordinates remain unmapped and invalid percentages stay unassessed', () => {
  assert.equal(locationDisplay(eventMapPoint({ title: 'Unresolved', latitude: null, longitude: null })).mode, 'unmapped');
  for (const percent of [-1, 101, '90', NaN]) {
    assert.equal(locationDisplay(point({ percent })).percent, null);
  }
});

test('worldwide bounds include actual points and supplied areas, not missing coordinates', () => {
  assert.deepEqual(geographicBounds([
    { coordinates: [15, -4] }, { coordinates: [30, 50] }, { coordinates: [null, null] },
    { assessment: { geometry: boundary, geometry_source: 'Reviewed boundary' } },
  ]), [[15, -4], [44, 50]]);
  assert.equal(geographicBounds([{ coordinates: [null, null] }]), null);
});

test('publisher coordinates display directly without inventing a confidence percentage', () => {
  const display = locationDisplay({ coordinates: [44.1, 37.2], label: 'USGS earthquake', assessment: {
    precision: 'reported_point', resolution_status: 'source_coordinates', extraction_method: 'publisher_coordinates_v1',
  } });
  assert.equal(display.mode, 'point');
  assert.equal(display.percent, null);
  assert.equal(display.low, false);
  assert.match(display.description, /supplied by the publisher/);
});

test('Telegram model coordinates display in latitude and longitude order with granularity', () => {
  const display = locationDisplay(eventMapPoint({ title: 'Erbil, Iraq', latitude: 36.19, longitude: 44.01,
    location_assessment: { precision: 'city', extraction_method: 'telegram_main_location_v1' },
  }));
  assert.equal(display.mode, 'uncertain');
  assert.match(display.description, /Erbil, Iraq/);
  assert.match(display.description, /Location precision: city/);
  assert.match(display.description, /Model-supplied latitude and longitude: 36.19, 44.01/);
});
