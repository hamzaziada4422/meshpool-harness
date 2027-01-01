"""Settings pages in a small window: no page scrolls sideways, every tab is on screen, no placeholder is cut off, and a
page that is still loading shows it (stress test of 0.0.47). Drives the real app in Chromium; no model is called."""
from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import app, page  # noqa: E402,F401  (the real app and a page on it)

SIZES = [(1440, 900), (1323, 860), (1024, 700), (800, 600)]

SELECTS = """() => { const pg = window.SET_PAGE; return [...pg.querySelectorAll('select')].map(e => {
    const s = getComputedStyle(e), box = e.getBoundingClientRect(), was = e.style.cssText;
    e.style.width = 'max-content'; e.style.maxWidth = 'none'; const natural = e.getBoundingClientRect().width; e.style.cssText = was;
    return {id: e.id, right: box.right, natural, page: pg.getBoundingClientRect().width, end: pg.getBoundingClientRect().right,
            max: s.maxWidth, cut: s.textOverflow, contain: s.contain}; }); }"""


def _open(page, sec):  # noqa: F811
    page.evaluate("s => document.querySelector('.modal') ? renderSection(s) : openSettings(s)", sec)
    page.wait_for_function("s => window.SET_PAGE?.childNodes.length && document.querySelector('#mbody').dataset.sec === s"
                           " && !document.querySelector('#mbody').classList.contains('loading')", arg=sec, timeout=30000)


def test_every_dropdown_in_settings_fits_its_page(page):  # noqa: F811
    """The access mode's options held a whole sentence, 1,150 px wide; the Mac app's WebKit counted that as the page's
    width and Features scrolled sideways. Chromium does not, so this checks what makes it possible: an option list wider
    than the page, and a dropdown that would let its text out."""
    seen = 0
    for w, h in [SIZES[1], SIZES[3]]:
        page.set_viewport_size({"width": w, "height": h})
        for sec in ("caps", "appearance", "styles", "profile", "permissions", "data", "advanced", "harnesses", "web"):
            _open(page, sec)
            for s in page.evaluate(SELECTS):
                seen += 1
                assert s["max"] == "100%" and s["cut"] == "ellipsis" and "paint" in s["contain"], (sec, w, s)
                assert s["right"] <= s["end"] + 1, (sec, w, s)
                assert s["natural"] <= s["page"], (sec, w, s)
            assert page.evaluate("() => { const b = document.querySelector('#mbody'); return b.scrollWidth - b.clientWidth; }") <= 1, (sec, w)
    assert seen > 40
    assert page.errors == [], page.errors


def test_a_long_name_of_your_own_does_not_widen_the_page(page):  # noqa: F811
    page.set_viewport_size({"width": 1024, "height": 700})
    page.evaluate("""() => post('/api/styles', {action: 'create', name: 'W'.repeat(40), instruction: 'Be brief.'})""")
    _open(page, "styles")
    box = page.evaluate("() => { const e = document.querySelector('#stDefault'), o = [...e.options].find(x => /^W+/.test(x.textContent)); e.value = o.value; return [o.textContent.length, e.getBoundingClientRect().width, e.closest('.sr-row').getBoundingClientRect().width]; }")
    assert box[0] >= 40 and box[1] <= box[2] * 0.6 + 1, box


def test_the_access_mode_says_what_it_means_under_the_dropdown(page):  # noqa: F811
    _open(page, "caps")
    opts = page.eval_on_selector_all("#capMode option", "os => os.map(o => o.textContent)")
    assert opts[0] == "Asks before risky steps" and all(len(o) < 40 for o in opts), opts
    assert page.inner_text("#capModeD").startswith("Works in your folder.")
    page.select_option("#capMode", "edits")
    assert page.inner_text("#capModeD").startswith("Changes files in your folder without asking.")
    page.wait_for_function("() => document.querySelector('#capRes').textContent")
    assert page.inner_text("#capModeD").startswith("Changes files in your folder without asking.")      # saved, so it stays


@pytest.mark.parametrize("w,h", SIZES)
def test_every_settings_tab_is_on_screen(page, w, h):  # noqa: F811
    """At 800x600 Web search and Slide library were past the right edge of Connectors and tools."""
    page.set_viewport_size({"width": w, "height": h})
    for sec in ("connectors", "profile", "appearance", "personal", "permissions", "caps", "terminal"):
        _open(page, sec)
        out = page.evaluate("""() => { const row = document.querySelector('#subtabs'), m = document.querySelector('.modal').getBoundingClientRect();
            return {side: row.scrollWidth - row.clientWidth, off: [...row.querySelectorAll('button')].filter(b => { const r = b.getBoundingClientRect();
                return r.right > m.right || r.left < m.left || document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)?.closest('button') !== b; }).map(b => b.textContent)}; }""")
        assert out == {"side": 0, "off": []}, (sec, out)


def test_the_license_text_wraps(page):  # noqa: F811
    page.set_viewport_size({"width": 800, "height": 600})
    _open(page, "about")
    page.evaluate("() => window.SET_PAGE.querySelector('details').open = true")
    got = page.evaluate("() => { const e = document.querySelector('.lic'); return [e.textContent.length, e.scrollWidth - e.clientWidth]; }")
    assert got[0] > 500 and got[1] <= 0, got


@pytest.mark.parametrize("w,h", SIZES)
def test_no_placeholder_on_the_connectors_page_is_cut_off(page, w, h):  # noqa: F811
    page.set_viewport_size({"width": w, "height": h})
    _open(page, "connectors")
    page.wait_for_selector("#cxTok")
    page.evaluate("() => window.SET_PAGE.querySelectorAll('details').forEach(d => d.open = true)")
    cut = page.evaluate("""() => [...window.SET_PAGE.querySelectorAll('input[placeholder]')].filter(e => e.offsetWidth).map(e => {
        const s = getComputedStyle(e), p = getComputedStyle(e, '::placeholder'), c = document.createElement('canvas').getContext('2d');
        c.font = `${p.fontWeight} ${p.fontSize} ${p.fontFamily}`;
        return [e.placeholder, c.measureText(e.placeholder).width, e.getBoundingClientRect().width - 2 - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight)];
    }).filter(x => x[1] > x[2])""")
    assert cut == [], cut
    assert page.get_attribute("#cxTok", "aria-label") == "Token or API key, if the app needs one"


def test_a_slow_page_shows_grey_bars_not_a_bare_loading_line(page):  # noqa: F811
    """Plan and billing asks meshpool.ai first (2 to 5 s): the page read "Loading..." in plain text."""
    _open(page, "profile")

    held = []                                              # the answers wait until the page has been looked at
    page.route(re.compile(r"/api/(spend|permissions)$"), lambda route: held.append(route))
    for sec in ("billing", "permissions"):
        page.evaluate("s => { renderSection(s); }", sec)
        page.wait_for_selector("#mbody.waiting .setwait[role=status] .sk-bar", timeout=15000)
        assert "Loading" not in page.evaluate("() => getComputedStyle(document.querySelector('#mbody'), '::before').content")
        assert page.get_attribute(".setwait", "aria-label") == "Loading this page"
        while held:
            held.pop().continue_()
        page.wait_for_function("() => !document.querySelector('.setwait') && window.SET_PAGE?.childNodes.length", timeout=15000)
    page.unroute(re.compile(r"/api/(spend|permissions)$"))
    assert page.errors == [], page.errors
