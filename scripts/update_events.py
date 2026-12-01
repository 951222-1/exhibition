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
from urllib.robotparser import RobotFileParser

if __package__:
    from .discovery import run_discovery
    from .discovery_http import DiscoveryHTTP
else:
    from discovery import run_discovery
    from discovery_http import DiscoveryHTTP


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
    args = ["curl", "--silent", "--show-error", "--fail", "--location", "--max-redirs", "5",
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
            parser = RobotFileParser(robots_url)
            try:
                content = transport(robots_url)
            except HTTPError as error:
                if error.code not in {404, 410}:
                    raise ValueError(f"無法查核 robots.txt（HTTP {error.code}），本次不擷取") from error
                content = ""
            if re.search(r"<!doctype\b|<html\b|<body\b", content, re.I):
                raise ValueError("robots.txt 回傳 HTML 錯誤頁，無法確認擷取規則")
            parser.parse(content.splitlines())
            self.robots[origin] = parser
        if not self.robots[origin].can_fetch(BOT, url):
            raise ValueError("官方 robots.txt 不允許擷取此頁面")
        return transport(url)


class VisibleText(HTMLParser):
    """讀取可見文字；不把追蹤程式或舊 JSON-LD 的日期混入展期。"""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def visible_text(html):
    parser = VisibleText()
    parser.feed(html)
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def parse_event(source, html, checked_at):
    text = visible_text(html)
    if not re.search(source["identity_pattern"], text, re.I):
        raise ValueError("頁面缺少展覽識別文字，可能改版或被導向其他頁面")
    matches = {}
    if source.get("date_parser") == "daily_calendar":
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
