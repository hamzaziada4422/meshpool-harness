"""New stays where the reader is, and the sidebar tells working from done (docs/plan/finance/ux/old_faults.md)."""
from __future__ import annotations

import pytest

from tests.ui_rig import rig_fixture

sync_api = pytest.importorskip("playwright.sync_api")
rig = rig_fixture("old_side")


def test_new_stays_in_the_project_of_the_open_chat_and_shuts_its_panel(rig):
    """A plain chat was open and New put the next one in the project used last: a private question was filed with a client.
    With a panel open, New also kept it, empty, and the chat list stayed away."""
    d = rig.folder("Client onboarding")
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        rig.say(pg, "Quick question on my rent")
        plain = pg.evaluate("() => S.cur.id")
        pid = pg.evaluate("""async p => { const r = await post('/api/projects', {action: 'add', path: p, project: true}); await loadPj();
            const pid = r.pid || S.pj[0].id; rememberWhere({pid}); newThread({last: true}); return pid; }""", str(d))
        assert pg.evaluate("() => S.draft.pid") == pid                       # a folder just added: the new chat works in it
        client = rig.say(pg, "First steps for the client")
        assert pg.evaluate("() => S.cur.view.project_id") == pid

        pg.evaluate("id => openThread(id)", plain)
        pg.wait_for_function("id => S.cur && S.cur.id === id && S.cur.ready", arg=plain)
        pg.click("#newThread")
        assert pg.evaluate("() => [S.cur, S.draft.pid]") == [None, ""]
        assert not pg.evaluate("() => $('#newThread').classList.contains('on')")

        pg.evaluate("id => openThread(id)", client)
        pg.wait_for_function("id => S.cur && S.cur.id === id && S.cur.ready", arg=client)
        pg.evaluate("() => togglePanel('outputs', true)")
        pg.wait_for_selector("#panel:not([hidden])")
        pg.evaluate("() => newThread()")
        assert pg.evaluate("() => S.draft.pid") == pid                       # from a chat of the project: that project
        pg.wait_for_selector("#panel", state="hidden")
        pg.wait_for_selector("#newThread", state="visible")
        assert pg.errors == []


def test_working_and_done_do_not_look_the_same(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        look = pg.evaluate("""() => { S.threads = [{id: 'a', title: 'Running', kind: 'chat', state: 'working', updated: 2}, {id: 'b', title: 'Finished', kind: 'chat', state: 'idle', unread: true, updated: 1}];
            S.view = 'chat'; S.cur = null; renderSide();
            return ['run', 'done'].map(k => getComputedStyle(document.querySelector('#sideList .dot.' + k)).backgroundColor); }""")
        assert look[0] == "rgba(0, 0, 0, 0)" and look[1] != look[0], look    # a ring, and a full dot: told apart without colour


def test_buttons_that_repeat_down_a_list_say_what_they_are_for(rig):
    with sync_api.sync_playwright() as pw:
        pg = rig.page(pw)
        for page in ("models", "connectors", "skills", "appearance"):
            pg.evaluate("p => openSettings(p)", page)
            pg.wait_for_timeout(1500)
            names = pg.evaluate("""() => [...document.querySelectorAll('.scrim button, .scrim select, .scrim input')]
                .filter(e => e.offsetParent && e.type !== 'hidden').map(e => [e.tagName, (e.getAttribute('aria-label') || (e.getAttribute('aria-labelledby') || '').split(' ').map(i => document.getElementById(i)?.textContent || '').join(' ')
                    || (e.labels && e.labels[0]?.textContent) || (e.tagName === 'SELECT' ? '' : e.textContent) || e.title || e.placeholder || '').trim()])""")
            assert len(names) > 5, (page, names)
            assert not [n for n in names if not n[1]], (page, [n for n in names if not n[1]])
            words = [n[1] for n in names if n[0] == "BUTTON"]
            assert not [w for w in ("Make default", "Favorite", "Connect", "Set up", "Turn on", "Edit") if words.count(w) > 1], (page, words)
