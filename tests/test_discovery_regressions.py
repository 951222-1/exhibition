"""Independent review regressions; all transports and evidence are offline."""
from pathlib import Path
import subprocess
import threading
import time
import unittest
from unittest.mock import patch

from scripts import catalogs, discovery, discovery_http


FIX = Path(__file__).parent / 'fixtures' / 'discovery'
CHECKED = '2026-12-01T00:00:00Z'


def fixture(name):
    return (FIX / ('real_' + name + '.html')).read_text(encoding='utf-8')


class DiscoveryReviewTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {'id': 'chanchao', 'name': '展昭', 'kind': 'chanchao',
                        'url': 'https://www.chanchao.com.tw/expo.asp?t=C&country=TW',
                        'approved_organizer_patterns': ['展昭國際企業股份有限公司']}
        self.config = {'catalogs': [self.catalog], 'max_runtime_seconds': 240,
                       'max_catalog_pages': 12, 'max_detail_pages': 8}
        self.base = {'events': [], 'sources': [], 'last_success_at': None,
                     'last_full_success_at': None}

    def test_distinct_atlife_brand_is_verified_not_silently_dropped(self):
        listing = fixture('chanchao_taiwan')
        original = catalogs.parse_catalog(listing, self.catalog, self.catalog['url'])['records'][0]
        base_event = discovery.event_from_record(dict(original, detail_evidence='Official evidence'), CHECKED)
        base_event.update(id='atlife-2027', source_id='atlife', title_original='ATLife 2027',
                          official_url='https://www.chanchao.com.tw/ATlife/visitor.asp',
                          venue='臺北南港展覽館一館')
        base_event.pop('origin')
        self.base['events'] = [base_event]
        detail = fixture('chanchao_detail')
        changes = [('ATLife 2027 臺灣輔具暨長期照護大展', 'New ATLife Rehabilitation Fair 2027'),
                   ('2027/5/13(四) - 5/16(日)', '2027/6/10(四) - 6/13(日)'),
                   ('台北南港展覽館一館1樓', '台中國際展覽館'),
                   ('台北市南港區經貿二路1號', '台中市測試路1號'),
                   ('/ATLife/', '/NewATlife/')]
        changed_listing, changed_detail = listing, detail
        for old, new in changes:
            changed_listing = changed_listing.replace(old, new)
            changed_detail = changed_detail.replace(old, new)
        calls = []

        class Client:
            def grant_host(self, url):
                pass

            def fetch(self, url):
                calls.append(url)
                return {'url': url, 'html': changed_listing if 'expo.asp?' in url else changed_detail}

        result = discovery.run_discovery(self.config, {}, self.base, CHECKED, Client())
        self.assertEqual(result['discovery']['new_events'], 1)
        self.assertEqual(result['discovery']['candidates'], [])
        self.assertIn(original['detail_url'], calls)
        self.assertEqual(result['events'][1]['city'], '臺中')

        # The true ATLife in either official catalog must still match its base event.
        self.assertTrue(discovery.matches_base(original, [base_event]))
        self.assertTrue(discovery.matches_base(dict(original, catalog_id='second'), [base_event]))
        # Shared brand or URL cannot override contradictory city, venue, or edition evidence.
        for changes in [{'city': '臺中'}, {'venue': '台中國際展覽館'},
                        {'venue': '台北南港展覽館一館旁新館'},
                        {'start_date': '2027-06-10', 'end_date': '2027-06-13'},
                        {'official_url': 'https://www.chanchao.com.tw/NewATlife/'}]:
            with self.subTest(changes=changes):
                self.assertFalse(discovery.matches_base(dict(original, **changes), [base_event]))

    def test_runtime_deadline_bounds_every_raw_http_and_keeps_partial_report(self):
        now, calls = [0.0], []
        public = lambda *a, **k: [(2, 1, 6, '', ('93.184.216.34', 443))]
        row = catalogs.parse_catalog(fixture('chanchao_taiwan'), self.catalog, self.catalog['url'])['records'][0]
        rows = [dict(row, name='Assistive ' + letter, official_url=f'https://fair-{letter.lower()}.example.org/',
                     detail_url=f'https://fair-{letter.lower()}.example.org/') for letter in 'ABC']

        def transport(url, timeout=None, *, resolved_ips):
            calls.append((url, timeout))
            now[0] += min(14, timeout) if timeout is not None else 14
            return {'status': 200, 'headers': {}, 'body': b'User-agent: *\nAllow: /\n'}

        def parser(html, catalog, url):
            page = int(dict(discovery.parse_qsl(discovery.urlsplit(url).query)).get('page', '1'))
            return {'records': rows if page == 12 else [],
                    'next_pages': [self.catalog['url'] + f'&page={page + 1}'] if page < 12 else []}

        old_success = '2026-11-24T00:00:00Z'
        previous = {'last_success_at': old_success, 'last_full_success_at': old_success,
                    'discovery': {'catalogs': [{'id': self.catalog['id'], 'last_success_at': old_success}]}}
        client = discovery_http.DiscoveryHTTP({'www.chanchao.com.tw'}, transport=transport, resolver=public)
        with patch.object(discovery.time, 'monotonic', side_effect=lambda: now[0]):
            result = discovery.run_discovery(self.config, previous, self.base, CHECKED, client, parser,
                                            lambda row, html, url: dict(row, detail_evidence='Official evidence'))
        self.assertLessEqual(now[0], 240)
        self.assertEqual(len(calls), 18)
        self.assertEqual(len(result['events']), 2)
        self.assertEqual(result['discovery']['status'], 'partial')
        report = result['discovery']['catalogs'][0]
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['last_success_at'], old_success)
        self.assertEqual(result['last_success_at'], old_success)
        self.assertEqual(result['last_full_success_at'], old_success)
        self.assertIn('時間上限', result['discovery']['candidates'][0]['reason'])
        self.assertEqual(calls[-1][1], 2)

    def test_runtime_deadline_rejects_detail_finishing_after_budget(self):
        now = [0.0]
        row = catalogs.parse_catalog(fixture('chanchao_taiwan'), self.catalog, self.catalog['url'])['records'][0]

        class Client:
            def grant_host(self, url):
                pass

            def fetch(self, url):
                return {'html': '', 'url': url}

        def verifier(row, html, url):
            now[0] = 241
            return dict(row, detail_evidence='Late official evidence')

        with patch.object(discovery.time, 'monotonic', side_effect=lambda: now[0]):
            result = discovery.run_discovery(self.config, {}, self.base, CHECKED, Client(),
                                            lambda *a: {'records': [row], 'next_pages': []}, verifier)
        self.assertEqual(result['events'], [])
        self.assertEqual(result['discovery']['status'], 'partial')
        self.assertIsNone(result['discovery']['catalogs'][0]['last_success_at'])
        self.assertIn('時間上限', result['discovery']['candidates'][0]['reason'])

    def test_runtime_deadline_bounds_dns_wait_without_sending_http(self):
        release, started = threading.Event(), threading.Event()
        calls = []

        def resolver(*args, **kwargs):
            started.set()
            release.wait(1)
            return [(2, 1, 6, '', ('93.184.216.34', 443))]

        def transport(url, **kwargs):
            calls.append(url)
            return {'status': 200, 'headers': {}, 'body': b'User-agent: *\nAllow: /\n'}

        client = discovery_http.DiscoveryHTTP({'www.chanchao.com.tw'}, resolver=resolver,
                                             transport=transport)
        client.deadline = time.monotonic() + 0.04
        began = time.monotonic()
        try:
            with self.assertRaisesRegex(ValueError, '時間上限'):
                client.fetch(self.catalog['url'])
            self.assertLess(time.monotonic() - began, 0.5)
            self.assertTrue(started.is_set())
            self.assertEqual(calls, [])
        finally:
            release.set()

    def test_runtime_deadline_caps_curl_and_subprocess_wait(self):
        public = lambda *a, **k: [(2, 1, 6, '', ('93.184.216.34', 443))]
        client = discovery_http.DiscoveryHTTP({'www.chanchao.com.tw'}, resolver=public)
        client.deadline = time.monotonic() + 2.5
        captured = []

        def run(args, **kwargs):
            captured.append((args, kwargs))
            raise subprocess.TimeoutExpired(args, kwargs['timeout'])

        with patch.object(discovery_http.subprocess, 'run', side_effect=run):
            with self.assertRaises(OSError):
                client.fetch(self.catalog['url'])
        args, kwargs = captured[0]
        self.assertLessEqual(kwargs['timeout'], 2.5)
        self.assertLessEqual(float(args[args.index('--max-time') + 1]), 2.5)
        self.assertLessEqual(float(args[args.index('--connect-timeout') + 1]), 2.5)

    def test_runtime_deadline_redirect_timeout_keeps_honest_candidate_reason(self):
        now, calls = [0.0], []
        row = catalogs.parse_catalog(fixture('chanchao_taiwan'), self.catalog, self.catalog['url'])['records'][0]
        public = lambda *a, **k: [(2, 1, 6, '', ('93.184.216.34', 443))]
        self.config['max_runtime_seconds'] = 5

        def transport(url, timeout=None, *, resolved_ips):
            calls.append((url, timeout))
            if url.endswith('/late'):
                assert timeout is not None
                now[0] += timeout
                raise OSError('官方名錄請求逾時')
            now[0] += 1
            if 'expoDetail.asp?' in url:
                return {'status': 302, 'headers': {'location': '/late'}, 'body': b''}
            return {'status': 200, 'headers': {}, 'body': b'User-agent: *\nAllow: /\n'}

        client = discovery_http.DiscoveryHTTP({'www.chanchao.com.tw'}, resolver=public, transport=transport)
        with patch.object(discovery.time, 'monotonic', side_effect=lambda: now[0]):
            result = discovery.run_discovery(self.config, {}, self.base, CHECKED, client,
                                            lambda *a: {'records': [row], 'next_pages': []},
                                            lambda row, *a: dict(row, detail_evidence='Official evidence'))
        self.assertEqual(now[0], 5)
        self.assertEqual(len(calls), 4)
        self.assertEqual(calls[-1][1], 2)
        self.assertEqual(result['events'], [])
        self.assertEqual(result['discovery']['status'], 'partial')
        self.assertIn('時間上限', result['discovery']['candidates'][0]['reason'])


    def test_historical_edition_follows_source_health_without_reverification(self):
        year = ['2027']

        class Client:
            def grant_host(self, url):
                pass

            def fetch(self, url):
                name = 'chanchao_taiwan' if 'expo.asp?' in url else 'chanchao_detail'
                return {'url': url, 'html': fixture(name).replace('2027', year[0])}

        client = Client()
        first = discovery.run_discovery(self.config, {}, self.base, CHECKED, client)
        self.assertEqual(len(first['events']), 1)
        year[0] = '2028'
        second_checked = '2027-12-01T00:00:00Z'
        second = discovery.run_discovery(self.config, first, self.base, second_checked, client)
        self.assertEqual(len(second['events']), 2)
        self.assertEqual(len(second['sources']), 1)
        old, current = second['events']
        self.assertEqual(old['source_status'], 'ok')
        self.assertEqual(old['last_verified_at'], first['events'][0]['last_verified_at'])
        self.assertEqual(old['first_seen_at'], first['events'][0]['first_seen_at'])
        self.assertEqual(current['last_verified_at'], second_checked)
        self.assertEqual(second['sources'][0]['status'], 'ok')
        self.assertEqual(second['sources'][0]['event_count'], 2)

        def offline(url):
            raise OSError('本次來源真的無法查核')

        with patch.object(client, 'fetch', side_effect=offline):
            failed = discovery.run_discovery(self.config, second, self.base, '2027-12-08T00:00:00Z', client)
        self.assertEqual(failed['events'], [dict(event, source_status='error') for event in second['events']])
        self.assertEqual(failed['sources'][0]['status'], 'error')
        self.assertEqual(failed['sources'][0]['last_success_at'], second_checked)


if __name__ == '__main__':
    unittest.main()