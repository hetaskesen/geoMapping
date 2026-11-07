import { useEffect, useState } from 'react';
import { supabase } from './lib/supabase.js';

export default function TelegramMessages({ sourceId }) {
  const [result, setResult] = useState({ posts: [], job: null, locations: null, error: '' });
  useEffect(() => {
    let active = true;
    const load = async () => {
      const [jobs, posts, locations] = await Promise.all([
        supabase.from('telegram_imports').select('status,days,message_count,error').eq('source_id', sourceId).order('created_at', { ascending: false }).limit(1),
        supabase.from('messages').select('id,text,published_at,url').eq('source_id', sourceId).order('published_at', { ascending: false }).limit(100),
        supabase.rpc('location_job_summary', { target_source: sourceId }),
      ]);
      if (active) setResult({ posts: posts.data || [], job: jobs.data?.[0], locations: locations.data,
        error: jobs.error?.message || posts.error?.message || '' });
    };
    load();
    const timer = setInterval(load, 5000);
    return () => { active = false; clearInterval(timer); };
  }, [sourceId]);
  return <section aria-label="Imported Telegram messages" aria-live="polite">
    {result.error && <p role="alert">{result.error}</p>}
    {result.job && <p>Last {result.job.days} days · {result.job.status}{result.job.status === 'completed' ? ` · ${result.job.message_count} messages` : ''}</p>}
    {result.job?.error && <p role="alert">{result.job.error} Remove this source and add it again to retry.</p>}
    {result.locations && <p>Location processing: {result.locations.queued} queued · {result.locations.running} processing · {result.locations.completed} processed · {result.locations.failed} failed</p>}
    <div style={{ maxHeight: 260, overflowY: 'auto' }}>{result.posts.map(post => <article key={post.id}>
      <a href={post.url} target="_blank" rel="noreferrer">{new Date(post.published_at).toLocaleString()}</a>
      <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{post.text || '(Media post without text)'}</p>
    </article>)}</div>
    {result.posts.length === 100 && <small>Showing the latest 100 imported messages.</small>}
  </section>;
}
