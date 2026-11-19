import { useEffect, useRef, useState } from 'react';
import { supabase } from './lib/supabase.js';

const RATINGS = [
  ['overall_rating', 'How do you like the app overall?'],
  ['map_rating', 'How useful is the map?'],
  ['telegram_rating', 'How useful are Telegram imports?'],
];

function FeedbackChoices({ name, question, options, required = false, disabled }) {
  return <fieldset className="feedback-choice-group" disabled={disabled}>
    <legend>{question}{required ? <span className="feedback-required" aria-hidden="true"> *</span> : <span className="feedback-optional"> (optional)</span>}</legend>
    <div className="feedback-choice-list">{options.map(value => <label className="feedback-choice" key={value}>
      <input className="sr-only" type="radio" name={name} value={value} required={required} />
      <span>{value}</span>
    </label>)}</div>
  </fieldset>;
}

export default function Feedback({ page, prompted, onClose }) {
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
    const row = { id: submissionId.current, page, comments: values.get('comments').trim() };
    for (const [key] of RATINGS) row[key] = values.get(key) ? Number(values.get(key)) : null;
    for (const key of ['sources_used', 'maps_used']) row[key] = values.get(key) || null;
    if (!row.overall_rating || !row.map_rating) {
      setError('Please rate the overall app and the map before sending.'); return;
    }
    setBusy(true); setError('');
    try {
      const { error } = await supabase.from('feedback').insert(row);
      // A retry after a lost response must not save the same response twice.
      if (error && error.code !== '23505') throw error;
      setSent(true);
    } catch { setError('Feedback could not be sent. Your answers are still here; please try again.'); }
    finally { setBusy(false); }
  };
  return <dialog className="modal source-dialog feedback-dialog" ref={dialog} aria-labelledby="feedback-title" onCancel={event => { if (busy) event.preventDefault(); else onClose(); }}>
    <button className="place-close" type="button" onClick={onClose} disabled={busy} aria-label="Close feedback">×</button>
    <h2 id="feedback-title">{sent ? 'Thanks for your feedback' : 'Help improve Geo Mapper'}</h2>
    {sent ? <><p role="status">Your feedback has been saved.</p><button className="button small" onClick={onClose}>Done</button></> : <form onSubmit={submit}>
      {prompted && <p>Tell us how Geo Mapper is working for you. Your feedback helps us decide what to improve.</p>}
      <p className="muted">Questions marked * are required. Everything else is optional. Ratings go from 1 (not useful / poor) to 10 (very useful / excellent).</p>
      <div className="feedback-questions">{RATINGS.map(([key, label]) => <FeedbackChoices key={key} name={key} question={label} options={Array.from({ length: 10 }, (_, index) => String(index + 1))} required={key !== 'telegram_rating'} disabled={busy} />)}
      <FeedbackChoices name="sources_used" question="How many sources have you used in Geo Mapper?" options={['0', '1', '2-3', '4-5', '6-10', '10+']} disabled={busy} />
      <FeedbackChoices name="maps_used" question="How many maps have you used in Geo Mapper?" options={['0', '1', '2-3', '4-5', '6-10', '10+']} disabled={busy} />
      <label>What should we improve, or what questions do you have?<textarea name="comments" rows={4} maxLength={4000} placeholder="What worked, what felt confusing, or what was missing?" /></label></div>
      <p className="feedback-context muted">Saved with the page you’re on and your account if you’re signed in.</p>
      {error && <p className="form-error" role="alert">{error}</p>}
      {!supabase && <p role="alert">Feedback is unavailable until the app is connected.</p>}
      <button className="button" disabled={busy || !supabase}>{busy ? 'Sending…' : 'Send feedback'}</button>
      {prompted && <button className="text-link" type="button" onClick={onClose} disabled={busy}>Maybe later</button>}
    </form>}
  </dialog>;
}
