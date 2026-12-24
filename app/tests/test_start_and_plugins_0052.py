"""What home recommends first, and scrolling on the Plugins page (0.0.52, from the owner's own use).

Home asked about notes and readme files in meshpool's own folder; it recommends connecting email and adding meshpool to
PowerPoint or Excel instead. On the Plugins page a new tab opened at the old tab's place, the search scrolled away,
Page Down did nothing until a click, and every switch dropped the focus."""
from __future__ import annotations

import os

import pytest

from meshpool_harness.ui import firstrun_api as F
from test_ws09_ui import app, page  # noqa: F401 - app and page are fixtures

HOME = "() => { S.settings.ready = true; store('firstrun_done', true); S.draft.project = ''; S.mode = 'chat'; if (S.view !== 'chat' || S.cur) newThread(); else renderHero(); }"
TIP = """off => { S.threads = [1, 2, 3].map(i => ({id: 'x' + i, title: 'Chat ' + i, state: 'saved', updated: i})); S.pj = [];
    store('cards_off', off); renderHero(); const c = $('.setupcard[data-card=project]'); return !!c && !!c.offsetHeight; }"""


@pytest.fixture(autouse=True)
def _size(page):  # noqa: F811
    page.set_viewport_size({"width": 1280, "height": 760})
    yield
    page.evaluate("() => { try { closeSettings(); } catch (e) { /* none open */ } store('cards_off', []); S.connCache = null; S.officeSt = null; G.plg = null; G.q.plugins = ''; G.tab.plugins = 'all'; }")


def test_starters_never_name_a_notes_or_readme_file(tmp_path, monkeypatch):
    for n in ("README.md", "notes.txt", "Budget.xlsx"):
        (tmp_path / n).write_text("x", encoding="utf-8")
    monkeypatch.setattr(F, "_allowed", lambda folder, picked=False: tmp_path)
    got = [s["prompt"] for s in F.scan(str(tmp_path), picked=True)["starters"]]
    assert got == ["Check the numbers in Budget.xlsx."]
    os.remove(tmp_path / "Budget.xlsx")
    assert F.scan(str(tmp_path), picked=True)["starters"] == []


def test_home_reads_no_folder_nobody_chose(page):  # noqa: F811
    asked = []
    page.on("request", lambda r: asked.append(r.url) if "/api/firstrun/scan" in r.url else None)
    page.evaluate("() => { localStorage.removeItem('mp_firstrun_done'); S.threads = []; S.draft.project = ''; renderHero(); }")
    page.wait_for_timeout(600)
    assert asked == []


def test_home_is_the_box_and_three_deck_examples(page):  # noqa: F811
    """Email and Office cards stood on Home; the owner asked for the greeting, the box and real examples only
    (24 December 2026). Email and Office are in Settings. A click puts words in the box and sends nothing."""
    page.evaluate(HOME)
    page.wait_for_selector(".examples")
    page.wait_for_function("() => $$('.examples img').every(i => i.complete && i.naturalWidth > 300)")
    assert page.locator(".examples button").count() == 3 and page.locator("#homeBelow .setupcard").count() == 0
    sent = []
    page.on("request", lambda r: sent.append(r.url) if r.method == "POST" and "/api/agent" in r.url else None)
    page.click(".examples [data-eg=pricing]")
    assert "pricing review" in page.input_value("#input") and sent == []
    assert page.evaluate("() => document.activeElement.id") == "input"
    page.evaluate("() => { $('#input').value = ''; $('#input').dispatchEvent(new Event('input')); }")


def test_a_tip_closed_on_home_stays_closed(page):  # noqa: F811
    page.evaluate(HOME)
    page.evaluate(TIP, [])
    page.click(".setupcard[data-card=project] #cardX")
    page.evaluate("() => renderHero()")
    assert page.locator("#homeBelow .setupcard").count() == 0 and page.locator(".examples").count() == 1
    page.evaluate("() => loadThreads()")


def test_a_tip_stands_above_the_examples_and_never_twice(page):  # noqa: F811
    page.evaluate(HOME)
    assert page.evaluate(TIP, []) is True
    page.evaluate("() => { renderHero(); renderHero(); }")
    page.wait_for_selector(".examples")
    assert page.evaluate("() => [...$('#homeBelow').children].filter(e => e.offsetHeight).map(e => e.className)") == ["setupcard", "examples"]
    page.evaluate("() => loadThreads()")


def test_add_to_powerpoint_opens_one_step_at_a_time(page):  # noqa: F811
    page.evaluate("() => openSettings('office')")
    page.wait_for_selector("#ofInstall", state="visible", timeout=15000)
    page.wait_for_function("() => $$('#ofSteps li').length === 4")
    assert page.evaluate("() => $$('#ofSteps li').map(l => l.classList.contains('later'))") == [False, True, True, True]
    assert page.evaluate("() => $$('#ofSteps li.later p').every(p => !p.offsetHeight)")


# ---------- the Plugins page ----------
TOP = "() => Math.round($('#conv').scrollTop)"


def _plugins(page, tab="all"):  # noqa: F811
    page.evaluate("t => { G.tab.plugins = t; G.plg = null; goPage('plugins'); }", tab)
    page.wait_for_selector(".gal .pbcard, .gal .prow", timeout=20000)


def test_the_page_scrolls_with_the_keys_at_once(page):  # noqa: F811
    _plugins(page)
    page.keyboard.press("PageDown")
    page.wait_for_function("() => $('#conv').scrollTop > 100", timeout=3000)


def test_another_tab_opens_at_its_top_and_the_search_stays_in_view(page):  # noqa: F811
    _plugins(page)
    page.evaluate("() => { $('#conv').scrollTop = 1e6; }")
    assert page.evaluate(TOP) > 100
    page.click("#plSkills")
    assert page.evaluate(TOP) == 0
    page.evaluate("() => { $('#conv').scrollTop = 1200; }")
    box = page.evaluate("() => { const q = $('#gq').getBoundingClientRect(), c = $('#conv').getBoundingClientRect(); return [q.top - c.top, q.bottom - c.top]; }")
    assert 0 <= box[0] < box[1] < 80, box
    page.fill("#gq", "deck")
    page.wait_for_function("() => $('#conv').scrollTop === 0", timeout=3000)
    assert page.evaluate("() => document.activeElement.id") == "gq"


def test_a_switch_keeps_the_place_and_the_focus(page):  # noqa: F811
    _plugins(page)
    page.evaluate("() => { $('#conv').scrollTop = 200; }")
    was = page.evaluate(TOP)
    key = page.evaluate("""() => { const i = $$('.pbcard input').find(i => { const r = i.closest('.switch').getBoundingClientRect(); return r.top > 160 && r.bottom < innerHeight - 40; });
        i.focus({preventScroll: true}); return i.closest('[data-k]').dataset.k; }""")
    bar = page.evaluate_handle("() => $('#gq')")
    for _ in range(2):                                     # off, and back on
        page.keyboard.press("Space")
        page.wait_for_timeout(200)
        page.wait_for_function("k => document.activeElement.closest?.('[data-k]')?.dataset.k === k && !document.activeElement.disabled", arg=key, timeout=15000)
        assert page.evaluate(TOP) == was
    assert page.evaluate("e => e.isConnected", bar)        # the title and the search were not drawn again


def test_coming_back_shows_the_page_at_once(page):  # noqa: F811
    _plugins(page)
    page.evaluate("() => goPage('projects')")
    assert page.evaluate("() => { goPage('plugins'); return $$('.pbcard').length; }") > 0


def test_nothing_shifts_sideways_between_a_long_and_a_short_list(page):  # noqa: F811
    _plugins(page, "skills")
    left = page.evaluate("() => $('.gal').getBoundingClientRect().left")
    page.fill("#gq", "zzzz-no-such")
    page.wait_for_selector(".gal .gempty")
    assert page.evaluate("() => $('.gal').getBoundingClientRect().left") == left
