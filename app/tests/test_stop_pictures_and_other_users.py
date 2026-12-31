"""Stop on a computer with a screen, and a command that starts something as another user. A program that can draw is not a window the
person types in: ImageMagick is linked with the same library, and went on writing its picture into the folder after "Stopped". Real
sessions and real processes; only programs these tests started are ended."""
import os
import shutil
import signal
import subprocess
import sys
import threading
import time

import pytest

from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import READY, _call, _gone, _pids, _running, chat, posix  # noqa: F401
from test_stop_other_programs import _one_command, ended  # noqa: F401
from test_ws09_turns import A, idle, mk, wait_for  # noqa: F401

pytestmark = posix
linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux")
NOW = pytest.mark.parametrize("now", [True, False], ids=["Stop now", "Stop"])


@linux
@pytest.mark.skipif(not shutil.which("convert"), reason="needs ImageMagick")
@NOW
@pytest.mark.parametrize("tool", ["bash", "bash_start"])
def test_a_long_picture_job_ends_with_stop_on_a_computer_with_a_screen(chat, tmp_path, ended, tool, now):  # noqa: F811
    f, out = tmp_path / "pids", tmp_path / "poster.png"
    ended(f)
    s = chat()
    _one_command(s, tool, f"export DISPLAY=:77; sh -c 'echo $$ > \"{f}\"; exec convert -size 2600x2600 plasma:fractal -blur 0x60 -blur 0x60 \"{out}\"'; echo done")
    s.send("Make the poster")
    pids = _pids(f, 1)
    time.sleep(1)
    s.stop(now=now)
    idle(s, READY)
    left = _gone(pids)
    assert left == [], ("it still makes the picture; the chat says", [str(e.get("text")) for e in s.events if e.get("type") == "status"][-1:])


@pytest.fixture
def another_user(monkeypatch):
    """What sudo starts belongs to another user: its limits can't be set. (Stand-in for the refusal; the programs are real.)"""
    import resource
    real, ours = resource.prlimit, []

    def prlimit(pid, *a):
        ours.append(pid)
        if pid != ours[0]:
            raise PermissionError(1, "Operation not permitted")
        return real(pid, *a)
    monkeypatch.setattr(resource, "prlimit", prlimit)
    return ours


@linux
def test_a_command_that_starts_something_as_another_user_is_not_held_up(tmp_path, another_user):
    """The shell was quicker than the app, as on a loaded computer: number() went round until that program ended."""
    from meshpool_harness import proctree as P
    kw = P.mark_kw(str(tmp_path))
    p = subprocess.Popen(["bash", "-c", "sleep 8 & sleep 8; true"], start_new_session=True, **kw)
    try:
        time.sleep(0.3)
        t = threading.Thread(target=P.number, args=(p, kw), daemon=True)
        t.start()
        t.join(3)
        assert not t.is_alive(), "it waits for the program to end"
    finally:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        t.join(5)
        P.unmark(kw)


@linux
def test_stop_while_a_command_runs_something_as_another_user(chat, tmp_path, ended, another_user, monkeypatch):  # noqa: F811
    from meshpool_harness import proctree as P
    f, real = tmp_path / "pids", P.number
    ended(f)
    monkeypatch.setattr(P, "number", lambda p, kw: (time.sleep(0.3), real(p, kw))[1])            # a loaded computer
    s = chat()
    _one_command(s, "bash", f"sh -c 'echo $$ > \"{f}\"; exec sleep 25' & sleep 25; true")
    s.send("Install it")
    pids = _pids(f, 1)
    time.sleep(1)
    s.stop()
    idle(s, READY)
    assert _gone(pids) == []
