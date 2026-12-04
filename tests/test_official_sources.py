"""以官方原文短片段回歸驗證目前所有來源 adapter（完全離線）。"""
import html
import json
from pathlib import Path
import unittest

from scripts.update_events import parse_event

ROOT = Path(__file__).resolve().parents[1]


class OfficialAdaptersTests(unittest.TestCase):
    def test_every_configured_source_parses_its_real_official_date_window(self):
        sources = json.loads((ROOT / 'data/sources.json').read_text(encoding='utf-8'))['sources']
        fixtures = json.loads((ROOT / 'tests/fixtures/official-windows.json').read_text(encoding='utf-8'))['fixtures']
        self.assertEqual({s['id'] for s in sources}, {f['source_id'] for f in fixtures})
        for source in sources:
            fixture = next(f for f in fixtures if f['source_id'] == source['id'])
            with self.subTest(source=source['id']):
                if fixture.get('html_fixture'):
                    text = (ROOT / 'tests/fixtures' / fixture['html_fixture']).read_text(encoding='utf-8')
                else:
                    text = html.escape(' '.join(fixture['official_text_excerpts']))
                event = parse_event(source, text, fixture['checked_at'])
                self.assertEqual(event['start_date'], fixture['expected_start_date'])
                self.assertEqual(event['end_date'], fixture['expected_end_date'])
                self.assertEqual(event['source_url'], fixture['url'])


if __name__ == '__main__':
    unittest.main()
