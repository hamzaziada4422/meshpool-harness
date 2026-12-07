"""No idle sleep while a task runs: counted across chats, off with MH_KEEP_AWAKE=0."""
import sys

from meshpool_harness import awake as AW


def test_held_while_any_turn_runs(monkeypatch):
    started, stopped = [], []
    monkeypatch.setattr(AW, "_start", lambda: started.append(1))
    monkeypatch.setattr(AW, "_stop", lambda: stopped.append(1))
    monkeypatch.setattr(AW, "_count", 0)
    AW.hold(); AW.hold()
    assert started == [1] and AW.held()
    AW.release()
    assert stopped == [] and AW.held()
    AW.release(); AW.release()                          # an extra release never goes below zero
    assert stopped == [1] and not AW.held()


def test_off_by_setting(monkeypatch):
    monkeypatch.setenv("MH_KEEP_AWAKE", "0")
    monkeypatch.setattr(AW, "_count", 0)
    monkeypatch.setattr(AW, "_start", lambda: (_ for _ in ()).throw(AssertionError("started")))
    AW.hold()
    assert not AW.held()


def test_the_commands(monkeypatch):
    monkeypatch.setattr(AW.shutil, "which", lambda n: "/usr/bin/" + n)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert AW._command()[:2] == ["caffeinate", "-i"]
    monkeypatch.setattr(sys, "platform", "linux")
    assert AW._command()[0] == "systemd-inhibit" and "--what=idle:sleep" in AW._command()


def test_a_real_holder_starts_and_stops(monkeypatch):
    monkeypatch.setattr(AW, "_count", 0)
    monkeypatch.setattr(AW, "_gave_up", False)     # an earlier test's holder may have ended by itself (no D-Bus here)
    monkeypatch.setattr(AW, "_command", lambda: [sys.executable, "-c", "import time; time.sleep(60)"])
    monkeypatch.setattr(sys, "platform", "linux")
    AW.hold()
    p = AW._proc
    assert p is not None and p.poll() is None
    AW.release()
    assert p.poll() is not None and AW._proc is None


def test_quitting_ends_the_holder_and_what_it_started(monkeypatch, tmp_path):
    """systemd-inhibit runs `sleep infinity`: when the app quits mid-turn, the atexit hook ends both (its group)."""
    import os
    import time
    import pytest
    if os.name == "nt":
        pytest.skip("Windows holds the computer awake from a thread, not a process")
    monkeypatch.setattr(AW, "_count", 0)
    monkeypatch.setattr(AW, "_gave_up", False)
    f = tmp_path / "pid"
    code = ("import subprocess, sys, time\n"
            "q = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
            "open(sys.argv[1], 'w').write(str(q.pid)); time.sleep(120)\n")
    monkeypatch.setattr(AW, "_command", lambda: [sys.executable, "-c", code, str(f)])
    monkeypatch.setattr(sys, "platform", "linux")
    AW.hold()
    p = AW._proc
    end = time.time() + 10
    while not (f.exists() and f.read_text()) and time.time() < end:
        time.sleep(0.05)
    kid = int(f.read_text())
    AW._at_exit()
    assert p.poll() is not None and AW._proc is None and not AW.held()

    def gone():
        try:
            os.kill(kid, 0)
        except OSError:
            return True
        try:                                            # an orphan zombie waits for init: it is ended
            with open(f"/proc/{kid}/stat", "rb") as st:
                return st.read().rsplit(b")", 1)[1].split()[0] == b"Z"
        except OSError:
            return False
    end = time.time() + 10
    while not gone() and time.time() < end:
        time.sleep(0.05)
    assert gone(), "the holder's child outlived the app"


def test_the_quit_hook_is_registered_at_import(monkeypatch):
    import atexit
    import importlib
    seen = []
    monkeypatch.setattr(atexit, "register", lambda f, *a, **k: (seen.append(f.__name__), f)[1])
    importlib.reload(AW)
    assert "_at_exit" in seen
