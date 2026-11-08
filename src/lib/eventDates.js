export function eventDate(event, post = {}) {
  return event.occurred_at || post.published_at || null;
}

export function filterPostByEventDate(post, windows) {
  const window = windows?.[post.source_id];
  if (!window) return post;
  const inside = value => {
    const time = Date.parse(value);
    return Number.isFinite(time) && (!window.since || time >= Date.parse(window.since)) && time <= Date.parse(window.until);
  };
  if (!(post.events || []).length) return inside(post.published_at) ? { ...post, effective_at: post.published_at } : null;
  const events = post.events.filter(event => inside(eventDate(event, post)));
  if (!events.length) return null;
  const effective = events.map(event => eventDate(event, post)).sort((a, b) => Date.parse(b) - Date.parse(a))[0];
  return { ...post, events, effective_at: effective };
}
