"""Stop, and programs that are harder to find than a child of the command: one with a temporary folder of its own, one with an
emptied environment, and an ordinary Stop (not Stop now) after which nobody presses anything more."""
import os
import signal

import pytest

from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import READY, _call, _gone, _pids, _running, chat, posix  # noqa: F401
from test_ws09_turns import A, idle, mk, wait_for  # noqa: F401

pytestmark = posix

KEEP = "setsid nohup sh -c 'echo $$ >> \"{f}\"; exec sleep 300' >/dev/null 2>&1 &"
WAYS = {
    "plain setsid": KEEP,
    "its own temporary folder": "export TMPDIR=$(mktemp -d); " + KEEP,
    "an emptied environment": "env -i PATH=\"$PATH\" " + KEEP,
}


def _start(chat, tmp_path, way):  # noqa: F811
    f = tmp_path / "pids"
    s = chat()
    cmd = WAYS[way].format(f=f) + " echo started"
    s.srv.script = lambda n, h: (h.headers_out(), _call(h, "bash", {"command": cmd}) if n == 0 else None)[-1]
    s.send("Start it")
    wait_for(lambda: len(s.srv.asked) == 2, 30, "the command to return")
    return s, _pids(f, 1)


@pytest.mark.parametrize("now", [True, False], ids=["Stop now", "Stop"])
@pytest.mark.parametrize("way", WAYS)
def test_a_program_the_command_left_running_ends_with_the_turn(chat, tmp_path, way, now):  # noqa: F811
    s, pids = _start(chat, tmp_path, way)
    assert all(map(_running, pids))
    s.stop(now=now)
    try:
        idle(s, READY)
        assert _gone(pids) == [], "the program of the stopped turn runs on"
    finally:
        for p in pids:
            if _running(p):
                os.kill(p, signal.SIGKILL)


@pytest.mark.parametrize("now", [True, False], ids=["Stop now", "Stop"])
@pytest.mark.parametrize("tool", ["bash", "bash_start"])
def test_a_program_in_the_background_of_the_same_turn(chat, tmp_path, tool, now):  # noqa: F811
    """`&` in a command, and meshpool's own way to start one in the background."""
    f = tmp_path / "pids"
    s = chat()
    cmd = f"sh -c 'echo $$ >> \"{f}\"; exec sleep 300' >/dev/null 2>&1" + (" & echo started" if tool == "bash" else "")
    s.srv.script = lambda n, h: (h.headers_out(), _call(h, tool, {"command": cmd}) if n == 0 else None)[-1]
    s.send("Start it")
    wait_for(lambda: len(s.srv.asked) == 2, 30, "the command to return")
    pids = _pids(f, 1)
    s.stop(now=now)
    try:
        idle(s, READY)
        assert _gone(pids) == [], "the program of the stopped turn runs on"
    finally:
        for p in pids:
            if _running(p):
                os.kill(p, signal.SIGKILL)


@pytest.mark.parametrize("now", [True, False], ids=["Stop now", "Stop"])
def test_nothing_writes_to_a_file_of_the_person_after_stop(chat, tmp_path, now):  # noqa: F811
    """What a program left behind costs: the file goes on changing while the page says the turn was stopped."""
    f, out = tmp_path / "pids", tmp_path / "Budget.csv"
    s = chat()
    cmd = f"sh -c 'echo $$ >> \"{f}\"; for i in $(seq 1 600); do echo \"row,$i\" >> \"{out}\"; sleep 0.2; done'"
    s.srv.script = lambda n, h: (h.headers_out(), _call(h, "bash_start", {"command": cmd}) if n == 0 else None)[-1]
    s.send("Start it")
    wait_for(lambda: len(s.srv.asked) == 2 and out.exists(), 30, "the program to write")
    pids = _pids(f, 1)
    s.stop(now=now)
    try:
        idle(s, READY)
        _gone(pids)
        was = out.read_text()
        wait_for(lambda: not _running(pids[0]) or out.read_text() != was, 10, "a look at the file")
        assert out.read_text() == was, "the file is still being written after Stop"
    finally:
        for p in pids:
            if _running(p):
                os.kill(p, signal.SIGKILL)
