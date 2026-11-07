import { useEffect, useRef, useState } from 'react';
import mapboxgl from 'mapbox-gl';
import 'mapbox-gl/dist/mapbox-gl.css';
import { DEFAULT_LOCATION_THRESHOLD, geographicBounds, locationDisplay } from './lib/locationDisplay.js';

const token = import.meta.env.VITE_MAPBOX_ACCESS_TOKEN?.trim();
const exampleReports = [
  { coordinates: [44.009, 36.191], label: 'Example report 1 · Erbil', color: 'primary' },
  { coordinates: [45.435, 35.557], label: 'Example report 2 · Sulaymaniyah', color: 'accent' },
  { coordinates: [43.0, 36.867], label: 'Example report 3 · Duhok', color: 'primary' },
  { coordinates: [40.742, 36.505], label: 'Example report 4 · Qamishli', color: 'accent' },
];

export default function MapGraphic({ interactive = false, points = exampleReports }) {
  const container = useRef(null);
  const instance = useRef(null);
  const fitted = useRef('');
  const [error, setError] = useState('');
  const [enabled, setEnabled] = useState(false);
  const [threshold, setThreshold] = useState(DEFAULT_LOCATION_THRESHOLD);
  const displays = points.map(point => ({ point, ...locationDisplay(point, threshold) }));

  useEffect(() => {
    if (!enabled || !token || !token.startsWith('pk.')) return;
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
  }, [interactive, enabled]);

  useEffect(() => {
    const map = instance.current;
    if (!map) return;
    const resolved = points.map(point => ({ point, ...locationDisplay(point, threshold) }));
    const markers = resolved.filter(item => item.mode === 'point' || item.mode === 'uncertain')
      .map(({ point, mode, description }) => {
        const element = document.createElement('button');
        element.type = 'button';
        element.className = `map-report-marker ${mode === 'uncertain' ? 'location-uncertain' : ''}`;
        element.style.backgroundColor = `var(--${point.color === 'accent' ? 'accent' : 'primary'})`;
        element.setAttribute('aria-label', description);
        return new mapboxgl.Marker({ element })
          .setLngLat(point.coordinates)
          .setPopup(new mapboxgl.Popup({ offset: 18 }).setText(description))
          .addTo(map);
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
      markers.forEach(marker => marker.remove());
      if (instance.current !== map) return;
      map.off('load', addAreas);
      map.off('click', fillId, showArea);
      if (map.getLayer(lineId)) map.removeLayer(lineId);
      if (map.getLayer(fillId)) map.removeLayer(fillId);
      if (map.getSource(sourceId)) map.removeSource(sourceId);
    };
  }, [points, interactive, enabled, threshold]);

  const message = !token ? 'Map setup required: add a public Mapbox token to VITE_MAPBOX_ACCESS_TOKEN and restart the app.'
    : !token.startsWith('pk.') ? 'Mapbox requires a public access token beginning with pk.' : error;
  return <div className="map-art mapbox-map" aria-label={interactive ? 'Interactive geographic map' : 'Geographic map with example reports'}>
    <div ref={container} className="mapbox-container" />
    {!message && !enabled && <div className="map-load-message"><button className="button small" onClick={() => setEnabled(true)}>Load map</button></div>}
    {message && <div className="map-load-message" role="status">{message}</div>}
    {interactive && <details className="location-map-key">
      <summary>Location confidence &amp; precision</summary>
      <p>● Supported site · ◌ Uncertain point · ▧ Supplied area</p>
      <label>Review threshold: {threshold}%<input type="range" min="50" max="100" step="5" value={threshold}
        onChange={event => setThreshold(Number(event.target.value))} /></label>
      <p>Evidence scores are not probabilities. Shading does not show the chance of an event occurring there.</p>
      <p>Geographic data: <a href="https://www.geonames.org/" target="_blank" rel="noreferrer">GeoNames · CC BY 4.0</a></p>
      <ul>{displays.map((item, index) => <li key={index}>
        <strong>{item.point.label}</strong><span>{item.description.split('\n').slice(1).join(' ')}</span>
        {item.point.sourceUrl?.startsWith('https://t.me/') && <a href={item.point.sourceUrl} target="_blank" rel="noreferrer">Open original report ↗</a>}
        <button type="button" disabled={!enabled || item.mode === 'unmapped'} onClick={() => {
          const bounds = geographicBounds([item.point]);
          if (bounds) instance.current?.fitBounds(bounds, { padding: 60, maxZoom: 9, duration: 0 });
        }}>Show location</button>
      </li>)}</ul>
      {!displays.length && <p>No location assessments yet.</p>}
    </details>}
  </div>;
}
