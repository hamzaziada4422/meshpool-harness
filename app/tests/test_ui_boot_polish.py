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
    page.wait_for_function("() => S.booted")
    page.wait_for_function("() => !document.querySelector('#app').classList.contains('booting')", timeout=5000)


def test_research_status_events_make_one_collapsible_trail(page):
    page.wait_for_selector("#input")
    page.wait_for_function("() => S.booted")
    page.evaluate("S.mode = 'chat'; syncMode(); newThread();")
    page.fill("#input", "hi")
    page.keyboard.press("Enter")
    page.wait_for_selector(".msg-user")
    page.wait_for_function("() => S.cur && S.cur.id && !S.cur.stage")          # the message is shown before the chat it stands in is swapped in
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
    top = "document.querySelector('#onb img.logo').getBoundingClientRect().top"
    seen = []
    for _ in range(100):                       # the card's entrance is over when the logo stops moving
        seen.append(page.evaluate(top))
        if len(seen) >= 5 and len(set(seen[-5:])) == 1:
            break
        page.wait_for_timeout(50)
    before = seen[-1]
    page.evaluate("document.querySelector('#onb .onb-body').scrollTop = 80")
    assert page.evaluate("document.querySelector('#onb img.logo').getBoundingClientRect().top") == before


def test_mode_switch_is_one_labelled_control(page):
    page.wait_for_selector("#input")
    assert page.inner_text("#modeChat").strip() == "Chat" and page.inner_text("#modeCode").strip() == "Code"
    page.click("#modeCode")
    assert page.get_attribute("#modeCode", "aria-selected") == "true"
    page.click("#modeChat")


def test_a_reopened_chat_streams_one_thinking_block_not_one_per_piece(page):
    """Video 9 Dec: a chat built in its detached column (cur.stage) drew a new "Thinking" row for every streamed word."""
    page.wait_for_selector("#input")
    page.wait_for_function("() => S.booted")
    page.evaluate("S.mode = 'chat'; syncMode(); newThread();")
    page.fill("#input", "hi")
    page.keyboard.press("Enter")
    page.wait_for_selector(".msg-user")
    got = page.evaluate("""() => { const cur = S.cur; cur.stage = document.createElement('div'); cur.thought = null;
      cur.q = Array.from({length: 200}, (_, i) => ({i: 9300 + i, type: "thought", delta: true, text: "w" + i + " "}));
      drainQ(cur, true); return {blocks: cur.stage.querySelectorAll('.think').length, words: cur.stage.querySelector('.think div')?.textContent.trim().split(' ').length}; }""")
    assert got == {"blocks": 1, "words": 200}, got


def test_model_pill_keeps_a_model_name_when_the_list_has_not_loaded(page):
    page.wait_for_selector("#mPill")
    page.wait_for_function("() => S.booted")
    got = page.evaluate("""() => { const name = document.querySelector('#mPill .lbl').textContent;
      const saved = S.models; S.models = {models: [], default: ""}; S.draft.model = ""; renderBar();
      const after = document.querySelector('#mPill .lbl').textContent; S.models = saved; renderBar(); return {name, after}; }""")
    assert got["name"] and got["name"] != "Recommended", got
    assert got["after"] == got["name"], got
