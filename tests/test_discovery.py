"""官方名錄探索的離線測試；合成資料只留在測試，不作正式網站資料。"""
import unittest
from scripts import discovery


class DiscoveryURLTests(unittest.TestCase):
    def test_canonical_url_drops_tracking_but_preserves_event_query(self):
        self.assertEqual(discovery.canonical_url('/fair?id=care&utm_source=mail#visit', 'https://organizer.example.org/calendar/'),
                         'https://organizer.example.org/fair?id=care')
        for value in ['http://organizer.example.org/fair', 'javascript:alert(1)', 'https://user:pass@organizer.example.org',
                      'https://127.0.0.1/a', 'https://[::1]/a', 'https://localhost/a', 'https://organizer.local/a',
                      'https://organizer.example.org:9333/a', 'https://organizer.example.org/a%xy']:
            with self.subTest(url=value), self.assertRaises(ValueError):
                discovery.canonical_url(value)
    def test_link_extraction_is_bounded_deduplicated_and_never_invents_links(self):
        html = '''<a href="/care">Medical <span>Care</span> Expo</a>
        <a href="/care?utm_source=dup">duplicate</a><a href="https://127.0.0.1/private">unsafe</a>
        <a href="javascript:alert(1)">unsafe</a><a href="/guide.pdf">guide</a>
        <script>"<a href='/fake'>Medical fake</a>"</script>
        <a href="/another">Assistive fair</a>'''
        result = discovery.extract_links(html, 'https://organizer.example.org/calendar', limit=2)
        self.assertEqual(result, [
            {'url': 'https://organizer.example.org/care', 'anchor': 'Medical Care Expo'},
            {'url': 'https://organizer.example.org/another', 'anchor': 'Assistive fair'},
        ])
    def test_network_guard_blocks_untrusted_hosts_private_dns_and_redirects(self):
        from urllib.request import Request
        public = lambda *args, **kwargs: [(2, 1, 6, '', ('93.184.216.34', 443))]
        private = lambda *args, **kwargs: [(2, 1, 6, '', ('127.0.0.1', 443))]
        hosts = {'organizer.example.org'}
        self.assertEqual(discovery.require_public_url('https://organizer.example.org/fair', hosts, resolver=public), 'https://organizer.example.org/fair')
        for url, resolver in [('https://evil.example.org/fair', public), ('https://organizer.example.org/fair', private)]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                discovery.require_public_url(url, hosts, resolver=resolver)
        handler = discovery.OfficialRedirects(hosts, resolver=public)
        with self.assertRaises(ValueError):
            handler.redirect_request(Request('https://organizer.example.org/fair'), None, 302, 'Found', {}, 'https://evil.example.org/private')


class DiscoveryRunTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {'id':'official', 'name':'官方測試名錄', 'kind':'messe', 'url':'https://organizer.example.org/calendar'}
        self.config = {'catalogs':[self.catalog], 'max_catalog_pages':3, 'max_detail_pages':2, 'max_candidates':10, 'max_runtime_seconds':240}
        self.record = {
            'catalog_id':'official', 'catalog_url':self.catalog['url'], 'record_id':'fixture',
            'name':'Assistive Fair', 'start_date':'2027-09-08', 'end_date':'2027-09-10',
            'official_url':'https://new-fair.example.org/', 'detail_url':'https://new-fair.example.org/',
            'country':'泰國', 'country_code':'TH', 'city':'Bangkok', 'timezone':'Asia/Bangkok',
            'venue':'Test Hall', 'organizer':'Approved Organizer', 'topics':['輔具'],
            'topic_evidence':'Assistive technology', 'date_evidence':'2027-09-08–2027-09-10',
            'venue_evidence':'Test Hall, Bangkok, Thailand', 'detail_kind':'messe_landing', 'approved_organizer':True,
        }
        self.base = {'schema_version':1, 'generated_at':'2026-12-01T00:00:00Z', 'timezone':'Asia/Taipei',
                     'refresh_interval_hours':168, 'freshness_grace_hours':48,
                     'events':[], 'sources':[], 'last_success_at':None, 'last_full_success_at':None}
        self.calls, self.granted = [], []
        calls, granted = self.calls, self.granted
        class Client:
            def grant_host(self, url):
                granted.append(url)
            def fetch(self, url):
                calls.append(url)
                return {'html':'fixture only', 'url':url}
        self.client = Client()
        self.parser = lambda html, catalog, url: {'records':[dict(self.record)], 'next_pages':[]}
        self.verifier = lambda row, html, url: {**row, 'detail_evidence':'Official date and venue verified'}

    def test_verified_new_exhibition_is_published_and_retained_as_a_tracked_source(self):
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, self.parser, self.verifier)
        self.assertEqual(len(result['events']), 1)
        self.assertEqual(len(result['sources']), 1)
        self.assertEqual(result['events'][0]['title'], 'Assistive Fair')
        self.assertEqual(result['events'][0]['origin'], 'official_catalog')
        self.assertEqual(result['events'][0]['source_url'], self.catalog['url'])
        self.assertEqual(result['sources'][0]['status'], 'ok')
        self.assertEqual(result['discovery']['new_events'], 1)
        self.assertEqual(self.granted, [self.record['official_url']])
        from scripts.update_events import validate_payload
        validate_payload(result)
    def test_unapproved_organizer_is_a_candidate_without_requesting_its_website(self):
        self.record['approved_organizer'] = False
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, self.parser, self.verifier)
        self.assertEqual(result['events'], [])
        self.assertEqual(self.granted, [])
        self.assertEqual(self.calls, [self.catalog['url']])
        self.assertEqual(len(result['discovery']['candidates']), 1)

    def test_second_week_keeps_first_seen_and_updates_in_place(self):
        first = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, self.parser, self.verifier)
        result = discovery.run_discovery(self.config, first, self.base, '2026-12-08T00:00:00Z', self.client, self.parser, self.verifier)
        self.assertEqual(len(result['events']), 1)
        self.assertEqual(result['events'][0]['id'], first['events'][0]['id'])
        self.assertEqual(result['events'][0]['first_seen_at'], first['events'][0]['first_seen_at'])
        self.assertEqual(result['events'][0]['last_verified_at'], '2026-12-08T00:00:00Z')
        self.assertEqual(result['discovery']['new_events'], 0)

    def test_catalog_failure_retains_verified_event_without_claiming_success(self):
        first = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, self.parser, self.verifier)
        def offline(_):
            raise OSError('模擬名錄無法連線')
        self.client.fetch = offline
        result = discovery.run_discovery(self.config, first, self.base, '2026-12-08T00:00:00Z', self.client, self.parser, self.verifier)
        self.assertEqual(result['events'], [dict(first['events'][0], source_status='error')])
        self.assertEqual(result['sources'][0]['status'], 'error')
        self.assertEqual(result['sources'][0]['last_success_at'], '2026-12-01T00:00:00Z')
        self.assertEqual(result['discovery']['catalogs'][0]['last_success_at'], '2026-12-01T00:00:00Z')
        self.assertEqual(result['last_full_success_at'], first['last_full_success_at'])
    def test_follows_real_pagination_once_and_marks_page_limit_incomplete(self):
        root = self.catalog['url']
        second = root + '?page=2'
        third = root + '?page=3'
        def parser(html, catalog, url):
            if url == root:
                return {'records':[], 'next_pages':[second, second]}
            return {'records':[dict(self.record)], 'next_pages':[third]}
        self.config['max_catalog_pages'] = 2
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, parser, self.verifier)
        self.assertEqual(self.calls.count(root), 1)
        self.assertEqual(self.calls.count(second), 1)
        self.assertNotIn(third, self.calls)
        self.assertEqual(len(result['events']), 1)
        self.assertEqual(result['discovery']['catalogs'][0]['pages_checked'], 2)
        self.assertEqual(result['discovery']['catalogs'][0]['status'], 'partial')
    def test_duplicate_listing_and_existing_base_series_are_not_added_again(self):
        self.parser = lambda html, catalog, url: {'records':[dict(self.record), dict(self.record)], 'next_pages':[]}
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, self.parser, self.verifier)
        self.assertEqual(result['discovery']['new_events'], 1)
        self.assertEqual(self.calls.count(self.record['detail_url']), 1)
        event = dict(result['events'][0], id='existing-2027', source_id='existing')
        event.pop('origin')
        self.base.update(events=[event], sources=[{'id':'existing','name':event['title'],'url':event['official_url'],
                         'status':'ok','last_attempt_at':'2026-12-01T00:00:00Z','last_success_at':'2026-12-01T00:00:00Z','error':None,'event_count':1}])
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, self.parser, self.verifier)
        self.assertEqual(len(result['events']), 1)
        self.assertEqual(result['events'][0]['id'], 'existing-2027')
        self.assertEqual(result['discovery']['new_events'], 0)
    def test_conflicting_dates_for_same_series_and_year_are_not_published(self):
        conflict = dict(self.record, start_date='2027-09-09', end_date='2027-09-11')
        parser = lambda html, catalog, url: {'records':[dict(self.record), conflict], 'next_pages':[]}
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, parser, self.verifier)
        self.assertEqual(result['events'], [])
        self.assertEqual(result['discovery']['new_events'], 0)
        self.assertTrue(result['discovery']['candidates'])
        self.assertEqual(self.granted, [])
    def test_detail_attempt_limit_keeps_excess_items_pending_without_fetch(self):
        records = [dict(self.record, name='Assistive ' + letter, official_url='https://new-fair.example.org/' + letter,
                        detail_url='https://new-fair.example.org/' + letter) for letter in 'ABC']
        parser = lambda html, catalog, url: {'records':records, 'next_pages':[]}
        self.config['max_detail_pages'] = 1
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, parser, self.verifier)
        self.assertEqual(len(result['events']), 1)
        self.assertEqual(len(self.granted), 1)
        self.assertEqual(len(result['discovery']['candidates']), 2)
        self.assertEqual(result['discovery']['detail_attempts'], 1)
    def test_zero_runtime_budget_makes_no_network_request(self):
        self.config['max_runtime_seconds'] = 0
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, self.parser, self.verifier)
        self.assertEqual(self.calls, [])
        self.assertEqual(result['events'], [])
        self.assertNotEqual(result['discovery']['status'], 'ok')
    def test_historical_new_rows_do_not_starve_upcoming_discovery_budget(self):
        old = dict(self.record, name='Old Assistive Fair', start_date='2025-09-08', end_date='2025-09-10')
        parser = lambda html, catalog, url: {'records':[old, dict(self.record)], 'next_pages':[]}
        self.config['max_detail_pages'] = 1
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, parser, self.verifier)
        self.assertEqual(len(result['events']), 1)
        self.assertEqual(result['events'][0]['title'], self.record['name'])
        self.assertEqual(result['events'][0]['start_date'], self.record['start_date'])
        self.assertEqual(result['discovery']['detail_attempts'], 1)
    def test_invalid_new_event_is_pending_without_poisoning_other_data(self):
        self.record.update(start_date='2027-01-01', end_date='2027-03-01')
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, self.parser, self.verifier)
        self.assertEqual(result['events'], [])
        self.assertEqual(len(result['discovery']['candidates']),1)
    def test_public_evidence_stores_short_facts_not_full_marketing_paragraphs(self):
        self.record['topic_evidence'] = 'Full original product catalogue paragraph'
        self.verifier = lambda row, html, url: {**row,'detail_evidence':'8-10 September 2027 | BITEC, Bangkok, Thailand | Join us from a long marketing paragraph'}
        result = discovery.run_discovery(self.config, {}, self.base, '2026-12-01T00:00:00Z', self.client, self.parser, self.verifier)
        event = result['events'][0]
        self.assertIn('BITEC', event['date_evidence'])
        self.assertNotIn('Join us', event['date_evidence'])
        self.assertNotIn('Full original', event['topic_evidence'])


if __name__ == '__main__':
    unittest.main()
