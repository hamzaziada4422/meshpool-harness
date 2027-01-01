"""install.sh --app: safe way back, retry keeps the last working copy, atomic lock with PID, and older DMG releases."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time

import pytest

from tests.test_install_keeps_old_app import _entries, _make_existing_app, _setup_mac_env, _write_tool, needs_sh
from tests.test_install_two_at_once import COPY, SHELLS, _run, _start, _until, _version


def _way_back_line(out: str) -> str:
    return next(line for line in out.splitlines() if ".previous" in line and "mv " in line)


@needs_sh
@pytest.mark.parametrize("shell", SHELLS)
def test_way_back_keeps_the_installed_app_when_the_backup_is_gone(tmp_path, monkeypatch, shell):
    from meshpool_harness import autoupdate as AU

    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app")
    code, out = _run(env, shell)
    assert code == 0, out
    back = _way_back_line(out)

    # Once the new app starts well it removes .previous; pasting the recovery command afterward must not delete the app.
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(AU, "mac_bundle", lambda: app)
    AU.mark_started()
    assert _entries(apps) == ["Meshpool.app"]

    r = subprocess.run([shell, "-c", back], capture_output=True, text=True, check=False)
    assert r.returncode != 0
    assert _entries(apps) == ["Meshpool.app"]
    assert _version(app) == "new-version"


@needs_sh
def test_way_back_restores_backup_without_deleting_first(tmp_path):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app", "v1")
    code, out = _run(env)
    assert code == 0, out
    back = _way_back_line(out)

    subprocess.run(["sh", "-c", back], check=True)
    assert _entries(apps) == ["Meshpool.app"] and _version(app) == "v1"

    # Pasting the same line again once .previous is gone leaves the restored app untouched.
    r = subprocess.run(["sh", "-c", back], capture_output=True, text=True, check=False)
    assert r.returncode != 0
    assert _entries(apps) == ["Meshpool.app"] and _version(app) == "v1"


@needs_sh
def test_retry_keeps_the_last_working_app_when_the_new_one_never_started(tmp_path):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app", "v1")

    # First install replaces v1 with broken-v2 and keeps v1 in .previous.
    ver_file = tmp_path / "dmg.version"
    ver_file.write_text("broken-v2\n", encoding="utf-8")
    (tmp_path / "fakebin" / "hdiutil").write_text(
        f"""#!/bin/sh
if [ "${{1:-}}" = "attach" ]; then
  mnt=""
  while [ $# -gt 0 ]; do
    if [ "$1" = "-mountpoint" ]; then mnt="$2"; shift 2; else shift; fi
  done
  mkdir -p "$mnt/meshpool.app/Contents"
  cp "{ver_file}" "$mnt/meshpool.app/Contents/version.txt"
fi
exit 0
""",
        encoding="utf-8",
    )
    code, out = _run(env)
    assert code == 0, out
    assert _version(app) == "broken-v2" and _version(apps / "Meshpool.app.previous") == "v1"

    # broken-v2 never calls mark_started(). Retrying with v3 must keep v1 as the backup, not broken-v2.
    ver_file.write_text("v3\n", encoding="utf-8")
    code, out = _run(env)
    assert code == 0, out
    assert _entries(apps) == ["Meshpool.app", "Meshpool.app.previous"]
    assert _version(app) == "v3"
    assert _version(apps / "Meshpool.app.previous") == "v1"
    subprocess.run(["sh", "-c", _way_back_line(out)], check=True)
    assert _entries(apps) == ["Meshpool.app"] and _version(app) == "v1"


@needs_sh
def test_an_app_that_ends_its_first_start_during_the_install_is_the_one_kept(tmp_path):
    """It removes the older copy the moment it has started. The install meant to keep that one, and then had none."""
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app", "v2")
    _make_existing_app(apps, "Meshpool.app.previous", "v1")
    _write_tool(tmp_path / "fakebin" / "xattr", f'rm -rf "{apps}/Meshpool.app.previous"\n')       # it runs between the swap and the start
    code, out = _run(env)
    assert code == 0, out
    assert _entries(apps) == ["Meshpool.app", "Meshpool.app.previous"]
    assert _version(app) == "new-version" and _version(apps / "Meshpool.app.previous") == "v2"
    subprocess.run(["sh", "-c", _way_back_line(out)], check=True)
    assert _entries(apps) == ["Meshpool.app"] and _version(app) == "v2"


@needs_sh
def test_lock_is_not_reclaimed_while_first_installer_pauses_before_publishing_pid(tmp_path):
    paused = tmp_path / "paused"
    resume = tmp_path / "resume"
    second_in = tmp_path / "second.in"
    release_copy = tmp_path / "release.copy"
    copy_log = tmp_path / "copy.log"

    ditto = f"""echo "$$" >> "{copy_log}"
cp -R "$1" "$2"
touch "{second_in}"
while [ ! -e "{release_copy}" ]; do sleep 0.05; done
"""
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=ditto)
    _make_existing_app(apps, "Meshpool.app", "v1")
    fake = tmp_path / "fakebin"
    real_mkdir = shutil.which("mkdir")
    real_ln = shutil.which("ln")
    assert real_mkdir and real_ln
    # Pause the first installer after mkdir (old lock) or right before ln (new lock), before its PID is published.
    _write_tool(
        fake / "mkdir",
        f"""case "${{1:-}}" in
  *.meshpool.installing)
    "{real_mkdir}" "$@" || exit $?
    if [ ! -e "{paused}" ]; then
      touch "{paused}"
      while [ ! -e "{resume}" ]; do sleep 0.05; done
    fi
    exit 0 ;;
esac
exec "{real_mkdir}" "$@"
""",
    )
    _write_tool(
        fake / "ln",
        f"""case "${{2:-}}" in
  *.meshpool.installing)
    if [ ! -e "{paused}" ]; then
      touch "{paused}"
      while [ ! -e "{resume}" ]; do sleep 0.05; done
    fi ;;
esac
exec "{real_ln}" "$@"
""",
    )

    first = _start(env)
    second = None
    try:
        _until(paused, first)
        second = _start(env)
        _until(second_in, second)
        resume.touch()
        # Give the first installer a moment either to fail on the lock (fixed) or enter ditto too (buggy).
        deadline = time.monotonic() + 3
        while first.poll() is None and time.monotonic() < deadline:
            if len(copy_log.read_text(encoding="utf-8").splitlines()) >= 2:
                break
            time.sleep(0.05)
        release_copy.touch()
        out1 = "".join(first.communicate(timeout=30))
        out2 = "".join(second.communicate(timeout=30))
    finally:
        resume.touch()
        release_copy.touch()
        for proc in (first, second):
            if proc is not None and proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate(timeout=5)

    assert len(copy_log.read_text(encoding="utf-8").splitlines()) == 1
    assert second.returncode == 0, out2
    assert first.returncode != 0 and "Another install of meshpool is running" in out1


@needs_sh
def test_lock_already_has_pid_when_it_appears(tmp_path):
    paused = tmp_path / "paused"
    resume = tmp_path / "resume"
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    _make_existing_app(apps, "Meshpool.app", "v1")
    real_ln = shutil.which("ln")
    assert real_ln
    # Pause immediately after the hard link publishes the lock file; a second run must see the PID right away.
    _write_tool(
        tmp_path / "fakebin" / "ln",
        f"""case "${{2:-}}" in
  *.meshpool.installing)
    "{real_ln}" "$@" || exit $?
    if [ ! -e "{paused}" ]; then
      touch "{paused}"
      while [ ! -e "{resume}" ]; do sleep 0.05; done
    fi
    exit 0 ;;
esac
exec "{real_ln}" "$@"
""",
    )
    first = _start(env)
    try:
        _until(paused, first)
        code2, out2 = _run(env)
        assert code2 != 0 and "Another install of meshpool is running" in out2
        resume.touch()
        out1 = "".join(first.communicate(timeout=30))
        assert first.returncode == 0, out1
    finally:
        resume.touch()
        if first.poll() is None:
            os.killpg(first.pid, signal.SIGKILL)
            first.communicate(timeout=5)


def _set_dmg_autoupdate(tmp_path, body: str) -> None:
    au = tmp_path / "dmg_autoupdate.py"
    au.write_text(body, encoding="utf-8")
    _write_tool(
        tmp_path / "fakebin" / "hdiutil",
        f"""if [ "${{1:-}}" = "attach" ]; then
  mnt=""
  while [ $# -gt 0 ]; do
    if [ "$1" = "-mountpoint" ]; then mnt="$2"; shift 2; else shift; fi
  done
  mkdir -p "$mnt/meshpool.app/Contents/Resources/app/meshpool_harness"
  printf 'new-version\\n' > "$mnt/meshpool.app/Contents/version.txt"
  cp "{au}" "$mnt/meshpool.app/Contents/Resources/app/meshpool_harness/autoupdate.py"
fi
exit 0
""",
    )


@needs_sh
def test_older_downloaded_release_without_cleanup_does_not_leave_backup_behind(tmp_path):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app", "v0.0.56")
    # Like v0.0.57: real app bundle layout, but autoupdate.py has no cleanup_previous() / mark_started() hook.
    _set_dmg_autoupdate(tmp_path, "def check():\n    return None\n")
    code, out = _run(env)
    assert code == 0, out
    assert _entries(apps) == ["Meshpool.app"]
    assert _version(app) == "new-version"
    assert "kept until the new one has started" not in out


@needs_sh
def test_release_with_cleanup_keeps_backup_and_prints_way_back(tmp_path):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app", "v0.0.57")
    _set_dmg_autoupdate(tmp_path, "def cleanup_previous():\n    return True\n")
    code, out = _run(env)
    assert code == 0, out
    assert _entries(apps) == ["Meshpool.app", "Meshpool.app.previous"]
    assert _version(app) == "new-version"
    assert _version(apps / "Meshpool.app.previous") == "v0.0.57"
    assert "kept until the new one has started" in out


@needs_sh
def test_upgrading_from_older_release_with_leftover_backup_keeps_the_older_release(tmp_path):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app", "v0.0.57")
    old_au = app / "Contents" / "Resources" / "app" / "meshpool_harness" / "autoupdate.py"
    old_au.parent.mkdir(parents=True)
    old_au.write_text("def check():\n    return None\n", encoding="utf-8")
    _make_existing_app(apps, "Meshpool.app.previous", "v0.0.56")
    _set_dmg_autoupdate(tmp_path, "def cleanup_previous():\n    return True\n")

    code, out = _run(env)
    assert code == 0, out
    assert _entries(apps) == ["Meshpool.app", "Meshpool.app.previous"]
    assert _version(app) == "new-version"
    assert _version(apps / "Meshpool.app.previous") == "v0.0.57"


@needs_sh
@pytest.mark.parametrize("new_release", ["def cleanup_previous():\n    return True\n", "def check():\n    return None\n"])
def test_an_old_copy_is_renamed_before_it_is_removed(tmp_path, new_release):
    """A removal that is cut off must not leave a half app under the name the next install goes back to."""
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    old_au = _make_existing_app(apps, "Meshpool.app", "v0.0.57") / "Contents" / "Resources" / "app" / "meshpool_harness" / "autoupdate.py"
    old_au.parent.mkdir(parents=True)
    old_au.write_text("def check():\n    return None\n", encoding="utf-8")
    _make_existing_app(apps, "Meshpool.app.previous", "v0.0.56")
    _make_existing_app(apps, ".Meshpool.app.gone.123", "v0.0.55")                # what a removal that was cut off left
    _set_dmg_autoupdate(tmp_path, new_release)
    asked = tmp_path / "mv.log"
    _write_tool(tmp_path / "fakebin" / "mv", f'echo "$@" >> "{asked}"\nexec {shutil.which("mv")} "$@"\n')
    code, out = _run(env)
    assert code == 0, out
    gone = [line for line in asked.read_text(encoding="utf-8").splitlines() if ".previous " in line and "/.Meshpool.app.gone." in line]
    assert len(gone) == (1 if "cleanup_previous" in new_release else 2), gone
    assert [p.name for p in apps.iterdir() if p.name.startswith(".")] == []


@needs_sh
@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a user who is not root")
def test_an_old_copy_that_may_not_be_removed_does_not_stop_the_install(tmp_path):
    """Files of an administrator: the copy can be moved out of the way, and the rest of it has to wait."""
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app", "v1")
    _make_existing_app(apps, ".Meshpool.app.gone.123", "v0")
    shut = apps / ".Meshpool.app.gone.123" / "Contents"
    shut.chmod(0o555)
    try:
        code, out = _run(env)
        assert code == 0, out
        assert _version(app) == "new-version" and _version(apps / "Meshpool.app.previous") == "v1"
        assert not (apps / ".meshpool.installing").exists()
    finally:
        shut.chmod(0o755)
