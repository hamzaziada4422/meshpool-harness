"""Stop leaves a program that a command put in the background, and the chat names it, also one that is harder to find than a child of
the command: one with a temporary folder of its own, one with an emptied environment."""
import os
import signal

import pytest

from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import READY, _call, _gone, _pids, _running, _said, chat, posix  # noqa: F401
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
def test_a_program_the_command_left_running_goes_on_and_is_named(chat, tmp_path, way, now):  # noqa: F811
    s, pids = _start(chat, tmp_path, way)
    assert all(map(_running, pids))
    s.stop(now=now)
    try:
        idle(s, READY)
        wait_for(lambda: any(str(pids[0]) in str(e.get("text")) for e in _said(s, "status")), 10, "the line that names it")
        assert all(map(_running, pids))
    finally:
        for p in pids:
            if _running(p):
                os.kill(p, signal.SIGKILL)


def test_a_program_of_an_earlier_turn_goes_on_after_stop(chat, tmp_path):  # noqa: F811
    """The preview server the person asked for an hour ago is not part of the turn they stop now."""
    f, g = tmp_path / "server", tmp_path / "script"
    run = "sh -c 'echo $$ >> \"{f}\"; exec sleep 300' >/dev/null 2>&1 & echo started"
    s = chat(("bash", {"command": run.format(f=f)}), ("bash", {"command": run.format(f=g) + "; sleep 30"}))
    s.send("Start the server")
    wait_for(lambda: _said(s, "turn_end") and s.state == "idle", 20, "the first turn")
    server = _pids(f, 1)
    s.send("Start the script")
    mine = _pids(g, 1)
    s.stop()
    try:
        idle(s, READY)
        assert _gone(mine) == [] and all(map(_running, server))
    finally:
        for p in [*server, *mine]:
            if _running(p):
                os.kill(p, signal.SIGKILL)


def test_a_message_sent_into_the_work_says_nothing_of_it(chat, tmp_path):  # noqa: F811
    s, pids = _start(chat, tmp_path, "plain setsid")
    s.stop(programs=False)                                     # what sending a message into a running turn does
    try:
        idle(s, READY)
        assert _gone(pids, 3) == pids and not [e for e in _said(s, "status") if str(pids[0]) in e["text"]]
    finally:
        os.kill(pids[0], signal.SIGKILL)
