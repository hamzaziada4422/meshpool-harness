"""The sheet preview and the cards under a reply (UXPREVIEW), in the real app in Chromium: the selected cell keeps its
size, the arrows move it, Arabic text and figures each read their own way, a wide table in a reply gives its words room,
and a card's two parts are one width with the whole slide in its thumbnail."""
from __future__ import annotations

from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import _code_chat, _fake_chat, app, page  # noqa: E402,F401

CSV = "City,Region,Sales\nCairo,North,1200\nالقاهرة,الشمال,-350.5\nAswan,South,90\n"


def _sheet(page, app):  # noqa: F811
    (Path(app["work"]) / "cities.csv").write_text(CSV, encoding="utf-8")
    _code_chat(page, app["work"])
    page.evaluate("r => { openPreview(r, 'cities.csv'); }", app["work"])
    page.wait_for_selector(".pv-sheet tbody tr td")


def test_a_click_on_a_cell_moves_nothing(page, app):  # noqa: F811
    _sheet(page, app)
    size = "(() => { const td = document.querySelectorAll('.pv-sheet tbody td')[4], r = td.getBoundingClientRect(), c = getComputedStyle(td); return [r.x, r.y, r.width, r.height, c.fontSize, c.borderRadius, c.display].join(); })()"
    before = page.evaluate(size)
    page.click(".pv-sheet tbody tr:nth-child(2) td:nth-of-type(2)")
    assert page.inner_text(".pv-fxbar") == "B2: North"
    assert page.evaluate(size) == before
    assert page.evaluate("document.querySelectorAll('.pv-sheet .sel').length") == 0       # .sel is the model picker's class (shell.css)


def test_the_arrows_move_the_selected_cell_and_the_formula_line_follows(page, app):  # noqa: F811
    _sheet(page, app)
    page.focus(".pv-filter")
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.tagName + ' ' + document.activeElement.getAttribute('role')") == "TABLE grid"
    assert page.inner_text(".pv-fxbar") == "A1: City"
    assert page.evaluate("getComputedStyle(document.querySelector('.pv-grid'), '::after').borderTopStyle") == "solid"      # the ring
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    assert page.inner_text(".pv-fxbar") == "C2: 1200"
    assert page.evaluate("[document.querySelectorAll('.pv-at').length, document.querySelector('.pv-at').textContent, document.querySelector('.pv-at').id === document.activeElement.getAttribute('aria-activedescendant')]") == [1, "1200", True]
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")                                                         # the headings: Enter sorts by this one
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    assert page.inner_text(".pv-fxbar") == "C3: -350.5"                                   # the smallest is first now
    page.keyboard.press("Tab")
    assert page.evaluate("!document.querySelector('.pv-sheet').contains(document.activeElement)")          # one Tab stop for the whole table
    assert page.evaluate("[...document.querySelectorAll('.pv-sheet thead th.sortable')].map(t => t.getAttribute('aria-label'))") == ["Column A", "Column B", "Column C"]
    assert page.evaluate("[...document.querySelectorAll('.pv-grip')].every(g => g.getAttribute('aria-hidden') === 'true')")
    assert page.errors == [], page.errors


def test_arabic_words_and_figures_each_read_their_own_way(page, app):  # noqa: F811
    _sheet(page, app)
    page.evaluate("document.documentElement.dir = 'rtl'")
    got = page.evaluate("""[...document.querySelectorAll('.pv-sheet tbody tr:nth-child(3) td')].map(td => { const c = getComputedStyle(td); return [c.direction, c.textAlign, c.unicodeBidi]; })""")
    assert [g[0] for g in got] == ["rtl", "rtl", "ltr"], got
    assert got[0][1] == "start" and got[2][1:] == ["right", "isolate"], got
    assert page.evaluate("getComputedStyle(document.querySelector('.pv-sheet tbody tr:nth-child(2) td')).direction") == "ltr"      # Cairo


def test_words_in_a_reply_table_get_room_and_figures_stay_narrow(page):  # noqa: F811
    _fake_chat(page)
    say = "Lending to small firms grew in every region, and the cost of funds fell for a third year in a row"
    head = "| " + " | ".join(["Unit", "What happened"] + [f"Y{i}" for i in range(1, 9)]) + " |"
    row = "| North | " + say + " | " + " | ".join(["-1,234.5"] * 8) + " |"
    page.evaluate("t => { [{type: 'user', text: 'x', i: 0}, {type: 'assistant', text: t, i: 1}, {type: 'turn_end', i: 2}].forEach(applyEv); }",
                  head + "\n|" + "---|" * 10 + "\n" + row)
    page.wait_for_selector(".msg-ai .tblw td")
    got = page.evaluate("""(() => { const t = document.querySelector('.tblw'), td = [...t.querySelectorAll('tr:last-child td')], fs = parseFloat(getComputedStyle(td[1]).fontSize), lh = parseFloat(getComputedStyle(td[2]).lineHeight) || fs * 1.5;
        return {em: td[1].getBoundingClientRect().width / fs, num: td[2].getBoundingClientRect().width / fs, lines: (td[2].scrollHeight - 16) / lh, one: (() => { const r = document.createRange(); r.selectNodeContents(td[2]); return r.getClientRects().length; })(), scrolls: t.scrollWidth > t.clientWidth}; })()""")
    assert 20 <= got["em"] <= 26.5 and got["num"] < 8 and got["one"] == 1 and got["scrolls"], got
    # three columns of words still fit the chat: they share its width and wrap, nobody has to scroll to compare them
    page.evaluate("t => { [{type: 'user', text: 'y', i: 3}, {type: 'assistant', text: t, i: 4}, {type: 'turn_end', i: 5}].forEach(applyEv); }",
                  "| Option | For | Against |\n|---|---|---|\n" + "| " + " | ".join([say] * 3) + " |")
    page.wait_for_function("() => document.querySelectorAll('.msg-ai .tblw').length === 2")
    small = page.evaluate("[...document.querySelectorAll('.msg-ai .tblw')].map(t => t.scrollWidth > t.clientWidth + 1)")
    assert small == [True, False], small


def test_a_cards_two_parts_are_one_width_and_the_thumbnail_is_whole(page, app):  # noqa: F811
    _code_chat(page, app["work"])
    page.set_viewport_size({"width": 1000, "height": 700})
    # drawn and measured in one step: a late refresh of the chat may clear what a test put in it
    got = page.evaluate("""() => { const w = document.createElement('div'), foot = document.createElement('div'); w.style.width = '584px'; w.append(foot); $('#col').append(w);   // the chat's width with the preview open: one card a row
        S.cur.tpaths = ['Costs.xlsx']; pvTurnCards(S.cur, foot, 0);
        return ['.pvwrap', '.pvcard', '.pvnative'].map(s => Math.round(document.querySelector(s).getBoundingClientRect().width)); }""")
    assert got == [584] * 3, got
    # the slide's own picture (16:9) in the card's and in the Artifacts page's box: all of it inside, nothing cut
    fit = page.evaluate("""async () => { const h = document.createElement('div'), src = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900"/>'); h.style.width = '290px';
        h.innerHTML = `<span class="pvth page wide"><img></span><div class="gcard art"><div class="gth page wide"><img></div></div>`; document.body.append(h);
        for (const i of h.querySelectorAll('img')) { i.src = src; await i.decode(); }
        const r = [...h.querySelectorAll('img')].map(i => [getComputedStyle(i).objectFit, i.getBoundingClientRect().height <= i.parentElement.getBoundingClientRect().height + 1]); h.remove(); return r; }""")
    assert fit == [["contain", True], ["contain", True]], fit
