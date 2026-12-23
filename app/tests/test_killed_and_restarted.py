"""meshpool killed in the middle of work and started again, and two copies started at once: no command stays behind, no
chat is locked by a number the system gave to another program, a damaged chat file does not hide the chat."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from meshpool_harness import leftovers as LO
from meshpool_harness import proctree as PT
from meshpool_harness import session_store as SS

APP = Path(__file__).resolve().parents[1]
posix = pytest.mark.skipif(os.name == "nt", reason="on Windows the app's Job Object ends everything with it")


def _python(code: str, home: Path, *args, **kw) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", code, *args], cwd=APP, stdout=subprocess.PIPE, text=True,
                            env=dict(os.environ, MESHPOOL_HOME=str(home), PYTHONPATH=str(APP)), **kw)


def _gone(pid: int, wait: float = 5.0) -> bool:
    end = time.time() + wait
    while time.time() < end:
        if not PT.started(pid) or not _running(pid):
            return True
        time.sleep(0.05)
    return False


def _running(pid: int) -> bool:
    import psutil
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


# ---------------------------------------------------------------- commands left running
_SERVER = """
import re, sys, time
from meshpool_harness.core.tools import Workspace
w = Workspace(sys.argv[1], sys.argv[1] + "/run")
print(re.search(r"pid (\\d+)", w.bash_start("sleep 300 & sleep 300; echo end")).group(1), flush=True)
time.sleep(300)
"""


@posix
def test_a_dev_server_of_a_killed_meshpool_is_ended_at_the_next_start(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    app = _python(_SERVER, tmp_path, str(tmp_path))
    pid = int(app.stdout.readline())
    try:
        assert LO.reap() == 0 and _running(pid)          # its meshpool still runs: hands off
        app.kill()
        app.wait()
        assert _running(pid)                             # the kill alone leaves it
        assert LO.reap() == 1
        assert _gone(pid)
        with pytest.raises(ProcessLookupError):          # nor what it had started itself
            for _ in range(100):
                os.killpg(pid, 0)
                time.sleep(0.05)
        assert not list((tmp_path / "procs").glob("*"))
    finally:
        app.kill()
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass


@posix
def test_a_program_that_got_the_number_of_an_old_command_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    other = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        (tmp_path / "procs").mkdir()
        (tmp_path / "procs" / "4000000.json").write_text(json.dumps(
            {"pid": 4000000, "started": 1.0, "run": {str(other.pid): time.time() - 90000}}))
        assert LO.reap() == 0 and other.poll() is None
        assert not list((tmp_path / "procs").glob("*"))
        for bad in ("", "null", "[1]", '{"run": 5}', '{"pid": 4000000, "run": {"x": "y"}}'):
            (tmp_path / "procs").mkdir(exist_ok=True)
            (tmp_path / "procs" / "4000000.json").write_text(bad)
            assert LO.reap() == 0
    finally:
        other.kill()
        other.wait()


@posix
def test_the_list_of_running_commands_goes_when_they_end(tmp_path, monkeypatch):
    from meshpool_harness.core.tools import Workspace
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(LO, "_MINE", {})
    w = Workspace(str(tmp_path), str(tmp_path / "run"))
    w.bash_start("sleep 30")
    assert len(list((tmp_path / "home" / "procs").glob("*.json"))) == 1
    w.bash("echo hi")
    assert len(json.loads(next((tmp_path / "home" / "procs").glob("*.json")).read_text())["run"]) == 1
    w.bash_start("true")                                 # and one that ends by itself
    w.bash_stop("bg1")
    end = time.time() + 5
    while list((tmp_path / "home" / "procs").glob("*.json")) and time.time() < end:
        time.sleep(0.05)
    assert not list((tmp_path / "home" / "procs").glob("*.json"))


# ---------------------------------------------------------------- a chat's lock and the app's lock after a crash
@posix
def test_a_chat_opens_after_a_crash_when_another_program_has_the_old_number(tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(A, "SESSIONS", tmp_path)
    (tmp_path / "c1").mkdir()
    other = subprocess.Popen(["sleep", "60"])
    try:
        claim = tmp_path / "c1" / "live.json"
        claim.write_text(json.dumps({"pid": other.pid, "frontend": "app", "t": time.time() - 3600}))
        A._claim("c1")                                   # said "open in the meshpool app" until that program ended
        assert json.loads(claim.read_text())["pid"] == os.getpid()
        claim.write_text(json.dumps({"pid": other.pid, "frontend": "terminal", "t": time.time()}))
        with pytest.raises(A.ChatBusy):                  # a process that was there when it was written still holds it
            A._claim("c1")
    finally:
        other.kill()
        other.wait()


@posix
def test_the_app_starts_after_a_crash_when_another_program_has_the_old_number(tmp_path, monkeypatch):
    from meshpool_harness.ui import instance as I
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    other = subprocess.Popen(["sleep", "60"])
    try:
        I.lock_path().write_text(json.dumps({"pid": other.pid, "port": 0}))     # it was killed while starting
        os.utime(I.lock_path(), (time.time() - 3600,) * 2)
        assert I.claim() is None
        I.release()
        assert not I.lock_path().exists()
    finally:
        other.kill()
        other.wait()


_CLAIM = """
import sys, time
from meshpool_harness.ui import instance as I
time.sleep(max(0, float(sys.argv[1]) - time.time()))
I._answers = lambda port: True
r = I.claim()
if r is None:
    I.set_port(8765)
print("mine" if r is None else "held", flush=True)
sys.stdin.read()
"""


def test_of_several_copies_started_at_once_after_a_crash_one_runs(tmp_path):
    for n in range(3):
        home = tmp_path / str(n)
        home.mkdir()
        (home / "ui.lock").write_text(json.dumps({"pid": 999999, "port": 8765}))
        at = str(time.time() + 1.5)
        ps = [_python(_CLAIM, home, at, stdin=subprocess.PIPE) for _ in range(4)]
        said = []
        for p in ps:
            said.append(p.stdout.readline().strip())
        for p in ps:
            p.stdin.close()
            p.wait(10)
        assert sorted(said) == ["held", "held", "held", "mine"]


def test_a_second_click_waits_for_the_copy_that_is_starting(monkeypatch, tmp_path):
    from meshpool_harness.ui import desktop as D
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    seen = iter([None, None, "http://127.0.0.1:9/"])
    monkeypatch.setattr(D, "_running_instance", lambda: next(seen))
    assert D._wait_for_other({"pid": os.getppid(), "port": 0}) == "http://127.0.0.1:9/"
    monkeypatch.setattr(D, "_running_instance", lambda: None)
    assert D._wait_for_other({"pid": 999999, "port": 0}) is None                # it died: this copy takes the lock
    assert json.loads((tmp_path / "ui.lock").read_text())["pid"] == os.getpid()
    assert D._wait_for_other(None) is None


# ---------------------------------------------------------------- a damaged chat file
def _chat(d: Path, *texts):
    for n in range(1, len(texts) + 1):
        SS.write_snapshot(d, {"id": d.name, "workdir": str(d), "harness": "meshpool-code", "updated": n,
                              "messages": [{"role": "user", "content": t} for t in texts[:n]]})


@pytest.mark.parametrize("damage", [lambda b: b"\0" * len(b), lambda b: b[:len(b) // 2], lambda b: b""])
def test_a_chat_with_a_damaged_file_is_listed_and_opens_again_and_again(tmp_path, monkeypatch, damage):
    from meshpool_harness.agent import core as K
    monkeypatch.setattr(K, "SESSIONS", tmp_path / "s")
    d = tmp_path / "s" / "c1"
    _chat(d, "one", "two")
    f = d / "session.json"
    f.write_bytes(damage(f.read_bytes()))
    assert SS.read(d)["messages"][0]["content"] == "one"          # the list of chats reads it first
    a = K.Agent.resume(str(d), "c1", emit=lambda e: None)          # and set the file aside: "Not found" from then on
    assert a is not None and any(m.get("content") == "one" for m in a.messages)
    assert list(d.glob("session.json.corrupt-*"))


def test_chats_hidden_by_an_older_build_come_back_at_the_start(tmp_path):
    _chat(tmp_path / "c1", "one", "two")
    _chat(tmp_path / "c2", "one", "two")
    (tmp_path / "c1" / "session.json").unlink()
    assert SS.restore_all(tmp_path) == 1
    assert SS.read(tmp_path / "c1")["messages"][0]["content"] == "one"
    assert len(SS.read(tmp_path / "c2")["messages"]) == 2


def test_a_damaged_name_file_does_not_break_the_list_of_chats(tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(A, "SESSIONS", tmp_path)
    (tmp_path / "c1").mkdir()
    for bad in ("null", "[1]", "\0\0\0", ""):
        (tmp_path / "c1" / "meta.json").write_text(bad)
        assert A.read_meta("c1") == {}
        assert A.purge_due() == []


# ---------------------------------------------------------------- a connected tool server that never looks
_DEAF = """
import json, sys, time
for line in sys.stdin:
    m = json.loads(line)
    if m.get("method") == "initialize":
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": {"protocolVersion": "2025-03-26",
              "capabilities": {"tools": {}}, "serverInfo": {"name": "deaf"}}}), flush=True)
    elif m.get("method") == "tools/list":
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": {"tools": []}}), flush=True)
        break
time.sleep(300)
"""
_OWNER = """
import sys, time
from pathlib import Path
from meshpool_harness.agent import mcp as M
t = M._Stdio("deaf", {"command": sys.executable, "args": [sys.argv[1]]}, Path(sys.argv[2]), [sys.argv[2]])
print(t.p.pid, flush=True)
if sys.stdin.readline().strip() == "close":
    t.close()
    print("closed", flush=True)
time.sleep(300)
"""


@posix
def test_a_tool_server_that_ignores_the_end_of_meshpool_is_ended_at_the_next_start(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    (tmp_path / "deaf.py").write_text(_DEAF)
    for how in ("kill", "close"):
        app = _python(_OWNER, tmp_path, str(tmp_path / "deaf.py"), str(tmp_path), stdin=subprocess.PIPE)
        pid = int(app.stdout.readline())
        try:
            if how == "close":                           # closed the ordinary way: nothing left to note
                app.stdin.write("close\n")
                app.stdin.flush()
                assert app.stdout.readline().strip() == "closed"
                assert _gone(pid) and not list((tmp_path / "procs").glob("*"))
            app.kill()
            app.wait()
            if how == "kill":
                time.sleep(0.3)
                assert _running(pid)
                assert LO.reap() == 1 and _gone(pid)
        finally:
            app.kill()
            app.wait()
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass


# ---------------------------------------------------------------- messages taken but not started on
from test_ws09_turns import A as A9  # noqa: E402
from test_ws09_turns import Turns, idle, mk, wait_for  # noqa: E402

A = A9


def test_a_message_waiting_for_the_tools_to_start_survives_a_kill(A, monkeypatch):
    s = mk(A)
    Turns(s, hold=False)
    s._mcp_ready.clear()                                 # its tools still start: up to 45 s
    s.send("Write the board memo\u200bhidden note")
    wait_for(lambda: A.WAIT.read(s.agent.dir), what="the message on disk")
    assert not any(e["type"] == "user" for e in s.events)
    row = A._decorate({"id": s.id, "title": "New chat", "kind": "code"}, {}, {}, set())
    assert "board memo" in row["title"]
    s2 = A.Session(resume_id=s.id)                       # killed and started again
    assert [e["text"] for e in s2.events if e["type"] == "user"] == ["Write the board memo"]
    assert [e["resend"] for e in s2.events if e["type"] == "interrupted"] == ["Write the board memo"]
    assert s2.events[-1]["type"] == "turn_end" and not s2._turn_open
    A.fsio.atomic_write_json(s.agent.dir / "waiting.json", ["Write the board memo"])     # killed before it went
    s3 = A.Session(resume_id=s.id)                       # once
    assert sum(e["type"] == "user" for e in s3.events) == 1
    s._mcp_ready.set()
    idle(s)


def test_a_queued_message_survives_a_kill_and_a_quit_but_not_a_stop(A):
    for how in ("kill", "quit", "stop", "run"):
        s = mk(A)
        t = Turns(s)
        try:
            s.harness = dict(s.harness, type="acp")      # an agent that takes no message in the middle of its work
            s.send("first")
            wait_for(lambda: getattr(s, "_turn_open", False) and not A.WAIT.read(s.agent.dir), what="the first turn")
            s.send("then the second")
            assert A.WAIT.read(s.agent.dir) == ["then the second"]
            if how == "quit":
                s.quitting()
                s.stop()
            elif how == "stop":
                s.stop()
            elif how == "run":
                t.release(0)
                wait_for(lambda: len(t.sent) == 2, what="the second turn")
            left = A.WAIT.read(s.agent.dir)
            assert left == (["then the second"] if how in ("kill", "quit") else [])
        finally:
            for n in range(len(t.gates)):
                t.release(n)
        s.queue = []
        idle(s)
