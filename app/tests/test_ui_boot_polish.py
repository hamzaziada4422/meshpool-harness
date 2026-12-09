"""The window opens once and whole: the native window's background is the page's own background, the saved theme is set before
the first paint, and the shell stays hidden until the sidebar and the open chat are drawn."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.test_ui_bugs018 import app, page  # noqa: F401  (the fixtures start the real server and a browser)

pytest.importorskip("playwright.sync_api")
UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"


def _tokens(theme: str) -> str:
    css = (UI / "brand" / "tokens.css").read_text()
    block = css.split(":root{", 1)[1] if theme == "light" else css.split(':root[data-theme="dark"]{', 1)[1]
    return re.search(r"--bg:(#[0-9A-Fa-f]{6})", block).group(1).upper()


def test_native_window_background_matches_the_page():
    for name in ("window.py", "desktop.py"):
        src = (UI / name).read_text()
        assert f'"{_tokens("dark")}" if dark else "{_tokens("light")}"' in src, name


def test_saved_theme_is_set_before_any_stylesheet():
    html = (UI / "index.html").read_text()
    early = html.index('localStorage.getItem("mp_" + k)')
    assert early < html.index('rel="stylesheet"')
    assert 'name="color-scheme"' in html


def test_dark_choice_is_on_the_root_at_first_paint(page):
    page.add_init_script("try { localStorage.setItem('mp_theme', JSON.stringify('dark')); } catch (e) {}")
    page.reload()
    page.wait_for_selector("#input")
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    page.add_init_script("try { localStorage.removeItem('mp_theme'); } catch (e) {}")


def test_shell_is_revealed_after_boot(page):
    page.wait_for_selector("#input")
    page.wait_for_function("S.booted === true")
    page.wait_for_function("!document.querySelector('#app').classList.contains('booting')", timeout=5000)


def test_research_status_events_make_one_collapsible_trail(page):
    page.wait_for_selector("#input")
    page.wait_for_function("S.booted === true")
    page.evaluate("S.mode = 'chat'; syncMode(); newThread();")
    page.fill("#input", "hi")
    page.keyboard.press("Enter")
    page.wait_for_selector(".msg-user")
    got = page.evaluate("""() => { const cur = S.cur; const q = [
        {type: "status", text: "Searched the web: first query"},
        {type: "status", text: "Searched the web: second query", sources: [{url: "https://www.sec.gov/a", title: "10-K"}]},
        {type: "status", text: "Reading 8 sources from 6 publishers"}];
      cur.q = q.map((e, i) => Object.assign({i: 9000 + i}, e)); drainQ(cur, true);
      return {trails: document.querySelectorAll('.srchtrail').length, rows: document.querySelectorAll('.srchtrail .srow').length,
              dom: document.querySelector('.srchtrail .slist .dm')?.textContent, title: document.querySelector('.srchtrail .sn')?.textContent}; }""")
    assert got == {"trails": 1, "rows": 3, "dom": "sec.gov", "title": "2 searches"}, got


def test_onboarding_logo_stays_put_when_the_fields_scroll(page):
    page.set_viewport_size({"width": 1024, "height": 500})
    page.evaluate("showOnboarding()")
    page.wait_for_selector("#onb .onb-card img.logo")
    assert page.evaluate("document.querySelector('#onb .onb-card > img.logo') !== null")     # outside the scrolling body
    page.wait_for_function("() => document.querySelector('#onb .onb-card').getAnimations().every(a => a.playState === 'finished')")      # the card's entrance has finished: a settled position
    before = page.evaluate("document.querySelector('#onb img.logo').getBoundingClientRect().top")
    page.evaluate("document.querySelector('#onb .onb-body').scrollTop = 80")
    assert page.evaluate("document.querySelector('#onb img.logo').getBoundingClientRect().top") == before


def test_mode_switch_is_one_labelled_control(page):
    page.wait_for_selector("#input")
    assert page.inner_text("#modeChat").strip() == "Chat" and page.inner_text("#modeCode").strip() == "Code"
    page.click("#modeCode")
    assert page.get_attribute("#modeCode", "aria-selected") == "true"
    page.click("#modeChat")
