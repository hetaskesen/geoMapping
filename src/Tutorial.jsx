import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { supabase } from './lib/supabase.js';
import { tutorialSteps, tutorialStorageKey } from './lib/tutorial.js';
import './Tutorial.css';

// Local storage is a fallback when the migration/network is temporarily unavailable.
function remembered(userId) {
  try { return localStorage.getItem(tutorialStorageKey(userId)) === 'seen'; } catch { return false; }
}
function remember(userId) {
  try { localStorage.setItem(tutorialStorageKey(userId), 'seen'); } catch { /* Storage may be disabled. */ }
}

export default function Tutorial({ userId, request }) {
  const [run, setRun] = useState(null);
  const [index, setIndex] = useState(0);
  const active = useRef(null);
  const pending = useRef(false);
  const previousRequest = useRef(request);
  const begin = useCallback(async manual => {
    if (active.current || pending.current) return;
    pending.current = true;
    const fallback = remembered(userId);
    // Claim first-run onboarding on the server, so another device won't repeat it.
    let result;
    try { result = await supabase.rpc('start_tutorial', { manual_start: manual }); } catch { /* Use browser fallback. */ }
    pending.current = false;
    if (!manual && (result?.data === null && !result?.error)) return;
    if (!manual && (!result || result.error) && fallback) return;
    const next = { id: result?.data || crypto.randomUUID(), tracked: Boolean(result?.data), started: Date.now(), index: 0, sequence: 0 };
    active.current = next;
    remember(userId);
    setIndex(0);
    setRun(next);
  }, [userId]);
  const record = useCallback(async (action, step, reason = null) => {
    const current = active.current;
    if (!current?.tracked) return;
    current.sequence += 1;
    // The RPC allowlists metadata; source content and credentials never enter analytics.
    try {
      await supabase.rpc('record_tutorial_event', {
        run_id: current.id, action, step_number: step + 1, sequence_number: current.sequence,
        elapsed_ms: Math.max(0, Date.now() - current.started), exit_reason: reason,
      });
    } catch { /* Analytics failures must not interrupt tutorial navigation. */ }
  }, []);
  const close = useCallback((reason = 'close') => {
    if (!active.current) return;
    record(reason === 'completed' ? 'completed' : 'exited', active.current.index, reason);
    active.current = null;
    setRun(null);
  }, [record]);
  useEffect(() => {
    let cancelled = false;
    // A timer also avoids double claims under React StrictMode's effect replay.
    const timer = setTimeout(() => { if (!cancelled) void begin(false); }, 0);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [begin]);
  useEffect(() => {
    if (request !== previousRequest.current) {
      previousRequest.current = request;
      void begin(true);
    }
  }, [request, begin]);
  useEffect(() => {
    const leaving = () => { if (active.current) close('page_exit'); };
    window.addEventListener('pagehide', leaving);
    return () => window.removeEventListener('pagehide', leaving);
  }, [close]);
  useEffect(() => () => {
    if (active.current) {
      record('exited', active.current.index, 'signed_out');
      active.current = null;
    }
  }, [record]);
  const change = direction => {
    const next = index + direction;
    record(direction > 0 ? 'next' : 'back', index);
    active.current.index = next;
    record('step_viewed', next);
    setIndex(next);
  };
  return run && <TutorialDialog step={tutorialSteps[index]} index={index} onBack={() => change(-1)} onNext={() => index === tutorialSteps.length - 1 ? close('completed') : change(1)} onClose={close} />;
}

function TutorialDialog({ step, index, onBack, onNext, onClose }) {
  const dialog = useRef(null);
  const heading = useRef(null);
  const spotlightMask = useId();
  const [rect, setRect] = useState(null);
  useEffect(() => {
    const element = dialog.current;
    const previous = document.activeElement;
    const root = document.documentElement;
    const body = document.body;
    const rootOverflow = root.style.overflow;
    const bodyOverflow = body.style.overflow;
    // A modal dialog makes the page inert, but doesn't lock document scrolling.
    root.style.overflow = 'hidden';
    body.style.overflow = 'hidden';
    element.showModal();
    return () => {
      element.close();
      root.style.overflow = rootOverflow;
      body.style.overflow = bodyOverflow;
      if (previous?.isConnected) previous.focus({ preventScroll: true });
    };
  }, []);
  useLayoutEffect(() => {
    heading.current.focus();
    const measure = () => {
      const target = step.target && document.querySelector(step.target);
      const box = target?.getBoundingClientRect();
      const top = box && Math.max(6, box.top - 6);
      const left = box && Math.max(6, box.left - 6);
      const right = box && Math.min(innerWidth - 6, box.right + 6);
      const bottom = box && Math.min(innerHeight - 6, box.bottom + 6);
      setRect(box && right > left && bottom > top
        ? { top, left, width: right - left, height: bottom - top } : null);
    };
    measure();
    window.addEventListener('resize', measure);
    window.addEventListener('scroll', measure, true);
    const target = step.target && document.querySelector(step.target);
    const observer = new ResizeObserver(measure);
    if (target) observer.observe(target);
    return () => { observer.disconnect(); window.removeEventListener('resize', measure); window.removeEventListener('scroll', measure, true); };
  }, [step]);
  return <dialog ref={dialog} className="tutorial-overlay" aria-labelledby="tutorial-title" aria-describedby="tutorial-body" onCancel={event => { event.preventDefault(); onClose('escape'); }}>
    {/* The native backdrop stays transparent. Only the space OUTSIDE this
        cutout is shaded, leaving the original target at its natural brightness. */}
    <svg className="tutorial-shade" aria-hidden="true" focusable="false">
      <defs><mask id={spotlightMask} maskUnits="userSpaceOnUse" x="0" y="0" width="100%" height="100%">
        <rect width="100%" height="100%" fill="white" />
        {rect && <rect x={rect.left} y={rect.top} width={rect.width} height={rect.height} rx="8" fill="black" />}
      </mask></defs>
      <rect width="100%" height="100%" fill="rgb(15 31 40 / 55%)" mask={`url(#${spotlightMask})`} />
    </svg>
    {rect && <div className="tutorial-spotlight" style={rect} aria-hidden="true" />}
    <div className="tutorial-dialog" data-placement={rect && rect.left > innerWidth / 2 ? 'left' : 'right'}>
    <div className="tutorial-heading"><span className="eyebrow">GEO MAPPER · QUICK TOUR</span><button aria-label="Exit tutorial" onClick={() => onClose('close')}>×</button></div>
    <div className="tutorial-progress-label" aria-live="polite">Step {index + 1} / {tutorialSteps.length}</div>
    <progress value={index + 1} max={tutorialSteps.length} aria-label="Tutorial progress" />
    <h2 id="tutorial-title" ref={heading} tabIndex={-1}>{step.title}</h2>
    <p id="tutorial-body">{step.body}</p>
    <TutorialPreview key={step.id} type={step.preview} />
    <ul className="tutorial-tips">{step.tips.map(tip => <li key={tip}>{tip}</li>)}</ul>
    <div className="tutorial-footer"><button className="tutorial-exit" onClick={() => onClose('skip')}>Exit tutorial</button><div><button className="button outline small" onClick={onBack} disabled={!index}>Back</button><button className="button small" onClick={onNext}>{index === tutorialSteps.length - 1 ? 'Finish' : 'Next'} <span aria-hidden="true">→</span></button></div></div>
    </div>
  </dialog>;
}

function TutorialPreview({ type }) {
  const [selected, setSelected] = useState(false);
  const map = ['overview', 'locations', 'regions'].includes(type);
  return <section className="tutorial-preview" aria-label="Tutorial example"><span className="tutorial-example-label">EXAMPLE · PRACTICE WITHOUT CHANGING YOUR MAPS</span>
    {map ? <div className={`tutorial-mini-map ${selected ? 'is-selected' : ''}`}><span className="tutorial-map-road" /><button className="tutorial-demo-pin" aria-label={type === 'regions' ? 'Try selecting an example region' : 'Open example report'} onClick={() => setSelected(!selected)}>●</button>{type === 'regions' && <div className="tutorial-demo-region">{selected ? 'Example region selected ✓' : 'Click the marker to preview a watched area'}</div>}{selected && type !== 'regions' && <div className="tutorial-demo-report">Example source report<br /><small>Approximate location · Open original source ↗</small></div>}</div>
    : type === 'public' ? <div className="tutorial-demo-rows"><span>◉ Earthquakes · USGS <b>Worldwide</b></span><span>◉ Natural events · NASA EONET <b>Worldwide</b></span></div>
    : type === 'government' ? <div className="tutorial-demo-rows">{['Infrastructure', 'Funding', 'Environment'].map(label => <label key={label}><input type="checkbox" defaultChecked /> {label}</label>)}</div>
    : type === 'history' ? <label className="tutorial-demo-control">All sources <select aria-label="Example history window"><option>7 days</option><option>14 days</option></select></label>
    : type === 'alerts' ? <div className="tutorial-demo-rows"><span>Regions & alerts <b>1 unread</b></span><span>New report in your watched area</span><button className="button outline small" onClick={() => setSelected(true)}>{selected ? 'Marked read ✓' : 'Try marking it read'}</button></div>
    : type === 'telegram' ? <div className="tutorial-demo-rows"><span>1. Connect your account</span><span>2. Add a channel link</span><span>3. Import messages → locate reports → view on map</span></div>
    : type === 'sharing' ? <div className="tutorial-demo-rows"><span>Premium owner → Share link</span><span>Visitor → Saved snapshot</span><span>Signed-in viewer → Later updates</span></div>
    : type === 'maps' ? <label className="tutorial-demo-control">Map name <input aria-label="Example map name" defaultValue="My regional overview" maxLength={70} /></label>
    : <div className="tutorial-demo-rows"><span>Example report <b>Source · Event date</b></span><button className="button outline small" onClick={() => setSelected(!selected)}>{selected ? 'Example location selected ✓' : 'Try showing a location'}</button></div>}
  </section>;
}
