"""Audit 0.0.23, B12 and N9: /api/settings took about 0.8 s (100x other routes) and the first page load got slower.

The first /api/settings of a session ran a version probe of each bundled program (a first run of each, which macOS
also checks), imported pyobjc for the computer use check and read the model profiles; the first /api/skills read every
skill. The app now does that one-off work while its window opens (server.prewarm), so the page's own requests answer
from memory: no program is started and no second probe runs."""
import os
import subprocess
import sys
import time

import pytest

from meshpool_harness import bundled
from meshpool_harness import config as C


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    C.ensure_home()
    return tmp_path


@pytest.fixture
def fake_programs(tmp_path, monkeypatch):
    """ffmpeg and pandoc as the app ships them (vendor/<name>/<name>), each a script that says its version."""
    if os.name == "nt":
        pytest.skip("a fake program written as a shell script")
    progs = {}
    for name in ("ffmpeg", "pandoc"):
        p = tmp_path / "vendor" / name / name
        p.parent.mkdir(parents=True)
        p.write_text(f"#!/bin/sh\necho '{name} 9.9'\n")
        p.chmod(0o755)
        progs[name] = str(p)
    monkeypatch.setattr(bundled, "bundled_program", lambda name: progs.get(name))
    monkeypatch.setattr(bundled, "_VERSIONS", {})
    return progs


def test_after_the_warm_up_settings_starts_no_program_and_answers_fast(home, fake_programs, monkeypatch):
    from meshpool_harness.ui import server as S
    S.prewarm()
    assert bundled._VERSIONS                                          # the probes ran during the warm-up
    started = []
    real_run, real_popen = subprocess.run, subprocess.Popen

    def run(*a, **k):
        started.append(a[0] if a else k.get("args"))
        return real_run(*a, **k)

    class Popen(real_popen):
        def __init__(self, *a, **k):
            started.append(a[0] if a else k.get("args"))
            super().__init__(*a, **k)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "Popen", Popen)
    t0 = time.perf_counter()
    got = S.get_settings()
    took = time.perf_counter() - t0
    assert started == []                                              # nothing left for the request to start
    rows = {r["name"]: r for r in got["system"]}
    assert rows["ffmpeg"]["detail"].startswith("ffmpeg 9.9") and rows["pandoc"]["detail"].startswith("pandoc 9.9")
    assert took < 0.25, f"/api/settings took {took:.3f} s after the warm-up"


def test_a_request_during_the_warm_up_does_not_probe_a_program_twice(home, fake_programs, monkeypatch):
    import threading
    calls = []
    real_run = subprocess.run

    def slow_run(args, *a, **k):
        calls.append(args[0])
        time.sleep(0.2)
        return real_run(args, *a, **k)
    monkeypatch.setattr(subprocess, "run", slow_run)
    th = [threading.Thread(target=bundled.program_version, args=(fake_programs["pandoc"],)) for _ in range(4)]
    for t in th:
        t.start()
    for t in th:
        t.join()
    assert calls == [fake_programs["pandoc"]]
    assert bundled.program_version(fake_programs["pandoc"]) == "pandoc 9.9"


def test_the_server_starts_the_warm_up_before_it_serves(monkeypatch):
    """serve() starts prewarm on its own thread right after the first-run copies, before the port opens."""
    import inspect
    from meshpool_harness.ui import server as S
    src = inspect.getsource(S.serve)
    assert "target=prewarm" in src
    assert src.index("target=prewarm") < src.index("_Server((\"127.0.0.1\", p), Handler)")
    assert src.index("ensure_defaults()") < src.index("target=prewarm")
    assert sys.modules.get("meshpool_harness.ui.server") is S
