"""Found in use 10.2-h9, 1 January 2027: a start of the terminal that ends without a word leaves no empty "New chat" in the lists. Scripted
model, temp folders, no network."""
import os
import signal
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ws23_cli_session import home, proj, script  # noqa: E402,F401 - fixtures

from meshpool_harness import chats  # noqa: E402
from meshpool_harness.agent import tui as T  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402


def start(monkeypatch, capfd, proj, *lines, **kw):  # noqa: F811
    """The terminal with these lines typed, then closed (Ctrl+D). A callable is run where a line would be typed. -> what it printed."""
    it = iter(lines)

    def read(self):
        for x in it:
            if callable(x):
                x()
                continue
            return x
        return None
    monkeypatch.setattr(T.Terminal, "read_input", read)
    monkeypatch.setattr(T.Terminal, "raw_ok", lambda self: True)
    T.main(str(proj), no_mcp=True, **kw)
    A.LIVE.clear()
    for t in threading.enumerate():                                            # a late save of this run, not of the next one
        if isinstance(t, threading.Timer) or t.name == "meshpool-after-turn":
            t.join(4)
    return capfd.readouterr().out


def ids():
    return sorted(p.name for p in chats.SESSIONS.glob("*") if p.is_dir()) if chats.SESSIONS.is_dir() else []


def only():
    return next(iter(A.LIVE))


@pytest.mark.parametrize("lines", [(), ("/exit",), ("/help", "/tips", "/exit"), ("/clear", "/exit"), ("/new", "/clear", "/exit")])
def test_a_start_without_a_word_leaves_nothing(monkeypatch, capfd, proj, lines):  # noqa: F811
    script(monkeypatch)
    out = start(monkeypatch, capfd, proj, *lines)
    assert ids() == [] and "Session saved" not in out
    assert chats.listing() == []


def test_a_run_that_cannot_begin_leaves_nothing(monkeypatch, capfd, proj):  # noqa: F811
    script(monkeypatch)
    with pytest.raises(Exception):
        start(monkeypatch, capfd, proj, attach=[str(proj / "missing.docx")])
    monkeypatch.setenv("MH_START_AGENT", "nobody")
    assert T.main(str(proj), no_mcp=True) == 1
    assert ids() == []


USED = {"a message": ("hello",), "a command of the computer": ("!echo hi",), "a name": ("/rename Bakery orders",), "a style": ("/style concise",),
        "plan": ("/plan on",), "another folder": ("/add-dir ..",), "how much it may do": ("/auto ask",), "an attachment": ("/attach {proj}/list.txt",)}


@pytest.mark.parametrize("what", USED)
def test_a_chat_someone_used_stays(monkeypatch, capfd, proj, what):  # noqa: F811
    script(monkeypatch, "hi there", "again")
    (proj / "list.txt").write_text("flour 12\n")
    out = start(monkeypatch, capfd, proj, *[x.replace("{proj}", str(proj)) for x in USED[what]], "/exit", auto=what == "how much it may do")
    assert len(ids()) == 1, out
    assert "Session saved" in out


def test_changed_in_the_app_or_failed_stays(monkeypatch, capfd, proj):  # noqa: F811
    script(monkeypatch)                                                        # the model has nothing to say: the first message fails
    start(monkeypatch, capfd, proj, "hello", "/exit")
    assert len(ids()) == 1
    start(monkeypatch, capfd, proj, lambda: chats.write_meta(only(), project_id="p1"), "/exit")
    assert len(ids()) == 2                                                     # moved into a project on the page meanwhile

    def stopped(self, text, images=None):
        raise KeyboardInterrupt
    monkeypatch.setattr(chats.Session, "send", stopped)
    start(monkeypatch, capfd, proj, "hello", "/exit")
    assert len(ids()) == 3


def test_only_the_chat_of_this_start_goes(monkeypatch, capfd, proj):  # noqa: F811
    script(monkeypatch, "hi there", "again")
    old = chats.create({"workdir": str(proj), "no_mcp": True, "terminal": True})["id"]      # an empty one from before
    A.LIVE.pop(old).close()
    start(monkeypatch, capfd, proj, "/exit")
    out = start(monkeypatch, capfd, proj, "/exit", session=old)                # reopened with --resume, still empty
    assert ids() == [old] and "Session saved" in out
    out = start(monkeypatch, capfd, proj, "hello", "/clear", "/exit")
    assert len(ids()) == 2 and "Session saved" in out                          # the talk stays, the new empty one after it goes
    out = start(monkeypatch, capfd, proj, "/exit", resume=True)
    assert len(ids()) == 2 and "Session saved" in out
    monkeypatch.setenv("MH_FORK_SESSION", "1")
    start(monkeypatch, capfd, proj, "/exit", resume=True)
    assert len(ids()) == 3                                                     # a fork was asked for


def test_resume_leaves_no_empty_one_behind(monkeypatch, capfd, proj):  # noqa: F811
    script(monkeypatch, "hi there", "again")
    start(monkeypatch, capfd, proj, "hello", "/exit")
    monkeypatch.setattr(T.Terminal, "choose", lambda self, *a, **k: 0)
    out = start(monkeypatch, capfd, proj, "/resume", "/exit")
    assert len(ids()) == 1 and "Session saved" in out


@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="a closed window is a signal there only")
@pytest.mark.parametrize("line, left", [(None, 0), ("!echo hi", 1)])
def test_a_closed_window(monkeypatch, capfd, proj, line, left):  # noqa: F811
    from meshpool_harness import lo_run
    script(monkeypatch)
    got, killed = {}, []
    monkeypatch.setattr(lo_run, "add_beneath", lambda sig, fn: got.update({sig: fn}))
    monkeypatch.setattr(signal, "signal", lambda *a: None)
    monkeypatch.setattr(os, "kill", lambda *a: killed.append(a))

    def close():
        got[signal.SIGHUP](signal.SIGHUP, None)
        assert killed == [(os.getpid(), signal.SIGHUP)] and len(ids()) == left
    start(monkeypatch, capfd, proj, *([line] if line else []), close)
    assert len(ids()) == left and threading.active_count() < 50
