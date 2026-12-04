"""探索用 HTTP 用戶端：每一跳都先查 robots，不對外發送真實測試請求。"""
import unittest
from urllib.robotparser import RobotFileParser
from scripts import discovery_http

PUBLIC = lambda *args, **kwargs: [(2, 1, 6, '', ('93.184.216.34', 443))]


class DiscoveryHTTPTests(unittest.TestCase):
    def test_robots_denial_never_requests_detail_and_redirect_checks_target_policy(self):
        calls = []
        responses = {
            'https://organizer.example.org/robots.txt': {'status':200, 'headers':{}, 'body':b'User-agent: *\nDisallow: /private\n'},
            'https://organizer.example.org/fair': {'status':302, 'headers':{'location':'/private/fair'}, 'body':b''},
        }
        def transport(url, *, resolved_ips, timeout=None):
            calls.append(url)
            return responses[url]
        client = discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC)
        with self.assertRaisesRegex(ValueError, 'robots'):
            client.fetch('https://organizer.example.org/fair')
        self.assertEqual(calls, ['https://organizer.example.org/robots.txt', 'https://organizer.example.org/fair'])
    def test_request_limit_stops_before_another_request(self):
        calls = []
        def transport(url, *, resolved_ips, timeout=None):
            calls.append(url)
            return {'status':200, 'headers':{}, 'body':b'User-agent: *\nAllow: /\n'}
        client = discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC, max_requests=1)
        with self.assertRaisesRegex(ValueError, '上限'):
            client.fetch('https://organizer.example.org/fair')
        self.assertEqual(len(calls), 1)

    def test_new_host_needs_explicit_catalog_grant_and_its_own_robots(self):
        calls = []
        def transport(url, *, resolved_ips, timeout=None):
            calls.append(url)
            return {'status':200, 'headers':{}, 'body': b'User-agent: *\nDisallow: /\n'}
        client = discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC)
        with self.assertRaises(ValueError):
            client.fetch('https://new-fair.example.org/')
        self.assertEqual(calls, [])
        client.grant_host('https://new-fair.example.org/')
        with self.assertRaisesRegex(ValueError, 'robots'):
            client.fetch('https://new-fair.example.org/')
        self.assertEqual(calls, ['https://new-fair.example.org/robots.txt'])

    def test_html_fragments_and_non_rules_robots_never_request_detail(self):
        for body in (b'<h1>Access denied</h1>', b'<div>Too Many Requests</div>',
                     b'<p>temporarily unavailable</p>', b'Too Many Requests',
                     b'User-agent: *\nAllow: /\n<section>maintenance</section>'):
            with self.subTest(body=body):
                calls = []
                def transport(url, *, resolved_ips, timeout=None):
                    calls.append(url)
                    return {'status': 200, 'headers': {}, 'body': body}
                client = discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC)
                for _ in range(2):
                    with self.assertRaisesRegex(ValueError, 'robots'):
                        client.fetch('https://organizer.example.org/fair')
                self.assertEqual(calls, ['https://organizer.example.org/robots.txt'])

    def test_plain_robots_comments_directives_and_status_policy_are_preserved(self):
        for status, body, allowed in (
            (200, b'# <h1>documentation only</h1>\nUser-agent: *\nAllow: /', True),
            (200, b'\xef\xbb\xbfUser-agent: *\nDisallow: /private\nSitemap: https://organizer.example.org/map.xml', True),
            (200, b'# comment-only rules\n', True), (200, b'', True),
            (200, b'Sitemap: https://organizer.example.org/map.xml\nHost: organizer.example.org', True),
            (200, b'User-agent: *\nCrawl-delay: 5\nRequest-rate: 2/10\nAllow: /', True),
            (200, b'User-agent: CareExhibitionDirectory\nDisallow:\n\nUser-agent: *\nDisallow: /', True),
            (200, b'User-agent: *\nDisallow: /', False),
            (404, b'<h1>not found</h1>', True), (410, b'', True),
            (403, b'', False), (429, b'', False),
        ):
            with self.subTest(status=status, body=body):
                calls = []
                def transport(url, *, resolved_ips, timeout=None):
                    calls.append(url)
                    if url.endswith('/robots.txt'):
                        return {'status': status, 'headers': {}, 'body': body}
                    return {'status': 200, 'headers': {'content-type': 'text/html'}, 'body': b'<p>fair</p>'}
                client = discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC)
                if allowed:
                    self.assertEqual(client.fetch('https://organizer.example.org/fair')['html'], '<p>fair</p>')
                else:
                    with self.assertRaisesRegex(ValueError, 'robots'):
                        client.fetch('https://organizer.example.org/fair')
                self.assertEqual(len(calls), 2 if allowed else 1)

    def test_robots_fragments_cannot_publish_or_advance_discovery_success(self):
        from scripts.discovery import run_discovery
        from scripts.update_events import refresh, validate_payload
        checked, later = '2026-12-04T00:00:00Z', '2026-12-11T00:00:00Z'
        catalog = {'id': 'official', 'name': '合成測試名錄', 'kind': 'messe',
                   'url': 'https://organizer.example.org/calendar'}
        config = {'catalogs': [catalog], 'max_runtime_seconds': 240}
        record = {
            'catalog_id': 'official', 'catalog_url': catalog['url'], 'name': 'Synthetic Care Fair',
            'start_date': '2027-03-18', 'end_date': '2027-03-20',
            'official_url': 'https://organizer.example.org/fair', 'detail_url': 'https://organizer.example.org/fair',
            'country': '臺灣', 'country_code': 'TW', 'city': '高雄', 'timezone': 'Asia/Taipei',
            'venue': 'Synthetic Hall', 'organizer': 'Synthetic Organizer', 'topics': ['長照'],
            'date_evidence': '2027-03-18–2027-03-20', 'detail_evidence': 'Synthetic official facts',
            'approved_organizer': True,
        }
        parser = lambda *args: {'records': [dict(record)], 'next_pages': []}
        verifier = lambda row, *args: row
        def client_for(robots, calls):
            def transport(url, *, resolved_ips, timeout=None):
                calls.append(url)
                return {'status': 200, 'headers': {}, 'body': robots if url.endswith('/robots.txt') else b'fixture'}
            return discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC)
        empty = refresh([], {}, checked, lambda _: None)
        previous = run_discovery(config, {}, empty, checked,
                                 client_for(b'User-agent: *\nAllow: /', []), parser, verifier)
        validate_payload(previous)
        self.assertEqual(len(previous['events']), 1)
        for robots in (b'<h1>Access denied</h1>', b'<div>Too Many Requests</div>',
                       b'Error: Access denied', b'Status: 429 Too Many Requests',
                       b'Gateway-Result: Backend unavailable', b'X-Policy: pending',
                       b'User-agent: *\nAllow: /\nX-Policy: restricted',
                       b'Allow: /', b'User-agent: \nAllow: /',
                       b'User-agent: *\nCrawl-delay: pending',
                       b'User-agent: *\nContent-Signal: search=yes,use=reference\nAllow: /\nError: Access denied',
                       b'User-agent: *\nContent-Signal: search=yes,use=reference\nAllow: /\nStatus: 429 Too Many Requests',
                       b'User-agent: *\nContent-Signal: search=yes,use=reference\nAllow: /\n<h1>Access denied</h1>',
                       b'User-agent: *\nContent-Signal: search=yes,use=reference\nAllow: /\nX-Policy: restricted',
                       b'User-agent: *\nContent-Signal: search=no,use=reference\nAllow: /',
                       b'User-agent: *\nContent-Signal: search=yes,use=immediate\nAllow: /',
                       b'User-agent: OtherBot\nContent-Signal: search=no\nAllow: /\n\nUser-agent: *\nAllow: /',
                       b'Sitemap: unavailable', b'Host: temporarily unavailable'):
            for old in ({}, previous):
                with self.subTest(robots=robots, prior=bool(old)):
                    calls = []
                    result = run_discovery(config, old, empty, later, client_for(robots, calls), parser, verifier)
                    validate_payload(result)
                    self.assertEqual(calls, ['https://organizer.example.org/robots.txt'])
                    self.assertEqual(result['events'], [dict(previous['events'][0], source_status='error')] if old else [])
                    self.assertEqual(result['last_success_at'], old.get('last_success_at'))
                    self.assertEqual(result['last_full_success_at'], old.get('last_full_success_at'))
                    report = result['discovery']['catalogs'][0]
                    self.assertEqual(report['status'], 'error')
                    self.assertEqual(report['last_success_at'], checked if old else None)
                    if old:
                        self.assertEqual(result['sources'][0]['status'], 'error')
                        self.assertEqual(result['sources'][0]['last_success_at'], checked)
                    else:
                        self.assertEqual(result['sources'], [])

    def test_reviewed_content_signals_preserve_rep_decisions(self):
        signals = ('ai-train=no, search=yes, ai-input=yes',
                   'search=yes,ai-train=no,use=reference',
                   'search=yes, ai-input=no, ai-train=yes')
        for signal in signals:
            for access, allowed in (('Allow: /', True), ('Disallow: /', False)):
                with self.subTest(signal=signal, access=access):
                    body = f'User-agent: *\nContent-Signal: {signal}\n{access}\n'
                    original = RobotFileParser()
                    original.parse(body.splitlines())
                    rules = discovery_http.robots_rules('https://organizer.example.org/robots.txt', body)
                    target = 'https://organizer.example.org/fair'
                    self.assertEqual(rules.can_fetch(discovery_http.BOT, target), allowed)
                    self.assertEqual(rules.can_fetch(discovery_http.BOT, target),
                                     original.can_fetch(discovery_http.BOT, target))
                    calls = []
                    def transport(url, *, resolved_ips, timeout=None):
                        calls.append(url)
                        return {'status': 200, 'headers': {},
                                'body': body.encode() if url.endswith('/robots.txt') else b'<p>fair</p>'}
                    client = discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC)
                    if allowed:
                        self.assertEqual(client.fetch(target)['html'], '<p>fair</p>')
                    else:
                        with self.assertRaisesRegex(ValueError, 'robots'):
                            client.fetch(target)
                    self.assertEqual(calls, ['https://organizer.example.org/robots.txt'] + ([target] if allowed else []))

    def test_reviewed_spaced_crawler_preserves_all_groups(self):
        body = ('User-agent: Screaming Frog SEO Spider\nDisallow: /crawler-only\n\n'
                'User-agent: CareExhibitionDirectory\nDisallow: /private\n\n'
                'User-agent: *\nDisallow: /other\n')
        original = RobotFileParser()
        original.parse(body.splitlines())
        rules = discovery_http.robots_rules('https://organizer.example.org/robots.txt', body)
        for bot in (discovery_http.BOT, 'Screaming Frog SEO Spider', 'OtherBot'):
            for path in ('/fair', '/private', '/crawler-only', '/other'):
                with self.subTest(bot=bot, path=path):
                    self.assertEqual(rules.can_fetch(bot, path), original.can_fetch(bot, path))
        self.assertFalse(rules.can_fetch(discovery_http.BOT, '/private'))
        self.assertFalse(rules.can_fetch('Screaming Frog SEO Spider', '/crawler-only'))
        self.assertFalse(rules.can_fetch('OtherBot', '/other'))

    def test_reviewed_alphanumeric_crawler_preserves_denial(self):
        body = 'User-agent: MJ12bot\nDisallow: /\n\nUser-agent: *\nDisallow: /private'
        rules = discovery_http.robots_rules('https://organizer.example.org/robots.txt', body)
        self.assertFalse(rules.can_fetch('MJ12bot', '/fair'))
        self.assertFalse(rules.can_fetch(discovery_http.BOT, '/private'))
        self.assertTrue(rules.can_fetch(discovery_http.BOT, '/fair'))

    def test_content_signal_requires_access_rule_in_same_group(self):
        for body in ('Content-Signal: search=yes',
                     'User-agent: *\nContent-Signal: search=yes',
                     'User-agent: *\nContent-Signal: search=yes\n\nUser-agent: OtherBot\nAllow: /',
                     'User-agent: *\nContent-Signal: search=yes\nUser-agent: OtherBot\nAllow: /',
                     'User-agent: OtherBot\nAllow: /\n\nUser-agent: *\nContent-Signal: search=yes',
                     'User-agent: *\n\nContent-Signal: search=yes\nAllow: /'):
            with self.subTest(body=body):
                with self.assertRaisesRegex(ValueError, 'robots'):
                    discovery_http.robots_rules('https://organizer.example.org/robots.txt', body)

    def test_unknown_or_malformed_content_signals_fail_closed(self):
        for signal in ('', 'unknown=yes', 'search=maybe', 'search=no', 'use=full', 'use=immediate',
                       'search=yes,ai-train=unknown', 'search=yes,use=unknown',
                       'search=yes,unknown=no', 'search=yes,search=no', 'search=yes,search=yes',
                       'Search=yes', 'search=YES', 'search=yes,', ',search=yes',
                       'search=yes,,ai-train=no', 'search=yes;ai-train=no',
                       'search=yes=Allow: /', '<p>search=yes</p>'):
            with self.subTest(signal=signal):
                body = f'User-agent: *\nContent-Signal: {signal}\nAllow: /'
                with self.assertRaisesRegex(ValueError, 'robots'):
                    discovery_http.robots_rules('https://organizer.example.org/robots.txt', body)

    def test_crossline_duplicate_content_signals_never_request_detail(self):
        for first, second in (('search=yes', 'search=yes'),
                              ('search=yes,ai-input=no', 'ai-input=yes'),
                              ('ai-train=yes', 'ai-train=no'),
                              ('use=reference', 'use=reference')):
            for separator in ('\n', '\n# comment is not a group boundary\n',
                              '\n \t# whitespace comment\n', '\nAllow: /\n'):
                with self.subTest(first=first, second=second, separator=separator):
                    body = f'User-agent: *\nContent-Signal: {first}{separator}Content-Signal: {second}\nAllow: /'
                    calls = []
                    def transport(url, *, resolved_ips, timeout=None):
                        calls.append(url)
                        return {'status': 200, 'headers': {},
                                'body': body.encode() if url.endswith('/robots.txt') else b'<p>fair</p>'}
                    client = discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC)
                    for _ in range(2):
                        with self.assertRaisesRegex(ValueError, 'robots'):
                            client.fetch('https://organizer.example.org/fair')
                    self.assertEqual(calls, ['https://organizer.example.org/robots.txt'])

    def test_crossline_distinct_content_signal_keys_preserve_rep_decisions(self):
        for separator in ('\n', '\n# comment is not a group boundary\n', '\nCrawl-delay: 1\n'):
            for access, allowed in (('Allow: /', True), ('Disallow: /', False)):
                with self.subTest(separator=separator, access=access):
                    body = (f'User-agent: *\nContent-Signal: search=yes{separator}'
                            f'Content-Signal: ai-input=no,ai-train=no,use=reference\n{access}')
                    calls = []
                    def transport(url, *, resolved_ips, timeout=None):
                        calls.append(url)
                        return {'status': 200, 'headers': {},
                                'body': body.encode() if url.endswith('/robots.txt') else b'<p>fair</p>'}
                    client = discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC)
                    target = 'https://organizer.example.org/fair'
                    if allowed:
                        self.assertEqual(client.fetch(target)['html'], '<p>fair</p>')
                    else:
                        with self.assertRaisesRegex(ValueError, 'robots'):
                            client.fetch(target)
                    self.assertEqual(calls, ['https://organizer.example.org/robots.txt'] + ([target] if allowed else []))

    def test_content_signal_keys_reset_between_groups(self):
        for boundary in ('\n', '\n\n', '\n \t\n'):
            with self.subTest(boundary=boundary):
                body = ('User-agent: OtherBot\nContent-Signal: search=yes,ai-input=no\nAllow: /'
                        f'{boundary}User-agent: *\nContent-Signal: search=yes,ai-input=yes\nAllow: /')
                calls = []
                def transport(url, *, resolved_ips, timeout=None):
                    calls.append(url)
                    return {'status': 200, 'headers': {},
                            'body': body.encode() if url.endswith('/robots.txt') else b'<p>fair</p>'}
                client = discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC)
                target = 'https://organizer.example.org/fair'
                self.assertEqual(client.fetch(target)['html'], '<p>fair</p>')
                self.assertEqual(calls, ['https://organizer.example.org/robots.txt', target])

    def test_unreviewed_spaced_crawler_names_fail_closed(self):
        for crawler in ('Unknown Crawler', 'Screaming Frog SEO Spider Error: unavailable',
                        'Screaming Frog SEO Spider/1.0', 'Screaming\tFrog SEO Spider',
                        'Screaming  Frog SEO Spider', '<p>Screaming Frog SEO Spider</p>'):
            with self.subTest(crawler=crawler):
                with self.assertRaisesRegex(ValueError, 'robots'):
                    discovery_http.robots_rules('https://organizer.example.org/robots.txt',
                                                f'User-agent: {crawler}\nAllow: /')

    def test_fake_200_robots_and_untrusted_redirects_are_rejected(self):
        for robots, detail in [
            (b'<html>404</html>', {'status':200, 'headers':{}, 'body':b'bad'}),
            (b'User-agent: *\nAllow: /\n', {'status':302, 'headers':{'location':'https://evil.example.org/'}, 'body':b''}),
        ]:
            def transport(url, *, resolved_ips, timeout=None):
                return {'status':200, 'headers':{}, 'body':robots} if url.endswith('robots.txt') else detail
            client = discovery_http.DiscoveryHTTP({'organizer.example.org'}, transport=transport, resolver=PUBLIC)
            with self.assertRaises(ValueError):
                client.fetch('https://organizer.example.org/fair')


if __name__ == '__main__':
    unittest.main()
