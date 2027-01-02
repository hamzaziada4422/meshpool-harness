"""Tests for Mac update helper control, readiness proof, rollback targeting, protected cleanup and retry."""
import contextlib
import hashlib
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import threading
import time
import types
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


def _setup_mac(monkeypatch, tmp_path, tag="v0.2.0", bundle_name="Meshpool.app", exe_body=None,
               check_during_staging=False, expected_state="ready"):
    apps = tmp_path / "Applications"
    old = apps / bundle_name
    old.mkdir(parents=True)
    (old / "v").write_text("old", encoding="utf-8")
    payload = b"dmg bytes"
    sha = hashlib.sha256(payload).hexdigest()
    state = {"tags": [tag], "newest": tag, "downloads": 0, "payload": payload, "sha": sha}

    def release(t=None):
        t = t or state["newest"]
        return {"ok": True, "current": "0.1.0", "latest": t.lstrip("v"), "tag": t, "newer": True,
                "kind": "mac-app", "url": "https://example.com/r", "prerelease": False, "tags": list(state["tags"]),
                "checked_at": time.time(), "pending_restart": False,
                "assets": [{"name": "Meshpool.dmg", "url": "https://example.com/d", "size": len(state["payload"])},
                           {"name": U.SUMS, "url": "https://example.com/s"}]}

    def make_bundle(path):
        path.mkdir(parents=True, exist_ok=True)
        (path / "v").write_text("new", encoding="utf-8")
        if exe_body is not None:
            exe = path / "Contents" / "MacOS" / "Meshpool"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_text(f"#!/bin/bash\n{exe_body}\n", encoding="utf-8")
            exe.chmod(0o755)
            (exe.parent.parent / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": exe.name}))

    def stage_mac(dmg, v, b, work):
        root = apps / f".Meshpool-update-{v['tag'].lstrip('v')}"
        staged = root / bundle_name
        make_bundle(staged)
        return {"staged": str(staged), "stage_root": str(root), "needs_admin": False, "bundle": str(b)}

    def run(cmd):
        if cmd[:2] == ["hdiutil", "attach"]:
            make_bundle(Path(cmd[-2]) / bundle_name)
        elif cmd[0] == "/usr/bin/ditto":
            shutil.copytree(cmd[1], cmd[2])
        return subprocess.CompletedProcess(cmd, 0)

    def open_range(url, start):
        state["downloads"] += 1
        return _Resp(state["payload"], start)

    launched = []
    monkeypatch.setattr(U, "kind", lambda: "mac-app")
    monkeypatch.setattr(U, "check", lambda force=False, timeout=None: release())
    monkeypatch.setattr(U, "_sums", lambda v: {"Meshpool.dmg": state["sha"]})
    monkeypatch.setattr(U, "_fresh_sums", lambda v: {"Meshpool.dmg": state["sha"]})
    monkeypatch.setattr(U, "_asset", lambda v: v["assets"][0])
    monkeypatch.setattr(AU, "mac_bundle", lambda: old)
    monkeypatch.setattr(AU, "read_manifest", lambda v, s: {"runtime_changed": True})
    monkeypatch.setattr(AU, "_open_range", open_range)
    if check_during_staging:
        monkeypatch.setattr(AU, "_run", run)
    else:
        monkeypatch.setattr(AU, "stage_mac", stage_mac)
    monkeypatch.setattr(AU, "verify_staged_mac", lambda staged, cur, v: None)
    monkeypatch.setattr(AU, "_launch_detached", launched.append)

    AU.pipeline(release(tag), download=True)
    assert AU._ST["state"] == expected_state
    return apps, old, launched, state


def _make_stubs(tmp_path, open_body, pgrep_body=None, xattr_body="exit 0"):
    stubs = tmp_path / "bin"
    stubs.mkdir(exist_ok=True)
    items = [("open", open_body), ("true_cs", "exit 0"), ("fake_xattr", xattr_body)]
    if pgrep_body is not None:
        items.append(("pgrep", pgrep_body))
    for name, body in items:
        p = stubs / name
        p.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
        p.chmod(0o755)
    return stubs


def _run_helper(script_path: Path, stubs: Path, extra_env: dict, short_wait: bool = False):
    text = script_path.read_text(encoding="utf-8")
    text = text.replace(f"PID={os.getpid()}", "PID=999999")
    text = text.replace("/usr/bin/codesign", str(stubs / "true_cs"))
    text = text.replace("/usr/bin/xattr", str(stubs / "fake_xattr"))
    if short_wait:
        assert text.count("seq 1 420") == 1
        text = text.replace("seq 1 420", "seq 1 3")
    script_path.write_text(text, encoding="utf-8")
    env = dict(os.environ, PATH=f"{stubs}:{os.environ['PATH']}", **extra_env)
    return subprocess.run(["/bin/bash", str(script_path)], env=env, timeout=30, check=False)


# ------------------------------------------------------------------ staging check and install on quit

@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_stage_refuses_failed_headless_start_check(monkeypatch, tmp_path):
    apps, old, launched, _ = _setup_mac(
        monkeypatch, tmp_path, exe_body="exit 1", check_during_staging=True, expected_state="failed",
    )
    assert "could not start" in AU._ST["error"]
    AU.on_quit()
    assert not launched
    assert (old / "v").read_text(encoding="utf-8") == "old"
    assert not (apps / "Meshpool.app.previous").exists()
    assert not (apps / ".Meshpool-update-0.2.0").exists()
    assert not (AU.udir() / "result.json").exists()


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_quit_update_swaps_after_headless_start_check_passes(monkeypatch, tmp_path):
    calls = tmp_path / "checks"
    exe = 'echo check >> "$CHECKS"; echo "__MESHPOOL_PROBE_OK__"'
    monkeypatch.setenv("CHECKS", str(calls))
    apps, old, launched, _ = _setup_mac(monkeypatch, tmp_path, exe_body=exe, check_during_staging=True)
    assert calls.read_text(encoding="utf-8") == "check\n"
    AU.on_quit()
    assert len(launched) == 1
    opened = tmp_path / "opened"
    stubs = _make_stubs(tmp_path, 'echo "$1" >> "$OPENED"', "exit 0")
    r = _run_helper(Path(launched[0][-1]), stubs, {"OPENED": str(opened)})
    assert r.returncode == 0
    assert not opened.exists()
    assert (old / "v").read_text(encoding="utf-8") == "new"
    assert (apps / "Meshpool.app.previous").is_dir()
    assert calls.read_text(encoding="utf-8") == "check\n" * 2            # after the download, and in its place
    assert json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))["ok"] is True


# ------------------------------------------------------------------ helper stays in control of backup & ready mark

@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_helper_keeps_backup_and_ready_mark_when_user_opens_new_app_right_after_swap(monkeypatch, tmp_path):
    apps, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    script = Path(launched[0][-1])
    bak = apps / "Meshpool.app.previous"
    bak_kept = tmp_path / "bak_kept"
    app_pid_file = tmp_path / "early_app.pid"
    py = sys.executable
    app_root = str(Path(__file__).resolve().parents[1])

    # Run inside the xattr check (right after mv $Q_NEW $Q_OLD and before open "$OLD"):
    # simulate the user launching the replacement immediately, calling real AU.mark_started().
    early_launch = (
        'if [ "$1" = "-p" ]; then\n'
        '  PYTHONPATH="$APP_ROOT" MESHPOOL_HOME="$MH_HOME" "$PY" -c \'\n'
        'import os, sys, time\n'
        'from pathlib import Path\n'
        'from meshpool_harness import autoupdate as AU, updater as U\n'
        'U.MH.__version__ = "0.2.0"\n'
        'AU.mac_bundle = lambda: Path(os.environ["BUNDLE"])\n'
        'AU.mark_started()\n'
        'Path(os.environ["BAK_KEPT"]).write_text("yes" if Path(os.environ["BAK"]).is_dir() else "no")\n'
        'Path(os.environ["PID_OUT"]).write_text(str(os.getpid()))\n'
        'time.sleep(10)\n'
        '\' </dev/null >/dev/null 2>&1 &\n'
        '  for _ in $(seq 1 40); do [ -f "$PID_OUT" ] && break; sleep 0.1; done\n'
        '  exit 1\n'
        'fi\n'
        'exit 0\n'
    )
    # open activates the already-running app without producing a second started.json.
    stubs = _make_stubs(tmp_path, "exit 0", "exit 0", xattr_body=early_launch)
    try:
        r = _run_helper(script, stubs, {
            "APP_ROOT": app_root,
            "MH_HOME": str(tmp_path / "data"),
            "PY": py,
            "BUNDLE": str(old),
            "BAK": str(bak),
            "BAK_KEPT": str(bak_kept),
            "PID_OUT": str(app_pid_file),
        }, short_wait=True)
    finally:
        if app_pid_file.exists():
            try:
                os.kill(int(app_pid_file.read_text().strip()), 9)
            except (OSError, ValueError):
                pass
    assert bak_kept.read_text(encoding="utf-8").strip() == "yes"      # mark_started did not delete .previous during helper run
    assert r.returncode == 0
    assert (old / "v").read_text(encoding="utf-8") == "new"           # replacement stayed installed
    assert not bak.exists()                                           # helper cleaned up .previous on success
    assert json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))["ok"] is True


# ------------------------------------------------------------------ readiness only from updated bundle

@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_helper_rejects_started_mark_from_another_bundle(monkeypatch, tmp_path):
    apps, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    script = Path(launched[0][-1])
    downloads_copy = tmp_path / "Downloads" / "Meshpool.app"
    downloads_copy.mkdir(parents=True)
    other_pid_file = tmp_path / "other.pid"
    py = sys.executable
    app_root = str(Path(__file__).resolve().parents[1])

    # Updated bundle fails to report ready; meanwhile another copy in Downloads calls mark_started().
    open_body = (
        'PYTHONPATH="$APP_ROOT" MESHPOOL_HOME="$MH_HOME" "$PY" -c \'\n'
        'import os, time\n'
        'from pathlib import Path\n'
        'from meshpool_harness import autoupdate as AU, updater as U\n'
        'U.MH.__version__ = "0.2.0"\n'
        'AU.mac_bundle = lambda: Path(os.environ["OTHER_BUNDLE"])\n'
        'AU.mark_started()\n'
        'Path(os.environ["PID_OUT"]).write_text(str(os.getpid()))\n'
        'time.sleep(10)\n'
        '\' </dev/null >/dev/null 2>&1 &\n'
        'for _ in $(seq 1 40); do [ -f "$PID_OUT" ] && break; sleep 0.1; done\n'
    )
    stubs = _make_stubs(tmp_path, open_body, "exit 0")
    try:
        r = _run_helper(script, stubs, {
            "APP_ROOT": app_root,
            "MH_HOME": str(tmp_path / "data"),
            "PY": py,
            "OTHER_BUNDLE": str(downloads_copy),
            "PID_OUT": str(other_pid_file),
        }, short_wait=True)
    finally:
        if other_pid_file.exists():
            try:
                os.kill(int(other_pid_file.read_text().strip()), 9)
            except (OSError, ValueError):
                pass
    assert r.returncode != 0
    assert (old / "v").read_text(encoding="utf-8") == "old"           # rolled back despite Downloads copy starting
    assert not (apps / "Meshpool.app.previous").exists()
    res = json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))
    assert res["ok"] is False and res.get("rolled_back") is True
    assert res["sha256"] == hashlib.sha256(b"dmg bytes").hexdigest()       # which files it was


# ------------------------------------------------------------------ keep backup on full disk

@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_helper_keeps_backup_when_disk_full_prevents_readiness_proof(monkeypatch, tmp_path):
    apps, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    bak = apps / "Meshpool.app.previous"
    (AU.udir() / "started.json.try").mkdir()                          # stands in for a full disk
    stubs = _make_stubs(tmp_path, "exit 0", "exit 0")
    r = _run_helper(Path(launched[0][-1]), stubs, {}, short_wait=True)
    assert r.returncode == 0
    assert (old / "v").read_text(encoding="utf-8") == "new"           # running app left alone
    assert bak.is_dir() and (bak / "v").read_text(encoding="utf-8") == "old"  # backup kept because readiness was unproven


# ------------------------------------------------------------------ scope rollback termination by PID

@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash") or not shutil.which("pgrep"),
                    reason="needs bash and pgrep")
def test_rollback_kills_only_launched_process_not_regex_matching_sibling(monkeypatch, tmp_path):
    # Bundle name with regex brackets: unescaped pgrep/pkill would match "Meshpool 2.app" instead of "Meshpool [2].app".
    apps, old, launched, _ = _setup_mac(
        monkeypatch, tmp_path, bundle_name="Meshpool [2].app", exe_body="sleep 30"
    )
    sibling = apps / "Meshpool 2.app" / "Contents" / "MacOS" / "Meshpool"
    sibling.parent.mkdir(parents=True)
    sibling.write_text("#!/bin/bash\nsleep 30\n", encoding="utf-8")
    sibling.chmod(0o755)
    sib_proc = subprocess.Popen([str(sibling)])
    launched_pid_file = tmp_path / "launched.pid"
    try:
        time.sleep(0.2)
        assert sib_proc.poll() is None
        assert AU.begin_apply()["ok"] and len(launched) == 1
        # Only stub open (to launch the bundle's real executable on the first call); use real system pgrep/pkill.
        open_body = (
            'if [ ! -f "$LPID" ] && [ -x "$1/Contents/MacOS/Meshpool" ]; then\n'
            # the real one is a compiled program: its own path comes first in its command line
            '  ( exec -a "$1/Contents/MacOS/Meshpool" bash -c "sleep 30; :" ) </dev/null >/dev/null 2>&1 &\n'
            '  echo $! > "$LPID"\n'
            'fi\n'
        )
        stubs = _make_stubs(tmp_path, open_body, pgrep_body=None)
        r = _run_helper(Path(launched[0][-1]), stubs, {"LPID": str(launched_pid_file)}, short_wait=True)
        assert r.returncode != 0
        assert (old / "v").read_text(encoding="utf-8") == "old"
        assert sib_proc.poll() is None                                # sibling "Meshpool 2.app" must NOT be killed
        assert launched_pid_file.exists()
        lpid = int(launched_pid_file.read_text().strip())
        # Give the kernel a moment to reap the killed child if needed.
        time.sleep(0.2)
        alive = True
        try:
            os.kill(lpid, 0)
        except ProcessLookupError:
            alive = False
        assert not alive                                              # the hung launched process WAS stopped
    finally:
        if sib_proc.poll() is None:
            sib_proc.terminate()
            sib_proc.wait(timeout=5)
        if launched_pid_file.exists():
            try:
                os.kill(int(launched_pid_file.read_text().strip()), 9)
            except (OSError, ValueError):
                pass


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash") or not shutil.which("pgrep"),
                    reason="needs bash and pgrep")
def test_rollback_leaves_a_program_alone_that_only_names_the_app(monkeypatch, tmp_path):
    """A scanner or an editor started in the same moment has the app's path in its command line. It is not the app."""
    _, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    other = tmp_path / "other.pid"
    assert AU.begin_apply()["ok"] and len(launched) == 1
    body = ('if [ ! -f "$OTHER" ]; then\n'
            '  bash -c "sleep 30; :" viewer "$1/Contents/MacOS/Meshpool" </dev/null >/dev/null 2>&1 &\n'
            '  echo $! > "$OTHER"\nfi\n')
    try:
        r = _run_helper(Path(launched[0][-1]), _make_stubs(tmp_path, body), {"OTHER": str(other)}, short_wait=True)
        assert r.returncode != 0 and (old / "v").read_text(encoding="utf-8") == "old"      # nothing gave the sign: put back
        time.sleep(0.2)
        os.kill(int(other.read_text()), 0)                                                 # and still running
    finally:
        if other.exists():
            try:
                os.kill(int(other.read_text()), 9)
            except OSError:
                pass


# ------------------------------------------------------------------ protected backup cleanup

def test_a_copy_that_was_moved_aside_does_not_remove_itself(monkeypatch, tmp_path):
    """install.sh may put a newer app in this one's place just after it started: .previous is then this very copy."""
    bundle, bak = tmp_path / "Meshpool.app", tmp_path / "Meshpool.app.previous"
    bundle.mkdir()
    monkeypatch.setattr(AU, "mac_bundle", lambda: bundle)
    monkeypatch.setattr(AU, "_RUNS_FROM", AU._folder_id(bundle))
    bundle.rename(bak)
    (tmp_path / "Meshpool.app").mkdir()                                  # the newer one
    assert AU.cleanup_previous() is False and bak.is_dir()
    monkeypatch.setattr(AU, "_RUNS_FROM", AU._folder_id(bundle))         # the newer one starts: now it may go
    assert AU.cleanup_previous() is True and not bak.exists()


def test_only_a_mac_has_an_app_to_look_after(monkeypatch, tmp_path):
    """On Linux the app may lie in a folder whose name ends in .app: what is beside it is not an old copy."""
    monkeypatch.setattr(U, "APP", tmp_path / "work.app" / "meshpool" / "app")
    monkeypatch.setattr(sys, "platform", "linux")
    assert AU.mac_bundle() is None
    monkeypatch.setattr(sys, "platform", "darwin")
    assert AU.mac_bundle() == tmp_path / "work.app"


def test_the_old_copy_is_kept_when_it_is_the_running_app(monkeypatch, tmp_path):
    """install.sh may change the two just as the clean-up begins: the folder to remove is looked at last."""
    bundle, bak = tmp_path / "Meshpool.app", tmp_path / "Meshpool.app.previous"
    bundle.mkdir()
    runs, look = AU._folder_id(bundle), AU._folder_id

    def swap_after_the_look(p):
        got = look(p)
        if p == bundle and not bak.exists():
            bundle.rename(bak)
            bundle.mkdir()
        return got
    monkeypatch.setattr(U, "APP", bundle / "Contents" / "Resources" / "app")
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(AU, "_RUNS_FROM", runs)
    monkeypatch.setattr(AU, "_folder_id", swap_after_the_look)
    assert AU.cleanup_previous() is False and bak.is_dir()


def test_a_download_that_is_already_here_needs_no_room_for_a_second_one(monkeypatch, tmp_path):
    """The start check took too long, the download was kept, and the disk filled up meanwhile."""
    _, _, _, state = _setup_mac(monkeypatch, tmp_path)
    size = len(state["payload"])
    v = dict(U.check(), assets=[dict(U.check()["assets"][0], size=size)])
    monkeypatch.setattr(U, "check", lambda force=False, timeout=None: v)
    monkeypatch.setattr(AU.shutil, "disk_usage", lambda p: types.SimpleNamespace(free=int(size * 1.5), used=0, total=0))
    before = state["downloads"]
    AU._ST.clear()
    AU.pipeline(v, download=True)
    assert AU._ST["state"] == "ready" and state["downloads"] == before
    (AU.udir() / v["tag"] / v["assets"][0]["name"]).unlink()             # with nothing here it still says there is no room
    AU._ST.clear()
    AU.pipeline(v, download=True)
    assert "disk space" in AU._ST["error"] and state["downloads"] == before



@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="needs non-root POSIX permissions")
def test_a_protected_old_copy_never_asks_for_a_password_at_start(monkeypatch, tmp_path):
    apps = tmp_path / "Applications"
    bundle = apps / "Meshpool.app"
    bak = apps / "Meshpool.app.previous"
    bundle.mkdir(parents=True)
    bak.mkdir()
    monkeypatch.setattr(AU, "mac_bundle", lambda: bundle)
    calls = []
    monkeypatch.setattr(AU, "_run", lambda cmd, timeout=900: calls.append(cmd))
    apps.chmod(0o555)
    try:
        AU.mark_started()
    finally:
        apps.chmod(0o755)
    assert AU.started_path().exists() and bak.exists() and not calls


# ------------------------------------------------------------------ an install or a clean-up that was cut off

@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
@pytest.mark.parametrize("starts", [False, True])
def test_helper_finds_the_app_where_a_cut_off_install_left_it(monkeypatch, tmp_path, starts):
    """install.sh was stopped between its two renames while the helper waited: the only app is the one in .previous."""
    apps, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    bak = apps / "Meshpool.app.previous"
    old.rename(bak)
    if starts:
        (AU.udir() / "started.json.try").mkdir()                     # it runs and cannot say so: the old copy is kept
    r = _run_helper(Path(launched[0][-1]), _make_stubs(tmp_path, "exit 0", "exit 0" if starts else "exit 1"), {}, short_wait=True)
    assert (r.returncode == 0) is starts
    assert (old / "v").read_text(encoding="utf-8") == ("new" if starts else "old")
    assert (bak / "v").read_text(encoding="utf-8") == "old" if starts else not bak.exists()


def test_a_clean_up_that_is_cut_off_leaves_no_half_copy_to_go_back_to(monkeypatch, tmp_path):
    """The next install keeps .previous as the app that works, so that name never stands for a half removed one."""
    bundle, bak = tmp_path / "Meshpool.app", tmp_path / "Meshpool.app.previous"
    bundle.mkdir()
    (bak / "Contents" / "MacOS").mkdir(parents=True)
    (bak / "Contents" / "MacOS" / "Meshpool").write_text("x", encoding="utf-8")
    (bak / "Contents" / "Info.plist").write_text("x", encoding="utf-8")
    monkeypatch.setattr(AU, "mac_bundle", lambda: bundle)
    monkeypatch.setattr(AU, "_RUNS_FROM", AU._folder_id(bundle))
    real = shutil.rmtree

    def cut_off(p, *a, **k):
        if tmp_path not in Path(p).parents:
            return real(p, *a, **k)
        (Path(p) / "Contents" / "MacOS" / "Meshpool").unlink()
    monkeypatch.setattr(shutil, "rmtree", cut_off)
    AU.cleanup_previous()
    assert not bak.exists()
    monkeypatch.setattr(shutil, "rmtree", real)
    AU.cleanup_previous()                                            # the next start takes the rest away
    assert [p.name for p in tmp_path.iterdir()] == ["Meshpool.app"]


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_helper_removes_an_old_copy_only_under_another_name(monkeypatch, tmp_path):
    apps, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    (apps / "Meshpool.app.previous").mkdir()
    assert AU.begin_apply()["ok"] and len(launched) == 1
    stubs = _make_stubs(tmp_path, "exit 0", "exit 1")
    asked = tmp_path / "mv.log"
    (stubs / "mv").write_text(f'#!/bin/bash\necho "$@" >> "{asked}"\nexec {shutil.which("mv")} "$@"\n', encoding="utf-8")
    (stubs / "mv").chmod(0o755)
    _run_helper(Path(launched[0][-1]), stubs, {}, short_wait=True)
    assert (old / "v").read_text(encoding="utf-8") == "old"
    first = asked.read_text(encoding="utf-8").splitlines()[0]
    assert first.startswith(f"{old}.previous {apps}/.Meshpool.app.gone."), first
    assert sorted(p.name for p in apps.iterdir()) == ["Meshpool.app"]


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_an_app_that_appears_late_still_has_three_minutes_to_start(monkeypatch, tmp_path):
    """It is seen after 28 s and is ready 160 s later. Time is counted in looks here, two in a second."""
    _, old, launched, _ = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    looks, pid_file, started = tmp_path / "looks", tmp_path / "app.pid", AU.started_path()
    body = (f'n=$(( $(cat "{looks}" 2>/dev/null || echo 0) + 1 )); echo $n > "{looks}"\n'
            f'[ $n -ge 56 ] || exit 1\n'
            f'[ $n -lt 376 ] || printf \'{{"bundle": "%s", "version": "0.2.0", "pid": %s}}\' "{old}" "$(cat "{pid_file}")" > "{started}"\n'
            f'cat "{pid_file}"\n')
    stubs = _make_stubs(tmp_path, "exit 0", body)
    (stubs / "sleep").write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
    (stubs / "sleep").chmod(0o755)
    app = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    pid_file.write_text(str(app.pid), encoding="utf-8")
    try:
        r = _run_helper(Path(launched[0][-1]), stubs, {})
    finally:
        app.kill()
        app.wait(5)
    assert r.returncode == 0 and (old / "v").read_text(encoding="utf-8") == "new"


# ------------------------------------------------------------------ rollback retry after 1 day or checksum change

def test_rolled_back_release_retries_after_checksum_change_or_one_day(monkeypatch, tmp_path):
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    now = [1_700_000_000.0]
    monkeypatch.setattr(AU.time, "time", lambda: now[0])

    assert AU.begin_apply()["ok"] and len(launched) == 1
    # Simulate helper rolling back after a transient startup failure (e.g. ports busy).
    (AU.udir() / "result.json").write_text(
        json.dumps({"ok": False, "message": "The new meshpool did not start, so the old one was put back.",
                    "rolled_back": True}),
        encoding="utf-8",
    )
    AU._ST.clear()
    AU._CFG.pop("loaded_for", None)
    AU._load()
    assert AU._ST["state"] == "failed"

    # Immediately after rollback, automatic tick skips it (no tight retry loop).
    before = state["downloads"]
    AU.tick()
    assert AU._ST["state"] == "failed" and state["downloads"] == before

    # After 24 hours, the same tag is reconsidered automatically.
    now[0] += AU.BACKOFF_MAX + 1
    AU.tick()
    assert AU._ST["state"] == "ready" and state["downloads"] == before + 1

    # Roll back a second time, then replace the release asset checksum under the same tag: retries immediately.
    assert AU.begin_apply()["ok"]
    (AU.udir() / "result.json").write_text(
        json.dumps({"ok": False, "message": "The new meshpool did not start, so the old one was put back.",
                    "rolled_back": True}),
        encoding="utf-8",
    )
    AU._ST.clear()
    AU._CFG.pop("loaded_for", None)
    AU._load()
    assert AU._ST["state"] == "failed"
    before2 = state["downloads"]
    state["payload"] = b"replacement dmg bytes"
    state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
    AU.tick()
    assert AU._ST["state"] == "ready" and state["downloads"] == before2 + 1


def _put_back():
    """The helper put the old app back, and the app starts again."""
    (AU.udir() / "result.json").write_text(
        json.dumps({"ok": False, "message": "The new meshpool did not start, so the old one was put back.",
                    "rolled_back": True, "sha256": AU._ST["sha256"]}), encoding="utf-8")
    _started_again()


def _started_again():
    AU._ST.clear()
    AU._CFG.pop("loaded_for", None)
    AU._load()


@pytest.mark.parametrize("other_files", [False, True])
def test_a_version_that_was_put_back_is_not_installed_by_a_later_quit(monkeypatch, tmp_path, other_files):
    """At a quit it is tried without a window on an empty data folder. It passed that once already, and then did not start
    with the person's own data. Only "Restart to update" tries it again; that one puts the old app back."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    now = [1_700_000_000.0]
    monkeypatch.setattr(AU.time, "time", lambda: now[0])
    assert AU.begin_apply()["ok"] and len(launched) == 1
    _put_back()
    if other_files:                                                    # the release was mended under the same name
        state["payload"] = b"replacement dmg bytes"
        state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
    else:
        now[0] += AU.BACKOFF_MAX + 1
    AU.tick()
    assert AU._ST["state"] == "ready"
    _started_again()
    AU.on_quit()
    assert len(launched) == (2 if other_files else 1)
    if not other_files:
        assert "the old one was put back" in AU._ST["error"]            # Settings says why it waits for the button
        assert AU._ST["state"] == "ready" and AU.begin_apply()["ok"] and len(launched) == 2


@pytest.mark.parametrize("between", ["downloads switched off and on", "a day without a network", "replaced while it came"])
def test_a_version_that_was_put_back_is_known_again_by_its_files(monkeypatch, tmp_path, between):
    """Each of these took the note away that the version had not started, and a quit installed it."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    now = [1_700_000_000.0]
    monkeypatch.setattr(AU.time, "time", lambda: now[0])
    first = state["sha"]
    if between == "replaced while it came":                             # the checksums were read before, the file came after
        AU._drop(dict(AU._ST))
        state["payload"] = b"replacement dmg bytes"
        state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
        with monkeypatch.context() as m:
            m.setattr(U, "_sums", lambda v: {"Meshpool.dmg": first})
            AU.tick()
        assert AU._ST["state"] == "ready"
    assert AU.begin_apply()["ok"] and len(launched) == 1
    _put_back()
    if between == "replaced while it came":
        AU.tick()
        assert AU._ST["state"] == "failed"                              # the same files are still published, so they wait too
    else:
        now[0] += AU.BACKOFF_MAX + 1
        with monkeypatch.context() as m:
            if between == "a day without a network":
                def no_network(v):
                    raise OSError("no network")
                m.setattr(U, "_sums", no_network)
            else:
                m.setattr(AU, "settings", lambda: {"auto_download": False, "install_on_quit": True})
            AU.tick()
        assert AU._ST["state"] in ("failed", "available")
    now[0] += AU.BACKOFF_MAX + 1
    AU.tick()
    assert AU._ST["state"] == "ready"
    _started_again()
    AU.on_quit()
    assert len(launched) == 1 and "the old one was put back" in AU._ST["error"]


def test_an_older_version_that_was_put_back_is_not_forgotten_for_a_newer_one(monkeypatch, tmp_path):
    """The first did not start, the next did not either and was taken off the page: the first is the newest again."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    now = [1_700_000_000.0]
    monkeypatch.setattr(AU.time, "time", lambda: now[0])
    first = (state["payload"], state["sha"])
    assert AU.begin_apply()["ok"]
    _put_back()
    state["payload"] = b"the next version"
    state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
    state["tags"], state["newest"] = ["v0.2.0", "v0.3.0"], "v0.3.0"
    AU.tick()
    assert AU._ST["tag"] == "v0.3.0" and AU.begin_apply()["ok"] and len(launched) == 2
    _put_back()
    state["payload"], state["sha"] = first
    state["tags"], state["newest"] = ["v0.2.0"], "v0.2.0"
    for _ in range(3):
        now[0] += AU.BACKOFF_MAX + 1
        AU.tick()
    assert AU._ST["state"] == "ready" and AU._ST["tag"] == "v0.2.0"
    AU.on_quit()
    assert len(launched) == 2


def test_a_version_that_ended_the_entry_before_it_was_put_back_is_known_too(monkeypatch, tmp_path):
    """The new version opened far enough to note that it is installed, then gave no sign of life."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    with monkeypatch.context() as m:
        m.setattr(AU.MH, "__version__", "0.2.0")
        _started_again()
    assert AU._ST["state"] == "idle"
    (AU.udir() / "result.json").write_text(json.dumps({"ok": False, "message": "the old one was put back", "rolled_back": True,
                                                       "sha256": state["sha"]}), encoding="utf-8")
    _started_again()
    AU.tick()
    assert AU._ST["state"] == "ready"
    AU.on_quit()
    assert len(launched) == 1 and AU.begin_apply()["ok"] and len(launched) == 2


def test_a_result_that_comes_after_the_same_version_was_downloaded_again_counts_too(monkeypatch, tmp_path):
    """The old app is back and has the version ready again before the helper wrote that it did not start."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    with monkeypatch.context() as m:
        m.setattr(AU.MH, "__version__", "0.2.0")
        _started_again()
    _started_again()
    AU.tick()
    assert AU._ST["state"] == "ready" and not AU._ST["install_failures"]
    (AU.udir() / "result.json").write_text(json.dumps({"ok": False, "message": "the old one was put back", "rolled_back": True,
                                                       "sha256": state["sha"]}), encoding="utf-8")
    AU.on_quit()
    assert len(launched) == 1 and AU.begin_apply()["ok"] and len(launched) == 2


def test_a_press_on_the_button_during_a_check_keeps_the_files(monkeypatch, tmp_path):
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    AU._note(put_back={state["sha"]: "the old one was put back"})
    staged = Path(AU._ST["staged"])

    def sums(v):                                                       # mended meanwhile, and the button is pressed
        assert AU.begin_apply()["ok"]
        return {"Meshpool.dmg": "0" * 64}
    monkeypatch.setattr(U, "_sums", sums)
    AU.tick()
    assert AU._ST["state"] == "installing" and staged.exists() and len(launched) == 1


def test_a_mended_release_is_offered_while_the_bad_one_waits(monkeypatch, tmp_path):
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    now = [1_700_000_000.0]
    monkeypatch.setattr(AU.time, "time", lambda: now[0])
    assert AU.begin_apply()["ok"]
    _put_back()
    now[0] += AU.BACKOFF_MAX + 1
    AU.tick()
    AU.tick()                                                          # the same files: nothing is downloaded again
    n = state["downloads"]
    assert AU._ST["state"] == "ready" and n == 2
    state["payload"] = b"replacement dmg bytes"
    state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
    AU.tick()
    assert AU._ST["state"] == "ready" and state["downloads"] == n + 1 and not AU._ST["error"]
    AU.on_quit()
    assert len(launched) == 2


def test_an_open_settings_page_does_not_bring_back_the_last_result(monkeypatch, tmp_path):
    """The page had read the last result when the next install removed it, and then wrote it back as seen."""
    _, _, launched, _ = _setup_mac(monkeypatch, tmp_path)
    (AU.udir() / "result.json").write_text(json.dumps({"ok": False, "message": "old", "rolled_back": True}), encoding="utf-8")
    real, was_read, go_on = AU._read_result, threading.Event(), threading.Event()

    class Lock:                                          # lets the page go on once the install waits for it
        def __init__(self, inner):
            self.inner = inner

        def __enter__(self):
            if threading.current_thread() is page or not self.inner.acquire(blocking=False):
                if threading.current_thread() is not page:
                    go_on.set()
                self.inner.acquire()
            return self

        def __exit__(self, *a):
            self.inner.release()

    def slow():
        r = real()
        if threading.current_thread() is page and not was_read.is_set():
            was_read.set()
            go_on.wait(10)
        return r
    page = threading.Thread(target=lambda: AU.status(consume=True), daemon=True)
    monkeypatch.setattr(AU, "_read_result", slow)
    monkeypatch.setattr(AU, "_LOCK", Lock(AU._LOCK))
    page.start()
    assert was_read.wait(10) and AU.begin_apply()["ok"]
    assert go_on.is_set()                                # the install did wait
    page.join(10)
    assert not page.is_alive() and not (AU.udir() / "result.json").exists()


def _result(**more):
    (AU.udir() / "result.json").write_text(json.dumps({"ok": False, "message": "it did not start", **more}), encoding="utf-8")


def test_the_next_install_keeps_what_the_last_result_says_about_the_files(monkeypatch, tmp_path):
    """Nobody had read it: the next version was ready and its button pressed before."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    for start in (AU.begin_apply, lambda: AU.mark_installing("v0.4.0", "0.4.0", "code")):
        bad = f"{len(AU._ST.get('put_back') or {}):064d}"
        _result(rolled_back=True, sha256=bad)
        assert start()
        assert bad in AU._ST["put_back"] and not (AU.udir() / "result.json").exists()
        AU._ST["state"] = "ready"


def test_an_install_in_place_is_not_told_the_result_of_an_older_one(monkeypatch, tmp_path):
    _setup_mac(monkeypatch, tmp_path)
    _result()
    assert AU.mark_installing("v0.4.0", "0.4.0", "code")
    _started_again()
    assert "it did not start" not in AU._ST["error"]


def test_files_that_could_not_be_taken_back_are_not_put_in_by_a_quit(monkeypatch, tmp_path):
    """The old app was put in its place by hand, as the message says."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    shutil.rmtree(AU._ST["stage_root"])
    _result(did_not_start=True, sha256=state["sha"])
    now = time.time() + 2 * AU.BACKOFF_MAX
    _started_again()
    monkeypatch.setattr(AU.time, "time", lambda: now)
    AU.tick()
    assert AU._ST["state"] == "ready"
    AU.on_quit()
    assert len(launched) == 1


def test_a_download_deleted_by_hand_is_not_called_one_that_did_not_start(monkeypatch, tmp_path):
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    Path(AU._ST["file"]).unlink()
    _started_again()
    assert not AU._ST.get("put_back")
    now = time.time() + 2 * AU.BACKOFF_MAX
    monkeypatch.setattr(AU.time, "time", lambda: now)
    AU.tick()
    AU.on_quit()
    assert len(launched) == 2


@pytest.mark.parametrize("asks", ["check", "button"])
def test_a_list_from_before_a_version_came_out_does_not_withdraw_it(monkeypatch, tmp_path, asks):
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    fresh, old_list = U.check, []

    def check(force=False, timeout=None):
        got = fresh(force)
        if not old_list:                                 # this answer is on its way while another check is done
            old_list.append(got)
            state["tags"], state["newest"] = ["v0.2.0", "v0.3.0"], "v0.3.0"
            state["payload"] = b"the next version"
            state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
            time.sleep(0.02)
            AU.tick()
            assert AU._ST["state"] == "ready" and AU._ST["tag"] == "v0.3.0"
            if asks == "button":                         # what was ready is not published any more, the newer one is
                got = {**got, "tag": "v0.1.5", "tags": ["v0.1.5"]}
        return got
    monkeypatch.setattr(U, "check", check)
    if asks == "check":
        AU.tick()
    else:
        assert not AU.begin_apply()["ok"] and not launched
    assert AU._ST["state"] == "ready" and AU._ST["tag"] == "v0.3.0" and Path(AU._ST["staged"]).exists()


def test_a_version_withdrawn_while_it_came_is_not_put_in(monkeypatch, tmp_path):
    """The next check was under way when the download ended, and its list was taken for one from before the version came out."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    AU._drop(dict(AU._ST))
    offer, fresh, real = U.check(), U.check, AU._open_range
    asked, came = threading.Event(), threading.Event()

    def slow(url, start):
        assert asked.wait(20)
        return real(url, start)

    def check(force=False, timeout=None):
        got = {**fresh(force), "tag": "v0.1.0", "latest": "0.1.0", "newer": False, "tags": ["v0.1.0"]}
        asked.set()
        assert came.wait(20)
        return got
    monkeypatch.setattr(AU, "_open_range", slow)
    monkeypatch.setattr(U, "check", check)

    def download():
        AU.pipeline(offer, download=True)
        came.set()
    t = threading.Thread(target=download)
    t.start()
    time.sleep(0.02)
    AU.tick()
    t.join(20)
    assert AU._ST["state"] == "withdrawn"
    AU.on_quit()
    assert not launched


@pytest.mark.parametrize("asks", ["check", "button"])
def test_a_newer_version_that_gets_ready_while_an_old_one_is_withdrawn_stays(monkeypatch, tmp_path, asks):
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    fresh, real, others = U.check, AU._withdraw, []
    monkeypatch.setattr(U, "check", lambda force=False, timeout=None: {**fresh(force), "tag": "v0.1.5", "tags": ["v0.1.5"], "newer": False})

    def another():
        monkeypatch.setattr(U, "check", fresh)
        state["tags"], state["newest"] = ["v0.3.0"], "v0.3.0"
        state["payload"] = b"the next version"
        state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
        AU.pipeline(fresh(), download=True)

    def withdraw(st):
        if not others:
            others.append(threading.Thread(target=another))
            others[0].start()
            others[0].join(1)                            # it has to wait now; without that it gets its version ready here
        real(st)
    monkeypatch.setattr(AU, "_withdraw", withdraw)
    AU.tick() if asks == "check" else AU.begin_apply()
    others[0].join(20)
    assert AU._ST["state"] == "ready" and AU._ST["tag"] == "v0.3.0" and Path(AU._ST["staged"]).exists()


def test_the_wait_ends_when_other_files_are_published_than_the_ones_that_were_tried(monkeypatch, tmp_path):
    """The sums changed while the file came, so the one that was tried stands in the second list."""
    good, tried = {"Meshpool.dmg": "a" * 64}, {"Meshpool.dmg": hashlib.sha256(b"x").hexdigest()}
    f = tmp_path / "Meshpool.dmg"
    f.write_bytes(b"x")
    monkeypatch.setattr(U, "_fresh_sums", lambda v: tried)
    ctx = {"sums_fp": AU._fp(good)}
    assert AU._checked(f, f.name, {}, good, ctx) == tried[f.name] and ctx["sums_fp"] == AU._fp(tried)
    ctx = {"sums_fp": "as it was"}
    assert AU._checked(f, f.name, {}, tried, ctx) and ctx["sums_fp"] == "as it was"


def test_settings_say_that_files_which_did_not_start_wait_for_the_button(monkeypatch, tmp_path):
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    assert AU.status()["install_failures"] == 0
    _result(rolled_back=True, sha256=state["sha"])
    for _ in range(2):
        s = AU.status(consume=True)
        assert s["state"] == "ready" and s["install_failures"] == 1 and s["error"] == "it did not start"


def test_settings_that_are_in_use_are_not_moved_aside(monkeypatch, tmp_path):
    AU.udir().mkdir(parents=True, exist_ok=True)
    p = AU.udir() / "settings.json"
    p.write_text('{"auto_download": false}', encoding="utf-8")
    real = Path.read_bytes

    def busy(self):
        if self.name == p.name:
            raise PermissionError(13, "in use")
        return real(self)
    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", busy)
        AU.settings()
    assert AU.settings()["auto_download"] is False and [x.name for x in AU.udir().glob("settings*")] == ["settings.json"]


def test_one_setting_is_saved_without_the_other(monkeypatch, tmp_path):
    """The other one was written too, as it was read before: with its default when the file was in use just then."""
    AU.udir().mkdir(parents=True, exist_ok=True)
    p = AU.udir() / "settings.json"
    p.write_text('{"install_on_quit": false}', encoding="utf-8")
    monkeypatch.setattr(AU, "_read_settings", lambda: {})
    AU.save_settings({"auto_download": False})
    assert json.loads(p.read_text(encoding="utf-8")) == {"install_on_quit": False, "auto_download": False}

    def busy(self):
        raise PermissionError(13, "in use")
    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", busy)
        with pytest.raises(Exception, match="in use"):
            AU.save_settings({"auto_download": True})
    assert json.loads(p.read_text(encoding="utf-8")) == {"install_on_quit": False, "auto_download": False}
    assert {x.name for x in AU.udir().glob("settings*")} <= {"settings.json", "settings.json.lock"}       # nothing was set aside as damaged


@pytest.mark.skipif(sys.platform != "win32", reason="only there a reader keeps others out")
def test_a_file_in_use_for_a_moment_is_read_a_moment_later(monkeypatch, tmp_path):
    from meshpool_harness import fsio
    p = tmp_path / "a.json"
    p.write_text("[1]", encoding="utf-8")
    real, left = Path.read_bytes, [1, 1]

    def busy(self):
        if left:
            left.pop()
            raise PermissionError(13, "in use")
        return real(self)
    monkeypatch.setattr(Path, "read_bytes", busy)
    assert fsio.read_json(p) == [1]


def test_an_install_cut_off_at_its_start_is_not_blamed_for_an_older_one(monkeypatch, tmp_path):
    """The result of the last install was still there when the next one was saved as begun. After a power cut in between,
    the next start read it, and a good download was thrown away for a day."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    (AU.udir() / "result.json").write_text(json.dumps({"ok": False, "message": "old", "rolled_back": True}), encoding="utf-8")

    class PowerCut(BaseException):
        pass

    def cut(*a, **k):
        raise PowerCut
    monkeypatch.setattr(AU, "launch_helper", cut)
    with pytest.raises(PowerCut):
        AU.begin_apply()
    _started_again()
    assert AU._ST["state"] == "ready" and AU._ST["error"] != "old", AU._ST


def test_a_result_that_comes_after_the_app_has_opened_counts_too(monkeypatch, tmp_path):
    """The old app was opened by hand while the helper still removed the version that had not started."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    now = [1_700_000_000.0]
    monkeypatch.setattr(AU.time, "time", lambda: now[0])
    staged = Path(AU._ST["staged"])
    assert AU.begin_apply()["ok"] and len(launched) == 1
    shutil.rmtree(staged)                                              # the helper has it
    _started_again()
    (AU.udir() / "result.json").write_text(json.dumps({"ok": False, "message": "the old one was put back", "rolled_back": True,
                                                       "sha256": state["sha"]}), encoding="utf-8")
    assert AU.status(consume=True)["last_result"]["rolled_back"]
    now[0] += AU.BACKOFF_MAX + 1
    AU.tick()
    assert AU._ST["state"] == "ready"
    AU.on_quit()
    assert len(launched) == 1 and "the old one was put back" in AU._ST["error"]


def test_no_version_that_was_put_back_is_ever_forgotten(monkeypatch, tmp_path):
    _setup_mac(monkeypatch, tmp_path)
    for i in range(60):
        AU._put_back(f"{i:064x}", "the old one was put back")
    _started_again()
    assert all(AU._did_not_start(f"{i:064x}") for i in range(60))


def test_an_older_check_does_not_remove_a_newer_update(monkeypatch, tmp_path):
    """It looked at the mended files of the version that waited, while another check downloaded the next version."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    AU._note(put_back={state["sha"]: "the old one was put back"})
    nested = []

    def sums(v):
        if not nested:
            nested.append(1)
            state["payload"] = b"the next version"
            state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
            state["tags"], state["newest"] = ["v0.2.0", "v0.3.0"], "v0.3.0"
            AU.tick()
            assert AU._ST["state"] == "ready" and AU._ST["tag"] == "v0.3.0"
            return {"Meshpool.dmg": "0" * 64}
        return {"Meshpool.dmg": state["sha"]}
    monkeypatch.setattr(U, "_sums", sums)
    AU.tick()
    assert AU._ST["state"] == "ready" and AU._ST["tag"] == "v0.3.0" and Path(AU._ST["staged"]).exists()


def test_a_slower_check_keeps_the_newer_update_of_a_faster_one(monkeypatch, tmp_path):
    """It had just removed the files of the version that waited when another check had the next version ready."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    AU._note(put_back={state["sha"]: "the old one was put back"})
    state["payload"] = b"replacement dmg bytes"
    state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
    real, offer = AU._failed_may_wait, []

    def another_check(v, manual):
        if not offer:
            offer.append(v["tag"])
            state["tags"], state["newest"] = ["v0.2.0", "v0.3.0"], "v0.3.0"
            AU.tick()
            assert AU._ST["state"] == "ready" and AU._ST["tag"] == "v0.3.0"
        return real(v, manual)
    monkeypatch.setattr(AU, "_failed_may_wait", another_check)
    AU.tick()
    assert offer == ["v0.2.0"]
    assert AU._ST["state"] == "ready" and AU._ST["tag"] == "v0.3.0" and Path(AU._ST["staged"]).exists()


def test_a_mended_release_with_another_file_name_is_downloaded(monkeypatch, tmp_path):
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    AU._note(put_back={state["sha"]: "the old one was put back"})
    state["payload"] = b"replacement dmg bytes"
    state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
    new = {"Meshpool-arm64.dmg": state["sha"]}
    monkeypatch.setattr(U, "_asset", lambda v: {**v["assets"][0], "name": "Meshpool-arm64.dmg", "size": len(state["payload"])})
    monkeypatch.setattr(U, "_sums", lambda v: new)
    monkeypatch.setattr(U, "_fresh_sums", lambda v: new)
    AU.tick()
    assert AU._ST["state"] == "ready" and AU._ST["sha256"] == state["sha"] and not AU._ST["error"]


@pytest.mark.parametrize("sha", ["f" * 64, ""])                         # the version before wrote none
def test_an_old_result_that_cannot_be_removed_is_not_about_the_next_version(monkeypatch, tmp_path, sha):
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    (AU.udir() / "result.json").write_text(json.dumps({"ok": False, "message": "old", "rolled_back": True, "sha256": sha}),
                                           encoding="utf-8")
    real = Path.unlink

    def unlink(p, *a, **k):
        if p.name == "result.json":
            raise PermissionError(p)
        return real(p, *a, **k)

    class PowerCut(BaseException):
        pass

    def cut(*a, **k):
        raise PowerCut
    with monkeypatch.context() as m:
        m.setattr(Path, "unlink", unlink)
        m.setattr(AU, "launch_helper", cut)
        with pytest.raises(PowerCut):
            AU.begin_apply()
    _started_again()
    if sha:
        assert AU._ST["state"] == "ready" and AU._ST["error"] != "old", AU._ST
    assert AU._did_not_start(sha) == bool(sha) and not AU._did_not_start(state["sha"])


def test_a_download_that_a_check_replaced_is_not_started_as_the_old_one(monkeypatch, tmp_path):
    """While the button asks whether the release is still there, a check replaces its files under the same name."""
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    AU._note(put_back={state["sha"]: "the old one was put back"})

    def replaced(st):
        state["payload"] = b"replacement dmg bytes"
        state["sha"] = hashlib.sha256(state["payload"]).hexdigest()
        AU.tick()
        return "ok"
    with monkeypatch.context() as m:
        m.setattr(AU, "_reconfirm", replaced)
        r = AU.begin_apply()
    assert not r["ok"] and not launched and AU._ST["state"] == "ready" and AU._ST["sha256"] == state["sha"]
    assert AU.begin_apply()["ok"] and state["sha"] in Path(launched[0][-1]).read_text(encoding="utf-8")


def test_a_power_cut_before_the_helper_wrote_its_result_does_not_lead_to_an_install_at_a_quit(monkeypatch, tmp_path):
    """The old app is back and the new files are gone, but nothing says why."""
    import shutil
    _, _, launched, state = _setup_mac(monkeypatch, tmp_path)
    now = [1_700_000_000.0]
    monkeypatch.setattr(AU.time, "time", lambda: now[0])
    assert AU.begin_apply()["ok"] and len(launched) == 1
    shutil.rmtree(AU._ST["stage_root"])
    _started_again()
    assert AU._ST["state"] == "failed"
    now[0] += 2 * AU.BACKOFF_MAX
    AU.tick()
    assert AU._ST["state"] == "ready"
    AU.on_quit()
    assert len(launched) == 1
    assert AU.begin_apply()["ok"] and len(launched) == 2
