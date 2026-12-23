"""Idle threads release their helper processes (QA major M4: 89 idle helpers after 30 threads)."""
import subprocess
import sys
import time
from types import SimpleNamespace

from meshpool_harness.ui import agent_api as A


class Fake:
    def __init__(self, state="idle", age=0, pending=None, queue=None):
        self.state, self.pendings, self.queue = state, ({1: pending} if pending else {}), queue or []
        self.touched = time.time() - age
        self.closed = False

    def close(self):
        self.closed = True


def test_reap_closes_only_idle_unused_threads(monkeypatch):
    s = {"old": Fake(age=1000), "fresh": Fake(age=10), "busy": Fake("working", age=1000),
         "asking": Fake("waiting", age=1000), "pending": Fake(age=1000, pending={"id": 1}),
         "queued": Fake(age=1000, queue=[("hi", None)])}
    monkeypatch.setattr(A, "LIVE", dict(s))
    closed = A._reap_once(900)
    assert closed == ["old"] and s["old"].closed and "old" not in A.LIVE
    assert all(not s[k].closed for k in ("fresh", "busy", "asking", "pending", "queued"))


def test_a_busy_day_does_not_keep_every_chat_open(monkeypatch):
    """0.0.52: a hundred chats opened in a quarter of an hour were all held, about 0.4 MB each. The longest unused go
    first; one used in the last minutes, one at work and one with a question stay."""
    s = {f"c{i}": Fake(age=310 + i) for i in range(50)}
    s |= {f"new{i}": Fake(age=i) for i in range(50)} | {"busy": Fake("working", age=800), "asking": Fake("waiting", age=800)}
    monkeypatch.setattr(A, "LIVE", dict(s))
    closed = A._reap_once(900)
    assert set(closed) == {f"c{i}" for i in range(20, 50)}
    assert all(s[k].closed for k in closed) and len(A.LIVE) == 20 + 52
    assert A._reap_once(900) == []


def test_a_chat_with_a_command_still_running_stays_open(monkeypatch):
    """Closed, it left a dev server running that the chat could no longer read or stop."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        s = Fake(age=2000)
        s.agent = SimpleNamespace(ws=SimpleNamespace(_bg={"bg1": {"p": p}}))
        monkeypatch.setattr(A, "LIVE", {"dev": s})
        assert A._reap_once(900) == [] and not s.closed
    finally:
        p.kill()
        p.wait()
    assert A._reap_once(900) == ["dev"]


def test_a_chat_with_a_terminal_command_still_running_stays_open(monkeypatch, tmp_path):
    """Without a pseudo-terminal the Terminal panel runs one command at a time; closing the chat ended it."""
    from meshpool_harness.ui import workbench as W
    monkeypatch.setattr(W, "check_root", lambda r: tmp_path)
    monkeypatch.setattr(W, "TERMS", {})
    t = W.term_run(str(tmp_path), f'"{sys.executable}" -c "import time; time.sleep(60)"', owner="dev")
    try:
        monkeypatch.setattr(A, "LIVE", {"dev": Fake(age=2000), "other": Fake(age=2000)})
        assert A._reap_once(900) == ["other"] and "dev" in A.LIVE
    finally:
        W.term_stop(t["id"])
    end = time.time() + 10
    while W.TERMS[t["id"]]["rc"] is None and time.time() < end:
        time.sleep(0.05)
    assert A._reap_once(900) == ["dev"]


def test_a_shorter_limit_still_holds(monkeypatch):
    s = {"old": Fake(age=130), "fresh": Fake(age=10)}
    monkeypatch.setattr(A, "LIVE", dict(s))
    assert A._reap_once(120) == ["old"]


def test_reaper_off_with_zero(monkeypatch):
    monkeypatch.setenv("MH_IDLE_CLOSE_S", "0")
    monkeypatch.setattr(A, "_REAPER", [])
    A._start_reaper()
    assert A._REAPER == []
