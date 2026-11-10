import { useEffect, useState } from 'react';
import { readProfile, setupError, supabase } from './supabase.js';
import { recordUserEvent } from './userEvents.js';
import { withTimeout } from './requestTimeout.js';

export function useAccount() {
  const [account, setAccount] = useState({ user: null, loading: Boolean(supabase), error: setupError });
  useEffect(() => {
    if (!supabase) return;
    let active = true;
    let revision = 0;
    const { data: { subscription } } = supabase.auth.onAuthStateChange((event, session) => {
      const current = ++revision;
      // Run database queries outside the synchronous auth callback.
      setTimeout(async () => {
        if (!active || current !== revision) return;
        if (!session) {
          setAccount({ user: null, loading: false, error: '' });
          return;
        }
        try {
          let testingError = '';
          if (['SIGNED_IN', 'INITIAL_SESSION'].includes(event)) {
            try {
              const { error } = await withTimeout(supabase.rpc('grant_testing_access'), 5000);
              if (error) testingError = 'You’re signed in, but free testing Premium could not be activated. Please try the testing button on the Plans page.';
            } catch { testingError = 'You’re signed in, but free testing Premium could not be activated. Please try the testing button on the Plans page.'; }
          }
          let user = await withTimeout(readProfile(session.user.id));
          if (user.name === 'New user' && session.user.user_metadata?.name) {
            const { error } = await supabase.from('profiles').update({ name: session.user.user_metadata.name }).eq('id', user.id);
            if (error) throw error;
            user = await withTimeout(readProfile(user.id));
          }
          if (active && current === revision) {
            setAccount({ user, loading: false, error: testingError });
            if (['SIGNED_IN', 'INITIAL_SESSION'].includes(event) && session.user.last_sign_in_at) {
              void recordUserEvent('signed_in', `signed_in:${session.user.last_sign_in_at}`);
            }
            if (['SIGNED_IN', 'INITIAL_SESSION'].includes(event) && (!location.hash || ['#login', '#signup'].includes(location.hash) || location.hash.includes('access_token='))) {
              const returnShare = sessionStorage.getItem('geomapper-return-share');
              sessionStorage.removeItem('geomapper-return-share');
              location.hash = returnShare ? `share/${returnShare}` : 'home';
            }
          }
        } catch (error) {
          if (active && current === revision) setAccount({ user: null, loading: false, error: error.message });
        }
      }, 0);
    });
    return () => { active = false; subscription.unsubscribe(); };
  }, []);
  return { ...account, setUser: user => setAccount({ user, loading: false, error: '' }) };
}
