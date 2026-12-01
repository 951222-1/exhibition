"""Offline real-parser discovery regressions for catalog integrity failures."""
from pathlib import Path
import re
import unittest

from scripts import catalogs, discovery

FIX = Path(__file__).parent / 'fixtures' / 'discovery'
CHECKED = '2026-12-01T00:00:00Z'
OLD_SUCCESS = '2026-11-24T00:00:00Z'
CC = {'id': 'chanchao', 'name': '展昭', 'kind': 'chanchao',
      'url': 'https://www.chanchao.com.tw/expo.asp?t=C&country=TW',
      'approved_organizer_patterns': ['展昭國際企業股份有限公司']}
MESSE_URL = 'https://www.messe-duesseldorf.com/en/Trade_Fairs_Events/Trade_fairs_national_international'
TH = MESSE_URL + '?utd_national=all&utd_country_code=t'
MESSE = {'id': 'messe', 'name': 'Messe Düsseldorf', 'kind': 'messe', 'url': TH,
         'countries': {'t': {'name': 'Thailand', 'country': '泰國', 'country_code': 'TH',
                             'timezone': 'Asia/Bangkok'}},
         'approved_organizer_patterns': [r'Messe D(?:ü|ue|u)sseldorf(?: Asia)?']}


def fixture(name):
    return (FIX / ('real_' + name + '.html')).read_text(encoding='utf-8')


def without_pagination(html):
    return re.sub(r'<a\b[^>]*href="expo\.asp\?page=[^"]*"[^>]*>.*?</a>', '', html)


class FixtureClient:
    """No network path: every request must have explicitly supplied HTML."""
    def __init__(self, pages):
        self.pages = {discovery.canonical_url(url): html for url, html in pages.items()}
        self.calls = []
        self.granted = []

    def fetch(self, url):
        self.calls.append(url)
        return {'url': url, 'html': self.pages[discovery.canonical_url(url)]}

    def grant_host(self, url):
        self.granted.append(url)


class CatalogFailureTests(unittest.TestCase):
    def run_listing(self, html, catalog=CC, extra_pages=None, base=None):
        client = FixtureClient({catalog['url']: html, **(extra_pages or {})})
        previous = {'discovery': {'catalogs': [{'id': catalog['id'], 'last_success_at': OLD_SUCCESS}]}}
        result = discovery.run_discovery(
            {'catalogs': [catalog]}, previous,
            base or {'events': [], 'sources': [], 'last_success_at': None, 'last_full_success_at': None},
            CHECKED, client)
        return result, client

    def test_unknown_inner_layout_or_required_fields_do_not_become_successful_empty_scans(self):
        cc_html = without_pagination(fixture('chanchao_taiwan'))
        messe_html = fixture('messe_thailand')
        cases = [
            ('changed heading', CC, cc_html.replace('<h4>', '<h5>').replace('</h4>', '</h5>')),
            ('unsupported dates', CC, cc_html.replace('2027/5/13(四) - 5/16(日)', 'Dates to be announced')),
            ('missing venue', CC, cc_html.replace('class="nowrap"', 'class="new-venue"')),
            ('missing identity', CC, cc_html.replace('ATLife 2027 臺灣輔具暨長期照護大展', '')),
            ('missing classification', CC, cc_html.replace('輔具暨長照', '')),
            ('unknown rows', CC, '<ul class="expo"><section>Changed cards</section></ul>'),
            ('missing messe dates', MESSE, messe_html.replace('data-date-from=', 'data-new-date=')),
        ]
        for label, catalog, html in cases:
            with self.subTest(case=label):
                result, client = self.run_listing(html, catalog)
                report = result['discovery']['catalogs'][0]
                self.assertNotEqual(report['status'], 'ok')
                self.assertNotEqual(result['discovery']['status'], 'ok')
                self.assertEqual(report['last_success_at'], OLD_SUCCESS)
                self.assertTrue(report['errors'])
                self.assertEqual(result['events'], [])
                self.assertEqual(result['discovery']['new_events'], 0)
                self.assertEqual(client.calls, [catalog['url']])
                if label not in {'unknown rows', 'missing identity'}:
                    candidates = result['discovery']['candidates']
                    self.assertEqual(len(candidates), 1)
                    self.assertTrue(candidates[0]['title'])
                    self.assertTrue(candidates[0]['url'])
                    self.assertEqual(candidates[0]['catalog_id'], catalog['id'])
                    self.assertEqual(candidates[0]['last_seen_at'], CHECKED)
                    self.assertEqual(candidates[0]['status'], 'pending')
                    self.assertTrue(candidates[0]['reason'])

    def test_messe_empty_classification_fails_closed_through_real_parser_and_discovery(self):
        listing = fixture('messe_thailand')
        original = catalogs.parse_catalog(listing, MESSE, TH)['records'][0]
        for fields in [('subtitle', 'offer-focus'), ('subtitle',), ('offer-focus',)]:
            for keep_heading in [False, True]:
                with self.subTest(fields=fields, keep_heading=keep_heading):
                    changed = listing
                    for field in fields:
                        content = '<p> \n </p>' if field == 'subtitle' else '<ul><li> \n </li></ul>'
                        if field == 'offer-focus' and keep_heading:
                            content = '<h3>Main Product Categories:</h3>' + content
                        changed, count = re.subn(
                            r'(<div class="dim-chapter_' + field + r'">).*?(</div>)',
                            lambda match: match[1] + content + match[2], changed, flags=re.S)
                        self.assertEqual(count, 1)
                    parsed = catalogs.parse_catalog(changed, MESSE, TH)
                    result, client = self.run_listing(
                        changed, MESSE, extra_pages={original['detail_url']: fixture('messe_detail')})
                    report = result['discovery']['catalogs'][0]
                    self.assertNotEqual(report['status'], 'ok')
                    self.assertNotEqual(result['discovery']['status'], 'ok')
                    self.assertEqual(report['last_success_at'], OLD_SUCCESS)
                    self.assertTrue(report['errors'])
                    self.assertEqual(parsed['records'], [])
                    self.assertTrue(parsed['recognized'])
                    self.assertTrue(parsed['errors'])
                    candidate, = parsed['candidates']
                    self.assertEqual(candidate['title'], original['name'])
                    self.assertEqual(candidate['url'], original['official_url'])
                    self.assertEqual(result['events'], [])
                    self.assertEqual(result['sources'], [])
                    self.assertEqual(result['discovery']['new_events'], 0)
                    candidate, = result['discovery']['candidates']
                    self.assertEqual(candidate['title'], original['name'])
                    self.assertEqual(candidate['url'], original['official_url'])
                    self.assertEqual(candidate['catalog_id'], MESSE['id'])
                    self.assertEqual(candidate['last_seen_at'], CHECKED)
                    self.assertEqual(candidate['status'], 'pending')
                    self.assertTrue(candidate['reason'])
                    self.assertEqual(client.calls, [TH])
                    self.assertEqual(client.granted, [])

    def test_messe_blank_identity_is_not_silently_skipped_as_unrelated(self):
        listing = fixture('messe_thailand')
        for relevant in [False, True]:
            for blank in ['', ' \t ']:
                with self.subTest(relevant=relevant, blank=blank):
                    changed = listing.replace('data-title="MEDICAL FAIR THAILAND"', 'data-title="' + blank + '"')
                    if not relevant:
                        changed = changed.replace('Rehabilitation', 'Conventional').replace('connected health', 'Digital printing')
                    parsed = catalogs.parse_catalog(changed, MESSE, TH)
                    result, client = self.run_listing(changed, MESSE)
                    report = result['discovery']['catalogs'][0]
                    self.assertNotEqual(report['status'], 'ok')
                    self.assertEqual(report['last_success_at'], OLD_SUCCESS)
                    self.assertTrue(report['errors'])
                    self.assertTrue(parsed['recognized'])
                    self.assertTrue(parsed['errors'])
                    self.assertEqual(parsed['records'], [])
                    # No alternate identity exists in this fixture: do not invent a candidate title.
                    self.assertEqual(parsed['candidates'], [])
                    self.assertEqual(result['discovery']['candidates'], [])
                    self.assertEqual(result['discovery']['new_events'], 0)
                    self.assertEqual(result['events'], [])
                    self.assertEqual(client.calls, [TH])

    def test_valid_unrelated_rows_and_country_navigation_still_succeed_without_candidates(self):
        cc_html = without_pagination(fixture('chanchao_taiwan'))
        cc_html = cc_html.replace('ATLife 2027 臺灣輔具暨長期照護大展', '2027 家具設計展').replace('輔具暨長照', '家具')
        messe_html = fixture('messe_thailand').replace('Rehabilitation', 'Conventional').replace('connected health', 'Digital printing')
        root = dict(MESSE, url=MESSE_URL + '?utd_national=international')
        country_url = MESSE_URL + '?utd_country_code=t&utd_national=all'
        for catalog, html, extra in [
            (CC, cc_html, {}), (MESSE, messe_html, {}),
            (root, fixture('messe_countries'), {country_url: messe_html}),
        ]:
            with self.subTest(catalog=catalog['url']):
                result, _ = self.run_listing(html, catalog, extra_pages=extra)
                report = result['discovery']['catalogs'][0]
                self.assertEqual(report['status'], 'ok')
                self.assertEqual(report['last_success_at'], CHECKED)
                self.assertEqual(report['errors'], [])
                self.assertEqual(result['events'], [])
                self.assertEqual(result['discovery']['candidates'], [])

    def test_listing_website_conflict_fails_closed_through_real_parser_and_discovery(self):
        listing = without_pagination(fixture('chanchao_taiwan'))
        original = catalogs.parse_catalog(listing, CC, CC['url'])['records'][0]
        for wrong_url in ['https://wrong-exhibition.example/',
                          'https://www.chanchao.com.tw/OtherATLife/',
                          'https://www.chanchao.com.tw/ATlife/']:
            with self.subTest(wrong_url=wrong_url):
                changed = listing.replace(original['official_url'], wrong_url)
                row = catalogs.parse_catalog(changed, CC, CC['url'])['records'][0]
                with self.assertRaisesRegex(ValueError, 'website'):
                    catalogs.verify_detail(row, fixture('chanchao_detail'), row['detail_url'])
                result, client = self.run_listing(changed, extra_pages={row['detail_url']: fixture('chanchao_detail')})
                self.assertEqual(result['events'], [])
                self.assertEqual(result['sources'], [])
                self.assertEqual(result['discovery']['new_events'], 0)
                candidate, = result['discovery']['candidates']
                self.assertEqual(candidate['url'], wrong_url)
                self.assertIn('website', candidate['reason'])
                self.assertEqual(client.calls, [CC['url'], row['detail_url']])
                self.assertNotIn(wrong_url, client.calls)

    def test_detail_needs_one_distinct_primary_website_not_outside_or_recommendation_links(self):
        listing = without_pagination(fixture('chanchao_taiwan'))
        row = catalogs.parse_catalog(listing, CC, CC['url'])['records'][0]
        detail = fixture('chanchao_detail')
        website = '<a href="' + row['official_url'] + '" class="website" target="_blank">官網</a>'
        self.assertIn(website, detail)
        missing = detail.replace(website, '')
        other = '<a href="https://different-exhibition.example/" class="website">官網</a>'
        for label, html in [
            ('missing', missing),
            ('ambiguous', detail.replace(website, website + other)),
            ('outside', missing + website),
            ('recommendation', missing.replace('</div>', '<ul class="listNews"><li>' + website + '</li></ul></div>')),
        ]:
            with self.subTest(case=label):
                result, _ = self.run_listing(listing, extra_pages={row['detail_url']: html})
                self.assertEqual(result['events'], [])
                self.assertEqual(result['discovery']['new_events'], 0)
                candidate, = result['discovery']['candidates']
                self.assertIn('website', candidate['reason'])

    def test_matching_canonical_website_existing_atlife_and_new_thai_fair_still_succeed(self):
        listing = without_pagination(fixture('chanchao_taiwan'))
        row = catalogs.parse_catalog(listing, CC, CC['url'])['records'][0]
        detail = fixture('chanchao_detail')
        # Host casing, tracking parameters and fragments are canonical noise, not path aliases.
        repeated = '<dd><a class="website" href="https://WWW.CHANCHAO.COM.TW/ATLife/?utm_source=copy#visit">官網</a></dd>'
        detail = detail.replace('</dl>', repeated + '</dl>')
        result, _ = self.run_listing(listing, extra_pages={row['detail_url']: detail})
        self.assertEqual(result['discovery']['new_events'], 1)
        self.assertEqual(result['discovery']['candidates'], [])
        self.assertEqual(result['events'][0]['official_url'], row['official_url'])

        existing = dict(result['events'][0], id='atlife-2027', source_id='atlife',
                        official_url='https://www.chanchao.com.tw/ATlife/visitor.asp',
                        venue='臺北南港展覽館一館')
        existing.pop('origin')
        base = {'events': [existing], 'sources': [], 'last_success_at': None, 'last_full_success_at': None}
        result, client = self.run_listing(listing, base=base)
        self.assertEqual(result['discovery']['new_events'], 0)
        self.assertEqual(result['events'], [existing])
        self.assertEqual(result['discovery']['candidates'], [])
        self.assertEqual(client.calls, [CC['url']])

        thai_listing = fixture('messe_thailand')
        thai = catalogs.parse_catalog(thai_listing, MESSE, TH)['records'][0]
        result, client = self.run_listing(thai_listing, MESSE, extra_pages={thai['detail_url']: fixture('messe_detail')})
        self.assertEqual(result['discovery']['new_events'], 1)
        self.assertEqual(result['discovery']['candidates'], [])
        self.assertEqual(result['events'][0]['official_url'], thai['official_url'])
        self.assertIn(thai['detail_url'], client.calls)
        self.assertEqual(result['discovery']['catalogs'][0]['status'], 'ok')
        self.assertEqual(result['discovery']['catalogs'][0]['last_success_at'], CHECKED)

        existing_thai = dict(result['events'][0], id='medical-fair-thailand-2027', source_id='medical-fair-thailand')
        existing_thai.pop('origin')
        base = {'events': [existing_thai], 'sources': [], 'last_success_at': None, 'last_full_success_at': None}
        result, client = self.run_listing(thai_listing, MESSE, base=base)
        self.assertEqual(result['events'], [existing_thai])
        self.assertEqual(result['discovery']['new_events'], 0)
        self.assertEqual(result['discovery']['candidates'], [])
        self.assertEqual(result['discovery']['catalogs'][0]['status'], 'ok')
        self.assertEqual(result['discovery']['catalogs'][0]['last_success_at'], CHECKED)
        self.assertEqual(client.calls, [TH])
        self.assertEqual(client.granted, [])

    def test_bad_row_does_not_discard_verified_neighbor_or_claim_complete_success(self):
        listing = without_pagination(fixture('chanchao_taiwan'))
        malformed = listing.replace('2027/5/13(四) - 5/16(日)', 'Unknown dates')
        record = catalogs.parse_catalog(listing, CC, CC['url'])['records'][0]
        result, _ = self.run_listing(listing + malformed, extra_pages={record['detail_url']: fixture('chanchao_detail')})
        self.assertEqual(result['discovery']['catalogs'][0]['status'], 'partial')
        self.assertEqual(result['discovery']['catalogs'][0]['last_success_at'], OLD_SUCCESS)
        self.assertEqual(result['discovery']['new_events'], 1)
        self.assertEqual(len(result['events']), 1)
        self.assertEqual(len(result['discovery']['candidates']), 1)


if __name__ == '__main__':
    unittest.main()
