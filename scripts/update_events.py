"""以可稽核的官方頁面更新展覽資料（只用 Python 標準函式庫）。"""


import argparse
import calendar
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from datetime import date, datetime, UTC
from email.message import Message
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

if __package__:
    from .discovery import run_discovery
    from .discovery_http import DiscoveryHTTP, robots_rules
else:
    from discovery import run_discovery
    from discovery_http import DiscoveryHTTP, robots_rules


BOT = "CareExhibitionDirectory"
USER_AGENT = f"{BOT}/1.0 (+https://github.com/951222-1/exhibition)"
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


def request_text(url):
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9,*/*;q=0.1", "Accept-Language": "zh-TW,en;q=0.8"})
    try:
        with urlopen(request, timeout=25) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise ValueError("官方頁面超過安全大小限制")
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                return body.decode(charset)
            except (LookupError, UnicodeDecodeError):
                return body.decode("utf-8", errors="replace")
    except HTTPException as error:
        raise OSError(f"官方來源 HTTP 傳輸失敗：{error}") from error


def curl_text(url):
    """相容舊憑證的標準 curl 用戶端，維持預設 CA／主機名驗證，絕不使用 -k。"""
    args = ["curl", "--disable", "--noproxy", "*", "--silent", "--show-error", "--fail", "--location", "--max-redirs", "5",
            "--proto", "=https", "--proto-redir", "=https", "--max-time", "30", "--connect-timeout", "10",
            "--max-filesize", str(MAX_RESPONSE_BYTES), "--user-agent", USER_AGENT,
            "--write-out", "\n%{http_code}", url]
    try:
        result = subprocess.run(args, capture_output=True, timeout=35, check=False)
    except subprocess.TimeoutExpired as error:
        raise OSError("官方來源擷取逾時") from error
    body, _, status = result.stdout.rpartition(b"\n")
    if status.isdigit() and int(status) >= 400:
        raise HTTPError(url, int(status), "官方來源回應 HTTP 錯誤", Message(), None)
    if result.returncode or status != b"200":
        raise OSError(f"curl 無法取得官方頁面（結束碼 {result.returncode}、HTTP {status.decode('ascii', errors='replace')}）")
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("官方頁面超過安全大小限制")
    return body.decode("utf-8", errors="replace")


class OfficialFetcher:
    """只抓取來源白名單，遵守 robots.txt；403/429 不繞過、不密集重試。"""
    def __init__(self, transport=None):
        self.transport = transport
        self.robots = {}

    def __call__(self, source):
        transport = self.transport or (curl_text if source.get("transport") == "curl" else request_text)
        url = source["url"]
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise ValueError("來源必須是無帳密的 HTTPS 官方網址")
        origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
        if origin not in self.robots:
            robots_url = origin + "/robots.txt"
            try:
                content = transport(robots_url)
            except HTTPError as error:
                error.close()
                if error.code not in {404, 410}:
                    raise ValueError(f"無法查核 robots.txt（HTTP {error.code}），本次不擷取") from error
                content = ""
            self.robots[origin] = robots_rules(robots_url, content)
        if not self.robots[origin].can_fetch(BOT, url):
            raise ValueError("官方 robots.txt 不允許擷取此頁面")
        return transport(url)


class VisibleText(HTMLParser):
    """讀取可見文字；不把追蹤程式或舊 JSON-LD 的日期混入展期。"""
    def __init__(self, ignore_head=False):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0
        self.hidden_tags = {"script", "style", "noscript"} | ({"head"} if ignore_head else set())

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden_tags:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in self.hidden_tags:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def visible_text(html, ignore_head=False):
    parser = VisibleText(ignore_head=ignore_head)
    parser.feed(html)
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


class _HTMLNode:
    """Small source-specific tree: retain cell boundaries lost by visible_text."""
    def __init__(self, tag, attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []

    def nodes(self):
        if self.tag in {'head', 'script', 'style', 'noscript', 'nav'}:
            return
        yield self
        for child in self.children:
            if isinstance(child, _HTMLNode):
                yield from child.nodes()

    def text(self):
        if self.tag in {'head', 'script', 'style', 'noscript', 'nav'}:
            return ''
        return re.sub(r'\s+', ' ', ' '.join(
            child.text() if isinstance(child, _HTMLNode) else child
            for child in self.children)).strip()

    def has_class(self, name):
        return name in self.attrs.get('class', '').split()


class _OfficialHTML(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = _HTMLNode('document')
        self.stack = [self.root]
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = _HTMLNode(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def _only_children(node, tags):
    children = []
    for child in node.children:
        if isinstance(child, str):
            if child.strip():
                raise ValueError('高雄官方表格出現未查核文字；保留上次資料')
        elif child.tag not in tags:
            raise ValueError('高雄官方表格結構改版；保留上次資料')
        else:
            children.append(child)
    return children


def _table_rows(table):
    rows = []
    for child in _only_children(table, {'tr', 'tbody'}):
        rows.extend(_only_children(child, {'tr'}) if child.tag == 'tbody' else [child])
    return rows


def kaohsiung_document(html):
    """Bind current heading, basic table and data table to ordered body siblings.

    No navigation/head identity can supply missing/renamed current-body fields.
    Unknown intervening text or competing headings requires manual source review.
    """
    root = _OfficialHTML(html).root
    bodies = [node for node in root.nodes() if node.tag == 'div' and node.has_class('main_content_big')]
    if len(bodies) != 1:
        raise ValueError('無法唯一確認高雄參展辦法正文容器')
    body = bodies[0]
    parts = []
    for child in body.children:
        if isinstance(child, str):
            text = re.sub(r'\s+', ' ', child).strip()
            if text:
                parts.append(text)
        elif child.tag != 'br':
            parts.append(child)
    headings = [i for i, part in enumerate(parts) if isinstance(part, _HTMLNode) and part.tag == 'div'
                and re.fullmatch(r'20\d{2}\s+高雄智慧城市展\s+參展辦法', part.text())]
    if len(headings) != 1 or len(re.findall(r'智慧城市展\s+參展辦法', root.text())) != 1:
        raise ValueError('高雄參展辦法正文身分不唯一或含競爭展覽')
    prefix = parts[:headings[0]]
    if prefix:
        # Only the captured download/registration controls may precede identity.
        if len(prefix) != 1 or not isinstance(prefix[0], _HTMLNode) or prefix[0].tag != 'div':
            raise ValueError('高雄正文標題前出現未查核公告')
        controls = _only_children(prefix[0], {'div'})
        if ([control.text() for control in controls] != ['下載參展辦法', '參展報名']
                or any(not control.has_class('css_btn_m') for control in controls)):
            raise ValueError('高雄正文標題前不是已查核的報名控制項')
    section = parts[headings[0] + 1:headings[0] + 7]
    if len(section) != 6 or section[::2] != ['一、 展覽基本資料', '二、 展覽資料', '三、 報名方式']:
        raise ValueError('高雄正文標題與基本／展覽／報名區塊未完整相連')
    if any(not isinstance(part, _HTMLNode) or part.tag != 'div' or not part.has_class('main_content_min')
           for part in section[1::2]):
        raise ValueError('高雄正文基本／展覽／報名容器改版')
    tables = []
    for container in (section[1], section[3]):
        children = _only_children(container, {'table'})
        if len(children) != 1 or not children[0].has_class('table_list'):
            raise ValueError('高雄正文資料未綁定官方表格')
        tables.append(children[0])
    basic_rows = _table_rows(tables[0])
    if len(basic_rows) != 2:
        raise ValueError('高雄展覽基本資料欄位不完整或含未知欄位')
    audited_basic = ('展覽主題：「數位．綠色雙軸轉型 Digital and Green Transformation」',
                     '主辦單位：高雄市政府、台灣智慧城市產業聯盟、台北市電腦公會')
    for row, label, expected in zip(basic_rows, ('(一)、', '(二)、'), audited_basic):
        cells = _only_children(row, {'td'})
        if (len(cells) != 2 or cells[0].text() != label
                or re.sub(r'\s+', '', cells[1].text()).replace(':', '：') != re.sub(r'\s+', '', expected)):
            raise ValueError('高雄展覽基本資料不是已查核的完整主題／主辦單位')
    # Medical vocabulary outside the audited positive fields is unreviewed,
    # whether affirmative, qualified or contradictory. Do not infer negation.
    remainder = ' '.join(part.text() if isinstance(part, _HTMLNode) else part
                         for part in parts if part is not section[3])
    if re.search(r'醫療|醫院|數位健康|電子病歷|穿戴監測|健康照護|長照|AI診斷', re.sub(r'\s+', '', remainder), re.I):
        raise ValueError('高雄正文在已查核分類欄外提及醫療項目，須人工查核')
    return root.text(), tables[1]


def kaohsiung_classification(table):
    """Accept only audited positive cells/list items, never prose keyword hits.

    New vocabulary or qualifications require manual review, not a negation list.
    These sets are the complete positive vocabulary in the captured official table.
    """
    rows = _table_rows(table)
    if len(rows) != 4:
        raise ValueError('高雄官方展覽表格須完整包含四欄')
    fields = []
    for row, label in zip(rows, ('(一)、', '(二)、', '(三)、', '(四)、')):
        cells = _only_children(row, {'td'})
        if len(cells) != 2 or cells[0].text() != label:
            raise ValueError('高雄官方展覽表格欄序改版')
        fields.append(cells[1])
    areas, solutions = fields[2:]
    for field, title, tag in ((areas, '參展區域：', 'table'), (solutions, '參展解決方案', 'div')):
        heading = ''.join(child for child in field.children if isinstance(child, str)).strip()
        nested = [child for child in field.children if isinstance(child, _HTMLNode) and child.tag != 'br']
        if heading != title or len(nested) != 1 or nested[0].tag != tag:
            raise ValueError('高雄分類欄位標題／正面清單結構改版；保留上次資料')
    area_table = next(child for child in areas.children if isinstance(child, _HTMLNode) and child.tag == 'table')
    if not area_table.has_class('table_vendor'):
        raise ValueError('高雄參展區域缺少官方分類表格')
    area_names = []
    for row in _table_rows(area_table):
        for cell in _only_children(row, {'td'}):
            if any(isinstance(child, _HTMLNode) and child.tag != 'br' for child in cell.children):
                raise ValueError('高雄展區分類不是直接正面項目')
            area_names.append(re.sub(r'\s+', '', cell.text()).replace('（', '(').replace('）', ')'))
    allowed_areas = {'物聯網應用', '淨零永續', '智慧醫療(含數位健康)', '智慧治理', '新創應用'}
    if (not area_names or len(area_names) != len(set(area_names))
            or not set(area_names) <= allowed_areas or '智慧醫療(含數位健康)' not in area_names):
        raise ValueError('本屆參展區域不是已查核的正面分類清單')
    listing = next(child for child in solutions.children if isinstance(child, _HTMLNode) and child.tag == 'div')
    if any(isinstance(child, _HTMLNode) and child.tag != 'br' for child in listing.children):
        raise ValueError('高雄參展解決方案清單結構改版')
    allowed_solutions = set(('物聯網、人工智慧、雲端服務、產業園區、智慧化管理、智慧保安、智慧監控、智慧商業、智慧支付、智慧零售、'
        '智慧家庭、智慧教育、智慧建築、邊緣運算、碳管理、碳中和、碳捕捉與封存、減碳技術、水資源處理、循環經濟、資源永續、能源管理、儲能微電網、'
        '節能技術、綠色能源、綠電憑證、碳權交易、綠電交易、綠色金融、ESG永續治理、供應鏈減碳、'
        '智慧政府、智慧警政、智慧稅務、智慧政務、智慧防災、智慧水務、智慧節水、智慧路燈、智慧電表、資訊安全、'
        '智慧交通、智慧航運、智慧港務、智慧物流、低碳運輸、電動運具、輔助駕駛、智慧停車、充電管理、智慧製造、'
        '智慧工廠、智慧農業、智慧灌溉、環境監控、智慧漁業、智慧養殖、漁電共生、城市數位孿生、5G應用治理、'
        '智慧醫院、數位醫療、遠距醫療、電子病歷、醫療雲端、穿戴監測、健康照護、高齡長照、AI診斷、醫療影像辨識、'
        '創新學研、綠色新創、企業育成、投資媒合、其它').split('、'))
    items = re.split(r'[、\s]+', listing.text())
    if (not set(items) <= allowed_solutions or len(items) != len(set(items))
            or not {'遠距醫療', '高齡長照'} <= set(items)):
        raise ValueError('本屆參展解決方案不是已查核的正面項目清單')


def parse_event(source, html, checked_at):
    text = visible_text(html, ignore_head=source.get("date_parser") == "kaohsiung_exhibition")
    if not re.search(source["identity_pattern"], text, re.I):
        raise ValueError("頁面缺少展覽識別文字，可能改版或被導向其他頁面")
    matches = {}
    if source.get("date_parser") == "kaohsiung_exhibition":
        dates, evidence, text = kaohsiung_exhibition(html)
        matches[dates] = evidence
    elif source.get("date_parser") == "daily_calendar":
        scopes = list(re.finditer(source["date_scope"], text, re.I))
        if len(scopes) != 1:
            raise ValueError("無法唯一確認官方展覽時間區塊；不推測日期")
        scope = scopes[0]
        matches[daily_calendar_dates(scope.group("window"))] = scope.group(0)
    else:
        for pattern in source["date_patterns"]:
            for match in re.finditer(pattern, text, re.I):
                dates = dates_from_groups(match.groupdict())
                matches[dates] = match.group(0)
    if len(matches) != 1:
        raise ValueError("展期未公開、格式改變或出現互相矛盾的日期；不推測日期")
    (start, end), evidence = next(iter(matches.items()))
    locations = [v for v in source["venue_rules"] if re.search(v["pattern"], text, re.I)]
    if len({(v["venue"], v["city"]) for v in locations}) != 1:
        raise ValueError("無法唯一確認官方展館，可能更換地點；保留上次資料")
    location = locations[0]
    year = start[:4]
    return {
        "id": f'{source["id"]}-{year}', "source_id": source["id"],
        "title": source["name"].format(year=year),
        "title_original": source.get("title_original", "").format(year=year),
        "start_date": start, "end_date": end, "timezone": source["timezone"],
        "country": source["country"], "country_code": source["country_code"],
        "city": location["city"], "venue": location["venue"],
        "topics": source["topics"], "summary": source["summary"],
        "official_url": source["url"], "source_url": source["url"],
        "organizer": source["organizer"], "date_evidence": evidence,
        "first_seen_at": checked_at, "last_verified_at": checked_at,
        "source_status": "ok"
    }


def refresh(sources, previous, checked_at, fetcher):
    """一次執行：成功才更動查核時間，任何失敗都保留上次有效展覽。"""
    allowed = {source["id"] for source in sources}
    events = {e["id"]: dict(e) for e in previous.get("events", []) if e["source_id"] in allowed}
    old_sources = {s["id"]: s for s in previous.get("sources", [])}
    statuses = []
    for source in sources:
        source_id = source["id"]
        status = {
            "id": source_id, "name": source["name"].replace(" {year}", "").replace("{year}", ""),
            "url": source["url"], "last_attempt_at": checked_at,
            "last_success_at": old_sources.get(source_id, {}).get("last_success_at"),
            "status": "error", "error": None, "event_count": 0
        }
        try:
            event = parse_event(source, fetcher(source), checked_at)
            prior_event = events.get(event["id"])
            if prior_event:
                event["first_seen_at"] = prior_event.get("first_seen_at", checked_at)
            events[event["id"]] = event
            status.update(status="ok", last_success_at=checked_at)
        except (OSError, ValueError, KeyError) as error:
            status["error"] = str(error)[:240]
        for event in events.values():
            if event["source_id"] == source_id:
                event["source_status"] = status["status"]
                status["event_count"] += 1
        statuses.append(status)
    success_count = sum(s["status"] == "ok" for s in statuses)
    return {
        "schema_version": 1, "generated_at": checked_at, "timezone": "Asia/Taipei",
        "refresh_interval_hours": 7 * 24, "freshness_grace_hours": 48,
        "last_success_at": checked_at if success_count else previous.get("last_success_at"),
        "last_full_success_at": checked_at if success_count == len(sources) and sources else previous.get("last_full_success_at"),
        "events": sorted(events.values(), key=lambda e: (e["start_date"], e["id"])),
        "sources": statuses
    }


def validate_payload(payload):
    """發布前驗證資料契約，拒絕重複展覽、錯誤日期與不安全網址。"""
    def timestamp(value, optional=False):
        if optional and value is None:
            return
        if not isinstance(value, str) or not value.endswith("Z"):
            raise ValueError("查核時間必須是 UTC ISO 格式")
        datetime.fromisoformat(value)

    def url(value):
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise ValueError("官方連結必須使用無帳密的 HTTPS")

    if payload.get("schema_version") != 1 or not isinstance(payload.get("events"), list) or not isinstance(payload.get("sources"), list):
        raise ValueError("不支援的展覽資料格式")
    timestamp(payload["generated_at"])
    timestamp(payload.get("last_success_at"), optional=True)
    timestamp(payload.get("last_full_success_at"), optional=True)
    source_ids = set()
    for source in payload["sources"]:
        if source["id"] in source_ids or source["status"] not in {"ok", "error"}:
            raise ValueError("來源 ID 重複或狀態不正確")
        source_ids.add(source["id"])
        url(source["url"])
        timestamp(source["last_attempt_at"])
        timestamp(source.get("last_success_at"), optional=True)
    event_ids = set()
    for event in payload["events"]:
        if event["id"] in event_ids or event["source_id"] not in source_ids:
            raise ValueError("展覽 ID 重複或來源不在白名單")
        event_ids.add(event["id"])
        for key in ("title", "country", "country_code", "city", "venue", "timezone", "date_evidence"):
            if not isinstance(event.get(key), str) or not event[key].strip():
                raise ValueError(f"展覽缺少必要欄位：{key}")
        start, end = date.fromisoformat(event["start_date"]), date.fromisoformat(event["end_date"])
        if end < start or (end - start).days > 31:
            raise ValueError("展期不正確")
        if not event.get("topics") or not set(event["topics"]) <= {"輔具", "長照", "遠距醫療", "智慧醫療"}:
            raise ValueError("展覽主題不正確")
        if event.get("source_status") not in {"ok", "error"}:
            raise ValueError("展覽來源狀態不正確")
        url(event["official_url"])
        url(event["source_url"])
        timestamp(event["last_verified_at"])
        timestamp(event["first_seen_at"])
    for source in payload["sources"]:
        if source["event_count"] != sum(e["source_id"] == source["id"] for e in payload["events"]):
            raise ValueError("來源展覽筆數不符")


def write_payload(path, payload):
    validate_payload(payload)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, prefix=".events-", suffix=".tmp", delete=False) as handle:
            temp_path = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()


def month_number(value):
    value = str(value).strip().rstrip(".")
    if value.isdecimal():
        return int(value)
    lookup = {name.casefold(): i for i, name in enumerate(calendar.month_name) if name}
    lookup.update({name.casefold(): i for i, name in enumerate(calendar.month_abbr) if name})
    if value.casefold() not in lookup:
        raise ValueError("無法辨識月份")
    return lookup[value.casefold()]


def dates_from_groups(groups):
    year = groups.get("sy") or groups.get("ey")
    month = groups.get("sm") or groups.get("em")
    if not year or not month or not groups.get("sd"):
        raise ValueError("缺少官方明確公布的年、月、日")
    if not re.fullmatch(r"20\d{2}", str(year)) or (groups.get("ey") and not re.fullmatch(r"20\d{2}", str(groups["ey"]))):
        raise ValueError("必須有官方明確公布的四位數西元年")
    start = date(int(year), month_number(month), int(groups["sd"]))
    end = date(int(groups.get("ey") or year), month_number(groups.get("em") or month), int(groups.get("ed") or groups["sd"]))
    if end < start or (end - start).days > 31:
        raise ValueError("展期倒置或超過31天，需重新查核來源")
    return start.isoformat(), end.isoformat()


def kaohsiung_exhibition(html):
    """先綁定正文／正面分類，再完整消耗四欄；不拼接零散日期。"""
    text, table = kaohsiung_document(html)
    kaohsiung_classification(table)
    for field in ('展出日期', '展出地點'):
        if len(re.findall(field + r"[：:]", text)) != 1:
            raise ValueError("高雄官方展出日期／地點欄位重複或殘缺；不選擇部分資料")
    identities = list(re.finditer(r"(?P<year>20\d{2})\s+高雄智慧城市展\s+參展辦法\s+一、\s*展覽基本資料", text))
    if len(identities) != 1 or len(re.findall(r"一、\s*展覽基本資料", text)) != 1:
        raise ValueError("無法唯一確認高雄本屆參展辦法正文身分")
    starts = list(re.finditer(r"二、\s*展覽資料", text))
    ends = list(re.finditer(r"三、\s*報名方式", text))
    if len(starts) != 1 or len(ends) != 1 or starts[0].end() >= ends[0].start():
        raise ValueError("無法唯一確認高雄官方展覽資料區塊；保留上次資料")
    section = text[starts[0].end():ends[0].start()].strip()
    labels = list(re.finditer(r"\([一二三四五六七八九十]+\)、\s*", section))
    if [label.group(0).strip() for label in labels] != ['(一)、', '(二)、', '(三)、', '(四)、'] or section[:labels[0].start()].strip():
        raise ValueError("高雄官方展覽資料欄位不完整或重複；保留上次資料")
    values = [section[label.end():labels[i + 1].start() if i + 1 < len(labels) else len(section)].strip()
              for i, label in enumerate(labels)]
    prefixes = [r"展出日期[：:]", r"展出地點[：:]", r"參展區域[：:]", r"參展解決方案"]
    for i, prefix in enumerate(prefixes):
        match = re.match(prefix + r"\s*", values[i])
        if not match:
            raise ValueError("高雄官方展覽資料欄位改版；保留上次資料")
        values[i] = values[i][match.end():].strip()
    weekday = r"[（(][一二三四五六日天][）)]"
    match = re.fullmatch(
        r"(?P<sy>20\d{2})年(?P<sm>\d{1,2})月(?P<sd>\d{1,2})日" + weekday
        + r"\s*至\s*(?:(?P<ey>20\d{2})年)?(?P<em>\d{1,2})月(?P<ed>\d{1,2})日" + weekday
        + r"[，,]\s*共(?P<days>\d{1,2})天", values[0])
    if not match:
        raise ValueError("高雄官方展出日期不完整或含額外日期／文字；不推測日期")
    if identities[0].end() > starts[0].start() or identities[0].group('year') != match.group('sy'):
        raise ValueError("高雄參展辦法正文屆次與展期不符或區塊順序改變")

    dates = dates_from_groups(match.groupdict())
    if (date.fromisoformat(dates[1]) - date.fromisoformat(dates[0])).days + 1 != int(match.group('days')):
        raise ValueError("高雄展期與官方明列天數互相矛盾；保留上次資料")
    return dates, '展出日期：' + values[0], values[1]


def daily_calendar_dates(window):
    """完整消耗醫療科技展逐日／明示區間表；不把未列出的休息日算入展期。"""
    weekday = r"(?:（[一二三四五六日天]）|\([一二三四五六日天]\))"
    clock = r"(?:[01]?\d|2[0-3]):[0-5]\d"
    entry = re.compile(
        r"\s*(?P<sy>20\d{2})\.(?P<sm>\d{1,2})\.(?P<sd>\d{1,2})\s*" + weekday
        + r"\s*(?:[-–—~～]\s*(?P<em>\d{1,2})\.(?P<ed>\d{1,2})\s*" + weekday + r"\s*)?"
        + clock + r"\s*[-–—~～]\s*" + clock + r"(?=\s|$)"
    )
    window = window.strip()
    position = 0
    start = end = None
    while position < len(window):
        match = entry.match(window, position)
        if not match:
            raise ValueError("展覽時間含未支援或未完整公布的日期／文字；保留上次資料")
        first, last = dates_from_groups(match.groupdict())
        if end is not None and (date.fromisoformat(first) - date.fromisoformat(end)).days != 1:
            raise ValueError("官方逐日展期不連續或順序不明；不推測休息日")
        start = start or first
        end = last
        position = match.end()
    if start is None or end is None or (date.fromisoformat(end) - date.fromisoformat(start)).days > 31:
        raise ValueError("展期未公開或超過31天，需重新查核來源")
    return start, end


def main(argv=None):
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="官方展覽資料更新與驗證")
    parser.add_argument("--sources", type=Path, default=root / "data/sources.json")
    parser.add_argument("--output", type=Path, default=root / "data/events.json")
    parser.add_argument("--discover", action="store_true", help="一併探索核定官方名錄並驗證新展覽")
    parser.add_argument("--discovery-config", type=Path, default=root / "data/discovery.json")
    parser.add_argument("--validate", action="store_true", help="只檢查既有資料，不發出網路請求")
    parser.add_argument("--health", action="store_true", help="只檢查既有資料；全部來源失敗時回傳非零狀態")
    args = parser.parse_args(argv)
    if args.validate or args.health:
        payload = json.loads(args.output.read_text(encoding="utf-8"))
        validate_payload(payload)
    else:
        config = json.loads(args.sources.read_text(encoding="utf-8"))
        sources = config["sources"]
        if not sources or len({s["id"] for s in sources}) != len(sources):
            raise ValueError("來源清單不可為空或有重複 ID")
        previous = json.loads(args.output.read_text(encoding="utf-8")) if args.output.exists() else {}
        if previous:
            validate_payload(previous)
        if not args.discover and any(e.get('origin') == 'official_catalog' for e in previous.get('events', [])):
            raise ValueError('已有官方名錄追蹤資料，請使用 --discover 一併查核，避免刪除已發現展覽')
        checked_at = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
        payload = refresh(sources, previous, checked_at, OfficialFetcher())
        if args.discover:
            discovery_config = json.loads(args.discovery_config.read_text(encoding="utf-8"))
            hosts = {urlsplit(catalog['url']).hostname for catalog in discovery_config['catalogs']}
            client = DiscoveryHTTP(hosts, max_requests=discovery_config.get('max_http_requests',60))
            payload = run_discovery(discovery_config, previous, payload, checked_at, client)
        write_payload(args.output, payload)
    good = sum(s["status"] == "ok" for s in payload["sources"])
    report = {
        "source_count": len(payload["sources"]), "success_count": good,
        "event_count": len(payload["events"]), "generated_at": payload["generated_at"],
        "errors": [{"source": s["id"], "error": s["error"]} for s in payload["sources"] if s["status"] != "ok"]
    }
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 1 if args.health and not good else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True), file=sys.stderr)
        sys.exit(1)
