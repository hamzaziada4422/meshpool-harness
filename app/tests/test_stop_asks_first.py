"""How Stop ends a program: it asks first, so a program that saves its work when it is asked to end does that; a window the person may be
typing in stays open, and the chat names it; one that keeps starting more is ended all the same; and the next message, sent at
once, keeps its own request to the model. Real sessions and real processes; only programs these tests started are ended."""
import ctypes.util
import os
import shutil
import signal
import sys
import time

import pytest

from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import READY, _call, _gone, _last_user, _pids, _running, chat, posix  # noqa: F401
from test_stop_other_programs import _one_command, ended  # noqa: F401
from test_ws09_turns import A, idle, mk, wait_for  # noqa: F401

pytestmark = posix
NOW = pytest.mark.parametrize("now", [True, False], ids=["Stop now", "Stop"])
SAVES = ("import os, signal, sys, time\nsignal.signal(signal.SIGTERM, lambda *a: (time.sleep(0.3), open({saved!r}, 'w').write('unsaved work'), sys.exit(0)))\n"
         "open({f!r}, 'w').write(str(os.getpid()))\ntime.sleep(300)\n")
WINDOW = "import ctypes, ctypes.util, os, time\nctypes.CDLL(ctypes.util.find_library('X11'))\nopen({f!r}, 'w').write(str(os.getpid()))\ntime.sleep(300)\n"
needs_x = pytest.mark.skipif(not sys.platform.startswith("linux") or not ctypes.util.find_library("X11"), reason="needs Linux and libX11")


def _said_of(s, *kinds):
    return [str(e.get("text")) for e in s.events if e.get("type") in (kinds or ("status",))]


@NOW
@pytest.mark.parametrize("how", ["left behind", "in the background", "while it runs"])
def test_a_program_is_asked_first_and_can_save(chat, tmp_path, ended, how, now):  # noqa: F811
    f, saved, code = tmp_path / "pids", tmp_path / "saved", tmp_path / "plan.py"
    ended(f)
    code.write_text(SAVES.format(saved=str(saved), f=str(f)))
    s = chat()
    run = f"'{sys.executable}' '{code}'"
    _one_command(s, "bash_start" if how == "in the background" else "bash",
                 f"setsid nohup {run} >/dev/null 2>&1 & echo opened" if how == "left behind" else run)
    s.send("Open the plan for me and then write the summary")
    pids = _pids(f, 1)
    time.sleep(0.3)
    s.stop(now=now)
    idle(s, READY)
    assert _gone(pids) == [] and saved.exists(), "it was ended before it could save"


@needs_x
@NOW
@pytest.mark.parametrize("how", ["left behind", "in the background", "while it runs"])
def test_a_window_the_person_may_be_typing_in_stays_open(chat, tmp_path, ended, how, now):  # noqa: F811
    """"Open it for me": the turn opens notes.txt, the person types in it, then presses Stop. What they typed was gone."""
    f, g, code = tmp_path / "window", tmp_path / "script", tmp_path / "notes.py"
    ended(f), ended(g)
    code.write_text(WINDOW.format(f=str(f)))
    s = chat()
    run, other = f"env DISPLAY=:77 '{sys.executable}' '{code}'", f"setsid sh -c 'echo $$ > \"{g}\"; exec sleep 300' >/dev/null 2>&1 & "
    _one_command(s, "bash_start" if how == "in the background" else "bash",
                 other + (f"nohup {run} >/dev/null 2>&1 & echo opened" if how == "left behind" else run))
    s.send("Open notes.txt for me, then check it")
    window, script = _pids(f, 1), _pids(g, 1)
    time.sleep(0.3)
    s.stop(now=now)
    idle(s, READY)
    assert _gone(script) == [], "a script it left behind runs on"
    wait_for(lambda: any(str(window[0]) in t for t in _said_of(s)), 10, "the line that names the window")
    assert _running(window[0]), "the window was closed with what was typed in it"
    line, = [t for t in _said_of(s) if str(window[0]) in t]
    assert line.startswith("Left open, because you may be working in it: ") and str(script[0]) not in line


@needs_x
@pytest.mark.parametrize("env, args", [("DISPLAY=:77", " --headless"), ("DISPLAY=", "")], ids=["headless", "no screen"])
def test_a_program_that_only_can_draw_is_no_window(chat, tmp_path, ended, env, args):  # noqa: F811
    f, code = tmp_path / "pids", tmp_path / "draw.py"
    ended(f)
    code.write_text(WINDOW.format(f=str(f)))
    s = chat()
    _one_command(s, "bash", f"{env} nohup '{sys.executable}' '{code}'{args} >/dev/null 2>&1 & echo started")
    s.send("Draw the page")
    pids = _pids(f, 1)
    s.stop()
    idle(s, READY)
    assert _gone(pids) == []


@pytest.mark.skipif(not all(map(shutil.which, ("Xvfb", "xterm", "nano"))), reason="needs Xvfb, xterm and nano")
def test_an_editor_in_a_terminal_window_stays_open_whole(chat, tmp_path, ended):  # noqa: F811
    import subprocess
    screen = f":{os.getpid() % 900 + 100}"
    x = subprocess.Popen(["Xvfb", screen, "-screen", "0", "800x600x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    f = tmp_path / "pids"
    ended(f)
    try:
        time.sleep(1)
        s = chat()
        _one_command(s, "bash", f"DISPLAY={screen} nohup xterm -e sh -c 'echo $PPID $$ > \"{f}\"; nano notes.txt; true' >/dev/null 2>&1 & echo opened")
        s.send("Open notes.txt for me")
        pids = _pids(f, 2)
        time.sleep(1)
        s.stop()
        idle(s, READY)
        time.sleep(2.5)
        assert all(map(_running, pids)), "the terminal window or the editor in it was ended"
    finally:
        x.kill()
        x.wait()


@NOW
def test_a_program_that_keeps_starting_more(chat, tmp_path, ended, now):  # noqa: F811
    f = tmp_path / "pids"
    ended(f)
    s = chat()
    _one_command(s, "bash", f"setsid nohup sh -c 'echo $$ >> \"{f}\"; for i in $(seq 1 150); do setsid sh -c \"echo \\$\\$ >> \\\"{f}\\\"; "
                            "exec sleep 300\" & sleep 0.05; done; sleep 300' >/dev/null 2>&1 & echo started")
    s.send("Start it")
    _pids(f, 20)
    s.stop(now=now)
    idle(s, READY)
    _gone(_pids(f, 1))
    time.sleep(1)
    assert [p for p in _pids(f, 1) if _running(p)] == [], _said_of(s)


@NOW
def test_one_that_does_not_end_when_asked_is_ended(chat, tmp_path, ended, now):  # noqa: F811
    f = tmp_path / "pids"
    ended(f)
    s = chat()
    _one_command(s, "bash", f"nohup sh -c 'trap \"\" TERM; echo $$ > \"{f}\"; while :; do sleep 0.2; done' >/dev/null 2>&1 & echo started")
    s.send("Start it")
    pids = _pids(f, 1)
    s.stop(now=now)
    idle(s, READY)
    assert _gone(pids) == []


@NOW
@pytest.mark.parametrize("wait", [True, False], ids=["when the chat is ready", "at once"])
def test_the_next_message_keeps_its_request(chat, tmp_path, now, wait):  # noqa: F811
    """What ends the programs after a Stop also closed the open request to the model: by then that was the next message's, and it
    was cut in the middle and sent again."""
    s = chat()

    def script(n, h):
        h.headers_out()
        if "Capital?" in _last_user(s.srv, n):
            for k in range(12):                                # a model that writes slowly, for 3 s
                time.sleep(0.25)
                h.say(f"w{k} ")
            return h.end()
        return _call(h, "bash", {"command": "sleep 60"}, cid=f"c{n}")
    s.srv.script = script
    s.send("Start it")
    wait_for(lambda: len(s.srv.asked) == 1, 30, "the first request")
    time.sleep(1)
    s.stop(now=now)
    if wait:
        idle(s, READY)
    s.send("Capital?")
    wait_for(lambda: any("Capital?" in _last_user(s.srv, i) for i in range(len(s.srv.asked))), 20, "the next request")
    idle(s, 30)
    assert sum("Capital?" in _last_user(s.srv, i) for i in range(len(s.srv.asked))) == 1, "its request was cut and sent again"
    assert not _said_of(s, "error")


@pytest.mark.parametrize("late", [False, True], ids=["its number is set", "its shell was gone before that"])
def test_the_number_of_a_command_goes_along_everywhere(tmp_path, late):
    """A busy computer: the shell has started its program and ended before the app gave it the number. Then the mark says it."""
    import subprocess

    from meshpool_harness import proctree as P
    kw = P.mark_kw(str(tmp_path))
    p = subprocess.Popen(["bash", "-c", "env -i /bin/sleep 20 & exec env -i /bin/sleep 20"], start_new_session=True, **kw)
    late or P.number(p, kw)
    P.unmark(kw)
    try:
        time.sleep(0.5)
        mine, unsure = P.started_in(str(tmp_path), time.time() - 5)
        assert len(mine) == 2 and not unsure and P.started_in(str(tmp_path), time.time() + 5) == ([], [])
        assert P.started_in(str(tmp_path / "other"), 0) == ([], [])
        assert not P._HELD and (not sys.platform.startswith("linux") or not list(tmp_path.iterdir()))
    finally:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
