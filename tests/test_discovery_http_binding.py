"""Offline DNS-rebinding regressions at the real curl command boundary."""
from pathlib import Path
import socket
import subprocess
import unittest
from unittest.mock import patch

from scripts import discovery_http


HOST = 'organizer.example.org'
PUBLIC = '93.184.216.34'


def addresses(*ips):
    return [(socket.AF_INET6 if ':' in ip else socket.AF_INET,
             socket.SOCK_STREAM, socket.IPPROTO_TCP, '', (ip, 443)) for ip in ips]


class CurlBindingTests(unittest.TestCase):
    def setUp(self):
        self.commands = []
        self.connections = []
        self.responses = {}

    def curl(self, args, **kwargs):
        """Model a second DNS answer turning private unless curl is pinned."""
        self.commands.append((args, kwargs))
        pin = args[args.index('--resolve') + 1] if '--resolve' in args else None
        self.connections.append(pin or '127.0.0.1')
        url = args[args.index('--url') + 1]
        body = b'User-agent: *\nAllow: /\n' if url.endswith('/robots.txt') else b'<html>official</html>'
        status, headers, body = self.responses.get(url, (200, {}, body))
        Path(args[args.index('--output') + 1]).write_bytes(body)
        raw_headers = f'HTTP/1.1 {status} Response\r\n' + ''.join(
            f'{name}: {value}\r\n' for name, value in headers.items()) + '\r\n'
        Path(args[args.index('--dump-header') + 1]).write_bytes(raw_headers.encode('ascii'))
        return subprocess.CompletedProcess(args, 0, stdout=str(status).encode('ascii'), stderr=b'')

    def test_rebinding_cannot_change_checked_ipv4_for_robots_or_page(self):
        with patch.object(discovery_http.socket, 'getaddrinfo', return_value=addresses(PUBLIC)) as dns, \
                patch.object(discovery_http.subprocess, 'run', side_effect=self.curl):
            result = discovery_http.DiscoveryHTTP({HOST}).fetch(f'https://{HOST}/fair')
        self.assertEqual(result['html'], '<html>official</html>')
        self.assertEqual(self.connections, [f'{HOST}:443:{PUBLIC}'] * 2)
        self.assertEqual(dns.call_count, 2, 'Do not resolve a second batch in order to pin it')
        self.assertEqual([args[args.index('--url') + 1] for args, _ in self.commands],
                         [f'https://{HOST}/robots.txt', f'https://{HOST}/fair'])

    def test_checked_ipv6_and_all_ipv4_answers_are_pinned_without_dns_refresh(self):
        ipv6 = '2606:4700:4700::1111'
        answers = (PUBLIC, ipv6, '1.1.1.1')
        with patch.object(discovery_http.socket, 'getaddrinfo', return_value=addresses(*answers)) as dns, \
                patch.object(discovery_http.subprocess, 'run', side_effect=self.curl):
            discovery_http.DiscoveryHTTP({HOST}).fetch(f'https://{HOST}/fair')
        self.assertEqual(self.connections, [f'{HOST}:443:{PUBLIC},[{ipv6}],1.1.1.1'] * 2)
        self.assertEqual(dns.call_count, 2)

    def test_proxy_and_curlrc_cannot_bypass_binding_or_tls_verification(self):
        with patch.object(discovery_http.socket, 'getaddrinfo', return_value=addresses(PUBLIC)), \
                patch.object(discovery_http.subprocess, 'run', side_effect=self.curl), \
                patch.dict(discovery_http.os.environ, {'HTTPS_PROXY': 'http://proxy.invalid:8888',
                                                       'ALL_PROXY': 'http://proxy.invalid:8888'}):
            discovery_http.DiscoveryHTTP({HOST}).fetch(f'https://{HOST}/fair')
        for args, _ in self.commands:
            self.assertEqual(args[1], '--disable', 'Ignore curlrc before processing other options')
            self.assertIn('--noproxy', args)
            self.assertEqual(args[args.index('--noproxy') + 1], '*')
            self.assertNotIn('-k', args)
            self.assertNotIn('--insecure', args)
            self.assertNotIn('--location', args)
            self.assertNotIn('-L', args)
            self.assertEqual(args[args.index('--proto') + 1], '=https')

    def test_raw_curl_fails_closed_for_missing_malformed_or_nonpublic_ips(self):
        invalid = [None, (), [], PUBLIC, {PUBLIC}, {PUBLIC: True}, 123,
                   ('127.0.0.1',), ('10.0.0.1',), ('169.254.169.254',), ('0.0.0.0',),
                   ('::1',), ('fc00::1',), ('fe80::1',), ('::',), ('::ffff:127.0.0.1',),
                   ('224.0.0.1',), ('ff0e::1',), ('2606:4700:4700::1111%eth0',),
                   (PUBLIC, '127.0.0.1'), (PUBLIC, 'not-an-ip'), (PUBLIC, None),
                   (PUBLIC + ',127.0.0.1',), ('[2606:4700:4700::1111]',)]
        with patch.object(discovery_http.subprocess, 'run', side_effect=self.curl) as run:
            for ips in invalid:
                with self.subTest(ips=ips):
                    try:
                        discovery_http.curl_response(f'https://{HOST}/fair', resolved_ips=ips)
                    except ValueError:
                        pass
                    except Exception as error:
                        self.fail(f'Expected fail-closed ValueError, not {type(error).__name__}')
                    else:
                        self.fail('Unvalidated address batch reached curl')
            run.assert_not_called()

    def test_injected_transport_cannot_receive_nonpublic_or_scoped_ip_batches(self):
        for ip in ('224.0.0.1', 'ff0e::1', '2606:4700:4700::1111%eth0'):
            calls = []

            def transport(url, **kwargs):
                calls.append((url, kwargs))
                return {'status': 200, 'headers': {}, 'body': b'User-agent: *\nAllow: /\n'}

            client = discovery_http.DiscoveryHTTP({HOST}, transport=transport,
                                                   resolver=lambda *a, **k: addresses(PUBLIC, ip))
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                client.fetch(f'https://{HOST}/fair')
            self.assertEqual(calls, [])

    def test_raw_curl_rejects_urls_whose_destination_could_escape_port_443_pin(self):
        urls = [f'https://{HOST}:8443/fair', f'http://{HOST}/fair',
                f'https://user:secret@{HOST}/fair', 'https://127.0.0.1/fair',
                'https://[2606:4700:4700::1111]/fair', f'https://{HOST}/a\n--insecure']
        with patch.object(discovery_http.subprocess, 'run', side_effect=self.curl) as run:
            for url in urls:
                with self.subTest(url=url), self.assertRaises(ValueError):
                    discovery_http.curl_response(url, resolved_ips=(PUBLIC,))
            run.assert_not_called()


    def test_robots_redirect_and_page_redirect_each_bind_their_own_dns_batch(self):
        target = 'target.example.org'
        ipv6 = '2606:4700:4700::1111'
        self.responses = {
            f'https://{HOST}/robots.txt': (302, {'Location': f'https://{target}/robots.txt'}, b''),
            f'https://{HOST}/fair': (302, {'Location': f'https://{target}/final'}, b''),
        }
        batches = [addresses(PUBLIC), addresses('1.1.1.1'), addresses(ipv6),
                   addresses('8.8.8.8'), addresses('9.9.9.9')]
        with patch.object(discovery_http.socket, 'getaddrinfo', side_effect=batches) as dns, \
                patch.object(discovery_http.subprocess, 'run', side_effect=self.curl):
            result = discovery_http.DiscoveryHTTP({HOST, target}).fetch(f'https://{HOST}/fair')
        self.assertEqual(result['url'], f'https://{target}/final')
        self.assertEqual(dns.call_count, 5)
        self.assertEqual(list(zip([args[args.index('--url') + 1] for args, _ in self.commands],
                                  self.connections)), [
            (f'https://{HOST}/robots.txt', f'{HOST}:443:1.1.1.1'),
            (f'https://{target}/robots.txt', f'{target}:443:[{ipv6}]'),
            (f'https://{HOST}/fair', f'{HOST}:443:{PUBLIC}'),
            (f'https://{target}/robots.txt', f'{target}:443:9.9.9.9'),
            (f'https://{target}/final', f'{target}:443:8.8.8.8'),
        ])

    def test_private_or_mixed_dns_batches_never_reach_curl(self):
        for ips in ((), ('127.0.0.1',), ('::1',), (PUBLIC, '10.0.0.1'),
                    (PUBLIC, 'fc00::1'), ('not-an-ip',)):
            with self.subTest(ips=ips), \
                    patch.object(discovery_http.subprocess, 'run') as run:
                client = discovery_http.DiscoveryHTTP({HOST}, resolver=lambda *a, **k: addresses(*ips))
                with self.assertRaises(ValueError):
                    client.fetch(f'https://{HOST}/fair')
                run.assert_not_called()

    def test_private_dns_after_public_page_redirect_never_starts_target_http(self):
        target = 'target.example.org'
        self.responses[f'https://{HOST}/fair'] = (302, {'Location': f'https://{target}/final'}, b'')
        batches = [addresses(PUBLIC), addresses(PUBLIC), addresses('127.0.0.1')]
        with patch.object(discovery_http.socket, 'getaddrinfo', side_effect=batches), \
                patch.object(discovery_http.subprocess, 'run', side_effect=self.curl):
            with self.assertRaises(ValueError):
                discovery_http.DiscoveryHTTP({HOST, target}).fetch(f'https://{HOST}/fair')
        self.assertEqual(len(self.commands), 2)
        self.assertTrue(all(args[args.index('--url') + 1].startswith(f'https://{HOST}/')
                            for args, _ in self.commands))

    def test_transport_typeerror_never_retries_or_falls_back_to_unbound_curl(self):
        calls = []

        def transport(url, *, resolved_ips, timeout=None):
            calls.append((url, resolved_ips, timeout))
            raise TypeError('Transport implementation failed')

        with patch.object(discovery_http.subprocess, 'run') as run:
            client = discovery_http.DiscoveryHTTP({HOST}, transport=transport,
                                                   resolver=lambda *a, **k: addresses(PUBLIC))
            with self.assertRaisesRegex(TypeError, 'implementation failed'):
                client.fetch(f'https://{HOST}/fair')
            run.assert_not_called()
        self.assertEqual(calls, [(f'https://{HOST}/robots.txt', (PUBLIC,), None)])

    def test_default_request_budget_remains_60_including_robots_and_redirects(self):
        calls = []

        def transport(url, *, resolved_ips, timeout=None):
            calls.append((url, resolved_ips))
            return ({'status': 200, 'headers': {}, 'body': b'User-agent: *\nAllow: /\n'}
                    if url.endswith('/robots.txt') else
                    {'status': 302, 'headers': {'location': '/fair'}, 'body': b''})

        client = discovery_http.DiscoveryHTTP({HOST}, transport=transport, max_redirects=100,
                                               resolver=lambda *a, **k: addresses(PUBLIC))
        with self.assertRaisesRegex(ValueError, 'HTTP.*上限'):
            client.fetch(f'https://{HOST}/fair')
        self.assertEqual(client.request_count, 60)
        self.assertEqual(len(calls), 60)
        self.assertEqual(calls[0], (f'https://{HOST}/robots.txt', (PUBLIC,)))
        self.assertTrue(all(ips == (PUBLIC,) for _, ips in calls))

    def test_raw_curl_validation_time_is_charged_to_remaining_deadline(self):
        now = [0.0]
        canonical = discovery_http.canonical_url

        def slow_canonical(url):
            now[0] += 2
            return canonical(url)

        with patch.object(discovery_http.time, 'monotonic', side_effect=lambda: now[0]), \
                patch.object(discovery_http, 'canonical_url', side_effect=slow_canonical), \
                patch.object(discovery_http.subprocess, 'run', side_effect=self.curl):
            discovery_http.curl_response(f'https://{HOST}/fair', resolved_ips=(PUBLIC,), timeout=2.5)
        args, kwargs = self.commands[0]
        self.assertLessEqual(kwargs['timeout'], 0.5)
        self.assertLessEqual(float(args[args.index('--max-time') + 1]), 0.5)
        self.assertLessEqual(float(args[args.index('--connect-timeout') + 1]), 0.5)

    def test_site_local_reserved_and_translation_ipv6_are_not_public_destinations(self):
        for ip in ('fec0::1', '4000::1', '64:ff9b::7f00:1'):
            with self.subTest(ip=ip), \
                    patch.object(discovery_http.subprocess, 'run', side_effect=self.curl) as run:
                with self.assertRaises(ValueError):
                    discovery_http.curl_response(f'https://{HOST}/fair', resolved_ips=(ip,))
                client = discovery_http.DiscoveryHTTP({HOST}, resolver=lambda *a, **k: addresses(ip))
                with self.assertRaises(ValueError):
                    client.fetch(f'https://{HOST}/fair')
                run.assert_not_called()

    def test_raw_curl_omitted_address_batch_is_rejected_before_subprocess(self):
        with patch.object(discovery_http.subprocess, 'run') as run:
            with self.assertRaises(ValueError):
                discovery_http.curl_response(f'https://{HOST}/fair')
            run.assert_not_called()


if __name__ == '__main__':
    unittest.main()