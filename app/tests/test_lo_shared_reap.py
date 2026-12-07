"""The shared LibreOffice never stops a process that merely reused a recorded pid, and at app start it stops the
LibreOffice an earlier meshpool left running (a crash or a kill mid-conversion left one for 17 hours on a Mac)."""
from __future__ import annotations

import json
import subprocess
import sys
import time
import types

import pytest

psutil = pytest.importorskip("psutil")

from meshpool_harness import lo_shared as SH  # noqa: E402


def _sleeper():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    for _ in range(100):                                  # poll until psutil sees it, never a fixed sleep
        if psutil.pid_exists(p.pid):
            break
        time.sleep(0.02)
    return p


def test_a_reused_pid_is_never_stopped():
    p = _sleeper()
    try:
        st = {"owner": p.pid, "pids": [p.pid], "ct": {str(p.pid): psutil.Process(p.pid).create_time() - 3600}}
        assert not SH._alive(p.pid, st)
        SH._kill_pids([p.pid], st)
        assert p.poll() is None                           # a different process now: left alone
    finally:
        p.kill()
        p.wait()


def test_the_recorded_process_is_stopped():
    p = _sleeper()
    st = {"pids": [p.pid], "ct": {str(p.pid): psutil.Process(p.pid).create_time()}}
    assert SH._alive(p.pid, st)
    SH._kill_pids([p.pid], st)
    assert p.wait(10) is not None


def test_pid_1_and_unknown_old_state_are_never_touched():
    assert not SH._same(1, {}) and not SH._same(0, {})
    p = _sleeper()
    try:
        SH._kill_pids([p.pid], {"pids": [p.pid]})         # no start times and not LibreOffice: not ours
        assert p.poll() is None
    finally:
        p.kill()
        p.wait()


def test_a_stale_state_file_kills_nothing_at_start(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LO_SHARED_DIR", str(tmp_path))
    p = _sleeper()
    try:
        d = tmp_path / "abc"
        d.mkdir()
        (d / "state.json").write_text(json.dumps({"owner": 999_999_0, "pids": [p.pid],
                                                  "ct": {str(p.pid): 1.0}}))
        monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter(()))
        assert SH.reap() == 0
        assert p.poll() is None and not (d / "state.json").exists()
    finally:
        p.kill()
        p.wait()


def _proc(pid, ppid, name, age, cmd="", exe=""):
    p = types.SimpleNamespace(pid=pid, info={"pid": pid, "ppid": ppid, "name": name, "create_time": 1000.0 - age})
    p.cmdline = lambda: cmd.split()
    p.exe = lambda: exe
    return p


def test_orphans_are_our_parentless_libreoffice_only():
    root, app = "/tmp/meshpool-lo-501", ("/Apps/Meshpool.app/vendor/libreoffice/",)
    procs = [
        _proc(10, 1, "soffice", 600, exe="/Apps/Meshpool.app/vendor/libreoffice/LibreOffice.app/Contents/MacOS/soffice"),
        _proc(11, 1, "soffice.bin", 600, cmd=f"soffice.bin -env:UserInstallation=file://{root}/x/profile"),
        _proc(12, 1, "soffice.bin", 600, cmd="soffice.bin -env:UserInstallation=file:///tmp/meshpool-lo-slots-q/1"),
        _proc(20, 1, "soffice", 600, exe="/Applications/LibreOffice.app/Contents/MacOS/soffice"),   # the user's own
        _proc(21, 4242, "soffice.bin", 600, cmd=f"soffice.bin -env:UserInstallation=file://{root}/x/profile"),
        _proc(22, 1, "soffice.bin", 5, cmd=f"soffice.bin -env:UserInstallation=file://{root}/x/profile"),  # new
        _proc(23, 1, "soffice.bin", 600, cmd=f"soffice.bin -env:UserInstallation=file://{root}/x/profile"),
        _proc(30, 1, "python3", 600, cmd=f"python3 {root}"),
    ]
    got = SH.orphans(procs, {23}, 1000.0, root, app, lambda pid: pid == 4242)
    assert sorted(p.pid for p in got) == [10, 11, 12]
