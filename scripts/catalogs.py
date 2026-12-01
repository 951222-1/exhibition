"""Offline, bounded official catalog parsers; never performs network requests."""
from datetime import date
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit
import re

if __package__:
    from .discovery import canonical_url
else:
    from discovery import canonical_url


class _Node:
    def __init__(self, tag, attrs=(), parent=None):
        self.tag, self.attrs, self.parent = tag, dict(attrs), parent
        self.children = []

    def all(self, tag=None):
        for child in self.children:
            if isinstance(child, _Node):
                if tag is None or child.tag == tag:
                    yield child
                yield from child.all(tag)

    def text(self):
        if self.tag in {'script', 'style', 'noscript'}:
            return ''
        return re.sub(r'\s+', ' ', ' '.join(c.text() if isinstance(c, _Node) else c for c in self.children)).strip()

    def has(self, cls):
        return cls in self.attrs.get('class', '').split()


class _Tree(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = self.cur = _Node('document')
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs, self.cur)
        self.cur.children.append(node)
        if tag not in {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        node = self.cur
        while node.parent is not None:
            if node.tag == tag:
                self.cur = node.parent
                break
            node = node.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def _query(url):
    return parse_qs(urlsplit(url).query, keep_blank_values=True)


def _same_path(a, b):
    x, y = urlsplit(a), urlsplit(b)
    return (x.scheme, x.netloc, x.path) == (y.scheme, y.netloc, y.path)


class _UnrelatedExhibition(ValueError):
    """A known row with explicit classification outside the tracked topics."""


def _row_candidate(row, page_url, reason):
    names = {n.text() for n in row.all() if n.tag in {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'} and n.text()}
    name = row.attrs.get('data-title', '').strip() or (names.pop() if len(names) == 1 else '')
    if not name:
        return None
    urls = set()
    for a in row.all('a'):
        if a.has('website') or a.text() == 'Website':
            try:
                urls.add(canonical_url(a.attrs.get('href'), page_url))
            except ValueError:
                continue
    return {'title': name, 'url': next(iter(urls)) if len(urls) == 1 else page_url,
            'reason': reason}


def parse_catalog(html, catalog, page_url):
    if not _same_path(canonical_url(page_url), canonical_url(catalog['url'])):
        return {'records': [], 'next_pages': []}
    root = _Tree(html).root
    pages = []
    recognized = False
    if catalog['kind'] == 'messe' and not _query(page_url).get('utd_country_code'):
        for a in root.all('a'):
            try:
                url = canonical_url(a.attrs.get('href'), page_url)
            except ValueError:
                continue
            q = _query(url)
            code = q.get('utd_country_code', [None])[0]
            if (_same_path(url, catalog['url']) and code in catalog['countries']
                    and q.get('utd_national') == ['all'] and a.text() == catalog['countries'][code]['name']):
                if url not in pages:
                    pages.append(url)
    recognized = bool(pages)
    records, errors, candidates = [], [], []

    def collect(row, reader, *args):
        try:
            records.append(reader(row, catalog, page_url, *args))
        except _UnrelatedExhibition:
            pass
        except (ValueError, KeyError) as error:
            reason = 'Official catalog row could not be parsed: ' + str(error)
            errors.append(reason)
            candidate = _row_candidate(row, page_url, reason)
            if candidate:
                candidates.append(candidate)

    if catalog['kind'] == 'messe' and _same_path(page_url, catalog['url']):
        codes = _query(page_url).get('utd_country_code', [])
        if len(codes) == 1 and codes[0] in catalog['countries']:
            country = catalog['countries'][codes[0]]
            active = [a.text() for a in root.all('a') if a.has('ico-check')]
            if active == [country['name']]:
                recognized = any(row.has('dim-list-item') for row in root.all('li'))
                pages.extend(_pagination(root, page_url))
                for row in root.all('li'):
                    if row.has('dim-list-item'):
                        collect(row, _messe_row, country)
    if catalog['kind'] == 'chanchao' and _same_path(page_url, catalog['url']):
        q = _query(page_url)
        if q.get('t') == ['C'] and q.get('country') == ['TW']:
            for ul in root.all('ul'):
                if ul.has('expo'):
                    children = [n for n in ul.children if isinstance(n, _Node)]
                    rows = [n for n in children if n.tag == 'li']
                    recognized = recognized or bool(rows)
                    if not rows or len(rows) != len(children):
                        errors.append('Unknown official exhibition list structure')
                    for row in rows:
                        collect(row, _chanchao_row)
            pages.extend(_pagination(root, page_url))
    return {'records': records, 'next_pages': pages, 'recognized': recognized,
            'errors': errors, 'candidates': candidates}


def _pagination(root, page_url):
    pages = []
    q = _query(page_url)
    for a in root.all('a'):
        try:
            url = canonical_url(a.attrs.get('href'), page_url)
        except ValueError:
            continue
        dest = _query(url)
        current = {k: v for k, v in q.items() if k != 'page' and v != ['']}
        target = {k: v for k, v in dest.items() if k != 'page' and v != ['']}
        if (_same_path(url, page_url) and current == target and len(dest.get('page', [])) == 1
                and re.fullmatch(r'[1-9]\d*', dest['page'][0]) and dest.get('page') != q.get('page', ['1']) and url not in pages):
            pages.append(url)
    return pages


def _chanchao_dates(text):
    m = re.fullmatch(r'(\d{4})/(\d{1,2})/(\d{1,2})\([一二三四五六日]\)\s*-\s*(\d{1,2})/(\d{1,2})\([一二三四五六日]\)', text)
    if not m:
        raise ValueError('Unknown or yearless date format')
    year, mo, day, end_mo, end_day = map(int, m.groups())
    return _dates(date(year, mo, day).isoformat(), date(year, end_mo, end_day).isoformat())


def _tw_city(venue):
    for original, normalized in [('台北', '臺北'), ('臺北', '臺北'), ('台中', '臺中'), ('臺中', '臺中'), ('高雄', '高雄'), ('台南', '臺南'), ('臺南', '臺南'), ('桃園', '桃園'), ('新北', '新北')]:
        if original in venue:
            return normalized
    raise ValueError('No explicit venue city; do not guess Taipei')


def _chanchao_row(row, catalog, page_url):
    heading = _one(row.all('h4'))
    name = heading.text()
    detail = canonical_url(_one(heading.all('a')).attrs.get('href'), page_url)
    if not _same_path(detail, 'https://www.chanchao.com.tw/expoDetail.asp') or len(_query(detail).get('id', [])) != 1:
        raise ValueError('Not an official per-exhibition detail')
    country_a = _one(a for a in row.all('a') if 'country' in _query(a.attrs.get('href', '')))
    if _query(country_a.attrs.get('href', '')).get('country') != ['TW'] or country_a.text() not in {'臺灣', '台灣'}:
        raise ValueError('Not a Taiwan exhibition')
    category = _one(a for a in row.all('a') if 'cat' in _query(a.attrs.get('href', ''))).text()
    if not name or not category:
        raise ValueError('Missing exhibition identity or classification')
    evidence = name + ' | ' + category
    topics = _topics(evidence)
    if not topics:
        raise _UnrelatedExhibition('Unrelated exhibition')
    date_text = _one(p for p in row.all('p') if re.match(r'\d{4}/', p.text())).text()
    start, end = _chanchao_dates(date_text)
    venue = _one(p for p in row.all('p') if p.has('nowrap')).text()
    website = _one(a for a in row.all('a') if a.has('website'))
    official = canonical_url(website.attrs.get('href'), page_url)

    country = catalog.get('countries', {}).get('TW', {'name': '臺灣', 'country': '臺灣', 'country_code': 'TW', 'timezone': 'Asia/Taipei'})
    result = _base_record(row, catalog, page_url, country)
    hosted = any(n.has('host') and n.text() == '主辦' for n in row.all('em'))
    result.update(name=name, start_date=start, end_date=end, official_url=official,
                  detail_url=detail, city=_tw_city(venue), venue=venue,
                  organizer='展昭國際企業股份有限公司' if hosted else '',
                  topics=topics, topic_evidence=evidence, date_evidence=date_text,
                  venue_evidence=venue, detail_kind='chanchao_detail', approved_organizer=hosted and _approved('展昭國際企業股份有限公司', catalog))
    return result


def _one(items):
    items = list(items)
    if len(items) != 1:
        raise ValueError('Expected one unambiguous official field')
    return items[0]


def _field(node, cls):
    return _one(n for n in node.all() if n.has(cls))


def _dates(start, end):
    if not all(re.fullmatch(r'\d{4}-\d{2}-\d{2}', d) for d in [start, end]):
        raise ValueError('Explicit ISO dates required')
    if date.fromisoformat(start) > date.fromisoformat(end):
        raise ValueError('Reversed dates')
    return start, end


def _topics(text):
    rules = [('輔具', r'rehabilitat\w*|assistive|輔具|復健'),
             ('長照', r'long[ -]term|elderly|nursing|介護|長照|長期照護'),
             ('智慧醫療', r'\b(?:connected\s+health|digital\s+(?:health(?:care)?|medical)|smart\s+medical|health\s*it)\b|智慧醫療'),
             ('遠距醫療', r'telemedicine|remote\s+diagnosis|遠距醫療')]
    return [topic for topic, pattern in rules if re.search(pattern, text, re.I)]


def _base_record(row, catalog, page_url, country):
    return dict(catalog_id=catalog['id'], catalog_url=page_url,
                record_id=row.attrs.get('id', ''), country=country['country'],
                country_code=country['country_code'], timezone=country['timezone'])


def _approved(organizer, catalog):
    return any(re.search(pattern, organizer) for pattern in catalog.get('approved_organizer_patterns', []))


def _messe_row(row, catalog, page_url, country):
    name = row.attrs['data-title'].strip()
    subtitle = _field(row, 'dim-chapter_subtitle').text()
    categories = _field(row, 'dim-chapter_offer-focus')
    if not name or not subtitle or not any(n.text() for n in categories.all('li')):
        raise ValueError('Missing exhibition identity or classification')
    evidence = ' | '.join([name, subtitle, categories.text()])
    topics = _topics(evidence)
    if not topics:
        raise _UnrelatedExhibition('Unrelated exhibition')
    start, end = _dates(row.attrs['data-date-from'], row.attrs['data-date-to'])
    city = row.attrs['data-location'].strip()
    location = _one(_field(row, 'dim-chapter_location').all('p')).text()
    loc_city, venue = location.split(' / ', 1)
    if not city or loc_city != city or not name or not venue:
        raise ValueError('Incomplete location or identity')
    organizer_parts = []
    collecting = False
    for child in _field(row, 'dim-chapter_organizers').children:
        if not isinstance(child, _Node):
            continue
        if child.tag == 'h3':
            collecting = child.text() in {'Organizer:', 'Organizers:'}
        elif collecting and child.tag == 'p':
            organizer_parts.append(child.text())
    organizer = ' / '.join(organizer_parts)
    if not organizer:
        raise ValueError('Missing main organizer')

    website = _one(a for a in _field(row, 'dim-chapter_btns').all('a') if a.text() == 'Website')
    url = canonical_url(website.attrs.get('href'), page_url)
    result = _base_record(row, catalog, page_url, country)
    result.update(name=name, start_date=start, end_date=end, official_url=url,
                  detail_url=url, city=city, venue=venue, organizer=organizer,
                  topics=topics, topic_evidence=evidence, date_evidence=f'{start} / {end}',
                  venue_evidence=location, detail_kind='messe_landing',
                  approved_organizer=_approved(organizer, catalog))
    return result


def _equivalent(a, b):
    x, y = urlsplit(canonical_url(a)), urlsplit(canonical_url(b))
    return (x.scheme, x.netloc, x.path.rstrip('/'), _query(a)) == (y.scheme, y.netloc, y.path.rstrip('/'), _query(b))


def verify_detail(record, html, final_url):
    """Cross-check known official semantic fields; unknown layouts raise ValueError."""
    if not _equivalent(final_url, record['detail_url']):
        raise ValueError('Detail redirect or identity mismatch')
    root = _Tree(html).root
    if record['detail_kind'] == 'chanchao_detail':
        bounded = _one(n for n in root.all('div') if n.attrs.get('id') == 'expoDetailRight')
        # Only direct primary fields; nested recommendation cards are not evidence.
        direct = [n for n in bounded.children if isinstance(n, _Node)]
        if _one(n for n in direct if n.tag == 'h1').text() != record['name']:
            raise ValueError('Detail exhibition identity conflict')
        date_text = _one(n for n in direct if n.tag == 'p' and re.match(r'\d{4}/', n.text())).text()
        if _chanchao_dates(date_text) != (record['start_date'], record['end_date']):
            raise ValueError('Detail edition conflict')
        venue = _one(n for n in direct if n.tag == 'p' and (n.text() == record['venue'] or n.text().startswith(record['venue'] + ' ('))).text()
        if _tw_city(venue) != record['city']:
            raise ValueError('Detail city conflict')
        anchors = [a for p in direct if p.tag == 'p' for a in p.all('a')]
        country = _one(a for a in anchors if 'country' in _query(a.attrs.get('href', '')))
        if _query(country.attrs.get('href', '')).get('country') != [record['country_code']] or country.text() not in {'台灣', '臺灣'}:
            raise ValueError('Detail country conflict')
        category = _one(a for a in anchors if 'cat' in _query(a.attrs.get('href', ''))).text()
        if category != record['topic_evidence'].split(' | ', 1)[-1] or _topics(record['name'] + ' | ' + category) != record['topics']:
            raise ValueError('Detail category conflict')
        # Official function links are primary evidence; recommendation links are not.
        websites = {canonical_url(a.attrs.get('href'), final_url)
                    for block in direct if block.tag == 'dl' and block.has('textLink')
                    for a in block.all('a') if a.has('website') and a.text() == '官網'}
        if len(websites) != 1:
            raise ValueError('Detail official website missing or ambiguous')
        official = websites.pop()
        if official != canonical_url(record['official_url']):
            raise ValueError('Detail official website conflict')
        section = []
        collecting = False
        for child in bounded.children:
            if isinstance(child, _Node) and child.tag == 'h3':
                if collecting:
                    break
                collecting = child.text() == '主辦單位'
            elif collecting:
                section.append(child.text() if isinstance(child, _Node) else child)
        organizer = re.sub(r'\s+', ' ', ' '.join(section)).strip()
        if not record['organizer'] or record['organizer'] not in organizer:
            raise ValueError('Detail organizer conflict')
        return dict(record, detail_evidence=' | '.join([date_text, venue, country.text(), category, organizer]))
    if record['detail_kind'] != 'messe_landing':
        raise ValueError('Unsupported detail kind')
    canonical = _one(n for n in root.all('link') if 'canonical' in n.attrs.get('rel', '').split()).attrs.get('href')
    if not _equivalent(canonical, final_url):
        raise ValueError('Canonical mismatch')
    title = next(root.all('title'), None)
    if title is None or not re.match(re.escape(record['name']) + r'(?:\s|$)', title.text(), re.I):
        raise ValueError('Exhibition identity mismatch')
    line = _one(_field(root, 'sliding-text').all('p')).text()
    match = re.fullmatch(r'(\d{1,2})-(\d{1,2}) ([A-Za-z]+) (\d{4}) \| ([^,]+), ([^,]+), ([^,]+)', line)
    if not match:
        raise ValueError('Unknown date/location field format')
    first, last, month, year, venue, city, country = match.groups()
    months = 'January February March April May June July August September October November December'.split()
    if month not in months:
        raise ValueError('Unknown month')
    mo = months.index(month) + 1
    dates = _dates(date(int(year), mo, int(first)).isoformat(), date(int(year), mo, int(last)).isoformat())
    names = {'TH': {'Thailand'}, 'SG': {'Singapore'}, 'CN': {'China', 'China (PR)'}, 'IN': {'India'}, 'VN': {'Vietnam'}, 'TW': {'Taiwan'}}
    if dates != (record['start_date'], record['end_date']) or city != record['city'] or country not in names.get(record['country_code'], set()):
        raise ValueError('Date, city or country conflict')
    if venue.casefold() not in {record['venue'].casefold(), record['venue'].split(' - ', 1)[0].casefold()}:
        raise ValueError('Venue conflict')
    organizer = {'Messe Düsseldorf Asia Pte. Ltd.': 'Messe Düsseldorf Asia', 'Messe Düsseldorf GmbH': 'Messe Düsseldorf GmbH'}.get(record['organizer'])
    if organizer is None:
        raise ValueError('Organizer not approved for landing verification')
    intro = _one(p for p in root.all('p') if p.text().startswith('Join us from') and record['name'].casefold() in p.text().casefold() and 'Organised by ' + organizer in p.text())
    return dict(record, detail_evidence=line + ' | ' + intro.text())
