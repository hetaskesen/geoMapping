import { useEffect, useRef, useState } from 'react';
import { supabase } from './lib/supabase.js';
import { tutorialSteps } from './lib/tutorial.js';
import './FeatureSlideshow.css';

export default function FeatureSlideshow({ manual = false, onDone, onSkip }) {
  const [index, setIndex] = useState(0);
  const heading = useRef(null);
  const session = useRef(null);
  const record = (action, step, reason = null) => {
    if (session.current) sendSlideEvent(session.current, action, step, reason);
  };
  useEffect(() => {
    const visit = { id: null, started: Date.now(), sequence: 0, step: 0, ended: false, pending: [] };
    session.current = visit;
    const timer = setTimeout(async () => {
      try {
        const { data } = await supabase.rpc('start_feature_slideshow', { manual_start: manual });
        visit.id = data;
        if (data) for (const event of visit.pending) void transmitSlideEvent(data, event);
        visit.pending = [];
      } catch { /* The slides work even before the analytics migration is applied. */ }
    }, 0);
    return () => {
      clearTimeout(timer);
      if (!visit.ended) sendSlideEvent(visit, 'exited', visit.step, 'page_exit');
    };
  }, [manual]);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, [index]);
  const change = next => {
    void record(next > index ? 'next' : 'back', index);
    session.current.step = next;
    void record('step_viewed', next);
    setIndex(next);
  };
  const finish = skip => {
    session.current.ended = true;
    void record(skip ? 'exited' : 'completed', index, skip ? 'skip' : null);
    if (skip) onSkip(); else onDone();
  };
  const step = tutorialSteps[index];
  return <main className="feature-guide" aria-label="Geo Mapper feature slideshow">
    <div className="feature-guide-top"><span className="eyebrow">GET TO KNOW GEO MAPPER</span><button className="feature-guide-skip" onClick={() => finish(true)}>{manual ? 'Close guide' : 'Skip introduction'} <span aria-hidden="true">×</span></button></div>
    <nav className="feature-guide-controls" aria-label="Slide navigation">
      <progress value={index + 1} max={tutorialSteps.length} aria-label="Slideshow progress" />
      <div><button className="button outline small" disabled={index === 0} onClick={() => change(index - 1)}>Back</button><span aria-live="polite"><strong>Slide {index + 1} of {tutorialSteps.length}</strong><small>{tutorialSteps.length - index - 1 ? `${tutorialSteps.length - index - 1} slides remaining` : 'Final slide'}</small></span><button className="button small" onClick={() => index === tutorialSteps.length - 1 ? finish(false) : change(index + 1)}>{index === tutorialSteps.length - 1 ? manual ? 'Back to my workspace' : 'Create my first map' : 'Next'} <span aria-hidden="true">→</span></button></div>
    </nav>
    <div className="feature-guide-layout">
      <section className="feature-guide-copy" aria-live="polite">
        <h1 ref={heading} tabIndex={-1}>{step.title}</h1>
        <p>{step.body}</p>
        <ul>{step.tips.map(tip => <li key={tip}>{tip}</li>)}</ul>
      </section>
      <DemoSnapshot feature={step.id} />
    </div>

  </main>;
}

// Analytics is independent of rendering; queue early clicks until the run exists.
function sendSlideEvent(visit, action, step, reason = null) {
  const event = { action, step_number: step + 1, sequence_number: ++visit.sequence,
    elapsed_ms: Date.now() - visit.started, exit_reason: reason };
  if (visit.id) void transmitSlideEvent(visit.id, event);
  else visit.pending.push(event);
}
async function transmitSlideEvent(id, event) {
  try { await supabase.rpc('record_tutorial_event', { run_id: id, ...event }); }
  catch { /* Analytics must never block slides, navigation or map creation. */ }
}

function DemoSnapshot({ feature }) {
  const sourceFocus = ['public-data', 'government', 'telegram'].includes(feature);
  const regionFocus = ['regions', 'alerts'].includes(feature);
  return <figure className="feature-snapshot" aria-label={`Illustrative demo workspace: ${tutorialSteps.find(step => step.id === feature)?.title}`}>
    <figcaption><span className="feature-demo-dot" /> DEMO WORKSPACE <span>Illustrative reports and locations</span></figcaption>
    <div className="feature-demo-toolbar"><strong>Regional overview</strong><span className={regionFocus ? 'demo-focus' : ''}>Regions & alerts <b>2</b></span><span className={feature === 'sharing' ? 'demo-focus' : ''}>Share map ↗</span></div>
    <div className="feature-demo-workspace">
      <div className="feature-demo-sidebar">
        <div className={feature === 'maps' ? 'demo-focus' : ''}><small>MAP NAME</small><strong>Regional overview</strong><small>Saved to your account</small></div>
        <div className={feature === 'telegram' ? 'demo-focus' : ''}><small>YOUR TELEGRAM ACCOUNT</small><span>● Connected</span></div>
        <div className={feature === 'history' ? 'demo-focus' : ''}><small>YOUR SOURCES</small><span>All sources <b>7 days ⌄</b></span></div>
        <div className={sourceFocus ? 'demo-focus' : ''}>
          <span>01 &nbsp; Regional reports <b>7d</b></span><small>Telegram · Imported</small>
          <span>02 &nbsp; Earthquakes · USGS <b>3d</b></span><small>Official public feed</small>
          <span>03 &nbsp; U.S. public notices <b>7d</b></span><small>Federal Register · All topics</small>
          <span>04 &nbsp; NASA EONET <b>7d</b></span><small>Natural events worldwide</small>
        </div>
        <div className={sourceFocus ? 'demo-focus' : ''}><span className="feature-demo-add">＋ Add a Telegram source</span><span className="feature-demo-add">＋ Add public data</span></div>
      </div>
      <div className={`feature-demo-map ${['locations', 'regions'].includes(feature) ? 'demo-map-focus' : ''}`}>
        <svg viewBox="0 0 500 430" role="img" aria-label="Illustrative regional map with example report markers">
          <rect width="500" height="430" fill="#e9ede5" />
          <path d="M0 60 90 90 170 30 250 80 310 10 390 55 500 20M0 320 90 290 190 345 260 280 340 330 430 270 500 290" fill="none" stroke="#dce4d7" strokeWidth="65" />
          <path d="m20 80 100 50 55 100 125 35 60 100 140 35M80 430l60-150 110-80L330 0M0 240l150 10 150-100 200 20" fill="none" stroke="#fff" strokeWidth="7" />
          <path d="M80 0q90 110 40 180t70 130 40 120" fill="none" stroke="#b4cfd2" strokeWidth="9" />
          <path d="m190 40 100 40 30 100 100 35-25 120-140 45-90-90 35-110z" fill="#d2dfca" fillOpacity=".5" stroke="#9bb08f" strokeDasharray="5 5" />
          {regionFocus && <rect x="210" y="150" width="170" height="155" rx="3" fill="#5088aa" fillOpacity=".17" stroke="#326d93" strokeWidth="2" strokeDasharray="6 4" />}
          <g fill="#6d7d73" fontSize="13" fontFamily="Arial"><text x="125" y="105">Duhok</text><text x="135" y="245">Mosul</text><text x="280" y="205">Erbil</text><text x="320" y="340">Sulaymaniyah</text></g>
          {[[175,120,'2'],[265,180,'4'],[350,285,'1'],[210,310,'3']].map(([x,y,label]) => <g key={label}><circle cx={x} cy={y} r="22" fill="#183e49" fillOpacity=".12" /><circle cx={x} cy={y} r="15" fill="#183e49" stroke="white" strokeWidth="2" /><text x={x} y={y+4} textAnchor="middle" fill="white" fontSize="12">{label}</text></g>)}
        </svg>
        <span className="feature-demo-map-label">EXAMPLE LOCATIONS · NOT LIVE DATA</span>
        {['public-data', 'government', 'telegram', 'sharing', 'alerts', 'regions', 'locations'].includes(feature) && <div className="feature-demo-callout">
          <strong>{({ 'public-data': 'Official feeds, worldwide', government: 'Choose your public notice topics', telegram: 'Your connected Telegram sources', sharing: 'Choose what your link includes', alerts: '2 new updates in your watched area', regions: 'Watch this area', locations: '4 reports at this location' })[feature]}</strong>
          <span>{({ 'public-data': 'USGS earthquakes · NASA natural events', government: '✓ Infrastructure  ✓ Funding  ✓ Environment', telegram: 'Channel link → import window → mapped reports', sharing: 'Selected sources · Date windows · Saved snapshot', alerts: 'Open source ↗ · Mark read', regions: 'Name: Erbil and surroundings · Alerts on', locations: 'Approximate location · View original sources ↗' })[feature]}</span>
        </div>}
      </div>
      <div className={`feature-demo-updates ${feature === 'updates' ? 'demo-focus' : ''}`}><small>YOUR SOURCES</small><h3>Daily updates</h3><span>All sources ⌄</span><div className="feature-demo-tabs">All updates <b>On map</b> Needs review</div><small>TODAY · EXAMPLE REPORTS</small><article><strong>Regional report</strong><p>A source report with a mapped location.</p><span>Show location · Original source ↗</span></article><article><strong>Earthquake observation</strong><p>Location and magnitude supplied by USGS.</p><span>Observation date · Show location</span></article><article><strong>Public notice</strong><p>A notice from your selected government topics.</p><span>Publication date · Open source ↗</span></article></div>
    </div>
  </figure>;
}
