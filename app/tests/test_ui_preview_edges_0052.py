"""Edges of the file preview (UXPREVIEW), in the real app in Chromium: the file changes or goes while a page fills the
window, a table with nothing left in it, and a half-written message in the chat that "Change this slide" opens."""
from __future__ import annotations

from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import _code_chat, _fake_chat, app, page  # noqa: E402,F401
from test_ui_preview_full_0052 import _open, _pdf  # noqa: E402


def test_a_file_that_gets_shorter_or_goes_while_a_page_fills_the_window(page, app):  # noqa: F811
    _code_chat(page, app["work"])
    _open(page, app, _pdf(app, "Live.pdf", 5), ".pv-pg")
    page.evaluate("pvGo(4)")
    page.focus(".pv-pagewrap")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('.fv-say b')?.textContent === '5 / 5'")
    _pdf(app, "Live.pdf", 2)
    page.evaluate("r => pvRefresh(r, ['Live.pdf'])", app["work"])
    page.wait_for_function("() => document.querySelector('.fv-say b')?.textContent === '2 / 2'", timeout=30000)      # the last page it still has
    page.wait_for_function("() => /Page heading 2/.test(document.querySelector('.fv-page .sr').textContent)")
    (Path(app["work"]) / "Live.pdf").unlink()
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("Escape")
    assert page.evaluate("[!document.querySelector('.pvfull'), document.querySelector('#pvp').hidden]") == [True, False]
    page.keyboard.press("Escape")
    page.wait_for_function("() => document.querySelector('#pvp').hidden")
    assert page.errors == [], page.errors


def test_the_arrows_in_a_table_with_no_rows_left_do_no_harm(page, app):  # noqa: F811
    (Path(app["work"]) / "few.csv").write_text("1,2\n3,4\n", encoding="utf-8")
    _code_chat(page, app["work"])
    _open(page, app, "few.csv", ".pv-sheet tbody td")
    page.fill(".pv-filter", "nothing like this")
    page.wait_for_function("() => !document.querySelector('.pv-sheet tbody td')")
    page.focus(".pv-sheet table")
    for k in ("ArrowDown", "ArrowUp", "Control+End", "PageDown", "ArrowRight"):
        page.keyboard.press(k)
    assert page.inner_text(".pv-fxbar") == "Column B"
    page.fill(".pv-filter", "")
    page.wait_for_function("() => document.querySelectorAll('.pv-sheet tbody tr').length === 2")
    page.focus(".pv-sheet table")
    page.keyboard.press("ArrowDown")
    assert page.inner_text(".pv-fxbar") == "B1: 2"
    assert page.errors == [], page.errors


def test_change_this_slide_keeps_what_was_half_written_there(page):  # noqa: F811
    _fake_chat(page)
    page.fill("#input", "half a thought")
    page.evaluate("dvAsk(3)")
    assert page.input_value("#input") == "half a thought\nOn slide 3, "
    page.fill("#input", "On slide 3, make it blue")
    page.evaluate("dvAsk(4)")
    assert page.input_value("#input") == "On slide 4, make it blue"
