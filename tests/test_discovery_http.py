"""探索用 HTTP 用戶端：每一跳都先查 robots，不對外發送真實測試請求。"""
import unittest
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
