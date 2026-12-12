"""LibreOffice is never started on a nearly full disk: its first start writes a profile, fails, and shows a modal
"Fatal Error ... insufficient free disk space" window even with --headless (owner's Mac, Dec 2026, a recalc profile
in $TMPDIR). meshpool checks the free space and returns a plain error instead."""
import os
import subprocess
import sys
from collections import namedtuple

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from meshpool_harness import lo_run  # noqa: E402

DU = namedtuple("DU", "total used free")


@pytest.fixture
def full_disk(monkeypatch):
    monkeypatch.delenv("MH_LO_NEED_DISK_MB", raising=False)
    monkeypatch.setattr(lo_run.shutil, "disk_usage", lambda p: DU(10**11, 10**11 - 50 * 10**6, 50 * 10**6))

    def no_start(*a, **k):
        raise AssertionError("LibreOffice was started on a full disk")
    monkeypatch.setattr(lo_run.subprocess, "Popen", no_start)


def test_run_soffice_refuses_on_a_full_disk_with_a_plain_error(full_disk, tmp_path):
    prof = tmp_path / "lo-profile"
    r = lo_run.run_soffice(["soffice", f"-env:UserInstallation={prof.as_uri()}", "--headless", "--convert-to", "xlsx",
                            "--outdir", str(tmp_path / "out"), str(tmp_path / "a.xlsx")], 30)
    assert r.returncode == 1 and "disk is nearly full" in r.stderr and "50 MB free" in r.stderr


def test_kit_runs_refuse_too(full_disk):
    r = lo_run.watched_run(["soffice", "--headless", "--version"], 30, capture_output=True, text=True)
    assert r.returncode == 1 and "disk is nearly full" in r.stderr
    with pytest.raises(subprocess.CalledProcessError):
        lo_run.watched_run(["soffice", "--headless", "--version"], 30, check=True)


def test_the_kept_session_does_not_start(full_disk, tmp_path):
    from meshpool_harness import lo_session
    s = lo_session.Session.__new__(lo_session.Session)
    s.exe, s.py = "soffice", sys.executable
    with pytest.raises(RuntimeError, match="disk is nearly full"):
        s._start_once(5)


def test_enough_space_or_the_check_off_lets_it_start(monkeypatch, tmp_path):
    monkeypatch.setattr(lo_run.shutil, "disk_usage", lambda p: DU(10**12, 10**11, 9 * 10**11))
    assert lo_run.disk_short(tmp_path / "x" / "lo-profile") == ""
    monkeypatch.setattr(lo_run.shutil, "disk_usage", lambda p: DU(10**11, 10**11, 10**6))
    assert lo_run.disk_short((tmp_path / "p").as_uri())
    monkeypatch.setenv("MH_LO_NEED_DISK_MB", "0")
    assert lo_run.disk_short() == ""
