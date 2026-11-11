import { clusterMapLocations } from './lib/markerClusters.js';
import { isMarkerOnVisibleSurface } from './lib/markerVisibility.js';
import { reportMarkerAppearance, sourceCategories } from './lib/sourceAppearance.js';
import { useEffect, useRef, useState } from 'react';
import mapboxgl from 'mapbox-gl';
import 'mapbox-gl/dist/mapbox-gl.css';
import { normalizeMapBounds, regionsGeoJSON } from './lib/regions.js';
import { reportPresentation } from './lib/reportPresentation.js';
import LocationCorrection from './LocationCorrection.jsx';
import kurdistanOutline from './data/kurdistan-outline.json';
import { DEFAULT_LOCATION_THRESHOLD, geographicBounds, groupMapReports, locationDisplay } from './lib/locationDisplay.js';

const NO_REGIONS = [];
const token = import.meta.env.VITE_MAPBOX_ACCESS_TOKEN?.trim();
const exampleReports = [
  { coordinates: [44.009, 36.191], label: 'Example report 1 · Erbil', color: 'primary' },
  { coordinates: [45.435, 35.557], label: 'Example report 2 · Sulaymaniyah', color: 'accent' },
  { coordinates: [43.0, 36.867], label: 'Example report 3 · Duhok', color: 'primary' },
  { coordinates: [40.742, 36.505], label: 'Example report 4 · Qamishli', color: 'accent' },
];

function locationPopup(group, onCorrection) {
  const root = document.createElement('section');
  root.className = 'location-report-popup';
  const heading = document.createElement('h3');
  const observationsOnly = group.reports.every(report => report.assessment?.date_basis === 'observation_date');
  heading.textContent = `${group.reports.length} ${observationsOnly ? (group.reports.length === 1 ? 'observation' : 'observations') : (group.reports.length === 1 ? 'report' : 'reports')} at this map location`;
  root.append(heading);
  const note = document.createElement('p');
  note.className = 'location-popup-note';
  note.textContent = observationsOnly ? 'Latest locations reported by the publishers. These are observations, not live tracking.' : 'Newest first. Reports at the same position may describe different events.';
  root.append(note);
  const list = document.createElement('div');
  list.className = 'location-popup-scroll';
  list.tabIndex = 0;
  list.setAttribute('aria-label', 'Reports at this location, newest first');
  for (const report of group.reports) {
    const article = document.createElement('article');
    const meta = document.createElement('p');
    meta.className = 'location-popup-meta';
    const presentation = reportPresentation(report);
    meta.textContent = [report.sourceTitle, !presentation.observation && `${presentation.dateLabel}: ${presentation.date}`].filter(Boolean).join(' · ');
    const title = document.createElement('strong');
    const publicNotice = report.mediaType === 'public_update' || report.assessment?.date_basis === 'publication_date';
    title.textContent = presentation.title;
    article.append(meta, title);
    if (presentation.observation) {
      const observed = document.createElement('p');
      observed.className = 'location-popup-note';
      observed.textContent = `${presentation.observationLabel}: ${presentation.date}`;
      article.append(observed);
    }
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
    if (report.eventId && onCorrection) {
      const correction = document.createElement('button');
      correction.type = 'button';
      correction.className = 'location-correction-trigger';
      correction.textContent = 'Incorrect region';
      correction.addEventListener('click', () => onCorrection(report));
      article.append(correction);
    }
    list.append(article);
  }
  root.append(list);
  return root;
}

export default function MapGraphic({ interactive = false, points = exampleReports, focusRequest = null, watchedRegions = NO_REGIONS, onBoundsChange = null, shareToken = null, selectingRegion = false, selectedBounds = null, onRegionSelect = null, onCancelSelection = null }) {
  const container = useRef(null);
  const instance = useRef(null);
  const fitted = useRef('');
  const openedReport = useRef(null);
  const [error, setError] = useState('');
  const [correctionReport, setCorrectionReport] = useState(null);
  const [showKurdistan, setShowKurdistan] = useState(true);
  const threshold = DEFAULT_LOCATION_THRESHOLD;
  const [selectionStarted, setSelectionStarted] = useState(false);

  useEffect(() => {
    if (!token || !token.startsWith('pk.')) return;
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
      map.on('load', () => {
        setError('');
        if (onBoundsChange) onBoundsChange(normalizeMapBounds(map.getBounds()));
        if (interactive) {
          map.addSource('kurdistan-region', { type: 'geojson', data: kurdistanOutline,
            attribution: 'Kurdistan outline: CIA (1992), generalized' });
          map.addLayer({ id: 'kurdistan-outline', type: 'line', source: 'kurdistan-region',
            paint: { 'line-color': '#397773', 'line-width': 2, 'line-dasharray': [3, 2], 'line-opacity': 0.85 } });
        }
      });
      if (onBoundsChange) map.on('moveend', () => onBoundsChange(normalizeMapBounds(map.getBounds())));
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
  }, [interactive, onBoundsChange]);

  useEffect(() => {
    const map = instance.current;
    if (!map || !interactive) return;
    let corner = null;
    const update = bounds => {
      const data = regionsGeoJSON(bounds ? [{ ...bounds, enabled: true }] : []);
      map.getSource('region-selection')?.setData(data);
    };
    const load = () => {
      if (!map.getSource('region-selection')) {
        map.addSource('region-selection', { type: 'geojson', data: regionsGeoJSON([]) });
        map.addLayer({ id: 'region-selection-fill', type: 'fill', source: 'region-selection', paint: { 'fill-color': '#245a9d', 'fill-opacity': 0.16 } });
        map.addLayer({ id: 'region-selection-line', type: 'line', source: 'region-selection', paint: { 'line-color': '#245a9d', 'line-width': 3 } });
      }
      update(selectedBounds);
    };
    const boundsAt = point => {
      const longitude = point.lng + 360 * Math.round((corner.lng - point.lng) / 360);
      const wrap = value => ((value + 180) % 360 + 360) % 360 - 180;
      return { west: wrap(Math.min(corner.lng, longitude)), east: wrap(Math.max(corner.lng, longitude)), south: Math.min(corner.lat, point.lat), north: Math.max(corner.lat, point.lat) };
    };
    const click = event => {
      if (!corner) { corner = event.lngLat.wrap(); setSelectionStarted(true); return; }
      const bounds = boundsAt(event.lngLat);
      if (bounds.west === bounds.east || bounds.south === bounds.north) return;
      update(bounds);
      setSelectionStarted(false);
      onRegionSelect?.(bounds);
    };
    const move = event => { if (corner) update(boundsAt(event.lngLat)); };
    const escape = event => { if (event.key === 'Escape') { setSelectionStarted(false); onCancelSelection?.(); } };
    if (map.isStyleLoaded()) load(); else map.on('load', load);
    if (selectingRegion) {
      map.getCanvas().style.cursor = 'crosshair';
      map.doubleClickZoom.disable();
      map.on('click', click);
      map.on('mousemove', move);
      document.addEventListener('keydown', escape);
    }
    return () => {
      map.off('load', load);
      map.off('click', click);
      map.off('mousemove', move);
      document.removeEventListener('keydown', escape);
      if (selectingRegion) { map.getCanvas().style.cursor = ''; map.doubleClickZoom.enable(); }
    };
  }, [interactive, selectingRegion, selectedBounds, onRegionSelect, onCancelSelection]);

  useEffect(() => {
    const map = instance.current;
    if (!map || !interactive) return;
    const update = () => {
      const data = regionsGeoJSON(watchedRegions);
      const source = map.getSource('watched-regions');
      if (source) source.setData(data);
      else {
        map.addSource('watched-regions', { type: 'geojson', data });
        map.addLayer({ id: 'watched-region-fill', type: 'fill', source: 'watched-regions', paint: {
          'fill-color': '#245a9d', 'fill-opacity': ['case', ['get', 'enabled'], 0.1, 0.03],
        } });
        map.addLayer({ id: 'watched-region-lines', type: 'line', source: 'watched-regions', paint: {
          'line-color': '#245a9d', 'line-width': 2, 'line-opacity': ['case', ['get', 'enabled'], 0.9, 0.3],
        } });
      }
    };
    if (map.isStyleLoaded()) update(); else map.on('load', update);
    return () => { map.off('load', update); };
  }, [watchedRegions, interactive]);

  useEffect(() => {
    const map = instance.current;
    if (!map || !interactive) return;
    const update = () => { if (map.getLayer('kurdistan-outline')) map.setLayoutProperty('kurdistan-outline', 'visibility', showKurdistan ? 'visible' : 'none'); };
    if (map.isStyleLoaded()) update(); else map.on('load', update);
    return () => { map.off('load', update); };
  }, [showKurdistan, interactive]);

  useEffect(() => {
    const map = instance.current;
    if (!map) return;
    const resolved = points.map(point => ({ point, ...locationDisplay(point, threshold) }));
    const groups = groupMapReports(points, threshold);
    let markers = [];
    const updateMarkerVisibility = () => {
      for (const { marker } of markers) {
        const { lng, lat } = marker.getLngLat();
        marker.getElement().style.visibility = isMarkerOnVisibleSurface(map, [lng, lat]) ? '' : 'hidden';
      }
    };
    const rememberPopup = () => {
      const opened = markers.find(({ marker }) => marker.getPopup()?.isOpen());
      openedReport.current = opened ? { key: opened.key,
        scrollTop: opened.marker.getPopup().getElement().querySelector('.location-popup-scroll').scrollTop } : null;
    };
    const renderMarkers = () => {
      if (markers.length) rememberPopup();
      markers.forEach(({ marker }) => marker.remove());
      const surfaceGroups = groups.filter(group => isMarkerOnVisibleSurface(map, group.coordinates));
      const visibleGroups = interactive && map.getZoom() < 16
        ? clusterMapLocations(surfaceGroups, coordinates => map.project(coordinates)) : surfaceGroups;
      markers = visibleGroups.map(group => {
        const element = document.createElement('button');
        element.type = 'button';
        element.style.visibility = isMarkerOnVisibleSurface(map, group.coordinates) ? '' : 'hidden';
        const appearance = reportMarkerAppearance(group.reports);
        element.className = `map-report-marker ${group.uncertain ? 'location-uncertain' : ''} ${group.reports.length > 1 ? 'location-count-marker' : ''} ${group.locations ? 'map-cluster-marker' : ''}`;
        element.style.background = appearance.background;
        element.style.boxShadow = '0 0 0 5px #183e4918';
        element.textContent = String(group.reports.length);
        element.setAttribute('aria-label', `${group.reports.length} messages at this map location. ${appearance.categories.map(category => sourceCategories[category].label).join(", ")}. Open reports, newest first.`);
        const marker = new mapboxgl.Marker({ element }).setLngLat(group.coordinates).addTo(map);
        if (group.locations) {
          element.setAttribute('aria-label', `${group.reports.length} reports across ${group.locations.length} nearby locations. Zoom in to expand.`);
          element.title = 'Zoom in to expand nearby locations';
          element.addEventListener('click', event => {
            event.stopPropagation();
            const coordinates = group.locations.map(location => location.coordinates);
            const bounds = coordinates.reduce((bounds, [lng, lat]) => [
              [Math.min(bounds[0][0], lng), Math.min(bounds[0][1], lat)],
              [Math.max(bounds[1][0], lng), Math.max(bounds[1][1], lat)],
            ], [[180, 90], [-180, -90]]);
            map.fitBounds(bounds, { padding: 80, maxZoom: Math.min(map.getZoom() + 3, 16), duration: 450 });
          });
        } else marker.setPopup(new mapboxgl.Popup({ offset: 18, maxWidth: '360px' }).setDOMContent(locationPopup(group, setCorrectionReport)));
        if (!group.locations && openedReport.current?.key === group.key) {
          marker.togglePopup();
          marker.getPopup().getElement().querySelector('.location-popup-scroll').scrollTop = openedReport.current.scrollTop;
        }
        return { key: group.key, marker };
      });
    };
    renderMarkers();
    map.on('move', updateMarkerVisibility);
    map.on('moveend', renderMarkers);
    map.on('resize', renderMarkers);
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
          .setDOMContent(locationPopup({ reports: areas.filter(item => String(item.point.eventId) === String(feature.properties.eventId)).map(item => ({ ...item.point, labels: [item.point.label], descriptions: [item.description] })) }, setCorrectionReport)).addTo(map);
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
        features: areas.map(item => ({ type: 'Feature', properties: { description: item.description, eventId: String(item.point.eventId), sourceColor: sourceCategories[item.point.sourceCategory || 'telegram'].color }, geometry: item.area })) } });
      map.addLayer({ id: fillId, type: 'fill', source: sourceId,
        paint: { 'fill-color': ['get', 'sourceColor'], 'fill-opacity': 0.18 } });
      map.addLayer({ id: lineId, type: 'line', source: sourceId,
        paint: { 'line-color': ['get', 'sourceColor'], 'line-width': 2, 'line-dasharray': [3, 2] } });
      map.on('click', fillId, showArea);
    };
    if (map.isStyleLoaded()) addAreas();
    else map.once('load', addAreas);
    return () => {
      disposed = true;
      areaPopup?.remove();
      rememberPopup();
      markers.forEach(({ marker }) => marker.remove());
      if (instance.current !== map) return;
      map.off('moveend', renderMarkers);
      map.off('move', updateMarkerVisibility);
      map.off('resize', renderMarkers);
      map.off('load', addAreas);
      map.off('click', fillId, showArea);
      if (map.getLayer(lineId)) map.removeLayer(lineId);
      if (map.getLayer(fillId)) map.removeLayer(fillId);
      if (map.getSource(sourceId)) map.removeSource(sourceId);
    };
  }, [points, interactive, threshold]);

  useEffect(() => {
    const map = instance.current;
    if (!map || !focusRequest) return;
    const show = () => {
      const bounds = focusRequest.bounds || geographicBounds([focusRequest.point]);
      if (bounds) map.fitBounds(bounds, { padding: 70, maxZoom: 9, duration: 300 });
    };
    if (map.isStyleLoaded()) show();
    else map.once('load', show);
    return () => { map.off('load', show); };
  }, [focusRequest]);

  const message = !token ? 'Map setup required: add a public Mapbox token to VITE_MAPBOX_ACCESS_TOKEN and restart the app.'
    : !token.startsWith('pk.') ? 'Mapbox requires a public access token beginning with pk.' : error;
  return <div className="map-art mapbox-map" aria-label={interactive ? 'Interactive geographic map' : 'Geographic map with example reports'}>
    <div ref={container} className="mapbox-container" />
    {selectingRegion && <div className="region-drawing-toolbar" role="status">
      <strong>{selectionStarted ? 'Choose the opposite corner' : 'Choose the first corner of your area'}</strong>
      <span>Click two corners to draw a rectangular boundary. Pan or zoom to adjust your view.</span>
      <button type="button" onClick={() => { setSelectionStarted(false); onCancelSelection?.(); }}>Cancel</button>
    </div>}
    {correctionReport && <LocationCorrection report={correctionReport} shareToken={shareToken} onClose={() => setCorrectionReport(null)} />}

    {message && <div className="map-load-message" role="status">{message}</div>}
    {interactive && <details className="location-map-key">
      <summary>Map key</summary>
      <div className="location-map-key-content">
      <strong>Source colors</strong>
      <div className="source-map-legend" aria-label="Source colors">{Object.entries(sourceCategories).map(([key, category]) => <span key={key}><i className="source-color-dot" style={{ background: category.color }} aria-hidden="true" />{category.label}</span>)}</div>
      <p>Color identifies the source. Split-color markers contain reports from multiple source types.</p>
      <details><summary>About map locations</summary>
      <div className="region-layer-controls"><label><input type="checkbox" checked={showKurdistan} onChange={event => setShowKurdistan(event.target.checked)} /> Kurdistan outline</label><button type="button" onClick={() => instance.current?.fitBounds([[37.8, 33.3], [48.8, 41.3]], { padding: 50, duration: 500 })}>View region</button></div>
      <p>Dashed outline: approximate Kurdish-inhabited region, based on a <a href="https://commons.wikimedia.org/wiki/File:Kurdish-inhabited_area_by_CIA_(1992)_box_inset_removed.jpg" target="_blank" rel="noreferrer">1992 reference map</a>.</p>
      <p>● Publisher location / supported site · ◌ Approximate or uncertain location · ▧ Reported area</p>
      <p>Numbered clusters combine reports at nearby locations. Zoom in or select a cluster to separate them. Reports at the same position stay grouped; open their marker to read them.</p>
      <p>A marker shows where a report was placed, not a verified event. Reports without a usable location stay in Daily updates.</p>
      <p>Place data: <a href="https://www.geonames.org/" target="_blank" rel="noreferrer">GeoNames · CC BY 4.0</a></p>
      </details>
      </div>
    </details>}
  </div>;
}
