"""Gate 13 for the check of a reply against the files: the draft folds away, the corrected answer is written, a line is added under it. Somebody
who reads further up sees none of it move, somebody at the end keeps following, and another page that is open stays where it is."""
from __future__ import annotations

import socket

import pytest

from f1_support import App, new_page, sync_api

LONG = "\n\n".join(f"Point {i}. The kiln costs 3.18 million and the crew 246,000 a year, whatever the orders are." for i in range(14))
WRONG, RIGHT = "The gain is 284,000.\n\n" + LONG, "The gain is 274,000.\n\n" + LONG + "\n\nThe roof is not in it."


def _reply(text, **kw):
    return dict({"type": "assistant", "text": text, "streamed": False, "has_tools": False}, **kw)


SENT_BACK = [{"type": "reply_superseded", "kind": "again"}, _reply(RIGHT), {"type": "turn_end", "turn": {}}]
REWORDED = [{"type": "reply_trim", "text": WRONG + "\n\nPlan.xlsx says 274,000, not 284,000.\n\nOne figure could not be traced to your files."}, {"type": "turn_end", "turn": {}}]
ADDED = [_reply("Checked: the figures match the workbook.", append=True), {"type": "turn_end", "turn": {}}]
WAYS = {"sent back": SENT_BACK, "reworded": REWORDED, "line added": ADDED}

# Give the page the events one by one; at every frame, how far the line that is being read is from where it was, and how far the end is.
RUN = """async evs => {
  const c = $('#conv'), raf = () => new Promise(f => requestAnimationFrame(() => f())), end = () => c.scrollHeight - c.scrollTop - c.clientHeight;
  const r = c.getBoundingClientRect(); let e = null;
  for (let y = r.top + 40; y < r.bottom && !e; y += 6) e = document.elementFromPoint(r.left + r.width / 2, y)?.closest('#col p, #col pre, #col li, #col .msg-user');
  const at = e ? e.getBoundingClientRect().top : 0, text = e ? e.textContent.trim().slice(0, 50) : ''; let moved = 0, tail = 0;
  const look = () => { if (e && e.isConnected) moved = Math.max(moved, Math.abs(e.getBoundingClientRect().top - at)); };
  for (const ev of evs) { S.cur.q.push(Object.assign({i: S.cur.log.length}, ev)); drainQ(S.cur, true); for (let i = 0; i < 20; i++) { await raf(); look(); } tail = Math.max(tail, end()); }
  await new Promise(f => setTimeout(f, 500)); look();
  return {text, there: !!e && e.isConnected, moved, end: end(), tail, pinned: S.pinned, said: $('#col').textContent}; }"""


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("corrected"), _port(), _port())
    with sync_api.sync_playwright() as pw:
        b, pg = new_page(pw, app, 1280, 700)
        for i in range(6):
            pg.fill("#input", f"show python code {i}")
            pg.keyboard.press("Enter")
            pg.wait_for_function("n => S.cur && S.cur.view && S.cur.view.state === 'idle' && document.querySelectorAll('#col .msg-ai').length > n", arg=i, timeout=90000)
            pg.wait_for_timeout(300)
        pg.cid = pg.evaluate("() => S.cur.id")
        yield pg
        b.close()
    app.stop()


def _draft(page):
    """The chat drawn afresh, at its end, with the wrong draft as its last reply."""
    page.evaluate("() => newThread()")
    page.evaluate("id => openThread(id)", page.cid)
    page.wait_for_function("() => S.view === 'chat' && S.cur && !S.cur.stage && !S.settling && document.querySelector('#col .msg-ai')", timeout=30000)
    page.wait_for_timeout(800)
    page.evaluate("evs => { evs.forEach(e => S.cur.q.push(Object.assign({i: S.cur.log.length}, e))); drainQ(S.cur, true); }", [{"type": "user", "text": "What is the gain?"}, _reply(WRONG)])
    page.mouse.move(640, 300)
    page.mouse.wheel(0, 100000)                                 # the chat opens where it was left
    page.wait_for_timeout(700)


def _up(page, by):
    page.mouse.wheel(0, -by)
    page.wait_for_timeout(900)
    assert not page.evaluate("() => S.pinned")


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("by", [250, 1500], ids=["in the reply", "far up"])
def test_the_line_being_read_does_not_move(page, way, by):
    _draft(page)
    _up(page, by)
    got = page.evaluate(RUN, WAYS[way])
    said = got.pop("said")
    assert "274,000" in said or way == "line added"
    if by > 1000 or way == "line added":
        assert got["there"], got
    assert got["text"] and got["moved"] <= 1 and not got["pinned"], got
    assert page.errors == []


@pytest.mark.parametrize("way", WAYS)
def test_a_reader_at_the_end_keeps_following(page, way):
    _draft(page)
    assert page.evaluate("() => S.pinned")
    got = page.evaluate(RUN, WAYS[way])
    assert got["pinned"] and got["end"] < 8 and got["tail"] < 8, {k: v for k, v in got.items() if k != "said"}


def test_another_page_that_is_open_does_not_move(page):
    """A chat works on, and its reply is corrected, while Plugins is open."""
    _draft(page)
    page.fill("#input", "show python code behind a page")
    page.keyboard.press("Enter")
    got = page.evaluate("""async evs => {
      const cur = S.cur, c = $('#conv'), wait = ms => new Promise(f => setTimeout(f, ms));
      goPage('plugins'); await wait(900);
      const e = document.createElement('div'); e.innerHTML = '<p style="height:40px;margin:0">x</p>'.repeat(60); $('#col').append(e);
      c.scrollTop = 500; await wait(300); const was = c.scrollTop; let moved = 0;
      const look = async n => { for (let i = 0; i < n; i++) { await wait(50); moved = Math.max(moved, Math.abs(c.scrollTop - was)); } };
      for (const ev of evs) { cur.q.push(Object.assign({i: cur.log.length}, ev)); await look(5); }
      await look(100);
      return {view: S.view, was, moved, left: e.isConnected}; }""", SENT_BACK)
    assert got["view"] != "chat" and got["left"] and got["was"] == 500, got
    assert got["moved"] <= 1, got


def test_a_jump_put_in_on_purpose_is_found(page):
    """The page set to its end after a redraw, and the end let go of: what the three tests above look for."""
    try:
        _draft(page)
        _up(page, 1500)
        page.evaluate("() => { window._real = drainQ; window.drainQ = (c, a) => { _real(c, a); const b = $('#conv'); b.scrollTop = b.scrollHeight; }; }")
        assert page.evaluate(RUN, REWORDED)["moved"] > 100
        page.evaluate("() => { window.drainQ = _real; }")
        _draft(page)
        page.evaluate("() => { window.drainQ = (c, a) => { _real(c, a); S.pinned = false; $('#conv').scrollTop -= 300; }; }")
        assert page.evaluate(RUN, REWORDED)["tail"] > 100
    finally:
        page.evaluate("() => { if (window._real) window.drainQ = _real; }")
