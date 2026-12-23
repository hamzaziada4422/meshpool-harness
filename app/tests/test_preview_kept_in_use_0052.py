"""The preview cache (0.0.52, the one-hour soak): a PDF that stays open while other files change was the first to be thrown
out of the cache, because folders went by when they were made, and a page being drawn at that moment failed."""
from __future__ import annotations

import os
import shutil
import time

import pytest

from meshpool_harness.ui import previews as PV

pytest.importorskip("pypdfium2")


@pytest.fixture
def pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from reportlab.pdfgen import canvas
    from meshpool_harness.ui import files_api as FA
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setattr(FA, "safe", lambda r, rel: (root, root / rel))
    c = canvas.Canvas(str(root / "a.pdf"))
    for i in range(2):
        c.drawString(72, 700, f"page {i}")
        c.showPage()
    c.save()
    return root


def test_a_page_is_shown_when_its_cache_folder_is_cleared_while_it_is_drawn(pdf, monkeypatch):
    draw = PV._render

    def cleared(path, page, width):
        data = draw(path, page, width)
        shutil.rmtree(PV._dir() / PV._key(pdf / "a.pdf"), ignore_errors=True)
        return data
    monkeypatch.setattr(PV, "_render", cleared)
    assert PV.page_png(str(pdf), "a.pdf", 0, 400).startswith(b"\x89PNG")


def test_the_cache_keeps_what_is_being_looked_at(pdf, monkeypatch):
    monkeypatch.setattr(PV, "KEEP_DIRS", 3)
    PV.page_png(str(pdf), "a.pdf", 0, 400)
    mine = PV._dir() / PV._key(pdf / "a.pdf")
    long_ago = time.time() - 3600
    os.utime(mine, (long_ago, long_ago))
    for i in range(5):                                       # other files, previewed after it
        d = PV._dir() / f"other{i}"
        d.mkdir()
        os.utime(d, (long_ago + 60 + i, long_ago + 60 + i))
    PV.page_png(str(pdf), "a.pdf", 0, 400)                   # looked at again
    PV._prune()
    left = {d.name for d in PV._dir().iterdir()}
    assert mine.name in left and len(left) == 3
