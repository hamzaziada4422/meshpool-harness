"""0.0.54: "Download all" said "That reply is no longer in this chat" under a reply that was on the screen.

A message added while a reply is being written gets a turn of its own, inside the same message: the server kept one turn
number for each message and forgot the first. A reply without a turn number was looked up by the place of an event in the
chat, and places move when the app closes a chat nobody uses and reads it back from disk: the zip then held the files of
another reply. A file the chat saved outside its folder could be downloaded only until the app was started again."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bundle_chat import _chat, _put, _step, _zip, down, save  # noqa: E402,F401
from test_bundle_ui import OK, STUB, _draw  # noqa: E402
from test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401
from test_ws09_turns import A  # noqa: E402,F401

DECK = {"Lambda deck.md": "deck", "Lambda memo.md": "memo"}


def _add_while_it_works(s, text, files):
    """A message added with Enter just as the reply ends (Session._resume_steers)."""
    s.emit({"type": "user", "text": text, "steer": True})

    def answer():
        _step(s, lambda: _put(s.workdir, files))
        s.agent.emit({"type": "assistant", "text": "Added."})
        s.agent.emit({"type": "turn_end", "turn": {}})
    s.agent.resume_steers = answer
    s._resume_steers()


def _close(A, s):  # noqa: F811
    """What the app does with a chat nobody has used for a while: it goes to disk."""
    s._persist()
    A.LIVE.pop(s.id)


@pytest.mark.parametrize("closed", [False, True])
def test_a_message_added_during_a_reply_does_not_break_the_download_of_that_reply(A, save, closed):  # noqa: F811
    s = _chat(A, [("make a deck and a memo", DECK, "Done."), ("and a list", {"list.csv": "a,b"}, "Done.")][:1])
    _add_while_it_works(s, "and a one page summary", {"summary.md": "short"})
    turns = [e["turns"][0]["n"] for e in s.view(0)["events"] if e["type"] == "checkpoint"]
    assert turns == [1, 2], turns
    if closed:
        _close(A, s)
    st, r = save(chat=s.id, turn=1)
    assert st == 200, r
    assert _zip(r["path"]) == DECK, "the first reply gives what it made"
    st, r = save(chat=s.id, turn=2)
    assert st == 200 and _zip(r["path"]) == {**DECK, "summary.md": "short"}, "the second shows, and gives, all of the message's files"


def test_a_reply_without_a_turn_number_is_found_after_the_chat_was_put_away(A, save):  # noqa: F811
    s = _chat(A, [("write a memo and a letter", DECK, "Done."), ("and two lists", {"a.csv": "1", "b.csv": "2"}, "Done.")])
    with s.lock:                                       # a folder that takes no record: no reply has a number
        kept = [e for e in s.events if e["type"] != "checkpoint"]
        live = []
        for e in kept:                                 # what a working chat holds and the disk does not
            live += [{"type": "usage", "t": 1.0}] * (3 if e["type"] == "user" else 0) + [e]
        s.events = [dict(e, i=i) for i, e in enumerate(live)]
    s.epoch += 1
    files = [e for e in s.view(0)["events"] if e["type"] == "files"]
    assert len(files) == 2 and all(e.get("t") for e in files), files
    want = [DECK, {"a.csv": "1", "b.csv": "2"}]
    for e, w in zip(files, want):
        st, r = save(chat=s.id, at=e["i"], t=e["t"])
        assert st == 200 and _zip(r["path"]) == w, r
    _close(A, s)
    for e, w in zip(files, want):
        st, r = save(chat=s.id, at=e["i"], t=e["t"])
        assert st == 200, r
        assert _zip(r["path"]) == w, "the files of another reply"


def test_a_reply_that_is_really_gone_says_so_and_offers_the_chat(A, save, page):  # noqa: F811
    s = _chat(A, [("write a memo and a letter", DECK, "Done.")])
    st, r = save(chat=s.id, turn=9)
    assert st == 400 and r["gone"] == "reply" and "all files of this chat" in r["error"], r
    _draw(page, "t-dl-gone", ["a.docx", "b.pdf"])
    page.evaluate(STUB, r)
    page.click("#col [data-dlall]")
    page.wait_for_selector("#toasts .tact")
    page.evaluate("window._calls = []")
    page.click("#toasts .tact")
    page.wait_for_function("window._calls.length === 1")
    assert page.evaluate("window._calls[0][1]") == {"chat": "t-dl-gone"}, "the button did not ask for the whole chat"


def _reply(n, i, files, end=True, steer=False):
    """The events of one message and its reply, as the server sends them."""
    rows = [{"path": p, "name": p, "size": 9, "inside": True, "abs": "/x/" + p, "new": True} for p in files]
    evs = [{"type": "user", "text": f"message {n}", **({"steer": True} if steer else {})},
           {"type": "assistant", "text": f"Reply {n}."},
           {"type": "files", "files": rows, "broken": [], "missing": []}]
    evs += [{"type": "turn_end"}] if end else [{"type": "interrupted", "text": "Stopped. Send a message to continue."}]
    evs += [{"type": "checkpoint", "turns": [{"n": n, "changed": [{"path": p, "status": "added", "add": 1, "del": 0} for p in files]}]}]
    evs += [] if end else [{"type": "turn_end", "synthetic": True}]
    return [dict(e, i=i + k, t=1000.0 + i + k) for k, e in enumerate(evs)]


def _asks(page):  # noqa: F811
    return page.evaluate("() => [...document.querySelectorAll('#col [data-dlall]')].map(b => JSON.parse(b.dataset.bd))")


def test_a_stopped_message_leaves_the_button_of_the_reply_before_it_alone(page):  # noqa: F811
    _fake_chat(page, "t-dl-stop", view={"workdir": page.app["work"]})
    page.evaluate("evs => evs.forEach(applyEv)", _reply(1, 0, ["a.docx", "b.pdf"]) + _reply(2, 10, ["half.docx"], end=False))
    page.wait_for_selector("#col [data-dlall]")
    page.evaluate("pvTurnCards(S.cur, S.cur.lastFoot, 1)")             # drawn again, as after a note or a picture
    assert _asks(page) == [{"turn": 1}], "the first reply's button asks for the stopped message's files"
    assert page.errors == [], page.errors


def test_the_page_names_a_reply_without_a_number_by_its_time(page):  # noqa: F811
    _fake_chat(page, "t-dl-time", view={"workdir": page.app["work"]})
    page.evaluate("evs => evs.forEach(applyEv)", [e for e in _reply(1, 0, ["a.docx", "b.pdf"]) if e["type"] != "checkpoint"])
    page.wait_for_selector("#col [data-dlall]")
    assert _asks(page) == [{"at": 2, "t": 1002.0}]
    page.evaluate(STUB, OK)
    page.click("#col [data-dlall]")
    page.wait_for_selector("#toasts :text('Bakery plan.zip')")
    assert page.evaluate("window._calls[0][1]") == {"chat": "t-dl-time", "at": 2, "t": 1002.0}


def _fetch(route, chat, body):
    from meshpool_harness.ui import server as S
    req = urllib.request.Request(route, method="POST", data=json.dumps(body).encode(), headers={
        "X-Meshpool-Token": S.TOKEN, "Content-Type": "application/json", "X-Meshpool-Chat": chat})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


@pytest.fixture
def base(A, down):  # noqa: F811
    import threading
    from http.server import ThreadingHTTPServer

    from meshpool_harness.ui import server as S
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), S.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


@pytest.mark.parametrize("own", [False, True])
@pytest.mark.parametrize("state", ["open", "put away", "app started again"])
def test_one_file_is_saved_from_its_card_whatever_happened_to_the_chat(A, base, down, tmp_path, state, own):  # noqa: F811
    from meshpool_harness.core import deliver as DL
    if own:
        (tmp_path / "Own folder").mkdir()
    s = _chat(A, [("write a memo and a letter", DECK, "Done.")], tmp_path / "Own folder" if own else None)
    other = _chat(A, [("hello", None, "Hi.")])
    desk, secret = tmp_path / "Desktop" / "Lambda model.csv", tmp_path / "Desktop" / "private.csv"
    desk.parent.mkdir()
    desk.write_text("a,b")
    secret.write_text("no")
    row = {"path": str(desk), "abs": str(desk.resolve()), "name": desk.name, "size": 3, "inside": False, "new": True}
    s.emit({"type": "files", "files": [row], "broken": [], "missing": []})
    DL.register([row])
    if state != "open":
        _close(A, s)
    if state == "app started again":
        DL._DELIVERED.clear()
    for body, name in (({"root": s.workdir, "path": "Lambda deck.md"}, "Lambda deck.md"), ({"abs": str(desk)}, desk.name)):
        st, r = _fetch(base + "/api/fs/save_downloads", s.id, body)
        assert st == 200 and Path(r["path"]).name == name, (state, r)
    assert _fetch(base + "/api/fs/save_downloads", s.id, {"abs": str(secret)})[0] == 400, "a file no reply named was handed out"
    if state == "app started again":
        DL._DELIVERED.clear()
        assert _fetch(base + "/api/fs/save_downloads", other.id, {"abs": str(desk)})[0] == 400, "another chat's file"


@pytest.mark.parametrize("closed", [False, True])
def test_every_download_all_on_the_page_gives_what_its_cards_show(A, base, down, closed):  # noqa: F811
    """The person's own path: the real server and page, a message added during the reply, a chat put away behind the open page."""
    from playwright.sync_api import sync_playwright
    from test_wf_ui018 import _launch
    s = _chat(A, [("make a deck and a memo", DECK, "Done.")])
    _add_while_it_works(s, "and a one page summary", {"summary.md": "short"})
    with sync_playwright() as pw:
        br = _launch(pw)
        try:
            pg = br.new_page()
            pg.goto(f"{base}/#/c/{s.id}")
            pg.locator("#input").wait_for()
            pg.evaluate("id => openThread(id)", s.id)
            pg.locator("#col [data-dlall]").nth(1).wait_for()
            if closed:
                _close(A, s)
            for n, want in ((0, DECK), (1, {**DECK, "summary.md": "short"})):
                pg.locator("#col [data-dlall]").nth(n).click()
                pg.locator("#toasts .toast").first.wait_for()
                said = pg.locator("#toasts .toast").last.inner_text()
                assert "Saved" in said, said
                files = sorted(down.glob("*.zip"), key=lambda p: p.stat().st_mtime_ns)
                assert len(files) == n + 1 and _zip(files[-1]) == want, (n, files)
                pg.evaluate("document.querySelectorAll('#toasts .toast').forEach(t => t.remove())")
        finally:
            br.close()


def test_a_file_that_was_moved_or_deleted_is_said_so_once_and_no_second_save_is_tried(A, base, down):  # noqa: F811
    from playwright.sync_api import sync_playwright
    from test_wf_ui018 import _launch
    s = _chat(A, [("write a memo and a letter", DECK, "Done.")])
    (Path(s.workdir) / "Lambda deck.md").unlink()
    st, r = _fetch(base + "/api/fs/save_downloads", s.id, {"root": s.workdir, "path": "Lambda deck.md"})
    assert st == 400 and r["gone"] == "file" and r["error"] == "Lambda deck.md is no longer in its folder. It was moved, renamed or deleted."
    with sync_playwright() as pw:
        br = _launch(pw)
        try:
            pg = br.new_page()
            raw = []
            pg.on("request", lambda q: "/raw" in q.url and "dl=1" in q.url and raw.append(q.url))
            pg.goto(f"{base}/#/c/{s.id}")
            pg.locator("#input").wait_for()
            pg.evaluate("a => pvDownload(...a)", [s.workdir, "Lambda deck.md"])
            pg.locator("#toasts :text('no longer in its folder')").wait_for()
            pg.wait_for_timeout(300)
            assert not raw, "the browser was asked for a file that is not there"
        finally:
            br.close()
