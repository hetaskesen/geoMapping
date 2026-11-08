"""Bounded collection of dated official meeting records; no fabricated locations.

The registry is an inventory, not a claim of working statewide coverage. HTML
discovery reports incomplete/blocked/undated records instead of claiming no news.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlsplit, urlunsplit, urlencode
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

REGISTRY = json.loads(Path(__file__).with_name('ny_counties.json').read_text())
PROVIDERS = {provider['key']: provider for provider in REGISTRY['providers']}
AGENT = 'GeoMapperGovernment/1.0'
RECORD = re.compile(r'\b(agenda|minutes|resolution|proceedings|marked agenda)\b', re.I)
NAVIGATION = re.compile(r'legislat|supervisor|agenda|minutes|meeting|resolution|proceedings|calendar', re.I)
MONTHS = {name.lower(): index for index, name in enumerate(
    ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'], 1)}


def record_date(text):
    """Read explicit full dates. Never use download time as publication time."""
    patterns = [
        (r'(?<!\d)(20\d{2})[-_/](\d{1,2})[-_/](\d{1,2})(?!\d)', (1, 2, 3)),
        (r'(?<!\d)(\d{1,2})[-_/](\d{1,2})[-_/](20\d{2})(?!\d)', (3, 1, 2)),
        (r'(?<!\d)(\d{1,2})[.](\d{1,2})[.](20\d{2})(?!\d)', (3, 1, 2)),
        (r'(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)', (1, 2, 3)),
        (r'(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)', (3, 1, 2)),
    ]
    for pattern, order in patterns:
        for match in re.finditer(pattern, text):
            try:
                return date(*(int(match.group(i)) for i in order))
            except ValueError:
                continue
    match = re.search(r'(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{2})(?!\d)', text)
    if match:
        try:
            return date(2000 + int(match[3]), int(match[1]), int(match[2]))
        except ValueError:
            pass
    months = '|'.join(MONTHS)
    match = re.search(rf'\b({months})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d{{2}})\b', text, re.I)
    if match:
        try:
            return date(int(match[3]), MONTHS[match[1].lower()], int(match[2]))
        except ValueError:
            pass
    return None


def canonical_url(url):
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or parts.port not in (None, 443):
        raise ValueError('Only official HTTPS endpoints on port 443 are supported.')
    return urlunsplit(('https', parts.netloc.lower(), parts.path or '/', parts.query, ''))


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.parts = []
        self.anchor = None
        self.hidden = 0
        self.contexts = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('script', 'style', 'nav', 'header', 'footer'):
            self.hidden += 1
        if tag == 'a':
            self.anchor = [attrs.get('href') or '', []]
        if tag in ('tr', 'li'):
            self.contexts.append({'tag': tag, 'parts': [], 'links': []})
        if not self.hidden and tag in ('p', 'div', 'br', 'li', 'tr', 'h1', 'h2', 'h3'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag == 'a' and self.anchor:
            self.links.append((self.anchor[0], ' '.join(self.anchor[1])))
            if self.contexts:
                self.contexts[-1]['links'].append(len(self.links) - 1)
            self.anchor = None
        if self.contexts and tag == self.contexts[-1]['tag']:
            context = self.contexts.pop()
            context_text = ' '.join(context['parts'])
            # Table/list context supplies a date for links named just Agenda,
            # Minutes, PDF, etc.; never guess it from the whole index page.
            day = record_date(context_text)
            if day:
                for index in context['links']:
                    url, title = self.links[index]
                    self.links[index] = (url, title + ' | ' + day.isoformat())
        if tag in ('script', 'style', 'nav', 'header', 'footer'):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, text):
        for context in self.contexts:
            context['parts'].append(text.strip())
        if self.anchor:
            self.anchor[1].append(text.strip())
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
                raise ValueError('Records moved to a host that needs review in the county registry.')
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
    # Generic discovery is never evidence of complete county coverage.
    status: str = 'needs_review'


def document(provider, url, title, day, text, kind):
    return {'url': canonical_url(url), 'title': title, 'record_date': day.isoformat(),
            'date_basis': 'meeting_or_record_date', 'text': text,
            'kind': kind, 'provider': provider['key'], 'counties': provider['counties']}


def text_chunks(text, limit=18000):
    # Stable parts preserve a long PDF without exceeding the extraction limit.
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
        # Source scope is provenance, not evidence that every event happened here.
        for index, text in enumerate(text_chunks(item['text'])):
            ident = int.from_bytes(sha256(f"{item['url']}#part={index}".encode()).digest()[:8], 'big') & ((1 << 63) - 1)
            raw = {key: value for key, value in item.items() if key != 'text'}
            raw['part'] = index
            # A storage/sort anchor, not an asserted publication time. Noon in
            # the jurisdiction avoids shifting the displayed New York date.
            day = datetime.fromisoformat(item['record_date']).replace(hour=12, tzinfo=ZoneInfo('America/New_York'))
            yield (source_id, -1, ident, day, text,
                   item['url'], raw)


def collect_html(provider, client, since, until, max_pages=25, max_documents=30):
    result = Collection()
    queue = [(url, '', 0) for url in dict.fromkeys([provider['url'], *provider.get('seed_urls', [])])]
    visited = set()
    started = time.monotonic()
    while queue and result.pages < max_pages and len(result.documents) < max_documents:
        if time.monotonic() - started > 180:
            result.issues.append('County collection time limit reached; additional records may exist.')
            break
        url, label, depth = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        result.pages += 1
        try:
            url, content_type, body = client.get(url)
            is_pdf = body.startswith(b'%PDF') or 'application/pdf' in content_type
            if is_pdf:
                from pypdf import PdfReader
                reader = PdfReader(BytesIO(body))
                if len(reader.pages) > 300:
                    raise ValueError('Record exceeds 300-page extraction limit.')
                text = '\n'.join(page.extract_text() or '' for page in reader.pages)
                links = []
                if not text.strip():
                    raise ValueError('Scanned PDF needs OCR; no extractable text.')
            elif 'html' in content_type:
                page = Page(body.decode('utf-8', errors='replace'))
                text, links = page.text, page.links
            else:
                continue
            # Only dated, individually named records are imported, not indexes.
            day = record_date(label + ' ' + url)
            record_hint = label.split(' | ')[0] + ' ' + url
            record_named = RECORD.search(record_hint) or re.search(r'/(?:BoardMinutes|BoardAgendas)/', url, re.I)
            if day and record_named and since <= day <= until:
                kind = 'minutes' if re.search('minutes|proceedings', record_hint, re.I) else 'resolution' if re.search('resolution', record_hint, re.I) else 'agenda'
                result.documents.append(document(provider, url, label, day, text, kind))
            elif is_pdf and RECORD.search(record_hint) and not day:
                result.issues.append('A meeting PDF has no unambiguous date in its link; review required.')
            if depth >= 4:
                continue
            candidates = []
            for href, title in links:
                if not href or href.startswith(('#', 'javascript:', 'mailto:')):
                    continue
                target = urljoin(url, href)
                if not NAVIGATION.search(title + ' ' + href):
                    continue
                if target.startswith('http://'):
                    target = 'https://' + target[7:]
                if not client.allowed(target):
                    if RECORD.search(title):
                        result.issues.append('An external records portal needs an allowlisted adapter or host.')
                    continue
                target = canonical_url(target)
                day = record_date(title + ' ' + target)
                if day and not since <= day <= until:
                    continue
                if target not in visited:
                    # Dated records ahead of navigation pages, newest first.
                    candidates.append((target, title, depth + 1, day))
            candidates.sort(key=lambda item: item[3] or date.min, reverse=True)
            queue.extend(item[:3] for item in candidates)
            queue.sort(key=lambda item: (bool(record_date(item[1] + ' ' + item[0])),
                       bool(re.search(r'minutes|resolution', item[0] + ' ' + item[1], re.I)),
                       record_date(item[1] + ' ' + item[0]) or date.min,
                       bool(re.search(r'agendacenter|agenda', item[0] + ' ' + item[1], re.I))), reverse=True)
        except Exception as error:
            result.issues.append(str(error)[:200] if isinstance(error, ValueError) else f'Official record request failed ({type(error).__name__}).')
    if queue:
        result.issues.append('Discovery limit reached; additional records may exist.')
    result.status = 'partial' if result.documents else 'needs_review'
    result.issues.append('HTML discovery requires county coverage review; an empty result does not establish no updates.')
    result.issues = list(dict.fromkeys(result.issues))
    return result


def collect_legistar(provider, client, since, until, max_events=100):
    """Read meeting item text and recorded actions without importing venue fields."""
    result = Collection(status='completed')
    base = provider['api_url']
    query = urlencode({'$filter': f"EventDate ge datetime'{since.isoformat()}' and EventDate le datetime'{until.isoformat()}T23:59:59'",
                       '$orderby': 'EventDate desc,EventId desc', '$top': max_events + 1})
    events = client.json(base + 'events?' + query)
    if not isinstance(events, list):
        raise ValueError('Unexpected legislative API response.')
    if len(events) > max_events:
        result.status = 'partial'
        result.issues.append('Meeting limit reached; narrow the collection window or add pagination.')
    for event in events[:max_events]:
        try:
            day = date.fromisoformat(event['EventDate'][:10])
            items = client.json(base + f"events/{int(event['EventId'])}/eventitems?" + urlencode({'AgendaNote': 1, 'MinutesNote': 1, 'Attachments': 1}))
            result.pages += 1
            for item in items:
                title = item.get('EventItemTitle') or item.get('EventItemMatterName') or ''
                action = item.get('EventItemActionName') or ''
                notes = '\n'.join(str(item.get(key) or '') for key in ('EventItemAgendaNote', 'EventItemMinutesNote'))
                text = Page(f'{title}\nRecorded action: {action or "No recorded action supplied"}\n{notes}').text
                if not title.strip():
                    continue
                url = event.get('EventInSiteURL') or provider['url']
                # Item ID prevents every item in a meeting sharing a storage key.
                url += ('&' if '?' in url else '?') + urlencode({'GeoMapperItem': item['EventItemId']})
                result.documents.append(document(provider, url, title, day, text, 'meeting_item'))
        except Exception as error:
            result.status = 'partial'
            result.issues.append(f'Meeting items could not be read ({type(error).__name__}).')
    return result


def collect(provider, client, since, until):
    if provider.get('adapter') == 'legistar':
        try:
            return collect_legistar(provider, client, since, until)
        except Exception:
            result = collect_html(provider, client, since, until)
            result.issues.insert(0, 'Structured legislative API unavailable; public meeting pages used with partial coverage.')
            return result
    return collect_html(provider, client, since, until)
