"""The macOS --app install stages the new app beside the old one and swaps them only after the copy succeeds.

Runs install.sh --app against fake uname, curl, hdiutil, ditto, xattr, and open in a temporary folder, like
test_install_firstrun_audit.py does.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
needs_sh = pytest.mark.skipif(sys.platform == "win32" or not shutil.which("sh"), reason="install.sh is for macOS and Linux")


def _write_tool(path: Path, body: str) -> Path:
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o755)
    return path


def _setup_mac_env(tmp_path: Path, *, ditto_body: str, mv_body: str | None = None,
                   dmg_app_name: str = "meshpool.app") -> tuple[dict[str, str], Path, Path]:
    fake = tmp_path / "fakebin"
    fake.mkdir()
    home = tmp_path / "home"
    apps = home / "Applications"
    apps.mkdir(parents=True)
    log = tmp_path / "calls.log"
    dmg_bytes = b"fake-dmg-content\n"
    dmg_sha = hashlib.sha256(dmg_bytes).hexdigest()
    (tmp_path / "Meshpool.dmg").write_bytes(dmg_bytes)
    (tmp_path / "SHA256SUMS.txt").write_text(f"{dmg_sha}  Meshpool.dmg\n", encoding="utf-8")

    _write_tool(fake / "uname", 'if [ "${1:-}" = "-m" ]; then echo arm64; else echo Darwin; fi\n')
    _write_tool(
        fake / "curl",
        f"""out=""
url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift 2 ;;
    -*) shift ;;
    *) url="$1"; shift ;;
  esac
done
case "$url" in
  *SHA256SUMS.txt) cp "{tmp_path / 'SHA256SUMS.txt'}" "$out" ;;
  *Meshpool.dmg) cp "{tmp_path / 'Meshpool.dmg'}" "$out" ;;
  *) exit 22 ;;
esac
""",
    )
    _write_tool(
        fake / "hdiutil",
        f"""echo "hdiutil $*" >> "{log}"
if [ "${{1:-}}" = "attach" ]; then
  mnt=""
  while [ $# -gt 0 ]; do
    if [ "$1" = "-mountpoint" ]; then mnt="$2"; shift 2; else shift; fi
  done
  mkdir -p "$mnt/{dmg_app_name}/Contents"
  printf 'new-version\\n' > "$mnt/{dmg_app_name}/Contents/version.txt"
fi
exit 0
""",
    )
    _write_tool(fake / "ditto", f'echo "ditto $*" >> "{log}"\n' + ditto_body)
    _write_tool(fake / "xattr", "exit 0\n")
    _write_tool(fake / "open", f'echo "open $*" >> "{log}"\nexit 0\n')
    if mv_body is not None:
        _write_tool(fake / "mv", mv_body)

    env = {k: v for k, v in os.environ.items() if not k.startswith(("MESHPOOL", "MH_")) and "proxy" not in k.lower()}
    env.update(
        HOME=str(home),
        MESHPOOL_DIR=str(tmp_path / "cli"),
        MESHPOOL_BIN=str(tmp_path / "bin"),
        MESHPOOL_APP_DIR=str(tmp_path / "no-admin-applications"),
        NO_COLOR="1",
        PATH=f"{fake}{os.pathsep}/usr/bin:/bin",
    )
    return env, apps, log


def _make_existing_app(apps: Path, name: str, version: str = "old-version") -> Path:
    app = apps / name
    (app / "Contents").mkdir(parents=True)
    (app / "Contents" / "version.txt").write_text(f"{version}\n", encoding="utf-8")
    return app


def _entries(apps: Path) -> list[str]:
    return sorted(p.name for p in apps.iterdir())


@needs_sh
def test_fresh_install_stages_beside_target_and_moves_into_place(tmp_path):
    env, apps, log = _setup_mac_env(tmp_path, ditto_body='cp -R "$1" "$2"\n')
    r = subprocess.run(["sh", str(ROOT / "install.sh"), "--app"], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert _entries(apps) == ["meshpool.app"]
    assert (apps / "meshpool.app" / "Contents" / "version.txt").read_text(encoding="utf-8") == "new-version\n"
    calls = log.read_text(encoding="utf-8")
    ditto_lines = [line for line in calls.splitlines() if line.startswith("ditto ")]
    assert len(ditto_lines) == 1
    ditto_dest = Path(ditto_lines[0].split()[-1])
    assert ditto_dest.parent == apps and ditto_dest.name != "meshpool.app"
    assert "hdiutil detach" in calls
    assert f"open {apps / 'meshpool.app'}" in calls


@needs_sh
def test_upgrade_replaces_existing_app_under_the_old_name(tmp_path):
    env, apps, log = _setup_mac_env(tmp_path, ditto_body='cp -R "$1" "$2"\n')
    _make_existing_app(apps, "Meshpool.app", "old-version")
    r = subprocess.run(["sh", str(ROOT / "install.sh"), "--app"], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert _entries(apps) == ["Meshpool.app", "Meshpool.app.previous"]      # the app removes it after its first start
    assert (apps / "Meshpool.app" / "Contents" / "version.txt").read_text(encoding="utf-8") == "new-version\n"
    assert "hdiutil detach" in log.read_text(encoding="utf-8")


@needs_sh
def test_failing_copy_keeps_the_existing_app_and_removes_the_temp_copy(tmp_path):
    ditto_fail = 'mkdir -p "$2/Contents"\nprintf "partial\\n" > "$2/Contents/partial.txt"\nexit 1\n'
    env, apps, log = _setup_mac_env(tmp_path, ditto_body=ditto_fail)
    _make_existing_app(apps, "Meshpool.app", "old-version")
    r = subprocess.run(["sh", str(ROOT / "install.sh"), "--app"], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    assert r.returncode != 0
    assert _entries(apps) == ["Meshpool.app"]
    assert (apps / "Meshpool.app" / "Contents" / "version.txt").read_text(encoding="utf-8") == "old-version\n"
    assert "Could not copy" in r.stderr and "kept" in r.stderr
    assert "hdiutil detach" in log.read_text(encoding="utf-8")


@needs_sh
def test_failing_move_aside_keeps_the_existing_app_and_removes_the_temp_copy(tmp_path):
    env, apps, log = _setup_mac_env(tmp_path, ditto_body='cp -R "$1" "$2"\n', mv_body="exit 1\n")
    _make_existing_app(apps, "Meshpool.app", "old-version")
    r = subprocess.run(["sh", str(ROOT / "install.sh"), "--app"], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    assert r.returncode != 0
    assert _entries(apps) == ["Meshpool.app"]
    assert (apps / "Meshpool.app" / "Contents" / "version.txt").read_text(encoding="utf-8") == "old-version\n"
    assert "Could not move" in r.stderr and "kept" in r.stderr
    assert "hdiutil detach" in log.read_text(encoding="utf-8")


@needs_sh
def test_failing_swap_restores_the_existing_app_and_removes_the_temp_copy(tmp_path):
    real_mv = shutil.which("mv")
    assert real_mv
    count = tmp_path / "mv.count"
    mv_body = f"""n=0
[ -f "{count}" ] && n="$(cat "{count}")"
n=$((n + 1))
echo "$n" > "{count}"
if [ "$n" = "2" ]; then
  exit 1
fi
exec "{real_mv}" "$@"
"""
    env, apps, log = _setup_mac_env(tmp_path, ditto_body='cp -R "$1" "$2"\n', mv_body=mv_body)
    _make_existing_app(apps, "Meshpool.app", "old-version")
    r = subprocess.run(["sh", str(ROOT / "install.sh"), "--app"], env=env, capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    assert r.returncode != 0
    assert _entries(apps) == ["Meshpool.app"]
    assert (apps / "Meshpool.app" / "Contents" / "version.txt").read_text(encoding="utf-8") == "old-version\n"
    assert "Could not move" in r.stderr and "put back" in r.stderr
    assert "hdiutil detach" in log.read_text(encoding="utf-8")


@needs_sh
@pytest.mark.parametrize("shell", ["sh", "bash"])
def test_ctrl_c_during_copy_keeps_the_existing_app_and_cleans_up_temp(tmp_path, shell):
    if not shutil.which(shell):
        pytest.skip(f"needs {shell}")
    ready = tmp_path / "copy-started"
    ditto_slow = f'mkdir -p "$2/Contents"\nprintf "partial\\n" > "$2/Contents/partial.txt"\ntouch "{ready}"\nsleep 30\n'
    env, apps, log = _setup_mac_env(tmp_path, ditto_body=ditto_slow)
    _make_existing_app(apps, "Meshpool.app", "old-version")
    proc = subprocess.Popen(
        [shell, str(ROOT / "install.sh"), "--app"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 15
        while not ready.exists() and time.monotonic() < deadline:
            assert proc.poll() is None, proc.communicate()
            time.sleep(0.05)
        assert ready.exists(), "ditto never started"
        os.killpg(proc.pid, signal.SIGINT)
        proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate(timeout=5)
    assert proc.returncode != 0
    assert _entries(apps) == ["Meshpool.app"]
    assert (apps / "Meshpool.app" / "Contents" / "version.txt").read_text(encoding="utf-8") == "old-version\n"
    assert "hdiutil detach" in log.read_text(encoding="utf-8")


@needs_sh
def test_install_sh_passes_syntax_check():
    assert subprocess.run(["sh", "-n", str(ROOT / "install.sh")]).returncode == 0
    if shutil.which("bash"):
        assert subprocess.run(["bash", "-n", str(ROOT / "install.sh")]).returncode == 0
