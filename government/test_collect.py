from datetime import date
from pathlib import Path
import unittest
from urllib.parse import parse_qs, urlsplit

from government.collect import PROVIDERS, OfficialClient, Page, canonical_url, collect, message_rows, text_chunks


class API:
    def __init__(self, pages, body='<p>Proposed bridge repairs in Albany, New York.</p>'):
        self.pages = pages
        self.calls = []
        self.body = body

    def allowed(self, url):
        return url.startswith('https://www.federalregister.gov/')

    def json(self, url):
        self.calls.append(url)
        if '/documents/' in urlsplit(url).path:
            return {'body_html_url': 'https://www.federalregister.gov/body.html'}
        page = int(parse_qs(urlsplit(url).query)['page'][0])
        return self.pages[page - 1]

    def get(self, url):
        if isinstance(self.body, Exception):
            raise self.body
        return url, 'text/html', self.body.encode()


def notice(number='2026-12345', **changes):
    return {'title': 'Proposed bridge repairs in Albany, New York',
            'publication_date': '2026-11-04', 'abstract': 'A grant opportunity for bridge repairs.',
            'html_url': 'https://www.federalregister.gov/documents/' + number,
            'document_number': number, 'type': 'Notice', **changes}


class CollectionTests(unittest.TestCase):
    def test_inventory_has_nationwide_topics_and_matches_migration(self):
        self.assertEqual(set(PROVIDERS), {'infrastructure', 'funding', 'environment'})
        sql = Path('supabase/migrations/20261108000000_public_updates.sql').read_text()
        for provider in PROVIDERS.values():
            self.assertIn(provider['url'], sql)
            self.assertNotIn('counties', provider)

    def test_full_text_provenance_and_bounded_date_filtered_pagination(self):
        api = API([{'results': [notice()], 'next_page_url': 'https://www.federalregister.gov/api/v1/documents.json?page=2'},
                   {'results': [notice(), notice('2026-99999', publication_date='2020-01-01')]}])
        result = collect(PROVIDERS['infrastructure'], api, date(2026, 10, 1), date(2026, 11, 8))
        self.assertEqual(len(result.documents), 1)
        self.assertIn('Proposed bridge repairs', result.documents[0]['text'])
        self.assertEqual(result.documents[0]['date_basis'], 'publication_date')
        self.assertEqual(result.documents[0]['text_scope'], 'full_text')
        query = parse_qs(urlsplit(api.calls[0]).query)
        self.assertEqual(query['conditions[publication_date][gte]'], ['2026-10-01'])
        self.assertEqual(query['conditions[term]'], ['infrastructure'])
        self.assertEqual(query['conditions[type][]'], ['NOTICE'])
        self.assertIn('transportation-department', query['conditions[agencies][]'])
        self.assertEqual(result.status, 'completed')

    def test_failed_full_text_retains_abstract_and_marks_partial(self):
        result = collect(PROVIDERS['funding'], API([{'results': [notice()]}], OSError('blocked')), date(2026, 10, 1), date(2026, 11, 8))
        self.assertEqual(len(result.documents), 1)
        self.assertEqual(result.status, 'partial')
        self.assertEqual(result.documents[0]['text_scope'], 'title_and_abstract')
        self.assertIn('grant opportunity', result.documents[0]['text'])

    def test_limit_is_visible_and_invalid_or_untrusted_notices_are_not_imported(self):
        api = API([{'results': [notice(publication_date='invalid'), notice(html_url='https://evil.test/'), notice()], 'next_page_url': 'https://www.federalregister.gov/api/v1/documents.json?page=2'}])
        result = collect(PROVIDERS['funding'], api, date(2026, 10, 1), date(2026, 11, 8), max_pages=1)
        self.assertEqual(len(result.documents), 1)
        self.assertEqual(result.status, 'partial')
        self.assertTrue(any('limit' in issue for issue in result.issues))

    def test_empty_api_result_is_successful_for_that_search_only(self):
        result = collect(PROVIDERS['environment'], API([{'results': []}]), date(2026, 10, 1), date(2026, 11, 8))
        self.assertEqual(result.status, 'completed')
        self.assertEqual(result.documents, [])

    def test_broad_matches_without_project_relevance_are_skipped(self):
        entry = notice(title='Definitions of small organizations', abstract='Administrative reporting requirements.')
        result = collect(PROVIDERS['infrastructure'], API([{'results': [entry]}]), date(2026, 10, 1), date(2026, 11, 8))
        self.assertEqual(result.documents, [])

    def test_default_collection_continues_beyond_the_previous_three_page_cap(self):
        pages = [{'results': [notice(f'2026-{number}')], 'total_pages': 5}
                 for number in range(1, 6)]
        result = collect(PROVIDERS['funding'], API(pages), date(2026, 10, 1), date(2026, 11, 8))
        self.assertEqual(len(result.documents), 5)
        self.assertEqual(result.pages, 5)
        self.assertEqual(result.status, 'completed')

    def test_pagination_does_not_follow_unapproved_hosts(self):
        api = API([{'results': [notice()], 'next_page_url': 'https://evil.example/next'}])
        result = collect(PROVIDERS['funding'], api, date(2026, 10, 1), date(2026, 11, 8))
        self.assertEqual(result.status, 'partial')
        self.assertEqual(len(result.documents), 1)
        self.assertFalse(any('evil.example' in url for url in api.calls))

    def test_chunking_is_lossless_and_overlapping_feeds_share_storage_ids(self):
        text = 'An infrastructure project.\n' * 2500
        chunks = list(text_chunks(text))
        self.assertEqual(''.join(chunks), text)
        self.assertTrue(all(len(chunk) <= 18000 for chunk in chunks))
        doc = {'url': 'https://www.federalregister.gov/documents/1', 'record_date': '2026-11-04', 'text': text}
        rows = list(message_rows('source', PROVIDERS['funding'], [doc]))
        other = list(message_rows('source', PROVIDERS['infrastructure'], [doc]))
        self.assertEqual([row[2] for row in rows], [row[2] for row in other])
        self.assertEqual(rows[0][-1]['provider_keys'], ['funding'])
        self.assertEqual(len({row[2] for row in rows}), len(rows))

    def test_only_approved_https_hosts_and_safe_ports_are_allowed(self):
        client = OfficialClient(PROVIDERS['funding'])
        try:
            self.assertTrue(client.allowed('https://www.federalregister.gov/api/v1/documents.json'))
            for url in ['http://www.federalregister.gov/', 'https://www.federalregister.gov.evil.test/',
                        'https://127.0.0.1/', 'https://www.federalregister.gov:8080/', 'https://user@www.federalregister.gov/']:
                self.assertFalse(client.allowed(url))
        finally:
            client.close()
        self.assertEqual(canonical_url('https://www.federalregister.gov/a#b'), 'https://www.federalregister.gov/a')

    def test_html_omits_scripts_and_navigation(self):
        text = Page('<script>do bad things</script><nav>Menu</nav><p>Project approved.</p>').text
        self.assertEqual(text, 'Project approved.')


if __name__ == '__main__':
    unittest.main()
