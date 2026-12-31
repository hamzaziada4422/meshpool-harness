"""How Stop ends a program: it asks first, so a program that saves its work when it is asked to end does that; a program in the
background that has a window on the screen stays open, and the chat names it; one that keeps starting more is ended all the same; and the next message, sent at
once, keeps its own request to the model. Real sessions and real processes; only programs these tests started are ended."""
import ctypes.util
import os
import shutil
import signal
import subprocess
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
DRAWS = "import ctypes, ctypes.util, os, time\nx = ctypes.CDLL(ctypes.util.find_library('X11'))\n{more}\nopen({f!r}, 'w').write(str(os.getpid()))\ntime.sleep(300)\n"
needs_x = pytest.mark.skipif(not sys.platform.startswith("linux") or not ctypes.util.find_library("X11") or not all(map(shutil.which, ("Xvfb", "xterm", "nano"))),
                             reason="needs Linux with libX11, Xvfb, xterm and nano")


@pytest.fixture(params=["open", "with a cookie"])
def screen(tmp_path, monkeypatch, request):
    """A screen of this test's own, as the person's: DISPLAY in the environment. The second lets in only who has its cookie."""
    r, w = os.pipe()
    auth = []
    if request.param != "open":
        key, at = os.urandom(16), tmp_path / "the key"
        at.write_bytes(b"\xff\xff\0\0\0\0\0\x12MIT-MAGIC-COOKIE-1\0\x10" + key)
        monkeypatch.setenv("XAUTHORITY", str(at))
        auth = ["-auth", str(at)]
    x = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", "800x600x24", "-noreset", *auth], pass_fds=(w,), stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    os.close(w)
    with os.fdopen(r) as said:
        name = ":" + said.readline().strip()
    monkeypatch.setenv("DISPLAY", name)
    yield name
    x.terminate()                                              # (it takes its files in /tmp along)
    x.wait()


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


EDITOR = "xterm -e sh -c 'echo $PPID $$ > \"{f}\"; nano notes.txt; true'"


@needs_x
@NOW
@pytest.mark.parametrize("how", ["left behind", "in the background"])
def test_an_editor_the_turn_opened_stays_open_whole(chat, tmp_path, ended, screen, how, now):  # noqa: F811
    """"Open it for me": the turn opens notes.txt, the person types in it, then presses Stop. What they typed was gone."""
    f, g = tmp_path / "window", tmp_path / "script"
    ended(f), ended(g)
    s = chat()
    run, other = EDITOR.format(f=f), f"setsid sh -c 'echo $$ > \"{g}\"; exec sleep 300' >/dev/null 2>&1 & "
    _one_command(s, "bash_start" if how == "in the background" else "bash",
                 other + (f"nohup {run} >/dev/null 2>&1 & echo opened" if how == "left behind" else run))
    s.send("Open notes.txt for me, then check it")
    window, script = _pids(f, 2), _pids(g, 1)
    time.sleep(1)
    s.stop(now=now)
    idle(s, READY)
    assert _gone(script) == [], "a script it left behind runs on"
    wait_for(lambda: any(str(window[0]) in t for t in _said_of(s)), 10, "the line that names the window")
    time.sleep(1.5)
    assert all(map(_running, window)), "the terminal window or the editor in it was ended"
    line, = [t for t in _said_of(s) if str(window[0]) in t]
    assert line.startswith("Left open, because you may be working in it: ") and str(script[0]) not in line


@needs_x
@NOW
def test_the_command_a_step_waits_for_ends_also_with_a_window(chat, tmp_path, ended, screen, now):  # noqa: F811
    f = tmp_path / "window"
    ended(f)
    s = chat()
    _one_command(s, "bash", EDITOR.format(f=f))
    s.send("Show me the notes")
    pids = _pids(f, 2)
    time.sleep(1)
    s.stop(now=now)
    idle(s, READY)
    assert _gone(pids) == []


@needs_x
@NOW
@pytest.mark.parametrize("more", ["", "d = x.XOpenDisplay(None)", "x.XOpenDisplay.restype = ctypes.c_void_p; d = ctypes.c_void_p(x.XOpenDisplay(None)); "
                                  "x.XCreateSimpleWindow(d, x.XDefaultRootWindow(d), 0, 0, 9, 9, 0, 0, 0); x.XSync(d, 0)"],
                         ids=["can draw", "knows the screen", "a window it never shows"])
def test_a_program_that_shows_no_window_is_ended(chat, tmp_path, ended, screen, more, now):  # noqa: F811
    """ImageMagick, cairo and many others have the library of the screen loaded and show nothing."""
    f, code = tmp_path / "pids", tmp_path / "draw.py"
    ended(f)
    code.write_text(DRAWS.format(f=str(f), more=more))
    s = chat()
    _one_command(s, "bash", f"nohup '{sys.executable}' '{code}' >/dev/null 2>&1 & echo started")
    s.send("Draw the page")
    pids = _pids(f, 1)
    s.stop(now=now)
    idle(s, READY)
    assert _gone(pids) == [] and not any("Left open" in t for t in _said_of(s))


@needs_x
def test_a_minimized_window_is_one(screen):
    """A desktop takes a minimized window off the screen and keeps it in its list. (The list is written here: there is no desktop.)"""
    import psutil

    from meshpool_harness import proctree as P
    p = subprocess.Popen(["xterm", "-e", "sleep", "60"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    hide = ("import ctypes as c, ctypes.util as u, sys\nx = c.CDLL(u.find_library('X11')); x.XOpenDisplay.restype = c.c_void_p\n"
            "d = c.c_void_p(x.XOpenDisplay(None)); L = c.c_ulong; root = x.XDefaultRootWindow(d); a, b, k, n = L(), L(), c.POINTER(L)(), c.c_uint()\n"
            "x.XQueryTree(d, L(root), c.byref(a), c.byref(b), c.byref(k), c.byref(n)); w = (L * n.value)(*k[:n.value])\n"
            "[x.XUnmapWindow(d, L(i)) for i in w]\n"
            "sys.argv[1:] and x.XChangeProperty(d, L(root), L(x.XInternAtom(d, b'_NET_CLIENT_LIST', 0)), L(33), 32, 0, w, n.value)\nx.XSync(d, 0)\n")
    try:
        me = [psutil.Process(p.pid)]
        wait_for(lambda: p.pid in {k.pid for k in P.windows(me)}, 15, "its window")
        subprocess.run([sys.executable, "-c", hide], check=True, timeout=30)
        assert P.windows(me) == []
        subprocess.run([sys.executable, "-c", hide, "list"], check=True, timeout=30)
        assert p.pid in {k.pid for k in P.windows(me)}
    finally:
        p.kill()
        p.wait()


@needs_x
def test_a_window_on_a_screen_the_work_made_is_none_of_the_persons(monkeypatch):
    """A script that draws its pages in a browser on a hidden screen (xvfb-run)."""
    import psutil

    from meshpool_harness import proctree as P
    name = f":{os.getpid() % 900 + 100}"
    monkeypatch.setenv("DISPLAY", name)
    x = subprocess.Popen(["Xvfb", name, "-screen", "0", "800x600x24", "-noreset"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for(lambda: os.path.exists(f"/tmp/.X11-unix/X{name[1:]}"), 15, "the hidden screen")
    p = subprocess.Popen(["xterm", "-e", "sleep", "60"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for(lambda: P.windows([psutil.Process(p.pid)]), 15, "its window")
        assert P.windows([psutil.Process(p.pid), psutil.Process(x.pid)]) == []
    finally:
        for k in (p, x):
            k.terminate()
            k.wait()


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
