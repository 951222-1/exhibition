"""探索用安全 HTTP：標準 curl 驗證憑證、有限跳轉、每一跳皆先驗 robots。"""
import ipaddress
import os
from pathlib import Path
import queue
import re
import socket
import subprocess
import tempfile
import threading
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

if __package__:
    from .discovery import canonical_url, require_public_url
else:
    from discovery import canonical_url, require_public_url

BOT = 'CareExhibitionDirectory'
USER_AGENT = f'{BOT}/1.0 (+https://github.com/951222-1/exhibition)'
MAX_BYTES = 4 * 1024 * 1024


def robots_rules(url, text):
    """Validate known REP records before the permissive parser infers permission.

    Empty/comment-only policies are valid. Unknown extensions fail closed: even
    a valid group cannot prove whether an unrecognized record adds restrictions.
    Reviewed Content-Signal metadata never grants REP access. This persistent
    search/reference index rejects incompatible purposes even in other groups
    rather than guessing which group's purpose metadata applies.
    """
    lines = text.removeprefix('\ufeff').splitlines()
    in_group = False
    group_has_access = False
    group_signal_keys = set()
    signal_needs_access = False
    policy_error = 'robots.txt 含未識別規則或無效 REP 上下文／值，無法確認擷取規則'
    for line in lines:
        record = line.partition('#')[0].strip()
        if not record:
            if not line.strip():
                if signal_needs_access:
                    raise ValueError(policy_error)
                in_group = False
                group_has_access = False
                group_signal_keys.clear()
            continue
        match = re.fullmatch(r'([A-Za-z][A-Za-z-]*)\s*:\s*([^<>]*)', record)
        if not match:
            raise ValueError('robots.txt 不是純文字規則（可能為 HTML 錯誤頁），無法確認擷取規則')
        name, value = match[1].lower(), match[2].strip()
        valid = False
        if name == 'user-agent':
            if signal_needs_access:
                raise ValueError(policy_error)
            # Only reviewed legacy crawler names extend REP product tokens.
            valid = (bool(re.fullmatch(r'\*|[A-Za-z_-]+', value))
                     or value in {'Screaming Frog SEO Spider', 'MJ12bot'})
            in_group = valid
            group_has_access = False
            group_signal_keys.clear()
        elif name in {'allow', 'disallow'}:
            valid = in_group and (not value or (value.startswith('/') and not re.search(r'\s', value)))
            if valid:
                group_has_access = True
                signal_needs_access = False
        elif name == 'content-signal':
            # search=no and non-reference use cannot authorize a durable index.
            signals = [item.strip() for item in value.split(',')]
            signal_keys = {item.partition('=')[0] for item in signals}
            valid = (in_group and all(re.fullmatch(r'(?:search=yes|ai-(?:train|input)=(?:yes|no)|use=reference)', item)
                                      for item in signals)
                     and len(signal_keys) == len(signals)
                     and not group_signal_keys.intersection(signal_keys))
            if valid:
                group_signal_keys.update(signal_keys)
                signal_needs_access = not group_has_access
        elif name == 'crawl-delay':
            valid = in_group and bool(re.fullmatch(r'\d+(?:\.\d+)?', value))
        elif name == 'request-rate':
            valid = in_group and bool(re.fullmatch(r'[1-9]\d*/[1-9]\d*', value))
        elif name == 'sitemap':
            parts = urlsplit(value)
            valid = (parts.scheme in {'http', 'https'} and bool(parts.hostname)
                     and not parts.username and not parts.password and not re.search(r'\s', value))
        elif name == 'host':
            valid = bool(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?::\d+)?', value))
        if not valid:
            raise ValueError(policy_error)
    if signal_needs_access:
        raise ValueError(policy_error)
    parser = RobotFileParser(url)
    parser.parse(lines)
    return parser


def _public_ips(resolved_ips):
    if not isinstance(resolved_ips, (tuple, list)) or not resolved_ips:
        raise ValueError('HTTP 請求缺少已查核的公開 IP 位址')
    checked = []
    for ip in resolved_ips:
        if not isinstance(ip, str) or '%' in ip:
            raise ValueError('HTTP 請求含無效 IP 位址')
        address = ipaddress.ip_address(ip)
        if (not address.is_global or address.is_multicast or address.is_reserved
                or (isinstance(address, ipaddress.IPv6Address) and address.is_site_local)):
            raise ValueError('HTTP 請求含非公開 IP 位址')
        checked.append(str(address))
    return tuple(checked)


def curl_response(url, timeout=None, resolved_ips=None):
    deadline = time.monotonic() + timeout if timeout is not None else None
    url = canonical_url(url)
    resolved_ips = _public_ips(resolved_ips)
    with tempfile.TemporaryDirectory(prefix='expo-http-', dir=os.environ.get('TMPDIR')) as directory:
        body_path, headers_path = Path(directory) / 'body', Path(directory) / 'headers'
        remaining = deadline - time.monotonic() if deadline is not None else 20
        if remaining <= 0:
            raise ValueError('已達本次探索時間上限，停止 HTTP 請求')
        # curlrc could enable redirects/insecure TLS; proxies resolve independently.
        args = ['curl', '--disable', '--noproxy', '*', '--silent', '--show-error', '--proto', '=https', '--connect-timeout', str(min(5, remaining)), '--max-time', str(min(15, remaining)),
                '--resolve', f"{urlsplit(url).hostname}:443:" + ','.join(
                    f'[{ip}]' if ':' in ip else ip for ip in resolved_ips),
                '--max-filesize', str(MAX_BYTES), '--user-agent', USER_AGENT,
                '--output', str(body_path), '--dump-header', str(headers_path), '--write-out', '%{http_code}', '--url', url]
        try:
            result = subprocess.run(args, capture_output=True, timeout=min(20, remaining), check=False)
        except subprocess.TimeoutExpired as error:
            raise OSError('官方名錄請求逾時') from error
        if result.returncode or not result.stdout.strip().isdigit():
            raise OSError(f'官方名錄 HTTP 傳輸失敗（curl 結束碼 {result.returncode}）')
        body = body_path.read_bytes() if body_path.exists() else b''
        if len(body) > MAX_BYTES:
            raise ValueError('官方名錄回應超過安全大小限制')
        blocks = re.split(rb'\r?\n\r?\n', headers_path.read_bytes())
        blocks = [block for block in blocks if block.startswith(b'HTTP/')]
        headers = {}
        for line in (blocks[-1].splitlines()[1:] if blocks else []):
            key, separator, value = line.partition(b':')
            if separator:
                headers[key.decode('ascii', errors='ignore').lower()] = value.decode('iso-8859-1').strip()
        return {'status': int(result.stdout.strip()), 'headers': headers, 'body': body}


class DiscoveryHTTP:
    """Injected transports accept (url, *, resolved_ips, timeout=None), without fallback."""

    def __init__(self, allowed_hosts, transport=None, resolver=None, max_redirects=4, max_requests=60):
        self.allowed_hosts = set(allowed_hosts)
        self.transport = transport or curl_response
        self.resolver = resolver
        self.max_redirects = max_redirects
        self.max_requests = max_requests
        self.robots = {}
        self.robot_errors = {}
        self.request_count = 0
        self.deadline: float | None = None

    def _remaining(self):
        if self.deadline is None:
            return None
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError('已達本次探索時間上限，保留上次資料或候選')
        return remaining

    def _resolve(self, host, port, **kwargs):
        lookup = self.resolver or socket.getaddrinfo
        if self.deadline is None:
            return lookup(host, port, **kwargs)
        self._remaining()
        result = queue.Queue(maxsize=1)

        def resolve():
            # Only DNS runs here, after canonical URL and host approval checks.
            # A late DNS result can never start a background HTTP request.
            try:
                result.put((lookup(host, port, **kwargs), None))
            except Exception as error:
                result.put((None, error))

        threading.Thread(target=resolve, daemon=True).start()
        try:
            addresses, error = result.get(timeout=self._remaining())
        except queue.Empty as error:
            raise ValueError('已達本次探索時間上限，停止等待 DNS') from error
        self._remaining()
        if error is not None:
            raise error
        return addresses

    def grant_host(self, url):
        """僅供已核定官方名錄的已核定主辦逐筆 Website 連結授信。"""
        safe = canonical_url(url)
        host = urlsplit(safe).hostname
        self._remaining()
        require_public_url(safe, {host}, self._resolve)
        self._remaining()
        self.allowed_hosts.add(host)

    def _rules(self, origin):
        if origin in self.robot_errors:
            raise ValueError(self.robot_errors[origin])
        if origin not in self.robots:
            try:
                response = self._request(origin + '/robots.txt', robots=True)
                if response['status'] in {404, 410}:
                    text = ''
                elif response['status'] == 200:
                    text = response['body'].decode('utf-8', errors='replace')
                else:
                    raise ValueError(f"robots.txt 無法查核（HTTP {response['status']}）")
                self.robots[origin] = robots_rules(origin + '/robots.txt', text)
            except (OSError, ValueError) as error:
                self.robot_errors[origin] = str(error)
                raise
        return self.robots[origin]

    def _request(self, url, robots=False, depth=0):
        self._remaining()
        if depth > self.max_redirects:
            raise ValueError('官方名錄跳轉次數超過限制')
        captured_ips = []

        def resolve(host, port, **kwargs):
            addresses = self._resolve(host, port, **kwargs)
            captured_ips.extend(entry[4][0] for entry in addresses)
            return addresses

        # Capture the exact DNS batch require_public_url checks; never look up again
        # between validation and transport. Each robots/page/redirect has its own batch.
        safe = require_public_url(url, self.allowed_hosts, resolve)
        resolved_ips = _public_ips(captured_ips)
        parts = urlsplit(safe)
        origin = f'https://{parts.netloc}'
        if not robots and not self._rules(origin).can_fetch(BOT, safe):
            raise ValueError('官方 robots.txt 不允許擷取此頁面')
        if self.request_count >= self.max_requests:
            raise ValueError('已達本次探索 HTTP 請求上限')
        remaining = self._remaining()
        self.request_count += 1
        try:
            response = self.transport(safe, resolved_ips=resolved_ips, timeout=remaining)
        except OSError:
            self._remaining()
            raise
        self._remaining()
        if response['status'] in {301, 302, 303, 307, 308}:
            location = response.get('headers', {}).get('location')
            if not location:
                raise ValueError('官方頁面跳轉缺少目的網址')
            target = canonical_url(urljoin(safe, location))
            target_host = urlsplit(target).hostname
            if target_host not in self.allowed_hosts:
                current_host = parts.hostname or ''
                if current_host.removeprefix('www.') == (target_host or '').removeprefix('www.'):
                    # A real redirect proves this www alias; target robots is still checked before its page.
                    self.grant_host(target)
                else:
                    raise ValueError('跳轉至未由官方名錄授信的其他網域，停止探索')
            if robots and (urlsplit(target).path != '/robots.txt' or urlsplit(target).query):
                raise ValueError('robots.txt 跳轉到非規則頁面，停止探索')
            return self._request(target, robots=robots, depth=depth + 1)
        return {**response, 'url': safe}

    def fetch(self, url):
        response = self._request(url)
        if response['status'] != 200:
            raise ValueError(f"官方頁面擷取失敗（HTTP {response['status']}）")
        content_type = response.get('headers', {}).get('content-type', '')
        if content_type and 'html' not in content_type.lower():
            raise ValueError('官方頁面不是 HTML，不作為展覽資料')
        return {'html': response['body'].decode('utf-8', errors='replace'), 'url': response['url']}
