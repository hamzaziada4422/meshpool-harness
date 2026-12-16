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


def _users_own(path, firm="CI Capital"):
    """A deck the user made themselves: their firm in the footer, their logo, no meshpool shape names."""
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(6), Inches(4), Inches(1))
    tb.name = "Footer"
    tb.text_frame.text = f"Confidential  |  {firm}"
    pic = s.shapes.add_picture(io.BytesIO(PNG), Inches(9), Inches(0.2), Inches(0.5))
    pic.name = "Company logo"
    prs.save(path)


def test_the_users_own_deck_keeps_its_firm_and_logo_when_a_deck_is_made_from_it(tmp_path):
    src, out = str(tmp_path / "mine.pptx"), str(tmp_path / "out.pptx")
    _users_own(src)
    _deck(out)
    G.scrub(out, "fix the chart on slide 3", keep=G.marks([src]))
    texts, pics, _ = _texts(out)
    assert "CI Capital" in texts["Date"] and pics == ["ov_ChromeLogo_client"]


def test_a_deck_meshpool_made_is_not_the_users_material(tmp_path):
    src, out = str(tmp_path / "ours.pptx"), str(tmp_path / "out.pptx")
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    for n in ("ov_a", "ov_b", "ov_c"):
        s.shapes.add_textbox(Inches(1), Inches(1), Inches(1), Inches(1)).name = n
    s.shapes[0].text_frame.text = "December 2026 | CI Capital"
    s.shapes.add_picture(io.BytesIO(PNG), Inches(9), Inches(0.2), Inches(0.5)).name = "ov_ChromeLogo_client"
    prs.save(src)
    assert G.made_by_us(src) and not G.made_by_us(str(tmp_path / "none.pptx"))
    _deck(out)
    G.scrub(out, "revise slide 2", keep=G.marks([src]))
    texts, pics, _ = _texts(out)
    assert texts["Date"] == "December 2026" and pics == []


def test_a_logo_the_user_did_not_bring_goes_even_beside_one_they_did(tmp_path):
    from PIL import Image
    src, out = str(tmp_path / "mine.pptx"), str(tmp_path / "out.pptx")
    _users_own(src)
    _deck(out)
    other = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(other, "PNG")
    prs = Presentation(out)
    prs.slides[0].shapes.add_picture(io.BytesIO(other.getvalue()), Inches(8), Inches(0.2), Inches(0.5)).name = "logo_firm"
    prs.save(out)
    G.scrub(out, "make the deck", keep=G.marks([src]))
    _, pics, _ = _texts(out)
    assert pics == ["ov_ChromeLogo_client"]


def test_a_consulting_style_ask_never_names_the_firm(tmp_path):
    """0.0.37 (owner): "McKinsey style" asks for the look. The firm's name stays off the deck, and a style reference
    the writer put on a page is taken out."""
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import brand_guard as BG
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Revenue grew 30%"
    b = s.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(1))
    b.text_frame.text, b.name = "A McKinsey-style view of the market", "Body1"
    f = s.shapes.add_textbox(Inches(1), Inches(6.8), Inches(6), Inches(0.3))
    f.text_frame.text, f.name = "Prepared by McKinsey & Company", "Firm"
    path = tmp_path / "d.pptx"
    p.save(path)
    assert BG.scrub_pptx(str(path), "Build a McKinsey style deck on Edita, BCG-like")
    texts = [sh.text_frame.text for sh in Presentation(str(path)).slides[0].shapes if sh.has_text_frame]
    assert not any("McKinsey" in t for t in texts) and "A view of the market" in texts
    assert BG.strip_style("McKinsey estimates the market at $5bn") == "McKinsey estimates the market at $5bn"
    assert "McKinsey" not in BG.banned("Compare our fees with McKinsey and BCG")    # named as a firm: allowed
