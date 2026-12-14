"""The persistent LibreOffice session (meshpool_harness/lo_session.py): one LibreOffice for many conversions, closed when
idle, restarted after a crash, and never in the way: anything it cannot do falls back to the one-off run."""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import lo_session as LS  # noqa: E402
from meshpool_harness import office_runtime  # noqa: E402

pytestmark = pytest.mark.timeout(600)


@pytest.fixture(autouse=True)
def _per_process_session(monkeypatch):
    """These tests are about the per-process kept session: the shared LibreOffice (lo_shared.py, on by default) is
    turned off so they reach it."""
    monkeypatch.setenv("MH_LO_SHARED", "0")


@pytest.fixture
def lo(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_CONVERT_CACHE", "0")            # every call converts: the session does the work
    monkeypatch.setenv("MH_LO_RESIDENT", "1")              # on by default on Linux only; the tests opt in elsewhere
    if sys.platform == "darwin" and os.environ.get("MH_TEST_LO_PYTHON_MAC") != "1":
        # The probe below starts LibreOffice's own Python, which macOS kills at launch on a Mac ("Launch Constraint
        # Violation"), and every kill puts up a "quit unexpectedly" window on the screen of whoever runs the suite.
        # The app never starts it on a Mac (lo_session.enabled() is off there), so there is nothing here to test.
        pytest.skip("macOS: the kept session is off and LibreOffice's Python is never started (MH_TEST_LO_PYTHON_MAC=1 to try)")
    exe = office_runtime.find_soffice()
    if not exe or not LS.real_office(exe) or not LS.lo_python(exe):
        pytest.skip("LibreOffice with its Python (uno) is not installed here (CI installs python3-uno)")
    LS.close_all()
    LS._SESSIONS.clear()
    yield exe
    LS.close_all()
    LS._SESSIONS.clear()


def _docx(path: Path, text: str) -> Path:
    from docx import Document
    d = Document()
    d.add_paragraph(text)
    d.save(path)
    return path


def _xlsx(path: Path) -> Path:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["A2"], ws["A3"] = 6, 7, "=A1*A2"
    wb.save(path)
    return path


def _soffice_children() -> list:
    import psutil
    found = []
    for p in psutil.Process().children(recursive=True):
        try:
            if p.name().startswith("soffice"):
                found.append(p)
        except (psutil.Error, OSError):      # the child exited between the listing and the read
            continue
    return found


def test_many_conversions_start_one_libreoffice(lo, tmp_path):
    from engines.forge.common import soffice_convert
    for i in range(5):
        out = soffice_convert(str(_docx(tmp_path / f"d{i}.docx", f"page {i}")), "pdf", str(tmp_path / "out"))
        assert out.read_bytes()[:4] == b"%PDF"
    st = LS.stats()[lo]
    assert st["starts"] == 1 and st["jobs"] == 5             # was five LibreOffice starts, one per file


def test_recalculation_goes_through_the_session_and_computes_formulas(lo, tmp_path):
    import openpyxl
    from engines.sheets import qa
    made = qa.recalc(str(_xlsx(tmp_path / "f.xlsx")), str(tmp_path / "out"))
    assert openpyxl.load_workbook(made, data_only=True).active["A3"].value == 42
    assert LS.stats()[lo]["jobs"] == 1


def test_formats_the_app_asks_for(lo, tmp_path):
    from engines.forge.common import soffice_convert
    src = _docx(tmp_path / "w.docx", "hello")
    for to, magic in (("pdf", b"%PDF"), ("odt", b"PK"), ("docx", b"PK")):
        assert soffice_convert(str(src), to, str(tmp_path / to)).read_bytes()[:len(magic)] == magic
    x = soffice_convert(str(_xlsx(tmp_path / "x.xlsx")), "xlsx:Calc MS Excel 2007 XML", str(tmp_path / "xo"))
    assert x.read_bytes()[:2] == b"PK"
    assert LS.stats()[lo]["starts"] == 1


def _still_there(p) -> bool:
    """A process that is running and not a zombie; one that exits while it is looked at counts as gone."""
    import psutil
    try:
        return p.is_running() and p.status() != "zombie"
    except (psutil.Error, OSError):
        return False


def test_it_closes_when_idle_and_starts_again_on_the_next_call(lo, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LO_IDLE_S", "5")
    assert LS.convert(lo, str(_docx(tmp_path / "a.docx", "a")), "pdf", str(tmp_path / "o")) is not None
    s = LS._SESSIONS[lo]
    assert s.alive() and _soffice_children()
    import psutil
    kept = psutil.Process(s.office.pid)
    mine = [kept] + kept.children(recursive=True)            # this session's LibreOffice and what it started
    end = time.time() + 30
    while s.office is not None and time.time() < end:
        time.sleep(0.5)
    assert s.office is None and not s.alive()                # closed, with its profile folder
    # only this session's processes are looked at: under xdist another test on the worker may have a LibreOffice of
    # its own running (a soffice.bin started by another test was seen here)
    deadline = time.time() + 5
    while time.time() < deadline and [p for p in mine if _still_there(p)]:
        time.sleep(0.1)
    assert not [p for p in mine if _still_there(p)]
    assert LS.convert(lo, str(_docx(tmp_path / "b.docx", "b")), "pdf", str(tmp_path / "o")) is not None
    assert s.starts == 2


def test_a_crashed_libreoffice_is_replaced_on_the_next_call(lo, tmp_path):
    assert LS.convert(lo, str(_docx(tmp_path / "a.docx", "a")), "pdf", str(tmp_path / "o")) is not None
    s = LS._SESSIONS[lo]
    for p in _soffice_children():
        p.kill()
    time.sleep(1)
    assert LS.convert(lo, str(_docx(tmp_path / "b.docx", "b")), "pdf", str(tmp_path / "o")) is not None
    assert s.starts == 2 and s.alive()


def test_a_file_it_cannot_open_falls_back_and_the_session_stays(lo, tmp_path):
    from engines.forge.common import soffice_convert
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"PK\x03\x04 not really a document")
    assert LS.convert(lo, str(bad), "pdf", str(tmp_path / "o")) is None   # the caller runs the one-off command
    with pytest.raises(RuntimeError):
        soffice_convert(str(bad), "pdf", str(tmp_path / "o2"))
    good = _docx(tmp_path / "g.docx", "fine")
    assert soffice_convert(str(good), "pdf", str(tmp_path / "o3")).exists()
    assert LS._SESSIONS[lo].starts == 1


def test_parallel_callers_share_it(lo, tmp_path):
    from engines.forge.common import soffice_convert
    srcs = [_docx(tmp_path / f"p{i}.docx", f"p {i}") for i in range(4)]
    outs, errs = [], []

    def go(src):
        try:
            outs.append(soffice_convert(str(src), "pdf", str(tmp_path / "par")))
        except Exception as e:  # noqa: BLE001
            errs.append(e)
    ts = [threading.Thread(target=go, args=(s,)) for s in srcs]
    for t in ts:
        t.start()
    for t in ts:
        t.join(240)
    assert not errs and len(outs) == 4 and all(o.exists() for o in outs)
    assert LS.stats()[lo]["starts"] == 1


def test_turned_off_or_without_uno_the_one_off_run_still_works(lo, tmp_path, monkeypatch):
    from engines.forge.common import soffice_convert
    monkeypatch.setenv("MH_LO_RESIDENT", "0")
    assert LS.convert(lo, str(_docx(tmp_path / "a.docx", "a")), "pdf", str(tmp_path / "o")) is None
    assert soffice_convert(str(_docx(tmp_path / "b.docx", "b")), "pdf", str(tmp_path / "o")).exists()
    monkeypatch.delenv("MH_LO_RESIDENT")
    monkeypatch.setattr(LS, "lo_python", lambda exe: None)
    LS._SESSIONS.clear()
    assert LS.convert(lo, str(_docx(tmp_path / "c.docx", "c")), "pdf", str(tmp_path / "o")) is None
    assert soffice_convert(str(_docx(tmp_path / "d.docx", "d")), "pdf", str(tmp_path / "o")).exists()


def test_a_stand_in_script_is_never_started_as_a_session(tmp_path):
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    assert not LS.real_office(str(fake))
    assert LS.session(str(fake)) is None


def test_convert_document_never_borrows_the_users_libreoffice(tmp_path, monkeypatch):
    """Without a profile of its own, `soffice --convert-to` handed the job to a LibreOffice the user had open,
    which then quit."""
    from meshpool_harness.agent import office_mcp_server as OM
    src = _docx(tmp_path / "a.docx", "a")
    monkeypatch.setattr(OM, "_soffice", lambda: "/opt/lo/program/soffice")
    monkeypatch.setattr(OM, "_resolve", lambda p, find=True: Path(p))
    monkeypatch.setattr(LS, "convert", lambda *a, **k: None)
    seen = []

    def run(cmd, timeout):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, "", "no")
    monkeypatch.setattr(OM, "_run_soffice", run)
    OM.convert_document(str(src), "pdf")
    assert seen and any(str(a).startswith("-env:UserInstallation=") for a in seen[0])


def test_the_worker_maps_each_target_to_libreoffices_own_filter():
    from meshpool_harness import lo_worker as W
    assert W.FILTERS["impress"]["pdf"] == "impress_pdf_Export"
    assert W.FILTERS["calc"]["xlsx"] == "Calc MS Excel 2007 XML"
    assert W.FILTERS["writer"]["docx"] == "MS Word 2007 XML"
    assert all(set(v) <= {"pdf", "docx", "doc", "odt", "rtf", "txt", "html", "png", "jpg", "svg", "epub", "xlsx",
                          "xls", "ods", "csv", "pptx", "ppt", "odp", "odg"} for v in W.FILTERS.values())


def test_closing_the_app_stops_the_kept_libreoffice_without_waiting(lo, tmp_path):
    from engines.forge.common import kill_all_soffice
    assert LS.convert(lo, str(_docx(tmp_path / "a.docx", "a")), "pdf", str(tmp_path / "o")) is not None
    s = LS._SESSIONS[lo]
    import psutil
    kept = psutil.Process(s.office.pid)
    mine = [kept] + kept.children(recursive=True)            # the kept LibreOffice and what it started (soffice.bin)
    with s.lock:                                             # a conversion in progress holds the lock
        t0 = time.time()
        kill_all_soffice()
        assert time.time() - t0 < 15 and s.office is None
    # the kept LibreOffice is gone. Only its own processes are looked at: under xdist another test on this worker may
    # start a LibreOffice of its own just after the kill (a soffice.bin started a second later was seen)
    deadline = time.time() + 5
    while time.time() < deadline and [p for p in mine if _still_there(p)]:
        time.sleep(0.1)
    assert not [p for p in mine if _still_there(p)]


def test_libreoffice_ends_when_the_app_goes_away_without_closing_it(lo, tmp_path):
    """Review, 0.0.18: soffice runs in a process group of its own, so a crash or kill of the app left it running with
    --accept. The worker now ends LibreOffice once its stdin (the app's pipe) closes, as it does when the app dies."""
    assert LS.convert(lo, str(_docx(tmp_path / "a.docx", "a")), "pdf", str(tmp_path / "o")) is not None
    s = LS._SESSIONS[lo]
    office, worker = s.office, s.worker
    s.office = s.worker = s.profile = None             # the app is gone: nothing will call _stop
    worker.stdin.close()
    end = time.time() + 30
    while office.poll() is None and time.time() < end:
        time.sleep(0.2)
    assert office.poll() is not None                   # LibreOffice exited on its own
    worker.wait(timeout=10)


def test_a_busy_session_hands_the_job_back_instead_of_waiting(lo, tmp_path, monkeypatch):
    """Review, 0.0.18: a preview waited for a 240 s deck render to finish before its own timeout started. Busy past
    BUSY_WAIT_S, the session says so and convert() returns None, so the caller runs its own one-off conversion."""
    assert LS.convert(lo, str(_docx(tmp_path / "a.docx", "a")), "pdf", str(tmp_path / "o")) is not None
    s = LS._SESSIONS[lo]
    monkeypatch.setattr(LS, "BUSY_WAIT_S", 1.0)
    s.lock.acquire()                                     # a long job holds the session
    try:
        t0 = time.time()
        assert LS.convert(lo, str(_docx(tmp_path / "b.docx", "b")), "pdf", str(tmp_path / "o")) is None
        assert time.time() - t0 < 5
    finally:
        s.lock.release()
    assert LS.convert(lo, str(_docx(tmp_path / "c.docx", "c")), "pdf", str(tmp_path / "o")) is not None


@pytest.mark.parametrize("plat, on", [("darwin", False), ("win32", False), ("linux", True)])
def test_libreoffices_python_never_starts_on_a_mac_or_windows_by_default(monkeypatch, plat, on):
    """Owner, Dec 2026: "LibreOfficePython has failed 15 times in 10 mins". On a Mac, LibreOffice's own Python crashed
    when the kept session started it, and macOS put up a crash window for every try. Off by default there and on
    Windows: conversions use the one-off soffice command, as Hermes Agent does, and never start that Python."""
    from meshpool_harness import lo_session as L
    monkeypatch.delenv("MH_LO_RESIDENT", raising=False)
    monkeypatch.setattr(L.sys, "platform", plat)
    assert L.enabled() is on
    started = []
    monkeypatch.setattr(L, "lo_python", lambda exe: started.append(exe) or None)
    monkeypatch.setattr(L, "real_office", lambda exe: True)
    L._SESSIONS.clear()
    assert L.convert("/x/soffice", "/tmp/a.docx", "pdf", "/tmp") is None
    assert (started == []) is (not on)                       # LibreOffice's Python is not even looked for
    monkeypatch.setenv("MH_LO_RESIDENT", "1")
    assert L.enabled() is True


def test_a_broken_link_is_answered_by_one_restart_and_retry(monkeypatch):
    """Windows: a LibreOffice killed under the worker leaves the worker running (soffice.exe is a launcher), so the
    failure shows up as a broken link on the next job: the session starts afresh and does that job again."""
    s = LS.Session("x", "py")
    calls, stops, starts = [], [], []
    monkeypatch.setattr(s, "alive", lambda: True)
    monkeypatch.setattr(s, "_stop", lambda: stops.append(1))
    monkeypatch.setattr(s, "_start", lambda: starts.append(1))

    def send(*a):
        calls.append(1)
        if len(calls) == 1:
            raise LS.ConvertError("com.sun.star.lang.DisposedException: Binary URP bridge disposed")
    monkeypatch.setattr(s, "_send", send)
    s._convert("a", "b", "pdf", "", "", "", False, 5)
    assert len(calls) == 2 and starts and stops

    def fail(*a):
        raise LS.ConvertError("could not open the file")
    monkeypatch.setattr(s, "_send", fail)
    with pytest.raises(LS.ConvertError):
        s._convert("a", "b", "pdf", "", "", "", False, 5)


def test_with_the_shared_libreoffice_no_process_starts_its_own_session(monkeypatch):
    """The shared LibreOffice (lo_shared.py) is on by default everywhere; then no process keeps a session of its own,
    and LibreOffice's Python is never looked for, on Linux too."""
    from meshpool_harness import lo_session as L, lo_shared
    monkeypatch.delenv("MH_LO_RESIDENT", raising=False)
    monkeypatch.setenv("MH_LO_SHARED", "1")
    monkeypatch.setattr(L.sys, "platform", "linux")
    assert lo_shared.enabled() and L.enabled() is False
    started = []
    monkeypatch.setattr(L, "lo_python", lambda exe: started.append(exe) or None)
    monkeypatch.setattr(lo_shared, "convert", lambda *a, **k: None)
    L._SESSIONS.clear()
    assert L.convert("/x/soffice", "/tmp/a.docx", "pdf", "/tmp") is None and started == []
