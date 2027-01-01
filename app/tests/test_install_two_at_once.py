"""install.sh --app on a Mac: the app that was there is kept until the new one has started, two installs do not mix, and
one that was cut off between its two moves is put right by the next one. Fake Mac tools, as in test_install_keeps_old_app.py.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time

import pytest

from tests.test_install_keeps_old_app import ROOT, _entries, _make_existing_app, _setup_mac_env, needs_sh

COPY = 'cp -R "$1" "$2"\n'
SHELLS = [s for s in ("sh", "bash") if shutil.which(s)]


def _start(env, shell="sh"):
    return subprocess.Popen([shell, str(ROOT / "install.sh"), "--app"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, stdin=subprocess.DEVNULL, start_new_session=True)


def _run(env, shell="sh"):
    r = subprocess.run([shell, str(ROOT / "install.sh"), "--app"], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


def _version(app):
    return (app / "Contents" / "version.txt").read_text(encoding="utf-8").strip()


def _until(path, proc):
    end = time.monotonic() + 15
    while not path.exists() and time.monotonic() < end:
        assert proc.poll() is None, proc.communicate()
        time.sleep(0.05)
    assert path.exists()


@needs_sh
@pytest.mark.parametrize("shell", SHELLS)
def test_the_app_that_was_there_is_kept_and_the_way_back_works(tmp_path, shell):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app")
    code, out = _run(env, shell)
    assert code == 0, out
    assert _version(app) == "new-version" and _version(apps / "Meshpool.app.previous") == "old-version"
    back = next(line for line in out.splitlines() if "rm -rf" in line)
    subprocess.run(["sh", "-c", back], check=True)
    assert _entries(apps) == ["Meshpool.app"] and _version(app) == "old-version"


@needs_sh
@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root may write everywhere")
def test_a_folder_that_cannot_be_written_is_not_called_another_install(tmp_path):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app")
    apps.chmod(0o555)
    try:
        code, out = _run(env)
    finally:
        apps.chmod(0o755)
    assert code != 0 and "Another install" not in out and "may not write" in out, out
    assert _version(app) == "old-version"


@needs_sh
def test_the_app_removes_the_kept_copy_once_it_has_started(tmp_path, monkeypatch):
    from meshpool_harness import autoupdate as AU
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    app = _make_existing_app(apps, "Meshpool.app")
    assert _run(env)[0] == 0
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(AU, "mac_bundle", lambda: app)
    AU.mark_started()
    assert _entries(apps) == ["Meshpool.app"] and _version(app) == "new-version"


@needs_sh
def test_the_next_install_keeps_only_the_version_before_it(tmp_path):
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY)
    _make_existing_app(apps, "Meshpool.app", "second")
    _make_existing_app(apps, "Meshpool.app.previous", "first")
    assert _run(env)[0] == 0
    assert _entries(apps) == ["Meshpool.app", "Meshpool.app.previous"]
    assert _version(apps / "Meshpool.app.previous") == "first"
    assert not (apps / "Meshpool.app.previous" / "Meshpool.app").exists()


@needs_sh
def test_a_second_install_waits_for_the_first(tmp_path):
    held, go = tmp_path / "held", tmp_path / "go"
    # the first install stops after it moved the old app aside, until the second one has ended
    real = shutil.which("mv")
    mv = f"""case "$2" in
  *.previous) "{real}" "$@"; touch "{held}"; while [ ! -e "{go}" ]; do sleep 0.1; done ;;
  *) exec "{real}" "$@" ;;
esac
"""
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY, mv_body=mv)
    app = _make_existing_app(apps, "Meshpool.app")
    first = _start(env)
    try:
        _until(held, first)
        code, out = _run(env)
        assert code != 0 and "Another install of meshpool is running" in out
        go.touch()
        out = "".join(first.communicate(timeout=30))
        assert first.returncode == 0, out
    finally:
        go.touch()
        if first.poll() is None:
            os.killpg(first.pid, signal.SIGKILL)
            first.communicate(timeout=5)
    assert _entries(apps) == ["Meshpool.app", "Meshpool.app.previous"]
    assert _version(app) == "new-version"
    assert sorted(p.name for p in app.iterdir()) == ["Contents"]


@needs_sh
@pytest.mark.parametrize("shell", SHELLS)
def test_an_install_that_lost_power_between_the_moves_is_put_right_without_the_internet(tmp_path, shell):
    held = tmp_path / "held"
    real = shutil.which("mv")
    mv = f"""case "$2" in
  *.previous) if [ ! -e "{held}" ]; then "{real}" "$@"; touch "{held}"; sleep 30; fi ;;
esac
exec "{real}" "$@"
"""
    env, apps, _ = _setup_mac_env(tmp_path, ditto_body=COPY, mv_body=mv)
    app = _make_existing_app(apps, "Meshpool.app")
    first = _start(env, shell)
    _until(held, first)
    os.killpg(first.pid, signal.SIGKILL)                  # no trap runs, as without power
    first.communicate(timeout=5)
    assert not app.exists()
    (tmp_path / "fakebin" / "curl").write_text("#!/bin/sh\nexit 6\n", encoding="utf-8")
    code, out = _run(env, shell)
    assert code != 0 and "Your earlier app is back" in out and "Could not download" in out
    assert _entries(apps) == ["Meshpool.app"] and _version(app) == "old-version"
