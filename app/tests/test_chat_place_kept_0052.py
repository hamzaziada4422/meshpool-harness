"""Your place in a chat is kept while the app is open. Reading the middle of a long chat, opening another page or chat
and coming back used to land at the latest message, and the place was gone. A chat left at the end, or never scrolled,
still opens at the latest message and still follows new replies. The long chat has 2784 events (testkit/synth_long_session.py),
whose older messages are folded into blocks, laid out as guesses and parked far from the screen, so the place is held by
the message being read and not by a number of pixels. A real app on the mock model; skipped where no Chromium starts."""
from __future__ import annotations

import socket
import subprocess
import sys

import pytest

from f1_support import REPO, App, new_page, sync_api

LONG = "20261202-153914-0128"
# the message at the top of the view and how far it is from the top edge: what the reader sees
SEEN = """() => { const c = document.getElementById('conv'), top = c.getBoundingClientRect().top;
  const e = [...document.querySelectorAll('#col .msg-ai, #col .msg-user')].find(n => { const b = n.getBoundingClientRect(); return b.height > 0 && b.bottom > top + 1; });
  return {text: e ? e.textContent.trim().slice(0, 60) : '', at: e ? Math.round(e.getBoundingClientRect().top - top) : 0,
          gap: Math.round(c.scrollHeight - c.scrollTop - c.clientHeight), pinned: S.pinned, pill: !document.querySelector('.jumpdown').hidden}; }"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("place52")
    subprocess.run([sys.executable, str(REPO / "testkit" / "synth_long_session.py"), str(tmp / "mh")], check=True, stdout=subprocess.DEVNULL)
    app = App(tmp, _free_port(), _free_port())
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 800)
        for i in range(5):
            _say(pg, ("show python code " if i % 2 else "think out loud ") + str(i))
        pg.short = pg.evaluate("() => S.cur.id")
        yield pg
        b.close()
    app.stop()


def _say(page, text):
    page.fill("#input", text)
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    page.wait_for_function("() => S.cur && S.cur.view && S.cur.view.state === 'idle' && !S.cur.q.length", timeout=90000)
    page.wait_for_timeout(300)


def _open(page, cid):
    page.evaluate("id => openThread(id)", cid)
    _settled(page, cid)


def _settled(page, cid):
    page.wait_for_function("id => S.view === 'chat' && S.cur && S.cur.id === id && !S.cur.stage && !S.settling && document.querySelector('#col .msg-user')", arg=cid, timeout=60000)
    page.wait_for_timeout(700)


def _scroll(page, part):
    """To a part of the way down, as a reader does: with the wheel first, then the rest."""
    page.mouse.move(800, 400)
    page.mouse.wheel(0, -300)
    page.wait_for_timeout(200)
    page.evaluate("p => { const c = document.getElementById('conv'); c.scrollTop = c.scrollHeight * p; }", part)
    page.wait_for_timeout(900)
    got = page.evaluate(SEEN)
    assert got["gap"] > 300 and not got["pinned"] and got["text"], got
    return got


def _same(a, b):
    assert b["text"] == a["text"] and abs(b["at"] - a["at"]) <= 3 and not b["pinned"], (a, b)


def _at_end(page):
    got = page.evaluate(SEEN)
    assert got["gap"] < 8 and got["pinned"], got


def test_a_chat_first_opens_at_the_latest_message(page):
    _open(page, LONG)
    _at_end(page)


@pytest.mark.parametrize("part", [0.5, 0.15, 0.9])
def test_back_from_a_page_returns_to_the_same_line(page, part):
    _open(page, LONG)
    was = _scroll(page, part)
    page.evaluate("() => goPage('projects')")
    page.wait_for_timeout(500)
    page.evaluate("() => history.back()")
    _settled(page, LONG)
    now = page.evaluate(SEEN)
    _same(was, now)
    assert now["pill"]                                   # and the way to the latest message is on screen
    page.wait_for_timeout(1500)                          # late layout and the first polls do not move it either
    _same(was, page.evaluate(SEEN))
    page.click(".jumpdown")
    page.wait_for_timeout(300)
    _at_end(page)


def test_the_page_can_be_left_in_the_same_moment_as_the_scroll(page):
    """The scroll event comes a frame later; leaving at once must not count the reader as still at the end."""
    _open(page, LONG)
    page.evaluate("() => { const c = document.getElementById('conv'); c.scrollTop = c.scrollHeight / 2; goPage('projects'); }")
    page.evaluate("id => openThread(id)", LONG)
    _settled(page, LONG)
    got = page.evaluate(SEEN)
    assert got["gap"] > 2000 and not got["pinned"], got


def test_each_chat_keeps_its_own_place(page):
    _open(page, LONG)
    long_at = _scroll(page, 0.4)
    _open(page, page.short)
    _at_end(page)                                        # never scrolled: the latest message
    short_at = _scroll(page, 0.3)
    _open(page, LONG)
    _same(long_at, page.evaluate(SEEN))
    _open(page, page.short)
    _same(short_at, page.evaluate(SEEN))
    page.evaluate("() => newThread()")
    page.evaluate("() => CACHE.clear()")                 # also when the chat has to be fetched again
    _open(page, LONG)
    _same(long_at, page.evaluate(SEEN))


def test_a_chat_left_at_the_end_opens_at_the_end(page):
    _open(page, page.short)
    _scroll(page, 0.3)
    page.click(".jumpdown")
    page.wait_for_timeout(300)
    page.evaluate("() => goPage('artifacts')")
    _open(page, page.short)
    _at_end(page)
    _say(page, "show python code at the end")            # and a new reply is followed
    _at_end(page)


def test_a_reply_that_comes_while_away_does_not_lose_the_place(page):
    _open(page, page.short)
    page.fill("#input", "think out loud while I am away")
    page.keyboard.press("Enter")
    page.wait_for_function("() => S.cur.view.state === 'working'", timeout=30000)
    was = _scroll(page, 0.3)
    page.evaluate("() => goPage('projects')")
    page.wait_for_function("id => api('/api/agent/' + id + '?since=0').then(v => v.state === 'idle')", arg=page.short, timeout=90000)
    before = page.evaluate("id => CACHE.get(id).total", page.short)
    _open(page, page.short)
    assert page.evaluate("() => S.cur.total") >= before
    page.wait_for_timeout(1500)
    _same(was, page.evaluate(SEEN))
    page.click(".jumpdown")
    page.wait_for_timeout(300)
    assert "while I am away" in page.evaluate("() => [...document.querySelectorAll('#col .msg-user')].pop().textContent")
    _at_end(page)
    assert page.errors == [], page.errors


def test_the_place_shows_in_the_first_frame(page):
    """No flash of the latest message, and no slide afterwards."""
    _open(page, LONG)
    was = _scroll(page, 0.5)
    page.evaluate("() => goPage('projects')")
    page.wait_for_timeout(300)
    got = page.evaluate("""async ([id, seen]) => { const at = eval(seen), out = []; openThread(id);
        for (let i = 0; i < 40; i++) { await new Promise(f => requestAnimationFrame(f)); if (S.cur.stage) continue; await new Promise(f => { const m = new MessageChannel(); m.port1.onmessage = f; m.port2.postMessage(0); }); out.push(at()); }
        return out; }""", [LONG, SEEN])
    bad = [g for g in got if g["text"] != was["text"] or abs(g["at"] - was["at"]) > 3]
    assert got and not bad, (was, bad[:3], len(bad), len(got))
