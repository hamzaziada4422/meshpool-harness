"""make_pdf reads and registers a Unicode font once per script per run (it re-read Arial Unicode, 23 MB, on every
PDF), and falls back to the fonts the app ships (Noto Sans Arabic, Selawik) before Helvetica's black boxes."""
from __future__ import annotations

import pathlib

import pytest

pytest.importorskip("reportlab")

from meshpool_harness.agent import office_mcp_server as O  # noqa: E402

CYRILLIC = "Привет"
ARABIC = "مرحبا بالعالم"


def test_a_font_is_registered_once_per_script(monkeypatch):
    from reportlab.pdfbase import pdfmetrics
    calls = []
    real = pdfmetrics.registerFont
    monkeypatch.setattr(pdfmetrics, "registerFont", lambda f: (calls.append(f.fontName), real(f))[1])
    monkeypatch.setattr(O, "_PDF_FONTS", {})
    first = O._pdf_font(CYRILLIC)
    n = len(calls)
    for _ in range(5):
        assert O._pdf_font(CYRILLIC + " " + CYRILLIC) == first
    assert len(calls) == n                              # nothing read again
    assert O._pdf_font("Hello") == ("Helvetica", "Helvetica-Bold")


def test_the_fonts_the_app_ships_are_the_last_resort(monkeypatch):
    real = pathlib.Path.is_file
    monkeypatch.setattr(pathlib.Path, "is_file", lambda p: "forge/fonts" in p.as_posix() and real(p))
    monkeypatch.setattr(O, "_PDF_FONTS", {})
    from reportlab.pdfbase import pdfmetrics
    for n in ("MPText", "MPText-Bold", "MPText-arabic", "MPText-arabic-Bold"):   # reportlab never replaces a name
        monkeypatch.delitem(pdfmetrics._fonts, n, raising=False)
    reg, _ = O._pdf_font(ARABIC)
    assert reg != "Helvetica" and "NotoSansArabic" in pdfmetrics.getFont(reg).face.filename
    reg, _ = O._pdf_font("Ĉu vi parolas? Ŝi ĝojas")
    assert reg != "Helvetica" and "Selawik" in pdfmetrics.getFont(reg).face.filename
