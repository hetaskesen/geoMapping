import { useEffect, useRef, useState } from 'react';
import mapboxgl from 'mapbox-gl';
import 'mapbox-gl/dist/mapbox-gl.css';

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
  const [error, setError] = useState('');
  const [enabled, setEnabled] = useState(false);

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
    const markers = points.filter(point => Array.isArray(point.coordinates)
      && point.coordinates.length === 2 && point.coordinates.every(Number.isFinite)
      && Math.abs(point.coordinates[0]) <= 180 && Math.abs(point.coordinates[1]) <= 90)
      .map(point => {
        const element = document.createElement('button');
        element.type = 'button';
        element.className = 'map-report-marker';
        element.style.backgroundColor = `var(--${point.color === 'accent' ? 'accent' : 'primary'})`;
        element.setAttribute('aria-label', point.label);
        return new mapboxgl.Marker({ element })
          .setLngLat(point.coordinates)
          .setPopup(new mapboxgl.Popup({ offset: 18 }).setText(point.label))
          .addTo(map);
      });
    return () => markers.forEach(marker => marker.remove());
  }, [points, interactive, enabled]);

  const message = !token ? 'Map setup required: add a public Mapbox token to VITE_MAPBOX_ACCESS_TOKEN and restart the app.'
    : !token.startsWith('pk.') ? 'Mapbox requires a public access token beginning with pk.' : error;
  return <div className="map-art mapbox-map" aria-label={interactive ? 'Interactive geographic map' : 'Geographic map with example reports'}>
    <div ref={container} className="mapbox-container" />
    {!message && !enabled && <div className="map-load-message"><button className="button small" onClick={() => setEnabled(true)}>Load map</button></div>}
    {message && <div className="map-load-message" role="status">{message}</div>}
  </div>;
}
