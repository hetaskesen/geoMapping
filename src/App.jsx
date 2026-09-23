import { useEffect, useRef, useState } from 'react';
import './App.css';
import { normalizeTelegramLink } from './telegram.js';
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
const links = [['home', 'Overview'], ['why-us', 'Why TextMapper'], ['pricing', 'Services & pricing']];
function Icon({
  name,
  size = 20
}) {
  const paths = {
    arrow: 'M5 12h14m-6-6 6 6-6 6',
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
const illustrativeReports = [{
    x: 340,
    y: 185,
    label: 'Example report 1',
    color: 'primary'
  }, {
    x: 510,
    y: 292,
    label: 'Example report 2',
    color: 'accent'
  }, {
    x: 248,
    y: 332,
    label: 'Example report 3',
    color: 'primary'
  }, {
    x: 565,
    y: 146,
    label: 'Example report 4',
    color: 'accent'
  }];

function MapGraphic({
  interactive = false,
  zoom = 1,
  active = 'all',
  onSelect,
  selected,
  points = illustrativeReports
}) {
  return <svg className="map-art" viewBox="0 0 800 500" role="img" aria-label={points.length ? "Illustrative map with example reports; not live events" : "Map workspace with no mapped events yet"}>
    <defs><pattern id={interactive ? 'grid-work' : 'grid-home'} width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="var(--border)" strokeWidth=".6" /></pattern></defs>
    <rect width="800" height="500" fill="var(--background)" /><rect width="800" height="500" fill={`url(#${interactive ? 'grid-work' : 'grid-home'})`} />
    <g transform={`translate(${400 - 400 * zoom} ${250 - 250 * zoom}) scale(${zoom})`}>
      <path d="M460-30C370 60 470 130 409 199S346 292 393 347 405 430 338 530" fill="none" stroke="var(--accent)" strokeOpacity=".22" strokeWidth="76" />
      <g fill="var(--primary)" opacity=".055"><path d="m50 80 195-40 45 86-48 84-162-22Z" /><path d="m506 62 211 30 14 116-178 20-57-95Z" /><path d="m85 288 168-48 85 108-47 96-230-15Z" /><path d="m496 359 198-96 60 165-145 40Z" /></g>
      <g stroke="var(--surface)" strokeWidth="12" fill="none"><path d="M-20 230 850 115M100-20 320 530M535-20 570 180 800 385M-10 415 825 259M-20 58 820 460" /></g>
      <g stroke="var(--border)" strokeWidth="1.5" fill="none"><path d="M-20 230 850 115M100-20 320 530M535-20 570 180 800 385M-10 415 825 259M-20 58 820 460" /></g>
      <g fill="var(--muted)" fontSize="10" letterSpacing="2"><text x="115" y="130">NORTH QUARTER</text><text x="550" y="390">EAST VILLAGE</text><text x="100" y="390">OLD TOWN</text><text transform="translate(412 295) rotate(-61)" fontSize="9">THE RIVER</text></g>
      
      {points.filter(p => active === 'all' || p.color === active).map(p => <g key={p.label} role={interactive ? 'button' : undefined} tabIndex={interactive ? 0 : undefined} aria-label={interactive ? `View ${p.label}` : undefined} onClick={() => onSelect?.(p.label)} onKeyDown={e => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onSelect?.(p.label);
        }
      }} className={interactive ? 'map-point' : ''}><circle cx={p.x} cy={p.y} r={selected === p.label ? 28 : 23} fill={`var(--${p.color})`} opacity=".12" /><circle cx={p.x} cy={p.y} r="10" fill={`var(--${p.color})`} stroke="var(--surface)" strokeWidth="3" /></g>)}
    </g>
  </svg>;
}
function App() {
  const [page, setPage] = useState(location.hash.slice(1) || 'home');
  const [theme, setTheme] = useState(() => ({
    ...palettes.Harbor,
    ...readSaved('textmapper-colors', {})
  }));
  const [user, setUser] = useState(() => readSaved('textmapper-user', null));
  const [notice, setNotice] = useState('');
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
  const login = name => {
    const next = {
      name
    };
    setUser(next);
    localStorage.setItem('textmapper-user', JSON.stringify(next));
    go('workspace');
  };
  const logout = () => {
    setUser(null);
    localStorage.removeItem('textmapper-user');
    go('home');
  };
  const workspace = page === 'workspace';
  return <div className={`app ${workspace ? 'workspace-app' : ''}`} style={Object.fromEntries(Object.entries(theme).map(([key, value]) => [`--${key}`, value]))}>
    <header className="site-header"><a className="brand" href="#home"><span className="brand-icon"><Icon name="layers" size={25} /></span>TextMapper<span className="brand-dot">.</span></a>
      <nav aria-label="Main navigation">{links.map(([id, label]) => <a key={id} className={page === id ? 'active' : ''} href={`#${id}`}>{label}</a>)}<a className={page === 'colors' ? 'active' : ''} href="#colors"><Icon name="palette" size={16} />Colors</a></nav>
      <div className="header-actions">{user ? <><a className="text-link" href="#workspace">My workspace</a><details className="account"><summary>{user.name.split(' ')[0]} <Icon name="chevron" size={14} /></summary><div className="dropdown"><a href="#settings">Settings</a><button onClick={logout}>Log out</button></div></details></> : <><a className="text-link" href="#login">Log in</a><a className="button small" href="#signup">Get started <Icon name="arrow" size={15} /></a></>}</div>
    </header>
    {page === 'home' && <main><section className="hero section-wrap"><div className="hero-copy"><div className="eyebrow"><span /> YOUR SOURCES. YOUR MAP.</div><h1>Your sources.<br />Events in <em>view.</em></h1><p className="lead">Choose the Telegram sources you trust. TextMapper is being built to turn their reports into an automatically updating map of events, ready to share with your community.</p><div className="button-row"><a className="button" href={user ? '#workspace' : '#signup'}>Try the workspace <Icon name="arrow" size={18} /></a><a className="secondary-link" href="#why-us">Discover TextMapper <span>↗</span></a></div><div className="hero-note"><span className="tiny-check">✓</span> You choose what to trust. TextMapper does not verify reports.</div></div><div className="hero-visual"><div className="map-topline"><span><span className="live-dot" /> From source reports to mapped events</span><Icon name="layers" size={17} /></div><MapGraphic /><div className="map-story"><span className="story-icon"><Icon name="pin" /></span><div><span className="micro-label">A SHARED VIEW OF EVENTS</span><strong>Your chosen sources, on one map.</strong></div><span className="story-count">04 <small>reports</small></span></div><div className="map-coordinate">EXAMPLE ONLY <span>ILLUSTRATIVE MAP</span></div></div></section>
      <section className="principles section-wrap"><span className="eyebrow">FROM REPORTS TO EVENTS</span><div><Icon name="layers" /><h3>Choose your sources</h3><p>Start with links to the Telegram channels and groups you already follow.</p></div><div><Icon name="pin" /><h3>Follow new reports</h3><p>The planned service will locate reported events and update your map automatically.</p></div><div><Icon name="map" /><h3>Share one map</h3><p>Premium users will be able to share a snapshot. Viewers can sign up for free to follow later updates.</p></div></section>
      <section className="contact-section section-wrap" id="contact"><div><span className="eyebrow">LET’S CONNECT</span><h2>Following a region?<br />Tell us what you need.</h2><p>Help shape a map for the places and issues your community follows.</p></div><ContactForm onSent={() => setNotice('Your message has been saved locally. Email delivery is not connected yet.')} /></section>
    </main>}
    {page === 'why-us' && <main className="section-wrap page-content"><div className="page-heading"><div className="eyebrow">CHOSEN BY YOU. MAPPED FOR YOUR COMMUNITY.</div><h1>The sources you trust.<br />One shared <em>view.</em></h1><p className="lead">For communities and diaspora groups following conflicts, disasters, and local issues that receive little wider coverage. The goal is less time reading separate feeds and locating each report by hand.</p></div><Comparison /><div className="center-cta"><h2>Keep your community in the picture.</h2><a className="button" href="#signup">Set up your sources <Icon name="arrow" size={18} /></a></div></main>}
    {page === 'pricing' && <Pricing />}
    {['signup', 'login'].includes(page) && <Auth key={page} signup={page === 'signup'} onLogin={login} />}
    {page === 'workspace' && (user ? <Workspace notify={setNotice} /> : <div className="gate section-wrap"><Icon name="map" size={42} /><h1>Your sources start here.</h1><p>Enter the demo workspace to explore your first map.</p><a className="button" href="#login">Log in to continue <Icon name="arrow" size={18} /></a></div>)}
    {page === 'colors' && <Colors theme={theme} setTheme={setTheme} notify={setNotice} />}
    {page === 'settings' && <main className="section-wrap page-content"><div className="page-heading"><span className="eyebrow">MAKE YOURSELF AT HOME</span><h1>Your <em>settings.</em></h1></div><form className="settings-card" onSubmit={e => {
        e.preventDefault();
        const name = new FormData(e.currentTarget).get('name').trim();
        if (name) {
          setUser({
            name
          });
          localStorage.setItem('textmapper-user', JSON.stringify({
            name
          }));
          setNotice('Profile updated.');
        }
      }}><label>Display name<input name="name" defaultValue={user?.name || ''} required maxLength={60} /></label><button className="button">Save profile</button><a className="secondary-link" href="#colors">Customize your colors →</a><p className="muted">Demo preferences are stored in this browser.</p></form></main>}
    {!['home', 'why-us', 'pricing', 'signup', 'login', 'workspace', 'colors', 'settings'].includes(page) && <main className="gate"><h1>Page not found.</h1><a href="#home" className="button">Back to overview</a></main>}
    {!workspace && <footer className="section-wrap"><a className="brand" href="#home"><Icon name="layers" size={20} />TextMapper.</a><span>Your trusted sources. A shared view of events.</span><a href="#colors">Made to be yours <Icon name="palette" size={15} /></a></footer>}
    {notice && <div className="toast" role="status">{notice}<button aria-label="Dismiss notification" onClick={() => setNotice('')}><Icon name="close" size={16} /></button></div>}
  </div>;
}
function Pricing() {
  const plans = [
    {
      name: 'Free', audience: 'For getting started', price: 'Free',
      description: 'Follow your sources and keep up with shared maps.',
      features: ['One personal map', 'Up to 3 Telegram sources', 'Access to later shared-map updates with a free account'],
    },
    {
      name: 'Individual Premium', audience: 'For one person', price: 'Coming soon',
      description: 'Follow more sources with a premium account for a single user.',
      features: ['Unlimited Telegram sources', 'Unlimited maps for one user', 'Create share links for your maps', 'Access to later shared-map updates'],
    },
    {
      name: 'Business Premium', audience: 'For teams', price: 'Base fee + per user',
      description: 'Work together with your team across different maps.',
      features: ['Team collaboration across different maps', 'Create share links for your maps', 'Base fee plus a charge per user'],
    },
  ];
  return <main className="section-wrap page-content">
    <div className="page-heading"><span className="eyebrow">ON YOUR OWN, OR TOGETHER</span><h1>A plan for your<br /><em>perspective.</em></h1><p className="lead">Start with Telegram. Choose a personal workspace or a plan for working together.</p><p className="muted">Plan preview · premium subscriptions and billing are not connected. Premium pricing is coming soon.</p></div>
    <div className="pricing-grid plans-grid">{plans.map((plan, index) => <article key={plan.name} className={`price-card ${index === 1 ? 'featured' : ''}`}>
      <span className="eyebrow">{plan.audience}</span><h2>{plan.name}</h2><div className="plan-price">{plan.price}</div><p>{plan.description}</p>
      <ul>{plan.features.map(feature => <li key={feature}><Icon name="check" size={17} />{feature}</li>)}</ul>
      {index === 0 ? <a className="button" href="#signup">Try a free account <Icon name="arrow" size={17} /></a> : <><button className="button outline" disabled>Premium coming soon</button><small className="plan-footnote">{index === 2 ? 'Pricing coming soon · base fee + per user.' : 'Pricing coming soon.'}</small></>}
    </article>)}</div>
    <section className="sharing-explainer"><span className="eyebrow">SHARED MAPS</span><h2>Share with Premium.<br />Follow updates for free.</h2><div className="sharing-columns"><div><h3>Premium map owners</h3><p>Individual and Business Premium users will be able to create share links. Each link captures the latest map update at the moment it is created.</p></div><div><h3>Visitors and free accounts</h3><p>Visitors see that snapshot without an account. Signing up for a free account unlocks subsequent updates as new reports are collected. Viewing later updates does not require Premium for now.</p></div></div><p className="muted">Sharing and automated collection are planned. This preview does not publish maps or collect live reports.</p></section>
  </main>;
}
function SharingDialog({ onClose }) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog className="modal source-dialog sharing-dialog" ref={dialog} onCancel={onClose} aria-labelledby="sharing-title">
    <button className="place-close" aria-label="Close sharing details" onClick={onClose}><Icon name="close" /></button>
    <span className="eyebrow">PREMIUM SHARING</span><h2 id="sharing-title">Share a view.<br />Keep following together.</h2><div className="sharing-step"><span className="badge">PREMIUM OWNER</span><h3>Create a share link</h3><p>Sharing is included in Individual and Business Premium. Your current Free plan can follow shared maps but cannot create share links.</p></div>
    <div className="sharing-step"><span className="badge">VISITOR</span><h3>View the public snapshot</h3><p>Visitors see the map through the latest update available when the share link was created.</p></div>
    <div className="sharing-step"><span className="badge">FREE ACCOUNT</span><h3>See subsequent updates</h3><p>Signing up unlocks later updates from automated report collection. No premium subscription is required for now.</p></div>
    <p className="muted">Premium plans are coming soon. Map sharing and automated updates are not connected yet.</p><a className="button small" href="#pricing" onClick={onClose}>Compare premium plans <Icon name="arrow" size={16} /></a>
  </dialog>;
}
function ContactForm({
  onSent
}) {
  return <form className="contact-form" onSubmit={e => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget));
    localStorage.setItem('textmapper-contact-draft', JSON.stringify(data));
    onSent();
  }}><div className="form-row"><label>Your name<input name="name" placeholder="Alex Taylor" required /></label><label>Email address<input type="email" name="email" placeholder="alex@example.com" required /></label></div><label>What region or issue are you following?<textarea name="message" placeholder="Tell us about your community and the sources you follow…" rows={3} required /></label><div className="form-bottom"><small>Preview form · saves a draft on this device.</small><button className="button small">Save message <Icon name="arrow" size={16} /></button></div></form>;
}
function Comparison() {
  const rows = [
    ['Choose information sources', 'Follow separate Telegram channels and groups', 'One map built from your chosen source links'],
    ['Locate reported events', 'Look up each place by hand', 'Automatically locate events described in reports'],
    ['Keep up with new reports', 'Revisit each source individually', 'Periodically check sources and update the map'],
    ['Share the geographic picture', 'Compile posts, links, and summaries', 'Premium users share a snapshot; viewers sign up free for later updates']
  ];
  return <div className="comparison">
    <table><thead><tr><th>Your workflow</th><th>Following sources manually</th><th className="highlight"><Icon name="layers" /> Planned TextMapper experience</th></tr></thead>
      <tbody>{rows.map(([feature, manual, planned]) => <tr key={feature}><th scope="row">{feature}</th><td>{manual}</td><td className="highlight">{planned}</td></tr>)}</tbody>
    </table>
    <p className="table-note">These are planned capabilities. This UI currently saves source links locally; automatic collection, event mapping, and sharing are not connected.</p>
    <div className="trust-note"><h3>You decide which sources to trust.</h3><p>TextMapper is designed to map reports from your chosen sources. It does not independently verify the reports or establish that an event occurred.</p></div>
  </div>;
}
function Auth({
  signup,
  onLogin
}) {
  return <main className="auth-layout section-wrap"><div className="auth-intro"><div className="eyebrow">A MAP OF WHAT MATTERS TO YOUR COMMUNITY</div><h1>Your sources.<br />Your <em>perspective.</em></h1><p className="lead">Bring the Telegram reports you follow into one geographic view. A free account will also let you follow updates beyond a shared map’s public snapshot.</p><div className="auth-map"><MapGraphic /></div></div><form className="auth-card" onSubmit={e => {
      e.preventDefault();
      const data = new FormData(e.currentTarget);
      onLogin(signup ? data.get('name').trim() || 'Explorer' : data.get('email').split('@')[0]);
    }}><span className="eyebrow">TEXTMAPPER</span><h2>{signup ? 'Start exploring.' : 'Welcome back.'}</h2><p>{signup ? 'Set up your local demo workspace.' : 'Step back into your local demo workspace.'}</p>{signup && <label>Your name<input name="name" autoComplete="name" placeholder="Alex Taylor" required maxLength={60} /></label>}<label>Email address<input name="email" type="email" autoComplete="email" placeholder="you@example.com" required /></label><button className="button">{signup ? 'Create demo workspace' : 'Enter demo workspace'}<Icon name="arrow" size={18} /></button><small className="demo-note">Prototype only. No account is created and no email is sent. Your maps stay in this browser.</small><div className="auth-switch">{signup ? 'Already exploring?' : 'New around here?'} <a href={signup ? '#login' : '#signup'}>{signup ? 'Log in' : 'Get started'}</a></div></form></main>;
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
    a.download = 'textmapper-colors.css';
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
function Workspace({ notify }) {
  const [name, setName] = useState(() => readSaved('textmapper-map-name', 'My event map'));
  // Preserve earlier text-source drafts; source links use a separate storage key.
  const [sources, setSources] = useState(() => readSaved('textmapper-source-links', []));
  const [selectedId, setSelectedId] = useState(null);
  const [zoom, setZoom] = useState(1);
  const [adding, setAdding] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  const [showSharing, setShowSharing] = useState(false);
  const [sourceError, setSourceError] = useState('');
  const source = sources.find(item => item.id === selectedId);
  useEffect(() => {
    localStorage.setItem('textmapper-source-links', JSON.stringify(sources));
  }, [sources]);
  useEffect(() => {
    localStorage.setItem('textmapper-map-name', JSON.stringify(name));
  }, [name]);
  const addSource = event => {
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
    if (!title) { setSourceError('Enter a name for this source.'); return; }
    if (sources.length >= 3) { setSourceError('This preview currently allows up to 3 sources.'); return; }
    if (sources.some(item => item.url === url)) { setSourceError('This source link is already on your map.'); return; }
    const next = { id: crypto.randomUUID(), title, url };
    setSources([...sources, next]);
    setSelectedId(next.id);
    setAdding(false);
    setSourceError('');
    notify('Telegram link saved on this device. Report collection is not connected yet.');
  };
  return <main className={`workspace ${collapsed ? 'collapsed' : ''}`}>
    <aside className="workspace-sidebar">
      <div className="workspace-title"><span className="eyebrow">YOUR WORKSPACE</span><label className="sr-only" htmlFor="map-name">Map name</label><input id="map-name" value={name} onChange={e => setName(e.target.value)} maxLength={70} /><span className="muted">Source links saved on this device</span></div>
      <div className="source-heading"><h3>Your sources</h3><span>{sources.length} / 3</span></div>
      <div className="source-list">{sources.map((item, index) => <button key={item.id} className={`source-item ${selectedId === item.id ? 'selected' : ''}`} onClick={() => setSelectedId(item.id)}><span className="source-number">{String(index + 1).padStart(2, '0')}</span><span><strong>{item.title}</strong><small>Not connected</small></span></button>)}</div>
      {sources.length === 0 && <p className="source-empty">Add links to the Telegram channels or groups you have chosen to trust.</p>}
      <button className="add-source" onClick={() => { setSourceError(''); setAdding(true); }} disabled={sources.length >= 3}><Icon name="plus" size={16} /> Add a Telegram source</button>
      <small className="source-limit">Free plan · up to 3 Telegram sources.</small>
      <div className="sidebar-bottom"><div><Icon name="layers" size={18} /><span>Free account preview</span></div><p className="muted">Automatic updates are not connected.</p><a href="#pricing">Compare premium plans <span>↗</span></a><button className="sharing-info" onClick={() => setShowSharing(true)}>Sharing · Premium <Icon name="arrow" size={14} /></button><div className="privacy">Local preview · no shared link yet</div></div>
    </aside>
    <section className="map-workspace" aria-label="Map workspace">
      <div className="map-toolbar"><button className="icon-button" aria-label={collapsed ? 'Expand sources' : 'Collapse sources'} onClick={() => setCollapsed(!collapsed)}><Icon name="layers" /></button><div className="map-breadcrumb">My maps <span>/</span><strong>{name || 'Untitled map'}</strong></div><button className="tutorial-button" onClick={() => setShowHelp(!showHelp)}>ⓘ Tutorial</button><button className="button outline small" onClick={() => setShowSharing(true)}>Sharing · Premium</button></div>
      <div className="map-canvas"><MapGraphic zoom={zoom} points={[]} /><div className="map-status">Updates not connected <span>·</span> 0 events</div>
        <div className="event-empty"><Icon name="map" size={30} /><h2>{sources.length ? 'Your sources are saved.' : 'Start with sources you trust.'}</h2><p>{sources.length ? 'When collection and event mapping are connected, new reports from your sources will appear here. No reports have been fetched.' : 'Add a Telegram source to set up your map. This preview does not collect reports or locate events yet.'}</p>{!sources.length && <button className="button small" onClick={() => { setSourceError(''); setAdding(true); }}>Add your first Telegram source <Icon name="plus" size={16} /></button>}</div>
        {source && <div className="place-card"><button className="place-close" aria-label="Close source details" onClick={() => setSelectedId(null)}><Icon name="close" size={16} /></button><span className="eyebrow">SELECTED SOURCE</span><h3>{source.title}</h3><a className="source-url" href={source.url} target="_blank" rel="noreferrer">Open source ↗</a><p>Not connected · no reports collected.</p><button className="reset-button" onClick={() => { setSources(sources.filter(item => item.id !== source.id)); setSelectedId(null); notify('Source link removed from this workspace.'); }}>Remove source</button></div>}
        <div className="zoom-controls"><button aria-label="Zoom in" disabled={zoom >= 2} onClick={() => setZoom(Math.min(2, zoom + .25))}>+</button><button aria-label="Reset zoom" onClick={() => setZoom(1)}>{Math.round(zoom * 100)}%</button><button aria-label="Zoom out" disabled={zoom <= .75} onClick={() => setZoom(Math.max(.75, zoom - .25))}>−</button></div><span className="map-scale">Illustrative basemap</span>
      </div>
    </section>
    {showHelp && <div className="help-panel"><button className="place-close" aria-label="Close tutorial" onClick={() => setShowHelp(false)}><Icon name="close" /></button><span className="eyebrow">FROM SOURCES TO EVENTS</span><h2>Choose your sources.</h2><ol><li>Name the map for the region or issue you follow.</li><li>Add links to Telegram channels or groups you have decided to trust.</li><li>The planned service will check for new reports, locate the events, and update your map.</li><li>Premium users will be able to create share links. Visitors see the latest update at link creation; signing up for free unlocks later updates.</li></ol><p className="muted">This preview saves links locally. Collection, event mapping, and sharing are not connected. Reports will not be independently verified.</p><button className="button small" onClick={() => setShowHelp(false)}>Got it <Icon name="arrow" size={16} /></button></div>}
    {showSharing && <SharingDialog onClose={() => setShowSharing(false)} />}
    {adding && <SourceDialog onClose={() => setAdding(false)} onSubmit={addSource} error={sourceError} />}
  </main>;
}
function SourceDialog({ onClose, onSubmit, error }) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);
  return <dialog className="modal source-dialog" ref={dialog} onCancel={onClose} aria-labelledby="source-title"><form onSubmit={onSubmit}><button type="button" className="place-close" aria-label="Close add source" onClick={onClose}><Icon name="close" /></button><span className="eyebrow">CHOSEN BY YOU</span><h2 id="source-title">Add a Telegram source.</h2><label>Source name<input name="title" required maxLength={80} autoFocus placeholder="Name of the Telegram channel or group" /></label><label>Telegram link<input name="url" type="url" required placeholder="https://t.me/channel_name" aria-describedby="source-help" /></label><p id="source-help" className="muted">Telegram only for this initial version. Paste a channel, group, or invite link. Saving a private-group link does not grant access; links are saved locally and no content is fetched in this preview.</p>{error && <p className="form-error" role="alert">{error}</p>}<button className="button">Save Telegram source <Icon name="plus" size={16} /></button></form></dialog>;
}
export default App;
