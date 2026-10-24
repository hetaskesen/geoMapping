import { supabase } from './supabase.js';

export async function telegramRequest(path, options = {}) {
  const { data, error } = await supabase.auth.getSession();
  if (error) throw error;
  if (!data.session) throw new Error('Sign into GeoMapper again.');
  const base = (import.meta.env.VITE_TELEGRAM_API_URL || '').replace(/\/$/, '');
  const response = await fetch(`${base}/api/telegram/${path}`, {
    ...options,
    headers: { 'Authorization': `Bearer ${data.session.access_token}`, ...(options.body ? { 'Content-Type': 'application/json' } : {}) },
  });
  let result;
  try { result = await response.json(); }
  catch { throw new Error('Telegram connection service is unavailable. Check the server setup.'); }
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Telegram request failed.');
  return result;
}
