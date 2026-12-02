import { sourceCategories, sourceCategory } from './lib/sourceAppearance.js';
import FeatureSlideshow from './FeatureSlideshow.jsx';
import { shouldShowFeatureIntro } from './lib/featureIntro.js';
import TelegramConnection from './TelegramConnection.jsx';
import TelegramMessages from './TelegramMessages.jsx';
import GovernmentUpdates, { PublicUpdatesDialog } from './GovernmentUpdates.jsx';
import UpdatesPanel from './UpdatesPanel.jsx';
import Feedback from './Feedback.jsx';
import { buildShareFilters, shareFilterDescription } from './lib/shareFilters.js';
import { eventDate } from './lib/eventDates.js';
import RegionAlerts from './RegionAlerts.jsx';
import { useRegionAlerts } from './lib/useRegionAlerts.js';
import { regionBounds } from './lib/regions.js';
import PublicDataDetails, { PublicDataDialog } from './PublicData.jsx';
import { recordUserEvent } from './lib/userEvents.js';
import { DEFAULT_SOURCE_HISTORY, historyDaysForSource, readSourceHistory, saveSourceHistory, sourceHistoryFilter, sourceHistoryWindows } from './lib/sourceHistory.js';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import './App.css';
import MapGraphic from './MapGraphic.jsx';
import { eventMapPoint, locationCounts } from './lib/locationDisplay.js';
import { normalizeTelegramLink } from './telegram.js';
import { readProfile, setupError, supabase } from './lib/supabase.js';
import { useAccount } from './lib/useAccount.js';
import { withTimeout } from './lib/requestTimeout.js';
import { canShareMap, sharedMapToken } from './sharing.js';
import SharedMap from './SharedMap.jsx';
const palettes = {
  Harbor: {
    background: '#f5f5f1',
    surface: '#ffffff',
    primary: '#183e49',
    accent: '#8e7382',
    text: '#23383b',
    muted: '#71817e',
    border: '#dce2dc'
  },
  Meadow: {
    background: '#f4f6ef',
    surface: '#ffffff',
    primary: '#536b60',
    accent: '#aacb96',
    text: '#293c34',
    muted: '#748391',
    border: '#dce4d6'
  },
  Slate: {
    background: '#f1f4f7',
    surface: '#ffffff',
    primary: '#193d4a',
    accent: '#839fb9',
    text: '#253b4b',
    muted: '#70818f',
    border: '#d7e0e8'
  }
};
function readSaved(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? fallback;
  } catch {
    return fallback;
  }
}
const links = [['home', 'Overview'], ['why-us', 'Why Geo Mapper'], ['pricing', 'Services & pricing']];
function Icon({
  name,
  size = 20
}) {
  const paths = {
    arrow: 'M5 12h14m-6-6 6 6-6 6',
    collapse: 'm14 6-6 6 6 6',
    expand: 'm10 6 6 6-6 6',
    layers: 'm12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5',
    map: 'm9 4-6 3v14l6-3 6 3 6-3V4l-6 3-6-3Zm0 0v14m6-11v14',
    plus: 'M12 5v14M5 12h14',
    check: 'm5 12 4 4L19 6',
    pin: 'M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0ZM12 7v6m-3-3h6',
    palette: 'M12 3a9 9 0 1 0 0 18c3 0 1-4 3-4h2c6 0 5-14-5-14ZM7 9h.01M12 6h.01M17 9h.01M7 14h.01',
    chevron: 'm6 9 6 6 6-6',
    search: 'm16 16 5 5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
    close: 'm6 6 12 12M6 18 18 6'
  };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name] || paths.map} /></svg>;
}
function WorkspaceArtwork({ variant = 0 }) {
  return <svg className={`workspace-artwork artwork-variant-${variant % 3}`} viewBox="0 0 600 280" fill="none" aria-hidden="true">
    <path className="art-land" d="M-30 50 85 20 160 63 229 35 310 80 367 53 460 90 530 47 630 80V310H-30Z" />
    <g className="art-contours" stroke="currentColor">
      <path d="M-20 130C70 25 117 185 221 101S358 170 449 93 558 122 630 30" />
      <path d="M-20 153C70 48 117 208 221 124S358 193 449 116 558 145 630 53" />
      <path d="M-20 176C70 71 117 231 221 147S358 216 449 139 558 168 630 76" />
      <path d="M-20 199C70 94 117 254 221 170S358 239 449 162 558 191 630 99" />
      <path d="M-20 222C70 117 117 277 221 193S358 262 449 185 558 214 630 122" />
      <path d="M-20 245C70 140 117 300 221 216S358 285 449 208 558 237 630 145" />
    </g>
    <path className="art-river" d="M350-20C420 65 235 80 298 145S450 178 395 300" />
    <path className="art-route" d="m120 190 105-90 170 75 95-75" strokeDasharray="5 7" />
    {[ [120, 190], [225, 100], [395, 175] ].map(([cx, cy]) => <g key={cx}><circle className="art-pin-halo" cx={cx} cy={cy} r="17" /><circle className="art-pin" cx={cx} cy={cy} r="5" /></g>)}
  </svg>;
}
function App() {
  const [page, setPage] = useState(location.hash.slice(1) || 'home');
  const [theme, setTheme] = useState(() => ({
    ...palettes.Harbor,
    ...readSaved('textmapper-colors', {})
  }));
  const { user, loading: authLoading, error: accountError, setUser } = useAccount();
  const [notice, setNotice] = useState('');
  const [guideReturn, setGuideReturn] = useState('workspace');
  const [feedbackPage, setFeedbackPage] = useState(null);
  const [feedbackPromptAccount, setFeedbackPromptAccount] = useState(null);
  useEffect(() => {
    const change = () => {
      setPage(location.hash.slice(1) || 'home');
      window.scrollTo(0, 0);
    };
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  useEffect(() => {
    localStorage.setItem('textmapper-colors', JSON.stringify(theme));
  }, [theme]);
  useEffect(() => {
    if (notice) {
      const id = setTimeout(() => setNotice(''), 4500);
      return () => clearTimeout(id);
    }
  }, [notice]);
  const go = p => {
    location.hash = p;
  };
  const openGuide = () => {
    setGuideReturn(page === 'guide' ? 'workspace' : page);
    go('guide');
  };
  const logout = async () => {
    const { error } = await supabase.auth.signOut();
    if (error) { setNotice(error.message); return; }
    setUser(null);
    setFeedbackPromptAccount(null);
    setFeedbackPage(null);
    go('home');
  };
  const workspace = page === 'workspace' || /^workspace\/[0-9a-f-]{36}$/i.test(page);
  const requestedMapId = workspace ? page.split('/')[1] || null : null;
  const accountPage = Boolean(user) && (workspace || ['settings', 'plans', 'guide'].includes(page));
  const currentPlan = user?.plan || 'Free';
  const shareToken = sharedMapToken(page);
  const feedbackContext = shareToken ? 'shared_map' : requestedMapId ? 'map' : page.split('/')[0].slice(0, 40) || 'home';
  const userId = user?.id;
  useEffect(() => {
    if (!feedbackPromptAccount || feedbackPromptAccount !== userId || ['login', 'signup'].includes(page)) return;
    let active = true;
    async function checkFeedback() {
      try {
        const { data, error } = await withTimeout(supabase.rpc('has_submitted_feedback'));
        if (active && !error && data === false) {
          setFeedbackPage(current => current || { page: feedbackContext, prompted: true });
        }
      } catch {
        // Leave manual feedback available if submission status is unavailable.
      } finally {
        if (active) setFeedbackPromptAccount(null);
      }
    }
    void checkFeedback();
    return () => { active = false; };
  }, [feedbackPromptAccount, userId, page, feedbackContext]);
  const saveUser = async next => {
    try {
      const { error } = await supabase.from('profiles').update({ name: next.name }).eq('id', user.id);
      if (error) throw error;
      setUser(await readProfile(user.id));
      setNotice('Profile updated.');
    } catch (error) { setNotice(error.message); }
  };
  const navigation = accountPage ? [['workspace', 'My maps'], ['settings', 'Settings'], ['plans', 'Plans']] : links;
  // Replace the page's DOM as a unit on navigation. Mapbox owns DOM inside
  // workspace maps; it must never be reused by the landing page or another route.
  return <div key={page} className={`app ${requestedMapId ? 'workspace-app' : ''} ${accountPage ? 'account-app' : ''}`} style={Object.fromEntries(Object.entries(theme).map(([key, value]) => [`--${key}`, value]))}>
    <header className="site-header">{requestedMapId ? <a className="workspace-brand" href="#home" aria-label="Geo Mapper home" title="Geo Mapper home"><Icon name="layers" size={19} /><span>Geo Mapper</span></a> : <a className="brand" href="#home"><span className="brand-icon"><Icon name="layers" size={25} /></span>Geo Mapper<span className="brand-dot">.</span></a>}
      <nav aria-label="Main navigation">{navigation.map(([id, label]) => <a key={id} className={page === id || (id === 'workspace' && workspace) ? 'active' : ''} href={`#${id}`}>{label}</a>)}</nav>
      <div className="header-actions">{user && <button className="tutorial-button header-tutorial" onClick={openGuide}>Feature guide</button>}<button className="feedback-trigger" onClick={() => setFeedbackPage({ page: feedbackContext })}>Give feedback</button>{user ? <><a className={`text-link ${accountPage ? '' : 'workspace-link'}`} href={accountPage ? "#plans" : "#workspace"}>{accountPage ? currentPlan : "My workspace"}</a><details className="account"><summary>{user.name.split(' ')[0]} <Icon name="chevron" size={14} /></summary><div className="dropdown"><a href="#home">Overview</a><a href="#settings">Settings</a><a href="#plans">Manage plan</a><button onClick={logout}>Log out</button></div></details></> : <><a className="text-link" href="#login">Log in</a><a className="button small" href="#signup">Get started <Icon name="arrow" size={15} /></a></>}</div>
    </header>
    {accountError && <p className="section-wrap" role="alert">{accountError}</p>}
    {authLoading && <p className="section-wrap" role="status">Loading your account…</p>}
    {page === 'home' && <main><section className="hero section-wrap"><div className="hero-copy"><div className="eyebrow"><span /> YOUR SOURCES. YOUR MAP.</div><h1>Your sources.<br />Events in <em>view.</em></h1><p className="lead">Choose the Telegram sources you trust. Geo Mapper is being built to turn their reports into an automatically updating map of events, ready to share with your community.</p><div className="button-row"><a className="button" href={user ? '#workspace' : '#signup'}>Get Started! <Icon name="arrow" size={18} /></a><a className="secondary-link" href="#why-us">Discover Geo Mapper <span>↗</span></a></div><div className="hero-note"><span className="tiny-check">✓</span> You choose what to trust. Geo Mapper does not verify reports.</div></div><div className="hero-visual"><div className="map-topline"><span><span className="live-dot" /> From source reports to mapped events</span><Icon name="layers" size={17} /></div><MapGraphic /><div className="map-story"><span className="story-icon"><Icon name="pin" /></span><div><span className="micro-label">A SHARED VIEW OF EVENTS</span><strong>Your chosen sources, on one map.</strong></div><span className="story-count">04 <small>reports</small></span></div><div className="map-coordinate">EXAMPLE REPORTS <span>MAPBOX BASEMAP</span></div></div></section>
      <section className="principles section-wrap"><span className="eyebrow">FROM REPORTS TO EVENTS</span><div><Icon name="layers" /><h3>Choose your sources</h3><p>Start with links to the Telegram channels and groups you already follow.</p></div><div><Icon name="pin" /><h3>Follow new reports</h3><p>The planned service will locate reported events and update your map automatically.</p></div><div><Icon name="map" /><h3>Share one map</h3><p>Premium users will be able to share a snapshot. Viewers can sign up for free to follow later updates.</p></div></section>

    </main>}
    {page === 'why-us' && <main className="section-wrap page-content"><div className="page-heading"><div className="eyebrow">CHOSEN BY YOU. MAPPED FOR YOUR COMMUNITY.</div><h1>The sources you trust.<br />One shared <em>view.</em></h1><p className="lead">For communities and diaspora groups following conflicts, disasters, and local issues that receive little wider coverage. The goal is less time reading separate feeds and locating each report by hand.</p></div><Comparison /><div className="center-cta"><h2>Keep your community in the picture.</h2><a className="button" href="#workspace">Set up your sources <Icon name="arrow" size={18} /></a></div></main>}
    {page === 'pricing' && <Pricing user={user} onPlanChange={async () => setUser(await readProfile(user.id))} />}
    {['signup', 'login'].includes(page) && <Auth key={page} signup={page === 'signup'} onSignedIn={setFeedbackPromptAccount} />}
    {workspace && !authLoading && (user ? <Workspace key={user.id} userId={user.id} requestedMapId={requestedMapId} notify={setNotice} plan={currentPlan} /> : <div className="gate section-wrap"><Icon name="map" size={42} /><h1>Your sources start here.</h1><p>Log in to save your map and sources.</p><a className="button" href="#login">Log in to continue <Icon name="arrow" size={18} /></a></div>)}
    {shareToken && !authLoading && <SharedMap key={shareToken} token={shareToken} user={user} />}
    {page === 'colors' && <Colors theme={theme} setTheme={setTheme} notify={setNotice} />}
    {['settings', 'plans'].includes(page) && !authLoading && (user ? page === 'plans' ? <Pricing user={user} onPlanChange={async () => setUser(await readProfile(user.id))} /> : <main className="section-wrap page-content"><div className="page-heading"><span className="eyebrow">YOUR ACCOUNT</span><h1>Your <em>settings.</em></h1><p className="lead">Make yourself at home. Manage your profile and plan.</p></div><div className="account-settings"><form className="settings-card" onSubmit={e => {
      e.preventDefault();
      const name = new FormData(e.currentTarget).get('name').trim();
      if (name) saveUser({ ...user, name });
    }}><h2>Profile</h2><label>Display name<input name="name" defaultValue={user.name} required maxLength={60} /></label><button className="button">Save profile</button><p className="muted">Your profile is saved to your account.</p></form><section className="account-plan"><span className="eyebrow">YOUR PLAN</span><h2>{currentPlan}</h2><p>{currentPlan === 'Free' ? 'One map, up to three sources and 14 days of history. Follow shared maps for free.' : 'Unlimited maps and sources, extended history and share links for your maps.'}</p><a className="button" href="#plans">{currentPlan === 'Free' ? 'Explore Premium' : 'Manage plan'} <Icon name="arrow" size={18} /></a></section></div></main> : <main className="gate section-wrap"><h1>Your account awaits.</h1><p>Log in to manage your profile and plan.</p><a className="button" href="#login">Log in</a></main>)}
    {!shareToken && !workspace && !['home', 'why-us', 'pricing', 'signup', 'login', 'workspace', 'colors', 'settings', 'plans', 'guide'].includes(page) && <main className="gate"><h1>Page not found.</h1><a href="#home" className="button">Back to overview</a></main>}
    {!workspace && !accountPage && page !== 'guide' && <footer className="section-wrap"><a className="brand" href="#home"><Icon name="layers" size={20} />Geo Mapper.</a><span>Your trusted sources. A shared view of events.</span></footer>}
    {page === 'guide' && !authLoading && !user && <main className="gate section-wrap"><h1>Explore Geo Mapper</h1><a className="button" href="#login">Log in to continue</a></main>}
    {page === 'guide' && user && <FeatureSlideshow key={user.id} manual onDone={() => go(guideReturn)} onSkip={() => go(guideReturn)} />}
    {feedbackPage && <Feedback {...feedbackPage} onClose={() => setFeedbackPage(null)} />}
    {notice && <div className="toast" role="status">{notice}<button aria-label="Dismiss notification" onClick={() => setNotice('')}><Icon name="close" size={16} /></button></div>}
  </div>;
}
function Pricing({ user, onPlanChange }) {
  const [showDowngrade, setShowDowngrade] = useState(false);
  const [activating, setActivating] = useState(false);
  const [planError, setPlanError] = useState('');
  const activateTesting = async () => {
    if (activating) return;
    setActivating(true); setPlanError('');
    try {
      const { error } = await withTimeout(supabase.rpc('activate_testing_premium'));
      if (error) throw error;
      await onPlanChange();
    } catch (error) { setPlanError(`Testing Premium activation failed. ${error.message}`); }
    finally { setActivating(false); }
  };
  const plans = [
    {
      name: 'Free', audience: 'For getting started', price: 'Free',
      description: 'Follow your sources and keep up with shared maps.',
      features: ['One personal map', 'Up to 3 Telegram sources', '14 days of source history', 'Follow updates on shared maps'],
    },
    {
      name: 'Individual Premium', audience: 'For one person', price: 'Free during testing',
      description: 'Follow more sources with a premium account for a single user.',
      features: ['Unlimited Telegram sources', 'Unlimited maps for one user', 'Create share links for your maps', 'Access to later shared-map updates'],
    },
    {
      name: 'Business Premium', audience: 'For teams', price: 'Coming soon',
      description: 'Follow multiple maps with your team. Collaboration is in development.',
      features: ['Team collaboration (planned)', 'Create share links for your maps', 'Base fee plus a charge per user'],
    },
  ];
  return <main className="section-wrap page-content">
    <div className="page-heading"><span className="eyebrow">{user ? "YOUR PLAN" : "ON YOUR OWN, OR TOGETHER"}</span><h1>A plan for your<br /><em>perspective.</em></h1><p className="lead">Choose a plan for the maps and sources you follow.</p><p className="muted">Free includes one map, three sources and 14 days of history. Premium includes more maps, more sources and share links. Individual Premium is free during testing. No card required. Business Premium is coming soon.</p></div>
    {planError && <p className="form-error" role="alert">{planError}</p>}
    <div className="pricing-grid plans-grid">{plans.map((plan, index) => <article key={plan.name} className={`price-card ${index === 1 ? 'featured' : ''}`}>
      <span className="eyebrow">{plan.audience}</span><h2>{plan.name}</h2><div className="plan-price">{plan.price}</div><p>{plan.description}</p>
      <ul>{plan.features.map(feature => <li key={feature}><Icon name="check" size={17} />{feature}</li>)}</ul>
      {user ? <button className="button outline" disabled={activating || user.plan === plan.name || index === 2 || (index === 1 && user.plan === 'Business Premium')} onClick={index === 0 ? () => setShowDowngrade(true) : activateTesting}>{user.plan === plan.name ? 'Current plan' : index === 0 ? 'Downgrade to Free' : index === 1 ? activating ? 'Activating…' : user.plan === 'Business Premium' ? 'Included in your plan' : 'Free during testing' : 'Coming soon'}</button> : index === 2 ? <button className="button outline" disabled>Coming soon</button> : <a className="button" href="#signup">{index === 0 ? 'Create a free account' : 'Free during testing'} <Icon name="arrow" size={15} /></a>}
    </article>)}</div>
    <section className="sharing-explainer"><span className="eyebrow">SHARED MAPS</span><h2>Share with Premium.<br />Follow updates for free.</h2><div className="sharing-columns"><div><h3>Premium map owners</h3><p>Individual and Business Premium users can create share links. Each link captures the latest map update at the moment it is created.</p></div><div><h3>Visitors and free accounts</h3><p>Visitors see that snapshot without an account. Signing up for a free account unlocks subsequent updates as new reports are collected. Viewing later updates does not require Premium for now.</p></div></div><p className="muted">Public notices are checked daily. Connected Telegram sources update as new reports are collected.</p></section>
    {showDowngrade && <DowngradeDialog onClose={() => setShowDowngrade(false)} onDone={onPlanChange} />}
  </main>;
}
function DowngradeDialog({ onClose, onDone }) {
  const dialog = useRef(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { dialog.current.showModal(); }, []);
  const downgrade = async () => {
    setBusy(true); setError('');
    try {
      const { error } = await supabase.rpc('downgrade_to_free');
      if (error) throw error;
      await onDone(); onClose();
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  };
  return <dialog className="modal source-dialog" ref={dialog} aria-labelledby="downgrade-title" onCancel={event => { if (busy) event.preventDefault(); else onClose(); }}>
    <h2 id="downgrade-title">Switch to Free?</h2><p>Free includes one map, three sources and 14 days of history. You will no longer be able to create share links.</p><p>Keep one map with up to three sources before switching. Your saved data stays in your account.</p>
    {error && <p className="form-error" role="alert">{error}</p>}
    <div className="button-row"><button className="button" disabled={busy} onClick={downgrade}>{busy ? 'Updating…' : 'Switch to Free'}</button><button className="button outline" disabled={busy} onClick={onClose}>Keep my plan</button></div>
  </dialog>;
}
function SharingDialog({ onClose, mapId, plan, sources, historyDays, sourceHistoryDays }) {
  const [busy, setBusy] = useState(false);
  const [url, setUrl] = useState('');
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const allowed = canShareMap(plan);
  const createLink = async () => {
    if (!allowed || busy) return;
    setBusy(true); setError('');
    try {
      const { data, error } = await supabase.rpc('create_map_share', { target_map: mapId, source_filters: buildShareFilters(sources, historyDays, sourceHistoryDays, plan === 'Free') });
      if (error) throw error;
      setUrl(`${window.location.origin}${window.location.pathname}#share/${data}`);
    } catch (error) { setError(error.message); }
    finally { setBusy(false); }
  };
  const copyLink = async () => {
    try { await navigator.clipboard.writeText(url); setCopied(true); }
    catch { setError('Select the link above and copy it manually.'); }
  };
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog className="modal source-dialog sharing-dialog" ref={dialog} onCancel={onClose} aria-labelledby="sharing-title">
    <button className="place-close" aria-label="Close sharing details" onClick={onClose}><Icon name="close" /></button>
    <span className="eyebrow">PREMIUM SHARING</span><h2 id="sharing-title">Share your map</h2>
    <p>Create a link anyone can open. Visitors see a snapshot using your current date filters. Signed-in viewers can refresh for newer updates within those same ranges.</p>
    <p><strong>{shareFilterDescription(buildShareFilters(sources, historyDays, sourceHistoryDays, plan === 'Free').map(filter => filter.days))}</strong> · Event or observation dates, with publication dates used when unknown.</p>
    <p className="muted">The link includes the map name, mapped report titles, locations and original source links. Share it only with people you want to give access.</p>
    {error && <p role="alert">{error}</p>}
    {allowed ? url ? <><label>Share link<input value={url} readOnly onFocus={event => event.target.select()} /></label><button className="button small" onClick={copyLink}>{copied ? 'Copied' : 'Copy link'}</button></> : <button className="button small" disabled={busy} onClick={createLink}>{busy ? 'Creating…' : 'Create share link'}</button> : <p>Sharing requires Individual or Business Premium.</p>}
  </dialog>;
}
function Comparison() {
  const rows = [
    ['Choose information sources', 'Follow separate Telegram channels and groups', 'One map built from your chosen source links'],
    ['Locate reported events', 'Look up each place by hand', 'Automatically locate events described in reports'],
    ['Keep up with new reports', 'Revisit each source individually', 'Periodically check sources and update the map'],
    ['Share the geographic picture', 'Compile posts, links, and summaries', 'Premium users share a snapshot; viewers sign up free for later updates']
  ];
  return <div className="comparison">
    <table><thead><tr><th>Your workflow</th><th>Following sources manually</th><th className="highlight"><Icon name="layers" /> Planned Geo Mapper experience</th></tr></thead>
      <tbody>{rows.map(([feature, manual, planned]) => <tr key={feature}><th scope="row">{feature}</th><td>{manual}</td><td className="highlight">{planned}</td></tr>)}</tbody>
    </table>
    <p className="table-note">These are planned capabilities. Maps and source links are saved to your account. Automatic collection and sharing are not connected.</p>
    <div className="trust-note"><h3>You decide which sources to trust.</h3><p>Geo Mapper is designed to map reports from your chosen sources. It does not independently verify the reports or establish that an event occurred.</p></div>
  </div>;
}
function Auth({ signup, onSignedIn }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const submit = async event => {
    event.preventDefault();
    if (!supabase || busy) return;
    const values = new FormData(event.currentTarget);
    setBusy(true); setError(''); setMessage('');
    try {
      const email = values.get('email').trim();
      const password = values.get('password');
      const result = await withTimeout(signup
        ? supabase.auth.signUp({ email, password, options: {
          data: { name: values.get('name').trim() },
          emailRedirectTo: window.location.origin + window.location.pathname,
        } })
        : supabase.auth.signInWithPassword({ email, password }));
      if (result.error) throw result.error;
      if (signup && !result.data.session) setMessage('Check your email to confirm your account, then log in.');
      if (!signup && result.data.session) onSignedIn(result.data.session.user.id);
    } catch (failure) {
      const emailLimited = failure.code === 'over_email_send_rate_limit'
        || /email rate limit exceeded/i.test(failure.message || '');
      setError(emailLimited
        ? 'We can’t send a confirmation email right now because the email sending limit has been reached. Please try again later. If you already confirmed your account, log in below.'
        : failure.message);
    }
    finally { setBusy(false); }
  };
  return <main className="auth-layout section-wrap"><div className="auth-intro"><div className="eyebrow">A MAP OF WHAT MATTERS TO YOUR COMMUNITY</div><h1>Your sources.<br />Your <em>perspective.</em></h1><p className="lead">Save your map and chosen Telegram sources to your account.</p><div className="auth-map"><MapGraphic /></div></div><form className="auth-card" onSubmit={submit}><span className="eyebrow">GEO MAPPER</span><h2>{signup ? 'Start exploring.' : 'Welcome back.'}</h2><p>{signup ? 'Create your free account.' : 'Log in to your workspace.'}</p><div className="testing-access-note"><strong>Free Premium for testers</strong><p>As a tester, you automatically receive Individual Premium when you sign in. Try unlimited maps and sources, plus sharing—no card required, and you won’t be charged automatically.</p></div>{signup && <label>Your name<input name="name" autoComplete="name" required maxLength={60} /></label>}<label>Email address<input name="email" type="email" autoComplete="email" required /></label><label>Password<input name="password" type="password" autoComplete={signup ? 'new-password' : 'current-password'} minLength={6} required /></label>{(error || setupError) && <p role="alert">{error || setupError}</p>}{message && <p role="status">{message}</p>}<button className="button" disabled={busy || !supabase}>{busy ? 'Please wait…' : signup ? 'Create account' : 'Log in'}<Icon name="arrow" size={18} /></button><div className="auth-switch">{signup ? 'Already have an account?' : 'New around here?'} <a href={signup ? '#login' : '#signup'}>{signup ? 'Log in' : 'Get started'}</a></div></form></main>;
}
function Colors({
  theme,
  setTheme,
  notify
}) {
  const exportTheme = () => {
    const css = ':root {\n' + Object.entries(theme).map(([k, v]) => `  --${k}: ${v};`).join('\n') + '\n}\n';
    const url = URL.createObjectURL(new Blob([css], {
      type: 'text/css'
    }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'geo-mapper-colors.css';
    a.click();
    URL.revokeObjectURL(url);
    notify('Color palette exported as CSS.');
  };
  return <main className="section-wrap page-content"><div className="colors-heading"><div className="page-heading"><span className="eyebrow">A PALETTE OF POSSIBILITIES</span><h1>Find your <em>colors.</em></h1><p className="lead">Professional, simple, and a little unexpected. Try a starting point, then make it yours.</p></div><button className="button outline small" onClick={exportTheme}>Export palette <span>↓</span></button></div><div className="palette-presets">{Object.entries(palettes).map(([name, colors]) => <button key={name} className={`preset ${JSON.stringify(theme) === JSON.stringify(colors) ? 'selected' : ''}`} onClick={() => setTheme({
        ...colors
      })}><span className="preset-colors">{['background', 'primary', 'accent', 'muted'].map(k => <i key={k} style={{
            background: colors[k]
          }} />)}</span><span>{name}</span><span className="preset-description">{name === 'Harbor' ? 'Warm & considered' : name === 'Meadow' ? 'Natural & welcoming' : 'Clear & composed'}</span></button>)}</div><div className="color-editor"><div><div className="section-title"><h2>The details make it yours.</h2><span className="saved-indicator">● Saved automatically</span></div><div className="swatch-grid">{Object.entries(theme).map(([key, value]) => <label className="swatch-card" key={key}><span className="swatch" style={{
              background: value
            }}><input type="color" aria-label={`${key} color`} value={value} onChange={e => setTheme({
                ...theme,
                [key]: e.target.value
              })} /><span>Edit ↗</span></span><span className="swatch-info"><strong>{key}</strong><code>{value.toUpperCase()}</code></span></label>)}</div><button className="reset-button" onClick={() => {
          setTheme({
            ...palettes.Harbor
          });
          notify('Restored the Harbor palette.');
        }}>↺ Reset to default palette</button></div><aside className="preview-card"><span className="eyebrow">LIVE PREVIEW</span><div className="mini-map"><MapGraphic /></div><h3>A fresh perspective.</h3><p>Your palette is applied to every page, in real time.</p><div className="button-row"><a href="#home" className="button small">Explore <Icon name="arrow" size={15} /></a><span className="preview-tag">Source report</span></div></aside></div><p className="muted palette-note">Colors are saved on this device. Export the CSS file when you’ve found your palette.</p></main>;
}
function HistorySelect({ value, onChange, label, free }) {
  return <select className="source-history-select" aria-label={label} title={label} value={value} onChange={event => onChange(Number(event.target.value))}>
    {value === 'mixed' && <option value="mixed" disabled>Custom</option>}
    {[1, 3, 7, 14, ...(free ? [] : [30, 0])].map(days => <option key={days} value={days}>{days ? `${days} ${days === 1 ? 'day' : 'days'}` : 'All history'}</option>)}
  </select>;
}
function Workspace({ notify, plan, requestedMapId, userId }) {
  const canShare = canShareMap(plan);
  const sourceLimit = plan === 'Free' ? 3 : Infinity;
  const viewedMap = useRef(null);
  const regionAlerts = useRegionAlerts(requestedMapId);
  const [showRegionAlerts, setShowRegionAlerts] = useState(false);
  const [drawingRegion, setDrawingRegion] = useState(false);
  const [selectedRegion, setSelectedRegion] = useState(null);
  const cancelRegionSelection = useCallback(() => {
    setDrawingRegion(false);
    setSelectedRegion(null);
  }, []);
  const closeRegionAlerts = useCallback(() => {
    setShowRegionAlerts(false);
    setSelectedRegion(null);
  }, []);
  const handleRegionSelection = useCallback(bounds => {
    setSelectedRegion({ mapId: requestedMapId, bounds });
    setDrawingRegion(false);
    setShowRegionAlerts(true);
  }, [requestedMapId]);
  const [telegramConnected, setTelegramConnected] = useState(false);
  const [name, setName] = useState('');
  const [maps, setMaps] = useState([]);
  const [introDismissed, setIntroDismissed] = useState(false);
  const [mapId, setMapId] = useState(null);
  const [sources, setSources] = useState([]);
  const [events, setEvents] = useState([]);
  const eventsMapId = useRef(null);
  const [eventLoadError, setEventLoadError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [reload, setReload] = useState(0);
  const [selectedId, setSelectedId] = useState(null);
  const [adding, setAdding] = useState(false);
  const [showPublicUpdates, setShowPublicUpdates] = useState(false);
  const [showPublicData, setShowPublicData] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [showSharing, setShowSharing] = useState(false);
  const [sourceError, setSourceError] = useState('');
  const [focusRequest, setFocusRequest] = useState(null);
  useEffect(() => {
    if (!requestedMapId) { viewedMap.current = null; return; }
    if (loading || mapId !== requestedMapId || viewedMap.current === requestedMapId) return;
    viewedMap.current = requestedMapId;
    void recordUserEvent('map_viewed', `map_viewed:${crypto.randomUUID()}`, requestedMapId);
  }, [requestedMapId, mapId, loading]);
  const [historyPreferences, setHistoryPreferences] = useState(() => readSourceHistory(userId));
  const { historyDays, sourceHistoryDays } = historyPreferences[requestedMapId] || DEFAULT_SOURCE_HISTORY;
  useEffect(() => { saveSourceHistory(userId, historyPreferences); }, [userId, historyPreferences]);
  const setAllSourceHistory = days => {
    setHistoryPreferences(previous => ({ ...previous, [requestedMapId]: { historyDays: days, sourceHistoryDays: {} } }));
    setFocusRequest(null);
  };
  const setOneSourceHistory = (sourceId, days) => {
    setHistoryPreferences(previous => {
      const current = previous[requestedMapId] || DEFAULT_SOURCE_HISTORY;
      return { ...previous, [requestedMapId]: { ...current, sourceHistoryDays: { ...current.sourceHistoryDays, [sourceId]: days } } };
    });
    setFocusRequest(null);
  };
  const freeHistory = plan === 'Free';
  const effectiveDays = historyDaysForSource('', historyDays, {}, freeHistory);
  const sourceDayValues = sources.map(item => historyDaysForSource(item.id, historyDays, sourceHistoryDays, freeHistory));
  const allHistoryValue = new Set(sourceDayValues).size > 1 ? 'mixed' : (sourceDayValues[0] ?? effectiveDays);
  const [historyNow, setHistoryNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setHistoryNow(Date.now()), 60000);
    return () => clearInterval(timer);
  }, []);
  const historyFilter = sourceHistoryFilter(sources, historyDays, sourceHistoryDays, freeHistory, historyNow);
  const historyWindows = useMemo(() => sourceHistoryWindows(sources, historyDays, sourceHistoryDays, freeHistory, historyNow), [sources, historyDays, sourceHistoryDays, freeHistory, historyNow]);
  const points = useMemo(() => events.map(event => ({ ...eventMapPoint(event, sources.find(source => source.id === event.messages?.source_id)),
    sourceTitle: sources.find(source => source.id === event.messages?.source_id)?.title })), [events, sources]);
  const source = sources.find(item => item.id === selectedId);
  useEffect(() => {
    let active = true;
    let pending = false;
    let firstLoad = true;
    const load = async () => {
      if (pending) return;
      pending = true;
      try {
        const { data: savedMaps, error: mapError } = await supabase.from('maps').select('id,name').order('created_at');
        if (mapError) throw mapError;
        const current = savedMaps.find(item => item.id === requestedMapId);
        let savedSources = []; const savedEvents = [];
        let eventReadError = null;
        if (current) {
          const { data, error } = await supabase.from('sources').select('id,title,url,status,kind').eq('map_id', current.id).order('created_at');
          if (error) throw error;
          savedSources = data;
          if (data.length) {
            // Page through events; do not silently truncate at the API row limit.
            for (let offset = 0; ; offset += 500) {
              const { data: batch, error: eventError } = await supabase.from('events')
                .select('*,messages!inner(source_id,text,url,published_at,media_type)')
                .in('messages.source_id', data.map(item => item.id))
                .or(sourceHistoryFilter(data, historyDays, sourceHistoryDays, plan === 'Free', historyNow), { referencedTable: 'messages' }).order('id').range(offset, offset + 499);
              if (eventError) {
                eventReadError = eventError;
                break;
              }
              savedEvents.push(...batch.filter(event => {
                const days = historyDaysForSource(event.messages.source_id, historyDays, sourceHistoryDays, plan === 'Free');
                const date = Date.parse(eventDate(event, event.messages));
                return Number.isFinite(date) && date <= historyNow && (!days || date >= historyNow - days * 86400000);
              }));
              if (batch.length < 500) break;
            }
          }
        }
        if (active) {
          setLoadError('');
          setMaps(savedMaps); setMapId(current?.id || null);
          if (firstLoad) setName(current?.name || 'My event map');
          firstLoad = false;
          setSources(previous => JSON.stringify(previous) === JSON.stringify(savedSources) ? previous : savedSources);
          setEventLoadError(Boolean(eventReadError));
          if (eventReadError) {
            if (eventsMapId.current !== current?.id) {
              eventsMapId.current = null;
              setEvents([]);
            }
          } else {
            eventsMapId.current = current?.id ?? null;
            setEvents(previous => JSON.stringify(previous) === JSON.stringify(savedEvents) ? previous : savedEvents);
          }
        }
      } catch (error) {
        if (active) setLoadError(error.code === '57014'
          ? 'Your workspace is taking longer to load. We’ll check again shortly.'
          : 'Could not load your workspace. We’ll check again shortly.');
      }
      finally { pending = false; if (active) setLoading(false); }
    };
    load();
    const timer = setInterval(() => { if (!document.hidden) load(); }, 15000);
    return () => { active = false; clearInterval(timer); };
  }, [requestedMapId, reload, historyDays, sourceHistoryDays, plan, historyNow]);
  const createMap = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const { data, error } = await supabase.from('maps').insert({ name: 'My event map' }).select('id,name').single();
      if (error) throw error;
      setMapId(data.id); location.hash = `workspace/${data.id}`; setReload(value => value + 1);
    } catch { notify('Could not create the map. Please try again.'); }
    finally { setBusy(false); }
  };
  const saveMapName = async () => {
    const trimmed = name.trim();
    if (!trimmed) { setName(maps.find(item => item.id === mapId)?.name || 'My event map'); return; }
    if (trimmed === maps.find(item => item.id === mapId)?.name) return;
    const { error } = await supabase.from('maps').update({ name: trimmed }).eq('id', mapId);
    if (error) notify(error.message);
    else { setMaps(items => items.map(item => item.id === mapId ? { ...item, name: trimmed } : item)); notify('Map name saved.'); }
  };
  const removeSource = async id => {
    if (busy) return;
    setBusy(true);
    try {
      const { error } = await supabase.from('sources').delete().eq('id', id);
      if (error) throw error;
      setSelectedId(null); setReload(value => value + 1);
      notify('Source removed from your account.');
    } catch (error) { notify(error.message); }
    finally { setBusy(false); }
  };
  const addSource = async event => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const title = data.get('title').trim();
    let url;
    try {
      url = normalizeTelegramLink(data.get('url'));
    } catch (error) {
      setSourceError(error.message);
      return;
    }
    if (!telegramConnected) {
      setSourceError('Connect your Telegram account in the sidebar first.');
      return;
    }
    if (!title) {
      setSourceError('Enter a name for this source.');
      return;
    }
    if (sources.length >= sourceLimit) {
      setSourceError('Your Free plan allows up to 3 sources. Premium subscriptions are coming soon.');
      return;
    }
    if (sources.some(source => source.url === url)) {
      setSourceError('This source link is already on your map.');
      return;
    }
    if (busy || !mapId) return;

    setBusy(true);
    try {
      // The database saves the source and queues the job for the Telegram worker.
      const { error } = await supabase.rpc('add_telegram_import', {
        target_map: mapId,
        source_title: title,
        source_url: url,
        history_days: Number(data.get('days')),
      });
      if (error) throw error;

      setReload(value => value + 1);
      setAdding(false);
      setSourceError('');
      notify('Telegram import queued. Select the source to see progress and messages.');
    } catch (error) {
      setSourceError(error.message);
    } finally {
      setBusy(false);
    }
  };
  const addPublicData = async provider => {
    if (busy) return;
    setBusy(true);
    try {
      const { data, error } = await supabase.rpc('add_public_data', { target_map: mapId, selected_provider: provider });
      if (error) throw error;
      setSelectedId(data); setReload(value => value + 1); setShowPublicData(false);
      notify('Public source saved. Available observations are ready; new ones arrive with the next feed check.');
    } finally { setBusy(false); }
  };
  const getPublicUpdates = async topics => {
    if (busy) return;
    setBusy(true);
    try {
      const { data, error } = await supabase.rpc('add_public_updates', { target_map: mapId, topics });
      if (error) throw error;
      setSelectedId(data); setReload(value => value + 1);
      setShowPublicUpdates(false);
      notify('Public update topics saved. Available notices are ready; new notices are checked daily.');
    } catch (error) { notify(error.message); throw error; }
    finally { setBusy(false); }
  };
  if (loading && !mapId) return <main className="gate section-wrap" role="status">Loading your maps and sources…</main>;
  if (loadError && (!mapId || mapId !== requestedMapId)) return <main className="gate section-wrap"><p role="status">{loadError}</p><button className="button" onClick={() => setReload(value => value + 1)}>Retry</button></main>;
  if (shouldShowFeatureIntro({ loading, mapCount: maps.length, requestedMapId, dismissed: introDismissed })) return <FeatureSlideshow
    onDone={() => { setIntroDismissed(true); void createMap(); }}
    onSkip={() => setIntroDismissed(true)}
  />;
  if (!requestedMapId) return <main className="section-wrap maps-overview">
    <section className="maps-welcome">
      <div className="maps-welcome-copy"><span className="eyebrow">YOUR WORKSPACE</span><h1>Your world,<br /><em>in view.</em></h1><p>Bring the sources you trust into one shared picture. Pick up where you left off, or start with somewhere new.</p><button className="button small" disabled={busy || (plan === 'Free' && maps.length >= 1)} onClick={createMap}>{busy ? 'Creating…' : 'Create map'} <Icon name="plus" size={16} /></button></div>
      <div className="maps-welcome-art"><WorkspaceArtwork /><span className="maps-art-caption"><Icon name="layers" size={16} /> Your sources. Your perspective.</span></div>
    </section>
    <div className="maps-collection-heading"><div><h2>My maps <span>{maps.length}</span></h2><p className="muted">Your places, sources, and latest updates.</p></div><span className="maps-saved-note"><Icon name="check" size={14} /> Saved to your account</span></div>
    {plan === 'Free' && maps.length >= 1 && <p className="muted">Free includes one map. <a href="#plans">Explore Premium</a> for more maps.</p>}
    <div className="maps-grid">{maps.map((item, index) => <a className="map-overview-card" key={item.id} href={`#workspace/${item.id}`}><div className="map-card-art"><WorkspaceArtwork variant={index} /><span className="map-card-icon"><Icon name="map" size={22} /></span></div><div className="map-card-body"><span className="eyebrow">PERSONAL MAP</span><h2>{item.name || 'Untitled map'}</h2><span className="map-card-open">Open map <Icon name="arrow" size={18} /></span></div></a>)}
    {(plan !== 'Free' || maps.length === 0) && <button className="map-create-card" disabled={busy} onClick={createMap}><span className="map-create-icon"><Icon name="plus" size={24} /></span><strong>{maps.length ? 'A new perspective' : 'Your first map starts here'}</strong><span>Choose your sources. Make it your own.</span><span className="map-create-link">{busy ? 'Creating…' : 'Create a map'} <Icon name="arrow" size={16} /></span></button>}
    </div>
    <div className="maps-workspace-note"><Icon name="layers" size={23} /><div><strong>A shared view starts with your sources.</strong><p>Open a map to manage sources, explore reports, and choose what to share.</p></div></div>
  </main>;
  if (loading) return <main className="gate section-wrap" role="status">Loading your map…</main>;
  if (mapId !== requestedMapId) return <main className="gate section-wrap">
    <h1>Map unavailable</h1>
    <p>The map may have been deleted or belong to another account. If someone sent you this URL, ask them for a share link.</p>
    <a className="button" href="#workspace">Back to my maps</a>
  </main>;
  const counts = locationCounts(points);
  return <main className={`workspace ${collapsed ? 'collapsed' : ''}`}>
    <aside id="workspace-sources" className="workspace-sidebar">
      <div className="sidebar-controls"><span className="eyebrow">WORKSPACE</span><button className="icon-button" aria-label={collapsed ? 'Expand sources' : 'Collapse sources'} title={collapsed ? 'Expand sources' : 'Collapse sources'} aria-expanded={!collapsed} aria-controls="workspace-sources" onClick={() => setCollapsed(!collapsed)}><Icon name={collapsed ? 'expand' : 'collapse'} /></button></div>
      <div className="sidebar-content">
      <div className="workspace-title"><label className="sr-only" htmlFor="map-name">Map name</label><input id="map-name" value={name} onChange={e => setName(e.target.value)} onBlur={saveMapName} onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); }} maxLength={70} /><span className="muted">Saved to your account</span></div>

      <TelegramConnection onConnectedChange={setTelegramConnected} />
      <div className="source-heading"><h3>Your sources</h3><span>{sources.length} / {sourceLimit === Infinity ? '∞' : sourceLimit}</span></div>
      {sources.length > 0 && <div className="source-history-all"><span>All sources</span><HistorySelect value={allHistoryValue} free={freeHistory} label="Days of updates for all sources" onChange={setAllSourceHistory} /></div>}
      <div className="source-list">{sources.map((item, index) => <div className="source-row" key={item.id}>
        <button className={`source-item ${selectedId === item.id ? 'selected' : ''}`} onClick={() => setSelectedId(item.id)}><span className="source-color-dot" style={{ background: sourceCategories[sourceCategory(item)].color }} title={sourceCategories[sourceCategory(item)].label} aria-label={sourceCategories[sourceCategory(item)].label} /><span className="source-number">{String(index + 1).padStart(2, '0')}</span><span><strong>{item.title}</strong><small>{item.status === 'imported' ? 'Imported' : item.status === 'failed' ? 'Import failed' : 'Awaiting collection'}</small></span></button>
        <HistorySelect value={historyDaysForSource(item.id, historyDays, sourceHistoryDays, freeHistory)} free={freeHistory} label={`Days of updates for ${item.title}`} onChange={days => setOneSourceHistory(item.id, days)} />
      </div>)}</div>
      {sources.length === 0 && <p className="source-empty">Get U.S. public updates or add a Telegram channel you trust.</p>}
      <button className="add-source" onClick={() => { setSourceError(''); setAdding(true); }} disabled={busy || !telegramConnected || sources.length >= sourceLimit}><Icon name="plus" size={16} /> Add a Telegram source</button>
      <small className="source-limit">{plan === 'Free' ? 'Free plan · up to 3 sources.' : 'Unlimited sources.'}</small>
      <button className="add-source government-source-button" disabled={busy} onClick={() => setShowPublicData(true)}><Icon name="plus" size={16} /> Add public data</button>
      <small className="source-limit">Earthquakes, natural events and U.S. notices</small>
      <div className="sidebar-bottom"><div><Icon name="layers" size={18} /><span>{plan}</span></div><a href="#plans">Manage plan <span>↗</span></a><button className="sharing-info" disabled={!canShare} title={canShare ? 'Share your map' : 'Sharing requires Individual or Business Premium'} onClick={() => { if (canShare) setShowSharing(true); }}>{canShare ? 'Share map' : 'Sharing · Premium only'} <Icon name="arrow" size={14} /></button><div className="privacy">Private unless you share a link</div></div>
      </div>
    </aside>
    <section className="map-workspace" aria-label="Map workspace">
      <div className="map-toolbar"><div className="map-breadcrumb"><a href="#workspace">My maps</a> <span>/</span><strong>{name || 'Untitled map'}</strong></div><button className="region-alert-trigger" onClick={() => setShowRegionAlerts(true)}>Regions &amp; alerts{regionAlerts.unread > 0 && <span>{regionAlerts.unread}</span>}</button><button className="button outline small" disabled={!canShare} title={canShare ? 'Share your map' : 'Sharing requires Individual or Business Premium'} onClick={() => { if (canShare) setShowSharing(true); }}>{canShare ? 'Share map' : 'Sharing · Premium only'}</button></div>
      <div className="workspace-content"><div className="map-canvas"><MapGraphic key={mapId} interactive points={points} focusRequest={focusRequest} watchedRegions={regionAlerts.regions} selectingRegion={drawingRegion} selectedBounds={selectedRegion?.mapId === requestedMapId ? selectedRegion.bounds : null} onRegionSelect={handleRegionSelection} onCancelSelection={cancelRegionSelection} /><div className="map-status"><span role="status">{loadError || (eventLoadError ? 'Map locations are taking longer to load. We’ll check again shortly.' : `${counts.messages} messages on map · ${counts.positions} locations`)}</span> <button onClick={() => setReload(value => value + 1)}>Refresh</button></div>
        {!counts.positions && !loadError && !eventLoadError && <div className="event-empty map-empty-summary"><Icon name="map" size={30} /><h2>{sources.length ? 'No mapped locations in this date range.' : 'Start with sources you trust.'}</h2><p>{sources.length ? 'Check Processing and Needs review in Daily updates. Select a source to check collection progress, or widen its history range.' : 'Choose public update topics, or connect Telegram in the sidebar and add a channel.'}</p>{!sources.length && <button className="button small" disabled={busy} onClick={() => setShowPublicData(true)}>Add public data <Icon name="plus" size={16} /></button>}</div>}
        {source && <div className={`place-card ${source.kind !== 'telegram' ? 'government-source-card' : ''}`}><button className="place-close" aria-label="Close source details" onClick={() => setSelectedId(null)}><Icon name="close" size={16} /></button><span className="eyebrow">SELECTED SOURCE</span><h3>{source.title}</h3><a className="source-url" href={source.url} target="_blank" rel="noreferrer">Open source ↗</a>{source.kind === 'public_updates' ? <GovernmentUpdates key={source.id} sourceId={source.id} onRefresh={topics => getPublicUpdates(topics).catch(() => {})} /> : source.kind === 'public_data' ? <PublicDataDetails key={source.id} source={source} /> : <TelegramMessages key={source.id} sourceId={source.id} />}<button className="reset-button" disabled={busy} onClick={() => removeSource(source.id)}>Remove source</button></div>}

      </div>
      <UpdatesPanel key={`${mapId}:${sources.map(source => source.id).sort().join(',')}`} sources={sources} historyFilter={historyFilter} historyWindows={historyWindows} refreshKey={reload}
        onRefresh={() => setReload(value => value + 1)} onShowLocation={point => setFocusRequest({ point })} />
      </div>
    </section>
    {showRegionAlerts && <RegionAlerts bounds={selectedRegion?.mapId === requestedMapId ? selectedRegion.bounds : null} onDraw={() => { setSelectedRegion(null); setShowRegionAlerts(false); setDrawingRegion(true); }} state={regionAlerts} onView={region => setFocusRequest({ bounds: regionBounds(region) })} onClose={closeRegionAlerts} />}
    {showSharing && canShare && <SharingDialog mapId={mapId} plan={plan} sources={sources} historyDays={historyDays} sourceHistoryDays={sourceHistoryDays} onClose={() => setShowSharing(false)} />}
    {showPublicData && <PublicDataDialog sources={sources} sourceLimit={sourceLimit} busy={busy} onAdd={addPublicData} onGovernment={() => { setShowPublicData(false); setShowPublicUpdates(true); }} onClose={() => setShowPublicData(false)} />}
    {showPublicUpdates && <PublicUpdatesDialog key={mapId} sourceId={sources.find(item => item.kind === 'public_updates')?.id} onSubmit={getPublicUpdates} onClose={() => setShowPublicUpdates(false)} busy={busy} />}
    {adding && <SourceDialog onClose={() => setAdding(false)} onSubmit={addSource} error={sourceError} busy={busy} />}
  </main>;
}
function SourceDialog({ onClose, onSubmit, error, busy }) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog className="modal source-dialog" ref={dialog} onCancel={onClose} aria-labelledby="source-title"><form onSubmit={onSubmit}><button type="button" className="place-close" aria-label="Close add source" onClick={onClose}><Icon name="close" /></button><span className="eyebrow">CHOSEN BY YOU</span><h2 id="source-title">Add a Telegram source.</h2><label>Source name<input name="title" required maxLength={80} autoFocus placeholder="Name of the Telegram channel" /></label><label>Telegram link<input name="url" type="url" required placeholder="https://t.me/channel_name" aria-describedby="source-help" /></label><label>Days of history<input name="days" type="number" min="1" max="30" step="1" defaultValue="7" required /></label><p id="source-help" className="muted">Paste a public channel link or a private-channel invite link for a channel you already belong to. Import 1–30 days of messages using your connected Telegram account. GeoMapper does not join channels. Groups are not supported. Imported text is processed for event locations when the location worker is running. Ambiguous places remain available for review.</p>{error && <p className="form-error" role="alert">{error}</p>}<button className="button" disabled={busy}>{busy ? 'Saving…' : 'Add source and import'} <Icon name="plus" size={16} /></button></form></dialog>;
}
export default App;
