"""Keys do what they say (UXKEYS): Esc closes one thing and only then stops a job, Tab moves on, Enter opens what is
marked, arrows work in tabs and choices, and shortcuts work with an Arabic keyboard. Real key presses in the real app."""
from __future__ import annotations

import json
import socket
import time

import pytest

from f1_support import App, new_page, sync_api

WIDE, SMALL = {"width": 1280, "height": 800}, {"width": 500, "height": 350}
JOB = "() => { window.stops = 0; stopNow = async () => { window.stops++; }; const o = cfg; cfg = () => Object.assign(o(), {busy: true}); }"      # a job that runs until the test ends
FOCUS = "() => { const a = document.activeElement; return a.id || a.dataset?.p || a.dataset?.t || a.className || a.tagName; }"


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(tmp, lang):
    mock = _port()       # conftest points every test at a dead address, and the environment wins over the settings file
    app = App(tmp, _port(), mock, extra_env={"MH_TEST_UI_LANG": lang, "MESHPOOL_BASE_URL": f"http://127.0.0.1:{mock}/v1"})
    for n in ("Bakery", "Clients", "Photos"):
        (tmp / "home" / n).mkdir()
    for n in ("Lemon prices", "Orange prices"):
        cid = app.api("/api/agent", {"harness": "meshpool-work", "kind": "cowork", "mode": "auto", "task": n})["id"]
        app.api(f"/api/agent/{cid}/send", {"text": "What is two plus two?"})
        for _ in range(60):
            time.sleep(0.5)
            now = app.api(f"/api/agent/{cid}?since=0")
            if now["state"] not in ("starting", "working", "waiting"):
                break
        else:
            app.stop()
            pytest.fail(f"the first answer never came: {n}, {now['state']}, {str(now.get('events'))[-600:]}")
        app.api(f"/api/threads/{cid}", {"action": "rename", "title": n})
    return app


@pytest.fixture(scope="module")
def browser(tmp_path_factory):
    apps, tabs = {}, []
    with sync_api.sync_playwright() as pw:
        def get(lang="en", size=WIDE, chat=True):
            app = apps.get(lang) or apps.setdefault(lang, _serve(tmp_path_factory.mktemp("keys" + lang), lang))
            b, pg = new_page(pw, app, **WIDE)
            tabs.append(b)
            pg.set_viewport_size(size)
            pg.home = app.tmp / "home"
            if chat:
                pg.wait_for_function("() => S.threads.some(t => t.title.startsWith('Lemon'))", timeout=20000)
                pg.evaluate("() => { S.panel = S.panelWas = null; openThread(S.threads.find(t => t.title.startsWith('Lemon')).id); renderPanel(); }")
                pg.wait_for_selector("#panelBtn", state="attached")
                pg.wait_for_function("() => !cfg().busy && !cfg().starting && !S.cur.view.prefill", timeout=40000)
            else:
                pg.evaluate("() => { S.panel = null; newThread({}); }")
            pg.wait_for_timeout(300)
            return pg
        yield get
        for b in tabs:
            b.close()
    for a in apps.values():
        a.stop()


def press(pg, *keys):
    for k in keys:
        pg.keyboard.press(k)
        pg.wait_for_timeout(80)


def arabic_key(pg, code, key, ctrl=False):
    """What an Arabic keyboard sends: its own letter, at the place (code) of the Latin one."""
    pg.evaluate("""([code, key, ctrlKey]) => document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {code, key, ctrlKey: ctrlKey && !isMac, metaKey: ctrlKey && isMac,
        bubbles: true, cancelable: true}))""", [code, key, ctrl])
    pg.wait_for_timeout(150)


# ------------------------------------------------------------------------------------------------ Esc
def test_esc_closes_the_side_panel_first_and_stops_the_job_only_after(browser):
    pg = browser()
    pg.evaluate(JOB)
    pg.click("#panelBtn")
    pg.click("#pbody")
    press(pg, "Escape")
    assert pg.evaluate("() => [S.panel, window.stops]") == [None, 0]
    assert pg.evaluate(FOCUS) == "panelBtn"                    # back on what opened it
    press(pg, "Escape")
    assert pg.evaluate("() => window.stops") == 1
    pg.evaluate("() => { store('escstop', 'off'); }")
    press(pg, "Escape")
    pg.click("#input")
    press(pg, "Escape")
    assert pg.evaluate("() => window.stops") == 1, "'Does nothing' holds wherever the focus is"
    pg.evaluate("() => { store('escstop', 'on'); }")
    press(pg, "Escape")
    assert pg.evaluate("() => window.stops") == 2              # from the message box once, not twice
    assert pg.errors == []


def test_esc_in_the_message_box_stops_the_job_and_leaves_the_side_panel_open(browser):
    pg = browser()
    pg.evaluate(JOB)
    pg.click("#panelBtn")
    pg.click("#input")
    press(pg, "Escape")
    assert pg.evaluate("() => [S.panel, window.stops]") == ["progress", 1], "the panel beside the chat took the key, and the task ran on"
    pg.evaluate("() => { store('escstop', 'off'); }")
    press(pg, "Escape")
    assert pg.evaluate("() => [S.panel, window.stops]") == [None, 1]
    assert pg.errors == []


def test_esc_closes_one_thing_at_a_time_and_a_held_key_stops_nothing(browser):
    pg = browser()
    pg.evaluate(JOB)
    pg.click("#panelBtn")
    pg.click("#attBtn")
    pg.wait_for_selector("#ctx")
    press(pg, "Escape")
    assert pg.evaluate("() => [!!$('#ctx'), S.panel, window.stops]") == [False, "progress", 0]
    pg.keyboard.down("Escape")
    pg.keyboard.down("Escape")                                  # a key held down repeats
    pg.keyboard.up("Escape")
    assert pg.evaluate("() => [S.panel, window.stops]") == [None, 0]
    pg.evaluate("() => { openSettings('appearance'); }")
    pg.wait_for_selector(".modal .mpage")
    press(pg, "Escape")
    assert pg.evaluate("() => [!!$('.scrim'), window.stops]") == [False, 0]
    assert pg.errors == []


def test_esc_in_a_small_window_closes_the_sidebar_or_panel_that_covers_the_chat(browser):
    pg = browser(size=SMALL)
    pg.evaluate(JOB)
    for opener, is_open in (("showSide", "() => $('#app').classList.contains('sideopen')"), ("panelBtn", "() => !!S.panel")):
        pg.focus("#" + opener)
        press(pg, "Enter")
        assert pg.evaluate(is_open)
        press(pg, "Escape")
        assert not pg.evaluate(is_open) and pg.evaluate("() => window.stops") == 0
        assert pg.evaluate(FOCUS) == opener
    assert pg.errors == []


MEM = """() => { api = (o => async (u, b) => String(u).startsWith('/api/xray') ? {note: 'Sent with your first message.', memory_on: true, excluded: [], sections: [{title: 'You', facts: [{id: 'f1', text: 'Works in Cairo', scope_label: 'Everywhere'}]}]} : o(u, b))(api); }"""


def memory(pg):
    """'What meshpool remembers', opened from the + menu as a person does."""
    pg.click("#attBtn")
    pg.click("#ctx .mi:has-text('Memory')")
    pg.click("#ctx .mi:has-text('remembers')")
    pg.wait_for_selector(".mem-pop")
    pg.wait_for_timeout(100)


def test_esc_closes_the_memory_popover_alone(browser):
    pg = browser()
    pg.evaluate(JOB)
    pg.evaluate(MEM)
    now = "() => [!!$('.mem-pop'), S.panel, window.stops]"
    memory(pg)
    press(pg, "Escape")
    assert pg.evaluate(now) == [False, None, 0]                 # the job goes on
    pg.click("#panelBtn")
    memory(pg)
    press(pg, "Escape")
    assert pg.evaluate(now) == [False, "progress", 0]           # and the panel stays
    memory(pg)
    pg.click(".mem-pop [data-leave]")                           # a tick in it does not keep Esc from closing it
    press(pg, "Escape")
    assert pg.evaluate(now) == [False, "progress", 0] and pg.evaluate(FOCUS) == "attBtn"
    # over a window or a menu opened after it: that one first
    memory(pg)
    press(pg, "Control+k", "Escape")
    assert pg.evaluate("() => !$('#srch')") and pg.evaluate(now) == [True, "progress", 0]
    press(pg, "Escape", "Escape")
    assert pg.evaluate(now) == [False, None, 0]
    # the two other popovers made by the same function
    for show in ("whyPop010($('#attBtn'), {title: 'A', body: 'B'})", "popAt($('#attBtn'), '<h4>1 memory given</h4>', 'src')"):
        pg.evaluate("() => { " + show + "; }")
        pg.wait_for_timeout(50)
        press(pg, "Escape")
        assert pg.evaluate(now) == [False, None, 0], show
    press(pg, "Escape")
    assert pg.evaluate("() => window.stops") == 1
    assert pg.errors == []


def test_esc_closes_the_memory_popover_before_an_open_file(browser):
    pg = browser()
    pg.evaluate(MEM)
    pg.evaluate("() => { openPreviewCode('html', '<p>hi</p>'); }")
    pg.wait_for_function("() => PVX.open")
    memory(pg)
    press(pg, "Escape")
    assert pg.evaluate("() => [!!$('.mem-pop'), PVX.open]") == [False, True]
    press(pg, "Escape")
    assert pg.evaluate("() => PVX.open") is False


# ------------------------------------------------------------------------------------------------ half a screen
@pytest.mark.parametrize("lang,width", [("en", 960), ("en", 800), ("ar", 900)])
def test_in_half_a_screen_the_chat_beside_the_panel_stays_in_use(browser, lang, width):
    pg = browser(lang, size={"width": width, "height": 700})
    pg.click("#panelBtn")
    pg.wait_for_timeout(300)
    assert not pg.evaluate("() => $('#main').inert")
    seen = "sel => { const p = $('#panel').getBoundingClientRect(); return [...document.querySelectorAll(sel)].map(e => { const r = e.getBoundingClientRect(), l = Math.max(r.left, 0), x = r.right <= p.left || r.left >= p.right ? (r.left + r.right) / 2 : r.left < p.left ? (l + p.left) / 2 : (p.right + r.right) / 2; return [x, r.top + 12]; })[0]; }"
    x, y = pg.evaluate(seen, "#input")
    pg.mouse.click(x, y)
    pg.keyboard.type("abc")
    assert pg.input_value("#input") == "abc" and pg.evaluate("() => S.panel") == "progress"
    pg.fill("#input", "")
    # a button in the chat is pressed with one press
    pg.evaluate("() => { window.hit = 0; const b = document.createElement('button'); b.id = 'probe'; b.textContent = 'Allow just this'; b.style.cssText = 'display:block;width:100%'; b.onclick = () => { window.hit++; }; $('#col').append(b); b.scrollIntoView({block: 'center'}); }")
    pg.mouse.click(*pg.evaluate(seen, "#probe"))
    assert pg.evaluate("() => [window.hit, S.panel]") == [1, "progress"]
    pg.focus("#input")
    press(pg, "Escape")                                         # Esc still closes the panel
    assert pg.evaluate("() => S.panel") is None and pg.evaluate(FOCUS) == "input"
    # by keyboard: when the panel lies over the button that opened it, the keyboard goes on in the panel, and Esc gives it back
    pg.focus("#panelBtn")
    press(pg, "Enter")
    assert pg.evaluate("() => { const a = document.activeElement, r = a.getBoundingClientRect(); return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)?.closest('button') === a; }")
    press(pg, "Escape")
    assert pg.evaluate("() => S.panel") is None and pg.evaluate(FOCUS) == "panelBtn"
    assert pg.errors == []


def test_a_press_beside_a_panel_that_covers_the_chat_is_not_lost(browser):
    pg = browser(size={"width": 700, "height": 700})
    pg.click("#panelBtn")
    pg.wait_for_timeout(300)
    assert pg.evaluate("() => $('#main').inert && innerWidth - $('#panel').offsetWidth") == 240
    box = pg.evaluate("() => { const r = $('#input').getBoundingClientRect(); return [r.left + 20, r.top + 10]; }")
    pg.mouse.click(*box)
    pg.wait_for_timeout(100)
    pg.keyboard.type("abc")
    assert pg.input_value("#input") == "abc" and pg.evaluate("() => S.panel") is None
    pg.fill("#input", "")
    pg.evaluate("() => { window.hit = 0; const b = document.createElement('button'); b.id = 'probe'; b.textContent = 'Allow just this'; b.style.cssText = 'display:block;width:100%'; b.onclick = () => { window.hit++; }; $('#col').append(b); b.scrollIntoView({block: 'center'}); }")
    pg.click("#panelBtn")
    pg.wait_for_timeout(300)
    x, y = pg.evaluate("() => { const r = $('#probe').getBoundingClientRect(); return [r.left + 20, r.top + 10]; }")
    pg.mouse.click(x, y)
    pg.wait_for_timeout(100)
    assert pg.evaluate("() => [window.hit, S.panel]") == [1, None]
    assert pg.errors == []


# ------------------------------------------------------------------------------------------------ over the chat
def test_what_opens_over_the_chat_takes_the_keyboard(browser):
    pg = browser(size=SMALL)
    for opener, box in (("showSide", "#side"), ("panelBtn", "#panel")):
        pg.focus("#" + opener)
        press(pg, "Enter")
        inside = f"() => $('{box}').contains(document.activeElement)"
        assert pg.evaluate(inside), opener
        assert pg.evaluate("() => $('#main').inert")
        for _ in range(14):
            press(pg, "Tab")
            assert pg.evaluate(inside), (opener, pg.evaluate(FOCUS))
        press(pg, "Escape")
        assert not pg.evaluate("() => $('#main').inert")
    # a chat picked in the sidebar: the keyboard is in the message box, not on a row that is gone
    pg.focus("#showSide")
    press(pg, "Enter")
    pg.click(".th:has-text('Orange')")
    pg.wait_for_timeout(300)
    assert not pg.evaluate("() => $('#main').inert") and pg.evaluate(FOCUS) == "input"
    # New in the sidebar shows the new chat, ready to type in
    pg.focus("#showSide")
    press(pg, "Enter")
    pg.click("#newThread")
    pg.wait_for_timeout(300)
    assert not pg.evaluate("() => $('#main').inert || $('#app').classList.contains('sideopen')") and pg.evaluate(FOCUS) == "input"
    pg.evaluate("() => { openThread(S.threads.find(t => t.title.startsWith('Orange')).id); }")
    pg.wait_for_timeout(300)
    # a panel meshpool opens by itself does not take the keyboard from the person who types
    pg.evaluate("() => { togglePanel('browser', true, true); }")
    pg.wait_for_timeout(200)
    assert pg.evaluate(FOCUS) == "input" and not pg.evaluate("() => $('#main').inert")
    assert pg.errors == []


def test_beside_the_chat_nothing_is_inert_and_the_focus_stays(browser):
    pg = browser()
    pg.click("#panelBtn")
    pg.wait_for_timeout(200)
    assert pg.evaluate(FOCUS) == "panelBtn" and not pg.evaluate("() => $('#main').inert || $('#side').inert")
    pg.click("#input")
    pg.keyboard.type("hello")
    assert pg.input_value("#input") == "hello"
    pg.fill("#input", "")


def test_a_panel_the_person_closed_does_not_come_back(browser):
    pg = browser()
    pg.click("#panelBtn")
    pg.evaluate("() => { goPage('projects'); S.panel = S.panelWas; S.panelWas = 'progress'; S.view = 'chat'; window.ended = 0; window.endSignIn = () => { window.ended++; }; }")
    pg.evaluate("() => { togglePanel(S.panel); openThread(S.threads.find(t => t.title.startsWith('Orange')).id); }")
    assert pg.evaluate("() => S.panel") is None
    pg.evaluate("() => { BRW.src = 'signin'; togglePanel('browser', true); togglePanel('browser'); }")
    assert pg.evaluate("() => window.ended") == 1               # the sign-in panel closed with the X ends the sign-in


# ------------------------------------------------------------------------------------------------ Search
def test_search_tab_moves_and_enter_does_what_the_focus_says(browser):
    pg = browser()
    now = pg.evaluate("() => S.cur.id")
    press(pg, "Control+k")
    pg.wait_for_selector("#srchList .sres[data-i]")
    press(pg, "Tab")
    assert pg.evaluate("() => !!$('#srch') && S.cur?.id") == now and pg.evaluate(FOCUS) == "srchX"
    assert pg.locator(".srch-keys").count() == 0                # no bar of key hints (owner, 24 December 2026)
    press(pg, "Enter")
    assert pg.evaluate("() => !$('#srch') && S.cur?.id") == now, "Enter on Close search closes it and opens nothing"
    assert pg.errors == []


def test_after_a_result_is_opened_typing_goes_to_the_message_box(browser):
    pg = browser()
    pg.focus("#navSearch")
    press(pg, "Enter")
    pg.wait_for_selector("#srchList .sres[data-i]")
    pg.fill("#srchIn", "Orange")
    pg.wait_for_function("() => $$('#srchList .sres[data-i]').length && $$('#srchList .sres .stt')[0].textContent.startsWith('Orange')")
    press(pg, "Enter")
    pg.wait_for_function("() => document.activeElement?.id === 'input'", timeout=5000)    # the chat is loaded first
    pg.keyboard.type("thanks for that")
    assert not pg.query_selector("#srch") and pg.input_value("#input") == "thanks for that"
    pg.fill("#input", "")
    # the menu of a result has the keyboard; Esc closes it, and the next Esc closes Search
    press(pg, "Control+k")
    pg.wait_for_selector("#srchList .sres[data-i]")
    pg.fill("#srchIn", "Orange")
    pg.wait_for_function("() => $$('#srchList .sres[data-i]').length && $$('#srchList .sres .stt')[0].textContent.startsWith('Orange')")
    press(pg, "Alt+Enter")
    assert pg.evaluate("() => $('#ctx').contains(document.activeElement)")
    press(pg, "Escape")
    assert not pg.query_selector("#ctx") and pg.evaluate(FOCUS) == "srchIn"
    press(pg, "Escape")
    assert not pg.query_selector("#srch")
    # closed without a choice: back where it was opened
    pg.focus("#navSearch")
    press(pg, "Enter")
    pg.wait_for_selector("#srch")
    press(pg, "Escape")
    assert pg.evaluate(FOCUS) == "navSearch"


SAID = """box => { const i = $(box), id = i.getAttribute('aria-activedescendant'), r = id && document.getElementById(id), l = document.getElementById(i.getAttribute('aria-controls'));
    return {role: i.getAttribute('role'), open: i.getAttribute('aria-expanded'), row: r?.textContent, act: !!r?.classList.contains('act'), option: r?.getAttribute('role'), sel: r?.getAttribute('aria-selected'), list: l?.getAttribute('role'), name: l?.getAttribute('aria-label')}; }"""


def test_search_and_the_slash_list_say_which_row_is_marked(browser):
    pg = browser(chat=False)
    press(pg, "Control+k")
    pg.wait_for_selector("#srchList .sres[data-i]")
    first = pg.evaluate(SAID, "#srchIn")
    press(pg, "ArrowDown")
    second = pg.evaluate(SAID, "#srchIn")
    press(pg, "Escape")
    pg.click("#input")
    press(pg, "/")
    third = pg.evaluate(SAID, "#input")
    press(pg, "ArrowDown")
    fourth = pg.evaluate(SAID, "#input")
    for got in (first, second, third, fourth):
        assert got["row"] and got["name"] and {k: got[k] for k in ("role", "open", "act", "option", "sel", "list")} == {
            "role": "combobox", "open": "true", "act": True, "option": "option", "sel": "true", "list": "listbox"}, got
    assert first["row"] != second["row"] and third["row"] != fourth["row"]
    press(pg, "Escape")
    assert pg.evaluate("() => ['role', 'aria-expanded', 'aria-controls', 'aria-activedescendant'].map(a => $('#input').getAttribute(a))") == [None] * 4
    pg.fill("#input", "")


# ------------------------------------------------------------------------------------------------ the folder picker
def test_the_folder_picker_has_one_place(browser):
    pg = browser(chat=False)
    pg.evaluate("h => { window.got = null; browseFolder(h).then(v => { window.got = v; }); }", str(pg.home))
    pg.wait_for_selector("#fbList [data-p]")
    name = "() => document.activeElement.textContent.trim()"
    assert "whole home folder" in pg.inner_text(".dlg.fb [data-a='1']")
    press(pg, "ArrowDown", "ArrowDown")
    row = pg.evaluate(name)
    assert row == "Bakery" and pg.inner_text("#fbList .act").strip() == row
    assert pg.inner_text(".dlg.fb [data-a='1']") == "Use Bakery" and "Bakery" in pg.inner_text("#fbSel")
    assert pg.evaluate("() => [$('#fbList').getAttribute('aria-label'), document.activeElement.getAttribute('role'), document.activeElement.getAttribute('aria-selected')]") == ["Folders", "option", "true"]
    press(pg, "Tab")
    assert pg.evaluate(FOCUS) == "fbNew"                       # the list is one stop
    press(pg, "Shift+Tab", "Enter")
    pg.wait_for_function("() => $('#fbCrumbs .here').textContent === 'Bakery'")
    assert pg.inner_text(".dlg.fb [data-a='1']") == "Use Bakery"
    pg.focus(".dlg.fb [data-a='1']")
    press(pg, "Enter")
    assert pg.evaluate("() => window.got").endswith("Bakery")
    assert pg.errors == []


def test_the_folder_picker_says_when_the_folder_is_gone(browser):
    pg = browser(chat=False)
    pg.route("**/api/projects", lambda r: r.fulfill(json={"path": "/h", "home": "/h", "parent": "/", "dirs": ["New place"], "missing": True}))
    pg.evaluate("() => { browseFolder('/h/old'); }")
    pg.wait_for_selector("#fbList [data-p]")
    assert pg.inner_text("#fbGone") == "That folder is gone. Pick the new place."


# ------------------------------------------------------------------------------------------------ an Arabic keyboard
def test_shortcuts_work_with_an_arabic_keyboard(browser):
    pg = browser()
    pg.click("#input")
    arabic_key(pg, "KeyK", "\u0646")
    assert not pg.query_selector("#srch"), "typing opens nothing"
    arabic_key(pg, "KeyK", "\u0646", ctrl=True)
    assert pg.query_selector("#srch")
    press(pg, "Escape")
    arabic_key(pg, "KeyB", "\u0644\u0627", ctrl=True)            # one key, two letters
    assert pg.evaluate("() => $('#app').classList.contains('noside')")
    arabic_key(pg, "KeyB", "\u0644\u0627", ctrl=True)
    pg.focus("#ttl")
    press(pg, "Enter")
    pg.wait_for_selector("#ctx")
    arabic_key(pg, "KeyR", "\u0642")
    pg.wait_for_function("() => !$('#ctx') && document.activeElement.closest('[contenteditable=true], input')")
    press(pg, "Escape")
    # Latin keyboards keep their own signs: German minus stands where / is, a comma on Dvorak where W is, and AltGr types
    keys = """() => [['-', 'Slash'], [',', 'KeyW'], ['K', 'KeyK'], ['\u0119', 'KeyE', true], ['Enter', 'Enter'], ['\u0661', 'Digit1'], ['\u0638', 'Slash']].map(([key, code, altKey]) => keyOf({key, code, altKey}))"""
    assert pg.evaluate(keys) == ["-", ",", "k", "\u0119", "enter", "1", "/"]


def test_left_and_right_go_the_way_they_point_in_arabic(browser):
    pg = browser("ar", chat=False)
    press(pg, "Control+k")
    pg.wait_for_selector("#srchList .sres[data-i]")
    # one list and no row of kinds since 24 December 2026: Left and Right stay with the text, Down goes to the next result
    press(pg, "ArrowLeft")
    assert pg.evaluate("() => $('#srchList .sres.act').dataset.i") == "0" and pg.locator(".srch-tabs").count() == 0
    # title and date stand apart
    pg.evaluate("() => { $('#srchList').innerHTML = '<div class=\"sres\" data-i=\"0\"><span class=\"sbody\"><span class=\"stt\">\u0627\u0644\u0646\u0645\u0648<span class=\"sdate\">23</span></span></span></div>'; }")
    gap = pg.evaluate("() => { const t = $('#srchList .stt'), r = document.createRange(); r.selectNode(t.firstChild); return r.getBoundingClientRect().left - $('.sdate').getBoundingClientRect().right; }")
    assert gap >= 7
    words = pg.evaluate("() => $('#srch').textContent.replace(/Esc|Alt|meshpool/g, '') + $$('#srch [aria-label], #srch [placeholder]').map(x => x.getAttribute('aria-label') + (x.placeholder || '')).join(' ')")
    press(pg, "Escape")
    assert not [w for w in ("Search", "Close", "Open", "Artifacts", "Actions", "Recents", "New chat", "Results", "All") if w in words], words
    pg.focus("#attBtn")
    press(pg, "Enter")
    pg.wait_for_selector("#ctx .mi-s")
    row = pg.evaluate("() => { const b = $$('#ctx .mi').find(x => $('.mi-s', x)); b.focus(); return b.textContent; }")
    press(pg, "ArrowLeft")
    assert pg.query_selector("#ctx [data-back]"), "the arrow that points into the menu opens it"
    press(pg, "ArrowRight")
    assert not pg.query_selector("#ctx [data-back]") and pg.evaluate("() => document.activeElement.textContent") == row
    press(pg, "Escape")
    assert pg.errors == []


# ------------------------------------------------------------------------------------------------ menus, tabs, choices
def test_tab_in_a_menu_goes_on_from_its_button(browser):
    pg = browser(chat=False)
    pg.focus("#attBtn")
    press(pg, "Tab")
    after = pg.evaluate(FOCUS)
    pg.focus("#attBtn")
    press(pg, "Enter", "ArrowDown", "Tab")
    assert not pg.query_selector("#ctx") and pg.evaluate(FOCUS) == after
    pg.focus("#attBtn")
    press(pg, "Enter")
    row = pg.evaluate("() => { const b = $$('#ctx .mi').filter(x => $('.mi-s', x))[1]; b.focus(); return b.textContent; }")
    press(pg, "ArrowRight", "ArrowLeft")
    assert pg.evaluate("() => document.activeElement.textContent") == row, "back on the row that opened it"
    press(pg, "Escape")
    assert pg.evaluate(FOCUS) == "attBtn"


def test_the_arrow_keys_work_in_tabs_and_choices(browser):
    pg = browser()
    pg.evaluate("() => { openSettings('appearance'); }")
    pg.wait_for_selector("[data-th='light']")
    pg.focus("[data-th='light']")
    press(pg, "ArrowRight")
    assert pg.evaluate("() => [document.activeElement.dataset.th, document.activeElement.getAttribute('aria-checked'), document.documentElement.dataset.theme]") == ["dark", "true", "dark"]
    press(pg, "ArrowLeft")
    assert pg.evaluate("() => document.documentElement.dataset.theme") == "light"
    pg.focus("#subtabs [aria-selected=true]")
    was = pg.evaluate("() => document.activeElement.textContent")
    press(pg, "ArrowRight")
    pg.wait_for_timeout(300)
    assert pg.evaluate("() => [document.activeElement.getAttribute('aria-selected'), document.activeElement.textContent !== $w]".replace("$w", json.dumps(was))) == ["true", True]
    pg.evaluate("() => { closeSettings(); }")
    pg.wait_for_timeout(300)
    pg.click("#panelBtn")
    pg.focus("#ptabs [aria-selected=true]")
    press(pg, "ArrowRight")
    pg.wait_for_timeout(600)
    assert pg.evaluate("() => document.activeElement.dataset.t === S.panel && S.panel !== 'progress'")
    press(pg, "Escape")
    pg.focus("#modeChat") if pg.is_visible("#modeChat") else pg.evaluate("() => { toggleSide(); $('#modeChat').focus(); }")
    press(pg, "ArrowRight")
    pg.wait_for_timeout(600)
    assert pg.evaluate("() => [S.mode, document.activeElement.id]") == ["code", "modeCode"]
    press(pg, "ArrowLeft")
    assert pg.errors == []


# ------------------------------------------------------------------------------------------------ popups in place
@pytest.mark.parametrize("size", [WIDE, SMALL])
@pytest.mark.parametrize("chat", [True, False])
def test_the_slash_list_never_covers_the_line_you_type(browser, size, chat):
    pg = browser(size=size, chat=chat)
    pg.click("#input")
    for ch in "/", "m", "Backspace":
        press(pg, ch)
        got = pg.evaluate("() => { const p = $('#pop').getBoundingClientRect(), l = $('#input').getBoundingClientRect(); return {over: Math.min(p.bottom, l.bottom) - Math.max(p.top, l.top), top: p.top, bottom: innerHeight - p.bottom, h: p.height}; }")
        assert got["over"] <= 0 and got["top"] >= 0 and got["bottom"] >= 0 and got["h"] >= 40, got
    press(pg, "Escape")
    pg.fill("#input", "")


def test_a_menu_keeps_its_place_when_a_sub_menu_opens(browser):
    pg = browser(chat=False)
    pg.click("#attBtn")
    pg.wait_for_timeout(400)                                    # it slides 4px into place
    box = "() => { const r = $('#ctx').getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.bottom)]; }"
    first = pg.evaluate(box)
    pg.click("#ctx .mi:has-text('Skills')")
    pg.wait_for_timeout(200)
    second = pg.evaluate(box)
    assert first[:2] == second[:2] and second[2] <= max(first[2], first[1] + 280), (first, second)
    assert pg.evaluate("() => $('#ctx').scrollHeight > $('#ctx').clientHeight")      # the rest is reached by scrolling
    press(pg, "Escape")
