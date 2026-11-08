import { useEffect, useRef, useState } from 'react';
import { supabase } from './lib/supabase.js';
import { reportPresentation } from './lib/reportPresentation.js';

export default function LocationCorrection({ report, shareToken = null, onClose }) {
  const dialog = useRef(null);
  const submissionId = useRef(crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [sent, setSent] = useState(false);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);
  const submit = async event => {
    event.preventDefault();
    if (busy || !supabase) return;
    const values = new FormData(event.currentTarget);
    const note = values.get('note').trim();
    if (!note) { setError('Please add a short note about what is wrong.'); return; }
    setBusy(true); setError('');
    try {
      const { error } = await supabase.rpc('submit_location_correction', {
        target_event: report.eventId, issue: values.get('issue'), note, submission_id: submissionId.current, share_token: shareToken,
      });
      if (error) throw error;
      setSent(true);
    } catch { setError('Your report could not be sent. Your note is still here; please try again.'); }
    finally { setBusy(false); }
  };
  return <dialog className="modal source-dialog location-correction-dialog" ref={dialog} aria-labelledby="correction-title" onCancel={event => { if (busy) event.preventDefault(); else onClose(); }}>
    <button className="place-close" disabled={busy} onClick={onClose} aria-label="Close location report">×</button>
    <h2 id="correction-title">{sent ? 'Thanks for letting us know' : 'Incorrect region'}</h2>
    {sent ? <><p role="status">Your note has been saved for review. The map location stays as it is until reviewed.</p><button className="button small" onClick={onClose}>Done</button></> : <form onSubmit={submit}>
      <p className="correction-report-title">{reportPresentation(report).title}</p>
      <label>What is wrong?<select name="issue" defaultValue="" required disabled={busy}><option value="" disabled>Choose an issue</option><option value="wrong_country">Wrong country</option><option value="wrong_city">Wrong city</option><option value="wrong_position">Wrong position or area</option><option value="other">Something else</option></select></label>
      <label>Tell us what needs correcting<textarea name="note" rows={4} maxLength={1000} required disabled={busy} placeholder="For example: this is in Sulaymaniyah, Iraq, rather than the city shown." /></label>
      <p className="muted">A short note is enough. We’ll save it with the report and its mapped location for review.</p>
      {error && <p className="form-error" role="alert">{error}</p>}
      <button className="button" disabled={busy || !supabase}>{busy ? 'Sending…' : 'Submit report'}</button>
    </form>}
  </dialog>;
}
