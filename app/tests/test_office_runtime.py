"""The one LibreOffice (meshpool_harness/office_runtime): one LibreOffice for many conversions, its pre-started profile,
the cache keyed by content, the restart after a crash, the broker that every process of a session shares, and memory
kept bounded. Replaces tests/test_lo_session.py (the kept session is now the runtime's uno driver)."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import lo_session as LS  # noqa: E402
from meshpool_harness import office_runtime as OR  # noqa: E402
from meshpool_harness.office_runtime import broker as B  # noqa: E402
from meshpool_harness.office_runtime import cache as CA  # noqa: E402
from meshpool_harness.office_runtime import engine as E  # noqa: E402

APP = Path(__file__).resolve().parents[1]


def _reset():
    OR.shutdown()
    OR._LOCAL_JOBS.clear()
    OR._BROKER_DOWN_UNTIL[0] = 0.0
    LS.close_all()
    LS._SESSIONS.clear()


@pytest.fixture
def lo(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_CONVERT_CACHE", "0")            # every call converts: the engine does the work
    monkeypatch.setenv("MH_LO_RESIDENT", "1")              # the uno driver: on by default on Linux only
    monkeypatch.setenv("MH_OFFICE_BROKER", "0")            # this process runs the engine itself
    exe = OR.find_soffice()
    if not exe or not LS.real_office(exe) or not LS.lo_python(exe):
        pytest.skip("LibreOffice with its Python (uno) is not installed here (CI installs python3-uno)")
    _reset()
    yield exe
    _reset()


@pytest.fixture
def lo_any(monkeypatch, tmp_path):
    """Any real LibreOffice (no uno needed): the one-off driver."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_BROKER", "0")
    exe = OR.find_soffice()
    if not exe or not LS.real_office(exe):
        pytest.skip("LibreOffice is not installed here")
    _reset()
    yield exe
    _reset()


def _docx(path: Path, text: str) -> Path:
    from docx import Document
    d = Document()
    d.add_paragraph(text)
    d.save(path)
    return path


def _xlsx(path: Path, a1=6, a2=7) -> Path:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["A2"], ws["A3"] = a1, a2, "=A1*A2"
    wb.save(path)
    return path


def _soffice_children() -> list:
    import psutil
    return [p for p in psutil.Process().children(recursive=True) if p.name().startswith("soffice")]


def _eng(exe) -> E.Engine:
    return OR._LOCAL[exe]


# ------------------------------------------------------------------------------------------------ one LibreOffice
def test_many_conversions_start_one_libreoffice(lo, tmp_path):
    from engines.forge.common import soffice_convert
    for i in range(5):
        out = soffice_convert(str(_docx(tmp_path / f"d{i}.docx", f"page {i}")), "pdf", str(tmp_path / "out"))
        assert out.read_bytes()[:4] == b"%PDF"
    st = LS.stats()[lo]
    assert st["starts"] == 1 and st["jobs"] == 5             # was five LibreOffice starts, one per file


def test_recalculation_goes_through_the_runtime_and_computes_formulas(lo, tmp_path):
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


def test_it_closes_when_idle_and_starts_again_on_the_next_call(lo, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LO_IDLE_S", "5")
    OR.convert(_docx(tmp_path / "a.docx", "a"), "pdf", tmp_path / "o")
    s = _eng(lo).uno.session
    assert s.alive() and _soffice_children()
    end = time.time() + 30
    while s.office is not None and time.time() < end:
        time.sleep(0.5)
    assert s.office is None and not s.alive()
    time.sleep(1)
    assert not [p for p in _soffice_children() if p.is_running() and p.status() != "zombie"]
    OR.convert(_docx(tmp_path / "b.docx", "b"), "pdf", tmp_path / "o")
    assert s.starts == 2


def test_a_crashed_libreoffice_is_replaced_and_the_file_tried_again(lo, tmp_path):
    OR.convert(_docx(tmp_path / "a.docx", "a"), "pdf", tmp_path / "o")
    s = _eng(lo).uno.session
    for p in _soffice_children():
        p.kill()
    time.sleep(1)
    assert OR.convert(_docx(tmp_path / "b.docx", "b"), "pdf", tmp_path / "o").exists()
    assert s.starts == 2 and s.alive()


def test_a_file_it_cannot_open_fails_plainly_and_libreoffice_stays(lo, tmp_path):
    from engines.forge.common import soffice_convert
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"PK\x03\x04 not really a document")
    assert LS.convert(lo, str(bad), "pdf", str(tmp_path / "o")) is None   # old entry: the caller reports it
    with pytest.raises(RuntimeError, match="could not convert bad.docx"):
        soffice_convert(str(bad), "pdf", str(tmp_path / "o2"))
    good = _docx(tmp_path / "g.docx", "fine")
    assert soffice_convert(str(good), "pdf", str(tmp_path / "o3")).exists()
    assert _eng(lo).uno.session.starts == 1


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


def test_without_the_kept_libreoffice_the_one_off_driver_does_the_work(lo_any, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_LO_RESIDENT", "0")
    monkeypatch.setenv("MH_CONVERT_CACHE", "0")
    for i in range(3):
        assert OR.convert(_docx(tmp_path / f"a{i}.docx", "a"), "pdf", tmp_path / "o").exists()
    e = _eng(lo_any)
    assert e.uno is None and e.driver().name == "oneoff" and e.oneoff.launches == 3


def test_the_one_off_driver_recalculates_on_load(lo_any, tmp_path, monkeypatch):
    """Mac and Windows: sheets/qa.recalc and xl_values used a bare profile there, so LibreOffice kept the cached
    values of an edited workbook (A3 read 20 when it should be 30). The runtime's profile recalculates on load."""
    import re
    import openpyxl
    monkeypatch.setenv("MH_LO_RESIDENT", "0")
    monkeypatch.setenv("MH_CONVERT_CACHE", "0")
    first = OR.recalc(_xlsx(tmp_path / "s.xlsx", 3, 10), tmp_path / "first")     # cached A3 = 30 now in the file
    stale = tmp_path / "stale.xlsx"
    with zipfile.ZipFile(first) as zi, zipfile.ZipFile(stale, "w") as zo:
        for info in zi.infolist():
            data = zi.read(info)
            if info.filename.startswith("xl/worksheets/sheet"):
                data = re.sub(rb'(<c r="A1"[^>]*><v>)3(</v>)', rb"\g<1>2\g<2>", data)   # an input edited elsewhere
            zo.writestr(info, data)
    assert openpyxl.load_workbook(stale, data_only=True).active["A3"].value == 30   # the cached value is stale
    made = OR.recalc(stale, tmp_path / "out")
    assert openpyxl.load_workbook(made, data_only=True).active["A3"].value == 20


def test_the_profile_is_started_once_so_libreoffice_never_restarts_itself(lo_any, tmp_path, monkeypatch):
    """A fresh profile makes LibreOffice restart itself once after its first-start setup (two soffice.bin per run).
    The pristine profile is made and started once; every run after that is one process."""
    from meshpool_harness.office_runtime import profile as P
    p = P.pristine(lo_any)
    assert (p / ".ready").is_file() and (p / "user").is_dir()
    xcu = (p / "user" / "registrymodifications.xcu").read_text(encoding="utf-8")
    assert "OOXMLRecalcMode" in xcu and "SubstituteFont" in xcu and "RecoveryInfo" in xcu
    assert P.pristine(lo_any) == p                          # made once
    a, b = P.working_copy(lo_any), P.working_copy(lo_any)
    assert a != b and (a / "user" / "fonts").is_dir()


def test_a_kept_libreoffice_is_replaced_after_many_jobs(lo, tmp_path, monkeypatch):
    monkeypatch.setattr(E, "RECYCLE_JOBS", 2)
    for i in range(5):
        OR.convert(_docx(tmp_path / f"r{i}.docx", f"r{i}"), "pdf", tmp_path / "o")
    assert _eng(lo).uno.session.starts == 3                  # 2 + 2 + 1: memory never grows without bound


def test_a_kept_libreoffice_over_its_memory_limit_is_replaced(lo, tmp_path, monkeypatch):
    monkeypatch.setattr(E, "RSS_LIMIT_MB", 1)
    OR.convert(_docx(tmp_path / "m1.docx", "m"), "pdf", tmp_path / "o")
    assert _eng(lo).uno.session.office is None               # stopped right after the job that went over
    OR.convert(_docx(tmp_path / "m2.docx", "m"), "pdf", tmp_path / "o")
    assert _eng(lo).uno.session.starts == 2


def test_two_failures_in_a_row_leave_the_kept_libreoffice_alone_for_a_while(monkeypatch, tmp_path):
    e = E.Engine.__new__(E.Engine)
    e.exe, e.workdir, e.conversions, e.restarts, e.uno_failures, e.uno_off_until = "x", None, 0, 0, 0, 0.0

    class Bad:
        name, launches = "uno", 0

        def convert(self, *a):
            raise E.Failed("the LibreOffice session stopped answering", transient=True)

        def reset(self):
            pass

    class Good:
        name, launches, runs = "oneoff", 0, 0

        def convert(self, src, out, *a):
            Good.runs += 1
            Path(out).write_text("x")
    e.uno, e.oneoff = Bad(), Good()
    src = tmp_path / "a.docx"
    src.write_text("x")
    for _ in range(2):
        e.convert(str(src), "pdf", str(tmp_path / "o"))
    assert Good.runs == 2 and e.uno_off_until > time.time() and e.driver() is e.oneoff and e.restarts == 2


# ------------------------------------------------------------------------------------------------ the cache
def _resave(src: Path, dest: Path, stamp: str):
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dest, "w") as zo:
        for info in zi.infolist():
            data = zi.read(info)
            if info.filename == "docProps/core.xml":
                data = data.replace(b"</cp:coreProperties>", f"<!-- {stamp} --></cp:coreProperties>".encode())
            zo.writestr(info, data)


def test_the_cache_key_is_the_content_without_the_save_time(tmp_path):
    a = _docx(tmp_path / "a.docx", "same")
    _resave(a, tmp_path / "b.docx", "saved later")
    assert (tmp_path / "a.docx").read_bytes() != (tmp_path / "b.docx").read_bytes()
    assert CA.content_hash(a) == CA.content_hash(tmp_path / "b.docx")         # core.xml dates do not count
    assert CA.key(a, "pdf", "v1") == CA.key(tmp_path / "b.docx", "pdf", "v1")  # nor does the file name
    c = _docx(tmp_path / "c.docx", "different")
    assert CA.content_hash(a) != CA.content_hash(c)
    assert CA.key(a, "pdf", "v1") != CA.key(a, "docx", "v1") != CA.key(a, "pdf", "v2")
    assert CA.key(a, "xlsx", "v1", recalc=True) != CA.key(a, "xlsx", "v1")


def test_a_chart_workbook_saved_again_inside_a_deck_does_not_change_the_key(tmp_path):
    """python-pptx writes the save time into each embedded chart workbook's core.xml too: a deck with charts saved
    again with the same content is the same file, and a real change inside the workbook is not."""
    import io
    import zipfile

    def book(when: str, value: str) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("docProps/core.xml", f"<modified>{when}</modified>")
            z.writestr("xl/worksheets/sheet1.xml", f"<v>{value}</v>")
        return buf.getvalue()

    def deck(path, when: str, value: str):
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("docProps/core.xml", f"<modified>{when}</modified>")
            z.writestr("ppt/slides/slide1.xml", "<p/>")
            z.writestr("ppt/embeddings/Microsoft_Excel_Worksheet1.xlsx", book(when, value))
        return path
    a = deck(tmp_path / "a.pptx", "2026-12-06T10:00:00", "42")
    b = deck(tmp_path / "b.pptx", "2026-12-06T10:00:07", "42")
    c = deck(tmp_path / "c.pptx", "2026-12-06T10:00:07", "43")
    assert a.read_bytes() != b.read_bytes()
    assert CA.content_hash(a) == CA.content_hash(b) != CA.content_hash(c)

def test_the_same_deck_rendered_again_is_not_converted_again(lo_any, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_OFFICE_JOB", "job-1")
    a = _docx(tmp_path / "a.docx", "same")
    _resave(a, tmp_path / "copy.docx", "a later save")
    OR.convert(a, "pdf", tmp_path / "o1")
    OR.convert(tmp_path / "copy.docx", "pdf", tmp_path / "o2")
    assert (tmp_path / "o2" / "copy.pdf").read_bytes()[:4] == b"%PDF"
    st = OR.job_stats()
    assert st["conversions"] == 1 and st["cache_hits"] == 1 and st["launches"] <= 1
    qa = tmp_path / "qa.json"
    qa.write_text(json.dumps({"ok": True}))
    OR.write_qa(qa)
    assert json.loads(qa.read_text())["office"]["cache_hits"] == 1 and json.loads(qa.read_text())["ok"]


def test_the_cache_stays_within_its_size(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_CACHE_MB", "16")
    blob = tmp_path / "blob.pdf"
    blob.write_bytes(os.urandom(5 << 20))
    for i in range(6):
        CA.put(f"k{i}", "pdf", blob)
        time.sleep(0.01)
    kept = sorted(p.name for p in CA.folder().iterdir())
    assert len(kept) == 3 and "k5.pdf" in kept and "k0.pdf" not in kept


# ------------------------------------------------------------------------------------------------ the broker
@pytest.fixture
def broker(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_BROKER", "1")
    monkeypatch.setenv("MH_OFFICE_IDLE_S", "60")
    exe = OR.find_soffice()
    if not exe or not LS.real_office(exe):
        pytest.skip("LibreOffice is not installed here")
    _reset()
    yield exe
    B.stop()
    end = time.time() + 20
    while B.read_info() and time.time() < end:
        time.sleep(0.2)
    _reset()


def _child(code: str, env_extra: dict | None = None) -> str:
    env = {**os.environ, "PYTHONPATH": str(APP), **(env_extra or {})}
    r = subprocess.run([sys.executable, "-c", code], cwd=str(APP), env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout.strip()


def test_processes_of_one_session_share_one_libreoffice(broker, tmp_path):
    srcs = [_docx(tmp_path / f"s{i}.docx", f"s{i}") for i in range(3)]
    code = ("import sys; from meshpool_harness import office_runtime as o; "
            "print(o.convert(sys.argv[1] if len(sys.argv) > 1 else {!r}, 'pdf', {!r}))")
    pids = set()
    for s in srcs:                                            # three separate processes, as engine jobs and checks are
        out = _child(code.format(str(s), str(tmp_path / "out")), {"MH_OFFICE_JOB": "shared",
                                                                  "MH_APP_PID": str(os.getpid())})
        assert Path(out).read_bytes()[:4] == b"%PDF"
        pids.add(B.read_info()["pid"])
    assert len(pids) == 1                                    # one broker served all three
    st = OR.job_stats("shared")
    assert st["conversions"] == 3 and st["launches"] == 1    # one LibreOffice start for three processes


def test_the_broker_answers_only_with_its_token(broker, tmp_path):
    OR.convert(_docx(tmp_path / "a.docx", "a"), "pdf", tmp_path / "o")
    info = B.read_info()
    if os.name != "nt":
        assert (B.info_path().stat().st_mode & 0o777) == 0o600
    with pytest.raises((ConnectionError, OSError, ValueError)):
        B._call({**info, "token": "wrong"}, {"op": "stats"}, 5.0)
    assert B._call(info, {"op": "ping"}, 5.0)["ok"]


def test_a_stale_broker_file_is_replaced(broker, tmp_path):
    B.base().mkdir(parents=True, exist_ok=True)
    B.info_path().write_text(json.dumps({"protocol": B.PROTOCOL, "pid": 999999, "port": 9, "token": "x",
                                         "lo_pids": []}))
    assert OR.convert(_docx(tmp_path / "a.docx", "a"), "pdf", tmp_path / "o").exists()
    assert B.read_info()["pid"] != 999999


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_a_stale_broker_file_never_kills_a_process_that_reused_the_number(broker, tmp_path):
    """After a restart the LibreOffice numbers in an old broker.json can belong to anything: a shell, the app. The
    next broker killed the whole process group of each live one; it now kills only a LibreOffice started then."""
    other = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        B.base().mkdir(parents=True, exist_ok=True)
        B.info_path().write_text(json.dumps({"protocol": B.PROTOCOL, "pid": 999999, "port": 9, "token": "x",
                                             "lo_pids": [other.pid]}))
        assert OR.convert(_docx(tmp_path / "a.docx", "a"), "pdf", tmp_path / "o").exists()
        assert other.poll() is None, "a process that only shares the number was killed"
    finally:
        other.kill()
        other.wait()


@pytest.mark.skipif(os.name == "nt" or not shutil.which("bash"), reason="POSIX exec -a")
def test_a_leftover_libreoffice_is_still_ended(tmp_path):
    left = subprocess.Popen(["bash", "-c", "exec -a soffice.bin sleep 60"], start_new_session=True)
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not B.still_ours(left.pid, None):
            time.sleep(0.05)
        started = B._started(left.pid)
        assert B.still_ours(left.pid, started)
        assert not B.still_ours(left.pid, started - 60)       # same number, another start: not the one written down
        B._kill_group(left.pid)
        assert left.wait(timeout=5) is not None
    finally:
        if left.poll() is None:
            left.kill()


def test_the_broker_reports_time_waiting_apart_from_converting(broker, tmp_path):
    srcs = [_docx(tmp_path / f"q{i}.docx", f"q{i}") for i in range(4)]
    reps = []

    def go(s):
        reps.append(B.request({"op": "convert", "exe": broker, "src": str(s), "to": "pdf",
                               "out_dir": str(tmp_path / "q"), "timeout": 120, "job": "q", "apps": [os.getpid()]},
                              300))
    ts = [threading.Thread(target=go, args=(s,)) for s in srcs]
    for t in ts:
        t.start()
    for t in ts:
        t.join(300)
    assert len(reps) == 4 and all(r["ok"] for r in reps)
    assert all("queue_s" in r and "convert_s" in r for r in reps)
    assert max(r["queue_s"] for r in reps) > 0               # one LibreOffice: the others waited their turn
    st = OR.job_stats("q")
    assert st["conversions"] == 4 and st["queue_s"] > 0 and st["convert_s"] > 0


def test_the_broker_and_its_libreoffice_end_when_the_app_goes(broker, tmp_path, monkeypatch):
    monkeypatch.setenv("MH_OFFICE_GRACE_S", "1")
    code = ("from meshpool_harness import office_runtime as o; "
            f"print(o.convert({str(_docx(tmp_path / 'a.docx', 'a'))!r}, 'pdf', {str(tmp_path / 'o')!r}))")
    # the app is a child that exits; this test process does not use the broker itself
    _child(code, {"MH_OFFICE_GRACE_S": "1", "MH_LO_RESIDENT": "1"})
    info = B.read_info()
    assert info
    end = time.time() + 40
    while B.pid_alive(info["pid"]) and time.time() < end:
        time.sleep(0.5)
    assert not B.pid_alive(info["pid"])
    assert all(not B.pid_alive(p) for p in info.get("lo_pids") or [])


def test_without_a_broker_the_process_does_the_work_itself(broker, tmp_path, monkeypatch):
    def nope(*a, **k):
        raise B.Unreachable("no loopback here")
    monkeypatch.setattr(B, "request", nope)
    assert OR.convert(_docx(tmp_path / "a.docx", "a"), "pdf", tmp_path / "o").exists()
    assert broker in OR._LOCAL


# ------------------------------------------------------------------------------------------------ kept-session parts
def test_a_stand_in_script_is_never_started_as_a_session(tmp_path):
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    assert not LS.real_office(str(fake))
    assert LS.session(str(fake)) is None


@pytest.mark.skipif(os.name == "nt", reason="a shell script stands in for LibreOffice")
def test_convert_document_never_borrows_the_users_libreoffice(tmp_path, monkeypatch):
    """Without a profile of its own, `soffice --convert-to` handed the job to a LibreOffice the user had open,
    which then quit. convert_document now goes through the runtime, whose runs always carry its own profile (it used
    to build its own command; this checks the command the runtime runs for it)."""
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_CONVERT_CACHE", "0")
    log = tmp_path / "args.log"
    fake = tmp_path / "bin" / "soffice"
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\nexit 1\n')
    fake.chmod(0o755)
    _reset()
    src = _docx(tmp_path / "a.docx", "a")
    monkeypatch.setattr(OM, "_soffice", lambda: str(fake))
    monkeypatch.setattr(OM, "_resolve", lambda p: Path(p))
    msg, err = OM.convert_document(str(src), "pdf")
    _reset()
    assert err and "LibreOffice could not convert a.docx" in msg
    runs = log.read_text().splitlines()
    assert runs and all("-env:UserInstallation=" in r for r in runs)


def test_convert_document_goes_through_the_one_libreoffice(tmp_path, monkeypatch):
    """convert_document runs no LibreOffice of its own: office_runtime.convert does the work (one LibreOffice and
    one cache for the whole app session), and the file lands where the tool always put it."""
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    src = _docx(tmp_path / "a.docx", "a")
    seen = []

    def convert(s, to, out_dir, **kw):
        seen.append((Path(s).name, to, kw.get("infilter")))
        out = Path(out_dir) / (Path(s).stem + "." + to)
        out.write_bytes(b"%PDF-1.4 made")
        return out
    monkeypatch.setattr(OM, "_soffice", lambda: "/opt/lo/program/soffice")
    monkeypatch.setattr(OR, "convert", convert)
    msg, err = OM.convert_document("a.docx", "pdf")
    assert not err and seen == [("a.docx", "pdf", "")]
    assert (tmp_path / "a.pdf").read_bytes() == b"%PDF-1.4 made" and msg == f"Saved: {tmp_path / 'a.pdf'}"
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    OM.convert_document("scan.pdf", "docx")
    assert seen[-1] == ("scan.pdf", "docx", "writer_pdf_import")
    recalcs = []
    monkeypatch.setattr(OR, "convert", lambda s, to, o, **kw: recalcs.append(kw.get("recalc")) or convert(s, to, o, **kw))
    _xlsx(tmp_path / "m.xlsx")
    OM.convert_document("m.xlsx", "xlsx")                  # a workbook to a workbook: computed values asked for
    OM.convert_document("m.xlsx", "pdf")
    assert recalcs == [True, False]

    def fails(*a, **k):
        raise OR.ConvertFailed("LibreOffice could not convert a.docx: LibreOffice did not finish within 300 s")
    monkeypatch.setattr(OR, "convert", fails)
    msg, err = OM.convert_document("a.docx", "pdf")
    assert err and "took longer than 300 seconds" in msg and "not converted" in msg


def test_convert_document_with_the_real_libreoffice_counts_one_conversion(lo_any, tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setenv("MH_OFFICE_JOB", "job-cd")
    _docx(tmp_path / "a.docx", "hello")
    msg, err = OM.convert_document("a.docx", "pdf")
    assert not err, msg
    assert (tmp_path / "a.pdf").read_bytes()[:4] == b"%PDF"
    st = OR.job_stats("job-cd")
    assert st["conversions"] + st["cache_hits"] == 1


def test_the_worker_maps_each_target_to_libreoffices_own_filter():
    from meshpool_harness import lo_worker as W
    assert W.FILTERS["impress"]["pdf"] == "impress_pdf_Export"
    assert W.FILTERS["calc"]["xlsx"] == "Calc MS Excel 2007 XML"
    assert W.FILTERS["writer"]["docx"] == "MS Word 2007 XML"
    assert all(set(v) <= {"pdf", "docx", "doc", "odt", "rtf", "txt", "html", "png", "jpg", "svg", "epub", "xlsx",
                          "xls", "ods", "csv", "pptx", "ppt", "odp", "odg"} for v in W.FILTERS.values())


def test_the_worker_does_not_import_meshpools_own_modules_as_libreoffices():
    """The worker runs as a script from office_runtime/, where session.py and profile.py live: that folder is taken
    off sys.path first, or `import uno` could load the wrong module."""
    src = (APP / "meshpool_harness" / "office_runtime" / "lo_worker.py").read_text(encoding="utf-8")
    assert src.index("del sys.path[0]") < src.index("import uno")
    assert not (APP / "meshpool_harness" / "office_runtime" / "uno.py").exists()


def test_closing_the_app_stops_the_kept_libreoffice_without_waiting(lo, tmp_path):
    from engines.forge.common import kill_all_soffice
    OR.convert(_docx(tmp_path / "a.docx", "a"), "pdf", tmp_path / "o")
    s = _eng(lo).uno.session
    with s.lock:                                             # a conversion in progress holds the lock
        t0 = time.time()
        LS.kill_all()
        assert time.time() - t0 < 15 and s.office is None
    kill_all_soffice()
    time.sleep(1)
    assert not [p for p in _soffice_children() if p.is_running() and p.status() != "zombie"]


def test_libreoffice_ends_when_the_app_goes_away_without_closing_it(lo, tmp_path):
    """soffice runs in a process group of its own, so a crash or kill of its owner left it running with --accept.
    The worker ends LibreOffice once its stdin (the owner's pipe) closes, as it does when the owner dies."""
    OR.convert(_docx(tmp_path / "a.docx", "a"), "pdf", tmp_path / "o")
    s = _eng(lo).uno.session
    office, worker = s.office, s.worker
    s.office = s.worker = s.profile = None             # the owner is gone: nothing will call _stop
    worker.stdin.close()
    end = time.time() + 30
    while office.poll() is None and time.time() < end:
        time.sleep(0.2)
    assert office.poll() is not None
    worker.wait(timeout=10)


@pytest.mark.parametrize("plat, on", [("darwin", False), ("win32", False), ("linux", True)])
def test_libreoffices_python_never_starts_on_a_mac_or_windows_by_default(monkeypatch, tmp_path, plat, on):
    """Owner, Dec 2026: "LibreOfficePython has failed 15 times in 10 mins". On a Mac, LibreOffice's own Python crashed
    when the kept session started it. Off by default there and on Windows: the engine uses the one-off driver and
    never looks for that Python."""
    from meshpool_harness.office_runtime import session as S
    monkeypatch.delenv("MH_LO_RESIDENT", raising=False)
    monkeypatch.setattr(S.sys, "platform", plat)
    assert S.enabled() is on
    started = []
    monkeypatch.setattr(S, "lo_python", lambda exe: started.append(exe) or None)
    monkeypatch.setattr(S, "real_office", lambda exe: True)
    e = E.Engine("/x/soffice", tmp_path / "w")
    assert e.uno is None and e.driver().name == "oneoff"
    assert (started == []) is (not on)
    monkeypatch.setenv("MH_LO_RESIDENT", "1")
    assert S.enabled() is True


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


def test_without_a_job_name_the_counters_are_this_process_s(monkeypatch):
    """Two jobs on the shared broker with no MH_OFFICE_JOB used to be counted together under ""."""
    monkeypatch.delenv("MH_OFFICE_JOB", raising=False)
    assert OR.current_job() == f"pid-{os.getpid()}"
    monkeypatch.setenv("MH_OFFICE_JOB", "deck-7")
    assert OR.current_job() == "deck-7"


def test_a_home_that_cannot_be_written_uses_a_private_temp_folder(tmp_path, monkeypatch):
    """Inside a command sandbox that allows writing only the project, the in-process engine still has a profile and a
    cache to write."""
    from meshpool_harness.office_runtime import profile
    home = tmp_path / "home"
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.setattr(profile, "_ROOTS", {})
    real = profile._writable
    monkeypatch.setattr(profile, "_writable", lambda d: d != home / "office" and real(d))   # the sandbox's view
    assert profile.root() != home / "office" and profile.root().name.startswith("meshpool-office-")
    assert CA.folder().parent == profile.root()


def test_a_writable_home_keeps_its_office_folder(tmp_path, monkeypatch):
    from meshpool_harness.office_runtime import profile
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(profile, "_ROOTS", {})
    assert profile.root() == tmp_path / "home" / "office" and CA.folder() == tmp_path / "home" / "office" / "cache"


def test_threads_asking_at_once_all_get_the_home_s_office_folder(tmp_path, monkeypatch):
    """A deck's first renders start in parallel. Each thread's write test used the same file name, so one removed the
    other's, and the loser moved the whole process to the temp folder while the broker it started wrote broker.json in
    the home: the app then waited 30 s for a broker it could not see, and the conversion failed."""
    from meshpool_harness.office_runtime import profile
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    want = tmp_path / "home" / "office"
    for _ in range(30):
        monkeypatch.setattr(profile, "_ROOTS", {})
        gate = threading.Barrier(16)
        got = []

        def ask():
            gate.wait()
            got.append(profile.root())
        ts = [threading.Thread(target=ask) for _ in range(16)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(10)
        assert got == [want] * 16


def test_libreoffice_does_not_get_another_python_s_library_folder(tmp_path, monkeypatch):
    """CI runners (actions/setup-python) and packaged apps put their own libpython folder in LD_LIBRARY_PATH; LibreOffice's
    Python would load that libpython instead of its own. Other library folders are kept."""
    from meshpool_harness.office_runtime import proc
    py = tmp_path / "py" / "lib"
    py.mkdir(parents=True)
    (py / "libpython3.12.so.1.0").write_bytes(b"")
    other = tmp_path / "other"
    other.mkdir()
    env = proc.soffice_env({"LD_LIBRARY_PATH": f"{py}{os.pathsep}{other}", "PATH": "/usr/bin"})
    assert env["LD_LIBRARY_PATH"] == str(other)
    assert "LD_LIBRARY_PATH" not in proc.soffice_env({"LD_LIBRARY_PATH": str(py)})


def test_the_uno_worker_python_matches_the_one_pyuno_was_built_for(tmp_path):
    """Ubuntu's /usr/bin/python3 can be 3.13 while pyuno links libpython3.12: uno still imports, with two Python
    versions in one process. The matching python3.12 is asked first."""
    from meshpool_harness.office_runtime import session as S
    (tmp_path / "libpyuno.so").write_bytes(b"\x7fELF....libpython3.12.so.1.0\x00....")
    assert S.pyuno_python_version(tmp_path) == "3.12"
    assert S.pyuno_python_version(tmp_path / "missing") == ""
    exe = OR.find_soffice()
    if exe and S.real_office(exe):
        want = S.pyuno_python_version(Path(exe).resolve().parent)
        got = S.lo_python(exe)
        if want and got and Path(f"/usr/bin/python{want}").exists():
            assert Path(got).name == f"python{want}"
