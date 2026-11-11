import test from 'node:test';
import assert from 'node:assert/strict';
import { isMarkerOnVisibleSurface } from '../src/lib/markerVisibility.js';

const globe = surface => ({
  getProjection: () => ({ name: 'globe' }),
  project: coordinates => coordinates,
  unproject: () => surface,
});

test('hides the back hemisphere and reveals the location when it faces the camera', () => {
  assert.equal(isMarkerOnVisibleSurface(globe({ lng: 0, lat: 30 }), [180, 30]), false);
  assert.equal(isMarkerOnVisibleSurface(globe({ lng: 180, lat: 30 }), [180, 30]), true);
});

test('accepts wrapped longitudes and projection rounding on the visible surface', () => {
  assert.equal(isMarkerOnVisibleSurface(globe({ lng: -179, lat: 30.000001 }), [181, 30]), true);
});

test('leaves flat projections visible without doing globe calculations', () => {
  assert.equal(isMarkerOnVisibleSurface({ getProjection: () => ({ name: 'mercator' }) }, [180, 30]), true);
});
