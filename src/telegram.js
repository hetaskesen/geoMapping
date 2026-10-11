// Validate source links locally without requesting access or fetching any content.
export function normalizeTelegramLink(value) {
  const message = 'Enter a Telegram channel, group, or invite link, such as https://t.me/channel_name.';
  let url;
  try {
    url = new URL(value.trim());
  } catch {
    throw new Error(message);
  }
  const hosts = ['t.me', 'www.t.me', 'telegram.me', 'www.telegram.me'];
  if (!['http:', 'https:'].includes(url.protocol) || !hosts.includes(url.hostname) ||
      url.username || url.password || url.port || !url.pathname.replaceAll('/', '').trim()) {
    throw new Error(message);
  }
  const path = url.pathname.replace(/\/+$/, '').slice(1);
  const reserved = new Set(['share', 'proxy', 'socks', 'login', 'joinchat']);
  let canonical;
  if (/^\+[A-Za-z0-9_-]+$/.test(path) || /^joinchat\/[A-Za-z0-9_-]+$/.test(path)) {
    canonical = path;
  } else if (/^[a-z][a-z0-9_]{3,31}$/i.test(path) && !reserved.has(path.toLowerCase())) {
    canonical = path.toLowerCase();
  } else {
    throw new Error(message);
  }
  return `https://t.me/${canonical}`;
}
