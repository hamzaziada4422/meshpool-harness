"""Crash diagnostics (A6): a native crash or an uncaught exception leaves a report in runs/crash.log, the app log's lock
is reentrant, and an update's os._exit first runs the cleanup a normal exit would (atexit: MCP servers, office jobs,
LibreOffice, background commands)."""
from __future__ import annotations

import inspect
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import logfiles

APP = Path(__file__).resolve().parents[1]


def _py(code: str, timeout: float = 60) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONPATH=str(APP))
    env.pop("PYTHONFAULTHANDLER", None)
    return subprocess.run([sys.executable, "-c", textwrap.dedent(code)], capture_output=True, text=True,
                          timeout=timeout, env=env, cwd=str(APP))


def test_a_native_crash_writes_every_threads_stack_to_crash_log(tmp_path):
    r = _py(f"""
        import faulthandler, threading, time
        from meshpool_harness import logfiles
        p = logfiles.install_crash_handlers({str(tmp_path)!r})
        assert p is not None and faulthandler.is_enabled()
        assert logfiles.install_crash_handlers({str(tmp_path)!r}) == p      # a second call changes nothing
        threading.Thread(target=time.sleep, args=(30,), name="agent-worker", daemon=True).start()
        time.sleep(0.2)
        faulthandler._sigsegv()
    """)
    assert r.returncode != 0
    log = (tmp_path / "crash.log").read_text(encoding="utf-8")
    assert "started" in log and "Segmentation fault" in log, log
    assert log.count("Thread 0x") + log.count("Current thread 0x") >= 2, log      # all threads, not just one


def test_uncaught_exceptions_in_threads_and_the_main_thread_are_logged(tmp_path):
    r = _py(f"""
        import threading
        from meshpool_harness import logfiles
        logfiles.install_crash_handlers({str(tmp_path)!r})
        def boom():
            raise RuntimeError("worker went wrong")
        t = threading.Thread(target=boom, name="office-pump")
        t.start(); t.join()
        raise ValueError("main went wrong")
    """)
    assert r.returncode == 1
    log = (tmp_path / "crash.log").read_text(encoding="utf-8")
    assert "uncaught exception in thread office-pump" in log and "RuntimeError: worker went wrong" in log, log
    assert "uncaught exception in main thread" in log and "ValueError: main went wrong" in log, log
    assert "RuntimeError: worker went wrong" in r.stderr and "ValueError: main went wrong" in r.stderr  # still on stderr


def test_a_big_crash_log_is_moved_aside_at_start(tmp_path, monkeypatch):
    (tmp_path / "crash.log").write_text("x" * 100)
    r = _py(f"""
        from meshpool_harness import logfiles
        logfiles.CRASH_MAX = 50
        logfiles.install_crash_handlers({str(tmp_path)!r})
    """)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "crash.log.1").read_text() == "x" * 100
    assert "started" in (tmp_path / "crash.log").read_text()


def test_the_app_and_the_server_entry_install_the_handlers(monkeypatch, tmp_path):
    from meshpool_harness.ui import desktop as D
    src = inspect.getsource(D.run)
    assert src.index("install_crash_handlers(C.runs_dir())") < src.index("_mac_environment()")    # early in start
    from meshpool_harness import cli
    from meshpool_harness.ui import server as SV
    seen = []
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path))
    monkeypatch.setattr(logfiles, "install_crash_handlers", lambda folder: seen.append(("crash", Path(folder))))
    monkeypatch.setattr(SV, "serve", lambda port, open_browser=True: seen.append(("serve", port)) or 0)
    assert cli._main(["ui", "--port", "8799", "--no-browser"]) == 0
    assert seen == [("crash", tmp_path), ("serve", 8799)]


def test_rotating_file_lock_is_reentrant(tmp_path):
    """sys.stderr is the app log: an error inside its emit() is reported by logging to sys.stderr, the same file, on
    the same thread. That must not deadlock."""
    f = logfiles.RotatingFile(tmp_path / "app.log")
    real, nested = f._h.emit, []

    def emit(record):
        if not nested:
            nested.append(1)
            f.write("reported from inside emit\n")       # what logging.Handler.handleError does via sys.stderr
        real(record)
    f._h.emit = emit
    th = threading.Thread(target=f.write, args=("first line\n",), daemon=True)
    th.start()
    th.join(5)
    assert not th.is_alive(), "RotatingFile deadlocked on a nested write"
    f.flush()
    text = (tmp_path / "app.log").read_text()
    assert "reported from inside emit" in text and "first line" in text
    f.close()


# ---------------------------------------------------------------- os._exit for updates runs the exit cleanup first
def test_run_exit_cleanup_runs_the_atexit_handlers_before_os_exit(tmp_path):
    mark = tmp_path / "ran"
    r = _py(f"""
        import atexit, os
        from meshpool_harness import updater as U
        atexit.register(lambda: open({str(mark)!r}, "w").write("children ended"))
        assert U.run_exit_cleanup() is True
        os._exit(0)
    """)
    assert r.returncode == 0, r.stderr
    assert mark.read_text() == "children ended"


def test_run_exit_cleanup_is_bounded_when_a_handler_hangs():
    r = _py("""
        import atexit, os, time
        from meshpool_harness import updater as U
        atexit.register(lambda: time.sleep(60))
        t0 = time.monotonic()
        ok = U.run_exit_cleanup(0.5)
        print("took", round(time.monotonic() - t0, 2), ok, flush=True)   # os._exit skips the stdout flush
        os._exit(0)
    """)
    took, ok = r.stdout.split()[1:3]
    assert float(took) < 5 and ok == "False", r.stdout + r.stderr


def test_finish_quit_runs_the_hooks_then_the_cleanup_then_exits(monkeypatch):
    from meshpool_harness import autoupdate as AU
    from meshpool_harness import updater as U
    order = []
    monkeypatch.setattr(U, "run_exit_cleanup", lambda: order.append("atexit"))
    monkeypatch.setattr(AU.os, "_exit", lambda code: order.append(("exit", code)))
    monkeypatch.setattr(AU.time, "sleep", lambda s: None)
    AU.finish_quit([lambda: order.append("close_all")])
    assert order == ["close_all", "atexit", ("exit", 0)]


@pytest.mark.parametrize("name", ["autoupdate.py", "updater.py"])
def test_every_update_exit_runs_the_cleanup_first(name):
    src = (APP / "meshpool_harness" / name).read_text(encoding="utf-8")
    lines = src.splitlines()
    exits = [i for i, ln in enumerate(lines) if "os._exit(" in ln and not ln.lstrip().startswith("#")]
    assert exits
    for i in exits:
        assert any("run_exit_cleanup()" in ln for ln in lines[max(0, i - 3):i]), (name, i + 1)
