"""A disk that is full while a chat is saved: nothing is added twice, what was not saved is saved once there is room
(without waiting for the next message), and the last words of a reply survive closing the app."""
from __future__ import annotations

import errno
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import session_store as SS
from test_ws09_turns import A, Turns, idle, mk, wait_for  # noqa: F401


class Disk:
    """fsio's writes and the append-only files, on a disk that can be full."""

    def __init__(self, monkeypatch):
        self.full, self.only = False, ""
        real_atomic, real_append = SS.fsio.atomic_write_bytes, SS._append_line

        def check(p):
            if self.full and self.only in str(p):
                raise OSError(errno.ENOSPC, "No space left on device")

        def atomic(path, data, **kw):
            check(path)
            return real_atomic(path, data, **kw)

        def append(p, line):
            check(p)
            return real_append(p, line)
        monkeypatch.setattr(SS.fsio, "atomic_write_bytes", atomic)
        monkeypatch.setattr(SS, "_append_line", append)


def _saved(s):
    return SS.TranscriptLog(s.agent.dir).read()["events"]


def test_a_message_is_not_shown_twice_after_the_disk_was_full(A, monkeypatch):
    s = mk(A)
    s._persist()
    disk = Disk(monkeypatch)
    disk.full, disk.only = True, "transcript.state.json"         # the message fits, the small file after it does not
    s.emit({"type": "user", "text": "hello there"})
    disk.full = False
    s.emit({"type": "assistant", "text": "Hi."})
    s.emit({"type": "turn_end"})
    s._persist()
    assert [e["text"] for e in _saved(s) if e["type"] == "user"] == ["hello there"]
    assert [e["text"] for e in _saved(s) if e["type"] == "assistant"] == ["Hi."]


def test_an_append_that_ran_out_of_space_leaves_nothing_of_itself(tmp_path, monkeypatch):
    import builtins
    f = tmp_path / "t.jsonl"
    SS._append_line(f, '{"n": 1}\n')
    real = builtins.open

    class Short:
        def __init__(self, fh):
            self.fh = fh

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.fh.close()

        def __getattr__(self, k):
            return getattr(self.fh, k)

        def write(self, raw):
            self.fh.write(raw[:len(raw) // 2])
            self.fh.flush()
            raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(builtins, "open", lambda p, m="r", *a, **k: Short(real(p, m, *a, **k)) if m == "ab"
                        else real(p, m, *a, **k))
    with pytest.raises(OSError):
        SS._append_line(f, '{"n": 2}\n{"n": 3}\n')
    monkeypatch.undo()
    assert f.read_text() == '{"n": 1}\n'
    SS._append_line(f, '{"n": 2}\n{"n": 3}\n')
    assert [json.loads(x)["n"] for x in f.read_text().splitlines()] == [1, 2, 3]


def test_an_answer_that_did_not_fit_is_saved_once_there_is_room(A, monkeypatch):
    monkeypatch.setattr(A.Session, "SAVE_AGAIN_S", 0.2)
    s = mk(A)
    s.agent.save_error, tries = "", []

    def save(full=False):
        tries.append(disk.full)
        s.agent.save_error = "No space left on device" if disk.full else None
    s.agent.save = save
    s._persist()
    disk = Disk(monkeypatch)
    disk.full = True
    s.emit({"type": "user", "text": "hello there"})
    s.emit({"type": "assistant", "text": "The answer."})
    s.emit({"type": "turn_end"})
    s.agent.save()
    time.sleep(2.6)                                              # past the two-second save the note itself brings on
    assert "The answer." not in [e.get("text") for e in _saved(s)]
    disk.full = False                                            # room again, and nobody touches the chat
    wait_for(lambda: "The answer." in [e.get("text") for e in _saved(s)], what="the answer on disk")
    wait_for(lambda: s.agent.save_error is None, what="the chat's own file")
    assert sum(1 for e in s.events if e.get("save_error")) == 1  # said once, not at every try
    n = len(tries)
    time.sleep(0.7)
    assert len(tries) == n and not s.__dict__.get("_save_timer")  # and it stops trying


def test_a_closed_chat_stops_trying_to_save(A, monkeypatch):
    monkeypatch.setattr(A.Session, "SAVE_AGAIN_S", 0.1)
    s = mk(A)
    s._persist()
    disk = Disk(monkeypatch)
    disk.full = True
    s.emit({"type": "user", "text": "hello there"})
    s.close()
    time.sleep(0.4)
    assert not s.__dict__.get("_save_timer")


def test_closing_the_app_keeps_the_last_words_of_a_reply(A):
    s = mk(A)

    def deltas(n):
        s.agent.emit({"type": "text_delta", "text": "Here is the plan."})
    t = Turns(s, on_send=deltas)
    s.send("hello")
    wait_for(lambda: any(e.get("type") == "text_delta" for e in s.events), what="the reply to stream")
    s.quitting()                                                 # within the two seconds before its next save
    assert (s.agent.dir / "partial.txt").read_text(encoding="utf-8") == "Here is the plan."
    t.release()
    idle(s)


def test_file_locks_go_when_nobody_uses_them(tmp_path):
    from meshpool_harness import fsio
    before = len(fsio._THREAD_LOCKS)
    for n in range(50):
        fsio.update_json(tmp_path / f"{n}.json", lambda d: {"n": 1}, default={})
    assert len(fsio._THREAD_LOCKS) <= before + 1
    seen = []

    def add(d):
        seen.append(1)
        time.sleep(0.002)
        return {"n": d.get("n", 0) + 1}
    ts = [threading.Thread(target=lambda: [fsio.update_json(tmp_path / "x.json", add, default={}) for _ in range(10)])
          for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert json.loads((tmp_path / "x.json").read_text())["n"] == 40


def test_a_chat_at_work_when_the_app_closes_offers_to_continue(A):
    """Closing took seconds, the turn ended as "Stopped." in that time, and the next start offered nothing."""
    s = mk(A)

    def deltas(n):
        s.agent.emit({"type": "text_delta", "text": "Here is the plan."})
    Turns(s, on_send=deltas)
    s.send("hello")
    wait_for(lambda: any(e.get("type") == "text_delta" for e in s.events), what="the reply to stream")
    s.quitting()
    s.close()
    idle(s)
    s2 = A.Session(resume_id=s.id)
    assert [e for e in s2.events if e.get("type") == "interrupted" and e.get("restarted")]
    assert not [e for e in s2.events if e.get("text") == "Stopped."]
    said = [e["text"] for e in s2.events if e.get("type") == "assistant"]
    assert len(said) == 1 and said[0].startswith("Here is the plan.")
    assert sum("Here is the plan." in str(m.get("content")) for m in s2.agent.messages) == 1


def test_closing_ends_every_chat_first_and_their_tools_together(A, monkeypatch):
    order = []

    class Tools:
        def close(self):
            order.append("tools")
            time.sleep(0.4)
    chats = [mk(A) for _ in range(4)]
    for s in chats:
        s.mcp = Tools()
        s.stop = lambda: order.append("stop")
        s.close = lambda: order.append("close")
        monkeypatch.setitem(A.LIVE, s.id, s)
    t0 = time.time()
    A.close_all()
    assert order[:4] == ["stop"] * 4 and order[4:8] == ["tools"] * 4 and time.time() - t0 < 1.5


@pytest.mark.parametrize("what", ["thread", "folder"])
def test_a_turn_that_cannot_start_leaves_the_chat_usable(A, monkeypatch, what):
    s = mk(A)
    t = Turns(s, hold=False)
    if what == "thread":
        def start(self):
            raise RuntimeError("can't start new thread")
        monkeypatch.setattr(A.threading.Thread, "start", start)
        err = RuntimeError
    else:
        def resolve(self, strict=False):
            raise OSError(errno.EHOSTDOWN, "Host is down")
        monkeypatch.setattr(A.Path, "resolve", resolve)
        err = OSError
    with pytest.raises(err):
        s.send("hello")
    monkeypatch.undo() if what == "thread" else monkeypatch.setattr(A.Path, "resolve", lambda self, strict=False: self)
    assert s.state == "idle" and not any(s in x for x in A._ACTIVE.values())
    if what == "folder":
        s.send("hello again")
        idle(s)
        assert len(t.sent) == 1 and not A._ACTIVE


# ---------------------------------------------------------------- the user's files, and a letter cut in half
_SMALL = """
import resource, signal, sys
from pathlib import Path
from meshpool_harness.core.tools import ToolError, Workspace
from meshpool_harness.ui import server as S, workbench as W
here = Path(sys.argv[1])
ws = Workspace(str(here), str(here.parent / "run"))
ws.read_file("notes.txt")
W.known_roots = lambda: [here]
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (3000, 3000))              # a write past 3000 bytes stops there, like a full disk
new = "new line\\n" * 900
for go in (lambda: W.write_file(str(here), "notes.txt", new),
           lambda: W.attach_to(here, "big.csv", new.encode()),
           lambda: S.save_upload("big.csv", new.encode()),
           lambda: ws.apply_patch("*** Begin Patch\\n*** Update File: notes.txt\\n@@\\n-note 0\\n"
                                  + "".join("+" + x + "\\n" for x in new.splitlines()) + "*** End Patch\\n")):
    try:
        go()
        print("wrote")
    except (OSError, ValueError, ToolError) as e:
        print(type(e).__name__, e, file=sys.stderr)
        print("wrote" if "NameError" in str(e) or "not defined" in str(e) else "full" if "large" in str(e) else e)
"""


@pytest.mark.skipif(os.name == "nt", reason="the limit on a file's size is POSIX")
def test_the_users_file_is_whole_when_a_save_runs_out_of_space(tmp_path):
    here = tmp_path / "p"
    here.mkdir()
    old = "".join(f"note {n}\n" for n in range(200))
    (here / "notes.txt").write_text(old)
    app = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, "-c", _SMALL.replace("\\\\", "\\"), str(here)], capture_output=True, text=True,
                       env=dict(os.environ, MESHPOOL_HOME=str(tmp_path / "home"), PYTHONPATH=str(app)), timeout=60)
    assert r.stdout.split() == ["full"] * 4, r.stdout + r.stderr
    assert (here / "notes.txt").read_text() == old
    assert [f.name for f in here.iterdir() if f.is_file()] == ["notes.txt"]
    assert not list((tmp_path / "home").rglob("big*"))


def test_a_reply_cut_inside_a_letter_does_not_lock_the_chat(A):
    s = mk(A)
    s.emit({"type": "user", "text": "hello"})
    (s.agent.dir / "partial.txt").write_bytes("هذه هي الخطة".encode()[:-1])
    s2 = A.Session(resume_id=s.id)                               # failed at every try: UnicodeDecodeError
    assert any(str(e.get("text")).startswith("هذه هي الخط") for e in s2.events if e.get("type") == "assistant")


def test_lists_with_a_letter_cut_in_half_are_still_read(tmp_path, monkeypatch):
    from meshpool_harness import artifacts_registry, checks, insights, job_notices, memstore
    from meshpool_harness.hrouter import outcomes
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    good, torn = json.dumps({"id": "m1", "text": "good", "chat": "c", "jid": "j"}).encode() + b"\n", '{"text": "خ'.encode()[:-1]
    f = tmp_path / "x.jsonl"
    f.write_bytes(good + torn + b"\n" + good)
    assert len(memstore._read_lines(f)) == 2
    monkeypatch.setattr(checks, "_file", lambda r: f)
    assert len(checks._rows("r")) == 2
    monkeypatch.setattr(artifacts_registry, "path", lambda: f)
    assert len(artifacts_registry._rows()) == 2
    monkeypatch.setattr(job_notices, "_file", lambda s: f)
    assert [n["jid"] for n in job_notices.pending("c")] == ["j"]
    monkeypatch.setattr(outcomes, "path", lambda: f)
    assert isinstance(outcomes.refit(), dict)
    monkeypatch.setattr(insights, "folder", lambda: tmp_path)
    (tmp_path / "log.jsonl").write_bytes(f.read_bytes())
    assert len(insights._log_rows()) == 2
