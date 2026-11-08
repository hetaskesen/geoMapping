import { useEffect, useRef, useState } from 'react';
import mapboxgl from 'mapbox-gl';
import 'mapbox-gl/dist/mapbox-gl.css';
import { DEFAULT_LOCATION_THRESHOLD, geographicBounds, groupMapReports, locationDisplay } from './lib/locationDisplay.js';

const token = import.meta.env.VITE_MAPBOX_ACCESS_TOKEN?.trim();
const exampleReports = [
  { coordinates: [44.009, 36.191], label: 'Example report 1 · Erbil', color: 'primary' },
  { coordinates: [45.435, 35.557], label: 'Example report 2 · Sulaymaniyah', color: 'accent' },
  { coordinates: [43.0, 36.867], label: 'Example report 3 · Duhok', color: 'primary' },
  { coordinates: [40.742, 36.505], label: 'Example report 4 · Qamishli', color: 'accent' },
];

function locationPopup(group) {
  const root = document.createElement('section');
  root.className = 'location-report-popup';
  const heading = document.createElement('h3');
  heading.textContent = `${group.reports.length} ${group.reports.length === 1 ? 'message' : 'messages'} at this map location`;
  root.append(heading);
  const note = document.createElement('p');
  note.className = 'location-popup-note';
  note.textContent = 'Newest sent first. Shared map positions do not imply the same incident or an exact site.';
  root.append(note);
  const list = document.createElement('div');
  list.className = 'location-popup-scroll';
  list.tabIndex = 0;
  list.setAttribute('aria-label', 'Reports at this location, newest first');
  for (const report of group.reports) {
    const article = document.createElement('article');
    const meta = document.createElement('p');
    meta.className = 'location-popup-meta';
    meta.textContent = [report.sourceTitle, Number.isFinite(Date.parse(report.reportedAt))
      ? report.assessment?.date_basis === 'publication_date'
        ? new Date(report.reportedAt).toLocaleDateString(undefined, { timeZone: 'America/New_York' })
        : new Date(report.reportedAt).toLocaleString()
      : 'Date unavailable'].filter(Boolean).join(' · ');
    const title = document.createElement('strong');
    const publicNotice = report.mediaType === 'public_update' || report.assessment?.date_basis === 'publication_date';
    title.textContent = publicNotice ? (report.noticeTitle || report.text?.split(/\n/)[0] || report.labels[0]) : report.labels.join('\n');
    article.append(meta, title);
    if (report.assessment?.time_status === 'planned') {
      const planned = document.createElement('p');
      planned.className = 'location-popup-note';
      planned.textContent = 'Planned or proposed activity; approval or completion is not established.';
      article.append(planned);
    }
    if (report.text && !publicNotice) {
      const text = document.createElement('p');
      text.className = 'location-popup-text';
      text.textContent = report.text;
      article.append(text);
    }
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = 'Location details';
    const description = document.createElement('p');
    description.textContent = report.descriptions.join('\n\n');
    details.append(summary, description);
    article.append(details);
    if (report.sourceUrl?.startsWith('https://')) {
      const link = document.createElement('a');
      link.href = report.sourceUrl;
      link.target = '_blank';
      link.rel = 'noreferrer';
      link.textContent = 'Original source ↗';
      article.append(link);
    }
    list.append(article);
  }
  root.append(list);
  return root;
}

export default function MapGraphic({ interactive = false, points = exampleReports, focusRequest = null }) {
  const container = useRef(null);
  const instance = useRef(null);
  const fitted = useRef('');
  const openedReport = useRef(null);
  const [error, setError] = useState('');
  const [enabled, setEnabled] = useState(false);
  const mapEnabled = enabled || Boolean(focusRequest);
  const [threshold, setThreshold] = useState(DEFAULT_LOCATION_THRESHOLD);
  const displays = points.map(point => ({ point, ...locationDisplay(point, threshold) }));

  useEffect(() => {
    if (!mapEnabled || !token || !token.startsWith('pk.')) return;
    let map;
    let observer;
    let disposed = false;
    try {
      map = new mapboxgl.Map({
        container: container.current,
        accessToken: token,
        style: 'mapbox://styles/mapbox/light-v11',
        center: [43.3, 36.2],
        zoom: 5.5,
        interactive,
        attributionControl: true,
      });
      instance.current = map;
      fitted.current = '';
      map.on('error', () => setError('Mapbox could not load the map. Check your access token, allowed URLs, and network connection.'));
      map.on('load', () => setError(''));
      if (interactive) {
        map.addControl(new mapboxgl.NavigationControl(), 'bottom-right');
        map.addControl(new mapboxgl.ScaleControl(), 'bottom-left');
      }
      observer = new ResizeObserver(() => map.resize());
      observer.observe(container.current);
    } catch {
      queueMicrotask(() => {
        if (!disposed) setError('The map could not start. Check that your browser supports WebGL and reload.');
      });
    }
    return () => {
      disposed = true;
      observer?.disconnect();
      map?.remove();
      instance.current = null;
    };
  }, [interactive, mapEnabled]);

  useEffect(() => {
    const map = instance.current;
    if (!map) return;
    const resolved = points.map(point => ({ point, ...locationDisplay(point, threshold) }));
    const markers = groupMapReports(points, threshold)
      .map(group => {
        const element = document.createElement('button');
        element.type = 'button';
        const point = group.reports[0];
        element.className = `map-report-marker ${group.uncertain ? 'location-uncertain' : ''} ${group.reports.length > 1 ? 'location-count-marker' : ''}`;
        element.style.backgroundColor = `var(--${point.color === 'accent' ? 'accent' : 'primary'})`;
        element.textContent = String(group.reports.length);
        element.setAttribute('aria-label', `${group.reports.length} messages at this map location. Open reports, newest first.`);
        const marker = new mapboxgl.Marker({ element })
          .setLngLat(group.coordinates)
          .setPopup(new mapboxgl.Popup({ offset: 18, maxWidth: '360px' }).setDOMContent(locationPopup(group)))
          .addTo(map);
        if (openedReport.current?.key === group.key) {
          marker.togglePopup();
          marker.getPopup().getElement().querySelector('.location-popup-scroll').scrollTop = openedReport.current.scrollTop;
        }
        return { key: group.key, marker };
      });
    const areas = resolved.filter(item => item.mode === 'area');
    let disposed = false;
    const sourceId = 'report-location-areas';
    const fillId = 'report-location-fill';
    const lineId = 'report-location-outline';
    let areaPopup;
    const showArea = event => {
      const feature = event.features?.[0];
      if (feature) {
        areaPopup?.remove();
        areaPopup = new mapboxgl.Popup().setLngLat(event.lngLat)
          .setText(feature.properties.description).addTo(map);
      }
    };
    const addAreas = () => {
      if (disposed) return;
      const bounds = geographicBounds(points);
      const key = JSON.stringify(bounds);
      if (interactive && bounds && fitted.current !== key) {
        map.fitBounds(bounds, { padding: 60, maxZoom: 9, duration: 0 });
        fitted.current = key;
      }
      if (!areas.length) return;
      map.addSource(sourceId, { type: 'geojson', data: { type: 'FeatureCollection',
        features: areas.map(item => ({ type: 'Feature', properties: { description: item.description }, geometry: item.area })) } });
      map.addLayer({ id: fillId, type: 'fill', source: sourceId,
        paint: { 'fill-color': '#9b6400', 'fill-opacity': 0.18 } });
      map.addLayer({ id: lineId, type: 'line', source: sourceId,
        paint: { 'line-color': '#9b6400', 'line-width': 2, 'line-dasharray': [3, 2] } });
      map.on('click', fillId, showArea);
    };
    if (map.isStyleLoaded()) addAreas();
    else map.once('load', addAreas);
    return () => {
      disposed = true;
      areaPopup?.remove();
      const opened = markers.find(({ marker }) => marker.getPopup().isOpen());
      openedReport.current = opened ? { key: opened.key,
        scrollTop: opened.marker.getPopup().getElement().querySelector('.location-popup-scroll').scrollTop } : null;
      markers.forEach(({ marker }) => marker.remove());
      if (instance.current !== map) return;
      map.off('load', addAreas);
      map.off('click', fillId, showArea);
      if (map.getLayer(lineId)) map.removeLayer(lineId);
      if (map.getLayer(fillId)) map.removeLayer(fillId);
      if (map.getSource(sourceId)) map.removeSource(sourceId);
    };
  }, [points, interactive, mapEnabled, threshold]);

  useEffect(() => {
    const map = instance.current;
    if (!map || !focusRequest) return;
    const show = () => {
      const bounds = geographicBounds([focusRequest.point]);
      if (bounds) map.fitBounds(bounds, { padding: 70, maxZoom: 9, duration: 300 });
    };
    if (map.isStyleLoaded()) show();
    else map.once('load', show);
    return () => { map.off('load', show); };
  }, [focusRequest, mapEnabled]);

  const message = !token ? 'Map setup required: add a public Mapbox token to VITE_MAPBOX_ACCESS_TOKEN and restart the app.'
    : !token.startsWith('pk.') ? 'Mapbox requires a public access token beginning with pk.' : error;
  return <div className="map-art mapbox-map" aria-label={interactive ? 'Interactive geographic map' : 'Geographic map with example reports'}>
    <div ref={container} className="mapbox-container" />
    {!message && !mapEnabled && <div className="map-load-message"><button className="button small" onClick={() => setEnabled(true)}>Load map</button></div>}
    {message && <div className="map-load-message" role="status">{message}</div>}
    {interactive && <details className="location-map-key">
      <summary>Location confidence &amp; precision</summary>
      <p>● Supported site · ◌ Uncertain point · ▧ Supplied area</p>
      <p>Marker numbers count distinct messages at the same stored map position. Open a marker to browse reports by sent date.</p>
      <label>Review threshold: {threshold}%<input type="range" min="50" max="100" step="5" value={threshold}
        onChange={event => setThreshold(Number(event.target.value))} /></label>
      <p>Evidence scores are not probabilities. Shading does not show the chance of an event occurring there.</p>
      <p>Geographic data: <a href="https://www.geonames.org/" target="_blank" rel="noreferrer">GeoNames · CC BY 4.0</a></p>
      <ul>{displays.map((item, index) => <li key={index}>
        <strong>{item.point.label}</strong><span>{item.description.split('\n').slice(1).join(' ')}</span>
        {item.point.sourceUrl?.startsWith('https://t.me/') && <a href={item.point.sourceUrl} target="_blank" rel="noreferrer">Open original report ↗</a>}
        <button type="button" disabled={!mapEnabled || item.mode === 'unmapped'} onClick={() => {
          const bounds = geographicBounds([item.point]);
          if (bounds) instance.current?.fitBounds(bounds, { padding: 60, maxZoom: 9, duration: 0 });
        }}>Show location</button>
      </li>)}</ul>
      {!displays.length && <p>No location assessments yet.</p>}
    </details>}
  </div>;
}
