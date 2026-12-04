"""高雄官方來源；真實短 HTML 與明確合成的反例，絕不修改正式 events。"""
import contextlib
import io
import json
import os
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import update_events as updater

ROOT = Path(__file__).resolve().parents[1]
CHECKED = '2026-12-04T00:00:00Z'


class KaohsiungSourceTests(unittest.TestCase):
    def source(self):
        sources = json.loads((ROOT / 'data/sources.json').read_text(encoding='utf-8'))['sources']
        selected = [s for s in sources if s['id'] == 'kaohsiung-smartcity']
        self.assertEqual(len(selected), 1, '核定高雄來源必須接到正式 sources/refresh')
        return selected[0]

    def html(self):
        return (ROOT / 'tests/fixtures/kaohsiung-smartcity.html').read_text(encoding='utf-8')

    def test_approved_source_is_configured_with_verified_scope_and_curl(self):
        source = self.source()
        self.assertEqual(source['url'], 'https://smartcity.org.tw/vendor.php?k=ks')
        self.assertEqual(source['transport'], 'curl')
        self.assertEqual(source['country_code'], 'TW')
        self.assertEqual(source['country'], '臺灣')
        self.assertEqual(source['timezone'], 'Asia/Taipei')
        self.assertEqual(set(source['topics']), {'長照', '遠距醫療', '智慧醫療'})
        for field in ('name', 'summary', 'classification_note'):
            self.assertIn('含醫療展區', source[field])
        self.assertEqual(source['organizer'], '高雄市政府、台灣智慧城市產業聯盟、台北市電腦公會')

    def test_real_short_html_flows_through_refresh_with_exact_dates(self):
        payload = updater.refresh([self.source()], {}, CHECKED, lambda _: self.html())
        self.assertEqual(payload['sources'][0]['status'], 'ok', payload['sources'][0]['error'])
        updater.validate_payload(payload)
        event = payload['events'][0]
        self.assertEqual((event['start_date'], event['end_date']), ('2027-03-18', '2027-03-20'))
        self.assertEqual(event['id'], 'kaohsiung-smartcity-2027')
        self.assertEqual(event['city'], '高雄')
        self.assertEqual(event['venue'], '高雄展覽館')
        self.assertIn('含醫療展區', event['title'])
        self.assertEqual(event['date_evidence'], '展出日期：2027年3月18日(四) 至3月20日(六)，共3天')

    def test_original_title_is_official_name_not_display_classification(self):
        source = self.source()
        self.assertEqual(source['title_original'], '{year} 高雄智慧城市展')
        event = updater.parse_event(source, self.html(), CHECKED)
        self.assertEqual(event['title_original'], '2027 高雄智慧城市展')
        self.assertIn('含醫療展區', event['title'])
        self.assertIn('含醫療展區', event['summary'])

    def assert_rejected_preserving_previous(self, html):
        source = self.source()
        previous = updater.refresh([source], {}, CHECKED, lambda _: self.html())
        updater.validate_payload(previous)
        later = '2026-12-11T00:00:00Z'
        payload = updater.refresh([source], previous, later, lambda _: html)
        updater.validate_payload(payload)
        self.assertEqual(payload['sources'][0]['status'], 'error')
        self.assertEqual(payload['events'], [dict(previous['events'][0], source_status='error')])
        self.assertEqual(payload['sources'][0]['last_success_at'], CHECKED)
        self.assertEqual(payload['last_success_at'], CHECKED)
        self.assertEqual(payload['last_full_success_at'], CHECKED)
        self.assertEqual(payload['generated_at'], later)
        first_attempt = updater.refresh([source], {}, later, lambda _: html)
        self.assertEqual(first_attempt['events'], [])
        self.assertIsNone(first_attempt['sources'][0]['last_success_at'])
        self.assertEqual(first_attempt['sources'][0]['status'], 'error')
        self.assertIsNone(first_attempt['last_success_at'])
        self.assertIsNone(first_attempt['last_full_success_at'])
        updater.validate_payload(first_attempt)

    def test_unreviewed_current_theme_and_body_notices_cannot_publish(self):
        pages = [('short', self.html())]
        private = os.environ.get('PRIVATE_KAOHSIUNG_HTML')
        if private:
            pages.append(('private', Path(private).read_text(encoding='utf-8')))
        theme = '「數位．綠色雙軸轉型 Digital and Green Transformation」'
        notices = (
            '本屆取消智慧醫療展區，不接受遠距醫療及高齡長照解決方案',
            '智慧醫療與高齡長照項目尚待審議，遠距醫療將另行公告',
            '新增智慧醫院展區，電子病歷方案適用資格另訂',
        )
        for name, html in pages:
            previous = updater.refresh([self.source()], {}, CHECKED, lambda _: html)
            updater.validate_payload(previous)
            self.assertEqual(previous['sources'][0]['status'], 'ok')
            changes = [('theme', html.replace(theme, notice)) for notice in notices]
            changes += [('prefix', html.replace('<div class="main_content_big font-bold">',
                        '<div class="main_content_big font-bold"><p>' + notice + '</p>', 1))
                        for notice in notices + ('下方參展區域與解決方案均為舊版，適用範圍另行公告',)]
            changes += [('registration', html.replace('報名日期：', notice + '。報名日期：', 1))
                        for notice in notices]
            changes += [('tail', html.replace('十三、 高雄展覽聯絡窗口',
                        '<p>' + notice + '</p>十三、 高雄展覽聯絡窗口')) for notice in notices]
            changes += [('theme_suffix', html.replace(theme, theme + '（適用資格另訂）')),
                        ('organizer', html.replace('主辦單位：', '主辦單位：智慧醫療項目另議；'))]
            for location, changed in changes:
                self.assertNotEqual(changed, html)
                for old in ({}, previous):
                    with self.subTest(page=name, location=location, prior=bool(old)):
                        calls = []
                        def transport(url):
                            calls.append(url)
                            return 'User-agent: *\nAllow: /' if url.endswith('/robots.txt') else changed
                        result = updater.refresh([self.source()], old, '2026-12-11T00:00:00Z',
                                                 updater.OfficialFetcher(transport))
                        updater.validate_payload(result)
                        self.assertEqual(result['sources'][0]['status'], 'error')
                        self.assertEqual(calls, ['https://smartcity.org.tw/robots.txt', self.source()['url']])
                        self.assertEqual(result['events'], [dict(previous['events'][0], source_status='error')] if old else [])
                        self.assertEqual(result['sources'][0]['last_success_at'], old.get('last_success_at'))
                        self.assertEqual(result['last_success_at'], old.get('last_success_at'))
                        self.assertEqual(result['last_full_success_at'], old.get('last_full_success_at'))

    def test_classification_requires_entire_positive_cells_and_solution_list(self):
        html = self.html()
        area = '智慧醫療<br>(含數位健康)'
        medical = '智慧醫院、數位醫療、遠距醫療、電子病歷、醫療雲端、穿戴監測、健康照護、高齡長照、AI診斷、醫療影像辨識'
        for changed in (
            html.replace(area, area + ' 本屆取消此展區'),
            html.replace(area, '不設置 ' + area),
            html.replace(area, area + '（規劃調整中）'),
            html.replace(area, area + ' 待另行通知'),
            html.replace('參展區域：', '參展區域：以下不予開放'),
            html.replace(medical, '本屆不接受以下解決方案： ' + medical),
            html.replace(medical, medical + ' 項目尚待審議'),
            html.replace('遠距醫療', '遠距醫療（非本屆項目）'),
            html.replace('參展解決方案<br>', '參展解決方案排除清單<br>'),
            html.replace('參展解決方案<br>', '參展解決方案（另議）<br>'),
            html.replace('智慧治理', '新分類須重新查核'),
            html.replace('其它\n', '其它、尚待查核的新方案\n'),
        ):
            with self.subTest(changed=changed):
                self.assertNotEqual(changed, html, '反例必須真的改變輸入')
                self.assert_rejected_preserving_previous(changed)

    def test_classification_must_remain_in_its_own_nested_table_and_list(self):
        html = self.html()
        for changed in (
            html.replace('table_vendor', 'other_table', 1),
            html.replace('<td width="20%">智慧醫療<br>(含數位健康)</td>',
                         '<td width="20%">智慧醫療</td><td>(含數位健康)</td>'),
            re.sub(r'<table class="table_vendor" style="text-align: center;">(.*?)</table>',
                   r'<div>\1</div>', html, count=1, flags=re.S),
            html.replace('參展解決方案<br>', '參展解決方案<br>本屆不接受：'),
        ):
            with self.subTest(changed=changed):
                self.assertNotEqual(changed, html)
                self.assert_rejected_preserving_previous(changed)

    def test_audited_positive_lists_allow_whitespace_parentheses_and_order_changes(self):
        html = self.html().replace('智慧醫療<br>(含數位健康)', '智慧醫療 <br>（含數位健康）')
        html = html.replace('智慧醫院、數位醫療、遠距醫療', '遠距醫療、 智慧醫院、\n數位醫療')
        event = updater.parse_event(self.source(), html, CHECKED)
        self.assertEqual(event['topics'], self.source()['topics'])
        self.assertIn('含醫療展區', event['summary'])

    def test_missing_medical_area_or_direct_solution_evidence_is_rejected(self):
        for original in ('智慧醫療', '(含數位健康)', '遠距醫療', '高齡長照'):
            with self.subTest(missing=original):
                self.assert_rejected_preserving_previous(self.html().replace(original, '一般應用'))

    def test_identity_requires_current_body_edition_not_old_head_or_navigation(self):
        stale_head = '<head><title>2027 高雄智慧城市展 參展辦法</title><script type="application/ld+json">{"startDate":"2025-01-01"}</script></head>'
        for changed in (
            self.html().replace('2027 高雄智慧城市展', '2027 臺北智慧城市展'),
            self.html().replace('2027 高雄智慧城市展', '2026 高雄智慧城市展'),
            self.html().replace('2027 高雄智慧城市展<br>\n    參展辦法', '其他活動'),
            self.html().replace('一、 展覽基本資料', '其他基本資料'),
            self.html() + '<p>2028 高雄智慧城市展 參展辦法 一、 展覽基本資料</p>',
        ):
            with self.subTest(changed=changed):
                self.assert_rejected_preserving_previous(stale_head + changed)
        self.assert_rejected_preserving_previous('<head><title>' + self.html() + '</title></head><body>其他活動</body>')

    def test_declared_duration_must_match_the_complete_inclusive_range(self):
        for duration in ('共2天', '共4天', '共0天'):
            with self.subTest(duration=duration):
                self.assert_rejected_preserving_previous(self.html().replace('共3天', duration))

    def test_competing_exhibition_date_or_venue_blocks_fail_closed(self):
        for extra in (
            '<p>展出日期：2027年4月1日(四) 至4月3日(六)，共3天</p>',
            '<p>展出地點：臺北南港展覽館</p>',
            '<p>展出日期：尚未公布</p>',
        ):
            with self.subTest(extra=extra):
                self.assert_rejected_preserving_previous(self.html() + extra)

    def test_curl_disables_local_config_and_proxy_without_weakening_tls(self):
        from types import SimpleNamespace
        with patch.object(updater.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=b'ok\n200')) as run:
            self.assertEqual(updater.curl_text(self.source()['url']), 'ok')
        args = run.call_args.args[0]
        self.assertEqual(args[:4], ['curl', '--disable', '--noproxy', '*'])
        for forbidden in ('-k', '--insecure', '--proxy-insecure', '--cacert', '--capath'):
            self.assertNotIn(forbidden, args)
        for required in ('--fail', '--proto', '--proto-redir', '--max-redirs', '--max-filesize', '--max-time', '--connect-timeout'):
            self.assertIn(required, args)
        self.assertEqual(args[args.index('--proto') + 1], '=https')
        self.assertEqual(args[args.index('--proto-redir') + 1], '=https')

    def test_cross_month_and_explicit_cross_year_ranges_keep_both_endpoints(self):
        official = '2027年3月18日(四) 至3月20日(六)，共3天'
        # Synthetic date variants, never written to the site's data/events.json.
        for window, expected in (
            ('2027年3月30日(二) 至4月1日(四)，共3天', ('2027-03-30', '2027-04-01')),
            ('2027年12月31日(五) 至2028年1月2日(日)，共3天', ('2027-12-31', '2028-01-02')),
        ):
            with self.subTest(window=window):
                event = updater.parse_event(self.source(), self.html().replace(official, window), CHECKED)
                self.assertEqual((event['start_date'], event['end_date']), expected)
                self.assertEqual(event['date_evidence'], '展出日期：' + window)
        future = self.html().replace('2027', '2028')
        event = updater.parse_event(self.source(), future, CHECKED)
        self.assertEqual((event['id'], event['start_date']), ('kaohsiung-smartcity-2028', '2028-03-18'))

    def test_every_character_of_the_date_window_must_be_consumed(self):
        official = '2027年3月18日(四) 至3月20日(六)，共3天'
        for window in (
            '3月18日(四) 至3月20日(六)，共3天',
            '2027年3月18日(四) 至20日(六)，共3天',
            '2027年3月18日(四) 至3月20日(六)',
            '2027年3月18日(四) 至3月19日(五) 至3月20日(六)，共3天',
            '2027年3月18日(四) 至3月20日(六)，共3天 2027年3月21日(日)',
            '2027年3月18日(四) 至3月20日(六)，共3天（暫定）',
            '2027年3月18日(四) 至3月20日(六)，共3天；2027年4月1日(四) 至4月3日(六)，共3天',
            '2027年12月31日(五) 至1月2日(日)，共3天',
            '2027年3月18日(四) 至2026年3月20日(六)，共3天',
            '2027年3月18日(四) 至4月20日(二)，共34天',
            '2027年2月30日(二) 至3月2日(二)，共3天',
            '尚未公布',
        ):
            with self.subTest(window=window):
                self.assert_rejected_preserving_previous(self.html().replace(official, window))

    def test_registration_deadline_briefing_and_old_metadata_dates_are_ignored(self):
        noise = ('<head><title>2025 高雄智慧城市展 參展辦法</title>'
                 '<meta content="2025-01-01"><script type="application/ld+json">'
                 '{"startDate":"2025-01-01","endDate":"2025-01-02"}</script></head>'
                 '<p>報名日期：2026年9月16日(三)起受理報名，至攤位額滿截止。</p>'
                 '<p>報名截止：2027年2月1日(一)；展前說明會：2027年1月20日(三)</p>')
        event = updater.parse_event(self.source(), noise + self.html() + noise, CHECKED)
        self.assertEqual((event['start_date'], event['end_date']), ('2027-03-18', '2027-03-20'))
        self.assertNotIn('2026', event['date_evidence'])

    def test_missing_or_duplicate_section_and_fields_are_rejected(self):
        for changed in (
            self.html().replace('二、 展覽資料', '二、 其他資料'),
            self.html().replace('三、 報名方式', ''),
            self.html().replace('(二)、', ''),
            self.html().replace('參展解決方案', '其他方案'),
            self.html() + '<p>二、 展覽資料</p>',
            self.html() + '<p>三、 報名方式</p>',
            self.html() + self.html(),
            self.html().replace('(二)、', '(一)、'),
        ):
            with self.subTest(changed=changed):
                self.assert_rejected_preserving_previous(changed)

    def test_only_the_exhibition_venue_field_can_prove_the_location(self):
        original = '高雄展覽館（高雄市前鎮區成功二路39號）'
        for venue in ('臺北南港展覽館', '高雄展覽館（地址未定）', original + ' 或 臺南大臺南會展中心'):
            with self.subTest(venue=venue):
                changed = self.html().replace(original, venue) + '<footer>' + original + '</footer>'
                self.assert_rejected_preserving_previous(changed)

    def test_classification_cannot_be_borrowed_from_footer_or_hidden_metadata(self):
        for term in ('智慧醫療', '遠距醫療', '高齡長照'):
            with self.subTest(term=term):
                changed = self.html().replace(term, '一般應用')
                changed += '<footer>智慧醫療 (含數位健康) 遠距醫療 高齡長照</footer>'
                changed += '<script>智慧醫療 (含數位健康) 遠距醫療 高齡長照</script>'
                self.assert_rejected_preserving_previous(changed)

    def test_cli_uses_real_curl_boundary_404_robots_and_atomic_schema_write(self):
        from types import SimpleNamespace
        source = self.source()
        urls = []
        current_html = self.html()

        def curl_wire(args, **kwargs):
            url = args[-1]
            urls.append(url)
            self.assertEqual(args[:4], ['curl', '--disable', '--noproxy', '*'])
            if url.endswith('/robots.txt'):
                return SimpleNamespace(returncode=22, stdout=b'\n404', stderr=b'not found')
            self.assertEqual(url, source['url'])
            return SimpleNamespace(returncode=0, stdout=current_html.encode('utf-8') + b'\n200', stderr=b'')

        with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as directory:
            config, output = Path(directory)/'sources.json', Path(directory)/'events.json'
            config.write_text(json.dumps({'sources': [source]}), encoding='utf-8')
            with patch.object(updater.subprocess, 'run', side_effect=curl_wire), patch.object(updater, 'request_text', side_effect=AssertionError('本來源必須使用 curl')), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(updater.main(['--sources', str(config), '--output', str(output)]), 0)
                first = json.loads(output.read_text(encoding='utf-8'))
                updater.validate_payload(first)
                self.assertEqual(first['sources'][0]['status'], 'ok')
                self.assertEqual(first['events'][0]['start_date'], '2027-03-18')
                self.assertEqual(first['refresh_interval_hours'], 168)
                current_html = current_html.replace('共3天', '共4天')
                self.assertEqual(updater.main(['--sources', str(config), '--output', str(output)]), 0)
                failed = json.loads(output.read_text(encoding='utf-8'))
                updater.validate_payload(failed)
                self.assertEqual(failed['events'], [dict(first['events'][0], source_status='error')])
                self.assertEqual(failed['sources'][0]['last_success_at'], first['sources'][0]['last_success_at'])
                self.assertEqual(updater.main(['--validate', '--output', str(output)]), 0)
                self.assertEqual(updater.main(['--health', '--output', str(output)]), 1)
            self.assertEqual(urls, ['https://smartcity.org.tw/robots.txt', source['url']] * 2)
            self.assertEqual(list(Path(directory).glob('.events-*.tmp')), [])

    def test_fragment_or_non_rules_robots_never_fetches_or_publishes(self):
        source = self.source()
        previous = updater.refresh([source], {}, CHECKED, lambda _: self.html())
        later = '2026-12-11T00:00:00Z'
        for body in ('<h1>Access denied</h1>', '<div>Too Many Requests</div>',
                     '<p>temporarily unavailable</p>', 'Too Many Requests',
                     'Error: Access denied', 'Status: 429 Too Many Requests',
                     'Gateway-Result: Backend unavailable', 'X-Policy: pending',
                     'User-agent: *\nAllow: /\nX-Policy: restricted',
                     'Allow: /', 'User-agent: \nAllow: /',
                     'User-agent: *\nCrawl-delay: pending',
                     'Sitemap: unavailable', 'Host: temporarily unavailable',
                     'User-agent: *\nAllow: /\n<section>maintenance</section>'):
            for old in ({}, previous):
                with self.subTest(body=body, prior=bool(old)):
                    calls = []
                    def transport(url):
                        calls.append(url)
                        return body if url.endswith('/robots.txt') else self.html()
                    payload = updater.refresh([source], old, later, updater.OfficialFetcher(transport))
                    updater.validate_payload(payload)
                    self.assertEqual(payload['sources'][0]['status'], 'error')
                    self.assertEqual(calls, ['https://smartcity.org.tw/robots.txt'])
                    self.assertEqual(payload['sources'][0]['last_success_at'], old.get('last_success_at'))
                    self.assertEqual(payload['last_success_at'], old.get('last_success_at'))
                    self.assertEqual(payload['last_full_success_at'], old.get('last_full_success_at'))
                    expected = [dict(previous['events'][0], source_status='error')] if old else []
                    self.assertEqual(payload['events'], expected)

    def test_plain_robots_comments_directives_and_status_policy_are_preserved(self):
        from email.message import Message
        from urllib.error import HTTPError
        for robots, allowed in (
            ('# <h1>documentation only</h1>\nUser-agent: *\nAllow: /', True),
            ('\ufeffUser-agent: *\nDisallow: /private\nSitemap: https://smartcity.org.tw/map.xml', True),
            ('# comment-only rules\n', True), ('', True),
            ('Sitemap: https://smartcity.org.tw/map.xml\nHost: smartcity.org.tw', True),
            ('User-agent: *\nCrawl-delay: 5\nRequest-rate: 2/10\nAllow: /', True),
            ('User-agent: CareExhibitionDirectory\nDisallow:\n\nUser-agent: *\nDisallow: /', True),
            ('User-agent: *\nDisallow: /', False),
            (404, True), (410, True), (403, False), (429, False),
        ):
            with self.subTest(robots=robots):
                calls = []
                def transport(url):
                    calls.append(url)
                    if url.endswith('/robots.txt'):
                        if isinstance(robots, int):
                            raise HTTPError(url, robots, 'robots', Message(), None)
                        return robots
                    return self.html()
                fetcher = updater.OfficialFetcher(transport)
                if allowed:
                    self.assertEqual(fetcher(self.source()), self.html())
                else:
                    with self.assertRaisesRegex(ValueError, 'robots'):
                        fetcher(self.source())
                self.assertEqual(len(calls), 2 if allowed else 1)

    def test_robots_http_error_response_is_closed_before_policy_decision(self):
        from email.message import Message
        from urllib.error import HTTPError
        for status in (404, 410, 403):
            with self.subTest(status=status):
                missing = HTTPError('https://smartcity.org.tw/robots.txt', status, 'robots', Message(), None)
                def transport(url):
                    if url.endswith('/robots.txt'):
                        raise missing
                    return self.html()
                fetcher = updater.OfficialFetcher(transport)
                try:
                    if status == 403:
                        with self.assertRaisesRegex(ValueError, 'robots'):
                            fetcher(self.source())
                    else:
                        self.assertEqual(fetcher(self.source()), self.html())
                    self.assertTrue(missing.fp.closed, 'HTTPError response body must be closed')
                finally:
                    missing.close()

    def test_unknown_numbered_fields_cannot_hide_new_unreviewed_exhibition_data(self):
        changed = self.html().replace('三、 報名方式', '(五)、 新增展出日期 2027年4月1日 三、 報名方式')
        self.assert_rejected_preserving_previous(changed)

    def test_old_navigation_identity_cannot_mask_a_different_current_body(self):
        navigation = '<nav>2027 高雄智慧城市展 參展辦法 一、 展覽基本資料</nav>'
        current_body = self.html().replace('2027 高雄智慧城市展', '2027 臺北智慧城市展')
        self.assert_rejected_preserving_previous(navigation + current_body)

    def test_competing_current_city_headings_cannot_share_exhibition_fields(self):
        html = self.html()
        for city in ('臺北', '台北', '臺南', '高雄以外城市'):
            with self.subTest(city=city):
                changed = html.replace('二、 展覽資料', f'<h2>2027 {city}智慧城市展 參展辦法</h2>二、 展覽資料')
                self.assert_rejected_preserving_previous(changed)

    def test_stale_navigation_cannot_replace_current_body_heading_or_basic_section(self):
        html = self.html()
        nav = '<nav>2027 高雄智慧城市展 參展辦法 一、 展覽基本資料</nav>'
        current = html.replace('2027 高雄智慧城市展', '2027 臺北智慧城市展').replace('一、 展覽基本資料', '一、 展覽基本資訊')
        for index, changed in enumerate((
            nav + current,
            nav + html.replace('一、 展覽基本資料', '一、 展覽基本資訊'),
            html.replace('main_content_big', 'unreviewed_body'),
            html.replace('<div class="main_content_big font-bold">', '').removesuffix('</div>\n'),
            html.replace('展覽主題：', '其他主題：'),
            html.replace('主辦單位：', '其他單位：'),
            html.replace('二、 展覽資料', '<div class="main_content_big font-bold">二、 展覽資料') + '</div>',
        )):
            with self.subTest(case=index):
                self.assertNotEqual(changed, html)
                self.assert_rejected_preserving_previous(changed)

    def test_body_identity_data_and_registration_are_direct_ordered_siblings(self):
        html = self.html()
        for index, changed in enumerate((
            html.replace('二、 展覽資料', '</div>二、 展覽資料'),
            html.replace('二、 展覽資料', '<article>二、 展覽資料').replace('三、 報名方式', '</article>三、 報名方式'),
            html.replace('一、 展覽基本資料', '一、 展覽基本資料 限定另行公告'),
            html.replace('二、 展覽資料', '二、 展覽資料（排除清單）'),
            html.replace('三、 報名方式', '三、 報名方式（未定）'),
        )):
            with self.subTest(case=index):
                self.assert_rejected_preserving_previous(changed)

    def test_current_body_ignores_stale_navigation_and_taipei_registration_office(self):
        nav = '<nav>2025 臺北智慧城市展 參展辦法 一、 展覽基本資訊</nav>'
        event = updater.parse_event(self.source(), nav + self.html(), CHECKED)
        self.assertEqual((event['city'], event['venue']), ('高雄', '高雄展覽館'))
        self.assertEqual(event['start_date'], '2027-03-18')


if __name__ == '__main__':
    unittest.main()
