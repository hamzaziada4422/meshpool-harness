"""Mac update keeps the old copy until the new app really starts, and install-on-quit does not reopen the app."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import autoupdate as AU
from meshpool_harness import updater as U


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    def _no_network(*a, **k):
        raise OSError("tests never reach the network")
    monkeypatch.setattr(U, "_get", _no_network)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("MESHPOOL_AUTO_UPDATE", raising=False)
    monkeypatch.delenv("MESHPOOL_NO_UPDATE", raising=False)
    monkeypatch.setattr(U.MH, "__version__", "0.1.0")
    AU._ST.clear()
    AU._ST["state"] = "idle"
    AU._CFG.update(started=False, busy=lambda: False)
    AU._CFG.pop("loaded_for", None)
    U._CACHE.clear()

    class Busy(Exception):
        pass
    monkeypatch.setattr(U, "UpdateBusy", Busy, raising=False)
    monkeypatch.setattr(U, "install_lock", lambda: contextlib.nullcontext(), raising=False)
    monkeypatch.setattr(U, "discard_stage", lambda p: shutil.rmtree(str(p), ignore_errors=True), raising=False)
    yield
    AU._ST.clear()
    AU._ST["state"] = "idle"
    AU._CFG.pop("loaded_for", None)


class _Resp:
    def __init__(self, data, start):
        self.status = 206 if start else 200
        self._b = io.BytesIO(data[start:])

    def read(self, n=-1):
        return self._b.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _setup_mac(monkeypatch, tmp_path, tag="v0.2.0", newest=None):
    apps = tmp_path / "Applications"
    old = apps / "Meshpool.app"
    old.mkdir(parents=True)
    (old / "v").write_text("old", encoding="utf-8")
    payload = b"dmg bytes"
    sha = hashlib.sha256(payload).hexdigest()
    state = {"tags": [tag], "newest": newest or tag, "downloads": 0}

    def release(t=None):
        t = t or state["newest"]
        return {"ok": True, "current": "0.1.0", "latest": t.lstrip("v"), "tag": t, "newer": True,
                "kind": "mac-app", "url": "https://example.com/r", "prerelease": False, "tags": list(state["tags"]),
                "checked_at": time.time(), "pending_restart": False,
                "assets": [{"name": "Meshpool.dmg", "url": "https://example.com/d", "size": len(payload)},
                           {"name": U.SUMS, "url": "https://example.com/s"}]}

    def stage_mac(dmg, v, b, work):
        root = apps / f".Meshpool-update-{v['tag'].lstrip('v')}"
        staged = root / "Meshpool.app"
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "v").write_text("new", encoding="utf-8")
        exe = staged / "Contents" / "MacOS" / "Meshpool"              # it passes the start check
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_text('#!/bin/bash\necho "__MESHPOOL_PROBE_OK__"\n', encoding="utf-8")
        exe.chmod(0o755)
        return {"staged": str(staged), "stage_root": str(root), "needs_admin": False, "bundle": str(b)}

    def open_range(url, start):
        state["downloads"] += 1
        return _Resp(payload, start)

    launched = []
    monkeypatch.setattr(U, "kind", lambda: "mac-app")
    monkeypatch.setattr(U, "check", lambda force=False, timeout=None: release())
    monkeypatch.setattr(U, "_sums", lambda v: {"Meshpool.dmg": sha})
    monkeypatch.setattr(U, "_fresh_sums", lambda v: {"Meshpool.dmg": sha})
    monkeypatch.setattr(U, "_asset", lambda v: v["assets"][0])
    monkeypatch.setattr(AU, "mac_bundle", lambda: old)
    monkeypatch.setattr(AU, "read_manifest", lambda v, s: {"runtime_changed": True})
    monkeypatch.setattr(AU, "_open_range", open_range)
    monkeypatch.setattr(AU, "stage_mac", stage_mac)
    monkeypatch.setattr(AU, "verify_staged_mac", lambda staged, cur, v: None)
    monkeypatch.setattr(AU, "_launch_detached", launched.append)

    AU.pipeline(release(tag), download=True)
    assert AU._ST["state"] == "ready"
    return apps, old, launched, state


def _make_stubs(tmp_path, open_body, pgrep_body):
    stubs = tmp_path / "bin"
    stubs.mkdir(exist_ok=True)
    for name, body in (("open", open_body), ("pgrep", pgrep_body), ("true_cs", "exit 0")):
        p = stubs / name
        p.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
        p.chmod(0o755)
    return stubs


def _run_helper(script_path: Path, stubs: Path, extra_env: dict, short_wait: bool = False):
    text = script_path.read_text(encoding="utf-8")
    # Replace the caller pid with a dead pid so the helper does not wait on pytest itself.
    text = text.replace(f"PID={os.getpid()}", "PID=999999")
    text = text.replace("/usr/bin/codesign", str(stubs / "true_cs")).replace("/usr/bin/xattr", str(stubs / "true_cs"))
    if short_wait:
        assert text.count("seq 1 420") == 1
        text = text.replace("seq 1 420", "seq 1 3")
    script_path.write_text(text, encoding="utf-8")
    env = dict(os.environ, PATH=f"{stubs}:{os.environ['PATH']}", **extra_env)
    return subprocess.run(["/bin/bash", str(script_path)], env=env, timeout=30, check=False)


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_update_waits_for_start_sign_before_removing_old_copy(monkeypatch, tmp_path):
    apps, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    # A stale sign from the old app must not fool the helper before the new app actually starts.
    AU.mark_started()
    assert AU.started_path().exists()

    assert AU.begin_apply()["ok"] and len(launched) == 1
    script = Path(launched[0][-1])
    bak = apps / "Meshpool.app.previous"
    opened = tmp_path / "opened"
    bak_kept = tmp_path / "bak_kept"
    sign = AU.started_path()

    # The stand-in open simulates a process that appears first while .previous must still exist,
    # then writes the start sign shortly after.
    open_body = (
        'echo "$1" >> "$OPENED"\n'
        '(\n'
        '  sleep 0.6\n'
        '  [ -d "$BAK" ] && echo yes > "$BAK_KEPT"\n'
        '  printf \'{"version": "0.2.0", "bundle": "%s", "pid": %s}\\n\' "$BUNDLE" "$LIVE_PID" > "$SIGN"\n'
        ') &\n'
    )
    stubs = _make_stubs(tmp_path, open_body, "exit 0")
    r = _run_helper(script, stubs, {"OPENED": str(opened), "BAK": str(bak), "BAK_KEPT": str(bak_kept),
                                    "SIGN": str(sign), "BUNDLE": str(old.resolve()), "LIVE_PID": str(os.getpid())})
    assert r.returncode == 0
    assert bak_kept.read_text(encoding="utf-8").strip() == "yes"      # old copy was still there before the sign
    assert (old / "v").read_text(encoding="utf-8") == "new"
    assert not bak.exists()                                           # removed only after the sign
    assert not (apps / ".Meshpool-update-0.2.0").exists()
    assert opened.read_text(encoding="utf-8").strip() == str(old)
    assert json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))["ok"] is True


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_update_rolls_back_when_new_app_starts_and_dies(monkeypatch, tmp_path):
    apps, old, launched, state = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    script = Path(launched[0][-1])
    opened = tmp_path / "opened"
    calls = tmp_path / "pgrep_calls"

    # First pgrep sees the new app running; second pgrep sees it gone (died before giving the sign).
    pgrep_body = (
        'n=$(cat "$CALLS" 2>/dev/null || echo 0)\n'
        'n=$((n + 1))\n'
        'echo "$n" > "$CALLS"\n'
        '[ "$n" -eq 1 ]\n'
    )
    stubs = _make_stubs(tmp_path, 'echo "$1" >> "$OPENED"', pgrep_body)
    r = _run_helper(script, stubs, {"OPENED": str(opened), "CALLS": str(calls)}, short_wait=False)
    assert r.returncode != 0
    assert int(calls.read_text()) <= 8                                # broke out early when the process died
    assert (old / "v").read_text(encoding="utf-8") == "old"           # old copy restored
    assert not (apps / "Meshpool.app.previous").exists()
    assert not (apps / ".Meshpool-update-0.2.0").exists()
    assert opened.read_text(encoding="utf-8").splitlines() == [str(old), str(old)]
    res = json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))
    assert res["ok"] is False

    # The restored old app starts: it must record the failure and not retry v0.2.0 in a loop.
    AU._ST.clear()
    AU._CFG.pop("loaded_for", None)
    AU._load()
    assert AU._ST["state"] == "failed"
    before = state["downloads"]
    AU.tick()
    assert state["downloads"] == before and AU._ST["state"] == "failed"
    AU.on_quit()
    assert len(launched) == 1

    # A newer release (v0.3.0) is still picked up normally.
    state["tags"].append("v0.3.0")
    state["newest"] = "v0.3.0"
    AU.tick()
    assert state["downloads"] == before + 1 and AU._ST["state"] == "ready" and AU._ST["tag"] == "v0.3.0"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_update_rolls_back_when_new_app_never_gives_sign(monkeypatch, tmp_path):
    apps, old, launched, state = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    script = Path(launched[0][-1])
    opened = tmp_path / "opened"

    # Process appears and stays alive (pgrep always succeeds), but never writes the start sign.
    stubs = _make_stubs(tmp_path, 'echo "$1" >> "$OPENED"', "exit 0")
    r = _run_helper(script, stubs, {"OPENED": str(opened)}, short_wait=True)
    assert r.returncode != 0
    assert (old / "v").read_text(encoding="utf-8") == "old"
    assert not (apps / "Meshpool.app.previous").exists()
    assert not (apps / ".Meshpool-update-0.2.0").exists()
    assert opened.read_text(encoding="utf-8").splitlines() == [str(old), str(old)]
    res = json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))
    assert res["ok"] is False

    AU._ST.clear()
    AU._CFG.pop("loaded_for", None)
    AU._load()
    assert AU._ST["state"] == "failed"
    before = state["downloads"]
    AU.tick()
    assert state["downloads"] == before and AU._ST["state"] == "failed"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_quit_update_swaps_without_reopening_and_next_start_cleans_old_copy(monkeypatch, tmp_path):
    apps, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    AU.on_quit()
    assert len(launched) == 1
    script = Path(launched[0][-1])
    opened = tmp_path / "opened"
    bak = apps / "Meshpool.app.previous"

    stubs = _make_stubs(tmp_path, 'echo "$1" >> "$OPENED"', "exit 0")
    r = _run_helper(script, stubs, {"OPENED": str(opened)})
    assert r.returncode == 0
    assert (old / "v").read_text(encoding="utf-8") == "new"
    assert not opened.exists()                                        # quitting must not reopen the app
    assert bak.is_dir() and (bak / "v").read_text(encoding="utf-8") == "old"   # old copy kept until next start
    assert not (apps / ".Meshpool-update-0.2.0").exists()
    assert json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))["ok"] is True

    # Next normal start of the new version gives its sign and cleans up the old copy.
    monkeypatch.setattr(U.MH, "__version__", "0.2.0")
    AU._ST.clear()
    AU._CFG.pop("loaded_for", None)
    AU._load()
    assert bak.is_dir()                                               # still there before the start sign
    AU.mark_started()
    assert AU.started_path().is_file()
    assert not bak.exists()                                           # cleaned up after the start sign
    assert AU._ST["state"] == "idle"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_update_gives_a_slow_first_start_its_time(monkeypatch, tmp_path):
    apps, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"]
    calls = tmp_path / "pgrep_calls"
    # it runs from the first look, is missing once (it starts itself again), and says so only after 80 looks (40 s)
    pgrep_body = (
        'n=$(cat "$CALLS" 2>/dev/null || echo 0)\nn=$((n + 1))\necho "$n" > "$CALLS"\n'
        '[ "$n" -eq 80 ] && printf \'{"version": "0.2.0", "bundle": "%s", "pid": %s}\\n\' "$BUNDLE" "$LIVE_PID" > "$SIGN"\n'
        '[ "$n" -ne 3 ]\n'
    )
    stubs = _make_stubs(tmp_path, "exit 0", pgrep_body)
    (stubs / "sleep").write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
    (stubs / "sleep").chmod(0o755)
    r = _run_helper(Path(launched[0][-1]), stubs, {"CALLS": str(calls), "SIGN": str(AU.started_path()),
                                                   "BUNDLE": str(old.resolve()), "LIVE_PID": str(os.getpid())})
    assert r.returncode == 0
    assert (old / "v").read_text(encoding="utf-8") == "new" and not (apps / "Meshpool.app.previous").exists()


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_update_leaves_a_running_app_alone_when_nothing_can_be_written(monkeypatch, tmp_path):
    _, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"]
    (AU.udir() / "started.json.try").mkdir()              # stands in for a disk that takes no more files
    stubs = _make_stubs(tmp_path, "exit 0", "exit 0")
    r = _run_helper(Path(launched[0][-1]), stubs, {}, short_wait=True)
    assert r.returncode == 0 and (old / "v").read_text(encoding="utf-8") == "new"


def test_windows_quit_update_does_not_reopen_but_restart_does(monkeypatch, tmp_path):
    app = tmp_path / "inst" / "app"
    (app.parent / "bin").mkdir(parents=True)
    (app.parent / "bin" / "meshpool.cmd").write_text("x", encoding="utf-8")
    app.mkdir()
    payload = b"installer bytes"
    sha = hashlib.sha256(payload).hexdigest()
    v = {"tag": "v0.2.0", "latest": "0.2.0", "kind": "win-app", "url": "https://example.com/u", "prerelease": False,
         "tags": ["v0.2.0"],
         "assets": [{"name": "Meshpool-Setup.exe", "url": "https://example.com/d", "size": len(payload)},
                    {"name": U.SUMS, "url": "https://example.com/s"}]}
    launched = []
    monkeypatch.setattr(U, "APP", app)
    monkeypatch.setattr(U, "check", lambda force=False, timeout=None: dict(v, ok=True, newer=True, current="0.1.0"))
    monkeypatch.setattr(U, "_sums", lambda v: {"Meshpool-Setup.exe": sha})
    monkeypatch.setattr(U, "_fresh_sums", lambda v: {"Meshpool-Setup.exe": sha})
    monkeypatch.setattr(U, "_asset", lambda v: v["assets"][0])
    monkeypatch.setattr(AU, "read_manifest", lambda v, s: {"runtime_changed": True})
    monkeypatch.setattr(AU, "_open_range", lambda url, start: _Resp(payload, start))
    monkeypatch.setattr(AU, "_launch_detached", launched.append)

    AU.pipeline(v, download=True)
    AU.on_quit()
    assert len(launched) == 1
    quit_ps = Path(launched[0][-1]).read_text(encoding="utf-8-sig")
    assert "'/S'" in quit_ps
    assert "Start-Process -FilePath $exe" not in quit_ps

    AU._go("ready", attempt=None)
    assert AU.begin_apply()["ok"] and len(launched) == 2
    restart_ps = Path(launched[1][-1]).read_text(encoding="utf-8-sig")
    assert "Start-Process -FilePath $exe" in restart_ps


def test_desktop_server_writes_start_sign_and_cleans_previous_bundle(monkeypatch, tmp_path):
    from meshpool_harness import harnesses as HR
    from meshpool_harness.agent import mcp as M
    from meshpool_harness.ui import agent_api as A
    from meshpool_harness.ui import server as S

    apps = tmp_path / "Applications"
    bundle = apps / "Meshpool.app"
    bak = apps / "Meshpool.app.previous"
    bundle.mkdir(parents=True)
    bak.mkdir(parents=True)
    monkeypatch.setattr(AU, "mac_bundle", lambda: bundle)

    for name in ("purge_due", "scheduler_loop", "probe_mcp", "recover_worktrees", "close_all", "resume_goals"):
        monkeypatch.setattr(A, name, lambda *a, **k: None, raising=False)
    monkeypatch.setattr(A, "start_notice_watch", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(S, "_start_office", lambda: "")
    monkeypatch.setattr(S, "_watchdog", lambda *a: None)
    monkeypatch.setattr(S, "ON_QUIT", [])
    monkeypatch.setattr(S, "HTTPD", [None])
    monkeypatch.setattr(S, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(HR, "reap_stale_login", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(M, "start_reaper", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(M, "raise_file_limit", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(AU, "start_background", lambda *a, **k: None, raising=False)
    monkeypatch.delenv("MH_UI_OPEN_PAGE", raising=False)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    ready = threading.Event()
    t = threading.Thread(target=lambda: S.serve(port, open_browser=False, desktop=True,
                                                on_ready=lambda p: ready.set()), daemon=True)
    t.start()
    try:
        assert ready.wait(20)
        assert AU.started_path().is_file()
        deadline = time.monotonic() + 5
        while bak.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not bak.exists()
    finally:
        if S.HTTPD[0] is not None:
            S.HTTPD[0].shutdown()
        t.join(10)
