import assert from 'node:assert/strict';
import { test } from 'node:test';
import { withTimeout, fetchWithTimeout } from '../src/lib/requestTimeout.js';

test('stalled authentication releases the caller with a retry message', async () => {
  await assert.rejects(withTimeout(new Promise(() => {}), 5), /Please try again/);
});

test('completed requests preserve their result and failures', async () => {
  assert.equal(await withTimeout(Promise.resolve('signed in')), 'signed in');
  const failure = new Error('Invalid credentials');
  await assert.rejects(withTimeout(Promise.reject(failure)), error => error === failure);
});

test('network timeout preserves caller cancellation', async () => {
  const originalFetch = globalThis.fetch;
  const controller = new AbortController();
  globalThis.fetch = async (_input, options) => {
    controller.abort();
    assert.equal(options.signal.aborted, true);
    assert.equal(options.method, 'POST');
    return 'response';
  };
  try {
    assert.equal(await fetchWithTimeout('https://example.test', { signal: controller.signal, method: 'POST' }), 'response');
  } finally {
    globalThis.fetch = originalFetch;
  }
});
