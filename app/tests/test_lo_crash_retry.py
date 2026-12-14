"""LibreOffice crashes on a real Mac (M4 MacBook Air, Dec 2026: "libc++abi: terminating due to uncaught exception
com::sun::star::uno::..."), and too many LibreOffice runs at once on a small laptop.

- A crashed one-off run is run once more in a brand-new profile (the crashed one may be half written), the crash's
  own lines are kept in the incident log, and a caller that keeps profiles throws that one away (crashed_once).
- At most lo_run.slots() LibreOffice runs at once across every meshpool process; a run waits for a free slot and goes
  ahead anyway when none comes free in time.
- The shared LibreOffice (one long-lived instance fed over its pipe) is on by default on Linux only.
"""
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import incidents as IN  # noqa: E402
from meshpool_harness import lo_run as LR  # noqa: E402
from meshpool_harness import lo_shared as SH  # noqa: E402

posix = pytest.mark.skipif(os.name == "nt", reason="fake programs are shell scripts")
pytestmark = pytest.mark.timeout(120)


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(IN, "path", lambda: tmp_path / "incidents.jsonl")
    return tmp_path / "incidents.jsonl"


def rows(p: Path) -> list:
    return [json.loads(ln) for ln in p.read_text().splitlines()] if p.exists() else []


def _fake(tmp_path: Path, crashes: int) -> Path:
    """A soffice that logs the profile it was given, crashes like the Mac did `crashes` times, then succeeds."""
    exe = tmp_path / "bin" / "soffice"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_text("#!/bin/sh\n" + textwrap.dedent(f"""\
        d={tmp_path}
        for a in "$@"; do case "$a" in -env:UserInstallation=*) echo "$a" >> "$d/profiles";; esac; done
        echo run >> "$d/runs"
        n=$(wc -l < "$d/runs")
        if [ "$n" -le {crashes} ]; then
          echo "libc++abi: terminating due to uncaught exception of type com::sun::star::uno::RuntimeException" >&2
          kill -ABRT $$
        fi
        echo converted
        """))
    exe.chmod(0o755)
    return exe


@posix
def test_a_crashed_run_is_run_again_in_a_new_profile(tmp_path, log):
    exe = _fake(tmp_path, crashes=1)
    prof = tmp_path / "prof"
    LR.mark_warm(str(exe))
    r = LR.run_soffice([str(exe), f"-env:UserInstallation={prof.as_uri()}", "--headless", "--convert-to", "pdf",
                        "x.pptx"], 30)
    assert r.returncode == 0 and r.crashed_once
    first, second = (tmp_path / "profiles").read_text().split()
    assert first.endswith(prof.as_uri()) and second != first
    assert not Path(second.split("=", 1)[1].removeprefix("file://")).exists()      # the retry's profile is removed
    (row,) = [x for x in rows(log) if x["code"] == "crash"]
    assert row["recovered"] is True and "libc++abi" in row["msg"] and "new profile" in row["action"]


@posix
def test_a_run_that_crashes_twice_reports_the_crash(tmp_path, log):
    exe = _fake(tmp_path, crashes=5)
    LR.mark_warm(str(exe))
    r = LR.run_soffice([str(exe), "--headless", "--convert-to", "pdf", "x.pptx"], 30)
    assert r.returncode != 0 and r.crashed_once
    first, second = (tmp_path / "profiles").read_text().split()           # no profile given: each run got its own
    assert "meshpool-lo-" in first and "meshpool-lo-retry-" in second and first != second
    (row,) = [x for x in rows(log) if x["code"] == "crash"]
    assert row["recovered"] is False and "SIGABRT" in row["msg"]


def test_an_uncaught_exception_with_an_exit_code_is_a_crash():
    said = subprocess.CompletedProcess(["soffice"], 1, "", "libc++abi: terminating due to uncaught exception")
    assert LR.crashed_run(said)
    assert not LR.crashed_run(subprocess.CompletedProcess(["soffice"], 1, "", "Error: source file could not be loaded"))
    assert not LR.crashed_run(subprocess.CompletedProcess(["soffice"], 0, "", ""))


def test_with_profile_replaces_or_adds_the_profile(tmp_path):
    new = tmp_path / "new"
    assert LR.with_profile(["soffice", "-env:UserInstallation=file:///old", "--headless"], str(new)) == \
        ["soffice", f"-env:UserInstallation={new.as_uri()}", "--headless"]
    assert LR.with_profile(["soffice", "--headless"], str(new))[1] == f"-env:UserInstallation={new.as_uri()}"


def test_the_forge_drops_a_profile_whose_run_crashed():
    src = (Path(__file__).resolve().parents[1] / "engines" / "forge" / "common.py").read_text()
    assert 'getattr(r, "crashed_once", False)' in src


def test_runs_wait_for_a_free_slot(monkeypatch):
    monkeypatch.setenv("MH_LO_SLOTS", "1")
    got, order = threading.Event(), []

    def second():
        with LR.gate(20) as held:
            order.append(("second", held, time.time()))
        got.set()

    with LR.gate(20) as held:
        assert held
        t = threading.Thread(target=second)
        t.start()
        time.sleep(0.6)
        assert not got.is_set()                             # the only slot is taken: the second run waits
        released = time.time()
    t.join(10)
    assert order and order[0][1] is True and order[0][2] >= released


def test_a_run_goes_ahead_when_no_slot_comes_free(monkeypatch, log):
    monkeypatch.setenv("MH_LO_SLOTS", "1")
    monkeypatch.setattr(LR, "_SLOT_SAID", [])
    with LR.gate(20):
        t0 = time.time()
        with LR.gate(2) as held:                            # waits half its time, then runs without a slot
            assert held is False and 0.8 <= time.time() - t0 < 5
    assert [r["code"] for r in rows(log)] == ["busy"]


def test_slots_follow_the_memory(monkeypatch):
    from meshpool_harness import lowmem
    monkeypatch.delenv("MH_LO_SLOTS", raising=False)
    monkeypatch.setattr(lowmem, "level", lambda: 0)
    assert LR.slots() == 2
    monkeypatch.setattr(lowmem, "level", lambda: 1)
    assert LR.slots() == 1
    monkeypatch.setenv("MH_LO_SLOTS", "3")
    assert LR.slots() == 3


@pytest.mark.parametrize("platform,on", [("darwin", False), ("win32", False), ("linux", True)])
def test_the_shared_libreoffice_is_on_by_default_on_linux_only(monkeypatch, platform, on):
    monkeypatch.delenv("MH_LO_SHARED", raising=False)
    monkeypatch.setattr(sys, "platform", platform)
    assert SH.enabled() is on
    monkeypatch.setenv("MH_LO_SHARED", "1")
    assert SH.enabled()
    monkeypatch.setenv("MH_LO_SHARED", "0")
    assert not SH.enabled()
