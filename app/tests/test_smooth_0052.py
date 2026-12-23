"""How smooth the page feels on a long chat (0.0.52), measured in a real Chromium: what is read stays put on a fast way
up, and a long history is drawn in slices, with room for clicks and keys between them. testkit/smooth_audit.js measures
the same on every common action; this file keeps the two that were found by it."""
from __future__ import annotations

import json
import subprocess
import sys
import time

from test_ws09_ui import REPO, _open, app, page  # noqa: F401 - app and page are fixtures

SID = "20261202-153914-0128"


def _long_chat(home, turns, sid):
    d = home / "runs" / "sessions" / sid
    d.mkdir(parents=True, exist_ok=True)
    ev, t, n = [], time.time() - 9000, 0
    for k in range(turns):
        ev.append({"type": "user", "text": f"Step {k}: go on and say what changed.", "images": [], "plan": False, "t": t})
        for j in range(15):
            n += 1
            ev.append({"type": "assistant", "text": f"Checking item {n}.", "streamed": True, "has_tools": True, "t": t})
            ev.append({"type": "tool_start", "id": f"c{n}", "name": "bash", "summary": f"ls src/{n}", "mcp": False, "diff": "", "t": t})
            ev.append({"type": "tool_end", "id": f"c{n}", "name": "bash", "ok": True, "denied": False, "output": "file.txt\n" * 6, "t": t})
        ev.append({"type": "assistant", "text": (f"## Summary\n\nDone with step {k}.\n\n- one\n- two\n\n```\nnpm run build\n```\n") * 3,
                   "streamed": True, "has_tools": False, "t": t})
        ev.append({"type": "turn_end", "turn": {"in": 10, "cached": 0, "out": 8, "calls": 4}, "session": {"in": 10, "cached": 0, "out": 8, "calls": 4},
                   "context": None, "t": t})
        t += 100
    work = home / "work"
    work.mkdir(exist_ok=True)
    (d / "session.json").write_text(json.dumps({"id": sid, "workdir": str(work), "title": "Long one", "created": ev[0]["t"], "updated": t,
                                                "harness": "meshpool-code", "kind": "code", "usage": {"in": 1, "cached": 0, "out": 1, "calls": 1},
                                                "events": ev, "messages": []}))
    (d / "transcript.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev))
    (d / "transcript.state.json").write_text(json.dumps({"running": False}))
    (d / "meta.json").write_text(json.dumps({"kind": "code", "mode": "auto", "model": "", "plan": False, "unread": False, "scratch": False}))
    return sid, turns, n


# Up by dy at once, as a fast wheel or a flick does: every item that was drawn must have moved by exactly dy.
STEP = """async dy => { const c = $('#conv'), r = c.getBoundingClientRect(), raf = () => new Promise(f => requestAnimationFrame(() => f()));
  const was = $$('#col .msg-ai, #col .msg-user, #col details.work').map(e => [e, e.getBoundingClientRect()]).filter(([, b]) => b.height && b.top >= r.top && b.bottom <= r.bottom);
  const s0 = c.scrollTop; c.scrollTop = s0 - dy; for (let i = 0; i < 5; i++) await raf();
  return {top: c.scrollTop, high: c.scrollHeight, off: was.filter(([e]) => e.isConnected).map(([e, b]) => Math.round(e.getBoundingClientRect().bottom - b.bottom - dy)).filter(d => Math.abs(d) > 3)}; }"""


def test_what_is_read_stays_put_on_a_fast_way_up(page, app):  # noqa: F811
    subprocess.run([sys.executable, str(REPO / "testkit" / "synth_long_session.py"), str(app["mh"])], check=True, stdout=subprocess.DEVNULL)
    sid = SID
    page.set_viewport_size({"width": 1440, "height": 900})
    _open(page, sid)
    page.wait_for_timeout(1500)
    page.evaluate("() => { S.pinned = false; }")
    steps = [page.evaluate(STEP, 400) for _ in range(110)]
    assert steps[0]["top"] - steps[-1]["top"] > 30000
    assert [x["off"] for x in steps if x["off"]] == []
    assert len({x["high"] for x in steps}) == 1                             # no message was a guess: nothing to correct


def test_a_long_history_is_drawn_in_slices_and_whole(page, app):  # noqa: F811
    sid, turns, steps = _long_chat(app["mh"], turns=40, sid="20261202-153914-0129")
    _open(page, sid)
    page.wait_for_timeout(1000)
    page.evaluate("() => { newThread(); CACHE.clear(); }")
    page.wait_for_timeout(500)
    got = page.evaluate("""async id => {
        let between = 0;
        const tick = new MessageChannel(); let on = true; tick.port1.onmessage = () => { if (S.cur?.id === id && S.cur.stage && S.cur.log.length) between++; if (on) setTimeout(() => tick.port2.postMessage(0), 0); }; tick.port2.postMessage(0);
        openThread(id); poll(); poll();                                    // asked again while it is drawn: nothing twice
        for (let i = 0; i < 200 && (S.cur.stage || S.cur.slicing); i++) await new Promise(r => setTimeout(r, 50));
        on = false; unparkAll();
        return {between, users: $$('#col .msg-user').length, tools: $$('#col .tool').length, feet: $$('#col .turnfoot').length, busy: $$('#col .work:not([data-done])').length, title: S.cur.view.title}; }""", sid)
    assert got["between"] > 2, got                                          # the page had its turn while the chat was drawn
    assert (got["users"], got["tools"], got["feet"], got["busy"]) == (turns, steps, turns, 0), got
    assert got["title"] == "Long one"


def test_a_long_chat_has_no_work_left_for_the_moment_it_appears(page, app):  # noqa: F811
    """The last slice was drawn after the history had been folded, so a second part of it was folded and measured in one
    go as the chat appeared: over half a second on a slow computer. And every message searched the chat for old "trying
    again" notes."""
    sid, turns, steps = _long_chat(app["mh"], turns=50, sid="20261202-153914-0133")
    _open(page, sid)
    page.wait_for_timeout(1000)
    got = page.evaluate("""async id => {
        newThread(); CACHE.clear(); await new Promise(r => setTimeout(r, 300));
        let blocks = -1, looks = 0; const fold = foldHistory, all = Element.prototype.querySelectorAll;
        foldHistory = col => { const n = fold(col); if (blocks < 0) blocks = n; return n; };
        Element.prototype.querySelectorAll = function (q) { if (q === '.note.retry') looks++; return all.call(this, q); };
        try { openThread(id); for (let i = 0; i < 200 && (S.cur.stage || S.cur.slicing); i++) await new Promise(r => setTimeout(r, 50)); }
        finally { foldHistory = fold; Element.prototype.querySelectorAll = all; }
        unparkAll(); return {blocks, looks, users: $$('#col .msg-user').length, tools: $$('#col .tool').length}; }""", sid)
    assert got == {"blocks": 0, "looks": 0, "users": turns, "tools": steps}, got


def test_leaving_a_chat_while_it_is_drawn_leaves_nothing_behind(page, app):  # noqa: F811
    sid, turns, _ = _long_chat(app["mh"], turns=40, sid="20261202-153914-0130")
    _open(page, sid)
    page.wait_for_timeout(1000)
    got = page.evaluate("""async id => {
        newThread(); CACHE.clear(); await new Promise(r => setTimeout(r, 300)); openThread(id);
        for (let i = 0; i < 2000 && !(S.cur.log.length > 100 && S.cur.stage); i++) await new Promise(r => setTimeout(r, 0));
        const mid = !!S.cur.stage; newThread(); await new Promise(r => setTimeout(r, 1500));
        const left = $$('#col .msg-user').length; openThread(id);
        for (let i = 0; i < 200 && (S.cur.stage || S.cur.slicing); i++) await new Promise(r => setTimeout(r, 50));
        unparkAll(); return {mid, left, users: $$('#col .msg-user').length}; }""", sid)
    assert got == {"mid": True, "left": 0, "users": turns}, got


def _reading(page):  # noqa: F811
    return page.evaluate("""() => { const c = $('#conv'), r = c.getBoundingClientRect();
        for (let y = r.top + 20; y < r.bottom; y += 6) { const e = document.elementFromPoint(r.left + r.width / 2, y)?.closest('.msg-ai,.msg-user'); if (e) return [e.textContent.trim().slice(0, 50), Math.round(e.getBoundingClientRect().top)]; } }""")


def test_a_long_chat_is_as_it_was_after_another_chat(page, app):  # noqa: F811
    """Coming back draws it from what the page kept, in slices too: whole, once, and at the line that was being read."""
    sid, turns, steps = _long_chat(app["mh"], turns=40, sid="20261202-153914-0131")
    _open(page, sid)
    page.wait_for_timeout(1500)
    page.evaluate("() => { const c = $('#conv'); S.pinned = false; c.scrollTop = c.scrollHeight * 0.4; }")
    page.wait_for_timeout(1200)
    was = _reading(page)
    page.evaluate("() => newThread()")
    page.wait_for_timeout(600)
    page.evaluate("id => openThread(id)", sid)
    page.wait_for_function("() => S.cur && !S.cur.stage && !S.cur.slicing && S.cur.cached", timeout=20000)
    page.wait_for_timeout(1500)
    now = _reading(page)
    assert now[0] == was[0] and abs(now[1] - was[1]) <= 3, (was, now)
    got = page.evaluate("() => { unparkAll(); return [$$('#col .msg-user').length, $$('#col .tool').length, $$('#col .turnfoot').length]; }")
    assert got == [turns, steps, turns]


def test_the_window_can_be_resized_in_the_middle_of_a_long_chat(page, app):  # noqa: F811
    """Another width gives every message another height: the line being read stays, and the way up is exact again."""
    subprocess.run([sys.executable, str(REPO / "testkit" / "synth_long_session.py"), str(app["mh"])], check=True, stdout=subprocess.DEVNULL)
    page.set_viewport_size({"width": 1440, "height": 900})
    _open(page, SID)
    page.wait_for_timeout(1500)
    page.evaluate("() => { const c = $('#conv'); S.pinned = false; c.scrollTop = c.scrollHeight * 0.6; }")
    page.wait_for_timeout(1000)
    page.set_viewport_size({"width": 860, "height": 900})
    page.wait_for_timeout(4000)
    steps = [page.evaluate(STEP, 400) for _ in range(60)]
    assert [x["off"] for x in steps if x["off"]] == []
    high = [x["high"] for x in steps]
    assert max(high) - min(high) <= 2, high                                 # to the pixel a half is rounded to


def test_a_page_and_a_chat_are_never_on_screen_together(page, app):  # noqa: F811
    """The chat's header and message box came first, around the page that was being left."""
    sid, _, _ = _long_chat(app["mh"], turns=40, sid="20261202-153914-0132")
    _open(page, sid)
    page.wait_for_timeout(1000)
    for where in ("projects", "artifacts"):
        page.evaluate("() => { S.cur.log.length = 0; CACHE.clear(); }")            # drawn from the server's answer again
        page.evaluate("n => goPage(n)", where)
        page.wait_for_timeout(700)
        got = page.evaluate("""async id => {
            const seen = new Set(), look = () => { const old = !!$('#col .phead, #col h1, #col .pgh, #col .empty'), chat = !!$('#col .msg-user'), box = getComputedStyle($('.composer-wrap')), bar = box.display !== 'none' && box.opacity !== '0';
              seen.add(`${chat ? 'chat' : 'page'}${bar ? '+box' : ''}`); };
            openThread(id); for (let i = 0; i < 400 && !(S.cur.view && !S.cur.stage && !S.cur.slicing); i++) { await new Promise(r => requestAnimationFrame(r)); look(); }
            await new Promise(r => setTimeout(r, 300)); look(); return [...seen]; }""", sid)
        assert got[-1] == "chat+box" and "page+box" not in got, (where, got)


def test_a_reply_drawn_again_does_not_let_go_of_the_end(page, app):  # noqa: F811
    """The end of a turn takes the working lines away and puts the reply and its file cards in: shorter, then taller, in
    one go. The page was moved up by the shorter moment, read it as the reader leaving, and stopped following
    (three chats at work in the app's window on a Mac, Dec 2026). Nobody had scrolled."""
    sid, _, _ = _long_chat(app["mh"], turns=6, sid="20261202-153914-0131")
    page.set_viewport_size({"width": 1380, "height": 645})
    _open(page, sid)
    page.wait_for_timeout(1500)
    got = page.evaluate("""async () => {
        const c = $('#conv'), col = $('#col'), gap = () => c.scrollHeight - c.scrollTop - c.clientHeight, z = ms => new Promise(r => setTimeout(r, ms)), out = {before: gap()};
        S.userScrollAt = 0;
        const last = col.lastElementChild, box = h => Object.assign(document.createElement('div'), {style: `height:${h}px`});
        const was = box(300); col.append(was); await z(300); out.following = gap();
        was.remove(); c.scrollTop; col.append(box(500)); await z(500);
        out.after = gap(); out.pinned = S.pinned; out.jump = !document.querySelector('.jumpdown').hidden;
        // drawn again to the very same length (an Intel Mac): the lengths say nothing then
        const same = col.lastElementChild, len = c.scrollHeight;
        same.remove(); c.scrollTop; col.append(box(500)); out.same_len = c.scrollHeight === len; await z(500);
        out.same = gap(); out.same_pinned = S.pinned;
        // a card of the chat brought into view by a click on it stays in view
        bringUp(col.querySelector('.msg-user')); await z(400); out.card = gap(); $('.jumpdown').click(); await z(400);
        // the page itself bringing an earlier line into view still lets go
        S.userScrollAt = 0; c.scrollTop -= 700; await z(400); out.moved = gap(); out.let_go = !S.pinned;
        return out; }""")
    assert got["before"] < 8 and got["following"] < 8, got
    assert got["after"] < 8 and got["pinned"] and not got["jump"], got
    assert got["same_len"] and got["same"] < 8 and got["same_pinned"], got
    assert got["card"] > 600, got
    assert got["moved"] > 600 and got["let_go"], got
