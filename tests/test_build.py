"""發布目錄只包含網站必需檔案，不把 Git、測試或設定一起公開。"""
import os
from pathlib import Path
import tempfile
import unittest

from scripts import build_site as builder


class BuildTests(unittest.TestCase):
    def test_build_copies_only_public_assets_and_supports_subpath_hosting(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as directory:
            root = Path(directory)
            files = {
                "index.html": '<link href="./assets/style.css">',
                "assets/style.css": 'body { color: black; }',
                "assets/app.js": 'export {};',
                "assets/core.mjs": 'export {};',
                "data/events.json": '{}',
                "data/sources.json": '{"internal_config":true}',
                "README.md": 'not public artifact',
            }
            for name, content in files.items():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            builder.build_site(root)
            site = root / "_site"
            self.assertTrue((site / "index.html").exists())
            self.assertTrue((site / "assets/core.mjs").exists())
            self.assertTrue((site / "data/events.json").exists())
            self.assertTrue((site / ".nojekyll").exists())
            self.assertFalse((site / "data/sources.json").exists())
            self.assertFalse((site / "README.md").exists())
            builder.build_site(root)
            self.assertTrue((site / "index.html").exists())


if __name__ == "__main__":
    unittest.main()
