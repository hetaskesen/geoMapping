"""Collect dated nationwide public project notices from the Federal Register."""
from dataclasses import dataclass, field
from datetime import date, datetime
from hashlib import sha256
from html.parser import HTMLParser
import json
import re
from pathlib import Path
import time
from urllib.parse import urlsplit, urlunsplit, urlencode, urljoin
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

REGISTRY = json.loads(Path(__file__).with_name('public_sources.json').read_text())
PROVIDERS = {provider['key']: provider for provider in REGISTRY['providers']}
AGENT = 'GeoMapperPublicUpdates/1.0'


def canonical_url(url):
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or parts.port not in (None, 443):
        raise ValueError('Only official HTTPS endpoints on port 443 are supported.')
    return urlunsplit(('https', parts.netloc.lower(), parts.path or '/', parts.query, ''))


class Page(HTMLParser):
    """Convert official notice HTML to evidence text without scripts/navigation."""
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'nav', 'header', 'footer'):
            self.hidden += 1
        if not self.hidden and tag in ('p', 'div', 'br', 'li', 'tr', 'h1', 'h2', 'h3', 'section'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'nav', 'header', 'footer'):
            self.hidden = max(0, self.hidden - 1)
        if not self.hidden and tag in ('p', 'div', 'li', 'tr', 'section'):
            self.parts.append('\n')

    def handle_data(self, text):
        if not self.hidden:
            self.parts.append(text)

    @property
    def text(self):
        return '\n'.join(' '.join(line.split()) for line in ''.join(self.parts).splitlines() if line.strip())


class OfficialClient:
    """Allowlisted HTTPS, bounded responses/redirects, robots and per-host pacing."""
    def __init__(self, provider):
        import httpx
        self.http = httpx.Client(timeout=20, headers={'User-Agent': AGENT}, follow_redirects=False)
        self.hosts = {urlsplit(provider['url']).hostname}
        self.hosts.update(urlsplit(url).hostname for url in provider.get('seed_urls', []))
        self.hosts.update(provider.get('allowed_hosts', []))
        if provider.get('api_url'):
            self.hosts.add(urlsplit(provider['api_url']).hostname)
        self.robots = {}
        self.last_request = {}

    def close(self):
        self.http.close()

    def allowed(self, url):
        try:
            host = urlsplit(canonical_url(url)).hostname
        except ValueError:
            return False
        return host in self.hosts or any(host == root.removeprefix('www.') or
                                       host == 'www.' + root for root in self.hosts)

    def _get(self, url):
        for _ in range(5):
            url = canonical_url(url)
            if not self.allowed(url):
                raise ValueError('Records moved to a host that needs review in the source registry.')
            host = urlsplit(url).hostname
            time.sleep(max(0, 1 - (time.monotonic() - self.last_request.get(host, 0))))
            self.last_request[host] = time.monotonic()
            with self.http.stream('GET', url) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    target = urljoin(url, response.headers['location'])
                    # Some official migrations advertise HTTP; try the same
                    # approved host over HTTPS, never send an insecure request.
                    if target.startswith('http://'):
                        target = 'https://' + target[7:]
                    url = target
                    continue
                response.raise_for_status()
                chunks = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > 12_000_000:
                        raise ValueError('Record exceeds 12 MB download limit.')
                    chunks.append(chunk)
                return url, response.headers.get('content-type', ''), b''.join(chunks)
        raise ValueError('Too many redirects.')

    def get(self, url):
        origin = 'https://' + urlsplit(canonical_url(url)).netloc
        if origin not in self.robots:
            parser = RobotFileParser()
            try:
                _, _, body = self._get(origin + '/robots.txt')
                parser.parse(body.decode('utf-8', errors='replace').splitlines())
            except Exception as error:
                # A missing robots file is normal; other errors are visible.
                if getattr(getattr(error, 'response', None), 'status_code', None) != 404:
                    raise ValueError('Unable to check the official site crawl policy.') from error
                parser.parse([])
            self.robots[origin] = parser
        if not self.robots[origin].can_fetch(AGENT, url):
            raise ValueError('Official site disallows automated collection for this path.')
        return self._get(url)

    def json(self, url):
        return json.loads(self.get(url)[2])


@dataclass
class Collection:
    documents: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    pages: int = 0
    status: str = 'completed'


def text_chunks(text, limit=18000):
    while text:
        end = min(limit, len(text))
        if end < len(text):
            boundary = text.rfind('\n', limit // 2, end)
            if boundary > 0:
                end = boundary + 1
        yield text[:end]
        text = text[end:]


def message_rows(source_id, provider, documents):
    for item in documents:
        for index, text in enumerate(text_chunks(item['text'])):
            ident = int.from_bytes(sha256(f"{item['url']}#part={index}".encode()).digest()[:8], 'big') & ((1 << 63) - 1)
            raw = {key: value for key, value in item.items() if key != 'text'}
            raw['part'] = index
            raw['provider_keys'] = [provider['key']]
            # Publication day is known; the time is only a storage/sort anchor.
            day = datetime.fromisoformat(item['record_date']).replace(hour=12, tzinfo=ZoneInfo('America/New_York'))
            yield source_id, -1, ident, day, text, item['url'], raw


def collect(provider, client, since, until, max_pages=None, page_size=100):
    """Fetch bounded, paginated notices and their full HTML when available.

    The feeds are keyword searches, not comprehensive project/funding databases.
    A failed full-text fetch retains the official title/abstract with provenance.
    """
    result = Collection()
    params = {'conditions[term]': provider['term'],
              'conditions[agencies][]': provider['agencies'],
              'conditions[type][]': provider['types'],
              'conditions[publication_date][gte]': since.isoformat(),
              'conditions[publication_date][lte]': until.isoformat(),
              'per_page': page_size, 'order': 'newest'}
    seen = set()
    page_number = 0
    next_url = provider['api_url'] + '?' + urlencode({**params, 'page': 1}, doseq=True)
    visited_pages = set()
    while next_url and (max_pages is None or page_number < max_pages):
        if next_url in visited_pages or not client.allowed(next_url):
            result.issues.append('Invalid or repeated pagination link; remaining notices need review.')
            break
        visited_pages.add(next_url)
        page_number += 1
        try:
            payload = client.json(next_url)
        except Exception:
            if not result.documents:
                raise
            result.issues.append('A later search page could not be retrieved; earlier notices were retained.')
            break
        if not isinstance(payload, dict) or not isinstance(payload.get('results'), list):
            raise ValueError('Unexpected Federal Register response.')
        result.pages += 1
        for entry in payload['results']:
            try:
                day = date.fromisoformat(entry['publication_date'])
                url = canonical_url(entry['html_url'])
                if not client.allowed(url):
                    raise ValueError('Notice link is outside the approved source host.')
                if not since <= day <= until or url in seen:
                    continue
                seen.add(url)
                title = entry.get('title')
                if not isinstance(title, str) or not title.strip():
                    raise ValueError('Notice has no title.')
                title = title.strip()
                abstract = Page(entry.get('abstract') or '').text
                if not re.search(r'\b(?:' + provider['relevance_pattern'] + r')\w*\b', title + ' ' + abstract, re.I):
                    continue
                full_text = ''
                # Detail metadata supplies body_html_url; listing defaults vary.
                detail = entry
                if not detail.get('body_html_url') and entry.get('document_number'):
                    try:
                        detail = client.json('https://www.federalregister.gov/api/v1/documents/' +
                                             str(entry['document_number']) + '.json')
                    except Exception:
                        result.issues.append('Some detail metadata could not be retrieved; official titles and abstracts were retained.')
                body_url = detail.get('body_html_url')
                if body_url:
                    try:
                        _, _, body = client.get(body_url)
                        full_text = Page(body.decode('utf-8', errors='replace')).text
                    except Exception:
                        result.issues.append('Some full text could not be retrieved; official titles and abstracts were retained.')
                else:
                    result.issues.append('Some notices supplied no full-text HTML; official titles and abstracts were retained.')
                text = '\n\n'.join(part for part in (title, abstract, full_text) if part)
                result.documents.append({'url': url, 'title': title, 'record_date': day.isoformat(),
                    'date_basis': 'publication_date', 'text': text, 'provider': provider['key'],
                    'geography': REGISTRY['geography'], 'kind': entry.get('type') or 'Notice',
                    'document_number': entry.get('document_number'),
                    'agencies': [agency.get('name') for agency in entry.get('agencies', []) if agency.get('name')],
                    'text_scope': 'full_text' if full_text else 'title_and_abstract'})
            except Exception:
                result.issues.append('A notice could not be read; coverage is incomplete.')
        has_more = bool(payload.get('next_page_url')) or payload.get('total_pages', 1) > page_number
        if payload.get('next_page_url'):
            next_url = urljoin(provider['api_url'], payload['next_page_url'])
        elif has_more:
            next_url = provider['api_url'] + '?' + urlencode({**params, 'page': page_number + 1}, doseq=True)
        else:
            next_url = None
    if next_url and max_pages is not None and page_number >= max_pages:
        result.issues.append('Import limit reached; additional matching notices exist.')
    result.issues = list(dict.fromkeys(result.issues))
    if result.issues:
        result.status = 'partial' if result.documents else 'needs_review'
    return result
