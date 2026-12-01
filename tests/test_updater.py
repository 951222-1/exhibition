"""官方來源擷取器的回歸測試；fixtures 僅供測試，不是網站展覽資料。"""
import os
from pathlib import Path
import tempfile
import unittest

from scripts import update_events as updater


class DateParsingTests(unittest.TestCase):
    def test_shared_month_and_year_range_is_exact(self):
        groups = {"sd": "3", "ed": "6", "em": "December", "ey": "2026"}
        self.assertEqual(updater.dates_from_groups(groups), ("2026-12-03", "2026-12-06"))

    def test_rejects_incomplete_and_impossible_or_reversed_dates(self):
        cases = [
            {"sd": "1", "ed": "2", "em": "March"},
            {"sy": "26", "sm": "12", "sd": "3", "ed": "6"},
            {"sy": "2026", "sm": "2", "sd": "30", "ed": "31"},
            {"sy": "2026", "sm": "12", "sd": "6", "ed": "3"},
            {"sy": "2026", "sm": "12", "sd": "31", "em": "1", "ed": "2"},
        ]
        for groups in cases:
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                updater.dates_from_groups(groups)


class EventExtractionTests(unittest.TestCase):
    def setUp(self):
        self.source = {
            "id": "fixture", "name": "測試展 {year}", "title_original": "Example {year}",
            "url": "https://example.org/fair", "identity_pattern": "Example Expo",
            "date_patterns": [r"Date: (?P<sd>\d{1,2}) - (?P<ed>\d{1,2}) (?P<em>[A-Za-z]+) (?P<ey>\d{4})"],
            "venue_rules": [{"pattern": "Example Hall", "venue": "測試展館", "city": "臺北"}],
            "country": "臺灣", "country_code": "TW", "timezone": "Asia/Taipei",
            "topics": ["輔具"], "summary": "僅限單元測試", "organizer": "測試主辦"
        }
        self.html = '<h1>Example Expo</h1><p>Date: 3 - 6 December 2026</p><p>Example Hall</p><script>2028-01-01</script>'

    def test_only_explicit_official_dates_and_known_venue_become_event(self):
        event = updater.parse_event(self.source, self.html, "2026-12-01T00:00:00Z")
        self.assertEqual(event["start_date"], "2026-12-03")
        self.assertEqual(event["end_date"], "2026-12-06")
        self.assertEqual(event["id"], "fixture-2026")
        self.assertEqual(event["city"], "臺北")
        self.assertEqual(event["last_verified_at"], "2026-12-01T00:00:00Z")
        self.assertEqual(event["source_status"], "ok")
        self.assertIn("3 - 6 December 2026", event["date_evidence"])

    def test_ambiguous_dates_or_venues_are_never_guessed(self):
        with self.assertRaises(ValueError):
            updater.parse_event(self.source, self.html + '<p>Date: 8 - 10 December 2026</p>', "2026-12-01T00:00:00Z")
        self.source["venue_rules"].append({"pattern": "Another Hall", "venue": "其他展館", "city": "高雄"})
        with self.assertRaises(ValueError):
            updater.parse_event(self.source, self.html + '<p>Another Hall</p>', "2026-12-01T00:00:00Z")

    def test_wrong_page_identity_and_missing_venue_fail_closed(self):
        for html in [self.html.replace("Example Expo", "Other Expo"), self.html.replace("Example Hall", "Unknown")]:
            with self.subTest(html=html), self.assertRaises(ValueError):
                updater.parse_event(self.source, html, "2026-12-01T00:00:00Z")
    def test_schema_validation_rejects_duplicate_ids_and_unsafe_urls(self):
        result = updater.refresh([self.source], {}, "2026-12-01T00:00:00Z", lambda _: self.html)
        updater.validate_payload(result)
        result["events"].append(dict(result["events"][0]))
        with self.assertRaises(ValueError):
            updater.validate_payload(result)
        result["events"].pop()
        result["events"][0]["official_url"] = "javascript:alert(1)"
        with self.assertRaises(ValueError):
            updater.validate_payload(result)
    def test_unverified_organizer_is_omitted_instead_of_invented(self):
        self.source["organizer"] = ""
        result = updater.refresh([self.source], {}, "2026-12-01T00:00:00Z", lambda _: self.html)
        updater.validate_payload(result)
        self.assertEqual(result["events"][0]["organizer"], "")

    def test_incomplete_chunked_response_isolated_through_cli_and_written(self):
        import contextlib
        import io
        import json
        from http.client import HTTPResponse
        from unittest.mock import patch

        class WireSocket:
            def __init__(self, wire):
                self.wire = wire

            def makefile(self, mode):
                return io.BytesIO(self.wire)

        sources = [dict(self.source, id=name, url=f"https://{name}.example.org/fair")
                   for name in ("before", "broken", "after")]
        previous = updater.refresh([sources[1]], {}, "2026-11-30T00:00:00Z", lambda _: self.html)
        for failed_path in ("/fair", "/robots.txt"):
            with self.subTest(failed_path=failed_path), tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as directory:
                config = Path(directory) / "sources.json"
                output = Path(directory) / "events.json"
                config.write_text(json.dumps({"sources": sources}), encoding="utf-8")
                updater.write_payload(output, previous)
                calls = []

                def open_wire(request, **kwargs):
                    calls.append(request.full_url)
                    # Keep urllib's default TLS verification: no custom SSL context.
                    self.assertEqual(kwargs, {"timeout": 25})
                    if request.full_url == "https://broken.example.org" + failed_path:
                        wire = (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
                                b"20\r\ntruncated")
                    else:
                        body = (b"User-agent: *\nAllow: /\n" if request.full_url.endswith("/robots.txt")
                                else self.html.encode("utf-8"))
                        wire = (b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
                                + f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
                    response = HTTPResponse(WireSocket(wire))  # type: ignore[arg-type] -- wire-only socket double
                    response.begin()
                    return response

                with patch.object(updater, "urlopen", side_effect=open_wire), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(updater.main(["--sources", str(config), "--output", str(output)]), 0)
                result = json.loads(output.read_text(encoding="utf-8"))
                updater.validate_payload(result)
                self.assertIn("https://after.example.org/fair", calls)
                self.assertEqual({s["id"]: s["status"] for s in result["sources"]},
                                 {"before": "ok", "broken": "error", "after": "ok"})
                self.assertEqual(len(result["events"]), 3)
                broken = next(e for e in result["events"] if e["source_id"] == "broken")
                self.assertEqual(broken, dict(previous["events"][0], source_status="error"))
                self.assertEqual(result["sources"][1]["last_success_at"], previous["sources"][0]["last_success_at"])
                self.assertEqual(result["last_full_success_at"], previous["last_full_success_at"])

    def test_validate_cli_checks_file_without_fetching_network(self):
        import contextlib
        import io
        from unittest.mock import patch
        result = updater.refresh([self.source], {}, "2026-12-01T00:00:00Z", lambda _: self.html)
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as directory:
            path = Path(directory) / "events.json"
            updater.write_payload(path, result)
            with patch.object(updater, "OfficialFetcher", side_effect=AssertionError("驗證不可發出網路請求")), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(updater.main(["--validate", "--output", str(path)]), 0)


class HealthcareCalendarTests(unittest.TestCase):
    def setUp(self):
        import json
        root = Path(__file__).resolve().parents[1]
        sources = json.loads((root / "data/sources.json").read_text(encoding="utf-8"))["sources"]
        fixtures = json.loads((root / "tests/fixtures/official-windows.json").read_text(encoding="utf-8"))["fixtures"]
        self.source = next(s for s in sources if s["id"] == "healthcare-expo")
        fixture = next(f for f in fixtures if f["source_id"] == "healthcare-expo")
        self.official_text = " ".join(fixture["official_text_excerpts"])
        self.official_window = fixture["official_text_excerpts"][1]
        self.previous = updater.refresh([self.source], {}, "2026-11-30T00:00:00Z", lambda _: self.official_text)

    def test_complete_daily_entries_and_explicit_ranges_use_only_the_scoped_calendar(self):
        # Variants below are synthetic; only official_window is an official excerpt.
        windows = [
            self.official_window,
            "展覽時間 2026.12.03（四）10:00–18:00 2026.12.04（五）10:00–18:00 "
            "2026.12.05（六）10:00–18:00 2026.12.06（日）10:00–16:00 ▌ 展覽地點",
            "展覽時間 2026.12.03（四）–12.04（五）10:00–18:00 "
            "2026.12.05（六）–12.06（日）10:00–16:00 ▌ 展覽地點",
            "展覽時間 2026.12.03（四）–12.06（日）10:00–18:00 ▌ 展覽地點",
        ]
        for window in windows:
            with self.subTest(window=window):
                text = ("公告 2025.01.01 " + self.official_text.replace(self.official_window, window)
                        + " 報名截止 2027.12.31")
                event = updater.parse_event(self.source, text, "2026-12-01T00:00:00Z")
                self.assertEqual((event["start_date"], event["end_date"]), ("2026-12-03", "2026-12-06"))
                self.assertIsInstance(event["date_evidence"], str)
                self.assertEqual(event["date_evidence"], window)
                updater.validate_payload(updater.refresh([self.source], {}, "2026-12-01T00:00:00Z", lambda _: text))

    def test_unsupported_or_unconsumed_calendar_content_fails_closed(self):
        # Synthetic invalid calendars, never presented as captured official evidence.
        valid = "2026.12.03（四）–12.05（六）10:00–18:00 2026.12.06（日）10:00–16:00"
        invalid = [
            "",
            "未定 " + valid,
            valid + " 延長開放",
            valid + " 2026.12.07",
            valid + " 2026/12/07（一）10:00–16:00",
            valid.replace("2026.12.06", "12.06"),
            valid.replace("2026.12.06", "2026.06"),
            valid.replace("–12.05", "–05"),
            valid.replace("2026.12.03", "12.03"),
            valid.replace("2026.12.03", "2026.03"),
            valid.replace("2026.12.06", "2026.12.05"),
            valid.replace("2026.12.06", "2026.12.08"),
            valid.replace("2026.12.06（日）10:00–16:00", "2026.12.04（五）10:00–16:00"),
            valid.replace("18:00", "25:00"),
            valid.replace("2026.12.06", "2026.12.32"),
            "2026.12.03（四）–12.05（六）10:00–18:00 2026.12.06（日）–12.31（四）10:00–16:00 "
            "2027.01.01（五）–01.05（二）10:00–16:00",
        ]
        for calendar in invalid:
            with self.subTest(calendar=calendar):
                window = "展覽時間 " + calendar + " ▌ 展覽地點"
                text = self.official_text.replace(self.official_window, window)
                result = updater.refresh([self.source], self.previous, "2026-12-01T00:00:00Z", lambda _: text)
                self.assertEqual(result["sources"][0]["status"], "error")
                self.assertEqual(result["events"], [dict(self.previous["events"][0], source_status="error")])

    def test_missing_or_duplicate_calendar_scope_fails_closed(self):
        for text in (self.official_text.replace("▌", ""), self.official_text + " " + self.official_window):
            with self.subTest(text=text), self.assertRaises(ValueError):
                updater.parse_event(self.source, text, "2026-12-01T00:00:00Z")

    def test_noncontiguous_full_daily_dates_preserve_old_event_instead_of_truncating(self):
        # Synthetic reviewer reproduction, not a claimed official capture.
        window = ("展覽時間 2026.12.03（四）10:00–18:00 "
                  "2026.12.04（五）10:00–18:00 2026.12.06（日）10:00–16:00 ▌ 展覽地點")
        text = self.official_text.replace(self.official_window, window)
        result = updater.refresh([self.source], self.previous, "2026-12-01T00:00:00Z", lambda _: text)
        self.assertEqual(result["sources"][0]["status"], "error")
        self.assertEqual(result["events"], [dict(self.previous["events"][0], source_status="error")])
        self.assertEqual(result["sources"][0]["last_success_at"], self.previous["sources"][0]["last_success_at"])
        self.assertEqual(result["last_success_at"], self.previous["last_success_at"])
        self.assertEqual(result["last_full_success_at"], self.previous["last_full_success_at"])


class RefreshTests(unittest.TestCase):
    def test_refresh_declares_weekly_interval_and_grace_separately(self):
        result = updater.refresh([], {}, "2026-12-01T00:00:00Z", lambda _: "")
        self.assertEqual(result.get("refresh_interval_hours"), 7 * 24)
        self.assertEqual(result.get("freshness_grace_hours"), 48)

    def test_network_failure_keeps_valid_data_and_success_timestamp(self):
        old = {"id": "old-2026", "source_id": "old", "last_verified_at": "2026-11-30T00:00:00Z", "start_date": "2026-12-03"}
        previous = {"events": [old], "sources": [{"id": "old", "last_success_at": "2026-11-30T00:00:00Z"}], "last_success_at": "2026-11-30T00:00:00Z", "last_full_success_at": "2026-11-30T00:00:00Z"}
        source = {"id": "old", "name": "測試展", "url": "https://example.org"}
        def offline(_):
            raise OSError("模擬離線")
        result = updater.refresh([source], previous, "2026-12-01T00:00:00Z", offline)
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(result["events"][0]["last_verified_at"], old["last_verified_at"])
        self.assertEqual(result["events"][0]["source_status"], "error")
        self.assertEqual(result["last_success_at"], previous["last_success_at"])
        self.assertEqual(result["last_full_success_at"], previous["last_full_success_at"])
        self.assertEqual(result["generated_at"], "2026-12-01T00:00:00Z")
        self.assertEqual(result["sources"][0]["status"], "error")


class FetchPolicyTests(unittest.TestCase):
    def test_robots_disallow_never_fetches_event_page(self):
        calls = []
        def transport(url):
            calls.append(url)
            return 'User-agent: *\nDisallow: /private\n'
        fetcher = updater.OfficialFetcher(transport)
        with self.assertRaisesRegex(ValueError, 'robots'):
            fetcher({"url": "https://example.org/private/fair"})
        self.assertEqual(calls, ["https://example.org/robots.txt"])
    def test_html_error_page_is_not_mistaken_for_permissive_robots(self):
        fetcher = updater.OfficialFetcher(lambda _: '<html><body>404 not found</body></html>')
        with self.assertRaisesRegex(ValueError, 'robots'):
            fetcher({"url": "https://example.org/fair"})

    def test_curl_transport_uses_default_certificate_validation(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        with patch.object(updater.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=b'<h1>Official</h1>\n200', stderr=b'')) as run:
            self.assertEqual(updater.curl_text('https://example.org/fair'), '<h1>Official</h1>')
            args = run.call_args.args[0]
            self.assertNotIn('--insecure', args)
            self.assertNotIn('-k', args)
            self.assertIn('=https', args)
            self.assertIn('--max-time', args)
    def test_curl_timeout_is_a_recoverable_source_failure(self):
        from unittest.mock import patch
        with patch.object(updater.subprocess, "run", side_effect=updater.subprocess.TimeoutExpired('curl', 35)):
            with self.assertRaises(OSError):
                updater.curl_text('https://example.org/fair')


class AtomicWriteTests(unittest.TestCase):
    def test_invalid_payload_never_replaces_existing_file(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as directory:
            path = Path(directory) / "events.json"
            path.write_text('{"preserve":true}', encoding="utf-8")
            with self.assertRaises(ValueError):
                updater.write_payload(path, {"schema_version": 999})
            self.assertEqual(path.read_text(encoding="utf-8"), '{"preserve":true}')


if __name__ == "__main__":
    unittest.main()
