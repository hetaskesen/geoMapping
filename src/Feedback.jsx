import { useEffect, useRef, useState } from 'react';
import { supabase } from './lib/supabase.js';

const RATINGS = [
  ['overall_rating', 'How do you like the app overall?'],
  ['map_rating', 'How useful is the map?'],
  ['telegram_rating', 'How useful are Telegram imports?'],
];

function FeedbackChoices({ name, question, options, skip, disabled }) {
  return <fieldset className="feedback-choice-group" disabled={disabled}>
    <legend>{question}</legend>
    <div className="feedback-choice-list">{options.map(value => <label className="feedback-choice" key={value}>
      <input className="sr-only" type="radio" name={name} value={value} />
      <span>{value}</span>
    </label>)}</div>
    <label className="feedback-skip"><input className="sr-only" type="radio" name={name} value="" defaultChecked /><span>{skip}</span></label>
  </fieldset>;
}

export default function Feedback({ page, onClose }) {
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
    for (const key of ['desired_sources', 'maps_used']) row[key] = values.get(key) || null;
    if (!row.comments && !RATINGS.some(([key]) => row[key]) && !row.desired_sources && !row.maps_used) {
      setError('Answer at least one question before sending.'); return;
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
      <p className="muted">Answer what you can—every question is optional. Ratings go from 1 (not useful / poor) to 10 (very useful / excellent).</p>
      <div className="feedback-questions">{RATINGS.map(([key, label]) => <FeedbackChoices key={key} name={key} question={label} options={Array.from({ length: 10 }, (_, index) => String(index + 1))} skip={key === 'overall_rating' ? 'Skip this question' : 'Haven’t used this / skip'} disabled={busy} />)}
      <FeedbackChoices name="desired_sources" question="How many sources would you want to import into one map?" options={['1', '2-3', '4-5', '6-10', '10+']} skip="Not sure / skip" disabled={busy} />
      <FeedbackChoices name="maps_used" question="How many maps have you used in Geo Mapper?" options={['0', '1', '2-3', '4-5', '6-10', '10+']} skip="Skip this question" disabled={busy} />
      <label>What should we improve, or what questions do you have?<textarea name="comments" rows={4} maxLength={4000} placeholder="What worked, what felt confusing, or what was missing?" /></label></div>
      <p className="feedback-context muted">Saved with the page you’re on and your account if you’re signed in.</p>
      {error && <p className="form-error" role="alert">{error}</p>}
      {!supabase && <p role="alert">Feedback is unavailable until the app is connected.</p>}
      <button className="button" disabled={busy || !supabase}>{busy ? 'Sending…' : 'Send feedback'}</button>
    </form>}
  </dialog>;
}
