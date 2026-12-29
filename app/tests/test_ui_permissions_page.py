"""Settings > Permissions, as a first-time user finds it (persona runs, 0.0.18: Maya could not find how to stop the
questions or how to turn on Full access; Daniel could not find Permissions at all). Drives the real app in Chromium;
no model is called. Skipped when no Chromium can start here (outside CI)."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import app, page  # noqa: E402,F401  (the real app and a page on it)


def _vals(page):
    return page.evaluate("""() => Object.fromEntries((S.settings.fields || []).filter(f =>
        ["MH_SANDBOX_AUTO", "MH_AGENT_PERMISSIONS"].includes(f.key)).map(f => [f.key, String(f.value ?? "")]))""")


def test_permissions_is_its_own_page_and_search_finds_it(page):
    page.evaluate("() => openSettings('permissions')")
    page.wait_for_selector("#permAuto")
    opts = page.eval_on_selector_all("#permAuto option", "os => os.map(o => o.value)")
    assert opts == ["ask_all", "ask", "edits", "auto", "skip", "bypass"]
    assert page.eval_on_selector("#permAuto", "s => s.value") == "ask"          # the test run's own setting (conftest.py)
    # A new installation starts in Skip permissions (the owner, 24 December), and the page says so. It said "It asks before it
    # deletes files" there, because it knew three of the modes.
    page.evaluate("async () => { await post('/api/settings', {values: {MH_AGENT_PERMISSIONS: 'skip'}}); await loadSettings(); openSettings('permissions'); }")
    page.wait_for_function("() => document.querySelector('#permAuto')?.value === 'skip'")
    assert page.inner_text("#permSays") == page.evaluate("() => T('access.skip_desc')")
    assert "It asks before" not in page.inner_text("#mbody")
    assert "works only in the folders" not in page.inner_text("#mbody")          # untrue in this mode
    # the page drew to the end: one rules panel (allow, ask, deny, per-folder) and a working Add a folder button.
    # Before, a leftover second rules box threw on every open and the folder button never got its handler.
    page.wait_for_selector("#rulesBox :text('Saved rules')")
    assert page.eval_on_selector_all("#mbody #rulesBox", "xs => xs.length") == 1
    assert page.eval_on_selector("#addP", "x => typeof x.onclick") == "function"
    assert page.errors == [], page.errors
    page.evaluate("() => openSettings()")                                     # search finds the page by its words
    for q in ("approvals", "full access", "allow"):
        page.fill("#mnavq", q)
        assert page.eval_on_selector("[data-g='permissions']", "b => !b.hidden"), q


def test_saving_the_advanced_page_does_not_write_a_mode_nobody_picked(page):
    """The mode of this run comes from the shell (conftest.py), the file has none: the page shows it and leaves it alone."""
    page.evaluate("async () => { await post('/api/settings', {values: {MH_AGENT_PERMISSIONS: 'edits'}}); await loadSettings(); }")
    page.evaluate("() => { S.settings.fields.find(f => f.key === 'MH_AGENT_PERMISSIONS').value = ''; openSettings('advanced'); }")
    page.wait_for_selector("#ad_MH_AGENT_PERMISSIONS")
    assert page.eval_on_selector("#ad_MH_AGENT_PERMISSIONS", "s => s.value") == "edits"

    def save():
        with page.expect_request(lambda r: r.url.endswith("/api/settings") and r.method == "POST") as sent:
            page.click("#adSave")
        return sent.value.post_data_json["values"]
    values = save()
    assert "MH_AGENT_PERMISSIONS" not in values and "MH_SUBAGENTS" in values
    page.select_option("#ad_MH_AGENT_PERMISSIONS", "ask")
    assert save()["MH_AGENT_PERMISSIONS"] == "ask"


def test_a_mode_picked_and_taken_back_on_the_advanced_page_is_saved_both_times(page):
    """Full access saved, then Ask again without leaving the page: Ask is what the file holds and what the next chat starts in."""
    page.evaluate("async () => { await post('/api/settings', {values: {MH_AGENT_PERMISSIONS: 'ask'}}); await loadSettings(); openSettings('advanced'); }")
    page.wait_for_selector("#ad_MH_AGENT_PERMISSIONS")
    for mode in ("auto", "ask", "skip", "ask"):
        page.select_option("#ad_MH_AGENT_PERMISSIONS", mode)
        page.evaluate("() => { document.querySelector('#adRes').textContent = ''; }")
        page.click("#adSave")
        page.wait_for_function("() => document.querySelector('#adRes').textContent === 'Saved.'")
        assert page.evaluate("async () => (await api('/api/settings')).fields.find(f => f.key === 'MH_AGENT_PERMISSIONS').value") == mode
        assert page.evaluate("() => defaultMode()") == page.evaluate("async () => (await api('/api/settings')).new_chat_mode")


def test_every_choice_saves_what_it_says(page):
    page.evaluate("() => openSettings('permissions')")
    page.wait_for_selector("#permAuto")

    def choose(mode):
        page.select_option("#permAuto", mode)
        page.wait_for_function("m => document.querySelector('#permSays')?.textContent === T('access.' + m + '_desc')", arg=mode)
        assert page.eval_on_selector("#permAuto", "s => s.value") == mode
        return _vals(page)

    assert choose("auto")["MH_AGENT_PERMISSIONS"] == "auto"
    v = choose("ask_all")
    assert v["MH_AGENT_PERMISSIONS"] == "ask" and v["MH_SANDBOX_AUTO"] == "0"
    v = choose("ask")
    assert v["MH_AGENT_PERMISSIONS"] == "ask" and v["MH_SANDBOX_AUTO"] == "1"
    assert choose("edits")["MH_AGENT_PERMISSIONS"] == "edits"
    page.evaluate("() => { window.__asked = []; window.__ask = ask; ask = async q => { __asked.push(q.title); return __asked.length > 1; }; }")
    page.select_option("#permAuto", "skip")                                      # "no" to the question: nothing changes
    page.wait_for_function("() => __asked.length === 1 && document.querySelector('#permAuto').value === 'edits'")
    assert _vals(page)["MH_AGENT_PERMISSIONS"] == "edits"
    assert choose("skip")["MH_AGENT_PERMISSIONS"] == "skip"
    assert choose("bypass")["MH_AGENT_PERMISSIONS"] == "bypass" and page.evaluate("() => __asked.length") == 4     # two questions, as in the chat's picker
    assert page.errors == [], page.errors


def test_the_switch_for_every_chat_shows_only_while_it_is_on(page):
    page.evaluate("() => openSettings('permissions')")
    page.wait_for_selector("#permAuto")
    assert page.query_selector("#permSkipAll") is None
    page.evaluate("async () => { await post('/api/settings', {values: {MH_DANGEROUSLY_SKIP_PERMISSIONS: '1'}}); await loadSettings(); openSettings('permissions'); }")
    page.wait_for_selector("#permSkipAll")
    page.click("#permSkipAll")
    page.wait_for_function("() => !document.querySelector('#permSkipAll')")
    assert page.evaluate("() => String(get0('MH_DANGEROUSLY_SKIP_PERMISSIONS'))") == "0" and page.errors == []
