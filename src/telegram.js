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
  url.protocol = 'https:';
  url.hostname = 't.me';
  url.hash = '';
  url.pathname = url.pathname.replace(/\/+$/, '');
  return url.href;
}
