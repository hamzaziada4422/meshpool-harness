import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

from meshpool_harness import autoupdate as AU
from meshpool_harness import proctree
from meshpool_harness import updater as U
from meshpool_harness.ui import desktop as DT
from meshpool_harness.ui import server as S


def test_staged_update_keeps_stage_when_desktop_server_is_still_starting(monkeypatch, tmp_path):
    app = tmp_path / "app"
    stage = app / ".update-test"
    stage.mkdir(parents=True)
    monkeypatch.setattr(U, "APP", app)
    monkeypatch.setattr(U, "_check_python", lambda: "python")
    monkeypatch.setattr(DT, "_hide_child_consoles", lambda: None)
    monkeypatch.setattr(DT.C, "load_into_env", lambda: None)
    monkeypatch.setattr(DT, "time", SimpleNamespace(monotonic=lambda: 0.0))
    release_server = threading.Event()

    def serve(*args, **kwargs):
        release_server.wait()

    def run_probe(cmd, *, env, timeout, **kwargs):
        if str(stage) not in cmd:
            return subprocess.CompletedProcess(cmd, 0, "__MESHPOOL_CHECK_OK__\n", "")
        monkeypatch.setenv("MESHPOOL_HOME", env["MESHPOOL_HOME"])

        def wait(seconds):
            release_server.set()
            # The server is still starting when the caller's time runs out.
            if seconds >= timeout:
                raise subprocess.TimeoutExpired(cmd, timeout)
            return False

        ready = SimpleNamespace(wait=wait, set=lambda: None)
        monkeypatch.setattr(DT, "threading", SimpleNamespace(Event=lambda: ready, Thread=threading.Thread))
        rc = DT.run(check=True)
        return subprocess.CompletedProcess(cmd, rc, "", "")

    monkeypatch.setattr(S, "serve", serve)
    monkeypatch.setattr(proctree, "run", run_probe)

    assert U._check_stage(stage) is None and stage.is_dir()       # out of time: neither good nor broken


def test_desktop_signals_ready_before_deleting_backup_and_retries_partial_cleanup(monkeypatch, tmp_path):
    from meshpool_harness import harnesses, incidents, leftovers, lo_shared, memtrim, project_store, session_store
    from meshpool_harness.agent import mcp
    from meshpool_harness.core import meshpool_signin
    from meshpool_harness.finder import index
    from meshpool_harness.ui import firstrun_api

    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("MESHPOOL_UI_PORT", "")
    monkeypatch.setattr(S, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(S, "DESKTOP", False)
    monkeypatch.setattr(S, "HTTPD", [None])
    monkeypatch.setattr(S, "LAST_PING", [0.0])
    monkeypatch.setattr(S, "ON_QUIT", [])
    monkeypatch.setattr(S, "_Server", lambda *a: SimpleNamespace(server_close=lambda: None))
    for module, names in (
        (S, "_serve _watchdog prewarm prune_uploads"),
        (S.A, "close_all listing probe_mcp purge_due recover_worktrees resume_goals scheduler_loop start_notice_watch"),
        (AU, "start_background"),
        (firstrun_api, "mark_launch"),
        (harnesses, "ensure_defaults prune_codex_homes reap_stale_login"),
        (incidents, "install_hooks"),
        (index, "later"),
        (leftovers, "reap"),
        (lo_shared, "reap reap_forever"),
        (mcp, "raise_file_limit start_reaper"),
        (memtrim, "start"),
        (meshpool_signin, "warm_up"),
        (project_store, "migrate"),
        (session_store, "restore_all"),
    ):
        for name in names.split():
            monkeypatch.setattr(module, name, lambda *a, **k: [])
    monkeypatch.setattr(S, "_start_office", lambda: "")

    bundle = tmp_path / "Meshpool.app"
    bundle.mkdir()
    backup = tmp_path / "Meshpool.app.previous"
    backup.mkdir()
    (backup / "first").touch()
    (backup / "last").touch()
    monkeypatch.setattr(AU, "mac_bundle", lambda: bundle)
    calls = []
    cleanup_threads = []
    cleaned = threading.Event()

    def remove(path, *, ignore_errors):
        calls.append("cleanup")
        cleanup_threads.append(threading.current_thread())
        if (Path(path) / "first").exists():
            (Path(path) / "first").unlink()  # Leave a partial backup as if the app quit mid-cleanup.
        else:
            shutil.rmtree(path, ignore_errors=ignore_errors)
        cleaned.set()

    monkeypatch.setattr(AU, "shutil", SimpleNamespace(rmtree=remove))

    def on_ready(port):
        marker = json.loads(AU.started_path().read_text(encoding="utf-8"))
        assert marker["pid"] == os.getpid()
        assert marker["version"] == AU.MH.__version__
        assert marker["bundle"] == str(bundle.resolve())
        calls.append("ready")

    assert S.serve(0, open_browser=False, desktop=True, on_ready=on_ready) == 0
    assert cleaned.wait(5)
    assert calls == ["ready", "cleanup"]
    assert not backup.exists()                                         # half an app never stands under the name that is put back
    left = list(tmp_path.glob(".Meshpool.app.gone.*"))
    assert [sorted(f.name for f in d.iterdir()) for d in left] == [["last"]]

    cleaned.clear()
    assert S.serve(0, open_browser=False, desktop=True, on_ready=on_ready) == 0
    assert cleaned.wait(5)
    assert calls == ["ready", "cleanup", "ready", "cleanup"]
    assert all(t.daemon and t is not threading.current_thread() for t in cleanup_threads)
    assert not list(tmp_path.glob("*previous*")) and not list(tmp_path.glob(".*gone*"))
