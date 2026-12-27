"""Audit 0.0.21 B4: MCP helper processes must not pile up.

The built-in web, tools and computer-use servers are one process for every chat, computer use is not started while it
cannot work, a closed server gets EOF before it is killed, and mcp_stdio.serve ends quietly on Ctrl+C or a closed pipe.
"""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

psutil = pytest.importorskip("psutil")
APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from meshpool_harness.agent import computer_mcp_server as CU  # noqa: E402
from meshpool_harness.agent import mcp as M  # noqa: E402

BUILTINS = {
    "meshpool-web": {"command": "python", "args": ["-m", "meshpool_harness.agent.web_mcp_server"]},
    "meshpool-tools": {"command": "python", "args": ["-m", "meshpool_harness.agent.demo_mcp_server"]},
    "computer-use": {"command": "python", "args": ["-m", "meshpool_harness.agent.computer_mcp_server"]},
}


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "mcp.json"))
    (tmp_path / "home").mkdir(exist_ok=True)
    (tmp_path / "mcp.json").write_text(json.dumps({"mcpServers": BUILTINS}), encoding="utf-8")
    yield
    M.stop_all()


def _is_server(c) -> bool:
    """An MCP server's process. Other children of this test process are not counted: under xdist a worker runs other
    tests first, and what they keep running (the kept LibreOffice, a shell) started or ended during this test."""
    try:
        return any("_mcp_server" in a for a in c.cmdline())
    except psutil.Error:
        return False


def _kids():
    """The servers' own processes. On Windows a hidden-console process also owns a conhost.exe (a small console
    host, not a second server) and a venv python.exe starts the real python.exe as its child: count each server once."""
    live = [c for c in psutil.Process().children(recursive=True) if c.is_running()
            and c.status() != psutil.STATUS_ZOMBIE and _is_server(c)]
    if os.name != "nt":
        return live
    out = []
    for c in live:
        try:
            if c.name().lower() == "conhost.exe":
                continue
            if c.name().lower().startswith("python") and c.parent() is not None \
                    and c.parent().name().lower().startswith("python") and c.parent().pid != os.getpid():
                continue                                  # the real interpreter under a venv launcher
        except psutil.Error:
            continue
        out.append(c)
    return out


def _ready(monkeypatch, ready: bool):
    st = {"platform": "macos", "supported": True, "ready": ready,
          "summary": "Computer use is ready on macOS." if ready else
          "Computer use needs attention on macOS: Screen Recording not allowed.",
          "items": [{"name": "Screen Recording", "ok": ready, "detail": "allowed" if ready else "not allowed",
                     "fix": ""}]}
    monkeypatch.setattr(CU, "computer_status", lambda platform=None: st)


def test_several_chats_in_several_folders_share_one_process_per_builtin(tmp_path, monkeypatch):
    _ready(monkeypatch, True)
    before = {k.pid for k in _kids()}                 # an earlier test's servers may still be closing: only new ones count here

    def ours():
        return [k for k in _kids() if k.pid not in before]
    chats = []
    for i in range(4):                                # four chats, each in a folder of its own
        d = tmp_path / f"f{i}"
        d.mkdir()
        chats.append(M.Manager(roots=[str(d)], chat=f"chat{i}").start(timeout=60, lazy=False))
    for m in chats:
        assert {s["name"]: s["status"] for s in m.status() if s["name"] in BUILTINS} == \
            {n: "connected" for n in BUILTINS}
        when = next(k for k in m.map if k.endswith("current_time"))
        assert not m.call(when, {})[1]
        check = next(k for k in m.map if k.endswith("computer_check"))
        assert not m.call(check, {})[1]
    live = M.live_processes()
    assert sorted(r["name"] for r in live) == sorted(BUILTINS), live     # three processes, not twelve
    assert len(ours()) == len(BUILTINS)
    for m in chats:
        m.close()
    deadline = time.time() + 10
    while time.time() < deadline and (M.live_processes() or ours()):
        time.sleep(0.2)
    assert M.live_processes() == []
    assert ours() == []                               # closed chats leave nothing behind


def test_project_stats_uses_the_calling_chats_folder(tmp_path, monkeypatch):
    _ready(monkeypatch, True)
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (b / "one.py").write_text("x = 1\n", encoding="utf-8")
    ma = M.Manager(roots=[str(a)], chat="a").start(timeout=60, lazy=False)
    mb = M.Manager(roots=[str(b)], chat="b").start(timeout=60, lazy=False)
    try:
        name = next(k for k in mb.map if k.endswith("project_stats"))
        out, failed = mb.call(name, {})
        assert not failed and str(b.resolve()) in out and ".py" in out     # the shared process, b's folder
    finally:
        ma.close()
        mb.close()


def test_computer_use_is_not_started_when_it_is_not_ready(tmp_path, monkeypatch):
    _ready(monkeypatch, False)
    before = len(_kids())
    chats = [M.Manager(roots=[str(tmp_path)], chat=f"c{i}").start(timeout=60, lazy=False) for i in range(3)]
    try:
        for m in chats:
            row = next(s for s in m.status() if s["name"] == "computer-use")
            assert row["status"] == "off" and "Screen Recording" in row["error"]
            assert not any("computer_check" in k for k in m.map)
        assert "computer-use" not in [r["name"] for r in M.live_processes()]
        assert len(_kids()) - before == 2             # web and tools only
    finally:
        for m in chats:
            m.close()
    # a server test from Settings still starts it, so the user sees what it says
    m = M.Manager(roots=[str(tmp_path)]).start(timeout=60, use_health=False)
    try:
        assert next(s for s in m.status() if s["name"] == "computer-use")["status"] == "connected"
    finally:
        m.close()


def test_closing_a_server_sends_eof_and_it_exits_cleanly(tmp_path):
    t = M._Stdio("meshpool-tools", BUILTINS["meshpool-tools"], tmp_path / "logs", [str(tmp_path)])
    t.request(1, "initialize", {}, 30)
    t.close()
    assert t.p.returncode == 0                        # it ended its read loop on EOF; not killed by a signal
    log = (tmp_path / "logs" / "meshpool-tools.log").read_text(encoding="utf-8", errors="replace")
    assert "Traceback" not in log and "KeyboardInterrupt" not in log


def _server():
    env = {**os.environ, "PYTHONPATH": str(APP)}
    return subprocess.Popen([sys.executable, "-m", "meshpool_harness.agent.demo_mcp_server"], cwd=str(APP),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)


def test_serve_exits_quietly_on_keyboard_interrupt():
    if os.name == "nt":
        pytest.skip("SIGINT to a child is a POSIX test")
    p = _server()
    p.stdin.write(b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n')
    p.stdin.flush()
    assert b'"id": 1' in p.stdout.readline()
    p.send_signal(signal.SIGINT)
    _, err = p.communicate(timeout=10)
    assert b"Traceback" not in err and b"KeyboardInterrupt" not in err, err.decode()
    assert p.returncode == 0


def test_ctrl_c_inside_a_thread_start_is_still_a_quiet_stop(monkeypatch):
    """The reply to a request can be written before Thread.start() returns, so Ctrl+C can land inside start(); Python
    then raises "release unlocked lock" from its lock code while handling it. serve treats that as the Ctrl+C."""
    import io
    import threading
    from meshpool_harness.agent import mcp_stdio as MS
    out = io.StringIO()
    monkeypatch.setattr(MS, "_protocol_streams", lambda: (iter(['{"jsonrpc":"2.0","id":1,"method":"ping"}\n']), out))

    def start(self):
        try:
            raise KeyboardInterrupt
        except KeyboardInterrupt:
            raise RuntimeError("release unlocked lock")
    monkeypatch.setattr(threading.Thread, "start", start)
    MS.serve("t", {})                                    # returns without raising

    def other(self):
        raise RuntimeError("something else")
    monkeypatch.setattr(threading.Thread, "start", other)
    with pytest.raises(RuntimeError):
        MS.serve("t", {})                                # any other RuntimeError still surfaces


def test_serve_exits_quietly_when_the_app_closed_the_reply_pipe():
    p = _server()
    p.stdout.close()                                  # the app went away: every reply hits a closed pipe
    p.stdin.write(b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n'
                  b'{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n')
    p.stdin.flush()
    time.sleep(0.5)
    p.stdin.close()
    p.wait(timeout=10)
    err = p.stderr.read()
    assert b"Traceback" not in err and b"BrokenPipeError" not in err, err.decode()
