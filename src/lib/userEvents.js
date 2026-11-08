import { supabase } from './supabase.js';

// Analytics must never prevent sign-in or map use. No source text, URLs, phone
// numbers, or session credentials enter these events.
export async function recordUserEvent(eventName, eventKey, mapId = null, shareToken = null) {
  if (!supabase) return;
  try {
    await supabase.rpc('record_user_event', { event_name: eventName, event_key: eventKey, target_map: mapId, share_token: shareToken });
  } catch { /* Keep analytics failures independent of product actions. */ }
}
