"""Settings > Permissions, as a first-time user finds it (persona runs, 0.0.18: Maya could not find how to stop the
questions or how to turn on Full access; Daniel could not find Permissions at all). Drives the real app in Chromium;
no model is called. Skipped when no Chromium can start here (outside CI)."""
from __future__ import annotations

from pathlib import Path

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


def test_a_mode_picked_while_the_advanced_page_is_still_saving_stays_picked(page):
    """The page reads the settings again after a save. A choice made meanwhile is not set back, and the next save sends it."""
    page.evaluate("async () => { await post('/api/settings', {values: {MH_AGENT_PERMISSIONS: 'edits'}}); await loadSettings(); openSettings('advanced'); }")
    page.wait_for_selector("#ad_MH_AGENT_PERMISSIONS")
    page.evaluate("() => { const load = loadSettings; loadSettings = async () => { await new Promise(r => { window.goOn = r; }); return load(); }; }")
    page.click("#adSave")
    page.wait_for_function("() => window.goOn")
    page.select_option("#ad_MH_AGENT_PERMISSIONS", "ask")
    page.evaluate("() => goOn()")
    page.wait_for_function("() => document.querySelector('#adRes').textContent === 'Saved.'")
    assert page.eval_on_selector("#ad_MH_AGENT_PERMISSIONS", "s => s.value") == "ask"
    with page.expect_request(lambda r: r.url.endswith("/api/settings") and r.method == "POST") as sent:
        page.click("#adSave")
    assert sent.value.post_data_json["values"]["MH_AGENT_PERMISSIONS"] == "ask"
    page.evaluate("() => goOn()")


def test_a_second_save_on_the_advanced_page_waits_for_the_first(page):
    """Full access saved and Ask saved right after it: the second one was compared with what the page had shown before the
    first, found unchanged and left out, and both said Saved."""
    page.evaluate("async () => { await post('/api/settings', {values: {MH_AGENT_PERMISSIONS: 'ask'}}); await loadSettings(); openSettings('advanced'); }")
    page.wait_for_selector("#ad_MH_AGENT_PERMISSIONS")
    page.evaluate("() => { const send = window.fetch; window.fetch = async (...a) => { if (a[1]?.method === 'POST') await new Promise(r => { window.goOn = () => { window.fetch = send; r(); }; }); return send(...a); }; }")
    page.select_option("#ad_MH_AGENT_PERMISSIONS", "auto")
    page.click("#adSave")
    page.wait_for_function("() => window.goOn")
    page.select_option("#ad_MH_AGENT_PERMISSIONS", "ask")
    assert page.locator("#adSave").is_disabled()
    page.evaluate("() => goOn()")
    page.click("#adSave")                                                # waits until it can be clicked
    page.wait_for_function("async () => (await api('/api/settings')).fields.find(f => f.key === 'MH_AGENT_PERMISSIONS').value === 'ask'")
    assert page.eval_on_selector("#ad_MH_AGENT_PERMISSIONS", "s => s.value") == "ask"
    page.wait_for_selector("#adSave:not([disabled])")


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


def _start_a_chat(page):
    """A message and Send in a new chat: what the page asks the server for (caught here, so no model is called)."""
    asked = []

    def caught(route):
        asked.append(route.request.post_data_json)
        route.fulfill(status=400, content_type="application/json", body='{"error": "caught by the test"}')
    page.route("**/api/agent", caught)
    page.fill("#input", "hello")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('#input').value === 'hello'")      # refused: the message is back
    page.unroute("**/api/agent", caught)
    page.evaluate("() => { document.querySelector('#input').value = ''; }")
    assert len(asked) == 1
    return asked[0]


_SAVED_ELSEWHERE = "async m => { await post('/api/settings', {values: {MH_AGENT_PERMISSIONS: m}}); }"      # not through a page


def _shows(page, mode):
    """The mode a new chat opens with, once the page has read it."""
    page.evaluate(_SAVED_ELSEWHERE, mode)
    page.evaluate("() => newThread()")
    page.wait_for_function("m => S.barMode === m", arg=mode)


def test_a_mode_saved_in_capabilities_is_the_next_chats(page):
    """The page sent the mode it had read at its start with every new chat: Ask saved here, and the next one still skipped."""
    _shows(page, "skip")
    page.evaluate("() => openSettings('caps')")
    page.wait_for_selector("#capMode")
    page.select_option("#capMode", "ask")
    page.wait_for_function("() => document.querySelector('#capRes').textContent")
    page.evaluate("() => closeSettings()")
    page.wait_for_function("() => S.barMode === 'ask'")                 # the chat that was open behind the page, too
    sent = _start_a_chat(page)
    assert "mode" not in sent and sent["mode_shown"] == "ask"


@pytest.mark.parametrize("auto,name,shown", [("1", "access.ask", "ask"), ("0", "access.ask_all", "ask_all")])
def test_saving_a_mode_says_what_new_chats_start_in(app, page, auto, name, shown):
    """An older line in the settings file asks for more than the mode picked here. The page said "New chats start this way"."""
    cfg = Path(app["work"]).parent / "mh" / "meshpool.config"
    was = cfg.read_text(encoding="utf-8")
    _shows(page, "ask")
    try:
        cfg.write_text(cfg.read_text(encoding="utf-8") + f"MH_PERMISSION_MODE: ask\nMH_SANDBOX_AUTO={auto}\n", encoding="utf-8")
        page.evaluate("() => openSettings('caps')")
        page.wait_for_selector("#capMode")
        page.select_option("#capMode", "edits")
        page.wait_for_function("() => document.querySelector('#capRes').textContent")
        ask = page.evaluate("k => T(k)", name)
        assert f"start with: {ask}." in page.inner_text("#capRes")
        assert page.eval_on_selector("#capMode", "s => s.value") == "ask"
        page.evaluate("() => openSettings('permissions')")
        page.wait_for_selector("#permAuto")
        page.select_option("#permAuto", "edits")
        page.wait_for_function("t => document.body.textContent.includes(t)", arg=f"start with: {ask}.")
        page.wait_for_function("m => document.querySelector('#permAuto')?.value === m", arg=shown)
        assert "MH_AGENT_PERMISSIONS=edits" in cfg.read_text(encoding="utf-8")
    finally:
        cfg.write_text(was, encoding="utf-8")
    _shows(page, "edits")                                              # the line is gone: the mode picked counts
    assert page.errors == [], page.errors


def test_the_mode_by_the_send_button_follows_a_change_made_elsewhere(page):
    """Another window or a terminal saved another mode: a new chat, and coming back to this window, show it."""
    _shows(page, "skip")
    _shows(page, "ask")
    page.evaluate(_SAVED_ELSEWHERE, "edits")
    page.evaluate("() => window.dispatchEvent(new Event('focus'))")
    page.wait_for_function("() => S.barMode === 'edits'")


def test_a_message_says_which_mode_the_button_showed(page):
    """Saved elsewhere while this window stayed in front: the message goes with what the person saw, and a mode picked for
    this chat goes as picked."""
    _shows(page, "ask")
    page.evaluate(_SAVED_ELSEWHERE, "skip")
    sent = _start_a_chat(page)
    assert "mode" not in sent and sent["mode_shown"] == "ask"
    page.evaluate("async () => { await setMode('edits'); }")
    assert _start_a_chat(page)["mode"] == "edits"


@pytest.mark.parametrize("saved,shown,starts", [
    ("skip", "ask", "ask"), ("ask", "skip", "ask"), ("bypass", "edits", "edits"), ("edits", "bypass", "edits"),
    ("skip", "auto", "auto"), ("auto", "skip", "skip"),       # each asks about something the other does not: as shown
    ("skip", "", "skip"), ("ask", None, "ask"), ("skip", "nonsense", "skip")])
def test_a_new_chat_never_asks_less_than_the_button_said(page, app, saved, shown, starts):
    page.evaluate(_SAVED_ELSEWHERE, saved)
    body = {"workdir": app["work"], "task": "hello", "harness": "meshpool-work", "kind": "cowork", "mode_shown": shown}
    assert page.evaluate("async b => (await post('/api/agent', b)).mode", body) == starts
    assert page.evaluate("async b => (await post('/api/agent', b)).mode", {**body, "mode": "edits"}) == "edits"      # picked


def test_the_switch_for_every_chat_shows_in_a_chat_that_is_open(page, app):
    """Skip in every chat reaches an open chat at once; its button went on saying Ask until the chat did something."""
    def switch(v):
        page.evaluate("async v => { await post('/api/settings', {values: {MH_DANGEROUSLY_SKIP_PERMISSIONS: v}}); }", v)
    body = {"workdir": app["work"], "task": "hello", "harness": "meshpool-work", "kind": "cowork", "mode": "ask"}
    page.evaluate("async b => { openThread((await post('/api/agent', b)).id); }", body)
    page.wait_for_function("() => S.barMode === 'ask' && S.cur.view?.state === 'idle'")
    try:
        switch("1")
        page.evaluate("() => window.dispatchEvent(new Event('focus'))")                 # back from a terminal
        page.wait_for_function("() => S.barMode === 'skip'")
        switch("0")
        page.evaluate("() => { clearTimeout(S.cur.pollT); poll(); }")                    # its own look at the server
        page.wait_for_function("() => S.barMode === 'ask'")
    finally:
        switch("0")


def test_the_advanced_page_shows_the_mode_in_force_after_a_save(page):
    """Ask on the page, Skip saved elsewhere meanwhile, Save pressed for something else: the page must not go on saying Ask."""
    page.evaluate("async () => { await post('/api/settings', {values: {MH_AGENT_PERMISSIONS: 'ask'}}); await loadSettings(); openSettings('advanced'); }")
    page.wait_for_selector("#ad_MH_AGENT_PERMISSIONS")
    page.evaluate(_SAVED_ELSEWHERE, "skip")
    page.click("#adSave")
    page.wait_for_function("() => document.querySelector('#adRes').textContent === 'Saved.'")
    assert page.eval_on_selector("#ad_MH_AGENT_PERMISSIONS", "s => s.value") == "skip"


def test_ask_picked_while_every_chat_skips_does_not_show_ask(page, app):
    """Skip in every chat counts over the choice by the Send button, so the button says Skip and a line says why."""
    switch = "async v => { await post('/api/settings', {values: {MH_DANGEROUSLY_SKIP_PERMISSIONS: v}}); await loadSettings(); }"
    _shows(page, "edits")
    try:
        page.evaluate(switch, "1")
        page.evaluate("async () => { await setMode('ask'); }")
        assert page.evaluate("() => S.barMode") == "skip"
        assert "Skip permissions in every chat" in page.inner_text("#toasts")
        body = {"workdir": app["work"], "task": "hello", "harness": "meshpool-work", "kind": "cowork", "mode": "edits"}
        page.evaluate("async b => { openThread((await post('/api/agent', b)).id); }", body)
        page.wait_for_function("() => S.cur?.view?.state === 'idle'")
        assert page.evaluate("async () => { await setMode('ask'); return S.barMode; }") == "skip"
        page.evaluate(switch, "0")
        page.wait_for_function("() => S.barMode === 'ask'")
    finally:
        page.evaluate(switch, "0")


def test_an_answer_asked_for_before_the_pick_does_not_bring_the_old_mode_back(page, app):
    """The page asks for the chat, Full access is picked, then the first answer arrives and still says Ask."""
    body = {"workdir": app["work"], "task": "hello", "harness": "meshpool-work", "kind": "cowork", "mode": "ask"}
    page.evaluate("async b => { openThread((await post('/api/agent', b)).id); }", body)
    page.wait_for_function("() => S.cur?.view?.state === 'idle' && S.barMode === 'ask'")
    seen = page.evaluate("""async () => {
        const real = api, seen = [];
        let arrive, asked;
        const late = new Promise(r => arrive = r), there = new Promise(r => asked = r);
        api = async (...a) => { const v = await real(...a); if (asked && a[0].includes('?since=')) { asked(); asked = null; await late; } return v; };
        try {
          const p = poll(); await there;
          await setMode('auto'); seen.push(S.barMode);
          arrive(); await p; seen.push(S.barMode);
        } finally { api = real; }
        return seen; }""")
    assert seen == ["auto", "auto"]


@pytest.mark.parametrize("mode", ["skip", "ask"])
def test_a_first_start_without_the_set_up_steps_says_how_new_chats_start(page, app, mode):
    """With a key already there the set-up steps, whose last one says it, never come."""
    posted, pg = [], page.context.browser.new_page()

    def settings(route):
        if route.request.method == "POST":
            posted.append(route.request.post_data_json.get("values") or {})
            return route.fulfill(json={"ok": True})
        got = route.fetch().json()
        fields = [{**f, "value": "0"} if f["key"] == "MH_ONBOARDED" else f for f in got["fields"]]
        route.fulfill(json={**got, "ready": True, "new_chat_mode": mode, "fields": fields})
    pg.route("**/api/settings", settings)
    done = lambda: any(v.get("MH_ONBOARDED") == "1" for v in posted)      # noqa: E731
    try:
        pg.goto(app["base"] + "/")
        pg.wait_for_function("() => typeof S === 'object' && S.booted", timeout=30000)
        if mode == "skip":
            pg.wait_for_function("() => (document.querySelector('.scrim')?.textContent || '').includes('New chats start in')")
            assert not done()                                  # closed now, the next start says it again
            pg.locator(".scrim button", has_text="OK").click()
        else:
            pg.wait_for_timeout(2500)
            assert pg.locator(".scrim").count() == 0
        pg.wait_for_function("() => localStorage.getItem('mp_onbDone')")
        assert done()
    finally:
        pg.close()
