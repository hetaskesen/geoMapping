import test from 'node:test';
import assert from 'node:assert/strict';
import { loadUpdates } from '../src/lib/loadUpdates.js';

function database(posts) {
  const calls = [];
  return { calls, from() {
    const filters = [];
    let fields = '', range = null;
    const query = {
      select(value) { fields = value; return query; },
      in(key, values) { filters.push(row => values.includes(row[key])); return query; },
      eq(key, value) { filters.push(row => row[key] === value); return query; },
      or() { return query; },
      order() { return query; },
      range(first, last) { range = [first, last]; return query; },
      then(resolve) {
        let rows = posts.filter(row => filters.every(filter => filter(row))).sort((a, b) => b.id - a.id);
        if (range) rows = rows.slice(range[0], range[1] + 1);
        calls.push({ fields, range, ids: rows.map(row => row.id) });
        return Promise.resolve({ data: rows, error: null }).then(resolve);
      },
    };
    return query;
  } };
}

const posts = Array.from({ length: 620 }, (_, index) => ({
  id: index + 1, source_id: index < 500 ? 'a' : 'b',
  published_at: new Date(Date.UTC(2026, 10, 1) + index * 1000).toISOString(), text: 'Full post',
  location_jobs: { status: index < 130 ? 'completed' : 'queued' },
  events: index < 130 ? [{ latitude: 36, longitude: 44, location_assessment: {
    precision: 'city', assertion: index < 10 ? 'uncertain' : 'reported',
  } }] : [],
}));
const options = { sourceIds: ['a', 'b'], sourceId: 'all', historyFilter: 'window', section: 'all', pages: 1 };

test('counts cover more than one metadata page while full text stays paginated', async () => {
  const client = database(posts);
  const result = await loadUpdates(client, options);
  assert.equal(result.counts.all, 620);
  assert.equal(result.posts.length, 100);
  assert.equal(result.more, true);
  assert.equal(result.counts.mapped, 130);
  assert.equal(result.counts.review, 10);
  assert.equal(client.calls.filter(call => !call.fields.includes('text')).length, 2);
  assert.equal(client.calls.filter(call => call.fields.includes('text')).flatMap(call => call.ids).length, 100);
});

test('On map reaches matching updates beyond the first 100 and includes mapped review reports', async () => {
  const result = await loadUpdates(database(posts), { ...options, section: 'mapped', pages: 2 });
  assert.equal(result.matching, 130);
  assert.equal(result.posts.length, 130);
  assert.equal(result.more, false);
  assert.ok(result.posts.some(post => post.id === 1));
});

test('source filter applies before the page cut and its counts use the same scope', async () => {
  const result = await loadUpdates(database(posts), { ...options, sourceId: 'b' });
  assert.equal(result.matching, 120);
  assert.equal(result.counts.all, 120);
  assert.equal(result.counts.mapped, 0);
  assert.ok(result.posts.every(post => post.source_id === 'b'));
});

test('cancelled requests do not fetch post bodies; empty sources return empty counts', async () => {
  const client = database(posts);
  assert.equal(await loadUpdates(client, { ...options, active: () => false }), null);
  assert.equal(client.calls.length, 1);
  const empty = database(posts);
  const result = await loadUpdates(empty, { ...options, sourceIds: [] });
  assert.equal(result.counts.all, 0);
  assert.equal(result.more, false);
  assert.equal(empty.calls.length, 0);
});
