"""0.0.37: no firm name or logo the user did not ask for, on any deck or Word file (a deterministic last pass)."""
import io

import pytest
from pptx import Presentation
from pptx.util import Inches

from engines.forge import brand_guard as G

def _png() -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (8, 8), "navy").save(b, "PNG")
    return b.getvalue()


PNG = _png()


@pytest.fixture(autouse=True)
def _no_profile(monkeypatch):
    from engines.forge import brand as B
    monkeypatch.setattr(B, "active", lambda: {})
    from engines.forge import units
    monkeypatch.setattr(units, "user_words", lambda: "")


def _deck(path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    tb.name = "Date"
    tb.text_frame.text = "December 2026  |  CI Capital"
    body = s.shapes.add_textbox(Inches(1), Inches(3), Inches(6), Inches(1))
    body.name = "Body"
    body.text_frame.text = "Prepared by CI Capital. Revenue grew 32%."
    pic = s.shapes.add_picture(io.BytesIO(PNG), Inches(9), Inches(0.2), Inches(0.5))
    pic.name = "ov_ChromeLogo_client"
    s.notes_slide.notes_text_frame.text = "This deck was prepared for CI Capital clients."
    prs.save(path)


def _texts(path):
    s = Presentation(path).slides[0]
    return {sh.name: sh.text_frame.text for sh in s.shapes if sh.has_text_frame}, \
        [sh.name for sh in s.shapes if sh.shape_type == 13], s.notes_slide.notes_text_frame.text


def test_firm_and_logo_nobody_asked_for_are_removed(tmp_path):
    p = str(tmp_path / "deck.pptx")
    _deck(p)
    did = G.scrub(p, "Build a sell-side deck for Edita Food Industries from my DCF")
    assert did
    texts, pics, notes = _texts(p)
    assert texts["Date"] == "December 2026"
    assert "CI Capital" not in texts["Body"] and "Revenue grew 32%" in texts["Body"]
    assert pics == [] and "CI Capital" not in notes


def test_a_firm_the_user_named_and_a_logo_they_asked_for_stay(tmp_path):
    p = str(tmp_path / "deck.pptx")
    _deck(p)
    assert G.scrub(p, "A deck for CI Capital's clients, with their logo on the cover") == []
    texts, pics, _ = _texts(p)
    assert "CI Capital" in texts["Date"] and pics == ["ov_ChromeLogo_client"]


def test_the_build_client_is_removed_even_when_not_a_known_firm(tmp_path):
    p = str(tmp_path / "deck.pptx")
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    tb.name = "Firm"
    tb.text_frame.text = "Acme Advisory Partners"
    prs.save(p)
    G.scrub(p, "a deck on Edita", ["Acme Advisory Partners"])
    assert Presentation(p).slides[0].shapes[0].text_frame.text == ""


def test_a_firm_cited_as_research_in_the_body_stays(tmp_path):
    p = str(tmp_path / "deck.pptx")
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    tb.name = "Body"
    tb.text_frame.text = "Beltone's target is EGP 30, above the market price"
    prs.save(p)
    assert G.scrub(p, "research broker targets for Edita") == []


def test_word_header_firm_and_logo_removed(tmp_path):
    import docx
    p = str(tmp_path / "memo.docx")
    d = docx.Document()
    hp = d.sections[0].header.paragraphs[0]
    hp.text = "Edita initiation | CI Capital"
    hp.add_run().add_picture(io.BytesIO(PNG), width=Inches(0.5))
    d.add_paragraph("Body text.")
    d.save(p)
    assert G.scrub(p, "write an initiation memo on Edita")
    h = docx.Document(p).sections[0].header.paragraphs[0]
    assert h.text == "Edita initiation" and not h._p.xpath(".//w:drawing")


def test_unreadable_or_other_files_are_left_alone(tmp_path):
    bad = tmp_path / "x.pptx"
    bad.write_bytes(b"not a deck")
    assert G.scrub(str(bad), "x") == [] and bad.read_bytes() == b"not a deck"
    assert G.scrub(str(tmp_path / "model.xlsx"), "x") == []
