"""How Stop ends the command a step waits for: it asks first, so a program that saves its work when it is asked to end does that;
one that keeps starting more is ended all the same; an editor that the turn opened in the background stays open whole, and the chat
names it; and the next message, sent at once, keeps its own request to the model. Real sessions and real processes; only programs these tests started are ended."""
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
needs_x = pytest.mark.skipif(not sys.platform.startswith("linux") or not all(map(shutil.which, ("Xvfb", "xterm", "nano"))),
                             reason="needs Linux with Xvfb, xterm and nano")


@pytest.fixture
def screen(monkeypatch):
    """A screen of this test's own, one for each worker: DISPLAY in the environment."""
    name = f":{os.getpid() % 900 + 100}"
    x = subprocess.Popen(["Xvfb", name, "-screen", "0", "800x600x24", "-noreset"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for(lambda: os.path.exists(f"/tmp/.X11-unix/X{name[1:]}") or x.poll() is not None, 20, "the screen")
    assert x.poll() is None, f"screen {name} is taken"
    monkeypatch.setenv("DISPLAY", name)
    yield name
    x.terminate()                                              # (it takes its files in /tmp along)
    x.wait()


def _said_of(s, *kinds):
    return [str(e.get("text")) for e in s.events if e.get("type") in (kinds or ("status",))]


@NOW
def test_a_program_is_asked_first_and_can_save(chat, tmp_path, ended, now):  # noqa: F811
    f, saved, code = tmp_path / "pids", tmp_path / "saved", tmp_path / "plan.py"
    ended(f)
    code.write_text(SAVES.format(saved=str(saved), f=str(f)))
    s = chat()
    _one_command(s, "bash", f"'{sys.executable}' '{code}'")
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
    f = tmp_path / "window"
    ended(f)
    s = chat()
    run = EDITOR.format(f=f)
    _one_command(s, "bash_start" if how == "in the background" else "bash", f"nohup {run} >/dev/null 2>&1 & echo opened" if how == "left behind" else run)
    s.send("Open notes.txt for me, then check it")
    window = _pids(f, 2)
    time.sleep(1)
    s.stop(now=now)
    idle(s, READY)
    wait_for(lambda: any(str(window[0]) in t for t in _said_of(s)), 10, "the line that names the window")
    time.sleep(1.5)
    assert all(map(_running, window)), "the terminal window or the editor in it was ended"
    line, = [t for t in _said_of(s) if str(window[0]) in t]
    assert line.startswith("Still running in the background: ")


@pytest.mark.skipif(not (sys.platform.startswith("linux") and shutil.which("soffice") and shutil.which("Xvfb")), reason="needs LibreOffice and Xvfb on Linux")
@NOW
@pytest.mark.parametrize("session", ["", "setsid "], ids=["nohup", "a session of its own"])
def test_a_libreoffice_the_turn_opened_stays_open_whole(chat, tmp_path, ended, screen, monkeypatch, session, now):  # noqa: F811
    """It is several programs: the one that starts it owns no window, and when that one ended the window went with it. The second:
    the command that opened it still runs."""
    import psutil
    f, doc = tmp_path / "pids", tmp_path / "Board notes.txt"
    ended(f)
    doc.write_text("Notes for the board\n")
    s = chat()
    _one_command(s, "bash", f"{session}nohup soffice '-env:UserInstallation=file://{tmp_path}/profile' --norestore --writer '{doc}' >/dev/null 2>&1 & "
                            f"echo opened{'; sleep 60' if session else ''}")
    s.send("Open the board notes for me, then check the figures in it")

    def office():
        runs = {p.info["pid"]: p.info["cmdline"][0] for p in psutil.process_iter(["pid", "cmdline"]) if f"{tmp_path}/profile" in " ".join(p.info["cmdline"] or [])}
        out = [p for p, name in runs.items() if not name.endswith("bash")]
        f.write_text(" ".join(map(str, out)))
        return out if any("soffice.bin" in name for name in runs.values()) else []
    still = lambda: (a := office()) and (time.sleep(3), office())[1] == a      # noqa: E731 - in a new profile it starts itself once more
    wait_for(still, 60, "LibreOffice to be there for good")
    there = office()
    s.stop(now=now)
    idle(s, READY)
    wait_for(lambda: any(all(str(p) in t for p in there) for t in _said_of(s)), 10, "the line that names it")
    time.sleep(2)
    assert there and all(map(_running, there)), "LibreOffice went with Stop"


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


@NOW
def test_a_program_that_keeps_starting_more(chat, tmp_path, ended, now):  # noqa: F811
    f = tmp_path / "pids"
    ended(f)
    s = chat()
    _one_command(s, "bash", f"trap '' TERM; echo $$ >> \"{f}\"; for i in $(seq 1 150); do sh -c 'echo $$ >> \"{f}\"; exec sleep 300' & sleep 0.05; done; sleep 300")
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
    _one_command(s, "bash", f"sh -c 'trap \"\" TERM; echo $$ > \"{f}\"; while :; do sleep 0.2; done'; true")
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
