"""The causes behind LibreOffice runs that failed, from the LibreOffice soak (testkit/lo_soak.py, FAILURE_MODES_0032
L1-L7), each fixed where it starts:

- L1 a run that died left ".~lock.<name>#" next to the file it saved, and the next run aborted its own save
  ("SfxBaseModel::impl_store failed") and exited 0 with no file: no meshpool profile writes or honours lock files now,
  including the bare profiles convert_document and the office kits made themselves.
- L2 damaged or fake Office files went to LibreOffice: random bytes named .xlsx were drawn as text for 70-160 s,
  holding a LibreOffice slot; they are refused before LibreOffice starts, with the reason.
- L3 the agents' `soffice --convert-to` said exit 0 when LibreOffice wrote nothing.
- L4 an export filter for another module (Calc's xlsx filter on a CSV saved as .xlsx, which opens in Writer) ended
  LibreOffice with signal 6, and in the shared or kept LibreOffice every conversion in flight with it.
- L5 kept LibreOffice processes stood outside the slots and grew to 1-1.5 GB; the system killed them mid-conversion.
  Inside the slots, a kept one gives its slot up when another conversion waits for it.
"""
import os
import shutil
import stat
import sys
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness import lo_run  # noqa: E402

posix = pytest.mark.skipif(os.name == "nt", reason="fake programs are shell scripts")


def _real_soffice():
    """meshpool's LibreOffice, else a system one (as MH_ALLOW_SYSTEM_SOFFICE=1 would use it), else None."""
    from meshpool_harness import office_runtime
    return office_runtime.find_soffice() or shutil.which("soffice")


# ------------------------------------------------------------------------------------------------ L1: lock files
def test_the_profile_turns_off_lock_files_opencl_and_skia():
    from engines.forge.common import QUIET_PROFILE
    for key in ('<prop oor:name="UseDocumentOOoLockFile" oor:op="fuse"><value>false</value>',
                '<prop oor:name="UseOpenCL" oor:op="fuse"><value>false</value>',
                '<prop oor:name="UseSkia" oor:op="fuse"><value>false</value>',
                '<prop oor:name="UserAutoSaveEnabled" oor:op="fuse"><value>false</value>'):
        assert key in QUIET_PROFILE, key


def test_a_profile_the_caller_made_gets_the_settings(tmp_path, monkeypatch):
    """convert_document passes an empty folder of its own; the office kits pass a profile LibreOffice set up with its
    defaults (--terminate_after_init). Both run with meshpool's settings; a folder that does not exist is left alone."""
    monkeypatch.delenv("UserInstallation", raising=False)
    from engines.forge.common import QUIET_MARK
    bare = tmp_path / "bare"
    bare.mkdir()
    lo_run.harden(["/x/soffice", f"-env:UserInstallation={bare.as_uri()}", "--convert-to", "pdf", "a.docx"])
    assert QUIET_MARK in (bare / "user" / "registrymodifications.xcu").read_text()
    kit = tmp_path / "kit"
    (kit / "user").mkdir(parents=True)
    xcu = kit / "user" / "registrymodifications.xcu"
    xcu.write_text('<?xml version="1.0"?><oor:items xmlns:oor="http://openoffice.org/2001/registry">'
                   '<item oor:path="/x"><prop oor:name="y"><value>1</value></prop></item></oor:items>')
    lo_run.harden(["/x/soffice", f"-env:UserInstallation={kit.as_uri()}", "--headless", "macro:///x", "b.xlsx"])
    text = xcu.read_text()
    assert QUIET_MARK in text and '<item oor:path="/x">' in text and text.endswith("</oor:items>")
    lo_run.harden(["/x/soffice", f"-env:UserInstallation={kit.as_uri()}", "--headless", "b.xlsx"])
    assert xcu.read_text() == text                                          # added once
    lo_run.harden(["/x/soffice", f"-env:UserInstallation={(tmp_path / 'none').as_uri()}", "b.xlsx"])
    assert not (tmp_path / "none").exists()


def test_quiet_profile_reads_file_urls_and_paths(tmp_path):
    d = tmp_path / "a b"
    d.mkdir()
    lo_run.quiet_profile(d.as_uri())                                        # %20 in the URL
    assert (d / "user" / "registrymodifications.xcu").is_file()
    e = tmp_path / "plain"
    e.mkdir()
    lo_run.quiet_profile(str(e))
    assert (e / "user" / "registrymodifications.xcu").is_file()
    lo_run.quiet_profile("$SYSUSERCONFIG/x")                                # LibreOffice's own: nothing made
    lo_run.quiet_profile("relative/p")
    assert not Path("relative").exists()


@pytest.mark.skipif(not _real_soffice(), reason="needs LibreOffice")
def test_a_lock_left_by_a_dead_run_no_longer_stops_the_save(tmp_path, monkeypatch):
    """Before: exit 0, "SfxBaseModel::impl_store ... failed: Io Abort", no workbook. Through run_soffice with the bare
    profile convert_document makes, and with a lock as old as the run (not cleared by _clear_own_locks)."""
    monkeypatch.delenv("UserInstallation", raising=False)
    import openpyxl
    src = tmp_path / "Book.xlsx"
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["A2"] = 2, "=A1*21"
    wb.save(src)
    out = tmp_path / "out"
    out.mkdir()
    (out / ".~lock.Book.xlsx#").write_text(",someone,host,01.01.2026 00:00,file:///x;")
    prof = tmp_path / "profile"
    prof.mkdir()
    t0 = time.time()
    r = lo_run.run_soffice([_real_soffice(), f"-env:UserInstallation={prof.as_uri()}", "--headless", "--convert-to",
                            "xlsx:Calc MS Excel 2007 XML", "--outdir", str(out), str(src)], 120)
    assert r.returncode == 0 and "impl_store" not in (r.stderr or ""), r.stderr
    assert lo_run._made_since([out / "Book.xlsx"], t0)


# ------------------------------------------------------------------------------------------------ L2: bad inputs
def _docx(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document/>" * 200)
    return path


def test_damaged_and_fake_office_files_are_refused(tmp_path):
    good = _docx(tmp_path / "good.docx")
    assert lo_run.bad_input(good) == ""
    cut = tmp_path / "cut.docx"
    cut.write_bytes(good.read_bytes()[: good.stat().st_size // 2])
    assert "damaged" in lo_run.bad_input(cut) and "cut.docx" in lo_run.bad_input(cut)
    rnd = tmp_path / "random.xlsx"
    rnd.write_bytes(bytes(range(256)) * 400)
    assert "not a real .xlsx" in lo_run.bad_input(rnd)
    (tmp_path / "empty.pptx").write_bytes(b"")
    assert "empty" in lo_run.bad_input(tmp_path / "empty.pptx")
    other = tmp_path / "other.xlsx"
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("photo.jpg", b"x")
    assert "without the parts" in lo_run.bad_input(other)
    (tmp_path / "x.pdf").write_bytes(b"\x00\x01garbage" * 100)
    assert "not a PDF" in lo_run.bad_input(tmp_path / "x.pdf")


def test_files_libreoffice_reads_under_an_office_name_are_let_through(tmp_path):
    """Web exports save CSV or HTML as .xlsx, an old .doc is renamed .docx, Windows text is in cp1252: LibreOffice
    opens all of them by their contents."""
    (tmp_path / "export.xlsx").write_text("Region,Sales\nNorth,1240\nSouth,980\n")
    (tmp_path / "page.xls.xlsx").write_text("<html><table><tr><td>1</td></tr></table></html>")
    (tmp_path / "old.docx").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600)
    (tmp_path / "win.xlsx").write_bytes("Café;Straße;Ünit\n".encode("cp1252") * 50)
    (tmp_path / "u16.xlsx").write_bytes("a\tb\n1\t2\n".encode("utf-16"))
    (tmp_path / "ok.pdf").write_bytes(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n" + b"\x00" * 100)
    (tmp_path / "notes.txt").write_bytes(b"\x00\x01")                       # not an Office name: LibreOffice decides
    for n in ("export.xlsx", "page.xls.xlsx", "old.docx", "win.xlsx", "u16.xlsx", "ok.pdf", "notes.txt"):
        assert lo_run.bad_input(tmp_path / n) == "", n
    assert lo_run.bad_input(tmp_path / "missing.docx") == ""                # LibreOffice says it cannot find it


@posix
def test_a_refused_file_never_starts_libreoffice(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    exe = tmp_path / "soffice"
    exe.write_text(f"#!/bin/sh\necho run >> {runs}\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    rnd = tmp_path / "random.xlsx"
    rnd.write_bytes(os.urandom(50_000))
    r = lo_run.run_soffice([str(exe), "--convert-to", "pdf", "--outdir", str(tmp_path / "o"), str(rnd)], 60)
    assert not runs.exists()
    assert r.returncode == 0 and "random.xlsx is damaged or is not a real .xlsx file" in r.stderr
    why = lo_run.failure_reason(r.returncode, r.stderr, str(exe))
    assert why.startswith("LibreOffice made no file and said: Error: source file could not be loaded: random.xlsx")
    assert lo_run.conversion_inputs([str(exe), "--headless", "--convert-to", "pdf", "--outdir", "/o", "a.docx",
                                     "b.pptx"]) == [Path("a.docx"), Path("b.pptx")]
    assert lo_run.conversion_inputs([str(exe), "--headless", "macro:///x", "a.docx"]) == []


def test_the_kept_and_shared_libreoffice_are_not_handed_a_refused_file(tmp_path, monkeypatch):
    from meshpool_harness import lo_session, lo_shared
    called = []
    monkeypatch.setattr(lo_shared, "enabled", lambda: True)
    monkeypatch.setattr(lo_shared, "_send", lambda *a, **k: called.append(a) or True)
    monkeypatch.setattr(lo_session, "real_office", lambda exe: True)
    rnd = tmp_path / "random.docx"
    rnd.write_bytes(os.urandom(20_000))
    assert lo_session.convert("/x/soffice", str(rnd), "pdf", str(tmp_path / "o"), 30) is None
    assert lo_shared.run("/x/soffice", ["--convert-to", "pdf", str(rnd)], str(tmp_path), 30) is None
    assert not called


def test_convert_document_says_the_file_is_damaged_and_not_to_retry(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)    # this thread's chat folder, undone after
    cut = tmp_path / "Report.docx"
    cut.write_bytes(_docx(tmp_path / "x.docx").read_bytes()[:300])
    text, failed = O.convert_document(str(cut), "pdf")
    assert failed and "Report.docx was not converted" in text and "damaged" in text
    assert "once more" not in text


# ------------------------------------------------------------------------------------------------ L3: soffice exit
@posix
def test_the_agents_soffice_fails_when_libreoffice_wrote_nothing(tmp_path, monkeypatch, capsys):
    """LibreOffice exits 0 on a file it cannot load; the agent's shell took that as done."""
    from meshpool_harness import office_runtime
    from meshpool_harness import soffice_cli as S
    exe = tmp_path / "soffice"
    exe.write_text("#!/bin/sh\necho 'Error: source file could not be loaded' >&2\nexit 0\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: str(exe))
    monkeypatch.setattr(lo_run, "is_warm", lambda e: True)
    monkeypatch.delenv("UserInstallation", raising=False)
    monkeypatch.setattr(S, "shared_run", lambda exe, args: False)
    doc = _docx(tmp_path / "a.docx")
    assert S.main(["soffice", "--convert-to", "pdf", "--outdir", str(tmp_path / "o"), str(doc)]) == 1
    err = capsys.readouterr().err
    assert "could not be loaded" in err and "a.pdf" in err
    # a file that was written is still exit 0
    exe.write_text(f"#!/bin/sh\nmkdir -p {tmp_path / 'o'}\necho pdf > {tmp_path / 'o' / 'a.pdf'}\nexit 0\n")
    assert S.main(["soffice", "--convert-to", "pdf", "--outdir", str(tmp_path / "o"), str(doc)]) == 0
    shutil.rmtree(tmp_path / "o")


# ------------------------------------------------------------------------------------------------ L4: wrong module
def test_the_module_of_a_file_and_of_an_export_filter(tmp_path):
    assert lo_run.filter_module("xlsx:Calc MS Excel 2007 XML") == "calc"
    assert lo_run.filter_module("docx:MS Word 2007 XML") == "writer"
    assert lo_run.filter_module("pptx:Impress MS PowerPoint 2007 XML") == "impress"
    assert lo_run.filter_module("csv:Text - txt - csv (StarCalc):44,34,76") == "calc"
    assert lo_run.filter_module("pdf") == "" and lo_run.filter_module("xlsx") == ""
    assert lo_run.module_of(_docx(tmp_path / "a.docx")) == "writer"
    import openpyxl
    openpyxl.Workbook().save(tmp_path / "b.xlsx")
    assert lo_run.module_of(tmp_path / "b.xlsx") == "calc"
    (tmp_path / "c.xlsx").write_text("a,b\n1,2\n")
    assert lo_run.module_of(tmp_path / "c.xlsx") == "text"
    assert lo_run.fits("impress", "draw") and lo_run.fits("text", "calc", True) and not lo_run.fits("text", "calc")
    assert not lo_run.fits("", "calc") and lo_run.fits("", "")


@posix
def test_a_calc_filter_on_a_text_document_is_refused_before_libreoffice_starts(tmp_path):
    runs = tmp_path / "runs"
    exe = tmp_path / "soffice"
    exe.write_text(f"#!/bin/sh\necho run >> {runs}\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    doc = _docx(tmp_path / "Memo.docx")
    r = lo_run.run_soffice([str(exe), "--headless", "--calc", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                            "--outdir", str(tmp_path / "o"), str(doc)], 60)
    assert not runs.exists() and "Memo.docx is a text document, not a spreadsheet" in r.stderr
    csv = tmp_path / "export.xlsx"
    csv.write_text("a,b\n1,2\n")
    lo_run.run_soffice([str(exe), "--headless", "--calc", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                        "--outdir", str(tmp_path / "o"), str(csv)], 60)
    assert runs.read_text().count("run") == 1                               # text opens in Calc with --calc


def test_the_shared_libreoffice_never_gets_a_filter_for_another_module(tmp_path, monkeypatch):
    """A CSV saved as .xlsx went to the shared LibreOffice for recalculation, opened in Writer, and Calc's export
    filter ended that LibreOffice and every conversion in it (rc 134). The one-off run (with --calc) does it now."""
    from meshpool_harness import lo_session, lo_shared
    called = []
    monkeypatch.setattr(lo_shared, "enabled", lambda: True)
    monkeypatch.setattr(lo_shared, "_send", lambda *a, **k: called.append(a) or True)
    monkeypatch.setattr(lo_session, "real_office", lambda exe: True)
    csv = tmp_path / "export.xlsx"
    csv.write_text("a,b\n1,2\n")
    doc = _docx(tmp_path / "a.docx")
    for f in (csv, doc):
        assert lo_session.convert("/x/soffice", str(f), "xlsx:Calc MS Excel 2007 XML", str(tmp_path / "o"), 30) is None
        assert lo_shared.run("/x/soffice", ["--convert-to", "xlsx:Calc MS Excel 2007 XML", str(f)], str(tmp_path),
                             30) is None
    assert not called
    lo_shared.run("/x/soffice", ["--convert-to", "pdf", str(doc)], str(tmp_path), 30)
    assert len(called) == 1                                                 # no filter named: LibreOffice picks


@pytest.mark.skipif(not _real_soffice(), reason="needs LibreOffice")
def test_recalculating_a_csv_saved_as_xlsx_no_longer_crashes_libreoffice(tmp_path, monkeypatch):
    """Before: the shared LibreOffice died with "Fatal exception: Signal 6" (exit 134); now qa.recalc's one-off run
    opens it in Calc and the workbook comes back with its values."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    monkeypatch.setenv("MH_LO_SHARED", "1")
    monkeypatch.setenv("MH_LO_SHARED_DIR", str(tmp_path / "lo"))
    monkeypatch.setenv("MH_CONVERT_CACHE", "0")
    monkeypatch.setenv("MH_INCIDENTS", str(tmp_path / "incidents.jsonl"))
    from engines.sheets import qa
    from meshpool_harness import lo_shared
    csv = tmp_path / "export.xlsx"
    csv.write_text("Region,Sales\nNorth,1240\nSouth,980\n")
    try:
        wb = qa.recalc_values(str(csv))
        assert wb.active["B2"].value == 1240
    finally:
        lo_shared.stop()
    inc = (tmp_path / "incidents.jsonl").read_text() if (tmp_path / "incidents.jsonl").exists() else ""
    assert "shared-lost" not in inc and "crash" not in inc


# ------------------------------------------------------------------------------------------------ L5: memory
@pytest.fixture
def slot_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LO_SHARED_DIR", str(tmp_path / "lo"))
    monkeypatch.setenv("MH_LO_SLOTS", "1")
    monkeypatch.setenv("MH_LO_NEED_MB", "0")
    return tmp_path / "lo" / "slots"


def test_a_kept_libreoffice_takes_a_slot_and_gives_it_back(slot_dir, monkeypatch):
    """Five chats kept five LibreOffice processes next to the one-off runs; on a 3 GB laptop the system killed them
    mid-conversion. A kept session now holds one of the slots for as long as it runs, and none is started without."""
    from meshpool_harness import lo_session as LS
    starts = []

    def fake_start_once(self, wait):
        starts.append(wait)
        self.office = self.worker = object()
    monkeypatch.setattr(LS.Session, "_start_once", fake_start_once)
    monkeypatch.setattr(lo_run, "is_warm", lambda exe: True)
    monkeypatch.setattr(lo_run, "mark_warm", lambda exe: None)
    a, b = LS.Session("/x/soffice", "py"), LS.Session("/x/soffice", "py")
    a._start()
    assert a.slot is not None and len(starts) == 1
    with pytest.raises(LS.NoSlot):
        b._start()                                                          # the one slot is a's
    assert len(starts) == 1 and b.slot is None
    with lo_run.gate(2) as held:                                            # a one-off waits for it, then goes ahead
        assert held is False
    a.office = a.worker = a.profile = None
    a._free_slot()
    b._start()
    assert b.slot is not None
    b._free_slot()


def test_no_slot_is_not_counted_as_a_failure(slot_dir, monkeypatch, tmp_path):
    from meshpool_harness import incidents as IN
    from meshpool_harness import lo_session as LS
    monkeypatch.setattr(IN, "path", lambda: tmp_path / "incidents.jsonl")
    held = lo_run.take_slot()
    try:
        s = LS.Session("/x/soffice", "py")
        with pytest.raises(LS.NoSlot):
            s._convert("a", "b", "pdf", "", "", "", False, 10)
        assert s.broken_until == 0 and not (tmp_path / "incidents.jsonl").exists()
    finally:
        held.close()


def test_memory_short_means_no_new_libreoffice(slot_dir, monkeypatch):
    monkeypatch.setenv("MH_LO_NEED_MB", "1000000000")                      # more than any computer has
    assert not lo_run.has_room() and lo_run.take_slot() is None
    t0 = time.time()
    with lo_run.gate(3):                                                    # waits its share of the time, then runs
        pass
    assert 1.0 <= time.time() - t0 < 10
    monkeypatch.setenv("MH_LO_NEED_MB", "0")
    assert lo_run.has_room()


def test_a_kept_libreoffice_that_grew_too_big_is_restarted_between_conversions(monkeypatch):
    from meshpool_harness import lo_session as LS
    s = LS.Session("/x/soffice", "py")

    class W:
        stdin = type("I", (), {"write": lambda self, x: None, "flush": lambda self: None})()
    s.worker, s.office = W(), type("O", (), {"pid": 1})()
    monkeypatch.setattr(s, "_read", lambda t: {"id": s.next_id, "ok": True})
    monkeypatch.setattr(s, "_arm_idle", lambda: None)
    stopped = []
    monkeypatch.setattr(s, "_stop", lambda free=True: stopped.append(1))
    monkeypatch.setattr(LS, "tree_mb", lambda pid: 500.0)
    s._send("a", "b", "pdf", "", "", "", False, 10)
    assert not stopped
    monkeypatch.setattr(LS, "tree_mb", lambda pid: 1500.0)
    s._send("a", "b", "pdf", "", "", "", False, 10)
    assert stopped == [1] and s.jobs == 2                                   # the conversion itself counted
    monkeypatch.setenv("MH_LO_RECYCLE_MB", "0")
    s._send("a", "b", "pdf", "", "", "", False, 10)
    assert stopped == [1]


def test_a_conversion_waiting_for_a_slot_is_seen_and_goes_first(slot_dir):
    """With a slot taken by each chat's kept LibreOffice, the other chats' one-off conversions waited their whole
    wait (soak: 'no free slot of 2 in 300 s'). A waiting conversion now says so, and no kept session takes a slot
    before it."""
    import threading
    held = lo_run.take_slot()
    got = []

    def one_off():
        with lo_run.gate(20) as h:
            got.append(h)
    t = threading.Thread(target=one_off)
    t.start()
    end = time.time() + 5
    while not lo_run.slot_wanted() and time.time() < end:
        time.sleep(0.1)
    assert lo_run.slot_wanted()
    held.close()
    t.join(10)
    assert got == [True]                                                   # the waiting one got the slot
    assert not lo_run.slot_wanted() and not list(slot_dir.glob("want-*"))


def test_a_kept_session_does_not_take_a_slot_a_conversion_waits_for(slot_dir, monkeypatch):
    monkeypatch.setattr(lo_run, "slot_wanted", lambda: True)
    assert lo_run.take_slot() is None


def test_a_kept_libreoffice_gives_its_slot_to_a_waiting_conversion(monkeypatch):
    from meshpool_harness import lo_session as LS
    s = LS.Session("/x/soffice", "py")

    class W:
        stdin = type("I", (), {"write": lambda self, x: None, "flush": lambda self: None})()
    s.worker, s.office, s.slot = W(), type("O", (), {"pid": 1})(), object()
    monkeypatch.setattr(s, "_read", lambda t: {"id": s.next_id, "ok": True})
    monkeypatch.setattr(s, "_arm_idle", lambda: None)
    monkeypatch.setattr(LS, "tree_mb", lambda pid: 100.0)
    stopped = []
    monkeypatch.setattr(s, "_stop", lambda free=True: stopped.append(free))
    monkeypatch.setattr(lo_run, "slot_wanted", lambda: False)
    s._send("a", "b", "pdf", "", "", "", False, 10)
    assert not stopped
    monkeypatch.setattr(lo_run, "slot_wanted", lambda: True)
    s._send("a", "b", "pdf", "", "", "", False, 10)
    assert stopped == [True] and s.jobs == 2                               # after its conversion, never during
