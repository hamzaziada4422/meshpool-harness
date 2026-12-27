"""Steady history (0.0.43). Messages above the screen are laid out as 96 px guesses until they come near, and then take
their real height; on the way up a freshly opened chat the content jumped 35-120 px at nearly every message, in
Chromium as in the macOS window (WKWebView never anchors the scroll). The page now moves the scroll by each change
above the screen (steadyHistory in app.js), with the browser's own anchoring off so the two never both correct it.
A real app on the mock model, driven by Playwright; skipped where no Chromium starts."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api

TURNS = 14

# One step up: the first message wholly on screen should move down by exactly the step.
STEP = """async (dy) => {
  const c = document.getElementById('conv'), r = c.getBoundingClientRect();
  const raf = () => new Promise(f => requestAnimationFrame(() => f()));
  const items = [...document.querySelectorAll('#col .msg-ai, #col .msg-user')].filter(e => {
    const b = e.getBoundingClientRect(); return b.height > 0 && b.top > r.top + 40 && b.bottom < r.bottom; });
  if (!items.length) { c.scrollTop -= dy; for (let i = 0; i < 4; i++) await raf(); return null; }
  const e = items[0], t0 = e.getBoundingClientRect().top, s0 = c.scrollTop;
  c.scrollTop = s0 - dy; for (let i = 0; i < 4; i++) await raf();
  return {move: e.getBoundingClientRect().top - t0, want: s0 - Math.max(0, s0 - dy), top: c.scrollTop};
}"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("steady43"), _free_port(), _free_port())
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 800)
        for i in range(TURNS):
            pg.fill("#input", ("show python code " if i % 2 else "think out loud ") + str(i))
            pg.keyboard.press("Enter")
            pg.wait_for_timeout(300)
            pg.wait_for_function("() => S.cur && S.cur.view && S.cur.view.state === 'idle'", timeout=90000)
        pg.cid = pg.evaluate("() => S.cur.id")
        yield pg
        b.close()
    app.stop()


def _reopen(pg):
    pg.reload()
    pg.wait_for_selector("#newThread", timeout=30000)
    pg.wait_for_timeout(800)
    pg.evaluate("(id) => openThread(id)", pg.cid)
    pg.wait_for_timeout(1500)


def test_browser_anchoring_is_off(page):
    assert page.evaluate("() => getComputedStyle(document.getElementById('conv')).overflowAnchor") == "none"


def test_scrolling_up_a_fresh_chat_does_not_jump(page):
    _reopen(page)
    grew = page.evaluate("() => document.getElementById('conv').scrollHeight")
    steps = []
    for _ in range(200):
        r = page.evaluate(STEP, 120)
        if r is not None:
            steps.append(r)
            if r["top"] <= 0:
                break
    assert len(steps) >= 8
    bad = [s for s in steps if abs(s["move"] - s["want"]) > 2]
    assert not bad, bad
    # 0.0.52: no message is a 96 px guess any more, so the length of the chat does not change on the way
    assert page.evaluate("() => document.getElementById('conv').scrollHeight") == grew
    assert not page.errors


def test_a_window_loaded_again_comes_back_to_the_line_and_a_reader_at_the_end_follows_a_reply(page):
    # the test above left the reader far up: the same window loaded again is there still, not at the end
    page.evaluate("() => { document.getElementById('conv').scrollTop = 300; }")
    page.wait_for_timeout(300)
    _reopen(page)
    assert not page.evaluate("() => S.pinned") and abs(page.evaluate("() => document.getElementById('conv').scrollTop") - 300) < 3
    page.evaluate("() => { const c = document.getElementById('conv'); c.scrollTop = c.scrollHeight; }")
    page.wait_for_timeout(300)
    _reopen(page)
    assert page.evaluate("() => S.pinned")
    page.fill("#input", "show python code again")
    page.keyboard.press("Enter")
    page.wait_for_function("() => S.cur && S.cur.view && S.cur.view.state === 'idle'", timeout=90000)
    page.wait_for_timeout(400)
    gap = page.evaluate("() => { const c = document.getElementById('conv'); return c.scrollHeight - c.scrollTop - c.clientHeight }")
    assert gap < 8
