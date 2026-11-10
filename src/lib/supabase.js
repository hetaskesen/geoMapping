import { createClient } from '@supabase/supabase-js';
import { fetchWithTimeout } from './requestTimeout.js';

const url = import.meta.env.VITE_SUPABASE_URL?.trim();
const key = (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY || import.meta.env.VITE_SUPABASE_ANON_KEY)?.trim();
let client = null;
let configurationError = '';
try {
  if (!url || !key) throw new Error('Add VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY to your environment, then rebuild the site.');
  const parsedUrl = new URL(url);
  if (!['http:', 'https:'].includes(parsedUrl.protocol)) throw new Error('The Supabase URL must start with https:// or http://.');
  let role;
  if (key.split('.').length === 3) {
    try { role = JSON.parse(atob(key.split('.')[1].replaceAll('-', '+').replaceAll('_', '/'))).role; }
    catch { throw new Error('The Supabase API key is invalid. Copy the publishable key from your project.'); }
  }
  if (key.startsWith('sb_secret_') || role === 'service_role') throw new Error('Use a Supabase publishable key for the website.');
  client = createClient(url, key, { global: { fetch: fetchWithTimeout } });
} catch (error) { configurationError = error.message; }
export const setupError = configurationError;
export const supabase = client;
export const planNames = { free: 'Free', individual: 'Individual Premium', business: 'Business Premium' };

export async function readProfile(id) {
  const { data, error } = await supabase.from('profiles').select('id,name,plan').eq('id', id).single();
  if (error) throw error;
  return { ...data, plan: planNames[data.plan] || 'Free' };
}
