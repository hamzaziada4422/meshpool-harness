"""Where the reader, the pages shown and the new slide meet: a list of slides taken for the job, a model that refuses pictures, hidden and
turned pages in view_output, and a chat in another language than the line that names its files. No network."""
from __future__ import annotations

import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import replytext as RT
from meshpool_harness import scanread as SR
from meshpool_harness import view as V
from meshpool_harness import visionread as VR
from meshpool_harness.ui import message_files as MF
from tests import bring_files as BF
from test_bring_new_slide import NEW
from test_bring_pages_shown import _slides
from test_finish_recovery import _agent, _call, _env, _nudges, _say  # noqa: F401
from test_previews import needs_office

ARABIC = "\u062a\u0645\u0627\u0645\u060c \u0642\u0631\u0623\u062a \u0627\u0644\u0645\u0644\u0641 \u0648\u0641\u064a\u0647 \u0623\u0633\u0639\u0627\u0631 \u0627\u0644\u0631\u0628\u0639 \u0627\u0644\u0623\u0648\u0644 \u0648\u0627\u0644\u062b\u0627\u0646\u064a."
SEE_THIS = "\u0634\u0648\u0641 \u062f\u0647"


# ---------------------------------------------------------------- the list of slides is not the new slide
def _deck_chat(tmp_path, monkeypatch, replies):
    from meshpool_harness.agent import office_mcp_server as O
    a, seen, evs, proj = _agent(tmp_path, replies)
    BF.deck(proj / "board.pdf")
    monkeypatch.setattr(O._CALL, "project", str(proj), raising=False)
    monkeypatch.setattr(O._CALL, "asked", None, raising=False)
    monkeypatch.setattr(a, "_run_tool", lambda c, cut=False: O.add_slides(**json.loads(c["function"]["arguments"]))[0])
    a.send("add a slide about pricing to board.pdf")
    return a, " ".join(str(e.get("text") or "") for e in evs if e.get("type") == "assistant")


def _add(i, **kw):
    return {"role": "assistant", "content": None, "tool_calls": [_call(i, "mcp__meshpool_office__add_slides", {"deck": "board.pdf", "request": "pricing", **kw})]}


@needs_office
def test_a_model_that_only_listed_the_slides_is_sent_back_and_adds_it(tmp_path, monkeypatch):
    a, said = _deck_chat(tmp_path, monkeypatch, [_add(1), _say("I added slide 7."), _add(2, new=[NEW]), *[_say("Slide 3 is new.")] * 3])
    assert len([n for n in _nudges(a) if "No slide was added to board.pdf" in n]) == 1
    assert "No slide was added" not in said and (Path(a.root) / "board.pptx").is_file()


def test_a_model_that_insists_gets_the_truth_below_its_answer(tmp_path, monkeypatch):
    a, said = _deck_chat(tmp_path, monkeypatch, [_add(1), *[_say("I added slide 7.")] * 4])
    assert "No slide was added to board.pdf." in said and not list(Path(a.root).glob("*.pptx"))


@needs_office
def test_a_slide_added_at_once_or_a_question_costs_nothing_more(tmp_path, monkeypatch):
    a, said = _deck_chat(tmp_path, monkeypatch, [_add(1), _add(2, new=[NEW]), *[_say("Slide 3 is new.")] * 3])
    assert not [n for n in _nudges(a) if "No slide" in n] and "No slide" not in said


def test_a_question_to_the_person_is_not_sent_back(tmp_path, monkeypatch):
    a, said = _deck_chat(tmp_path, monkeypatch, [_add(1), *[_say("Which prices should be on it?")] * 3])
    assert not [n for n in _nudges(a) if "No slide" in n] and "No slide" not in said


# ---------------------------------------------------------------- the line that names the files is not the person's language
@pytest.mark.parametrize("note", [MF.note_lines([], ["/k/data book.pdf"], ""), MF.note_lines(["a.xlsx", "b.pdf"], [], "the project folder"), ""])
def test_a_short_arabic_message_with_files_is_answered_in_arabic(note):
    assert RT.wrong_language([SEE_THIS + note], ARABIC) is None
    assert RT.wrong_language([note], ARABIC) is None                     # files without a word
    assert RT.wrong_language(["What are the prices in this file?" + note], ARABIC) == ("English", "Arabic script")


# ---------------------------------------------------------------- a model that refuses pictures
def _refuses(monkeypatch, code, said):
    calls = []

    def urlopen(req, timeout=0):
        calls.append(1)
        raise urllib.error.HTTPError("http://x", code, "Bad Request", {}, io.BytesIO(said.encode()))
    from meshpool_harness.core import endpoint as EP
    monkeypatch.setattr(EP, "urlopen", urlopen)
    monkeypatch.setattr(VR.time, "sleep", lambda s: None)
    return calls


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "x")
    from meshpool_harness.core import modelcaps as MC
    MC.reset()
    yield tmp_path
    MC.reset()


def test_a_refused_picture_is_remembered_and_said_without_a_class_name(home, monkeypatch):
    from meshpool_harness import providers as PV
    from meshpool_harness.core import modelcaps as MC
    calls = _refuses(monkeypatch, 400, '{"error": {"message": "This model does not support image input."}}')
    with pytest.raises(RuntimeError, match="cannot look at pictures"):
        VR._post({"model": "some-new-model", "messages": []})
    assert len(calls) == 1 and MC.no_vision(PV.key_base(), "some-new-model")


@pytest.mark.parametrize("code, said", [(400, '{"error": {"message": "max_tokens is too large"}}'), (401, "no"), (500, "oops")])
def test_another_failure_marks_no_model_blind(home, monkeypatch, code, said):
    from meshpool_harness import providers as PV
    from meshpool_harness.core import modelcaps as MC
    _refuses(monkeypatch, code, said)
    with pytest.raises(RuntimeError) as e:
        VR._post({"model": "some-new-model", "messages": []})
    assert "Error" not in str(e.value) and not MC.no_vision(PV.key_base(), "some-new-model")


def test_a_page_that_could_not_be_read_is_not_counted_as_read(home, monkeypatch):
    monkeypatch.setenv("MH_SCAN_LOCAL", "0")
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    BF.scan(home / "scan.pdf")

    def fails(body):
        raise RuntimeError("the model could not read the page")
    VR.set_transport(fails)
    try:
        doc = SR.read_pdf(home / "scan.pdf")
    finally:
        VR.set_transport(None)
    assert "could not be read" in SR.markdown(doc.pages[0]) and not [n for n in doc.notes if "meshpool read" in n]


# ---------------------------------------------------------------- view_output on files the person brought
@needs_office
def test_slides_are_shown_under_their_own_number(tmp_path):
    _slides(tmp_path / "plan.pptx", 5, hidden=(2,))
    got = V.render(str(tmp_path / "plan.pptx"), "3", tmp_path / "v")
    assert [label for label, _ in got["shots"]] == ["page 3 of 5"] and "Slide number 3 " in V.texts[got["shots"][0][1]]
    whole = V.render(str(tmp_path / "plan.pptx"), None, tmp_path / "v")
    assert [label for label, _ in whole["shots"]] == [f"page {i} of 5" for i in (1, 3, 4, 5)]
    assert "Slide 2 is hidden in the file and can't be drawn." in whole["notes"]
    assert not V.render(str(tmp_path / "plan.pptx"), "2", tmp_path / "v")["shots"]


@needs_office
def test_a_long_deck_on_sheets_keeps_its_own_numbers_too(tmp_path):
    _slides(tmp_path / "plan.pptx", 11, hidden=(4,))
    got = V.render(str(tmp_path / "plan.pptx"), None, tmp_path / "v")
    words = " ".join(V.texts[f] for _, f in got["shots"])
    assert "page 5 of 11\nSlide number 5 " in words and "page 11 of 11\nSlide number 11 " in words and "Slide number 4 " not in words
    _slides(tmp_path / "all.pptx", 3)
    plain = V.render(str(tmp_path / "all.pptx"), None, tmp_path / "v")
    assert [label for label, _ in plain["shots"]] == [f"page {i} of 3" for i in (1, 2, 3)] and plain["notes"] == ["3 pages in all."]


@pytest.mark.parametrize("degrees", [0, 90, 180, 270])
def test_a_turned_page_is_drawn_upright(tmp_path, degrees):
    from PIL import Image, ImageChops
    BF.turned(tmp_path / "up.pdf", 0)
    BF.turned(tmp_path / "t.pdf", degrees)
    up, got = (Image.open(V.render(str(tmp_path / n), "1", tmp_path / n[:-4])["shots"][0][1]).convert("L") for n in ("up.pdf", "t.pdf"))
    small = [im.resize((120, 170)) for im in (up, got)]
    assert got.width < got.height and max(ImageChops.difference(*small).getdata()) < 90


# ---------------------------------------------------------------- the checks around a deck made from a PDF
def _full_picture(p, *texts, hidden=False):
    """Pages that are one picture from edge to edge, with words over it: (x, y, size, text), one list for each page."""
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(960, 540))
    for words in texts:
        c.drawImage(ImageReader(Image.effect_noise((480, 270), 50).convert("RGB")), 0, 0, 960, 540)
        t = c.beginText()
        t.setTextRenderMode(3 if hidden else 0)
        for x, y, size, text in words:
            t.setFont("Helvetica", size)
            t.setTextOrigin(x, y)
            t.textLine(text)
        c.drawText(t)
        c.showPage()
    c.save()


def test_a_slide_with_a_photo_behind_its_words_is_no_scan(tmp_path):
    from meshpool_harness import pdfpages as PP
    _full_picture(tmp_path / "deck.pdf", [(80, 300, 40, "Our plan for 2026"), (80, 240, 20, "Three new branches")])
    assert [i.kind for i in PP.classify(tmp_path / "deck.pdf")] != ["scan"]
    _full_picture(tmp_path / "scans.pdf", [], [(900, 20, 9, "12345")], [(380, 5, 9, "Received 3 March 2026")])     # nothing, a page number, a stamp
    assert [i.kind for i in PP.classify(tmp_path / "scans.pdf")] == ["scan"] * 3
    _full_picture(tmp_path / "ocr.pdf", [(80, 300, 12, "Cash 2,410 Receivables 5,320"), (80, 240, 12, "Total assets 11,600")], hidden=True)
    assert [i.kind for i in PP.classify(tmp_path / "ocr.pdf")] == ["scan"]


def test_the_card_for_a_pdf_deck_says_that_the_pdf_stays():
    from meshpool_harness.agent import core
    title, lines = core.office_card("mcp__meshpool_office__add_slides", {"deck": "/w/Board pack.pdf"})
    assert title == "Add slides to Board pack.pdf" and "stays as it is" in lines[0] and "Undo" not in lines[0]
    assert "Undo puts the earlier" in core.office_card("mcp__meshpool_office__add_slides", {"deck": "Board pack.pptx"})[1][0]


@needs_office
def test_an_arabic_request_about_an_english_pdf_deck_is_not_the_wrong_language(tmp_path):
    from engines.review import asked_for as AF
    from meshpool_harness import deck_add as DA
    from meshpool_harness import pdf_deck
    BF.deck(tmp_path / "board.pdf")
    pdf_deck.make(tmp_path / "board.pdf", tmp_path / "board.pptx")
    ask = "\u0623\u0636\u0641 \u0634\u0631\u064a\u062d\u0629 \u0639\u0646 \u0627\u0644\u062a\u0633\u0639\u064a\u0631"
    paras = ["Revenue grew 18% to EGP 412m in 2025", "Three branches bring 61% of sales", "Gross margin held at 42% through the year"] * 3
    assert AF._language(ask, paras, tmp_path / "board.pptx"), "a new English file for an Arabic request is still told"
    DA.remember(tmp_path / "board.pptx", "a" * 40)
    assert not AF._language(ask, paras, tmp_path / "board.pptx")


@needs_office
def test_a_plain_conversion_has_nothing_past_the_edge(tmp_path):
    from meshpool_harness import pdf_deck
    from meshpool_harness.agent import core
    BF.look_pdf(tmp_path / "board.pdf", "light")
    pdf_deck.make(tmp_path / "board.pdf", tmp_path / "board.pptx")
    assert core._off_slide_miss(tmp_path, 0) == ""


# ---------------------------------------------------------------- what is promised about a changed file
def test_undo_is_promised_only_where_it_works(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path / "work"), raising=False)
    monkeypatch.setattr(O._CALL, "asked", None, raising=False)
    kept = tmp_path / "home" / "runs" / "_uploads" / "chat-a1"
    for folder in (tmp_path / "work", kept):
        folder.mkdir(parents=True)
        BF.plain_book(folder / "book.xlsx")
    step = [{"op": "set_cell", "cell": "A1", "value": "Costs"}]
    here = str(O.edit_office_file(str(tmp_path / "work" / "book.xlsx"), step, in_place=True))
    there = str(O.edit_office_file(str(kept / "book.xlsx"), step, in_place=True))
    assert "Undo in meshpool takes this change back" in here
    assert "Changed" in there and "Undo does not cover it" in there and "takes this change back" not in there


# ---------------------------------------------------------------- the picture behind a deck's slides
def _with_picture(p, pages, same=True):
    """A PDF whose pages each lie on a full-page picture: pages = the lines of text written over it."""
    import io

    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(960, 540))
    for i, lines in enumerate(pages):
        im = Image.new("RGB", (1280, 720), "#eef3f8")
        ImageDraw.Draw(im).text((90, 90), "Template" if same else f"Balance sheet {i}: 412 380 118", fill="#224466")
        im.save(raw := io.BytesIO(), "PNG")
        c.drawImage(ImageReader(raw), 0, 0, 960, 540)
        for k, line in enumerate(lines):
            c.drawString(90, 400 - 40 * k, line)
        c.showPage()
    c.save()
    return p


SLIDE = ["Revenue grew 18% to EGP 412m", "Three branches opened in Cairo", "Costs grew slower than sales"]


def test_the_picture_behind_the_slides_is_no_page_to_be_read_as_a_scan(tmp_path):
    from meshpool_harness import pdfpages as PP
    infos = PP.classify(_with_picture(tmp_path / "deck.pdf", [SLIDE, SLIDE[::-1], ["Thank you"], []]))
    assert [i.kind for i in infos] == ["text", "text", "text", "blank"] and not any(i.has_pictures for i in infos)


def test_a_scan_stays_a_scan_also_twice_in_one_file_or_beside_slides(tmp_path):
    from meshpool_harness import pdfpages as PP
    assert [i.kind for i in PP.classify(_with_picture(tmp_path / "twice.pdf", [[], []]))] == ["scan", "scan"]
    assert [i.kind for i in PP.classify(_with_picture(tmp_path / "scan.pdf", [[], ["Page 2"]], same=False))] == ["scan", "scan"]
    one = PP.classify(_with_picture(tmp_path / "own.pdf", [SLIDE, SLIDE], same=False))
    assert all(i.has_pictures for i in one), "a picture of one page may hold a table: it is still looked at"


def _pictures_on_text(p, *pages):
    """Pages of text with one picture on each: (picture, x, y, width, height, words over it)."""
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(p), pagesize=(960, 540))
    for im, x, y, w, h, over in pages:
        c.drawImage(ImageReader(im), x, y, w, h)
        c.setFont("Helvetica", 20)
        c.drawString(x + 30, y + h / 2, over)
        for i in range(4):
            c.drawString(60, 150 - 30 * i, "Output rose in every month of the year")
        c.showPage()
    c.save()


def _table_picture():
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (900, 400), "white")
    d = ImageDraw.Draw(im)
    for r in range(9):
        d.text((40, 20 + 40 * r), f"Line {r}     {1200 + 17 * r}     {980 + 31 * r}", fill="black", font_size=24)
    return im


def test_a_band_a_shadow_or_a_photo_behind_words_is_no_scanned_page_and_a_table_is(tmp_path):
    """Two slides with a shaded band behind the title were sent to the model as "one scanned page" each, for nothing."""
    from PIL import Image

    from meshpool_harness import pdfpages as PP
    band = Image.new("RGB", (1500, 160), (83, 83, 83))
    shade = Image.linear_gradient("L").resize((1200, 300)).convert("RGB")
    _pictures_on_text(tmp_path / "deck.pdf", (band, 0, 440, 960, 90, "Plant review 2026"), (shade, 0, 300, 960, 200, "Energy cost"),
                      (BF._photo(900, 500), 0, 300, 700, 230, "Our new site"))
    assert [i.has_pictures for i in PP.classify(tmp_path / "deck.pdf")] == [False] * 3
    table = _table_picture()
    _pictures_on_text(tmp_path / "report.pdf", (table, 60, 200, 700, 310, ""), (table, 60, 200, 700, 310, "Table 4"), (BF._photo(900, 500), 60, 200, 700, 310, ""))
    assert [i.has_pictures for i in PP.classify(tmp_path / "report.pdf")] == [True] * 3, "a table as a picture is still read"


# ---------------------------------------------------------------- scans with a stamp, and photographed pages with a caption
def _printed_page(lamp: bool, noise: int):
    import io

    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    im = Image.new("L", (1240, 1754), 255)
    d, f = ImageDraw.Draw(im), ImageFont.load_default(28)
    for i in range(32):
        d.text((100, 170 + i * 46), ("Cash", "Receivables", "Fixed assets", "Payables")[i % 4], font=f, fill=30)
        d.text((900, 170 + i * 46), f"{1200 + 331 * i:,}", font=f, fill=30)
    a = np.asarray(im).astype(float)
    if lamp:
        y, x = np.mgrid[0:1754, 0:1240]
        a *= 0.35 + 0.65 * (0.55 * x / 1240 + 0.45 * y / 1754)
    a += np.random.default_rng(1).normal(0, noise, a.shape)
    out = io.BytesIO()
    Image.fromarray(a.clip(0, 255).astype("uint8")).convert("RGB").save(out, "JPEG", quality=85)
    out.seek(0)
    return ImageReader(out)


@pytest.mark.parametrize("lamp, noise", [(False, 2), (True, 4), (False, 25)])
@pytest.mark.parametrize("stamp", ["", "Exhibit 4, page 1 of 1"])
def test_a_scan_with_a_stamp_on_it_is_a_scan_for_the_person_too(tmp_path, lamp, noise, stamp):
    from reportlab.pdfgen import canvas

    from meshpool_harness import docread_more as M
    c = canvas.Canvas(str(tmp_path / "scan.pdf"), pagesize=(595, 842))
    c.drawImage(_printed_page(lamp, noise), 0, 0, 595, 842)
    c.setFont("Helvetica", 10)
    c.drawString(430, 815, stamp)
    c.save()
    said = " ".join(map(str, M.for_person(tmp_path / "scan.pdf", False)))
    assert "has scanned pages" in said and not M.for_person(tmp_path / "scan.pdf", True)


def test_a_deck_with_a_template_picture_and_few_words_is_no_scan_for_the_person(tmp_path):
    from reportlab.pdfgen import canvas

    from meshpool_harness import docread_more as M
    c = canvas.Canvas(str(tmp_path / "deck.pdf"), pagesize=(595, 842))
    back = _printed_page(False, 2)
    for i in range(6):
        c.drawImage(back, 0, 0, 595, 842)
        c.setFont("Helvetica", 24)
        for k, text in enumerate(("Pricing", "Two plans", "Basic and Pro") if i % 2 else ("Section",)):
            c.drawString(60, 600 - 60 * k, text)
        c.showPage()
    c.save()
    assert not M.for_person(tmp_path / "deck.pdf", False)


@pytest.mark.parametrize("lamp, noise", [(False, 2), (True, 4)])
@pytest.mark.parametrize("lines", [0, 1, 2])
def test_a_caption_on_a_photographed_page_does_not_make_it_a_backdrop(tmp_path, lamp, noise, lines):
    from reportlab.pdfgen import canvas

    from meshpool_harness import pdfpages as PP
    c = canvas.Canvas(str(tmp_path / "note.pdf"), pagesize=(595, 842))
    c.setFont("Helvetica", 11)
    for i in range(14):
        c.drawString(60, 790 - i * 16, "The balance sheet below was photographed at the site visit, and it is the only copy that is left.")
    c.drawImage(_printed_page(lamp, noise), 100, 60, 350, 495)
    for i in range(lines):
        c.drawString(120, 90 - 20 * i, "Photo 3: signed balance sheet, Tanta plant")
    c.save()
    assert [(x.kind, len(x.images)) for x in PP.classify(tmp_path / "note.pdf")] == [("text", 1)]
