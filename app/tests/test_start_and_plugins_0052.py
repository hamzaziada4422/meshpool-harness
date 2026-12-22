"""What home recommends first, and scrolling on the Plugins page (0.0.52, from the owner's own use).

Home asked about notes and readme files in meshpool's own folder; it recommends connecting email and adding meshpool to
PowerPoint or Excel instead. On the Plugins page a new tab opened at the old tab's place, the search scrolled away,
Page Down did nothing until a click, and every switch dropped the focus."""
from __future__ import annotations

import os

import pytest

from meshpool_harness.ui import firstrun_api as F
from test_ws09_ui import app, page  # noqa: F401 - app and page are fixtures

MAIL = """(rows) => { S.connCache = [{id: 'google-gmail', name: 'Gmail', auth: 'oauth', needs_client: true, own_client: false},
    {id: 'microsoft-365', name: 'Microsoft 365', auth: 'device'}].map(c => Object.assign(c, rows[c.id])); S.officeSt = Object.assign({manifest: ''}, rows.office);
    S.settings.ready = true; if (rows.off !== undefined) store('cards_off', rows.off); if (S.view !== 'chat' || S.cur) newThread(); else renderHero(); }"""


def _cards(page, **rows):  # noqa: F811
    page.evaluate(MAIL, {"off": [], **rows})
    page.wait_for_timeout(700)
    return page.evaluate("() => $$('.setup2 .setupcard').map(c => $('.sct b', c).firstChild.textContent.trim())")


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


def test_home_recommends_email_then_office(page):  # noqa: F811
    assert _cards(page) == ["Connect Outlook", "Add to PowerPoint or Excel"]        # no Google sign-in in this build: never its developer steps
    assert _cards(page, **{"google-gmail": {"needs_client": False}}) == ["Connect Gmail", "Add to PowerPoint or Excel"]
    assert page.locator(".setup2 .badge").count() == 1
    text = page.inner_text(".setup2")
    assert not any(w in text for w in ("Claude", "ChatGPT", "markdown", ".md")), text


def test_a_card_goes_when_done_or_closed(page):  # noqa: F811
    assert _cards(page, **{"microsoft-365": {"connected": True}}) == ["Add to PowerPoint or Excel"]
    assert _cards(page, office={"manifest": "/x/manifest.xml"}) == ["Connect Outlook"]
    assert _cards(page) == ["Connect Outlook", "Add to PowerPoint or Excel"]
    page.click(".setupcard[data-card=mail] [data-x]")
    page.wait_for_timeout(300)
    assert page.locator(".setup2 .setupcard").count() == 1
    page.click(".setupcard[data-card=office] [data-x]")
    page.wait_for_timeout(300)
    assert page.locator(".setup2").count() == 0
    page.evaluate("() => renderHero()")
    page.wait_for_timeout(400)
    assert page.locator(".setup2").count() == 0


def test_an_older_tip_waits_until_the_first_steps_are_gone(page):  # noqa: F811
    seen = """off => { S.threads = [1, 2, 3].map(i => ({id: 'x' + i, title: 'Chat ' + i, state: 'saved', updated: i})); S.pj = [];
        S.connCache = null; S.officeSt = null; store('cards_off', off); renderHero(); const c = $('.setupcard[data-card=project]'); return !!c && !!c.offsetHeight; }"""
    page.evaluate("() => { S.settings.ready = true; if (S.view !== 'chat' || S.cur) newThread(); }")
    assert page.evaluate(seen, []) is False                # not even for a moment while the page asks what is set up
    page.wait_for_selector(".setup2")
    assert page.locator(".setupcard[data-card=project]").count() == 0
    page.evaluate(seen, ["mail", "office"])
    page.wait_for_selector(".setupcard[data-card=project]", state="visible", timeout=5000)
    page.evaluate("() => loadThreads()")


def test_add_to_powerpoint_opens_one_step_at_a_time(page):  # noqa: F811
    _cards(page)
    page.click(".setupcard[data-card=office] [data-do]")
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
