"""探索必須接到真正 CLI 與寫檔流程；本檔只用明確測試注入，不發網路請求。"""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import update_events as updater

ROOT = Path(__file__).resolve().parents[1]


class DiscoveryCLITests(unittest.TestCase):
    def test_discovery_cli_writes_merged_payload_and_uses_configured_catalogs(self):
        self.assertTrue(hasattr(updater, 'run_discovery'), 'CLI 尚未串接官方名錄探索')
        source = json.loads((ROOT / 'data/sources.json').read_text(encoding='utf-8'))['sources'][0]
        fixture = json.loads((ROOT / 'tests/fixtures/official-windows.json').read_text(encoding='utf-8'))['fixtures'][0]
        html = ' '.join(fixture['official_text_excerpts'])
        seen = []
        def explore(config, previous, base, checked_at, client):
            seen.append(config['catalogs'])
            return {**base, 'discovery':{'mode':'official_catalogs','status':'ok','catalogs':[], 'new_events':0,'candidates':[]}}
        with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as directory:
            sources = Path(directory) / 'sources.json'
            output = Path(directory) / 'events.json'
            sources.write_text(json.dumps({'sources':[source]}), encoding='utf-8')
            with patch.object(updater, 'run_discovery', side_effect=explore), patch.object(updater, 'OfficialFetcher', return_value=lambda _:html), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(updater.main(['--sources',str(sources),'--output',str(output),'--discover']),0)
            result = json.loads(output.read_text(encoding='utf-8'))
            updater.validate_payload(result)
            self.assertEqual(result['discovery']['mode'], 'official_catalogs')
            self.assertEqual(len(seen),1)
            self.assertEqual(len(seen[0]),2)
    def test_plain_refresh_cannot_silently_delete_discovered_events(self):
        source = json.loads((ROOT / 'data/sources.json').read_text(encoding='utf-8'))['sources'][0]
        fixture = json.loads((ROOT / 'tests/fixtures/official-windows.json').read_text(encoding='utf-8'))['fixtures'][0]
        previous = updater.refresh([source], {}, '2026-12-01T00:00:00Z', lambda _:' '.join(fixture['official_text_excerpts']))
        previous['events'][0]['origin'] = 'official_catalog'
        with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as directory:
            sources, output = Path(directory)/'sources.json', Path(directory)/'events.json'
            sources.write_text(json.dumps({'sources':[source]}), encoding='utf-8')
            updater.write_payload(output, previous)
            before = output.read_bytes()
            with patch.object(updater, 'OfficialFetcher', side_effect=AssertionError('不可先發網路請求')):
                with self.assertRaisesRegex(ValueError, '--discover'):
                    updater.main(['--sources',str(sources),'--output',str(output)])
            self.assertEqual(output.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
