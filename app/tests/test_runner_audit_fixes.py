"""Job-runner holes found by the 0.0.32 audit, each of which lost a build that was otherwise fine."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import busy  # noqa: E402
from meshpool_harness.agent import office_jobs as OJ  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    saved = dict(OJ.JOBS)
    yield tmp_path
    OJ.JOBS.clear()
    OJ.JOBS.update(saved)


def test_the_engine_deadline_starts_when_the_engine_starts_not_before_the_wait_for_a_slot(tmp_path, monkeypatch):
    seen = {}

    def slow_admit(j, should_stop=None, wait_s=None):
        time.sleep(2.0)                                 # another build held the slot
        return True

    def fake_popen(cmd, **kw):
        seen["at"], seen["deadline"] = time.time(), float(kw["env"]["MH_JOB_DEADLINE"])
        raise RuntimeError("not started in this test")
    monkeypatch.setattr(OJ, "_admit", slow_admit)
    monkeypatch.setattr(OJ.subprocess, "Popen", fake_popen)
    OJ.JOBS["d1"] = {"engine": "slides", "cmd": ["true"], "out": tmp_path, "started": time.time(), "scope": "c",
                     "event": threading.Event(), "env_extra": {"MH_USAGE_TEST": "1"}}
    try:
        OJ.run("d1", timeout=5)
    except RuntimeError:
        pass
    assert seen["deadline"] - seen["at"] > 64.5         # the whole 5 s + 60 s, none of it spent waiting


def test_the_engine_guard_watches_the_app_not_the_apps_launcher(monkeypatch):
    monkeypatch.setattr(OJ, "_PARENT", [0])
    assert OJ._app_pid() == os.getpid()                 # office_task in the app's own process: the app itself
    monkeypatch.setattr(OJ.os, "getppid", lambda: 4242)
    OJ.note_parent()                                    # the office server, started by the app
    assert OJ._app_pid() == 4242


def test_an_adopted_build_holds_its_server_until_it_is_done(tmp_path, monkeypatch):
    eng = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3)"])
    out = tmp_path / "job"
    out.mkdir()
    monkeypatch.setattr(OJ, "_finish", lambda jid: OJ.JOBS[jid].update(done=time.time()))
    rec = {"id": "adopt1", "out": str(out), "job_pid": eng.pid, "engine": "slides", "scope": "chat-x",
           "request": "r", "started": time.time()}
    assert OJ.adopt(rec) == "adopt1"
    time.sleep(0.5)
    assert busy.held(os.getpid())                       # the idle reaper leaves this server alone
    eng.wait(10)
    t0 = time.time()
    while not OJ.JOBS["adopt1"].get("done") and time.time() - t0 < 10:
        time.sleep(0.2)
    time.sleep(0.3)
    assert OJ.JOBS["adopt1"].get("done") and not busy.held(os.getpid())


def test_a_long_sleep_does_not_expire_a_running_builds_marker():
    assert busy.MAX_S >= 12 * 3600
