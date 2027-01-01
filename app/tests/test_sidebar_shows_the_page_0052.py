"""The sidebar names and highlights the page on screen. The plugins page sat under "More" in Chat and had its own row
called "Plugins" in Code, and a page opened from Settings lit up "More" (or nothing at all in Code). A page without a
fixed row now gets its own row, by its own name, while it is open. A real app; skipped where no Chromium starts."""
from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest

from f1_support import App, new_page, sync_api

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
PAGES = {"projects": "Projects", "artifacts": "Artifacts", "scheduled": "Scheduled", "memory": "Memory", "work": "Recap", "plugins": "Plugins"}
ROWS = "() => [...document.querySelectorAll('.nav [data-nv]')].map(b => [b.querySelector('span').textContent, b.classList.contains('on'), b.getAttribute('aria-current')])"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("nav52"), _free_port(), _free_port())
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 860)
        yield pg
        b.close()
    app.stop()


def _mode(page, mode):
    page.evaluate("m => setAppMode3(m)", mode)
    page.wait_for_function("m => S.mode === m", arg=mode)


def _lit(page):
    return [n for n, on, _ in page.evaluate(ROWS) if on]


@pytest.mark.parametrize("mode", ["chat", "code"])
def test_every_page_lights_its_own_row(page, mode):
    _mode(page, mode)
    base = [r[0] for r in page.evaluate(ROWS)]
    for name, label in PAGES.items():
        page.evaluate("n => goPage(n)", name)
        rows = page.evaluate(ROWS)
        assert _lit(page) == [label], (mode, name, rows)
        assert [r[0] for r in rows if r[2] == "page"] == [label], (mode, name, rows)      # said to a screen reader too
        names = [r[0] for r in rows]
        assert len(set(names)) == len(names) and names[-1] == "More", (mode, name, names)
    page.evaluate("() => newThread()")
    assert [r[0] for r in page.evaluate(ROWS)] == base                                    # the extra row goes with its page


def test_the_plugins_page_has_one_name_in_both_modes(page):
    seen = {}
    for mode in ("chat", "code"):
        _mode(page, mode)
        page.evaluate("() => goPage('plugins')")
        page.wait_for_selector(".gh h1")
        seen[mode] = (_lit(page), page.inner_text(".gh h1"))
    assert seen["chat"] == seen["code"] == (["Plugins"], "Plugins"), seen


@pytest.mark.parametrize("mode", ["chat", "code"])
def test_a_page_opened_from_settings_is_the_one_lit(page, mode):
    _mode(page, mode)
    page.evaluate("() => openSettings()")
    page.click("#madv summary")
    page.click(".mnav [data-g='scheduled']")
    page.wait_for_function("() => !document.querySelector('.modal') && S.page === 'scheduled'")
    assert _lit(page) == ["Scheduled"]


def test_going_from_page_to_page_and_back_moves_the_light(page):
    _mode(page, "chat")
    page.evaluate("() => goPage('scheduled')")
    page.evaluate("() => goPage('artifacts')")
    assert _lit(page) == ["Artifacts"]
    page.evaluate("() => history.back()")
    page.wait_for_function("() => S.page === 'scheduled'")
    assert _lit(page) == ["Scheduled"]
    assert page.errors == [], page.errors


@pytest.mark.parametrize("path", ["import-context", "memory/learned"])
def test_an_answer_for_the_memory_page_does_not_draw_over_the_page_opened_after_it(page, path):
    held = []
    _mode(page, "chat")
    page.route(f"**/api/{path}*", lambda route: held.append(route))
    try:
        page.evaluate("t => { MIMP.hist = null; MIMP.loading = false; MEM.tab = t; goPage('memory'); }",
                      "learned" if path == "memory/learned" else "memory")
        for _ in range(100):
            if held:
                break
            page.wait_for_timeout(50)
        assert held
        page.evaluate("() => goPage('plugins')")
        page.wait_for_selector(".gh h1")
        with page.expect_response(f"**/api/{path}*"):
            held[0].continue_()
        page.wait_for_function("() => !MIMP.loading")
        page.wait_for_timeout(200)
        assert (page.evaluate("S.page"), page.inner_text(".gh h1")) == ("plugins", "Plugins")
    finally:
        page.unroute(f"**/api/{path}*")
        page.evaluate("() => { MEM.tab = 'memory'; }")


def test_the_plugins_heading_uses_the_sidebar_word_in_arabic_too():
    src = (UI / "pages.js").read_text(encoding="utf-8")
    assert "<h1>Plugins</h1>" not in src
    ar = json.loads((UI / "strings" / "ar.json").read_text(encoding="utf-8"))
    assert ar["shell.plugins"] == "الإضافات"
