"""One shared, lazy PDF reader for the whole app: a file is opened once and reused by every read, the cache is bounded,
idle entries are closed by one small thread, nothing is spawned per read, and PDFium stays under its one lock."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("pypdfium2")
pytest.importorskip("reportlab")

from meshpool_harness import docfigures, docread  # noqa: E402
from meshpool_harness import pdfium_lock as PL  # noqa: E402


def _pdf(path: Path, tag: str = "", pages: int = 2) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=A4)
    for i in range(pages):
        c.setFont("Helvetica", 12)
        for k in range(40):
            c.drawString(50, 800 - k * 18, f"{tag} page {i + 1} line {k + 1}: revenue grew and margins held steady")
        c.showPage()
    c.save()
    return path


@pytest.fixture(autouse=True)
def _clean_cache():
    PL.close_all()
    yield
    PL.close_all()


def _delta(before: dict) -> dict:
    return {k: PL.STATS[k] - before[k] for k in before}


def test_one_read_opens_the_file_once_not_four_times(tmp_path):
    f = _pdf(tmp_path / "a.pdf", "alpha")
    before = dict(PL.STATS)
    out = docread.extract(f)
    assert "alpha page 1" in out
    assert _delta(before)["opened"] == 1                  # text, figures, scan check and render share one entry
    assert _delta(before)["reused"] >= 2


def test_a_second_read_and_other_users_reuse_the_open_file(tmp_path):
    f = _pdf(tmp_path / "a.pdf", "beta")
    docread.extract(f)
    before = dict(PL.STATS)
    with PL.document(f) as d1, PL.reader(f) as r1:
        n_pages = len(d1)
    with PL.document(f) as d2, PL.reader(f) as r2:
        assert d2 is d1 and r2 is r1                      # the same objects, not new readers
    assert n_pages == 2
    assert _delta(before)["opened"] == 0


def test_twenty_sequential_reads_stay_bounded_and_spawn_nothing(tmp_path):
    import psutil
    me = psutil.Process()
    kids0 = len(me.children(recursive=True))
    files = [_pdf(tmp_path / f"f{i}.pdf", f"doc{i}") for i in range(20)]
    for i, f in enumerate(files):
        assert f"doc{i} page 1" in docread.extract(f)
        n_max, _ = PL._limits()
        assert PL.open_count() <= n_max                   # never more than the cap in memory
    assert len(me.children(recursive=True)) == kids0      # no process per read
    assert not any(str(tmp_path) in of.path for of in me.open_files())   # no file handle stays open


def test_a_rewritten_file_is_a_new_version_and_the_old_one_is_dropped(tmp_path):
    f = _pdf(tmp_path / "a.pdf", "one")
    assert "one page 1" in docread.extract(f)
    time.sleep(0.01)
    _pdf(f, "two", pages=3)
    st = f.stat()
    import os
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))   # a clearly later mtime on coarse clocks
    assert "two page 1" in docread.extract(f)
    keys = [k for k in PL._CACHE if k[0] == str(f.resolve())]
    assert len(keys) == 1


def test_a_held_document_is_never_closed_by_eviction(tmp_path):
    files = [_pdf(tmp_path / f"f{i}.pdf", f"d{i}") for i in range(4)]
    doc = PL.checkout(files[0])
    try:
        for f in files[1:]:
            with PL.document(f) as d:
                assert len(d) == 2
        with PL.LOCK:
            assert len(doc) == 2                          # still open and usable
    finally:
        PL.checkin(doc)


def test_idle_entries_are_closed_by_one_thread_that_then_ends(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_PDF_IDLE_S", "0.2")
    f = _pdf(tmp_path / "a.pdf", "idle")
    docread.extract(f)
    assert PL.open_count() == 1
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and (PL.open_count() or PL._REAPER):
        time.sleep(0.1)
    assert PL.open_count() == 0
    assert not PL._REAPER                                 # the idle thread ended with the cache
    assert "idle page 1" in docread.extract(f)            # and a later read simply opens it again


def test_close_all_and_release_close_idle_entries(tmp_path):
    a, b = _pdf(tmp_path / "a.pdf", "a"), _pdf(tmp_path / "b.pdf", "b")
    docread.extract(a)
    docread.extract(b)
    PL.release(a)
    assert all(k[0] != str(a.resolve()) for k in PL._CACHE)
    PL.close_all()
    assert PL.open_count() == 0


def test_low_memory_keeps_one_file_and_a_shorter_idle(monkeypatch):
    monkeypatch.setenv("MH_LOW_MEMORY", "2")
    assert PL._limits()[0] == 1
    assert PL._idle_s() < PL.IDLE_S


def test_a_big_file_is_not_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(PL, "MAX_FILE", 100)
    f = _pdf(tmp_path / "a.pdf", "big")
    with PL.document(f) as d:
        assert len(d) == 2
    assert PL.open_count() == 0                           # opened and closed per call, as before


def test_nobody_edits_a_shared_document():
    """The shared document is read-only: a module that checks one out never removes objects or regenerates content."""
    app = Path(__file__).resolve().parents[1]
    bad = []
    for f in list((app / "meshpool_harness").rglob("*.py")) + list((app / "engines").rglob("*.py")):
        s = f.read_text(encoding="utf-8", errors="replace")
        if f.name != "pdfium_lock.py" and ("PL.checkout(" in s or "PL.document(" in s or "_PL.document(" in s) \
                and any(w in s for w in (".remove_obj(", ".gen_content(", ".insert_obj(", ".set_mediabox(")):
            bad.append(str(f.relative_to(app)))
    assert not bad, bad


def test_many_threads_read_one_file_at_once(tmp_path, capfd):
    f = _pdf(tmp_path / "a.pdf", "threads", pages=3)
    errs: list = []

    def work(i):
        try:
            for _ in range(5):
                if i % 2:
                    assert "threads page 1" in docread.extract(f, pages="1-2")
                else:
                    assert len(PL.render_pages(f, [0, 1], width=300)) == 2
                with PL.reader(f) as r:
                    assert len(r.pages) == 3
        except BaseException as e:  # noqa: BLE001
            errs.append(e)

    ts = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert not errs, errs
    err = capfd.readouterr().err
    assert "AssertionError" not in err and "_close_template" not in err


def test_forms_shared_between_pages_do_not_hold_a_read_up(tmp_path):
    """A form reachable many times (a logo on every page, forms nested in forms) was re-read each time: 9 million regex scans
    for a 22-page report, 80 seconds. The shapes of a page are read by PDFium now, and no more than a chart needs of them."""
    import time
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject
    w = PdfWriter()

    def form(ops: bytes, uses: dict | None = None):
        f = DecodedStreamObject()
        f.set_data(ops)
        f.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
                  NameObject("/BBox"): ArrayObject([NumberObject(v) for v in (0, 0, 600, 800)]),
                  NameObject("/Resources"): DictionaryObject({NameObject("/XObject"): DictionaryObject(uses or {})})})
        return w._add_object(f)
    names = [NameObject(f"/F{i}") for i in range(60)]
    call = b" ".join(n.encode() + b" Do" for n in names)
    leaf = form(b"0 0 10 10 re f")
    mid = form(call, dict.fromkeys(names, leaf))
    for _ in range(22):
        page = w.add_blank_page(600, 800)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject(dict.fromkeys(names, mid))})
        ops = DecodedStreamObject()
        ops.set_data(call)
        page[NameObject("/Contents")] = w._add_object(ops)
    w.write(str(tmp_path / "logo.pdf"))
    t = time.monotonic()
    assert docfigures.figures(tmp_path / "logo.pdf") == [] and time.monotonic() - t < 10, time.monotonic() - t
