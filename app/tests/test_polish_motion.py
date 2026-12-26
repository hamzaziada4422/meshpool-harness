"""Polish brief, Phase 4 (F19): while a turn runs, a reader at the end of the chat is never pulled up. An approval card
closing and the working line giving way to the reply made the column shorter for a moment, and the page jumped up
and back (85 to 114 px in the motion audit)."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_audit023 import app, page  # noqa: E402,F401  (the fixtures)
from test_ui_bugs018 import _fake_chat  # noqa: E402


def test_a_card_closing_mid_turn_does_not_move_a_reader_at_the_end(page):  # noqa: F811
    _fake_chat(page)
    got = page.evaluate("""async () => {
        const col = $('#col'), conv = $('#conv'), frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        for (let i = 0; i < 30; i++) { const p = document.createElement('p'); p.className = 'msg-ai'; p.textContent = 'Line ' + i; p.style.height = '60px'; col.appendChild(p); }
        const card = document.createElement('div'); card.style.height = '200px'; card.textContent = 'Allow just this?'; col.appendChild(card);
        S.cur.busy = true; S.pinned = true; S.settling = false; await frame();
        conv.scrollTop = conv.scrollHeight; await frame();
        const tops = []; conv.addEventListener('scroll', () => tops.push(conv.scrollTop));
        const before = conv.scrollTop;
        card.remove(); await frame();
        const held = conv.scrollTop;
        const p = document.createElement('p'); p.style.height = '260px'; p.textContent = 'The reply'; col.appendChild(p);
        await frame(); await new Promise(r => setTimeout(r, 400));
        const after = conv.scrollTop, gap = conv.scrollHeight - conv.scrollTop - conv.clientHeight;
        S.cur.busy = false;
        return {before, held, after, gap, min: col.style.minHeight, down: tops.every((t, i) => i === 0 || t >= tops[i - 1] - 1)}; }""")
    assert got["held"] >= got["before"] - 1, got          # the card going did not pull the page up
    assert got["after"] > got["before"] and got["gap"] < 8, got   # the reply grew it, and the reader follows the end
    assert got["min"] == "" and got["down"], got          # the hold let go once the reply filled the room
    assert page.errors == [], page.errors


def test_a_chat_that_is_not_running_gets_shorter_out_of_sight(page):  # noqa: F811
    """This test asked for the room to go at once, and that pulled the text down under the pointer after the end of a turn (gate 13: a click meant for
    "Open in Excel" landed on thumbs down). The room goes when nothing on the screen moves by it, and it never fills the window."""
    _fake_chat(page, "t-idle")
    got = page.evaluate("""async () => {
        const col = $('#col'), conv = $('#conv'), frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        for (let i = 0; i < 60; i++) { const p = document.createElement('p'); p.textContent = 'Line ' + i; p.style.height = '60px'; col.appendChild(p); }
        S.cur.busy = false; S.settling = false; S.pinned = true; await frame(); await frame();
        const h = col.offsetHeight, line = col.children[56], was = line.getBoundingClientRect().top; col.lastElementChild.remove(); col.lastElementChild.remove(); await frame();
        const still = line.getBoundingClientRect().top - was;
        S.pinned = false; S.userScrollAt = Date.now(); conv.scrollTop -= 200; await frame(); await frame();
        const now = col.offsetHeight, min = col.style.minHeight;
        S.pinned = true; conv.scrollTop = conv.scrollHeight; await frame(); while (col.children.length > 20) col.lastElementChild.remove(); await frame(); await frame();
        const last = col.lastElementChild.getBoundingClientRect(), box = conv.getBoundingClientRect();
        return {h, still, now, min, seen: last.bottom > box.top + box.height * .35}; }""")
    assert abs(got["still"]) <= 1 and got["now"] < got["h"] and got["min"] == "" and got["seen"], got
