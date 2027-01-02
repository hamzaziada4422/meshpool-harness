"""Slides in PDF become an editable deck: convert_document takes a PDF to .pptx through LibreOffice's own import, looks at
the old and the new pages, and says what changed. A page that came out badly keeps its picture and is named."""
from __future__ import annotations

import hashlib
import re

import pytest

from tests import bring_files as BF
from meshpool_harness.agent import office_mcp_server as O

LO = pytest.mark.skipif(not O._soffice(), reason="needs LibreOffice")


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    d = tmp_path / "Deal room"
    d.mkdir()
    monkeypatch.setattr(O._CALL, "project", str(d), raising=False)
    return d


def _text(slide) -> str:
    return " ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame)


@LO
def test_a_pdf_deck_becomes_an_editable_deck(proj):
    from pptx import Presentation
    BF.deck(proj / "deck.pdf")
    was = hashlib.sha256((proj / "deck.pdf").read_bytes()).hexdigest()
    said, failed = O.convert_document("deck.pdf", "pptx")
    assert not failed, said
    prs = Presentation(str(proj / "deck.pptx"))
    assert len(prs.slides) == 6 and abs(prs.slide_width / prs.slide_height - BF.W / BF.H) < 0.01
    for slide, (title, _) in zip(prs.slides, BF.SLIDES):
        assert title in _text(slide)
    assert re.search(r"shapes", said) and re.search(r"title", said) and "picture" not in said, said       # what became of charts and titles
    assert hashlib.sha256((proj / "deck.pdf").read_bytes()).hexdigest() == was


@LO
def test_a_page_that_came_out_badly_is_its_picture_and_is_named(proj, monkeypatch):
    """The import is broken on purpose: page 2 comes back empty."""
    from pptx import Presentation
    from meshpool_harness import pdf_deck
    BF.deck(proj / "deck.pdf", 3)
    real = pdf_deck._import

    def bad(pdf, out, *how):
        got = real(pdf, out, *how)
        prs = Presentation(str(got))
        for sh in list(prs.slides[1].shapes):
            sh._element.getparent().remove(sh._element)
        prs.save(str(got))
        return got
    monkeypatch.setattr(pdf_deck, "_import", bad)
    said = pdf_deck.to_deck(proj / "deck.pdf", proj / "out.pptx")
    prs = Presentation(str(proj / "out.pptx"))
    assert [sum(s.shape_type == 13 for s in sl.shapes) for sl in prs.slides] == [0, 1, 0]          # 13: a picture
    assert re.search(r"\b2\b", str(said)) and "picture" in str(said), said


def test_a_locked_or_damaged_pdf_says_why_and_leaves_nothing(proj):
    BF.make(proj, "locked")
    (proj / "half.pdf").write_bytes((b := BF._contract_bytes())[:len(b) // 2])
    for n in ("locked.pdf", "half.pdf"):
        said, failed = O.convert_document(n, "pptx")
        assert failed and n in said and not re.search(r"Error:|Exception|/tmp/", said) and re.search(r"(?i)password|damaged|again", said), said
    assert not list(proj.glob("*.pptx"))


def test_without_libreoffice_it_is_said_in_a_sentence(proj, monkeypatch):
    BF.deck(proj / "deck.pdf", 1)
    monkeypatch.setattr(O, "_soffice", lambda: "")
    said, failed = O.convert_document("deck.pdf", "pptx")
    assert failed and "LibreOffice" in said and not list(proj.glob("*.pptx"))


@LO
def test_pdf_to_word_and_to_a_picture_work_as_before(proj):
    BF.contract(proj / "c.pdf", 2, text=BF.MEMO)
    for to in ("docx", "png"):
        said, failed = O.convert_document("c.pdf", to)
        assert not failed and list(proj.glob(f"*.{to}")), said
