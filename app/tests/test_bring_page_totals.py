"""An Arabic deck whose pages print "2 / 5" says "of 6" on every page when a slide was added, the new one too; where that can't be done, the
answer names the slides. The total stood in a box of its own (LibreOffice), or before the page number in one box (a browser), and most pages stayed at 5."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from pptx import Presentation

from meshpool_harness import deck_add as DA
from meshpool_harness import pdfium_lock as PL
from meshpool_harness.agent import office_mcp_server as O

needs_office = pytest.mark.skipif(not O._soffice(), reason="needs LibreOffice")
HERE = Path(__file__).parent / "fixtures"
A = {"title": "الأسعار ثابتة هذا العام", "body": ["السعر لم يتغير"]}
B = {"title": "الخطوة التالية", "body": ["توقيع العقد"]}
ONLY = "On the other slides only the page numbers changed."


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "", raising=False)
    monkeypatch.setattr(O, "_READY", {})
    return tmp_path


def _add(name, *new):
    O._PUT_IN.clear()
    said, failed = O.add_slides(name, "a slide", new=list(new))
    assert not failed, said
    return said


def _counts(p) -> list:
    """The figures at the foot of each slide or page."""
    if p.suffix == ".pptx":
        prs = Presentation(str(p))
        H = prs.slide_height / DA.K
        return [sorted(DA._INT.findall(" ".join(t.text for t in DA._things(s) if t.box[1] > 0.85 * H))) for s in prs.slides]
    with PL.document(p) as doc:
        return [sorted(DA._INT.findall(doc[i].get_textpage().get_text_bounded(0, 0, doc[i].get_width(), 0.12 * doc[i].get_height()))) for i in range(len(doc))]


def _want(n) -> list:
    return [[]] + [sorted([str(i), str(n)]) for i in range(2, n + 1)]


@needs_office
@pytest.mark.parametrize("name", ["arabic_totals_office", "arabic_totals_chrome"])
@pytest.mark.parametrize("after", [2, 5])
def test_the_total_goes_up_on_every_page_of_an_arabic_deck(proj, name, after):
    shutil.copy(HERE / f"{name}.pdf", proj / "deck.pdf")
    deck, pdf = proj / "deck.pptx", proj / "deck (updated).pdf"
    said = _add("deck.pdf", {**A, "after": after})
    assert _counts(deck) == _counts(pdf) == _want(6), said
    assert ONLY in said and "is not right" not in said and "not all as they were" not in said, said
    said = _add("deck.pptx", {**B, "after": 6})
    assert _counts(deck) == _counts(pdf) == _want(7) and ONLY in said, said
    said = _add("deck.pptx", {"slide": after + 1, **A, "body": ["السعر كما هو"]})
    assert _counts(deck) == _want(7) and "Rebuilt" in said, "the total is nothing that somebody else put there"
    assert not O.edit_office_file("deck.pptx", [{"op": "delete_slide", "slide": 7}])[1]
    assert _counts(deck) == _want(6)


@needs_office
def test_slides_whose_total_stays_wrong_are_named(proj, monkeypatch):
    """Whatever the reason: here the total isn't found in the deck."""
    monkeypatch.setattr(DA, "_total", lambda *a: None)
    shutil.copy(HERE / "arabic_totals_office.pdf", proj / "deck.pdf")
    said = _add("deck.pdf", {**A, "after": 2})
    assert "is not right on these slides, so correct it there: 2-5." in said and ONLY not in said and "as they were." not in said, said


@needs_office
@pytest.mark.parametrize("foot", ["{i} of {n}", "{i} / {n}", "{i}", "{i} | Plan 2026", "Slide {i} from {n}", "{i} | 5 March 2026", "{i} | May 5, 2026", "{i} | 5.3.2026"])
def test_an_english_deck_stays_right(proj, foot):
    """The 5 March of a deck with 5 slides was the 6 March on every page, and "only the page numbers changed"."""
    said = _with_foot(proj, foot)
    assert ONLY in said and "is not right" not in said, said
    assert _counts(proj / "deck.pptx") == _counts(proj / "deck (updated).pdf") == [sorted(DA._INT.findall(foot.format(i=i, n=6))) for i in range(1, 7)]


@needs_office
def test_a_number_behind_a_word_that_is_not_of_is_left_alone(proj):
    """"2 Part 5" was "2 Part 6" on every page of a deck with 5 slides. It could be a total in a language nobody here knows, so the slides are named."""
    said = _with_foot(proj, "{i} Part 5")
    assert _counts(proj / "deck.pptx") == _counts(proj / "deck (updated).pdf") == [sorted([str(i), "5"]) for i in range(1, 7)], said
    assert "is not right on these slides" in said and ONLY not in said, said


def _with_foot(proj, foot) -> str:
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(proj / "deck.pdf"), pagesize=(960, 540))
    for i in range(1, 6):
        c.setFont("Helvetica-Bold", 28)
        c.drawString(50, 470, f"Page {'abcde'[i - 1]} says one more thing")
        c.setFont("Helvetica", 18)
        c.drawString(50, 390, f"Power fell in part {'abcde'[i - 1]}")
        c.setFont("Helvetica", 10)
        c.drawString(700, 20, foot.format(i=i, n=5))
        c.showPage()
    c.save()
    return _add("deck.pdf", {"title": "FX is stable", "body": ["It moved little"], "after": 2})
