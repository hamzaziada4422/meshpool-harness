"""A deck in PDF whose pages are see-through in places, say the same thing on every page, or came out as pictures: what the new slide
takes from them, where it goes, and what is said."""
from __future__ import annotations

import io
import re

import numpy as np
import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

from meshpool_harness import deck_add as DA
from meshpool_harness import pdf_deck as PD
from meshpool_harness import pdfium_lock as PL
from meshpool_harness.agent import office_mcp_server as O

pytestmark = pytest.mark.skipif(not O._soffice(), reason="needs LibreOffice")
INK = (0.1, 0.17, 0.24)
TITLES = ["Leverage falls to 2.1x by year end", "Receivables are the main risk", "Cash rose in every quarter", "We propose a renewal at EGP 200m"]


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "add a slide about pricing, 1.75% now", raising=False)
    monkeypatch.setattr(O, "_READY", {})
    return tmp_path


def _disc(masked=False):
    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader
    im = Image.new("RGB", (400, 400), "white")
    ImageDraw.Draw(im).ellipse((20, 20, 380, 380), fill=(180, 30, 40))
    if masked:
        im = im.convert("RGBA")
        im.putalpha(Image.linear_gradient("L").resize((400, 400)))
    return ImageReader(im)


def deck(p, behind=lambda c, i: None, under=lambda i: "", foot="", titles=TITLES, grouped=False):
    """Slides in PDF: something behind the text, a title, a line under it, three points, a foot line and the page number."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(960, 540))
    for i, t in enumerate(titles, 1):
        c.saveState()
        if grouped:
            c.beginForm(f"g{i}", 0, 0, 960, 540)
            behind(c, i)
            c.endForm()
            c.setFillAlpha(0.15)
            c.doForm(f"g{i}")
        else:
            behind(c, i)
        c.restoreState()
        c.setFillColorRGB(*INK)
        c.setFont("Helvetica-Bold", 28)
        c.drawString(50, 470, t)
        c.setFont("Helvetica", 14)
        c.drawString(50, 440, under(i))
        c.setFont("Helvetica", 18)
        for k in range(3):
            c.drawString(50, 370 - 26 * k, f"\u2022 Point {'one two three'.split()[k]} of what {t.split()[0].lower()} means for the bank")
        c.setFont("Helvetica", 10)
        c.drawString(50, 22, foot)
        c.drawString(890, 22, str(i))
        c.showPage()
    c.save()
    return p


def _rect(c, i):
    c.setFillColorRGB(0.12, 0.43, 0.62)
    c.rect(0, 60, 960, 360, stroke=0, fill=1)


def _picture(masked):
    def draw(c, i):
        c.setFillAlpha(0.12)
        c.drawImage(_disc(masked), 300, 60, 360, 360, mask="auto" if masked else None)
    return draw


def _word(c, i):
    c.setFillAlpha(0.15)
    c.setFillColorRGB(0.5, 0.5, 0.5)
    c.setFont("Helvetica-Bold", 150)
    c.translate(480, 270)
    c.rotate(35)
    c.drawCentredString(0, -50, "DRAFT")


NEW = {"after": 2, "title": "Pricing falls to 1.75%", "body": ["The lower price follows lower leverage"]}


def _page(p, i):
    with PL.document(p) as doc:
        page = doc[i]
        tp = page.get_textpage()
        try:
            return tp.get_text_bounded(), np.asarray(PL.page_image(page, scale=0.5)).astype(int)
        finally:
            tp.close()
            page.close()


@pytest.mark.parametrize("behind, grouped, inside", [(_rect, True, (20, 300)), (_picture(False), False, (240, 200)), (_picture(True), False, (240, 230)),
                                                     (_picture(False), True, (240, 200))])
def test_what_is_see_through_in_the_pdf_is_so_on_the_slides(proj, behind, grouped, inside):
    """LibreOffice drew a pale mark in full, so every slide became a picture and the new one had nothing of the deck."""
    pdf = deck(proj / "deck.pdf", behind, grouped=grouped)
    made = PD.make(pdf, proj / "x.pptx")
    assert not made.pictures, made.faults
    old, new = _page(pdf, 1)[1], _page(PD._office(proj / "x.pptx", "pdf"), 1)[1]
    x, y = inside
    y = min(y, 235)
    assert np.abs(old[y, x] - new[y, x]).max() <= 8 and old[y, x].min() < 250
    said, failed = O.add_slides("deck.pdf", "a slide about pricing", new=[NEW])
    assert not failed and "in the deck's own look" in said and "plain" not in said.replace("plain shapes", "")
    text, there = _page(proj / "deck (updated).pdf", 2)
    assert "Pricing falls" in text and np.abs(there[y, x] - old[y, x]).max() <= 8, "the mark is behind the new slide too"


def test_a_pale_word_across_the_page_stays_pale(proj):
    pdf = deck(proj / "deck.pdf", _word)
    made = PD.make(pdf, proj / "x.pptx")
    assert not made.pictures
    runs = [r for s in Presentation(proj / "x.pptx").slides for sh in s.shapes if sh.has_text_frame and sh.text_frame.text.strip() == "DRAFT" for r in sh._element.iter(qn("a:rPr"))]
    assert len(runs) == 4 and all(13_000 < int(r.find(".//" + qn("a:alpha")).get("val")) < 17_000 for r in runs)


def test_a_pale_word_that_came_back_dark_is_seen(proj, monkeypatch):
    monkeypatch.setattr(PD, "_sheer", lambda *a: False)
    assert PD.make(deck(proj / "deck.pdf", _word), proj / "x.pptx").pictures == [1, 2, 3, 4]


def test_a_deck_with_nothing_see_through_is_not_touched(proj):
    pdf = deck(proj / "deck.pdf", lambda c, i: c.rect(50, 60, 200, 100, stroke=0, fill=1))
    with PL.document(pdf) as doc:
        size, fits = PD._fits([PD._shown(doc[i]) for i in range(len(doc))])
        assert not any(PD._sheer_of(doc, doc[i], fits[i]) for i in range(len(doc)))


# ---------------------------------------------------------------- what is said under the titles and at the foot
@pytest.mark.parametrize("line", ["EGP million, unaudited", "EGP m", "In thousands of US dollars", "Indicative, for discussion", "Figures for the Tanta plant only"])
@pytest.mark.parametrize("own", ["", "Percent over the corridor"])
def test_a_line_every_slide_has_under_its_title_is_not_put_on_a_new_one(proj, line, own):
    deck(proj / "deck.pdf", under=lambda i: line)
    said, failed = O.add_slides("deck.pdf", "a slide about pricing", new=[{**NEW, **({"subtitle": own} if own else {})}])
    text = _page(proj / "deck (updated).pdf", 2)[0]
    assert not failed and line not in text and "Pricing falls" in text
    assert own in text and (own or f'like "{line}"' in said)
    if own:                                           # where the others have theirs
        s = Presentation(proj / "deck.pptx").slides
        there, mine = (next(x for x in s[k].shapes if x.has_text_frame and x.text_frame.text.strip() == t) for k, t in ((1, line), (2, own)))
        assert abs(there.top - mine.top) < 3 * 12700


@pytest.mark.parametrize("foot, kept", [("Strictly private and confidential", True), ("Example Bank credit review, November 2026", True), ("EGP m, unaudited", True),
                                        ("Source: company accounts", False), ("المصدر: القوائم المالية", False)])
def test_the_foot_of_the_deck_is_kept_and_a_source_is_not(foot, kept):
    """A unit is kept too since review round 3, and named in the answer (test_bring_slide_look.py): no list of words told units from names."""
    assert (DA._CITES.match(foot) is None) is kept


def test_a_foot_line_is_on_the_new_slide(proj):
    deck(proj / "deck.pdf", foot="Strictly private and confidential")
    O.add_slides("deck.pdf", "a slide about pricing", new=[NEW])
    assert "Strictly private" in _page(proj / "deck (updated).pdf", 2)[0]


# ---------------------------------------------------------------- pages that came out as pictures
def test_the_look_is_taken_from_pages_that_are_pictures(proj, monkeypatch):
    monkeypatch.setattr(PD, "compare", lambda a, b: "look")
    pdf = deck(proj / "deck.pdf", _rect, foot="Strictly private and confidential", grouped=True)
    for again in range(2):                            # a deck made a moment ago, then the one that is there
        title = f"Pricing falls to 1.75%{' again' * again}"
        said, failed = O.add_slides("deck.pdf", "a slide about pricing", new=[{**NEW, "title": title, "after": 2 + again}])
        assert not failed and "own look" in said and "no titles" not in said and "page numbers printed on them did not change" in said, said
        prs = Presentation(proj / "deck.pptx")
        s = prs.slides[2 + again]
        t = next(x for x in s.shapes if x.name == "Title")
        r = t.text_frame.paragraphs[0].runs[0]
        assert r.font.size.pt == pytest.approx(28, abs=1) and sum(r.font.color.rgb) == pytest.approx(0x1A + 0x2B + 0x3D, abs=4) and t.left / 12700 == pytest.approx(50, abs=4)
        words = [x.text_frame.text.strip() for x in s.shapes if x.has_text_frame]
        assert "Strictly private and confidential" in words and str(3 + again) in words
        band, there = (_page(proj / "deck (updated).pdf", k)[1][150, 440] for k in (1, 2 + again))      # since round 3 a picture of what is on every page
        assert np.abs(band - there).max() <= 8 and band.min() < 250, "the band"
        O._READY.clear()
    assert pdf.is_file()


def test_a_page_nobody_can_read_gives_its_place_and_colours_and_no_words(proj, monkeypatch):
    monkeypatch.setattr(PD, "_blind", lambda page: True)
    deck(proj / "deck.pdf", foot="5HYHQXH")
    said, failed = O.add_slides("deck.pdf", "a slide about pricing", new=[NEW])
    s = Presentation(proj / "deck.pptx").slides[2]
    assert not failed and "5HYHQXH" not in " ".join(x.text_frame.text for x in s.shapes if x.has_text_frame) and "5HYHQXH" not in said


def test_shapes_that_came_out_wrong_are_not_taken_over(proj, monkeypatch):
    monkeypatch.setattr(PD, "_sheer", lambda *a: False)      # the disc is solid red then
    made = PD.make(deck(proj / "deck.pdf", _picture(False)), proj / "x.pptx")
    assert made.pictures == [1, 2, 3, 4]
    for s in Presentation(io.BytesIO(made.loose)).slides:
        assert not any(x._element.tag == qn("p:pic") for x in s.shapes) and any("Point one" in x.text_frame.text for x in s.shapes if x.has_text_frame)


def test_without_any_look_it_says_so(proj):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(proj / "deck.pdf"), pagesize=(960, 540))
    for _ in range(3):
        c.drawImage(_disc(), 0, 0, 960, 540)
        c.showPage()
    c.save()
    said, failed = O.add_slides("deck.pdf", "a slide about pricing", new=[NEW])
    assert failed or "the new slide is plain" in said and "in a plain look" in said and "own look" not in said


# ---------------------------------------------------------------- another place
def _titles(p):
    return [max((x for x in s.shapes if x.has_text_frame and x.top < 90 * 12700), key=lambda x: len(x.text_frame.text)).text_frame.text for s in Presentation(p).slides]


@pytest.mark.parametrize("same", [True, False])
@pytest.mark.parametrize("start, to, place", [(3, 1, 2), (1, 4, 4), (4, 0, 1), (2, 5, 5)])
def test_a_slide_sent_with_its_number_and_another_place_goes_there(proj, same, start, to, place):
    pdf = deck(proj / "deck.pdf")
    first = {**NEW, "after": start}
    O.add_slides("deck.pdf", "a slide about pricing", new=[first])
    said, failed = O.add_slides("deck.pdf", "move it", new=[{"slide": start + 1, "after": to, **({} if same else {**NEW, "after": to, "body": ["Last year it was 2.25%"]})}])
    assert not failed and f"Slide {place} now stands in its new place" in said, said
    want = list(TITLES)
    want.insert(place - 1, NEW["title"])
    assert _titles(proj / "deck.pptx") == want
    for i, t in enumerate(want):
        text = _page(proj / "deck (updated).pdf", i)[0]
        assert t in text and re.search(rf"(?m)^{i + 1}\s*$", text), text
    assert len(list(proj.glob("*.p*"))) == 3 and re.search(r"(?m)^1\s*$", _page(pdf, 0)[0])


@pytest.mark.parametrize("after", [None, 0, 2, 3, 5])
def test_the_same_slide_sent_again_stays(proj, after):
    deck(proj / "deck.pdf")
    O.add_slides("deck.pdf", "a slide about pricing", new=[NEW])
    said, _ = O.add_slides("deck.pdf", "again", new=[{**NEW, "after": after}])
    assert "already there as slide 3" in said and _titles(proj / "deck.pptx")[2] == NEW["title"]


def test_pages_drawn_again_from_the_deck_are_named(proj, monkeypatch):
    monkeypatch.setattr(DA, "_numbered", lambda pdf, todo, out, go_on: (set(), pdf))
    deck(proj / "deck.pdf")
    said, _ = O.add_slides("deck.pdf", "a slide about pricing", new=[NEW])
    assert "drawn again from the deck, so small details may look different: 4, 5." in said


# ---------------------------------------------------------------- figures
@pytest.mark.parametrize("known, sent, strange", [
    ("The deal is worth EGP 2.6bn", "Value of 2,600, EGP m", []), ("Sales in EGP m: 2,600 and 1,450", "Sales of EGP 2.6bn", []), ("2.6bn", "2,600m", []),
    ("The deal is worth EGP 2.6bn", "2,600 staff", ["2,600"]), ("Margin of 2.6%", "Value of 2,600, EGP m", ["2,600"]), ("The deal is worth EGP 2.6bn", "Value of 2,650, EGP m", ["2,650"]),
    ("See page 5. Sales in EGP m", "Sales of 5,000, EGP m", ["5,000"]),
    # rounded as far as it is written (review round 3), and no further
    ("The fee is EGP 40,000", "The fee is 40k", []), ("The fee is EGP 40,400", "The fee is 40k", []), ("The fee is EGP 41,000", "The fee is 40k", ["40k"]),
    ("Price of EGP m 2,612", "A price of 2.6bn", []), ("Price of EGP m 2,612", "A price of 2.7bn", ["2.7bn"]), ("Price of EGP m 2,612", "A price of 2.61bn", []),
    ("Price of EGP m 2,612", "A price of 2.62bn", ["2.62bn"]), ("A price of 2.6bn", "A price of 2.612bn", ["2.612bn"]), ("It cost 1,234,567", "It cost 1.2m", []),
    ("Margin of 24.3%", "A margin of 24%", []), ("Margin of 24.3%", "A margin of 25%", ["25%"]), ("Margin of 24.3", "A margin of 24%", ["24%"]),
    ("الرسم ٤٠٬٠٠٠ جنيه", "The fee is 40k", []), ("الرسم ٤١٬٠٠٠ جنيه", "The fee is 40k", ["40k"]), ("قيمة الصفقة ٢٦٠٠ مليون جنيه", "A price of EGP 2.6bn", []), ("قيمة الصفقة ٢٦٠٠ مليون جنيه", "A price of EGP 2.7bn", ["2.7bn"]),
    ("قيمة الصفقة ٢٫٦ مليار جنيه", "Value of 2,600, EGP m", [])])
def test_one_amount_in_two_scales_is_known(known, sent, strange):
    assert O._unknown_figures([DA.Item("What it comes to", body=[sent])], known) == strange


