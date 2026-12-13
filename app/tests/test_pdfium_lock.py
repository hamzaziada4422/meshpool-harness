"""PDFium is used by one thread at a time across the whole app (one shared lock), and children are closed before
their document, so rendering from many threads at once neither crashes nor prints pypdfium2 finalizer errors."""
from __future__ import annotations

import gc
import threading
from pathlib import Path

import pytest

pytest.importorskip("pypdfium2")

from meshpool_harness import pdfium_lock as PL  # noqa: E402


def _pdf(path: Path, pages: int = 3) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=A4)
    for i in range(pages):
        c.setFont("Helvetica", 14)
        for k in range(30):
            c.drawString(60, 780 - k * 22, f"Page {i + 1} line {k + 1}: some words to draw and read")
        c.rect(100, 100, 300, 150, fill=1)
        c.showPage()
    c.save()
    return path


def test_every_module_shares_the_one_lock():
    from meshpool_harness import pdfpages as PP
    from meshpool_harness.ui import previews as PV
    assert PP._PDFIUM is PL.LOCK
    assert PV._PDFIUM is PL.LOCK


def test_no_module_opens_a_pdf_outside_the_lock_helper():
    """Every PdfDocument( call in the app sits in a module that imports the shared lock."""
    app = Path(__file__).resolve().parents[1]
    bad = []
    for f in list((app / "meshpool_harness").rglob("*.py")) + list((app / "engines").rglob("*.py")):
        s = f.read_text(encoding="utf-8", errors="replace")
        if f.name != "pdfium_lock.py" and ("PdfDocument(" in s or ".render(scale=" in s) and "pdfium_lock" not in s:
            bad.append(str(f.relative_to(app)))
    assert not bad, bad


def test_render_pages_from_many_threads_at_once(tmp_path, capfd):
    from meshpool_harness import docfigures, pdfpages as PP, view
    from meshpool_harness.ui import previews as PV
    pdfs = [_pdf(tmp_path / f"d{i}.pdf") for i in range(3)]
    errors: list = []
    start = threading.Barrier(12)

    def work(k: int):
        try:
            start.wait(10)
            for r in range(4):
                pdf = pdfs[(k + r) % len(pdfs)]
                kind = (k + r) % 6
                if kind == 0:
                    imgs = PL.render_pages(pdf, width=300)
                    assert len(imgs) == 3 and imgs[0].width == 300
                elif kind == 1:
                    assert PP.render(pdf, 1, dpi=72).mode == "L"
                elif kind == 2:
                    assert [p.index for p in PP.classify(pdf)] == [0, 1, 2]
                elif kind == 3:
                    assert PV._render(pdf, 0, 200)[:4] == b"\x89PNG"
                elif kind == 4:
                    out = tmp_path / f"v{k}-{r}"
                    out.mkdir()
                    shots, _ = view._pdf_pages(pdf, None, out, "s", width=200)
                    assert len(shots) == 3
                else:
                    assert set(docfigures._render_pdf(pdf, [1, 2], width=200)) == {1, 2}
                gc.collect()                       # finalizers run now, on this thread, while others render
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))

    ts = [threading.Thread(target=work, args=(k,)) for k in range(12)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(120)
    assert not any(t.is_alive() for t in ts)
    assert errors == []
    gc.collect()
    err = capfd.readouterr().err
    assert "AssertionError" not in err and "_close_template" not in err, err


def test_ocr_page_images_does_not_hold_the_lock_between_pages(tmp_path):
    from meshpool_harness import ocr
    pdf = _pdf(tmp_path / "o.pdf")
    gen = ocr.pdf_page_images(pdf, [0, 1], dpi=50)
    i, img = next(gen)
    got = []
    t = threading.Thread(target=lambda: got.append(PL.page_count(pdf)))
    t.start()
    t.join(5)                                      # another thread can use PDFium while the reader holds a page
    assert got == [3]
    assert [n for n, _ in gen] == [1]


def test_render_qa_frees_the_text_it_removes_before_the_document_closes(tmp_path, monkeypatch):
    """render_qa removes the text objects to draw the bare page; a removed object left to the garbage collector was
    finalized after its document closed: "pypdfium2 ... _close_template ... AssertionError" in every forge run."""
    import sys
    from engines.forge import render_qa
    seen = []
    monkeypatch.setattr(sys, "unraisablehook", lambda u: seen.append(repr(u.exc_value)))
    render_qa.analyse(str(_pdf(tmp_path / "q.pdf", pages=2)))
    gc.collect()
    assert seen == []


def test_title_pass_opens_the_pdf_once_and_reads_one_page_at_a_time_without_a_model(tmp_path, monkeypatch):
    import pypdfium2
    from meshpool_harness import pdfpages as PP, scanread as SR
    pdf = _pdf(tmp_path / "s.pdf", pages=4)
    opens, pools = [], []
    real_doc, real_pool = pypdfium2.PdfDocument, SR.ThreadPoolExecutor

    class Counting(real_doc):
        def __init__(self, *a, **k):
            opens.append(1)
            super().__init__(*a, **k)

    def pool(max_workers=None, **k):
        pools.append(max_workers)
        return real_pool(max_workers=max_workers, **k)
    monkeypatch.setattr(pypdfium2, "PdfDocument", Counting)
    monkeypatch.setattr(SR, "ThreadPoolExecutor", pool)
    monkeypatch.setattr(SR, "say", lambda *a, **k: None)
    infos = PP.classify(pdf)
    opens.clear()
    got = SR.find_statement_pages(str(pdf), infos, {"vision": False})
    assert sorted(got) == [0, 1, 2, 3]
    assert len(opens) <= 1                          # at most one open for the whole call (none: classify kept it)
    assert pools == [1]                             # the local reader is CPU-bound: one page at a time
    pools.clear()
    monkeypatch.setattr(SR.VR, "ask_json", lambda *a, **k: {"kind": "notes", "title": ""})
    monkeypatch.delenv("MH_SCAN_WORKERS", raising=False)
    SR.find_statement_pages(str(pdf), infos, {"vision": True})
    assert pools == [6]                             # with the model, pages are read side by side (MH_SCAN_WORKERS)
    pools.clear()
    monkeypatch.setenv("MH_SCAN_WORKERS", "2")
    SR.find_statement_pages(str(pdf), infos, {"vision": True})
    assert pools == [2]
