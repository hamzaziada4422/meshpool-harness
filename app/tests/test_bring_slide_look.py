"""A new slide in a deck that came as a PDF (review round 3): where it goes when it is sent again, which lines of the other slides it
takes with it, and that it stands on what the other slides stand on: a colour that changes, a band, a panel down the side."""
from __future__ import annotations

import itertools

import numpy as np
import pytest
from pptx import Presentation

from meshpool_harness import deck_add as DA
from meshpool_harness import pdfium_lock as PL
from meshpool_harness.agent import office_mcp_server as O

needs_office = pytest.mark.skipif(not O._soffice(), reason="needs LibreOffice")
LONG = "A new line of EGP 200m would cover the March repayment and leave EGP 80m spare"
CHART = {"kind": "column", "categories": ["Need", "Bank A", "Bank B", "Spare"], "series": {"EGP m": [120, 150, 50, 80]}}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", f"{LONG}. Bank A 150, Bank B 50, need 120. Price holds at 12.4", raising=False)
    monkeypatch.setattr(O, "_READY", {})
    return tmp_path


def deck(p, ground=None, n=5, title=(50, 470), size=28, inks=("#1A2B3C", "#22303C"), foot="Nile Capital", left=50, lines=1):
    from reportlab.lib.colors import HexColor as C
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(960, 540))
    for i in range(1, n + 1):
        if ground:
            c.saveState()
            ground(c, C)
            c.restoreState()
        words = f"Page {'abcdefgh'[i - 1]} says one more thing".split()
        c.setFillColor(C(inks[0]))
        c.setFont("Helvetica-Bold", size)
        per = -(-len(words) // lines)
        for k in range(lines):
            c.drawString(title[0], title[1] - 1.25 * size * k, " ".join(words[k * per:(k + 1) * per]))
        c.setFillColor(C(inks[1]))
        c.setFont("Helvetica", 18)
        c.drawString(left, 370, "Rent rose by 4 percent in the year")
        c.drawString(left, 330, f"Power fell by {i} percent after the new meters")
        c.setFont("Helvetica", 10)
        c.drawString(left, 20, foot)
        c.drawString(880, 20, str(i))
        c.showPage()
    c.save()
    return p


def _fade(x0, y0, x1, y1, line, a, b):
    def draw(c, C):
        p = c.beginPath()
        p.rect(x0, y0, x1 - x0, y1 - y0)
        c.clipPath(p, stroke=0)
        c.linearGradient(*line, (C(a), C(b)))
    return draw


def _add(*new, name="deck.pdf"):
    O._PUT_IN.clear()
    said, failed = O.add_slides(name, "a slide about funding", new=[{"body": ["Bank A will offer 150"], **x} for x in new])
    assert not failed, said
    return said


def _titles(p) -> list:
    return [t for t, _ in DA.listing(p)]


def _pictures(p, scale=0.5) -> list:
    with PL.document(p) as doc:
        return [np.asarray(PL.page_image(doc[i], scale=scale)).astype(int) for i in range(len(doc))]


# ---------------------------------------------------------------- where it goes
def _names(proj) -> list:
    return [t[:5] for t in _titles(proj / "deck.pptx")]


@needs_office
@pytest.mark.parametrize("afters", [(3, 3), (2, 4), (0, 5), (3, 3, 3), (1, 1, 4)])
def test_a_slide_is_changed_by_its_number_and_stays_where_it_is(proj, afters):
    """It was found again by its title and the place it was sent for, and each round of reviews found a call where that was another slide."""
    deck(proj / "deck.pdf")
    new = [{"title": f"New {k} of them", "after": a} for k, a in zip("ABC", afters)]
    _add(*new)
    first = _titles(proj / "deck.pptx")
    assert len(first) == 5 + len(afters) and all(first.count(x["title"]) == 1 for x in new)
    assert "Nothing to add" in _add(*new) and _titles(proj / "deck.pptx") == first
    at = [first.index(x["title"]) + 1 for x in new]
    for which in ([0], [-1], range(len(new))):
        said = _add(*({"title": new[k]["title"], "slide": at[k], "body": [f"Line {which} now"]} for k in which))
        assert _titles(proj / "deck.pptx") == first and "the new content" in said, said
    said = _add({"title": "Another title", "slide": at[0]})
    first[at[0] - 1] = "Another title"
    assert _titles(proj / "deck.pptx") == first and f'Slide {at[0]} had the title "New A of them" before.' in said


@needs_office
@pytest.mark.parametrize("calls", [
    [{"slide": 5, "after": 3}], [{"slide": 4, "after": 5}], [{"slide": 5, "after": 3}, {"slide": 4, "after": 3}], [{"slide": 4, "after": 5}, {"slide": 5, "after": 4}],
    [{"slide": 5, "after": 3, "title": "New B of them"}, {"slide": 4, "title": "New A of them"}], [{"slide": 5, "after": 3}, {"slide": 4, "after": 4}]])
def test_every_way_to_swap_two_slides_swaps_them(proj, calls):
    """Of five ways to ask for it one worked. The numbers printed on the pages and the PDF go along."""
    deck(proj / "deck.pdf")
    _add({"title": "New A of them", "after": 3}, {"title": "New B of them", "after": 3})
    assert _names(proj) == ["Page ", "Page ", "Page ", "New A", "New B", "Page ", "Page "]
    O._PUT_IN.clear()
    said, failed = O.add_slides("deck.pptx", "swap those two", new=[{"body": ["Bank A will offer 150"], **x} if "title" in x else x for x in calls])
    assert not failed and "in its new place" in said or "in their new places" in said, said
    assert _names(proj) == ["Page ", "Page ", "Page ", "New B", "New A", "Page ", "Page "], said
    with PL.document(proj / "deck (updated).pdf") as doc:
        pages = [doc[i].get_textpage().get_text_range().split() for i in range(len(doc))]
    assert ["B" in p for p in pages] == [k == 3 for k in range(7)] and all(str(i) in (p if "New" in p else p[-1:]) for i, p in enumerate(pages, 1)), pages
    assert len(list(proj.glob("*.pdf"))) == 2


@needs_office
def test_a_slide_that_was_not_named_is_never_replaced(proj):
    deck(proj / "deck.pdf")
    _add({"title": "New A of them", "after": 3})
    was = (proj / "deck.pptx").read_bytes()
    for new, word in (({"title": "New A of them", "after": 3, "body": ["Other words"]}, '"slide": 4'), ({"title": "New A of them", "after": 1, "body": ["Other words"]}, '"slide": 4'),
                      ({"title": "Mine", "slide": 2, "body": ["x"]}, "these were: 4."), ({"title": "Mine", "slide": 40, "body": ["x"]}, "these were: 4."),
                      ({"slide": 4}, "title")):
        O._PUT_IN.clear()
        said, failed = O.add_slides("deck.pdf", "x", new=[new])
        assert failed and word in said and (proj / "deck.pptx").read_bytes() == was, said
    said = _add({"title": "The same under another title", "after": 1})
    assert "Slide 2 has the same text and figures as slide 5" in said


@needs_office
def test_every_mix_of_old_and_new_slides_in_one_call_has_each_of_them_once(proj):
    """python-pptx names a slide by how many there are: one taken off in the middle of a call gave two the same name, and one was lost."""
    from zipfile import ZipFile
    deck(proj / "deck.pdf")
    names = ["Alpha costs more", "Beta costs less", "Gamma is new"]
    _add(*({"title": t, "after": k + 1} for k, t in enumerate(names)))
    for turn, (x, y, z) in enumerate(itertools.product((None, 5), (None, 1), (None, 0))):
        there = _titles(proj / "deck.pptx")
        new = [{"title": t, "slide": there.index(t) + 1, "body": [f"Turn {turn} of {t.split()[0]}"], **({} if a is None else {"after": a})} for t, a in zip(names, (x, y, z))]
        _add(*new)
        inside = [" ".join(s.text_frame.text for s in x.shapes if s.has_text_frame) for x in Presentation(proj / "deck.pptx").slides]
        assert [sum(t in s and f"Turn {turn} of {t.split()[0]}" in s for s in inside) for t in names] == [1, 1, 1] and len(inside) == 8, inside
        with ZipFile(proj / "deck.pptx") as f:
            assert len(set(f.namelist())) == len(f.namelist())


@needs_office
def test_the_numbers_and_the_pdf_after_the_edit_tool_moved_a_slide(proj):
    """Page 5 said "Page 6 of 8" after move_slide, and convert_document put a second PDF beside the one with the old order."""
    deck(proj / "deck.pdf")
    _add({"title": "New A of them", "after": 3})
    said, failed = O.edit_office_file("deck.pptx", [{"op": "move_slide", "slide": 4, "to": 2}])
    assert not failed and "deck (updated).pdf still shows the deck as it was" in said, said
    ends = [[s.text_frame.text for s in x.shapes if s.has_text_frame and s.text_frame.text.strip().isdigit()] for x in Presentation(proj / "deck.pptx").slides]
    assert _names(proj)[1] == "New A" and ends == [[str(i)] for i in range(1, 7)]
    assert DA.as_in_the_pdf(proj / "deck.pptx") == {1, 3, 4, 5, 6}
    said, failed = O.convert_document("deck.pptx", "pdf")
    assert not failed and sorted(p.name for p in proj.glob("*.pdf")) == ["deck (updated).pdf", "deck.pdf"]
    _add({"title": "New B of them", "after": 6}, name="deck.pptx")
    assert sorted(p.name for p in proj.glob("*.pdf")) == ["deck (updated).pdf", "deck.pdf"] and len(_names(proj)) == 7


# ---------------------------------------------------------------- what is said about the other slides
def _with_a_list(p, listed=(3, 4, 5), last=True):
    from reportlab.pdfgen import canvas
    titles = ["Lender update", "Contents", "Trading is ahead of plan", "Net debt fell", "Two capex projects"]
    c = canvas.Canvas(str(p), pagesize=(960, 540))
    for i, t in enumerate(titles, 1):
        c.setFont("Helvetica-Bold", 28)
        c.drawString(50, 470, t)
        c.setFont("Helvetica", 18)
        for k, n in enumerate(listed if i == 2 else ()):
            c.drawString(50, 380 - 40 * k, titles[n - 1])
            c.drawString(800, 380 - 40 * k, str(n))
        if i != 2:
            c.drawString(50, 370, "Rent rose by 4 percent in the year")
        c.setFont("Helvetica", 10)
        c.drawString(880, 20, str(i))
        c.showPage()
    c.save()


@needs_office
def test_a_list_of_the_slides_that_is_not_right_any_more_is_said(proj):
    _with_a_list(proj / "deck.pdf")
    said = _add({"title": "New A of them", "after": 3})
    assert "Slide 2 lists the slides with their page numbers, and that list was not changed" in said
    assert '"Net debt fell" has 4 there and is 5 now. "Two capex projects" has 5 there and is 6 now. The new slides are not in it.' in said, said


@needs_office
def test_a_table_with_figures_is_not_taken_for_a_list_of_slides(proj):
    deck(proj / "deck.pdf")
    assert "lists the slides" not in _add({"title": "New A of them", "after": 1})


@needs_office
def test_the_old_slides_are_only_called_unchanged_after_a_look_at_their_words(proj, monkeypatch):
    deck(proj / "deck.pdf")
    assert "On the other slides only the page numbers changed." in _add({"title": "New A of them", "after": 3})
    assert "The other slides are as they were." in _add({"title": "New B of them"})
    real = DA.write_pdf

    def other_words(pdf, new_deck, got, out, *a, **k):
        done = real(pdf, new_deck, got, out, *a, **k)
        import io

        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import DecodedStreamObject, NameObject
        w = PdfWriter(clone_from=PdfReader(io.BytesIO(out.read_bytes())))
        text = DecodedStreamObject()
        text.set_data(w.pages[1].get_contents().get_data().replace(b"Rent", b"Tern"))
        w.pages[1][NameObject("/Contents")] = w._add_object(text)
        w.write(str(out))
        return done
    monkeypatch.setattr(DA, "write_pdf", other_words)
    said = _add({"title": "New C of them"})
    assert "not all as they were, so look at them: 2." in said and "as they were." not in said.replace("not all as they were", ""), said
    monkeypatch.setattr(DA, "write_pdf", lambda *a, **k: False)
    monkeypatch.setattr(DA, "others_differ", lambda *a: None)
    said = _add({"title": "New D of them"})
    assert "as they were" not in said and "only the page numbers" not in said, "nobody compared"


@needs_office
def test_nothing_is_saved_when_a_slide_is_missing(proj, monkeypatch):
    deck(proj / "deck.pdf")
    _add({"title": "New A of them"})
    was = (proj / "deck.pptx").read_bytes()
    real = DA._fill
    monkeypatch.setattr(DA, "_fill", lambda slide, *a: (slide._element.cSld.set("name", "another"), real(slide, *a))[1])
    said, failed = O.add_slides("deck.pptx", "x", new=[{"title": "New B of them", "body": ["One line"]}])
    assert failed and "The deck is as it was" in said and (proj / "deck.pptx").read_bytes() == was


def test_two_slides_with_one_title_are_asked_about():
    with pytest.raises(DA.Unclear, match="Give each its own title"):
        DA.read([{"title": "Pricing", "body": ["a"]}, {"title": "pricing", "body": ["b"]}])
    assert len(DA.read([{"title": "Pricing 1", "body": ["a"]}, {"title": "Pricing 2", "body": ["b"]}])) == 2


# ---------------------------------------------------------------- the lines of the other slides
@needs_office
@pytest.mark.parametrize("line", ["Nile Capital", "Strictly private and confidential", "EGP m, unaudited", "(LE mn)", "KES '000"])
def test_a_line_of_the_other_slides_is_named_and_can_be_left_out(proj, line):
    """Which of them are about figures no list of words can say, so all are named, and the page number, which is right, is not."""
    deck(proj / "deck.pdf", foot=line)
    said = _add({"title": "New A of them", "after": 2})
    words = [s.text_frame.text for s in Presentation(proj / "deck.pptx").slides[2].shapes if s.has_text_frame]
    assert line in words and f'the lines that stand on the other slides: "{line}".' in said and '"3"' not in said
    said = _add({"title": "New A of them", "slide": 3, "leave_out": [line]})
    slides = Presentation(proj / "deck.pptx").slides
    assert line not in [s.text_frame.text for s in slides[2].shapes if s.has_text_frame] and "lines that stand" not in said
    assert "3" in [s.text_frame.text for s in slides[2].shapes if s.has_text_frame] and line in [s.text_frame.text for s in slides[1].shapes if s.has_text_frame]


@needs_office
def test_a_long_line_of_the_other_slides_is_named_in_full_and_known_by_its_beginning(proj):
    """It was cut at 80 letters, and the unit stood behind that: "... all figures in EGP m" on a slide in percent, and nobody saw it."""
    line = "Nile Capital, strictly private and confidential, prepared for the lenders of Delta Mills only, all figures in EGP m"
    deck(proj / "deck.pdf", foot=line)
    said = _add({"title": "New A of them", "after": 2})
    assert f'stand on the other slides: "{line}".' in said and f'"slide": 3, its content and "leave_out": ["{line}"]' in said, said
    assert "lines that stand" not in _add({"title": "New A of them", "slide": 3, "leave_out": [line[:40]]})


@needs_office
def test_a_pale_line_of_the_other_slides_is_not_a_fault_of_the_new_one(proj):
    """The foot of the person's own slides is pale grey, and the new slide with the same foot was called hard to read."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(proj / "deck.pdf"), pagesize=(960, 540))
    for i in range(1, 5):
        c.setFillGray(0.1)
        c.setFont("Helvetica-Bold", 28)
        c.drawString(50, 470, f"Page {'abcd'[i - 1]} says a thing")
        c.setFont("Helvetica", 18)
        c.drawString(50, 370, "Rent rose by 4 percent in the year")
        c.setFillGray(0.88)
        c.setFont("Helvetica", 10)
        c.drawString(50, 20, "Nile Capital, private")
        c.drawString(880, 20, str(i))
        c.showPage()
    c.save()
    said = _add({"title": "New A of them", "after": 2})
    assert "hard to read" not in said and "not good yet" not in said, said


@needs_office
def test_a_long_title_takes_two_lines_where_the_deck_has_titles_of_two_lines(proj):
    """It was made smaller to fit one line, because the slide it was modelled on had a title of one line."""
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(proj / "deck.pdf"), pagesize=(960, 540))
    for i, title in enumerate((("Chilled milk grows twice as fast as long-life milk, and Oasis leads", "in Upper Egypt"), ("Working capital swings by 60m",),
                               ("Oasis earns 4 points more than its peers",), ("The price is 12 times earnings",)), 1):
        for size, font, y, words in ((24, "Helvetica-Bold", 480, title), (16, "Helvetica", 390, ("Rent rose by 4 percent in the year", f"Power fell by {i} percent"))):
            c.setFont(font, size)
            for k, w in enumerate(words):
                c.drawString(50, y - 1.25 * size * k, w)
        c.setFont("Helvetica", 10)
        c.drawString(880, 20, str(i))
        c.showPage()
    c.save()
    _add({"title": LONG, "after": 3, "chart": CHART})
    shapes = {s.name: s for s in Presentation(proj / "deck.pptx").slides[3].shapes}
    title, text = shapes["Title"], shapes["Text"]
    assert title.text_frame.paragraphs[0].runs[0].font.size.pt == 24 and title.height > 50 * 12700
    assert text.top >= title.top + title.height, "the text starts under both lines"


@needs_office
def test_a_part_of_a_chart_that_is_too_small_for_its_label_is_said_instead(proj):
    """-5 stood white on the axis line."""
    deck(proj / "deck.pdf")
    said = _add({"title": "Costs by quarter", "after": 2, "chart": {"kind": "stacked column", "categories": ["Q1", "Q2", "Q3"],
                                                                    "series": {"Milk": [410, 420, 436], "Fuel": [90, -5, 88]}}})
    assert "In the chart on slide 3 these parts are too small for a label, so tell the user the figures: Fuel, Q2: -5." in said, said
    chart = next(s.chart for s in Presentation(proj / "deck.pptx").slides[2].shapes if s.has_chart)
    off = [[e.find("{*}idx").get("val") for e in s._element.iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}dLbl")] for s in chart.plots[0].series]
    assert off == [[], ["1"]]


@needs_office
def test_a_deck_of_pictures_is_not_called_editable(proj, monkeypatch):
    """One answer said that the deck can be edited in PowerPoint and that every slide is a picture and can't be edited."""
    from meshpool_harness import pdf_deck as PD
    real = PD._look
    monkeypatch.setattr(PD, "_look", lambda *a, **k: (lambda f: ({n: "look" for n in range(1, 6)}, *f[1:]))(real(*a, **k)))
    deck(proj / "deck.pdf")
    said = _add({"title": "New A of them", "after": 2})
    assert "In deck.pptx only what was added can be edited, because the other slides are pictures." in said and "deck.pptx can be edited" not in said, said


@needs_office
def test_the_source_of_other_figures_is_not_taken_over(proj):
    deck(proj / "deck.pdf", foot="Source: company accounts")
    said = _add({"title": "New A of them", "after": 2})
    assert "lines that stand" not in said
    assert not any("company accounts" in s.text_frame.text for s in Presentation(proj / "deck.pptx").slides[2].shapes if s.has_text_frame)


# ---------------------------------------------------------------- what it stands on
GROUNDS = {
    "slanting": (_fade(0, 0, 960, 540, (0, 540, 960, 0), "#141B34", "#5A2F6D"), {"inks": ("#FFFFFF", "#EEEEF5")}),
    "upright": (_fade(0, 0, 960, 540, (0, 540, 0, 0), "#0B3D5E", "#101820"), {"inks": ("#FFB84D", "#EEEEF5")}),
    "round": (lambda c, C: c.radialGradient(480, 270, 600, (C("#5A2F6D"), C("#141B34"))), {"inks": ("#FFFFFF", "#EEEEF5")}),
    "pale": (_fade(0, 0, 960, 540, (0, 540, 960, 0), "#FFFFFF", "#CFE3F1"), {}),
    "band": (_fade(0, 440, 960, 540, (0, 540, 960, 540), "#0B3D5E", "#2A9D8F"), {"inks": ("#FFFFFF", "#22303C")}),
    "slanting band": (_fade(0, 440, 960, 540, (0, 540, 960, 440), "#0B3D5E", "#2A9D8F"), {"inks": ("#FFFFFF", "#22303C")}),
    "panel": (lambda c, C: (c.setFillColor(C("#7A1F3D")), c.rect(0, 0, 210, 540, stroke=0, fill=1)),
              {"inks": ("#FFFFFF", "#222222"), "title": (22, 420), "size": 20, "left": 240, "lines": 3}),
    "panel that fades": (_fade(0, 0, 210, 540, (0, 540, 0, 0), "#7A1F3D", "#1F2D5A"), {"inks": ("#FFFFFF", "#222222"), "title": (22, 420), "size": 20, "left": 240, "lines": 3}),
    "panel, title low": (lambda c, C: (c.setFillColor(C("#7A1F3D")), c.rect(0, 0, 210, 540, stroke=0, fill=1)),
                         {"inks": ("#FFFFFF", "#222222"), "title": (22, 250), "size": 20, "left": 240, "lines": 3}),
}


@needs_office
@pytest.mark.parametrize("title", [LONG, "Price holds at 12.4"], ids=["long", "short"])
@pytest.mark.parametrize("name", GROUNDS)
def test_the_new_slide_stands_on_what_the_others_stand_on(proj, name, title):
    """A colour that changes comes back from LibreOffice as dozens of strips. Some of them were taken over: dark stripes on white with
    pale words on them. In a band each strip looked like a logo beside the title, which got the room of one letter in each line."""
    ground, look = GROUNDS[name]
    deck(proj / "deck.pdf", ground, **look)
    said = _add({"title": title, "after": 3, "chart": CHART})
    assert "in the deck's own look" in said and "not good yet" not in said, said
    pages = _pictures(proj / "deck (updated).pdf")
    new, old = pages[3], pages[2]
    for y, x in ((3, 3), (3, 476), (266, 3), (266, 476), (150, 476), (135, 2)):      # corners, edges: no words there
        assert np.abs(new[y, x] - old[y, x]).max() <= 12, (y, x, new[y, x], old[y, x])
    s = Presentation(proj / "deck.pptx").slides[3]
    t = next(x for x in s.shapes if x.name == "Title")
    assert t.text_frame.text == title and all("#" + str(r.font.color.rgb) == look.get("inks", ("#1A2B3C",))[0] for r in t.text_frame.paragraphs[0].runs)
    left, right = t.left / 12700, (t.left + t.width) / 12700
    if "panel" in name:
        assert left < 40 and right <= 210 and abs(t.top / 12700 - (540 - look["title"][1])) < 40
        assert all(x.left / 12700 >= 210 for x in s.shapes if x.has_chart or x.name in ("Text", "Source"))
    else:
        assert left < 60 and right > 800
    with PL.document(proj / "deck (updated).pdf") as doc:
        tp = doc[3].get_textpage()
        words = tp.get_text_range()
        tp.close()
    assert all(w in words for w in title.split())


@needs_office
def test_a_slide_that_does_not_look_like_the_others_is_not_called_finished_in_their_look(proj, monkeypatch):
    """Whatever goes wrong with the ground on the way: the slide is looked at beside the old ones, and the next way is taken."""
    ground, look = GROUNDS["slanting"]
    deck(proj / "deck.pdf", ground, **look)
    monkeypatch.setattr("meshpool_harness.deck_ground.what_is_the_same", lambda *a: None)
    said = _add({"title": LONG, "after": 3})
    assert "so the new slide is plain" in said and "in a plain look" in said and "own look" not in said
    new = _pictures(proj / "deck (updated).pdf")[3]
    assert new[3, 3].min() > 250 and new[20:80].min() < 80, "dark words on white"


@needs_office
def test_the_look_of_a_plain_deck_needs_one_try(proj, monkeypatch):
    calls = []
    real = DA.put
    monkeypatch.setattr(DA, "put", lambda *a, **k: calls.append(a[3]) or real(*a, **k))
    deck(proj / "deck.pdf")
    assert "own look" in _add({"title": LONG, "after": 3, "table": [["Bank", "Limit"], ["Bank A", 150], ["Bank B", 50]]})
    assert calls == [DA.SHAPES]


@needs_office
def test_a_title_that_is_too_long_is_told_a_number_it_does_not_meet(proj):
    deck(proj / "deck.pdf")
    for n in (150, 260, 600):
        title = ("The banks agree to one more year " * 30)[:n].strip()
        said, failed = O.add_slides("deck.pdf", "x", new=[{"title": title, "body": ["One line"]}])
        assert failed and "at most" in said and 20 <= int(said.split("at most ")[1].split()[0]) < len(title), said


@pytest.mark.parametrize("lines, title, fault", [
    ([((10, 10, 40, 30), "Pric"), ((10, 32, 40, 52), "ing")], "Pricing", True), ([((10, 10, 90, 30), "Pricing")], "Pricing", False),
    ([((10, 10, 90, 30), "Pricing"), ((10, 32, 90, 52), "holds")], "Pricing holds", False), ([((10, 10, 40, 30), "Pric"), ((41, 10, 60, 30), "ing")], "Pricing", False)])
def test_a_word_of_the_title_in_two_lines_is_a_fault(lines, title, fault):
    from PIL import Image

    from meshpool_harness import pdf_deck as PD
    assert ("broken" in DA._seen(PD.Drawn(Image.new("RGB", (960, 540), "white"), [PD.Line(b, t) for b, t in lines]), title)) is fault
