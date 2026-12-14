"""accept_changes.py (docx skill): a run never reports success while tracked changes remain (Dec 2026, M4 Mac, three
runs at once: 400 of 588 said "Successfully accepted" and accepted nothing, because every run shared one profile)."""
import importlib.util
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
SCRIPTS = APP / "defaults" / "skills" / "anthropic-docx" / "scripts"
REDLINE = Path(__file__).parent / "data" / "redline.docx"


def _mod():
    sys.path.insert(0, str(SCRIPTS))
    try:
        spec = importlib.util.spec_from_file_location("accept_changes_t", SCRIPTS / "accept_changes.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    finally:
        sys.path.remove(str(SCRIPTS))


def _fake(tmp_path: Path, body: str) -> dict:
    b = tmp_path / "bin"
    b.mkdir()
    (b / "soffice").write_text("#!/bin/bash\n" + body + "\n")
    (b / "soffice").chmod(0o755)
    return {**os.environ, "PATH": f"{b}{os.pathsep}{os.environ.get('PATH', '')}"}


def test_the_marks_are_counted():
    m = _mod()
    assert m.tracked_changes_left(REDLINE) > 0


@pytest.mark.skipif(os.name != "posix", reason="fake soffice is a shell script")
def test_a_run_that_changes_nothing_is_an_error_not_success(tmp_path, monkeypatch):
    m = _mod()
    monkeypatch.setattr(m, "get_soffice_env", (lambda e: lambda: e)(_fake(tmp_path, "exit 0")))
    _, msg = m.accept_changes(str(REDLINE), str(tmp_path / "out.docx"))
    assert msg.startswith("Error") and "tracked changes are still in" in msg


@pytest.mark.skipif(os.name != "posix", reason="fake soffice is a shell script")
def test_a_timeout_is_an_error(tmp_path, monkeypatch):
    m = _mod()
    monkeypatch.setattr(m, "get_soffice_env", (lambda e: lambda: e)(_fake(tmp_path, "sleep 30")))
    _, msg = m.accept_changes(str(REDLINE), str(tmp_path / "out.docx"), timeout=2)
    assert msg.startswith("Error")


@pytest.mark.skipif(os.name != "posix", reason="fake soffice is a shell script")
def test_every_run_has_a_profile_of_its_own(tmp_path, monkeypatch):
    m = _mod()
    log = tmp_path / "args"
    monkeypatch.setattr(m, "get_soffice_env", (lambda e: lambda: e)(_fake(tmp_path, f'echo "$@" >> "{log}"; exit 0')))
    for i in range(2):
        m.accept_changes(str(REDLINE), str(tmp_path / f"o{i}.docx"))
    profiles = {a for line in log.read_text().splitlines() for a in line.split() if a.startswith("-env:UserInstallation")
                and "--terminate_after_init" not in line}
    assert len(profiles) == 2 and not any("libreoffice_docx_profile" in p for p in profiles)


def _real_soffice():
    from meshpool_harness import office_runtime
    return office_runtime.find_soffice()


@pytest.mark.skipif(not _real_soffice(), reason="needs LibreOffice")
def test_real_libreoffice_accepts_every_change(tmp_path):
    exe = _real_soffice()
    env = {**os.environ, "PATH": f"{Path(exe).parent}{os.pathsep}{os.environ.get('PATH', '')}", "PYTHONPATH": str(SCRIPTS)}
    out = tmp_path / "clean.docx"
    r = subprocess.run([sys.executable, str(SCRIPTS / "accept_changes.py"), str(REDLINE), str(out)],
                       capture_output=True, text=True, timeout=300, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _mod().tracked_changes_left(out) == 0
    with zipfile.ZipFile(out) as z:
        assert b"14" in z.read("word/document.xml")
