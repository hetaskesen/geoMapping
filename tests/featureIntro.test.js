import assert from 'node:assert/strict';
import { shouldShowFeatureIntro } from '../src/lib/featureIntro.js';

const firstVisit = { loading: false, mapCount: 0, requestedMapId: null, dismissed: false };
// Previous tutorial completion must not suppress the new first-map introduction.
assert.equal(shouldShowFeatureIntro({ ...firstVisit, oldTutorialSeen: true }), true);
assert.equal(shouldShowFeatureIntro({ ...firstVisit, loading: true }), false);
assert.equal(shouldShowFeatureIntro({ ...firstVisit, mapCount: 1 }), false);
assert.equal(shouldShowFeatureIntro({ ...firstVisit, dismissed: true }), false);
assert.equal(shouldShowFeatureIntro({ ...firstVisit, requestedMapId: 'owned-map' }), false);
