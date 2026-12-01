"""Real saved HTML excerpts live in real_*; mutations below are synthetic negatives."""
import copy
from pathlib import Path
import unittest
from scripts import catalogs

FIX = Path(__file__).parent / 'fixtures' / 'discovery'
BASE = 'https://www.messe-duesseldorf.com/en/Trade_Fairs_Events/Trade_fairs_national_international'
MESSE = {'id': 'messe', 'name': 'Messe Düsseldorf', 'url': BASE + '?utd_national=international', 'kind': 'messe', 'countries': {'t': {'name': 'Thailand', 'country': '泰國', 'country_code': 'TH', 'timezone': 'Asia/Bangkok'}, 'sgp': {'name': 'Singapore', 'country': '新加坡', 'country_code': 'SG', 'timezone': 'Asia/Singapore'}}}
TH = BASE + '?utd_national=all&utd_country_code=t'
CCURL = 'https://www.chanchao.com.tw/expo.asp?t=C&country=TW'
CC = {'id': 'chanchao', 'name': '展昭', 'url': CCURL, 'kind': 'chanchao', 'countries': {'TW': {'name': '臺灣', 'country': '臺灣', 'country_code': 'TW', 'timezone': 'Asia/Taipei'}}}
MESSE['approved_organizer_patterns'] = [r'Messe D(?:ü|ue|u)sseldorf(?: Asia)?']
CC['approved_organizer_patterns'] = ['展昭國際企業股份有限公司']

def fixture(name):
    return (FIX / ('real_' + name + '.html')).read_text(encoding='utf-8')

class CatalogTests(unittest.TestCase):
    def test_unknown_catalog_layout_is_not_a_successful_empty_scan(self):
        for html, catalog, url in [('<html><h1>Temporary error</h1></html>', MESSE, MESSE['url']),
                                  ('<html>Changed layout</html>', CC, CCURL),
                                  (fixture('messe_thailand').replace('ico-check','not-active'), MESSE, TH)]:
            result = catalogs.parse_catalog(html, catalog, url)
            self.assertIs(result.get('recognized'), False)

    def test_international_only_routes_configured_real_country_anchors(self):
        result = catalogs.parse_catalog(fixture('messe_countries') + fixture('messe_thailand'), MESSE, MESSE['url'])
        self.assertEqual(result['records'], [])
        self.assertEqual(set(result['next_pages']), {BASE + '?utd_country_code=t&utd_national=all', BASE + '?utd_country_code=sgp&utd_national=all'})

    def test_messe_country_row_is_bounded_and_complete(self):
        rows = catalogs.parse_catalog(fixture('messe_thailand'), MESSE, TH)['records']
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r['name'], r['start_date'], r['end_date']), ('MEDICAL FAIR THAILAND', '2027-09-08', '2027-09-10'))
        self.assertEqual((r['country'], r['country_code'], r['city'], r['timezone']), ('泰國', 'TH', 'Bangkok', 'Asia/Bangkok'))
        self.assertEqual(r['topics'], ['輔具', '智慧醫療'])
        self.assertIn('Rehabilitation', r['topic_evidence'])
        self.assertTrue(r['approved_organizer'])
        self.assertEqual(r['organizer'], 'Messe Düsseldorf Asia Pte. Ltd.')
        self.assertEqual(r['official_url'], 'https://www.medicalfair-thailand.com/')
        self.assertEqual(set(r), {'catalog_id', 'catalog_url', 'record_id', 'name', 'start_date', 'end_date', 'official_url', 'detail_url', 'country', 'country_code', 'city', 'timezone', 'venue', 'organizer', 'topics', 'topic_evidence', 'date_evidence', 'venue_evidence', 'detail_kind', 'approved_organizer'})

    def test_chanchao_taiwan_row_and_real_pagination(self):
        result = catalogs.parse_catalog(fixture('chanchao_taiwan'), CC, CCURL)
        self.assertEqual(len(result['records']), 1)
        r = result['records'][0]
        self.assertEqual((r['name'], r['start_date'], r['end_date']), ('ATLife 2027 臺灣輔具暨長期照護大展', '2027-05-13', '2027-05-16'))
        self.assertEqual((r['city'], r['country_code'], r['timezone']), ('臺北', 'TW', 'Asia/Taipei'))
        self.assertEqual(r['topics'], ['輔具', '長照'])
        self.assertTrue(r['approved_organizer'])
        self.assertEqual(r['detail_url'], 'https://www.chanchao.com.tw/expoDetail.asp?id=ATLIFE2027')
        self.assertEqual(result['next_pages'], ['https://www.chanchao.com.tw/expo.asp?page=2&t=C&country=TW&cat=&catgroup=&continentgroup=', 'https://www.chanchao.com.tw/expo.asp?page=3&t=C&country=TW&cat=&catgroup=&continentgroup='])

    def test_messe_detail_cross_checks_original_and_future_editions(self):
        record = catalogs.parse_catalog(fixture('messe_thailand'), MESSE, TH)['records'][0]
        for year, month, month_no, name in [(2027, 'September', '09', record['name']), (2030, 'November', '11', 'FUTURE ASSISTIVE FAIR')]:
            with self.subTest(year=year):
                r = dict(record, name=name, start_date=f'{year}-{month_no}-08', end_date=f'{year}-{month_no}-10')
                html = fixture('messe_detail').replace(record['name'], name).replace('2027', str(year)).replace('September', month)
                verified = catalogs.verify_detail(r, html, record['official_url'])
                self.assertEqual({k: verified[k] for k in r}, r)
                self.assertIn(f'8-10 {month} {year}', verified['detail_evidence'])

    def test_chanchao_detail_only_uses_primary_fields_not_recommendations(self):
        record = catalogs.parse_catalog(fixture('chanchao_taiwan'), CC, CCURL)['records'][0]
        # Synthetic recommendation deliberately conflicts with the real primary dates.
        html = fixture('chanchao_detail').replace('</div>', '<ul class="listNews"><li><p>2099/1/1(四) - 1/2(五)</p></li></ul></div>')
        verified = catalogs.verify_detail(record, html, record['detail_url'])
        self.assertEqual(verified['start_date'], '2027-05-13')
        self.assertIn(record['venue'], verified['detail_evidence'])
        self.assertIn('展昭國際企業股份有限公司', verified['detail_evidence'])

    def test_synthetic_digital_printing_is_not_smart_medical(self):
        html = fixture('messe_thailand').replace('Rehabilitation', 'Conventional').replace('connected health', 'Digital printing')
        self.assertEqual(catalogs.parse_catalog(html, MESSE, TH)['records'], [])

    def test_synthetic_organizer_approval_requires_explicit_config(self):
        for cat, html, url in [(MESSE, fixture('messe_thailand'), TH), (CC, fixture('chanchao_taiwan'), CCURL)]:
            configured = dict(cat, approved_organizer_patterns=['NO MATCH'])
            row = catalogs.parse_catalog(html, configured, url)['records'][0]
            self.assertFalse(row['approved_organizer'])
        chanchao_config = dict(CC, countries={}, approved_organizer_patterns=['展昭國際企業股份有限公司'])
        self.assertEqual(len(catalogs.parse_catalog(fixture('chanchao_taiwan'), chanchao_config, CCURL)['records']), 1)

    def test_synthetic_messe_rejects_missing_or_wrong_active_country(self):
        html = fixture('messe_thailand')
        for changed in [html.replace('ico-check', 'not-active'), html.replace('                Thailand', '                Singapore'), html + '<a class="ico-check">Singapore</a>']:
            self.assertEqual(catalogs.parse_catalog(changed, MESSE, TH)['records'], [])
        self.assertEqual(catalogs.parse_catalog(html, MESSE, TH.replace('=t', '=unknown'))['records'], [])

    def test_synthetic_rows_do_not_borrow_other_rows_fields(self):
        html = fixture('messe_thailand')
        changes = [('2027-09-08', '2027-09-31'), ('2027-09-08', '2027-09-11'), ('data-location="Bangkok"', 'data-location=""'), ('Website', 'NotWebsite')]
        for old, new in changes:
            with self.subTest(new=new):
                self.assertEqual(catalogs.parse_catalog(html.replace(old, new), MESSE, TH)['records'], [])

        # Synthetic missing website inside row; outside official link cannot fill it.
        changed = html.replace('Website', 'Other') + '<a href="https://elsewhere.example/">Website</a>'
        self.assertEqual(catalogs.parse_catalog(changed, MESSE, TH)['records'], [])

    def test_synthetic_chanchao_missing_city_overseas_and_cross_year_rejected(self):
        html = fixture('chanchao_taiwan')
        for old, new in [('台北南港展覽館一館1樓', '展覽館'), ('country=TW', 'country=VN'), ('2027/5/13(四) - 5/16(日)', '2027/12/30(四) - 1/2(日)')]:
            with self.subTest(new=new):
                self.assertEqual(catalogs.parse_catalog(html.replace(old, new), CC, CCURL)['records'], [])
        unsafe = '<a href="expo.asp?page=9&t=A&country=TW">9</a><a href="https://evil.example/expo.asp?page=8&t=C&country=TW">8</a><a href="expo.asp?page=7&t=C&country=VN">7</a>'
        self.assertEqual(catalogs.parse_catalog(unsafe, CC, CCURL)['next_pages'], [])

    def test_synthetic_detail_conflicts_fail_closed(self):
        for cat, listing, url, detail in [(MESSE, 'messe_thailand', TH, 'messe_detail'), (CC, 'chanchao_taiwan', CCURL, 'chanchao_detail')]:
            record = catalogs.parse_catalog(fixture(listing), cat, url)['records'][0]
            html = fixture(detail)
            for field, value in [('name', 'WRONG EXHIBITION'), ('start_date', '2031-01-01'), ('venue', 'WRONG VENUE'), ('city', 'WRONG CITY'), ('country_code', 'VN'), ('organizer', 'UNAPPROVED')]:
                with self.subTest(kind=detail, field=field), self.assertRaises(ValueError):
                    catalogs.verify_detail(dict(record, **{field: value}), html, record['detail_url'])
            with self.assertRaises(ValueError):
                catalogs.verify_detail(record, html, 'https://evil.example/')
        record = catalogs.parse_catalog(fixture('messe_thailand'), MESSE, TH)['records'][0]
        for old, new in [('8-10 September 2027 |', '8-10 September |'), ('Thailand</p>', 'Vietnam</p>'), ('rel="canonical"', 'rel="not-canonical"'), ('sliding-text', 'unknown-layout')]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                catalogs.verify_detail(record, fixture('messe_detail').replace(old, new), record['detail_url'])

    def test_synthetic_supporting_organizer_cannot_become_main_organizer(self):
        html = fixture('messe_thailand').replace('<h3>Organizer:</h3>', '<h3>With:</h3>')
        self.assertEqual(catalogs.parse_catalog(html, MESSE, TH)['records'], [])

    def test_synthetic_country_pagination_preserves_filters_and_origin(self):
        html = fixture('messe_thailand') + '<a href="?utd_national=all&utd_country_code=t&page=2">Next</a><a href="?utd_national=all&utd_country_code=sgp&page=2">wrong country</a><a href="https://evil.example/?utd_national=all&utd_country_code=t&page=2">wrong host</a>'
        self.assertEqual(catalogs.parse_catalog(html, MESSE, TH)['next_pages'], [BASE + '?utd_national=all&utd_country_code=t&page=2'])
        self.assertEqual(catalogs.parse_catalog(fixture('messe_countries'), MESSE, 'https://evil.example/')['next_pages'], [])

    def test_synthetic_duplicate_website_and_topic_overreach_rejected(self):
        html = fixture('messe_thailand')
        duplicate = '<a href="https://second.example/">Website</a>'
        changed = html.replace('<div class="dim-chapter_btns">', '<div class="dim-chapter_btns">' + duplicate)
        self.assertEqual(catalogs.parse_catalog(changed, MESSE, TH)['records'], [])
        row = catalogs.parse_catalog(html, MESSE, TH)['records'][0]
        self.assertNotIn('遠距醫療', row['topics'])
        conventional = html.replace('Rehabilitation', 'Medical').replace('connected health', 'medical equipment')
        self.assertEqual(catalogs.parse_catalog(conventional, MESSE, TH)['records'], [])
        unknown = html.replace('Messe Düsseldorf Asia Pte. Ltd.', 'Independent Organizer Ltd.')
        self.assertFalse(catalogs.parse_catalog(unknown, MESSE, TH)['records'][0]['approved_organizer'])

if __name__ == '__main__':
    unittest.main()
