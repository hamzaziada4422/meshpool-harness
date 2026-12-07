"""Plan I: a silent command that burns a core is called hung, one that uses none is called idle (core/hang.py), in
exec_command sessions and on the bash timeout. No network. Real processes are killed at the end of every test."""
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.core import hang as H  # noqa: E402
from meshpool_harness.core import tools as T  # noqa: E402


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("MH_SANDBOX", "off")
    monkeypatch.setenv("MH_EXEC_MIN_S", "1")
    monkeypatch.setenv("MH_HANG_QUIET_S", "1")
    monkeypatch.setenv("MH_HANG_CPU_FRAC", "0.3")             # a loaded test machine gives a busy loop less than a core
    for var in ("MH_EXEC_SESSIONS", "MH_HANG_NOTE"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    w = T.Workspace(str(root), str(root / ".run"))
    yield w
    pids = [x["p"] for x in w._xs().values()]
    T._kill_sessions(w._xs())
    for p in pids:
        p.wait(10)
        assert p.poll() is not None


# ---- HangWatch with an injected clock and fake samples

def _watch(cpu_at, quiet=100.0):
    clock = {"t": 0.0}
    w = H.HangWatch(1, quiet_s=quiet, cpu_frac=0.9, sampler=lambda: {"cpu": cpu_at(clock["t"])}, now=0.0)

    def at(t):
        clock["t"] = t
        return w.check(t)
    return w, at


def test_silent_and_busy_is_hung():
    w, at = _watch(lambda t: t * 1.0)
    for t in range(0, 100, 5):
        assert at(t) == ""                       # not silent long enough yet
    assert at(100) == "hung"


def test_silent_and_sleeping_is_idle():
    w, at = _watch(lambda t: 0.01)
    for t in range(0, 100, 5):
        at(t)
    assert at(100) == "idle"


def test_busy_with_output_is_never_flagged():
    w, at = _watch(lambda t: t * 1.0)
    for t in range(0, 300, 5):
        if t % 20 == 0:
            w.output(t)
        assert at(t) == ""


def test_a_short_quiet_is_not_flagged():
    w, at = _watch(lambda t: t * 1.0, quiet=100.0)
    for t in range(0, 60, 5):
        assert at(t) == ""


def test_half_a_core_is_neither():
    w, at = _watch(lambda t: t * 0.5)
    for t in range(0, 100, 5):
        at(t)
    assert at(100) == ""


def test_output_resets_the_window():
    w, at = _watch(lambda t: t * 1.0)
    for t in range(0, 95, 5):
        at(t)
    w.output(95.0)
    assert at(100) == ""
    assert at(150) == ""
    assert at(200) == "hung"


def test_sample_reads_this_process_tree():
    s = H.sample(os.getpid())
    assert s and s["cpu"] >= 0
    assert H.sample(2 ** 22 + 12345) == {}


def test_proc_fallback_reads_this_process():
    got = H._proc_tree_cpu(os.getpid())
    assert (got is not None) == os.path.isdir("/proc")


# ---- real commands

def _poll(ws, sid, want, first="", deadline_s=15.0):
    """The start result, then write_stdin polls, until a result carries `want` (a regex) or the deadline passes.
    The note rides on whichever result sees it first, once."""
    end = time.time() + deadline_s
    out = first
    while not re.search(want, out) and time.time() < end:
        out = ws.write_stdin(sid, "", yield_time_ms=1000)
        if "Process exited" in out:
            break
    return out


def _start(ws, cmd):
    out = ws.exec_command(cmd, yield_time_ms=1000)
    sid = T.exec_session_id(out)
    assert sid is not None, out
    return sid, out


def test_a_busy_loop_session_gets_the_hung_note_with_its_pid(ws):
    sid, first = _start(ws, 'python3 -c "while True: pass"')
    out = _poll(ws, sid, r"looks hung", first)
    pid = ws._xs()[sid]["p"].pid
    assert "[meshpool] No output for" in out and "looks hung" in out and f"pid {pid}" in out
    again = ws.write_stdin(sid, "", yield_time_ms=1000)
    assert "looks hung" not in again                       # once per session


def test_a_sleeping_session_gets_the_idle_note(ws):
    sid, first = _start(ws, "sleep 30")
    out = _poll(ws, sid, r"no CPU use", first)
    assert "[meshpool] No output and no CPU use for" in out and "waiting on something" in out


def test_a_chatty_session_gets_no_note(ws):
    sid, first = _start(ws, 'python3 -u -c "import time\nwhile True:\n    print(1)\n    time.sleep(0.2)"')
    assert "[meshpool]" not in first
    for _ in range(4):
        out = ws.write_stdin(sid, "", yield_time_ms=1000)
        assert "[meshpool]" not in out


def test_the_switch_turns_the_note_off(ws, monkeypatch):
    monkeypatch.setenv("MH_HANG_NOTE", "0")
    sid, first = _start(ws, 'python3 -c "while True: pass"')
    assert "[meshpool]" not in first
    for _ in range(4):
        assert "[meshpool]" not in ws.write_stdin(sid, "", yield_time_ms=1000)


def test_bash_timeout_carries_the_hung_line(ws):
    out = ws.bash('python3 -c "while True: pass"', timeout_s=3)
    assert "[timed out after 3s]" in out
    assert "looks hung" in out


def test_bash_timeout_of_a_sleep_carries_the_idle_line(ws):
    out = ws.bash("sleep 30", timeout_s=3)
    assert "[timed out after 3s]" in out and "no CPU use" in out


def test_bash_timeout_without_the_switch_is_the_old_message(ws, monkeypatch):
    monkeypatch.setenv("MH_HANG_NOTE", "0")
    out = ws.bash("sleep 30", timeout_s=2)
    assert "[timed out after 2s]" in out and "[meshpool]" not in out


def test_a_quick_command_is_unchanged(ws):
    assert "ok" in ws.bash("echo ok", timeout_s=5)
