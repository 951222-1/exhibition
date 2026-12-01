"""有限額、尊重 robots 的官方名錄探索；不使用搜尋 API。"""
import hashlib
import ipaddress
from datetime import date
from html.parser import HTMLParser
import re
import time
from collections import deque
import socket
from urllib.request import HTTPRedirectHandler, build_opener
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit


TRACKING_KEYS = {'gclid', 'fbclid', 'msclkid', 'mc_cid', 'mc_eid'}


def canonical_url(value, base=None):
    if not isinstance(value, str) or not value or re.search(r'[\x00-\x20\\]', value):
        raise ValueError('探索連結格式不正確')
    candidate = urljoin(base, value) if base else value
    try:
        parts = urlsplit(candidate)
        host = parts.hostname or ''
        port = parts.port
    except ValueError as error:
        raise ValueError('探索連結格式不正確') from error
    if parts.scheme != 'https' or not host or parts.username or parts.password or port not in {None, 443}:
        raise ValueError('只探索無帳密、標準連接埠的 HTTPS 官方頁')
    if not re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?', host) or '.' not in host or host.endswith(('.local', '.localhost', '.internal')):
        raise ValueError('探索連結必須使用公開網域')
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError('探索連結不接受 IP 位址')
    if re.search(r'%(?![0-9A-Fa-f]{2})', parts.path + parts.query):
        raise ValueError('探索連結含無效百分比編碼')
    query = [(key, val) for key, val in parse_qsl(parts.query, keep_blank_values=True)
             if not key.casefold().startswith('utm_') and key.casefold() not in TRACKING_KEYS]
    return urlunsplit(('https', host.lower(), parts.path or '/', urlencode(query), ''))


def require_public_url(url, allowed_hosts, resolver=None):
    canonical = canonical_url(url)
    host = urlsplit(canonical).hostname
    if host not in allowed_hosts:
        raise ValueError('尚未核定的官方網域，僅保留候選，不發出請求')
    lookup = resolver or socket.getaddrinfo
    addresses = lookup(host, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(entry[4][0]).is_global for entry in addresses):
        raise ValueError('官方網域解析到非公開位址，停止擷取')
    return canonical


class OfficialRedirects(HTTPRedirectHandler):
    def __init__(self, allowed_hosts, resolver=None):
        self.allowed_hosts = set(allowed_hosts)
        self.resolver = resolver

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe = require_public_url(newurl, self.allowed_hosts, self.resolver)
        return super().redirect_request(req, fp, code, msg, headers, safe)


class LinkReader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.href = None
        self.text = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style', 'noscript'}:
            self.hidden += 1
        if tag == 'a' and not self.hidden:
            self.href = dict(attrs).get('href')
            self.text = []

    def handle_endtag(self, tag):
        if tag in {'script', 'style', 'noscript'}:
            self.hidden = max(0, self.hidden - 1)
        if tag == 'a' and self.href is not None and not self.hidden:
            self.links.append((self.href, re.sub(r'\s+', ' ', ' '.join(self.text)).strip()))
            self.href = None
            self.text = []

    def handle_data(self, data):
        if self.href is not None and not self.hidden:
            self.text.append(data)


def extract_links(html, base, limit=200):
    parser = LinkReader()
    parser.feed(html)
    seen = set()
    result = []
    for href, anchor in parser.links:
        try:
            url = canonical_url(href, base)
        except ValueError:
            continue
        if url in seen or re.search(r'\.(?:pdf|png|jpe?g|gif|svg|zip|docx?|xlsx?|pptx?|mp4)$', urlsplit(url).path, re.I):
            continue
        seen.add(url)
        result.append({'url': url, 'anchor': anchor[:240]})
        if len(result) >= limit:
            break
    return result


def series_key(record):
    name = re.sub(r'20\d{2}', '', record['name']).casefold()
    name = re.sub(r'\W+', '', name)
    return '|'.join([name, record['country_code'], record['city'].casefold().strip()])


def event_from_record(record, checked_at):
    start, end = date.fromisoformat(record['start_date']), date.fromisoformat(record['end_date'])
    if end < start or (end - start).days > 31:
        raise ValueError('新展覽展期不正確或超過31天，保留候選')
    if not record.get('topics') or not set(record['topics']) <= {'輔具','長照','遠距醫療','智慧醫療'}:
        raise ValueError('新展覽缺少可確認的相關主題')
    for field in ('name','country','country_code','city','venue','timezone','organizer','date_evidence','detail_evidence'):
        if not isinstance(record.get(field), str) or not record[field].strip():
            raise ValueError('新展覽缺少必要的官方欄位：' + field)
    source_id = 'catalog-' + hashlib.sha256(series_key(record).encode('utf-8')).hexdigest()[:12]
    return {
        'id': source_id + '-' + record['start_date'][:4], 'source_id': source_id,
        'title': record['name'], 'title_original': record['name'],
        'start_date': record['start_date'], 'end_date': record['end_date'],
        'timezone': record['timezone'], 'country': record['country'], 'country_code': record['country_code'],
        'city': record['city'], 'venue': record['venue'], 'topics': list(record['topics']),
        'summary': '由官方主辦名錄發現，並比對展覽官網的展期與場館。',
        'official_url': canonical_url(record['official_url']), 'source_url': canonical_url(record['catalog_url']),
        'organizer': record['organizer'],
        'date_evidence': record['date_evidence'] + '；' + ' | '.join(record['detail_evidence'].split(' | ')[:2]),
        'topic_evidence': '官方名錄分類：' + '、'.join(record['topics']), 'origin': 'official_catalog', 'catalog_id': record['catalog_id'],
        'first_seen_at': checked_at, 'last_verified_at': checked_at, 'source_status': 'ok'
    }


def matches_base(record, base_events):
    candidate = urlsplit(canonical_url(record['official_url']))
    for event in base_events:
        if any(event.get(field) != record.get(field) for field in ('country_code', 'city', 'start_date', 'end_date')):
            continue
        venue = re.sub(r'\W+', '', record['venue']).replace('台', '臺').casefold()
        current_venue = re.sub(r'\W+', '', event['venue']).replace('台', '臺').casefold()
        if not venue or not current_venue:
            continue
        if venue != current_venue:
            shorter, longer = sorted((venue, current_venue), key=len)
            if not longer.startswith(shorter) or not re.fullmatch(r'b?\d+(?:樓|f)', longer[len(shorter):]):
                continue
        current = urlsplit(canonical_url(event['official_url']))
        if current.hostname != candidate.hostname:
            continue
        if (current.path.rstrip('/'), current.query) == (candidate.path.rstrip('/'), candidate.query):
            return True
        left = re.sub(r'/(?:visitor\.asp|about\.html)$', '', current.path.rstrip('/'), flags=re.I).casefold()
        right = re.sub(r'/(?:visitor\.asp|about\.html)$', '', candidate.path.rstrip('/'), flags=re.I).casefold()
        if left and right and left == right and current.query == candidate.query:
            return True
    return False


def run_discovery(config, previous, base, checked_at, client, parser=None, verifier=None):
    if parser is None or verifier is None:
        if __package__:
            from .catalogs import parse_catalog, verify_detail
        else:
            from catalogs import parse_catalog, verify_detail
        parser = parser or parse_catalog
        verifier = verifier or verify_detail
    deadline = time.monotonic() + config.get('max_runtime_seconds',240)
    client.deadline = deadline

    def check_deadline():
        if time.monotonic() >= deadline:
            raise ValueError('已達本次探索時間上限，保留上次資料或候選')

    payload = dict(base)
    prior_events = {e['id']: dict(e) for e in previous.get('events', []) if e.get('origin') == 'official_catalog'}
    prior_sources = {s['id']: dict(s) for s in previous.get('sources', []) if s.get('origin') == 'official_catalog'}
    prior_reports = {s['id']: s for s in previous.get('discovery', {}).get('catalogs', [])}
    events = {e['id']: dict(e) for e in base['events']}
    sources = {s['id']: dict(s) for s in base['sources']}
    for event in prior_events.values():
        events[event['id']] = {**event, 'source_status':'error'}
    for source in prior_sources.values():
        sources[source['id']] = {**source, 'status':'error', 'last_attempt_at':checked_at,
                                'error':'本次未在官方名錄完整驗證，保留上次資料'}
    reports = []
    candidates = []
    new_events = 0
    catalog_pages = 0
    detail_attempts = 0
    seen_records = set()
    for catalog in config['catalogs']:
        report = {'id':catalog['id'], 'name':catalog['name'], 'url':catalog['url'],
                  'status':'error', 'last_attempt_at':checked_at,
                  'last_success_at':prior_reports.get(catalog['id'], {}).get('last_success_at'),
                  'pages_checked':0, 'records_found':0, 'verified_events':0, 'errors':[]}
        records = []
        queue, visited = deque([catalog['url']]), set()
        seed = urlsplit(catalog['url'])
        while queue:
            if time.monotonic() >= deadline:
                report['errors'].append('已達本次探索時間上限，保留上次資料')
                break
            url = queue.popleft()
            key_parts = urlsplit(canonical_url(url))
            key = (key_parts.netloc, key_parts.path, tuple(sorted(parse_qsl(key_parts.query, keep_blank_values=True))))
            if key in visited:
                continue
            if catalog_pages >= config.get('max_catalog_pages',12):
                report['errors'].append('已達本次名錄頁數上限，未宣稱完整掃描')
                break
            visited.add(key)
            catalog_pages += 1
            try:
                if key_parts.hostname != seed.hostname or key_parts.path != seed.path:
                    raise ValueError('名錄分頁不在核定的官方目錄路徑，停止此連結')
                page = client.fetch(url)
                check_deadline()
                parsed = parser(page['html'], catalog, page['url'])
                check_deadline()
                report['errors'].extend(parsed.get('errors', []))
                candidates.extend(dict(candidate, catalog_id=catalog['id'], last_seen_at=checked_at,
                                       status='pending') for candidate in parsed.get('candidates', []))
                if parsed.get('recognized', True) is not True:
                    raise ValueError('官方名錄格式或國別驗證失敗，不將空結果當作成功')
                report['pages_checked'] += 1
                records.extend(parsed['records'])
                queue.extend(parsed['next_pages'])
            except (OSError, ValueError, KeyError) as error:
                report['errors'].append(str(error)[:240])
        report['records_found'] = len(records)
        groups = {}
        for record in records:
            group = (series_key(record), record['start_date'][:4])
            groups.setdefault(group, set()).add((record['start_date'], record['end_date'], record['venue'], canonical_url(record['official_url'])))
        for record in records:
            try:
                if record['end_date'] < checked_at[:10]:
                    continue
                if len(groups[(series_key(record), record['start_date'][:4])]) != 1:
                    raise ValueError('同一展覽同年度在官方名錄出現矛盾日期或場館，不自動上架')
                record_key = (series_key(record), record['start_date'], record['end_date'], canonical_url(record['official_url']))
                if record_key in seen_records or matches_base(record, base['events']):
                    continue
                seen_records.add(record_key)
                if record.get('approved_organizer') is not True:
                    raise ValueError('主辦單位未通過核定，不自動授信新網站')
                if time.monotonic() >= deadline:
                    raise ValueError('已達本次探索時間上限，保留候選')
                if detail_attempts >= config.get('max_detail_pages',8):
                    raise ValueError('已達本次新展覽官網驗證上限，保留候選')
                detail_attempts += 1
                client.grant_host(record['official_url'])
                detail = client.fetch(record['detail_url'])
                check_deadline()
                verified = verifier(record, detail['html'], detail['url'])
                check_deadline()
                event = event_from_record(verified, checked_at)
                check_deadline()
                if event['id'] in prior_events:
                    event['first_seen_at'] = prior_events[event['id']]['first_seen_at']
                else:
                    new_events += 1
                events[event['id']] = event
                sources[event['source_id']] = {
                    'id':event['source_id'], 'name':record['name'], 'url':record['official_url'],
                    'status':'ok', 'last_attempt_at':checked_at, 'last_success_at':checked_at,
                    'error':None, 'event_count':1, 'origin':'official_catalog', 'catalog_id':catalog['id']
                }
                report['verified_events'] += 1
            except (OSError, ValueError, KeyError) as error:
                candidates.append({'title':record.get('name',''), 'url':record.get('official_url',''),
                                   'catalog_id':catalog['id'], 'last_seen_at':checked_at,
                                   'status':'pending', 'reason':str(error)[:240]})
        if time.monotonic() >= deadline and not any('時間上限' in error for error in report['errors']):
            report['errors'].append('已達本次探索時間上限，保留上次資料或候選')
        if not report['errors']:
            report.update(status='ok', last_success_at=checked_at)
        elif report['pages_checked']:
            report['status'] = 'partial'
        reports.append(report)
    for source in sources.values():
        source['event_count'] = sum(e['source_id'] == source['id'] for e in events.values())
    for event in events.values():
        if event.get('origin') == 'official_catalog':
            source = sources.get(event['source_id'])
            if source is not None and source['status'] == 'ok':
                event['source_status'] = 'ok'
    payload.update(events=sorted(events.values(), key=lambda e:(e['start_date'],e['id'])), sources=list(sources.values()))
    within_deadline = time.monotonic() < deadline
    payload['last_success_at'] = checked_at if within_deadline and any(s['status'] == 'ok' for s in payload['sources']) else previous.get('last_success_at', base.get('last_success_at'))
    payload['last_full_success_at'] = checked_at if within_deadline and payload['sources'] and all(s['status'] == 'ok' for s in payload['sources']) else previous.get('last_full_success_at')
    payload['discovery'] = {'generated_at':checked_at, 'status':'ok' if all(r['status']=='ok' for r in reports) else 'partial', 'catalogs':reports,
                            'new_events':new_events, 'candidates':candidates[:config.get('max_candidates',60)], 'mode':'official_catalogs',
                            'max_catalog_pages':config.get('max_catalog_pages',12),
                            'max_detail_pages':config.get('max_detail_pages',8),
                            'detail_attempts':detail_attempts}
    return payload
