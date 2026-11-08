"""Structured public feeds: coordinates come from the publisher, never an LLM."""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
from urllib.parse import urlsplit
import httpx

PROVIDERS = {p['key']: p for p in json.loads(Path(__file__).with_name('natural_sources.json').read_text())['providers']}


def coordinate(value):
    return isinstance(value, (list, tuple)) and len(value) >= 2 and all(
        isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n) for n in value[:2]
    ) and -180 <= value[0] <= 180 and -90 <= value[1] <= 90


def polygon(value):
    return isinstance(value, list) and bool(value) and all(
        isinstance(ring, list) and len(ring) >= 4 and all(coordinate(p) for p in ring)
        and ring[0][:2] == ring[-1][:2] for ring in value)


def https_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme == 'https' and parsed.hostname and not parsed.username and not parsed.password else None
    except ValueError:
        return None


def timestamp(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return datetime.fromtimestamp(value / 1000, timezone.utc)
    result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return (result if result.tzinfo else result.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def record(provider, external_id, title, when, url, geometry, raw):
    title = str(title).strip()[:200]
    if not title or not external_id or not url:
        raise ValueError('Record missing title, ID or original source URL')
    ident = int.from_bytes(sha256(f'{provider}:{external_id}'.encode()).digest()[:8], 'big') & ((1 << 63) - 1)
    assessment = {'precision': 'reported_point', 'resolution_status': 'source_coordinates',
                  'assertion': 'reported', 'time_status': 'observed', 'date_basis': 'observation_date',
                  'extraction_method': 'publisher_coordinates_v1',
                  'categories': [category['title'] for category in raw.get('categories', []) if isinstance(category, dict) and isinstance(category.get('title'), str)],
                  'note': 'Location supplied by the publisher; it may be approximate or revised.'}
    if raw.get('closed'):
        assessment['note'] += ' Publisher marks this event as closed.'
    latitude = longitude = None
    if geometry.get('type') == 'Point' and coordinate(geometry.get('coordinates')):
        longitude, latitude = geometry['coordinates'][:2]
    elif geometry.get('type') == 'Polygon' and polygon(geometry.get('coordinates')):
        assessment.update(precision='area', geometry={'type': 'Polygon', 'coordinates': geometry['coordinates']}, geometry_source=url)
    else:
        assessment.update(precision='unknown', resolution_status='no_geography', note='No supported geography supplied by the publisher.')
    return {'ident': ident, 'when': when, 'text': title, 'url': url,
            'raw': {**raw, 'provider_keys': [provider], 'structured_public': True, 'presentation_version': 1, 'external_id': str(external_id), 'geometry': geometry},
            'events': [{'title': title, 'latitude': latitude, 'longitude': longitude, 'location_assessment': assessment}]}


def parse(provider, payload, now=None):
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=30)
    rows, issues = [], []
    items = payload.get('features') if provider == 'usgs_earthquakes' else payload.get('events')
    if not isinstance(items, list):
        raise ValueError('Unexpected public feed response')
    for item in items:
        try:
            if provider == 'usgs_earthquakes':
                prop = item['properties']
                if prop.get('type') != 'earthquake':
                    continue
                magnitude = prop.get('mag')
                if not isinstance(magnitude, (int, float)) or isinstance(magnitude, bool) or not math.isfinite(magnitude) or magnitude < 2.5:
                    continue
                when = timestamp(prop['time'])
                title = prop.get('title') or f"M {prop.get('mag', '?')} · {prop.get('place') or 'Earthquake'}"
                row = record(provider, item['id'], title, when, https_url(prop.get('url')), item.get('geometry') or {},
                             {'magnitude': prop.get('mag'), 'status': prop.get('status'), 'updated': prop.get('updated')})
            else:
                geometries = item.get('geometry') or []
                # The latest publisher geometry represents the current observed
                # location. Do not turn a moving storm track into many incidents.
                if not geometries:
                    raise ValueError('Natural event has no observation date')
                geometry = max(geometries, key=lambda g: timestamp(g['date']))
                when = timestamp(geometry['date'])
                urls = [https_url(source.get('url')) for source in item.get('sources', [])]
                url = next((url for url in urls if url), None) or https_url(item.get('link'))
                row = record(provider, item['id'], item['title'], when, url, geometry,
                             {'categories': item.get('categories', []), 'closed': item.get('closed'), 'sources': item.get('sources', [])})
            json.dumps(row['raw'], allow_nan=False)
            if since <= row['when'] <= now + timedelta(minutes=5):
                rows.append(row)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            issues.append('Some records had invalid dates, links or geometry metadata and were skipped.')
    return rows, sorted(set(issues))


def collect(provider):
    config = PROVIDERS[provider]
    # Fixed official endpoints. Never follow a feed-controlled URL or redirect.
    with httpx.Client(timeout=45, follow_redirects=False, headers={'User-Agent': 'GeoMapper/1.0 (shared public event collection)'}) as client:
        with client.stream('GET', config['api_url']) as response:
            response.raise_for_status()
            chunks, size = [], 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > 20_000_000:
                    raise ValueError('Public feed exceeds download limit')
                chunks.append(chunk)
    return parse(provider, json.loads(b''.join(chunks)))
