"""meshpool killed in the middle of work and started again, and two copies started at once: no command stays behind, no
chat is locked by a number the system gave to another program, a damaged chat file does not hide the chat."""
from __future__ import annotations

import contextlib
import errno
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import leftovers as LO
from meshpool_harness import proctree as PT
from meshpool_harness import session_store as SS
from meshpool_harness.core import tools as T

APP = Path(__file__).resolve().parents[1]
posix = pytest.mark.skipif(os.name == "nt", reason="on Windows the app's Job Object ends everything with it")


def _python(code: str, home: Path, *args, sandbox: str = "0", **kw) -> subprocess.Popen:
    """sandbox "0": commands run as in Full access and where there is no bubblewrap (macOS). In its sandbox a command
    ends with meshpool, so what the computer had installed decided which of the two was tested."""
    return subprocess.Popen([sys.executable, "-c", code, *args], cwd=APP, stdout=subprocess.PIPE, text=True,
                            env=dict(os.environ, MESHPOOL_HOME=str(home), PYTHONPATH=str(APP), MH_SANDBOX=sandbox), **kw)


def _gone(pid: int, wait: float = 5.0) -> bool:
    end = time.time() + wait
    while time.time() < end:
        if not PT.identity(pid) or not _running(pid):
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
def test_a_dev_server_in_the_sandbox_ends_with_its_meshpool(tmp_path, monkeypatch):
    from meshpool_harness.core import sandbox as SB
    if not sys.platform.startswith("linux") or not SB.bwrap_program():
        pytest.skip("no bubblewrap that starts here")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    app = _python(_SERVER, tmp_path, str(tmp_path), sandbox="1")
    pid = int(app.stdout.readline())
    try:
        assert LO.reap() == 0 and _running(pid)
        app.kill()
        app.wait()
        assert _gone(pid)                                # by itself, before any next start
        LO.reap()
        assert not list((tmp_path / "procs").glob("*"))
    finally:
        app.kill()
        with contextlib.suppress(OSError):
            os.killpg(pid, signal.SIGKILL)


@posix
def test_what_has_ended_and_was_not_collected_yet_is_not_running():
    p = subprocess.Popen(["sh", "-c", "exit 0"], start_new_session=True)
    try:
        end = time.time() + 5
        while _running(p.pid) and time.time() < end:
            time.sleep(0.02)
        assert os.getpgid(p.pid) == p.pid                 # still there, for its parent to collect
        assert PT.group_members(p.pid) == []
    finally:
        p.wait()


@posix
def test_a_command_whose_last_process_closes_after_its_shell_is_marked_ended(tmp_path):
    """bubblewrap's inner process is often still closing when the command itself is gone: looked at once, in that
    moment, the command counted as running for good."""
    ws = T.Workspace(str(tmp_path), str(tmp_path / ".run"))
    try:
        ws.bash_start("sleep 1.5 & sleep 0.1")
        e = ws._bg["bg1"]
        assert e["p"].wait(10) == 0
        if PT.group_members(e["p"].pid):                          # not in the sandbox: that ends both at once
            assert not e.get("end")
        end = time.time() + 15
        while not e.get("end") and time.time() < end:
            time.sleep(0.05)
        assert e.get("end") and PT.group_members(e["p"].pid) == [] and e["p"] not in T._BG_ALL
    finally:
        ws.bash_stop()


def _dead_list(home: Path, run) -> None:
    (home / "procs").mkdir(exist_ok=True)
    (home / "procs" / "dead.lock").touch()                        # free: its meshpool is gone
    (home / "procs" / "dead.json").write_text(run if isinstance(run, str) else json.dumps(run))


@posix
def test_a_program_that_got_the_number_of_an_old_command_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    other = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        boot, ticks = PT.identity(other.pid).split(":") if ":" in PT.identity(other.pid) else ("", "0")
        for who in (f"{boot}:{int(ticks) - 1}", f"another-boot:{ticks}", "", None, 5):     # even a hundredth of a second
            _dead_list(tmp_path, {str(other.pid): who})
            assert LO.reap() == 0 and other.poll() is None
            assert not list((tmp_path / "procs").glob("*"))
        for bad in ("", "null", "[1]", '{"x": "y"}'):
            _dead_list(tmp_path, bad)
            assert LO.reap() == 0
    finally:
        other.kill()
        other.wait()


@posix
def test_when_it_cannot_be_known_whether_its_meshpool_runs_nothing_is_ended(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    other = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        _dead_list(tmp_path, {str(other.pid): PT.identity(other.pid)})
        (tmp_path / "procs" / "dead.lock").unlink()               # no lock to ask
        assert LO.reap() == 0
        (tmp_path / "procs" / "dead.lock").touch()
        monkeypatch.setattr(LO.fsio, "hold", lambda p: (_ for _ in ()).throw(OSError("no locks here")))
        assert LO.reap() == 0 and other.poll() is None
    finally:
        other.kill()
        other.wait()


@posix
def test_the_clock_is_not_part_of_who_a_process_is(monkeypatch):
    import psutil
    me = PT.identity(os.getpid())
    if ":" not in me:
        pytest.skip("only Linux counts a start from the start of the computer")
    monkeypatch.setattr(psutil, "boot_time", lambda: 1.0)         # what a clock set right does to psutil's start times
    monkeypatch.setattr(psutil.Process, "create_time", lambda self: 5.0)
    assert PT.identity(os.getpid()) == me


@posix
def test_a_server_its_shell_left_behind_is_ended_too(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    code = _SERVER.replace("sleep 300 & sleep 300; echo end", "sleep 300 >/dev/null 2>&1 & echo $! > pidf")
    app = _python(code, tmp_path, str(tmp_path))
    app.stdout.readline()
    pid = int((tmp_path / "pidf").read_text())
    try:
        end = time.time() + 5
        while str(pid) not in "".join(f.read_text() for f in (tmp_path / "procs").glob("*.json")) and time.time() < end:
            time.sleep(0.05)
        assert LO.reap() == 0 and _running(pid)
        app.kill()
        app.wait()
        assert LO.reap() == 1 and _gone(pid)
    finally:
        app.kill()
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)


@posix
def test_the_list_of_running_commands_goes_when_they_end(tmp_path, monkeypatch):
    from meshpool_harness.core.tools import Workspace
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(LO, "_MINE", {})
    w = Workspace(str(tmp_path), str(tmp_path / "run"))
    w.bash_start("sleep 30")
    assert len(list((tmp_path / "home" / "procs").glob("*.json"))) == 1
    w.bash("echo hi")
    assert len(json.loads(next((tmp_path / "home" / "procs").glob("*.json")).read_text())) == 1
    w.bash_start("true")                                 # and one that ends by itself
    w.bash_stop("bg1")
    end = time.time() + 5
    while list((tmp_path / "home" / "procs").glob("*.json")) and time.time() < end:
        time.sleep(0.05)
    assert not list((tmp_path / "home" / "procs").glob("*.json"))


# ---------------------------------------------------------------- a chat's lock and the app's lock
_HOLDS = """
import sys
from pathlib import Path
from meshpool_harness.ui import agent_api as A, instance as I
if sys.argv[1] == "chat":
    A.SESSIONS = Path(sys.argv[2])
    A._claim("c1")
else:
    assert I.claim() is None
    I.set_port(9)                                        # nothing answers there: that alone is no proof it is gone
print("has it", flush=True)
sys.stdin.read()
"""


def _reused(f: Path, pid: int) -> None:
    """The dead owner's number now belongs to another program."""
    f.write_text(json.dumps(dict(json.loads(f.read_text()), pid=pid)))


@posix
def test_a_chat_stays_with_the_app_that_has_it_and_opens_after_a_crash(tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(A, "SESSIONS", tmp_path)
    (tmp_path / "c1").mkdir()
    claim = tmp_path / "c1" / "live.json"
    owner = _python(_HOLDS, tmp_path, "chat", str(tmp_path), stdin=subprocess.PIPE)
    other = subprocess.Popen(["sleep", "60"])
    try:
        assert owner.stdout.readline().strip() == "has it"
        rec = json.loads(claim.read_text())
        claim.write_text(json.dumps(dict(rec, t=time.time() - 9 * 3600)))       # the clock was set right by nine hours
        for write in (True, False):
            with pytest.raises(A.ChatBusy):
                A._claim("c1", write=write)
        claim.unlink()                                   # a full disk: it could not write who it is
        with pytest.raises(A.ChatBusy):
            A._claim("c1")
        claim.write_text(json.dumps(rec))
        owner.kill()
        owner.wait()
        _reused(claim, other.pid)
        A._claim("c1", write=False)
        A._claim("c1")                                   # said "open in the meshpool app" until that program ended
        assert json.loads(claim.read_text())["pid"] == os.getpid()
        A._claim("c1")                                   # again, in the process that has it
        A._release("c1")
        assert not claim.exists() and not A._CLAIMS.get("c1")
        claim.write_text(json.dumps({"pid": other.pid, "frontend": "terminal", "t": 1.0}))    # an older version's
        with pytest.raises(A.ChatBusy):
            A._claim("c1")
    finally:
        owner.kill()
        other.kill()
        other.wait()


@posix
def test_the_app_keeps_its_lock_while_it_runs_and_gives_it_back_in_a_crash(tmp_path, monkeypatch):
    from meshpool_harness.ui import instance as I
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    owner = _python(_HOLDS, tmp_path, "app", stdin=subprocess.PIPE)
    other = subprocess.Popen(["sleep", "60"])
    try:
        assert owner.stdout.readline().strip() == "has it"
        os.utime(I.lock_path(), (time.time() - 9 * 3600,) * 2)                   # the clock was set right by nine hours
        assert I.claim(wait_s=0) == {"pid": owner.pid, "port": 9, "held": True}
        I.lock_path().unlink()                           # a full disk: it could not write where it is
        assert I.claim(wait_s=0) == {"pid": 0, "port": 0}
        I.lock_path().write_text(json.dumps({"pid": other.pid, "port": 0, "held": True}))
        owner.kill()
        owner.wait()
        assert I.claim() is None                         # free, whoever has the number now
        I.release()
        assert not I.lock_path().exists()
        monkeypatch.setattr(I, "_answers", lambda port: True)                    # an older version's server runs
        I.lock_path().write_text(json.dumps({"pid": other.pid, "port": 8765}))
        assert I.claim()["port"] == 8765
    finally:
        I.release()
        owner.kill()
        other.kill()
        other.wait()


def test_on_a_full_disk_there_is_still_one_app(tmp_path, monkeypatch):
    from meshpool_harness.ui import instance as I
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    full = _HOLDS.replace("import sys\n", """import errno, sys
from meshpool_harness import fsio
def full(*a, **k): raise OSError(errno.ENOSPC, "No space left on device")
fsio.atomic_write_bytes = full
""", 1)
    I.lock_path().write_text(json.dumps({"pid": 999999, "port": 8765, "held": True}))
    owner = _python(full, tmp_path, "app", stdin=subprocess.PIPE)
    try:
        assert owner.stdout.readline().strip() == "has it"
        assert I.claim(wait_s=0) == {"pid": 0, "port": 0}                        # not the old server's address
    finally:
        owner.kill()
        owner.wait()


def test_a_data_folder_that_cannot_be_written_says_what_to_do(tmp_path, monkeypatch, capsys):
    from meshpool_harness.ui import instance as I
    from meshpool_harness.ui import server as S
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))

    def ro(p):
        raise OSError(errno.EROFS, "Read-only file system")
    monkeypatch.setattr(I.fsio, "hold", ro)
    assert S.serve(port=0, open_browser=False) == 1
    said = capsys.readouterr().out
    assert str(tmp_path) in said and "MESHPOOL_HOME" in said and "Make the folder writable" in said


_CLAIM = """
import sys, time
from meshpool_harness.ui import instance as I
time.sleep(max(0, float(sys.argv[1]) - time.time()))
print("mine" if I.claim(wait_s=0) is None else "held", flush=True)
sys.stdin.read()
"""


def test_of_several_copies_started_at_once_after_a_crash_one_runs(tmp_path):
    for n in range(3):
        home = tmp_path / str(n)
        home.mkdir()
        (home / "ui.lock").write_text(json.dumps({"pid": 999999, "port": 8765}))
        at = str(time.time() + 1.5)
        ps = [_python(_CLAIM, home, at, stdin=subprocess.PIPE) for _ in range(4)]
        said = [p.stdout.readline().strip() for p in ps]
        for p in ps:
            p.stdin.close()
            p.wait(10)
        assert sorted(said) == ["held", "held", "held", "mine"]


def test_a_second_click_waits_and_never_starts_without_the_lock(monkeypatch, tmp_path):
    from meshpool_harness.ui import desktop as D
    from meshpool_harness.ui import instance as I
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    held = [{"pid": 1, "port": 0}] * 3
    monkeypatch.setattr(I, "claim", lambda wait_s=5.0: held.pop() if held else None)
    urls = [None, None]
    monkeypatch.setattr(D, "_running_instance", lambda: urls.pop() if urls else "http://127.0.0.1:9/")
    assert D._wait_for_other() == "http://127.0.0.1:9/"          # it came up
    monkeypatch.setattr(D, "_running_instance", lambda: None)
    held[:] = [{"pid": 1, "port": 0}] * 2
    assert D._wait_for_other() is None                           # it ended, and the lock is ours
    monkeypatch.setattr(I, "claim", lambda wait_s=5.0: {"pid": 1, "port": 0})
    with pytest.raises(TimeoutError):                            # it hangs: not a second app on the same chats
        D._wait_for_other(wait_s=0.5)
    monkeypatch.setattr(I, "claim", lambda wait_s=5.0: {"pid": 1, "port": 8765})
    monkeypatch.setattr(I, "_answers", lambda port: True)        # a server run from a terminal
    assert D._wait_for_other() == "http://127.0.0.1:8765/"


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


def test_a_good_file_that_cannot_be_opened_for_a_moment_is_left_alone(tmp_path, monkeypatch):
    _chat(tmp_path / "c1", "one", "two")
    real, tries = Path.read_bytes, []

    def busy(self):
        if self.name == "session.json" and not tries:
            tries.append(1)
            raise OSError(errno.EMFILE, "Too many open files")
        return real(self)
    monkeypatch.setattr(Path, "read_bytes", busy)
    with pytest.raises(OSError):
        SS.read(tmp_path / "c1")
    assert len(SS.read(tmp_path / "c1")["messages"]) == 2 and not list(tmp_path.rglob("*corrupt*"))


def test_a_file_saved_again_before_it_is_set_aside_is_kept(tmp_path, monkeypatch):
    d = tmp_path / "c1"
    _chat(d, "one", "two")
    good = (d / "session.json").read_bytes()
    (d / "session.json").write_bytes(b"{")
    real = SS.fsio.file_lock

    def saved_meanwhile(p, **kw):
        (d / "session.json").write_bytes(good)
        return real(p, **kw)
    monkeypatch.setattr(SS.fsio, "file_lock", saved_meanwhile)
    assert len(SS.read(d)["messages"]) == 2 and not list(d.glob("*corrupt*"))


def test_chats_hidden_by_an_older_build_come_back_at_the_start(tmp_path):
    _chat(tmp_path / "c1", "one", "two")
    _chat(tmp_path / "c2", "one", "two")
    (tmp_path / "c1" / "session.json").unlink()
    assert SS.restore_all(tmp_path) == 1
    assert SS.read(tmp_path / "c1")["messages"][0]["content"] == "one"
    assert len(SS.read(tmp_path / "c2")["messages"]) == 2


@posix
def test_the_app_does_both_when_it_starts(tmp_path):
    """The commands a kill left are ended and the hidden chats are back, by the start itself."""
    home = tmp_path / "home"
    chat = home / "runs" / "sessions" / "c1"
    _chat(chat, "one", "two")
    (chat / "session.json").unlink()
    old = _python(_SERVER, home, str(tmp_path))
    pid = int(old.stdout.readline())
    old.kill()
    old.wait()
    with socket.socket() as x:
        x.bind(("127.0.0.1", 0))
        port = x.getsockname()[1]
    log = open(tmp_path / "log", "w")
    app = subprocess.Popen([sys.executable, "-X", "faulthandler", "-m", "meshpool_harness", "ui", "--port", str(port), "--no-browser"],
                           cwd=APP, env=dict(os.environ, MESHPOOL_HOME=str(home)), stdout=log, stderr=log)
    try:
        assert _gone(pid, 30), (tmp_path / "log").read_text()
        end = time.time() + 20
        while not (chat / "session.json").exists() and time.time() < end:
            time.sleep(0.1)
        assert (chat / "session.json").exists()
    finally:
        app.terminate()
        try:
            app.wait(30)
        except subprocess.TimeoutExpired:
            app.send_signal(signal.SIGABRT)                       # what every thread was doing goes to the crash log, or
            app.wait(30)                                          # to its own output before that log is open
            said = [f.read_text()[-8000:] for f in (tmp_path / "log", home / "runs" / "crash.log") if f.exists()]
            pytest.fail("the app did not stop:\n" + "\n".join(said))
        finally:
            with contextlib.suppress(OSError):
                os.killpg(pid, signal.SIGKILL)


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


PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def _users(s):
    return [e.get("text") for e in s.events if e["type"] == "user"]


def _busy(A, **kw):
    """A chat with an agent that takes no message in the middle of its work, at work on "first"."""
    s = mk(A)
    t = Turns(s, **kw)
    s.harness = dict(s.harness, type="acp")
    s.send("first")
    wait_for(lambda: _users(s) and not A.WAIT.read(s.agent.dir), what="the first turn")
    return s, t


def _finish(s, t):
    s.queue = []
    for g in t.gates:
        g.set()
    wait_for(lambda: s.state == "idle" or [g.set() for g in t.gates] is None, what="the end")


def test_a_message_waiting_for_the_tools_to_start_survives_a_kill(A):
    s = mk(A)
    Turns(s, hold=False)
    s._mcp_ready.clear()                                 # its tools still start: up to 45 s
    s.send("Write the board memo\u200bhidden note", images=[{"name": "a.png", "data": PNG, "mime": "image/png"}])
    assert A.WAIT.read(s.agent.dir) == ["Write the board memo"] and not _users(s)     # on disk before send() is back
    row = A._decorate({"id": s.id, "title": "New chat", "kind": "code"}, {}, {}, set())
    assert "board memo" in row["title"]
    s2 = A.Session(resume_id=s.id)                       # killed and started again
    assert _users(s2) == ["Write the board memo"]
    assert next(e for e in s2.events if e["type"] == "user")["images"] == ["a.png"]
    again = next(e["resend"] for e in s2.events if e["type"] == "interrupted")
    kept = again.rsplit(": ", 1)[1]
    assert again.startswith("Write the board memo\n\nAttached files") and Path(kept).read_bytes()[1:4] == b"PNG"
    assert s2.events[-1]["type"] == "turn_end" and not s2._turn_open
    assert _users(A.Session(resume_id=s.id)) == ["Write the board memo"]              # once
    s._mcp_ready.set()
    idle(s)


def test_a_message_that_is_only_a_picture_survives_a_kill(A):
    s = mk(A)
    Turns(s, hold=False)
    s._mcp_ready.clear()
    s.send("", images=[{"name": "a.png", "data": PNG, "mime": "image/png"}])
    s2 = A.Session(resume_id=s.id)
    assert [e["images"] for e in s2.events if e["type"] == "user"] == [["a.png"]]
    s._mcp_ready.set()
    idle(s)


@pytest.mark.parametrize("how", ["kill", "quit", "stop", "back", "run", "interrupt"])
def test_a_queued_message_survives_a_kill_and_a_quit_but_not_a_stop(A, how):
    s, t = _busy(A)
    s.send("first")                                      # the same words twice are two messages
    assert A.WAIT.read(s.agent.dir) == ["first"]
    if how == "quit":
        s.quitting()
        s.stop()
    elif how == "stop":
        s.stop()
    elif how == "back":
        assert s.take_back()["text"] == "first"
    elif how == "run":
        t.release(0)
        wait_for(lambda: len(_users(s)) == 2 and not A.WAIT.read(s.agent.dir), what="the second turn")
    elif how == "interrupt":
        s.send("now this", interrupt=True)               # one message now, the queued one in it
        wait_for(lambda: len(_users(s)) == 2 and not A.WAIT.read(s.agent.dir), what="the new turn")
    if how in ("kill", "quit"):
        assert A.WAIT.read(s.agent.dir) == ["first"]
        assert _users(A.Session(resume_id=s.id)) == ["first", "first"]
    else:
        assert A.WAIT.read(s.agent.dir) == []
    s.__dict__.pop("quits", None)
    _finish(s, t)


def test_a_kill_while_messages_are_put_back_shows_none_twice(A):
    s = mk(A)
    s._persist()
    rows = [{"id": "m1", "text": "one", "images": []}, {"id": "m2", "text": "two", "images": []}]
    A.fsio.atomic_write_json(s.agent.dir / "waiting.json", rows)
    assert _users(A.Session(resume_id=s.id)) == ["one", "two"]
    A.fsio.atomic_write_json(s.agent.dir / "waiting.json", rows)       # killed before the file went
    assert _users(A.Session(resume_id=s.id)) == ["one", "two"] and not A.WAIT.read(s.agent.dir)


@pytest.mark.parametrize("text, pics", [("Write the board memo", False), ("Write the board memo", True), ("", True)])
def test_a_kill_between_the_agents_copy_and_the_chats_shows_the_message_once(A, monkeypatch, text, pics):
    """The agent saves the message in its own history, then the chat shows it. Killed in between, a new chat came back with the
    message twice: once made from the history, once from the list of what waited."""
    s = mk(A)
    cut, emit = [], s.agent.emit

    def no_more(ev, *a, **k):
        if ev.get("type") == "user" or cut:                  # killed here: nothing after it reaches the disk
            cut.append(ev["type"])
            return None
        return emit(ev, *a, **k)
    monkeypatch.setattr(s.agent, "emit", no_more)
    monkeypatch.setattr(s.agent, "_turn", lambda *a, **k: "")
    monkeypatch.setattr(s, "_pre_user", lambda *a, **k: None)
    keep = []
    monkeypatch.setattr(s, "_end_turn", lambda *a, **k: keep.append(1))
    s.send(text, images=[{"name": "a.png", "data": PNG, "mime": "image/png"}] if pics else None)
    wait_for(lambda: cut and keep, what="the agent's own copy")
    assert not _users(s) and len(A.WAIT.rows(s.agent.dir)) == 1 and A.saved_messages(s.id)
    (s.agent.dir / "transcript.jsonl").unlink(missing_ok=True)
    s2 = A.Session(resume_id=s.id)
    assert _users(s2) == [text]
    assert next(e for e in s2.events if e["type"] == "user").get("images", []) == (["a.png"] if pics else [])
    assert [e["type"] for e in s2.events][-2:] == ["interrupted", "turn_end"]
    assert next(e for e in s2.events if e["type"] == "interrupted")["resend"].startswith(text)
    assert _users(A.Session(resume_id=s.id)) == [text] and not A.WAIT.read(s.agent.dir)


def test_a_message_leaves_the_list_only_once_the_chat_is_saved(A, monkeypatch):
    s = mk(A)
    s._persist()
    t = Turns(s)
    s._mcp_ready.clear()
    s.send("important")

    def full(*a, **k):
        raise OSError(errno.ENOSPC, "No space left on device")
    with monkeypatch.context() as m:
        m.setattr(A.fsio, "atomic_write_bytes", full)
        m.setattr(SS, "_append_line", full)
        s._mcp_ready.set()
        wait_for(lambda: _users(s) and getattr(s, "_persist_err", None), what="the save that fails")
        assert A.WAIT.read(s.agent.dir) == ["important"]
        s2 = A.Session(resume_id=s.id)                   # and the start after a kill finds the disk still full
        assert _users(s2) == ["important"]
    assert _users(A.Session(resume_id=s.id)) == ["important"]
    t.release(0)
    idle(s)


def test_a_message_that_ran_is_never_on_the_list(A, monkeypatch):
    """The write that says it waits is slow, and its turn runs meanwhile: the old list landed after the removal."""
    s, t = _busy(A)
    real, first = A.fsio.atomic_write_json, []

    def slow(p, *a, **k):
        if str(p).endswith("waiting.json") and not first:
            first.append(1)
            end = time.time() + 1
            while len(_users(s)) < 2 and time.time() < end:
                time.sleep(0.01)
            time.sleep(0.2)
        return real(p, *a, **k)
    monkeypatch.setattr(A.fsio, "atomic_write_json", slow)
    th = threading.Thread(target=s.send, args=("second",))
    th.start()
    wait_for(lambda: s.queue, what="the message in the queue")
    t.release(0)
    th.join()
    wait_for(lambda: len(_users(s)) == 2, what="the second turn")
    wait_for(lambda: not A.WAIT.read(s.agent.dir), 3, "an empty list")
    _finish(s, t)


def test_a_queued_message_whose_turn_cannot_start_is_shown_with_the_reason(A, monkeypatch):
    s, t = _busy(A)
    s.send("second")
    real = A.Path.resolve

    def away(self, strict=False):
        if str(self) == str(s.workdir):
            raise OSError(errno.EHOSTDOWN, "Host is down")
        return real(self, strict)
    monkeypatch.setattr(A.Path, "resolve", away)
    t.release(0)
    wait_for(lambda: "second" in _users(s) and s.state == "idle", what="the message in the chat")
    assert [e["text"] for e in s.events if e["type"] == "error"][-1].startswith("This message could not run: ")
    assert not A.WAIT.read(s.agent.dir)


def test_a_server_that_answers_is_there_whatever_the_lock_says(tmp_path, monkeypatch):
    """A disk that only pretends to lock, or a lock file somebody deleted, does not give two apps on the same chats."""
    import errno
    import socket

    from meshpool_harness.ui import instance as I
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setattr(I, "_HELD", [])
    s = socket.create_server(("127.0.0.1", 0))
    port, other = s.getsockname()[1], subprocess.Popen(["sleep", "60"])
    try:
        (tmp_path / "ui.lock").write_text(json.dumps({"pid": other.pid, "port": port, "held": True}))
        assert I.claim(0) == {"pid": other.pid, "port": port, "held": True}
        s.close()
        assert I.claim(0) is None                                   # nobody answers there: left over from a crash
    finally:
        s.close(), other.kill(), other.wait()
        I.release()
    assert "cannot lock files" in I.cannot_start_text(OSError(errno.ENOLCK, "No locks available"))


def test_the_reason_a_message_could_not_run_is_plain_before_any_cut(A, monkeypatch):
    s, t = _busy(A)
    s.send("second")
    key, real = "zq7-Kd93mmAx81_tt04", A.Path.resolve
    monkeypatch.setitem(s.harness, "type", "acp")
    monkeypatch.setitem(s.harness, "env", {"CUSTOM_API_KEY": key})

    def away(self, strict=False):
        if str(self) == str(s.workdir):
            raise OSError(errno.EHOSTDOWN, "HTTP 500: " + "x" * 1969 + " " + key)
        return real(self, strict)
    monkeypatch.setattr(A.Path, "resolve", away)
    t.release(0)
    wait_for(lambda: any(e["type"] == "error" for e in s.events) and s.state == "idle", what="the reason in the chat")
    said = [e for e in s.events if e["type"] == "error"][-1]
    assert "HTTP 500: xxx" in str(said) and key[:7] not in str(said)
