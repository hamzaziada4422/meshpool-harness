"""A LibreOffice run ended by SIGKILL (lo_run).

Dec 2026 weak-laptop test: under load six LibreOffice runs started at once on a one-slot computer (the slot wait ran
out and each went ahead anyway), and a killed run told the user "macOS stops a program it does not trust this way.
Open meshpool from the Applications folder", although the same LibreOffice had converted hundreds of files minutes
before. Now: past its wait a run starts without a slot only when there is memory for it; a run killed after
LibreOffice had worked is run again; and the message names the likely cause."""
import signal
import subprocess
import time

import pytest

from meshpool_harness import lo_run as L

pytestmark = pytest.mark.fast
EXE = "/Applications/meshpool.app/Contents/Resources/app/vendor/libreoffice/LibreOffice.app/Contents/MacOS/soffice"
KILLED = -int(signal.SIGKILL)


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setattr(L, "_OK", set())
    monkeypatch.setattr(L, "_WARM", set())
    monkeypatch.setattr(L, "_GATE", {})
    monkeypatch.setattr(L.sys, "platform", "darwin")
    monkeypatch.setattr(L, "KILLED_AFTER_S", 0.5)   # the Mac's floor, set at import: on Linux it is 0 (every kill retried)


def test_a_kill_after_libreoffice_worked_does_not_blame_macos(monkeypatch):
    L._OK.add(EXE)
    monkeypatch.setattr(L, "room_mb", lambda: 8000.0)
    why = L.failure_reason(KILLED, "", EXE)
    assert "Applications" not in why and "trust" not in why
    assert "while it was working" in why


def test_a_kill_when_memory_is_low_says_so(monkeypatch):
    L._OK.add(EXE)
    monkeypatch.setattr(L, "room_mb", lambda: 200.0)
    assert "low on memory" in L.failure_reason(KILLED, "", EXE)
    L._OK.clear()
    assert "low on memory" in L.failure_reason(KILLED, "", EXE)


def test_a_first_run_killed_still_points_at_macos_but_does_not_claim_it(monkeypatch):
    monkeypatch.setattr(L, "room_mb", lambda: 8000.0)
    why = L.failure_reason(KILLED, "", EXE)
    assert "If this happens every time" in why and "Applications" in why


def test_other_signals_keep_their_message():
    assert L.failure_reason(-int(signal.SIGSEGV), "", EXE) == "LibreOffice was stopped by the system (SIGSEGV)"


def _fake_runs(monkeypatch, codes):
    seen = []

    def run_once(cmd, timeout):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, codes[len(seen) - 1], "", "")
    monkeypatch.setattr(L, "_run_once", run_once)
    monkeypatch.setattr(L, "_wait_for_memory", lambda limit: True)
    monkeypatch.setattr(L, "seed_profile", lambda p: p.mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(L, "KILLED_PAUSE_S", 0)
    return seen


def test_a_run_killed_after_libreoffice_worked_is_run_again(monkeypatch):
    L._OK.add(EXE)
    L._WARM.add(EXE)
    seen = _fake_runs(monkeypatch, [KILLED, 0])
    r = L._run_soffice([EXE, "--convert-to", "pdf", "x.pptx"], 30)
    assert r.returncode == 0 and len(seen) == 2
    assert any(str(a).startswith("-env:UserInstallation=") for a in seen[1])   # the second run gets a new profile
    assert r.crashed_once                                                       # so the kept profile is thrown away


def test_a_first_run_killed_is_not_run_again(monkeypatch):
    L._WARM.add(EXE)
    seen = _fake_runs(monkeypatch, [KILLED, 0])
    r = L._run_soffice([EXE, "--convert-to", "pdf", "x.pptx"], 30)
    assert r.returncode == KILLED and len(seen) == 1


def test_a_successful_run_marks_libreoffice_as_working(monkeypatch):
    L._WARM.add(EXE)
    _fake_runs(monkeypatch, [0])
    L._run_soffice([EXE, "--convert-to", "pdf", "x.pptx"], 30)
    assert EXE in L._OK


def test_past_its_wait_a_run_without_a_slot_waits_for_memory(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "_slot_dir", lambda: tmp_path / "slots")
    monkeypatch.setattr(L, "slots", lambda: 1)
    monkeypatch.setattr(L, "SLOT_WAIT_S", 1.5)
    low = [True]
    monkeypatch.setattr(L, "has_room", lambda: not low[0])
    with L.gate(1.0) as first:                        # holds the only slot
        assert first
        t0 = time.time()
        with L.gate(1.0) as second:                   # wait 0.5 s, then memory is low: keeps waiting to 1.5 s
            assert not second
        assert time.time() - t0 >= 1.4
        low[0] = False
        t0 = time.time()
        with L.gate(1.0) as third:                    # memory is fine: goes ahead after the normal 0.5 s
            assert not third
        assert time.time() - t0 < 1.2
