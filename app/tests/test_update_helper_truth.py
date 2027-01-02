"""Regression tests for Mac update helper lock sharing, rollback reporting and Windows timeout stage retention."""
from __future__ import annotations

import contextlib
import functools
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from pathlib import Path

import pytest

from meshpool_harness import autoupdate as AU
from meshpool_harness import updater as U
from tests.test_install_keeps_old_app import ROOT, _make_existing_app, _setup_mac_env, needs_sh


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


def _setup_mac(monkeypatch, tmp_path, apps=None, tag="v0.2.0", bundle_name="Meshpool.app",
               needs_admin=False, exe_body=None):
    apps = apps or (tmp_path / "Applications")
    old = apps / bundle_name
    if not old.exists():
        old.mkdir(parents=True)
        (old / "v").write_text("old", encoding="utf-8")
    payload = b"dmg bytes"
    sha = hashlib.sha256(payload).hexdigest()

    def release():
        return {
            "ok": True, "current": "0.1.0", "latest": tag.lstrip("v"), "tag": tag, "newer": True,
            "kind": "mac-app", "url": "https://example.com/r", "prerelease": False, "tags": [tag],
            "checked_at": time.time(), "pending_restart": False,
            "assets": [{"name": "Meshpool.dmg", "url": "https://example.com/d", "size": len(payload)},
                       {"name": U.SUMS, "url": "https://example.com/s"}],
        }

    def stage_mac(dmg, v, b, work):
        root = (work / "stage") if needs_admin else (apps / f".Meshpool-update-{v['tag'].lstrip('v')}")
        staged = root / bundle_name
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "v").write_text("new", encoding="utf-8")
        if exe_body is not None:
            exe = staged / "Contents" / "MacOS" / "Meshpool"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_text(f"#!/bin/bash\n{exe_body}\n", encoding="utf-8")
            exe.chmod(0o755)
        return {"staged": str(staged), "stage_root": str(root), "needs_admin": needs_admin, "bundle": str(b)}

    launched = []
    monkeypatch.setattr(U, "kind", lambda: "mac-app")
    monkeypatch.setattr(U, "check", lambda force=False, timeout=None: release())
    monkeypatch.setattr(U, "_sums", lambda v: {"Meshpool.dmg": sha})
    monkeypatch.setattr(U, "_fresh_sums", lambda v: {"Meshpool.dmg": sha})
    monkeypatch.setattr(U, "_asset", lambda v: v["assets"][0])
    monkeypatch.setattr(AU, "mac_bundle", lambda: old)
    monkeypatch.setattr(AU, "read_manifest", lambda v, s: {"runtime_changed": True})
    monkeypatch.setattr(AU, "_open_range", lambda url, start: _Resp(payload, start))
    monkeypatch.setattr(AU, "stage_mac", stage_mac)
    monkeypatch.setattr(AU, "verify_staged_mac", lambda staged, cur, v: None)
    monkeypatch.setattr(AU, "_launch_detached", launched.append)

    AU.pipeline(release(), download=True)
    assert AU._ST["state"] == "ready"
    return apps, old, launched


def _make_stubs(tmp_path, open_body="exit 0", pgrep_body="exit 0", xattr_body="exit 1", osascript_body=None):
    stubs = tmp_path / "bin"
    stubs.mkdir(exist_ok=True)
    items = [("open", open_body), ("true_cs", "exit 0"), ("fake_xattr", xattr_body)]
    if pgrep_body is not None:
        items.append(("pgrep", pgrep_body))
    if osascript_body is not None:
        items.append(("fake_osascript", osascript_body))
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
    if (stubs / "fake_osascript").exists():
        text = text.replace("/usr/bin/osascript", str(stubs / "fake_osascript"))
    if short_wait:
        text = text.replace("seq 1 420", "seq 1 3")
    script_path.write_text(text, encoding="utf-8")
    env = dict(os.environ, PATH=f"{stubs}:{os.environ['PATH']}", **extra_env)
    return subprocess.run(["/bin/bash", str(script_path)], env=env, timeout=30, check=False)


def _wait_for(path: Path, proc: subprocess.Popen):
    end = time.monotonic() + 15
    while not path.exists() and time.monotonic() < end:
        assert proc.poll() is None, proc.communicate()
        time.sleep(0.05)
    assert path.exists()


# ------------------------------------------------------------------ Fault 1: Mac install lock sharing

@needs_sh
@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_helper_leaves_update_when_shell_installer_holds_lock(monkeypatch, tmp_path):
    held, go = tmp_path / "held", tmp_path / "go"
    real_mv = shutil.which("mv")
    mv_body = (
        'case "$2" in\n'
        f'  *.previous) "{real_mv}" "$@"; touch "{held}"; while [ ! -e "{go}" ]; do sleep 0.1; done ;;\n'
        f'  *) exec "{real_mv}" "$@" ;;\n'
        'esac\n'
    )
    inst = tmp_path / "inst"
    inst.mkdir()
    env, apps, _ = _setup_mac_env(inst, ditto_body='cp -R "$1" "$2"\n', mv_body=mv_body)
    app = _make_existing_app(apps, "Meshpool.app", "old-version")

    _, _, launched = _setup_mac(monkeypatch, tmp_path, apps=apps)
    stage_root = Path(AU._ST["stage_root"])
    AU.on_quit()
    assert len(launched) == 1
    script = Path(launched[0][-1])

    # Start install.sh --app and pause right after it moves Meshpool.app to Meshpool.app.previous.
    installer = subprocess.Popen(
        ["sh", str(ROOT / "install.sh"), "--app"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        stdin=subprocess.DEVNULL, start_new_session=True,
    )
    try:
        _wait_for(held, installer)
        bak = apps / "Meshpool.app.previous"
        lock = apps / ".meshpool.installing"
        assert bak.is_dir() and not app.exists() and lock.is_file()

        # Run the in-app update helper while install.sh holds the lock.
        stubs = _make_stubs(tmp_path)
        r = _run_helper(script, stubs, {})
        assert r.returncode != 0
        # The helper must not delete install.sh's .previous backup or its lock, and must keep its own stage.
        assert bak.is_dir() and (bak / "Contents" / "version.txt").read_text(encoding="utf-8").strip() == "old-version"
        assert lock.read_text(encoding="utf-8").strip() == str(installer.pid)
        assert stage_root.is_dir()
        res = json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))
        assert res["ok"] is False and not res.get("rolled_back")
        assert "another install" in res["message"].lower() or "next time" in res["message"].lower()

        go.touch()
        out = "".join(installer.communicate(timeout=30))
        assert installer.returncode == 0, out
    finally:
        go.touch()
        if installer.poll() is None:
            os.killpg(installer.pid, signal.SIGKILL)
            installer.communicate(timeout=5)

    assert (app / "Contents" / "version.txt").read_text(encoding="utf-8").strip() == "new-version"
    assert (apps / "Meshpool.app.previous" / "Contents" / "version.txt").read_text(encoding="utf-8").strip() == "old-version"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_a_second_helper_leaves_the_record_of_the_first(monkeypatch, tmp_path):
    """The one that finds the lock taken stops. The app it opens must still see the first one at work, or it removes the
    copy the first one may have to put back."""
    apps, _, launched = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    first = subprocess.Popen(["/bin/sh", "-c", "sleep 60; :"], start_new_session=True)
    try:
        (apps / ".meshpool.installing").write_text(f"{first.pid}\n", encoding="utf-8")
        AU.helper_pid_path().write_text(f"{first.pid}\n", encoding="utf-8")
        r = _run_helper(Path(launched[0][-1]), _make_stubs(tmp_path, pgrep_body="exit 1"), {})
        assert r.returncode == 2
        assert AU.helper_pid_path().read_text(encoding="utf-8").strip() == str(first.pid) and AU._helper_active()
    finally:
        os.killpg(first.pid, signal.SIGKILL)
        first.wait(timeout=5)


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_a_helper_gives_up_its_record_before_the_lock(monkeypatch, tmp_path):
    """With the lock gone first, the next helper could write its number just before this one removed the record."""
    apps, _, launched = _setup_mac(monkeypatch, tmp_path)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    lock, removed = apps / ".meshpool.installing", tmp_path / "removed"
    stubs = _make_stubs(tmp_path, pgrep_body="exit 1")
    (stubs / "rm").write_text(
        f'#!/bin/bash\n[ "${{@: -1}}" = {shlex.quote(str(AU.helper_pid_path()))} ] && '
        f'{{ [ -e {shlex.quote(str(lock))} ] && echo held || echo free; }} >> {shlex.quote(str(removed))}\n'
        f'exec {shutil.which("rm")} "$@"\n', encoding="utf-8")
    (stubs / "rm").chmod(0o755)
    _run_helper(Path(launched[0][-1]), stubs, {}, short_wait=True)
    assert removed.read_text(encoding="utf-8").split() == ["held"]
    assert not lock.exists() and not AU.helper_pid_path().exists()


@needs_sh
@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_helper_holds_lock_during_swap_and_releases_it_on_exit(monkeypatch, tmp_path):
    inst = tmp_path / "inst"
    inst.mkdir()
    env, apps, _ = _setup_mac_env(inst, ditto_body='cp -R "$1" "$2"\n')
    app = _make_existing_app(apps, "Meshpool.app", "old-version")
    _, _, launched = _setup_mac(monkeypatch, tmp_path, apps=apps)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    script = Path(launched[0][-1])

    held, go = tmp_path / "helper_held", tmp_path / "helper_go"
    open_body = f'touch "{held}"\nwhile [ ! -e "{go}" ]; do sleep 0.1; done\nexit 0\n'
    stubs = _make_stubs(tmp_path, open_body=open_body, pgrep_body="exit 1")

    text = script.read_text(encoding="utf-8")
    text = text.replace(f"PID={os.getpid()}", "PID=999999")
    text = text.replace("/usr/bin/codesign", str(stubs / "true_cs"))
    text = text.replace("/usr/bin/xattr", str(stubs / "fake_xattr"))
    text = text.replace("seq 1 420", "seq 1 2")
    script.write_text(text, encoding="utf-8")

    helper_env = dict(os.environ, PATH=f"{stubs}:{os.environ['PATH']}")
    helper = subprocess.Popen(["/bin/bash", str(script)], env=helper_env, start_new_session=True)
    try:
        _wait_for(held, helper)
        lock = apps / ".meshpool.installing"
        assert lock.read_text(encoding="utf-8").strip() == str(helper.pid)
        # Running install.sh while the helper holds the lock must be refused.
        inst_res = subprocess.run(
            ["sh", str(ROOT / "install.sh"), "--app"],
            env=env, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
        )
        assert inst_res.returncode != 0
        assert "Another install of meshpool is running" in (inst_res.stdout + inst_res.stderr)
        go.touch()
        helper.wait(timeout=30)
    finally:
        go.touch()
        if helper.poll() is None:
            os.killpg(helper.pid, signal.SIGKILL)
            helper.wait(timeout=5)

    # Lock is released even when the helper exits via rollback.
    assert not (apps / ".meshpool.installing").exists()
    assert (app / "Contents" / "version.txt").read_text(encoding="utf-8").strip() == "old-version"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_helper_clears_stale_lock_and_releases_lock_on_success(monkeypatch, tmp_path):
    apps, old, launched = _setup_mac(monkeypatch, tmp_path, exe_body='echo "__MESHPOOL_PROBE_OK__" && exit 0')
    lock = apps / ".meshpool.installing"
    lock.write_text("999999\n", encoding="utf-8")
    AU.on_quit()
    assert len(launched) == 1
    stubs = _make_stubs(tmp_path)
    r = _run_helper(Path(launched[0][-1]), stubs, {})
    assert r.returncode == 0
    assert (old / "v").read_text(encoding="utf-8") == "new"
    assert not lock.exists()


# ------------------------------------------------------------------ Fault 2: Mac rollback truth

_OSASCRIPT_APPROVE_THEN_CANCEL = (
    'n=$(cat "$OSA_CALLS" 2>/dev/null || echo 0)\n'
    'n=$((n + 1))\n'
    'echo "$n" > "$OSA_CALLS"\n'
    '[ "$n" -eq 1 ] || exit 1\n'
    'cmd=$("$PY" -c \'import re, sys; m = re.search(r"do shell script \\"(.*)\\" with administrator privileges", sys.argv[1]); '
    's = m.group(1).replace("\\\\\\"", "\\"").replace("\\\\\\\\", "\\\\"); print(s)\' "$2")\n'
    'exec /bin/bash -c "$cmd"\n'
)


_STARTS = 'echo "__MESHPOOL_PROBE_OK__"'
# what would pass in the folder it waits in: the check at a quit has to run the app in its own place
_FAILS_IN_PLACE = 'case "$0" in */.Meshpool-update-*) echo "__MESHPOOL_PROBE_OK__" ;; *) echo "not in $0" >&2; exit 1 ;; esac'


def _quit(monkeypatch, tmp_path, exe_body, pgrep_body="exit 1", **setup):
    """The app was quit with an update ready; its helper ran. What the folder and the next start hold after that."""
    apps, old, launched = _setup_mac(monkeypatch, tmp_path, exe_body=exe_body, **setup)
    sha = AU._ST["sha256"]
    AU.on_quit()
    assert len(launched) == 1
    opened = tmp_path / "opened"
    stubs = _make_stubs(tmp_path, open_body=f'touch "{opened}"', pgrep_body=pgrep_body)
    r = _run_helper(Path(launched[0][-1]), stubs, {})
    assert not opened.exists()                                        # somebody who quits gets no window
    res = json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))
    return r, apps, old, res, sha, launched


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
@pytest.mark.parametrize("exe_body", [_FAILS_IN_PLACE, "exit 1", "exit 0", 'echo "__MESHPOOL_PROBE_OK__"; exit 3', None])
def test_an_update_at_quit_that_does_not_start_in_its_place_is_taken_back(monkeypatch, tmp_path, exe_body):
    r, apps, old, res, sha, launched = _quit(monkeypatch, tmp_path, exe_body)
    assert r.returncode == 6
    assert (old / "v").read_text(encoding="utf-8") == "old"
    assert sorted(p.name for p in apps.iterdir()) == ["Meshpool.app"]
    assert res == {"ok": False, "message": "The new meshpool did not start, so the old one was put back.", "rolled_back": True, "sha256": sha}
    if exe_body == _FAILS_IN_PLACE:
        assert f"not in {old}/Contents/MacOS/Meshpool" in (AU.udir() / "apply.log").read_text(encoding="utf-8")

    AU._ST.clear()                                                    # the next start, of the old app
    AU._CFG.pop("loaded_for", None)
    AU._load()
    assert AU._ST["state"] == "failed" and "put back" in AU._ST["error"]
    AU.on_quit()
    assert len(launched) == 1                                         # the same one is not put in again by quitting


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_the_check_at_quit_uses_a_data_folder_of_its_own(monkeypatch, tmp_path):
    seen = tmp_path / "seen"
    monkeypatch.setenv("SEEN", str(seen))
    monkeypatch.setenv("MESHPOOL_CONFIG", "mine")
    body = 'echo "$MESHPOOL_HOME|$MESHPOOL_START_CHECK|$MESHPOOL_NO_UPDATE|${MESHPOOL_CONFIG-none}" > "$SEEN"; ' + _STARTS
    r, _, old, res, _, _ = _quit(monkeypatch, tmp_path, body)
    assert r.returncode == 0 and res["ok"] is True and (old / "v").read_text(encoding="utf-8") == "new"
    home, rest = seen.read_text(encoding="utf-8").strip().split("|", 1)
    assert rest == "1|1|none" and home and home != os.environ["MESHPOOL_HOME"]
    assert not Path(home).parent.exists()                             # and nothing of it stays


def _running(tmp_path, before):
    """pgrep -f, with one program running: before, and then the path of the app's program."""
    line = shlex.quote(f"{before}{tmp_path}/Applications/Meshpool.app/Contents/MacOS/Meshpool")
    return f'for p; do :; done; printf "%s\\n" {line} | grep -qE -- "$p" && echo 4242'


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_a_program_that_only_names_the_app_does_not_keep_one_that_does_not_start(monkeypatch, tmp_path):
    r, apps, old, res, _, _ = _quit(monkeypatch, tmp_path, "exit 1", pgrep_body=_running(tmp_path, "/usr/bin/scan "))
    assert r.returncode == 6 and res["rolled_back"] is True
    assert (old / "v").read_text(encoding="utf-8") == "old"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_a_new_app_that_somebody_opened_meanwhile_is_not_taken_away(monkeypatch, tmp_path):
    r, apps, old, res, _, _ = _quit(monkeypatch, tmp_path, "exit 1", pgrep_body=_running(tmp_path, ""))
    assert r.returncode == 0 and res["ok"] is True
    assert (old / "v").read_text(encoding="utf-8") == "new"
    assert (apps / "Meshpool.app.previous" / "v").read_text(encoding="utf-8") == "old"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_the_old_app_opened_before_the_swap_does_not_keep_one_that_does_not_start(monkeypatch, tmp_path):
    """Somebody quit and opened the app again at once: what runs is the old one, under the same path."""
    name = str(tmp_path / "Applications" / "Meshpool.app" / "Contents" / "MacOS" / "Meshpool")
    again = subprocess.Popen([name, "-c", "read _"], executable=shutil.which("bash"), stdin=subprocess.PIPE)
    try:
        r, _, old, res, _, _ = _quit(monkeypatch, tmp_path, "exit 1", pgrep_body=f'echo {again.pid}')
    finally:
        again.communicate()
    assert r.returncode == 6 and res["rolled_back"] is True and (old / "v").read_text(encoding="utf-8") == "old"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_the_old_app_opened_while_permission_is_asked_does_not_keep_one_that_does_not_start(monkeypatch, tmp_path):
    name = str(tmp_path / "Applications" / "Meshpool.app" / "Contents" / "MacOS" / "Meshpool")
    pid = tmp_path / "pid"
    opens = (f'if [ ! -e "{pid}" ]; then (exec -a "{name}" bash -c "sleep 60; :") > /dev/null 2>&1 & echo $! > "{pid}"; sleep 0.3; fi\n')
    yes = _OSASCRIPT_APPROVE_THEN_CANCEL.replace('[ "$n" -eq 1 ] || exit 1\n', "")
    apps, old, launched = _setup_mac(monkeypatch, tmp_path, needs_admin=True, exe_body="exit 1")
    AU.on_quit()
    stubs = _make_stubs(tmp_path, pgrep_body=f'cat "{pid}"', osascript_body=opens + yes)
    try:
        r = _run_helper(Path(launched[0][-1]), stubs, {"OSA_CALLS": str(tmp_path / "osa_calls"), "PY": sys.executable})
    finally:
        os.kill(int(pid.read_text()), signal.SIGKILL)
    res = json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))
    assert r.returncode == 6 and res["rolled_back"] is True and (old / "v").read_text(encoding="utf-8") == "old"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_room_for_a_few_letters_is_not_room_for_a_start(monkeypatch, tmp_path):
    import resource
    monkeypatch.setattr(subprocess, "run", functools.partial(subprocess.run, preexec_fn=lambda: (
        resource.setrlimit(resource.RLIMIT_FSIZE, (1_000_000, resource.RLIM_INFINITY)), signal.signal(signal.SIGXFSZ, signal.SIG_IGN))))
    r, _, old, res, _, _ = _quit(monkeypatch, tmp_path, 'head -c 3000000 /dev/zero > "$MESHPOOL_HOME.start" || exit 1; ' + _STARTS)
    assert r.returncode == 0 and res["ok"] is True and (old / "v").read_text(encoding="utf-8") == "new"


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_an_update_at_quit_that_cannot_be_taken_back_says_where_the_old_app_is(monkeypatch, tmp_path):
    apps, old, launched = _setup_mac(monkeypatch, tmp_path, needs_admin=True, exe_body="exit 1")
    AU.on_quit()
    calls = tmp_path / "osa_calls"
    stubs = _make_stubs(tmp_path, pgrep_body="exit 1", osascript_body=_OSASCRIPT_APPROVE_THEN_CANCEL)
    r = _run_helper(Path(launched[0][-1]), stubs, {"OSA_CALLS": str(calls), "PY": sys.executable})
    assert r.returncode == 6
    bak = apps / "Meshpool.app.previous"
    assert (bak / "v").read_text(encoding="utf-8") == "old"
    res = json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))
    assert res["ok"] is False and str(bak) in res["message"] and not res.get("rolled_back")
    assert res["did_not_start"] is True and res["sha256"] == AU._ST["sha256"]


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_quit_swap_uses_one_admin_prompt_and_keeps_backup(monkeypatch, tmp_path):
    apps, old, launched = _setup_mac(monkeypatch, tmp_path, needs_admin=True, exe_body=_STARTS)
    AU.on_quit()
    assert len(launched) == 1
    bak = apps / "Meshpool.app.previous"
    calls = tmp_path / "osa_calls"
    stubs = _make_stubs(tmp_path, osascript_body=_OSASCRIPT_APPROVE_THEN_CANCEL)
    r = _run_helper(Path(launched[0][-1]), stubs, {"OSA_CALLS": str(calls), "PY": sys.executable})
    assert r.returncode == 0
    assert int(calls.read_text(encoding="utf-8").strip()) == 1
    assert (old / "v").read_text(encoding="utf-8") == "new"
    assert (bak / "v").read_text(encoding="utf-8") == "old"
    res = json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))
    assert res["ok"] is True
    assert not res.get("rolled_back")
    assert "\u2014" not in res["message"]


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="needs bash")
def test_mac_reopen_rollback_cancelled_admin_prompt_reports_unrestored_and_skips_reopen(monkeypatch, tmp_path):
    apps, old, launched = _setup_mac(monkeypatch, tmp_path, needs_admin=True)
    assert AU.begin_apply()["ok"] and len(launched) == 1
    bak = apps / "Meshpool.app.previous"
    calls = tmp_path / "osa_calls"
    opened = tmp_path / "opened"
    stubs = _make_stubs(
        tmp_path,
        open_body='echo "$1" >> "$OPENED"\n',
        pgrep_body="exit 1",
        osascript_body=_OSASCRIPT_APPROVE_THEN_CANCEL,
    )
    r = _run_helper(
        Path(launched[0][-1]), stubs,
        {"OSA_CALLS": str(calls), "PY": sys.executable, "OPENED": str(opened)},
        short_wait=True,
    )
    assert r.returncode != 0
    assert int(calls.read_text(encoding="utf-8").strip()) == 2
    assert (old / "v").read_text(encoding="utf-8") == "new"
    assert (bak / "v").read_text(encoding="utf-8") == "old"
    assert opened.read_text(encoding="utf-8").splitlines() == [str(old)]
    res = json.loads((AU.udir() / "result.json").read_text(encoding="utf-8"))
    assert res["ok"] is False
    assert not res.get("rolled_back")
    assert "was put back" not in res["message"].lower()
    assert str(bak) in res["message"]
    assert "\u2014" not in res["message"]


# ------------------------------------------------------------------ Windows code update timeout retries preparation

def _make_code_release(tmp_path: Path, ver: str, init_text: str, name: str = "src.tgz") -> Path:
    root = tmp_path / f"rel-{ver}-{name}" / f"meshpool-harness-{ver}"
    files = {
        "app/meshpool_harness/__init__.py": init_text,
        "app/engines/e.py": f"engine = {ver!r}\n",
    }
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    tgz = tmp_path / name
    with tarfile.open(tgz, "w:gz") as tf:
        tf.add(root, arcname=root.name)
    return tgz


def _installed_win_app(tmp_path: Path, ver: str = "0.1.0") -> Path:
    app = tmp_path / "inst" / "app"
    (app.parent / "bin").mkdir(parents=True)
    (app.parent / "bin" / "meshpool.cmd").write_text("@echo off\n", encoding="utf-8")
    (app / "meshpool_harness").mkdir(parents=True)
    (app / "meshpool_harness" / "__init__.py").write_text(f'__version__ = "{ver}"\n', encoding="utf-8")
    (app / "engines").mkdir()
    (app / "engines" / "e.py").write_text(f"engine = {ver!r}\n", encoding="utf-8")
    return app


def _installed_ver(app: Path) -> str:
    text = (app / "meshpool_harness" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def test_windows_code_update_timeout_retries_preparation_without_redownload(monkeypatch, tmp_path):
    app = _installed_win_app(tmp_path, "0.1.0")
    gate = tmp_path / "slow.flag"
    gate.write_text("1", encoding="utf-8")
    tgz = _make_code_release(
        tmp_path, "0.2.0",
        '__version__ = "0.2.0"\n'
        "import os, time\n"
        f"if os.path.exists({str(gate)!r}):\n"
        "    time.sleep(10)\n",
    )
    sha = U._sha256(tgz)
    downloads = [0]

    def release():
        return {
            "ok": True, "current": "0.1.0", "latest": "0.2.0", "tag": "v0.2.0", "newer": True,
            "kind": "win-app", "url": "https://example.com/r", "prerelease": False, "tags": ["v0.2.0"],
            "checked_at": time.time(), "pending_restart": False,
            "assets": [
                {"name": U.SRC_ASSET, "url": "https://example.com/src", "size": tgz.stat().st_size},
                {"name": U.SUMS, "url": "https://example.com/sums"},
            ],
        }

    def fake_download(url, dst):
        downloads[0] += 1
        shutil.copy(tgz, dst)
        return dst

    monkeypatch.setattr(U, "APP", app)
    monkeypatch.setattr(U, "SRC", "")
    monkeypatch.setattr(U, "kind", lambda: "win-app")
    monkeypatch.setattr(U, "check", lambda force=False, timeout=None: release())
    monkeypatch.setattr(U, "_sums", lambda v: {U.SRC_ASSET: sha})
    monkeypatch.setattr(U, "_fresh_sums", lambda v: {U.SRC_ASSET: sha})
    monkeypatch.setattr(U, "_download", fake_download)
    monkeypatch.setattr(AU, "read_manifest", lambda v, s: {"runtime_changed": False})
    monkeypatch.setattr(U, "START_CHECK_TIMEOUT", 0.5, raising=False)

    AU.pipeline(release(), download=True)
    assert AU._ST["state"] == "failed"
    assert "took too long to start" in AU._ST["error"]
    assert AU._ST["fail"]["next_try"] > time.time()
    assert not AU._ST["fail"].get("rolled_back")
    assert AU._ST["install_failures"] == 0
    stage, = app.glob(".update-*")
    assert not (stage / ".complete").exists()
    assert downloads[0] == 1
    AU.on_quit()
    assert _installed_ver(app) == "0.1.0"

    # The usual retry delay applies, even though the downloaded archive is still available.
    AU.tick()
    assert downloads[0] == 1 and AU._ST["state"] == "failed" and stage.is_dir()

    # Once the delay has elapsed, preparation retries using the same archive.
    gate.unlink()
    monkeypatch.setitem(AU._ST["fail"], "next_try", time.time() - 1)
    AU.tick()
    assert AU._ST["state"] == "ready"
    assert not stage.exists()
    assert downloads[0] == 1
    r2 = AU.begin_apply()
    assert r2["ok"] and r2["mode"] == "code"
    assert downloads[0] == 1
    assert _installed_ver(app) == "0.2.0"
