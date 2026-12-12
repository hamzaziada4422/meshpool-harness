"""A killed soffice launcher leaves no LibreOffice running (Dec 2026, M4 Mac: LibreOffice stayed in the Dock).

LibreOffice runs in a process group of its own, so a caller that killed the launcher (a kit script's
subprocess.run timeout, a job the app stopped) left it running with nothing to end it. The launcher's guard process
now stops it; a launcher that finishes normally leaves no guard behind."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
CLI = APP / "meshpool_harness" / "soffice_cli.py"

pytestmark = pytest.mark.skipif(os.name != "posix", reason="process groups and the guard are POSIX only")


def _fake_soffice(tmp_path: Path, body: str) -> Path:
    b = tmp_path / "bin"
    b.mkdir()
    exe = b / "soffice"
    exe.write_text('#!/bin/bash\ncase " $* " in *" --version "*) echo "LibreOffice 25.8.0.0"; exit 0;; esac\n'
                   f'echo $$ >> "{tmp_path}/pids"\n{body}\n')
    exe.chmod(0o755)
    return exe


def _env(tmp_path: Path, exe: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("MH_SOFFICE_NO_GUARD", "UserInstallation")}
    # run slots of its own and no wait for free memory (lo_run.gate): other tests on this computer never hold it up
    env.update(MH_SOFFICE=str(exe), MESHPOOL_HOME=str(tmp_path / "home"), PYTHONPATH=str(APP),
               MH_LO_SHARED_DIR=str(tmp_path / "shared"), MH_LO_NEED_MB="0")
    return env


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return bool(r.stdout.strip()) and not r.stdout.strip().startswith("Z")


def _guards(launcher: int) -> list:
    r = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True)
    return [line for line in r.stdout.splitlines() if "os.killpg(g" in line and line.endswith(f"launcher={launcher}")]


def _pids(tmp_path: Path) -> list:
    p = tmp_path / "pids"
    return [int(x) for x in p.read_text().split()] if p.exists() else []


def test_a_killed_launcher_takes_its_libreoffice_with_it(tmp_path):
    exe = _fake_soffice(tmp_path, "exec sleep 300")
    (tmp_path / "in.docx").write_text("x")
    cmd = [sys.executable, str(CLI), "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path),
           str(tmp_path / "in.docx")]
    with pytest.raises(subprocess.TimeoutExpired):      # what a kit script's timeout does: SIGKILL to the launcher
        subprocess.run(cmd, capture_output=True, timeout=4, env=_env(tmp_path, exe))
    started = _pids(tmp_path)
    assert started, "the fake LibreOffice never started"
    end = time.time() + 10
    while time.time() < end and any(_alive(p) for p in started):
        time.sleep(0.2)
    left = [p for p in started if _alive(p)]
    for p in left:
        os.kill(p, 9)
    assert not left, "LibreOffice outlived the launcher that started it"


def test_a_launcher_that_finishes_leaves_no_guard(tmp_path):
    exe = _fake_soffice(tmp_path, 'for a in "$@"; do last="$a"; done\n'
                                  'out=""; prev=""; for a in "$@"; do [ "$prev" = "--outdir" ] && out="$a"; prev="$a"; done\n'
                                  'touch "$out/$(basename "${last%.*}").pdf"; exit 0')
    (tmp_path / "in.docx").write_text("x")
    p = subprocess.Popen([sys.executable, str(CLI), "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path),
                          str(tmp_path / "in.docx")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         env=_env(tmp_path, exe))
    _, err = p.communicate(timeout=60)
    assert p.returncode == 0, err
    assert (tmp_path / "in.pdf").exists()
    time.sleep(1.0)
    started = _pids(tmp_path)
    assert started and not any(_alive(p) for p in started)
    # the guard reads "done" and exits: none is left waiting (its command line carries the guard's code)
    assert not _guards(p.pid), "a guard was left running"
