from datetime import date
import json
from pathlib import Path
import unittest

from government.collect import (PROVIDERS, OfficialClient, Page, canonical_url,
                                collect_html, collect_legistar, message_rows,
                                record_date, text_chunks)


class FakeClient:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def allowed(self, url):
        return url.startswith('https://official.example/')

    def get(self, url):
        self.calls.append(url)
        body = self.pages[url]
        if isinstance(body, Exception):
            raise body
        return url, 'text/html', body.encode()


PROVIDER = {'key': 'test', 'counties': ['Albany'], 'url': 'https://official.example/'}


class CollectionTests(unittest.TestCase):
    def test_inventory_covers_exactly_62_counties_without_duplicate_nyc_imports(self):
        counties = [county for p in PROVIDERS.values() for county in p['counties']]
        self.assertEqual(len(counties), 62)
        self.assertEqual(len(set(counties)), 62)
        self.assertEqual(len(PROVIDERS), 58)
        self.assertEqual(set(PROVIDERS['nyc']['counties']), {'Bronx', 'Kings', 'New York', 'Queens', 'Richmond'})
        sql = Path('supabase/migrations/20261107000000_government_updates.sql').read_text()
        for provider in PROVIDERS.values():
            self.assertIn(provider['url'], sql)

    def test_dates_cover_civicengage_urls_and_reject_partial_or_invalid_dates(self):
        for text in ['2026-11-04', '11/04/2026 Minutes', 'November 4, 2026',
                     'Agenda/_11042026-345', '20261104-agenda.pdf', '11.4.2026', '11.4.26']:
            self.assertEqual(record_date(text), date(2026, 11, 4))
        for text in ['2026 minutes', 'February 31, 2026', '2026-15-35', 'November 4']:
            self.assertIsNone(record_date(text))

    def test_only_dated_records_are_imported_and_failures_remain_visible(self):
        client = FakeClient({
            PROVIDER['url']: '''<a href="/minutes-2026-11-04">November 4, 2026 Minutes</a>
                <a href="/agenda-2020-01-01">January 1, 2020 Agenda</a>
                <a href="/minutes">Minutes</a>
                <a href="https://unreviewed.example/minutes">Minutes</a>''',
            'https://official.example/minutes-2026-11-04': '<p>Adopted repairs at Albany waterfront.</p>',
            'https://official.example/minutes': ValueError('Blocked records'),
        })
        result = collect_html(PROVIDER, client, date(2026, 8, 1), date(2026, 12, 7))
        self.assertEqual(len(result.documents), 1)
        self.assertEqual(result.documents[0]['kind'], 'minutes')
        self.assertEqual(result.status, 'partial')
        self.assertNotIn('https://official.example/agenda-2020-01-01', client.calls)
        self.assertTrue(any('Blocked records' in issue for issue in result.issues))
        self.assertTrue(any('external' in issue for issue in result.issues))

    def test_empty_discovery_does_not_claim_no_updates(self):
        result = collect_html(PROVIDER, FakeClient({PROVIDER['url']: '<p>Welcome</p>'}), date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(result.status, 'needs_review')
        self.assertTrue(result.issues)

    def test_chunking_is_lossless_bounded_and_storage_ids_are_stable(self):
        text = ('A project in Albany.\n' * 2500)
        chunks = list(text_chunks(text))
        self.assertEqual(''.join(chunks), text)
        self.assertTrue(all(len(chunk) <= 18000 for chunk in chunks))
        doc = {'url': PROVIDER['url'] + 'minutes', 'record_date': '2026-11-04', 'text': text,
               'kind': 'minutes', 'counties': ['Albany']}
        rows = list(message_rows('source', PROVIDER, [doc]))
        self.assertEqual(rows, list(message_rows('source', PROVIDER, [doc])))
        self.assertEqual(len({row[2] for row in rows}), len(rows))
        self.assertTrue(all(row[1] == -1 and 0 <= row[2] < 2**63 for row in rows))
        self.assertNotIn('text', rows[0][-1])

    def test_legistar_preserves_actions_and_does_not_map_the_meeting_venue(self):
        class API:
            def json(self, url):
                if '/eventitems?' in url:
                    return [{'EventItemId': 1, 'EventItemTitle': 'Repairs in Queens', 'EventItemActionName': 'Adopted'},
                            {'EventItemId': 2, 'EventItemTitle': 'New park in Bronx', 'EventItemActionName': 'Referred'}]
                return [{'EventId': 3, 'EventDate': '2026-11-04T00:00:00', 'EventLocation': 'City Hall',
                         'EventInSiteURL': 'https://legistar.council.nyc.gov/MeetingDetail.aspx?ID=3'}]
        result = collect_legistar(PROVIDERS['nyc'], API(), date(2026, 8, 1), date(2026, 12, 7))
        self.assertEqual(len(result.documents), 2)
        self.assertIn('Adopted', result.documents[0]['text'])
        self.assertIn('Referred', result.documents[1]['text'])
        self.assertTrue(all('City Hall' not in doc['text'] for doc in result.documents))
        self.assertNotEqual(result.documents[0]['url'], result.documents[1]['url'])

    def test_only_approved_https_hosts_and_safe_ports_are_allowed(self):
        client = OfficialClient(PROVIDER)
        try:
            self.assertTrue(client.allowed(PROVIDER['url']))
            for url in ['http://official.example/', 'https://official.example.evil.test/',
                        'https://127.0.0.1/', 'https://official.example:8080/', 'https://user@official.example/']:
                self.assertFalse(client.allowed(url))
        finally:
            client.close()
        self.assertEqual(canonical_url('https://official.example/a#b'), 'https://official.example/a')

    def test_html_omits_scripts_and_preserves_document_links(self):
        page = Page('<script>do bad things</script><nav>Menu</nav><p>Approved Albany repairs.</p><a href="/a">Minutes</a>')
        self.assertNotIn('bad things', page.text)
        self.assertNotIn('Menu', page.text)
        self.assertEqual(page.links, [('/a', 'Minutes')])

    def test_table_dates_attach_only_to_records_in_the_same_row(self):
        page = Page('<table><tr><td>11/4/2026</td><td><a href="/a">Agenda</a></td></tr>'
                    '<tr><td>Undated</td><td><a href="/b">Minutes</a></td></tr></table><a href>Empty</a>')
        self.assertEqual(page.links[0], ('/a', 'Agenda | 2026-11-04'))
        self.assertEqual(page.links[1], ('/b', 'Minutes'))
        self.assertEqual(page.links[2][0], '')


if __name__ == '__main__':
    unittest.main()
