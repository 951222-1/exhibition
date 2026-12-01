"""每週排程與網站更新週期的靜態回歸檢查。"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WeeklyScheduleTests(unittest.TestCase):
    def test_only_monday_0017_utc_is_scheduled(self):
        workflow = (ROOT / '.github/workflows/site.yml').read_text(encoding='utf-8')
        cron = re.findall(r"^\s*-\s*cron:\s*['\"]([^'\"]+)['\"]", workflow, re.M)
        self.assertEqual(cron, ['17 0 * * 1'])
        self.assertIn('workflow_dispatch:', workflow)
        self.assertIn('run: python scripts/update_events.py --discover', workflow)


if __name__ == '__main__':
    unittest.main()
