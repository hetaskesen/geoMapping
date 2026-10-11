import assert from 'node:assert/strict';
import test from 'node:test';
import { normalizeTelegramLink } from '../src/telegram.js';

test('channel aliases, capitalization, tracking and trailing slash produce one database identity', () => {
  for (const value of ['http://telegram.me/KurdishFrontNews/', 'https://www.t.me/KURDISHFRONTNEWS?foo=bar#section', 'https://t.me/kurdishfrontnews']) {
    assert.equal(normalizeTelegramLink(value), 'https://t.me/kurdishfrontnews');
  }
});
test('invite tokens retain case', () => {
  assert.equal(normalizeTelegramLink('https://t.me/+AbC_123?foo=bar'), 'https://t.me/+AbC_123');
  assert.equal(normalizeTelegramLink('https://t.me/joinchat/AbC_123/'), 'https://t.me/joinchat/AbC_123');
});
test('post links, reserved endpoints and non-Telegram URLs cannot be saved as channels', () => {
  for (const value of ['https://t.me/channel_name/123', 'https://t.me/share', 'https://t.me/LOGIN', 'https://t.me/joinchat', 'https://t.me/abc', 'https://example.com/channel_name', 'https://someone@t.me/channel_name']) {
    assert.throws(() => normalizeTelegramLink(value), /Telegram/);
  }
});
