"""The tree kill ends what a command started even after the command itself exited (its process group lives on), and
proctree.run's timeout ends the whole tree, not only the first process."""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

from meshpool_harness import proctree

posix = pytest.mark.skipif(os.name == "nt", reason="process groups are POSIX")

_GRANDCHILD = ("import subprocess, sys\n"
               "q = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
               "print(q.pid, flush=True)\n")


def _alive(pid: int) -> bool:
    try:
        import psutil
        try:
            return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False
    except ImportError:
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        try:
            with open(f"/proc/{pid}/stat", "rb") as f:
                return f.read().rsplit(b")", 1)[1].split()[0] != b"Z"
        except OSError:
            return True


def _gone(pid: int, wait: float = 10) -> bool:
    end = time.time() + wait
    while time.time() < end:
        if not _alive(pid):
            return True
        time.sleep(0.05)
    return False


def _shell_that_left_a_child(**kw):
    p = subprocess.Popen([sys.executable, "-c", _GRANDCHILD + "import time; time.sleep(%s)" % kw.pop("stay", 0)],
                         stdout=subprocess.PIPE, text=True, start_new_session=True, **kw)
    gpid = int(p.stdout.readline())
    return p, gpid


@posix
def test_tools_kill_tree_ends_the_grandchild_after_the_shell_exited():
    from meshpool_harness.core import tools as T
    p, gpid = _shell_that_left_a_child()
    try:
        p.wait(10)                                   # the shell is gone; its child runs on in the same group
        assert _alive(gpid)
        T._kill_tree(p)
        assert _gone(gpid), "the command the shell started survived"
    finally:
        proctree._killpg(p.pid, 9)


@posix
def test_kill_tree_ends_a_running_shell_and_its_child():
    p, gpid = _shell_that_left_a_child(stay=60)
    proctree.kill_tree(p)
    assert p.poll() is not None
    assert _gone(gpid)


@posix
def test_kill_tree_with_grace_ends_the_group():
    p, gpid = _shell_that_left_a_child(stay=60)
    t = time.time()
    proctree.kill_tree(p, grace=2)
    assert p.poll() is not None and _gone(gpid)
    assert time.time() - t < 8


def test_kill_tree_never_raises_on_odd_objects():
    proctree.kill_tree(None)

    class Done:
        pid = 2 ** 22 + 7

        def poll(self):
            return 0
    proctree.kill_tree(Done())


@posix
def test_run_timeout_kills_the_whole_tree():
    code = _GRANDCHILD + "import time; time.sleep(60)"
    t = time.time()
    with pytest.raises(subprocess.TimeoutExpired) as ei:
        proctree.run([sys.executable, "-c", code], timeout=2, capture_output=True, text=True)
    assert time.time() - t < 15
    out = ei.value.output or ""
    gpid = int(out.split()[0])
    assert _gone(gpid)


def test_run_returns_like_subprocess_run():
    r = proctree.run([sys.executable, "-c", "import sys; print('hi'); sys.stderr.write('e')"], timeout=30,
                     capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "hi" and r.stderr == "e"
    with pytest.raises(subprocess.CalledProcessError):
        proctree.run([sys.executable, "-c", "raise SystemExit(3)"], timeout=30, check=True)
    r = proctree.run([sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"], timeout=30,
                     input="abc", capture_output=True, text=True)
    assert r.stdout.strip() == "ABC"


LATE = "import sys, time; time.sleep(0.6); d = sys.stdin.buffer.read(); print(len(d), d[-3:].hex())"


@pytest.mark.parametrize("text", ["x" * 300_000, "عقد" * 50_000, b"y" * 300_000], ids=["text", "Arabic", "bytes"])
def test_input_of_any_size_reaches_a_program_that_reads_late(text):
    """In a turn, a hook that wasn't reading after 0.2 s got the first 64 KB and no end, and waited for its whole time limit."""
    kw = {} if isinstance(text, bytes) else {"text": True, "encoding": "utf-8"}
    raw = text if isinstance(text, bytes) else text.encode()
    mark = proctree.STOP.set(lambda: False)
    try:
        r = proctree.run([sys.executable, "-c", LATE], timeout=20, input=text, capture_output=True, **kw)
    finally:
        proctree.STOP.reset(mark)
    assert r.stdout.split() == (f"{len(raw)} {raw[-3:].hex()}".encode() if kw == {} else f"{len(raw)} {raw[-3:].hex()}").split()


def test_a_program_that_never_reads_its_input_ends_by_itself_and_with_stop():
    import threading
    stop = []
    mark = proctree.STOP.set(lambda: bool(stop))
    try:
        r = proctree.run([sys.executable, "-c", "print('no thanks')"], timeout=20, input="x" * 300_000, capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.strip() == "no thanks"
        threading.Timer(0.5, stop.append, [1]).start()
        with pytest.raises(proctree.Stopped):
            proctree.run([sys.executable, "-c", "import time; time.sleep(60)"], timeout=50, input="x" * 300_000, capture_output=True, text=True)
    finally:
        proctree.STOP.reset(mark)
    for t in threading.enumerate():
        if t.name == "proctree-input":
            t.join(5)
            assert not t.is_alive()


def test_mutate_run_uses_the_tree_kill(monkeypatch, tmp_path):
    from meshpool_harness.core import mutate
    seen = []
    real = proctree.kill_tree
    monkeypatch.setattr(proctree, "kill_tree", lambda p, **k: (seen.append(p.pid), real(p, **k)))
    assert mutate._run([[sys.executable, "-c", "import time; time.sleep(30)"]], str(tmp_path), 0.5) is None
    assert seen


def test_a_stand_in_process_with_pid_1_is_never_signalled(monkeypatch):
    """A test's fake Popen with pid 1 reached kill_tree at exit (core/tools' background list): the group signal went to
    init and ended the machine. Pids of 1 or less and non-integers are never signalled, nor their 'children' looked up;
    the object is still asked to stop itself."""
    from meshpool_harness import proctree
    sent = []
    monkeypatch.setattr(proctree.os, "killpg", lambda pg, sig: sent.append(("killpg", pg, sig)))
    monkeypatch.setattr(proctree.os, "kill", lambda pid, sig: sent.append(("kill", pid, sig)))
    monkeypatch.setattr(proctree, "_descendants", lambda pid: sent.append(("descendants", pid)) or [])

    class Fake:
        def __init__(self, pid):
            self.pid, self.killed = pid, False

        def poll(self):
            return None

        def kill(self):
            self.killed = True

        def wait(self, timeout=None):
            return 0
    for pid in (1, 0, -5, True, "7", None):
        f = Fake(pid)
        proctree.kill_tree(f, grace=0.2)
        assert f.killed
    assert sent == []
    assert proctree._killpg(1, 9) is False and sent == []
