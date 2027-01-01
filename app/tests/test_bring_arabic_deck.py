"""An Arabic deck printed from a browser becomes a .pptx with the figures it had (review round 3). LibreOffice takes the digits of an Arabic
line from the right: 24% was 42% on the slide, 2026 was 6202 and 30 September was 03. The two decks are printed by Chromium when
the tests run (bring_files.printed)."""
from __future__ import annotations

import re

import pytest
from pptx import Presentation

from meshpool_harness import docread as D
from meshpool_harness import pdf_deck as PD
from meshpool_harness.agent import office_mcp_server as O
from tests import bring_files as BF

needs_office = pytest.mark.skipif(not O._soffice(), reason="needs LibreOffice")
FIGURES = {1: ["24", "2026", "30", "2026", "1,350", "1,085", "18.5", "16.2", "2025"], 2: ["73", "30", "45", "12/03/2026", "2025", "2026"], 3: ["6", "19", "250", "14"]}
TURNED = ["42%", "6202", "03 ", "053,1", "580,1", "5.81", "2.61", "5202", "37%", "03-54", "21/30", "91%", "052", "41%"]


def _slides(p) -> list:
    return [[s.text_frame.text for s in x.shapes if s.has_text_frame] for x in Presentation(p).slides]


@needs_office
@pytest.mark.parametrize("name", ["arabic figures", "arabic figures, serif"])
def test_no_figure_of_an_arabic_deck_is_turned_round(tmp_path, name):
    out = tmp_path / "new.pptx"
    made = PD.make(BF.printed(tmp_path / "deck.pdf", name), out)
    words = _slides(out)
    for k, want in FIGURES.items():
        said = " ".join(words[k - 1])
        assert not any(t in said for t in TURNED), said
        if k not in made.pictures:
            found = re.findall(r"\d(?:[\d.,/]*\d)?", said)
            assert sorted(found) == sorted([*want, str(k)]), said
    assert len(made.pictures) < 3 and (not made.pictures or made.said), "a page that could not be put right is a picture, and that is said"
    read = D.extract(str(out))
    assert not any(t in read for t in TURNED), read


@needs_office
@pytest.mark.parametrize("name", ["arabic figures", "arabic figures, serif"])
def test_the_words_of_an_arabic_deck_can_be_searched_and_edited(tmp_path, monkeypatch, name):
    """They were stored in the shapes they are drawn with, so replace_text said "text not found" for a word on the slide; a word came in three
    boxes, and one with a letter missing."""
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    made = PD.make(BF.printed(tmp_path / "deck.pdf", name), tmp_path / "new.pptx")
    slides = _slides(tmp_path / "new.pptx")
    assert not re.search("[\ufb50-\ufdfb\ufe70-\ufefc]", str(slides)), slides
    for k, line in ((1, "نما الطلب بنسبة 24% في 2026"), (1, "مليون جنيه، يناير إلى 30 سبتمبر 2026"), (2, "سُحب 73% من خطوط البنوك"), (3, "الشحن فاق المبيعات")):
        assert k in made.pictures or line in slides[k - 1], (line, slides[k - 1])
    assert set(made.pictures) <= {2} and ("picture" in made.said) is bool(made.pictures), made.said
    said, failed = O.edit_office_file("new.pptx", [{"op": "replace_text", "find": "المبيعات", "replace": "الإيرادات"}])
    assert not failed and "الشحن فاق الإيرادات" in _slides(tmp_path / "new.pptx")[2], said


def test_a_line_is_read_as_the_page_has_it():
    lines = ["نما EBITDA خلال العام", "رمز A12B في السجل", "مدة 30-45 يوم", "12 ثم 21"]
    assert "".join(PD._as_read(["نما ", "ADTIBE", " خلال العام"], lines)) == lines[0]
    assert "".join(PD._as_read(["رمز ", "B12A", " في السجل"], lines)) == lines[1]
    assert "".join(PD._as_read(["مدة ", "45", "-", "30", " يوم"], lines)) == lines[2]
    assert PD._as_read(["خلال ", "العام"], lines) == ["خلال ", "العام"], "a part of a line, in a box of its own"
    assert PD._as_read(["كلمة أخرى"], lines) is None and PD._as_read(["2", "1"], lines) is None, "nothing, and two that could be meant"


@needs_office
def test_a_figure_that_stays_turned_makes_the_page_a_picture(tmp_path, monkeypatch):
    """The digits are the same ones, so a count of them saw nothing."""
    monkeypatch.setattr(PD, "_right_words", lambda *a: (False, False))
    made = PD.make(BF.printed(tmp_path / "deck.pdf", "arabic figures"), tmp_path / "new.pptx")
    assert made.pictures == [1, 2, 3] and made.faults[1] == made.faults[2] == "other"


@needs_office
def test_an_english_deck_is_not_touched(tmp_path, monkeypatch):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "en.pdf"), pagesize=(960, 540))
    for i in (1, 2):
        c.setFont("Helvetica", 24)
        c.drawString(50, 470, f"Demand grew by 24% in 202{i}, 12 against 21")
        c.drawString(50, 400, "Pay within 30-45 days, 12/03/2026, 1,350 and 1,530")
        c.showPage()
    c.save()
    was = []
    real = PD._right_words
    monkeypatch.setattr(PD, "_right_words", lambda *a: was.append(real(*a)) or was[-1])
    made = PD.make(tmp_path / "en.pdf", tmp_path / "new.pptx")
    assert was == [(False, False)] * 2 and not made.pictures
    assert "12 against 21" in " ".join(_slides(tmp_path / "new.pptx")[0])


@pytest.mark.parametrize("old, new, fault", [
    ("24", "42", True), ("2026", "6202", True), ("1,350", "053,1", True), ("30-45", "45-30", True), ("12/03/2026", "2026/03/12", True),
    ("24", "24", False), ("11", "11", False), ("24", "", False), ("24", "25", False)])
def test_a_figure_is_compared_as_a_whole_and_in_its_order(old, new, fault):
    a = [PD.Line((100, 100, 160, 120), old)]
    assert PD._turned(a, [PD.Line((104, 101, 168, 121), new)] if new else []) is fault
    assert not PD._turned(a, [PD.Line((400, 100, 460, 120), old[::-1])]), "another figure in another place"
    assert not PD._turned(a, [PD.Line((100, 100, 160, 120), old), PD.Line((100, 118, 160, 138), old[::-1])]), "the right one is there"


def test_the_figures_of_a_page_are_read_in_the_order_they_stand(tmp_path):
    from reportlab.pdfgen import canvas

    from meshpool_harness import pdfium_lock as PL
    c = canvas.Canvas(str(tmp_path / "f.pdf"), pagesize=(960, 540))
    c.setFont("Helvetica", 20)
    c.drawString(50, 470, "Rent 1,350 and 12.5% on 12/03/2026, in 30-45 days. 7 staff")
    c.drawString(50, 440, "120   45")
    c.drawString(80, 300, "6")
    c.drawString(68.8, 300, "2")                      # drawn from the right
    c.save()
    with PL.document(tmp_path / "f.pdf") as doc:
        page = doc[0]
        tp = page.get_textpage()
        try:
            _, digits = PD._signs(tp, PD.Fit((0, 0, 960, 540), 0, 1, 0, 0), (960, 540))
        finally:
            tp.close()
    assert sorted(t for _, t in PD._figures(digits)) == sorted(["1,350", "12.5", "12/03/2026", "30-45", "120", "45", "26"])

