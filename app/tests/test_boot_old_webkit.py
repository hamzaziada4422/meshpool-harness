"""An old system WebKit (no container queries or color-mix) is told to update Safari, in plain words, instead of showing a broken layout."""
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


def test_the_page_checks_for_the_webkit_features_the_layout_needs():
    s = (UI / "index.html").read_text(encoding="utf-8")
    assert "container-type:inline-size" in s and "color-mix(" in s and "oldWebkit" in s
    assert "Software Update" in s and "latest Safari" in s
    assert s.index("oldWebkit") < s.index("/ui/shell.js")          # before the app starts
