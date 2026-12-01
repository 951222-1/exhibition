"""建立最小 GitHub Pages 發布目錄，不需套件安裝或打包器。"""
from pathlib import Path
import shutil


PUBLIC_FILES = ("index.html", "assets/style.css", "assets/app.js", "assets/core.mjs", "data/events.json")


def build_site(root):
    root = Path(root).resolve()
    target = root / "_site"
    if target.is_symlink():
        raise ValueError("拒絕覆寫符號連結發布目錄")
    if target.exists():
        if any(target.iterdir()) and not (target / ".exhibition-build").exists():
            raise ValueError("_site 含有非本程式產生的檔案；拒絕刪除")
        shutil.rmtree(target)
    for name in PUBLIC_FILES:
        source = root / name
        if not source.is_file() or source.is_symlink():
            raise ValueError(f"缺少必要網站檔案或檔案為符號連結：{name}")
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    (target / ".nojekyll").touch()
    (target / ".exhibition-build").write_text("generated\n", encoding="utf-8")
    return target


if __name__ == "__main__":
    print(build_site(Path(__file__).resolve().parents[1]))
