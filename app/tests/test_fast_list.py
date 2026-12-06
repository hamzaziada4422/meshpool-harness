"""The pr-fast CI job installs neither Chromium nor LibreOffice, so no file in fast_tests.txt may drive a browser."""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
BROWSER = re.compile(r"playwright\.sync_api|sync_playwright|async_playwright|from test_ui_\w+ import")


def test_fast_files_exist_and_need_no_browser():
    names = [ln.split("#")[0].strip() for ln in (HERE / "fast_tests.txt").read_text(encoding="utf-8").splitlines()]
    names = [n for n in names if n]
    assert 60 <= len(names) <= 120
    bad = [n for n in names if not (HERE / n).is_file() or n != Path(__file__).name and BROWSER.search((HERE / n).read_text(encoding="utf-8"))]
    assert not bad, bad
