"""Edges that line up, and controls that stay in reach (0.0.52, from a design review)."""
from __future__ import annotations

import pytest

from test_ws09_ui import _make_chat, _open, app, page  # noqa: F401 - app and page are fixtures

BOX = """() => { const r = s => { const b = $(s).getBoundingClientRect(); return [Math.round(b.left), Math.round(b.right)]; };
    return {box: r('#composer'), reply: r('#col .msg-ai'), mine: r('#col .msg-user')}; }"""


@pytest.mark.parametrize("width", [1440, 1100])
def test_the_text_and_the_message_box_share_their_edges(page, app, width):  # noqa: F811
    cid = _make_chat(app)
    page.set_viewport_size({"width": width, "height": 800})
    _open(page, cid)
    page.wait_for_function("() => S.cur && !S.cur.stage && $('#col .msg-ai')", timeout=30000)
    got = page.evaluate(BOX)
    assert abs(got["box"][0] - got["reply"][0]) <= 1 and abs(got["box"][1] - got["reply"][1]) <= 1, got
    assert got["reply"] == got["mine"], got


def _many(page):  # noqa: F811
    page.evaluate("""() => { const t = Date.now() / 1000; S.threads = Array.from({length: 60}, (_, i) => ({id: 'x' + i, title: 'Compare the warehouse numbers against the plan ' + i, kind: 'chat', updated: t - i, state: 'idle'}));
        S.mode = 'chat'; renderSide(); }""")


def test_new_and_search_stay_in_reach_and_names_use_the_row(page, app):  # noqa: F811
    _many(page)
    page.evaluate("() => { $('#sideList').scrollTop = 600; }")
    page.wait_for_timeout(200)
    got = page.evaluate("""() => { const at = s => { const b = $(s).getBoundingClientRect(), e = document.elementFromPoint(b.left + 40, b.top + b.height / 2); return !!e && !!e.closest(s); };
        const rows = $$('#sideList .th').map(x => x.getBoundingClientRect()), sw = $('.modesw').getBoundingClientRect(), row = $$('#sideList .th')[30], t = $('.tt', row).getBoundingClientRect(), r = row.getBoundingClientRect();
        return {fresh: at('#newThread'), search: at('#navSearch'), left: Math.abs(sw.left - r.left), right: Math.abs(sw.right - r.right), free: r.right - t.right, n: rows.length}; }""")
    assert got["n"] > 30 and got["fresh"] and got["search"], got
    assert got["left"] <= 1 and got["right"] <= 1, got
    assert got["free"] <= 24, got                  # the row's edge and its status dot; 60 px beside a cut name stayed empty


def test_a_row_reached_with_the_keyboard_is_not_under_the_pinned_part(page, app):  # noqa: F811
    _many(page)
    page.evaluate("() => { $('#sideList').scrollTop = 900; }")
    got = page.evaluate("""() => { const r = $$('#sideList .th')[12]; r.focus(); r.scrollIntoView({block: 'nearest'}); return r.getBoundingClientRect().top - $('#sideList > .nav').getBoundingClientRect().bottom; }""")
    assert got >= 0, got


def test_send_looks_ready_only_with_something_to_send(page, app):  # noqa: F811
    cid = _make_chat(app)
    _open(page, cid)
    page.wait_for_function("() => S.cur && !S.cur.busy", timeout=30000)
    look = "() => getComputedStyle($('#sendBtn')).backgroundColor"
    empty = page.evaluate(look)
    page.fill("#input", "hello")
    page.wait_for_function("c => getComputedStyle($('#sendBtn')).backgroundColor === c", arg=page.evaluate("() => { const d = document.createElement('i'); d.style.color = 'var(--pool)'; document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; }"), timeout=3000)
    page.fill("#input", "")
    page.wait_for_function("c => getComputedStyle($('#sendBtn')).backgroundColor === c", arg=empty, timeout=3000)
