"""The message box never stays big for no reason: it shrinks back after a send, after a chat switch, after text is set
without typing, and refits when the chat column gets narrower or wider (a side panel opening). Chromium, real page."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

from test_ui_bugs018 import _fake_chat, _launch, app, page  # noqa: E402,F401  (fixtures)

LONG = "\n".join(f"Line {i} of a long request about the Falcon deck and its peer set" for i in range(14))


def _h(page):
    return page.evaluate("() => document.querySelector('#input').getBoundingClientRect().height")


def _type_long(page):
    page.evaluate("t => { const i = document.querySelector('#input'); i.value = t; i.dispatchEvent(new Event('input')); }", LONG)
    page.wait_for_timeout(120)


def test_box_grows_with_text_and_caps(page):  # noqa: F811
    _fake_chat(page, "t-comp1")
    small = _h(page)
    _type_long(page)
    big = _h(page)
    assert big > small + 40 and big <= 262, (small, big)


def test_box_shrinks_after_send(page):  # noqa: F811
    _fake_chat(page, "t-comp2")
    small = _h(page)
    _type_long(page)
    page.route("**/api/chat*", lambda route, req: route.fulfill(status=200, content_type="application/json", body="{}"))
    st = page.evaluate("""() => { S.settings = Object.assign(S.settings || {}, {ready: true});
      sendNow(false).catch(() => {});                       // the part before the server answers runs now
      const i = document.querySelector('#input');
      return {val: i.value.length, h: i.getBoundingClientRect().height}; }""")
    assert st["val"] == 0, st
    assert abs(st["h"] - small) <= 2, (small, st)


def test_box_resets_on_chat_switch_and_programmatic_text(page):  # noqa: F811
    _fake_chat(page, "t-comp3")
    small = _h(page)
    _type_long(page)
    page.evaluate("() => { const i = document.querySelector('#input'); i.value = ''; resetInput(i); }")
    page.wait_for_timeout(120)
    assert abs(_h(page) - small) <= 2
    page.evaluate("() => { const i = document.querySelector('#input'); i.value = 'short'; resetInput(i); }")
    page.wait_for_timeout(120)
    assert abs(_h(page) - small) <= 2


def test_box_refits_when_column_width_changes(page):  # noqa: F811
    _fake_chat(page, "t-comp4")
    text = "word " * 120
    page.evaluate("t => { const i = document.querySelector('#input'); i.value = t; i.dispatchEvent(new Event('input')); }", text)
    page.wait_for_timeout(150)
    wide = _h(page)
    page.evaluate("() => { document.querySelector('#input').style.width = '220px'; }")
    page.wait_for_timeout(250)
    narrow = _h(page)
    page.evaluate("() => { document.querySelector('#input').style.width = ''; }")
    page.wait_for_timeout(250)
    back = _h(page)
    assert narrow > wide and abs(back - wide) <= 2, (wide, narrow, back)
