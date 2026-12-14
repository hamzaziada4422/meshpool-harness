"""One LibreOffice for every meshpool process (meshpool_harness/lo_shared.py): conversions are handed to it over
LibreOffice's own single-instance pipe, so no process starts a LibreOffice of its own and LibreOffice's Python is
never used. Anything it cannot do returns None and the caller runs the one-off conversion as before."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from meshpool_harness import lo_shared as SH  # noqa: E402
from meshpool_harness import office_runtime  # noqa: E402

pytestmark = pytest.mark.timeout(600)


@pytest.mark.skipif(sys.platform == "darwin", reason="bytes recorded on Linux; on a Mac /tmp resolves to /private/tmp")
def test_the_message_is_the_one_a_second_soffice_sends():
    """Bytes recorded (strace) from LibreOffice 24.2's own `soffice --convert-to` handing a job to a running one."""
    got = SH.message("/tmp/lo", ["--headless", "--convert-to", "pdf", "--outdir", "/tmp/lo/fw/st2", "/tmp/lo/fw/a.pptx"])
    assert got == (b"InternalIPC::Arguments1file:///tmp/lo,--headless,--convert-to,pdf,--outdir,/tmp/lo/fw/st2,"
                   b"/tmp/lo/fw/a.pptx\0")
    assert SH.message("/", ["a,b", "c\\d"]).endswith(b",a\\,b,c\\\\d\0")       # commas and backslashes escaped


def test_the_pipe_name_is_the_one_libreoffice_opens_for_a_profile():
    """Recorded: -env:UserInstallation=file:///tmp/lo/prof opened /tmp/OSL_PIPE_0_SingleOfficeIPC_864e65ee...c7c4."""
    assert SH.pipe_hash("file:///tmp/lo/prof") == "864e65ee24faffcd3d42f4ee319c7c4"


def test_on_by_default(monkeypatch):
    monkeypatch.delenv("MH_LO_SHARED", raising=False)
    assert SH.enabled() == sys.platform.startswith("linux")    # on by default on Linux only; elsewhere MH_LO_SHARED=1


def test_turned_off_it_does_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_LO_SHARED", "0")
    assert SH.run("/usr/bin/soffice", ["--version"], str(tmp_path)) is None
    assert SH.convert("/usr/bin/soffice", str(tmp_path / "a.docx"), "pdf", str(tmp_path)) is None


# ---------------------------------------------------------------- with a real LibreOffice
@pytest.fixture
def lo(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_CONVERT_CACHE", "0")
    monkeypatch.setenv("MH_LO_SHARED_DIR", str(tmp_path / "shared"))
    monkeypatch.setenv("MH_LO_TRACE", str(tmp_path / "trace.jsonl"))
    monkeypatch.setenv("MH_LO_SHARED", "1")                # off for the rest of the suite (conftest)
    exe = office_runtime.find_soffice()
    from meshpool_harness.lo_session import real_office
    if not exe or not real_office(exe):
        pytest.skip("LibreOffice is not installed here")
    yield exe
    SH.stop(exe)


def _docx(path: Path, text: str) -> Path:
    from docx import Document
    d = Document()
    d.add_paragraph(text)
    d.save(path)
    return path


def _xlsx(path: Path, a: int) -> Path:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["A2"], ws["A3"] = a, 7, "=A1*A2"
    wb.save(path)
    return path


def _starts(tmp_path) -> list:
    f = tmp_path / "trace.jsonl"
    return [r for r in map(json.loads, f.read_text().splitlines()) if r["kind"] in ("oneoff", "session", "shared")] \
        if f.exists() else []


_CONVERT = ("import sys; sys.path.insert(0, sys.argv[1]); from meshpool_harness import lo_shared, office_runtime; "
            "p = lo_shared.convert(office_runtime.find_soffice(), sys.argv[2], sys.argv[3], sys.argv[4], 120); "
            "sys.exit(0 if p else 3)")


def test_many_processes_share_one_libreoffice(lo, tmp_path):
    """Four processes, two of them at once, as a deck job, the office tools server and a workbook job's checks are:
    one LibreOffice is started for all of them, and every file is converted."""
    srcs = [_docx(tmp_path / f"d{i}.docx", f"page {i}") for i in range(4)]
    run = [sys.executable, "-c", _CONVERT, str(APP)]
    assert subprocess.run(run + [str(srcs[0]), "pdf", str(tmp_path / "o0")], timeout=300).returncode == 0
    both = [subprocess.Popen(run + [str(s), "pdf", str(tmp_path / f"o{i}")]) for i, s in ((1, srcs[1]), (2, srcs[2]))]
    assert [p.wait(300) for p in both] == [0, 0]
    assert SH.convert(lo, str(srcs[3]), "pdf", str(tmp_path / "o3")) is not None
    for i in range(4):
        assert (tmp_path / f"o{i}" / f"d{i}.pdf").read_bytes().startswith(b"%PDF")
    assert [r["kind"] for r in _starts(tmp_path)] == ["shared"]
    st = SH.status(lo)
    assert st["running"]
    if os.name != "nt":
        assert os.path.exists(SH._socket_path(Path(st["dir"])))      # the pipe name computed is LibreOffice's own


def test_a_workbook_is_recalculated(lo, tmp_path):
    import openpyxl
    for a in (6, 8):                                              # the second one in the LibreOffice already running
        out = SH.convert(lo, str(_xlsx(tmp_path / f"m{a}.xlsx", a)), "xlsx:Calc MS Excel 2007 XML",
                         str(tmp_path / "out"))
        assert out is not None
        assert openpyxl.load_workbook(out, data_only=True).active["A3"].value == a * 7
    assert len(_starts(tmp_path)) == 1


def test_a_file_it_cannot_convert_goes_back_to_the_caller(lo, tmp_path):
    """No file made: None, so the caller's one-off run says why. LibreOffice stays up for the next file."""
    bad = tmp_path / "gone.docx"                                  # LibreOffice cannot load it
    assert SH.convert(lo, str(bad), "pdf", str(tmp_path / "o")) is None
    assert SH.convert(lo, str(_docx(tmp_path / "ok.docx", "ok")), "pdf", str(tmp_path / "o")) is not None
    assert len(_starts(tmp_path)) == 1


def test_a_libreoffice_that_died_is_replaced_on_the_next_call(lo, tmp_path):
    assert SH.convert(lo, str(_docx(tmp_path / "a.docx", "a")), "pdf", str(tmp_path / "o")) is not None
    st = SH._state(SH._dir(lo))
    SH._kill_pids(st["pids"])                                     # LibreOffice crashed; its owner notices and ends
    assert SH.convert(lo, str(_docx(tmp_path / "b.docx", "b")), "pdf", str(tmp_path / "o")) is not None
    assert len(_starts(tmp_path)) == 2


def test_it_stops_when_idle(lo, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LO_IDLE_S", "5")
    assert SH.convert(lo, str(_docx(tmp_path / "a.docx", "a")), "pdf", str(tmp_path / "o")) is not None
    st = SH._state(SH._dir(lo))
    assert SH._alive(st["owner"])
    end = time.time() + 30
    while time.time() < end and (SH._alive(st["owner"]) or any(SH._alive(p) for p in st["pids"])):
        time.sleep(0.5)
    assert not SH._alive(st["owner"]) and not any(SH._alive(p) for p in st["pids"])
    assert not SH.status(lo)["running"]


def test_the_agents_soffice_uses_it(lo, tmp_path):
    """`soffice --headless --convert-to pdf --outdir out a.docx` typed in an agent's shell starts nothing new."""
    from meshpool_harness import soffice_cli
    assert soffice_cli.plain_conversion(["--headless", "--convert-to", "pdf", "--outdir", "out", "a.docx"]) == \
        ("pdf", "out", ["a.docx"])
    assert soffice_cli.plain_conversion(["--headless", "--cat", "a.docx"]) is None
    assert soffice_cli.plain_conversion(["-env:UserInstallation=file:///x", "--convert-to", "pdf", "a"]) is None
    _docx(tmp_path / "a.docx", "a")
    _docx(tmp_path / "b.docx", "b")
    for f in ("a.docx", "b.docx"):
        r = subprocess.run([sys.executable, str(APP / "meshpool_harness" / "soffice_cli.py"), "--headless",
                            "--convert-to", "pdf", "--outdir", "out", f], cwd=tmp_path, capture_output=True,
                           text=True, timeout=300)
        assert r.returncode == 0 and (tmp_path / "out" / f.replace(".docx", ".pdf")).is_file(), r.stderr
    assert [r["kind"] for r in _starts(tmp_path)] == ["shared"]
