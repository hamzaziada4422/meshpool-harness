"""The pages of a deck go with the message, to a model that can see: what the request holds, how big it is, what is said
about the rest, and what a model that can't see gets."""
from __future__ import annotations

import base64
import io
import json
import re
import shutil

import pytest

from meshpool_harness import docfigures as DF
from meshpool_harness.agent import core as A
from tests import bring_files as BF
from tests.test_daniel018_r2 import _images, _post_agent, _text

BIG = 3_000_000                                             # agent/core.py MH_BIG_REQUEST: above it a request is too big

office = pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice is not installed here")


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")


def _with(folder, words, *names):
    return f"{words}\n\nAttached files (in this chat's folder): {', '.join(str(folder / n) for n in names)}"


def _labels(msgs) -> list[str]:
    return [str(p["text"]).rstrip(":") for m in msgs if isinstance(m.get("content"), list) for p, q in zip(m["content"], m["content"][1:])
            if q.get("type") == "image_url"]


def _pictures(msgs) -> list:
    from PIL import Image
    return [Image.open(io.BytesIO(base64.b64decode(p["image_url"]["url"].partition("base64,")[2]))) for m in msgs
            if isinstance(m.get("content"), list) for p in m["content"] if p.get("type") == "image_url"]


def _photo(side=(1600, 1200)) -> dict:
    from PIL import Image
    b = io.BytesIO()
    Image.effect_noise((40, 30), 60).resize(side, Image.BICUBIC).convert("RGB").save(b, "JPEG", quality=80)
    return {"name": "site.jpg", "mime": "image/jpeg", "data": base64.b64encode(b.getvalue()).decode()}


def _slides(path, n=11, hidden=()):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    for i in range(1, n + 1):
        s = p.slides.add_slide(p.slide_layouts[5])
        s.shapes.title.text = f"Slide number {i} of the plan"
        c = CategoryChartData()
        c.categories = ["2023", "2024", "2025"]
        c.add_series("Sales", (i, i + 2, i + 5))
        s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(10), Inches(5), c)
        if i in hidden:
            s._element.set("show", "0")
    p.save(str(path))


# ---------------------------------------------------------------- the request
def test_the_request_holds_the_pages_of_the_deck_and_says_how_many(tmp_path):
    BF.deck(tmp_path / "board.pdf")
    a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 3)
    a.send(_with(tmp_path, "What do you think of this?", "board.pdf"))
    msgs = seen[0]["messages"]
    assert "6 of 6 pages shown" in _text(msgs) and _images(msgs) == 6 and _labels(msgs)[-6:] == [f"board.pdf, page {i}" for i in range(1, 7)]
    assert all(im.width > im.height and im.width >= 1000 for im in _pictures(msgs))


def test_200_pages_stay_under_the_limit_and_the_named_page_is_large(tmp_path, monkeypatch):
    BF.deck(tmp_path / "board.pdf", 200)
    a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 5)
    monkeypatch.setattr(A.Agent, "_offered_tool", lambda self, name: f"mcp__meshpool-x__{name}")
    a.send(_with(tmp_path, "What does page 150 say?", "board.pdf"))
    msgs = seen[0]["messages"]
    size = len(json.dumps(seen[0]))
    assert size < BIG, size
    assert "29 of 200 pages shown: board.pdf, pages 1 to 28 and 150" in _text(msgs) and _images(msgs) == 8
    assert 'call view_output or read_document on it with pages, for example "29-36"' in _text(msgs)
    assert _labels(msgs)[:2] == ["board.pdf, page 150", "board.pdf, pages 1 to 4"]
    monkeypatch.setattr(A.Agent, "_offered_tool", lambda self, name: "")       # a chat without these tools hears of none
    a.messages.clear()
    a.send(_with(tmp_path, "What does it say?", "board.pdf"))
    assert "view_output" not in _text(a.messages) and "Say which pages you did not see" in _text(a.messages)


def test_twelve_files_stay_under_the_limit(tmp_path):
    names = [f"deck {i}.pdf" for i in range(12)]
    for i, n in enumerate(names):
        BF.deck(tmp_path / n, 6 + 4 * i)
    a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 3)
    a.send(_with(tmp_path, "Compare these", *names))
    msgs = seen[0]["messages"]
    assert len(json.dumps(seen[0])) < BIG and 0 < _images(msgs) <= 8
    assert "6 of 6 pages shown: deck 0.pdf" in _text(msgs) and "10 of 10 pages shown: deck 1.pdf" in _text(msgs)
    assert "Not read yet: deck 2.pdf" in _text(msgs)


def test_pages_that_are_photos_stay_under_the_limit_too(tmp_path):
    """Slides of full-page photographs: the heaviest a deck can be."""
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "photos.pdf"), pagesize=(960, 540))
    for i in range(12):
        c.drawImage(ImageReader(Image.effect_noise((1200, 675), 60 + i).convert("RGB")), 0, 0, 960, 540)
        c.setFont("Helvetica", 30)
        c.drawString(40, 480, f"Site {i + 1}")
        c.showPage()
    c.save()
    a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 3)
    a.send(_with(tmp_path, "Which site looks best?", "photos.pdf"))
    n = int(re.search(r"(\d+) of 12 pages shown", _text(seen[0]["messages"]))[1])       # fewer on a slow computer: the rest is named
    assert _images(seen[0]["messages"]) >= 1 and n >= 4 and len(json.dumps(seen[0])) < BIG


def test_the_persons_own_pictures_come_first(tmp_path):
    BF.deck(tmp_path / "board.pdf", 20)
    a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 3)
    a.send(_with(tmp_path, "Does the photo fit the deck?", "board.pdf"), images=[_photo() for _ in range(6)])
    msgs = seen[0]["messages"]
    assert _images(msgs) == 8 and sum(im.size == (1600, 1200) for im in _pictures(msgs)) == 6
    assert "8 of 20 pages shown" in _text(msgs)              # two places left: four pages on each


def test_a_model_that_cannot_see_is_told_plainly(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_VISION", "0")
    for n in (6, 200):
        BF.deck(tmp_path / f"board {n}.pdf", n)
        a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 3)
        a.send(_with(tmp_path, "What do you think of this?", f"board {n}.pdf"))
        said = _text(seen[0]["messages"])
        assert _images(seen[0]["messages"]) == 0 and "pages shown" not in said and "view_output" not in said.split(" is a deck of ")[-1]
        assert f"board {n}.pdf is a deck of {n} pages. This model can't look at pictures" in said


def test_a_model_known_to_take_text_only_is_not_sent_pictures_first(tmp_path, monkeypatch):
    """They were sent, refused by the service, and the words "6 of 6 pages shown" stayed in the chat."""
    from meshpool_harness.core import modelcaps as MC
    BF.deck(tmp_path / "board.pdf")
    a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 3)
    monkeypatch.setattr(MC, "vision_ok", lambda base, model: False)
    a.send(_with(tmp_path, "What do you think of this?", "board.pdf"))
    assert _images(seen[0]["messages"]) == 0 and "This model can't look at pictures" in _text(seen[0]["messages"])


def test_a_busy_model_service_gets_the_same_pages_again(tmp_path, monkeypatch):
    BF.deck(tmp_path / "board.pdf")
    a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 3)
    good, tries = a._post, []

    def busy(base, key, body, stream):
        tries.append(_images(body["messages"]))
        if len(tries) < 3:
            raise RuntimeError("HTTP 429: slow down")
        return good(base, key, body, stream)
    a._post = busy
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    a.send(_with(tmp_path, "What do you think of this?", "board.pdf"))
    assert tries[:3] == [6, 6, 6]


# ---------------------------------------------------------------- other decks, and files that are none
@office
def test_a_powerpoint_file_shows_its_slides_by_their_own_numbers(tmp_path):
    """LibreOffice leaves a hidden slide out of the PDF, so every slide after it was shown under the number before its own."""
    _slides(tmp_path / "plan.pptx", 5, hidden=(2,))
    a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 3)
    a.send(_with(tmp_path, "Is slide 3 clear?", "plan.pptx"))
    msgs = seen[0]["messages"]
    assert "4 of 5 slides shown: plan.pptx, slides 1 and 3 to 5" in _text(msgs) and "Slide 2 is hidden in the file" in _text(msgs)
    note = DF.deck_note("plan.pptx", DF.Shown([1], [1], 5, [2]))
    assert "view_output" not in note and "read_document" in note            # it counts the slides that are drawn
    alone = {im["page"]: im["data"] for im in DF.page_images(tmp_path / "plan.pptx", [{"page": n} for n in (2, 3)])}
    assert list(alone) == [3]


def test_other_decks_are_shown_too(tmp_path):
    from pypdf import PdfReader, PdfWriter
    BF.deck(tmp_path / "old.pdf", 3, size=(720, 540))                         # 4:3
    BF.deck(tmp_path / "wide.pdf", 3)
    w = PdfWriter(clone_from=PdfReader(str(tmp_path / "wide.pdf")))
    for p in w.pages:
        p.rotate(90)
    w.write(str(tmp_path / "side.pdf"))
    (tmp_path / "named.docx").write_bytes((tmp_path / "wide.pdf").read_bytes())   # a PDF under another name
    for name in ("old.pdf", "side.pdf", "named.docx"):
        got = DF.deck_pictures(tmp_path / name)
        assert DF.is_deck(tmp_path / name) and got.pages == [1, 2, 3] == [im["page"] for im in got.images], name


@pytest.mark.parametrize("make", [BF.contract, BF.ruled_report, BF.searchable_scan], ids=["contract", "ruled report", "searchable scan"])
def test_a_right_file_brings_no_picture_and_no_word_about_pages(tmp_path, make):
    make(tmp_path / "r.pdf")
    a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 3)
    a.send(_with(tmp_path, "What is this about?", "r.pdf"))
    said = _text(seen[0]["messages"][-1:])
    assert _images(seen[0]["messages"]) == 0 and "shown" not in said and "[Figures]" not in said and "is a deck" not in said


# ---------------------------------------------------------------- upright
@pytest.mark.parametrize("degrees", [90, 180, 270])
def test_words_drawn_sideways_are_shown_upright(tmp_path, degrees):
    """No mark says that the page is turned: its letters do."""
    from PIL import ImageChops, ImageStat
    from pypdf import PdfReader, PdfWriter, Transformation
    BF.deck(tmp_path / "deck.pdf", 1)
    page = PdfReader(str(tmp_path / "deck.pdf")).pages[0]
    w, h = float(page.mediabox.width), float(page.mediabox.height)
    out = PdfWriter()
    to = out.add_blank_page(*((w, h) if degrees == 180 else (h, w)))
    to.merge_transformed_page(page, Transformation().rotate(degrees).translate(*{90: (h, 0), 180: (w, h), 270: (0, w)}[degrees]))
    out.write(str(tmp_path / "side.pdf"))
    marked = PdfWriter(clone_from=PdfReader(str(tmp_path / "side.pdf")))
    marked.pages[0].rotate(degrees)                                           # the mark and the letters agree, or cancel out
    marked.write(str(tmp_path / "both.pdf"))
    want = DF._render_pdf(tmp_path / "deck.pdf", [1], 400)[1]
    from PIL import Image
    want = Image.open(io.BytesIO(want)).convert("L")
    for name in ("side.pdf", "both.pdf"):
        got = Image.open(io.BytesIO(DF._render_pdf(tmp_path / name, [1], 400)[1])).convert("L")
        assert got.size[0] > got.size[1] and ImageStat.Stat(ImageChops.difference(want.resize((96, 54)), got.resize((96, 54)))).mean[0] < 3, name


def test_a_page_with_a_sideways_axis_title_is_left_as_it_is(tmp_path):
    from PIL import Image
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "r.pdf"), pagesize=(595, 842))
    c.drawString(60, 780, "Sales by branch over the last five years")
    c.rotate(90)
    c.drawString(300, -40, "EGP million, at prices of 2025, all branches")
    c.save()
    im = Image.open(io.BytesIO(DF._render_pdf(tmp_path / "r.pdf", [1], 400)[1]))
    assert im.height > im.width


# ---------------------------------------------------------------- not twice
def _read(path, pages=None, i=1):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
        "name": "mcp__meshpool-office__read_document", "arguments": json.dumps({"path": str(path)} | ({"pages": pages} if pages else {}))}}]}


def _reading(monkeypatch):
    from meshpool_harness import docread

    def tool(self, c, g, cut=False):
        args = json.loads(c["function"]["arguments"])
        return docread.extract(args["path"], pages=args.get("pages"))
    monkeypatch.setattr(A.Agent, "_guarded_tool", tool)


def test_a_page_sent_with_the_message_is_not_sent_again_by_a_read(tmp_path, monkeypatch):
    _reading(monkeypatch)
    p = tmp_path / "board.pdf"
    BF.deck(p)
    a, seen = _post_agent(tmp_path, [_read(p), *[{"content": "ok"}] * 3])
    a.send(_with(tmp_path, "What do you think of this?", "board.pdf"))
    assert [_images(s["messages"]) for s in seen] == [6, 6] and "Image returned by" not in _text(seen[1]["messages"])


def test_a_read_of_the_other_pages_shows_them(tmp_path, monkeypatch):
    _reading(monkeypatch)
    p = tmp_path / "board.pdf"
    BF.deck(p, 60)
    a, seen = _post_agent(tmp_path, [_read(p, "31-36"), *[{"content": "ok"}] * 3])
    a.send(_with(tmp_path, "What do you think of this?", "board.pdf"))
    assert "32 of 60 pages shown" in _text(seen[0]["messages"])
    new = [x for x in _labels(seen[1]["messages"]) if x not in _labels(seen[0]["messages"])]
    assert new[0].startswith("[4 of 60 pages shown now: 33 to 36]")
    assert [x.split("\n")[-1] for x in new] == [f"board.pdf, page {i}" for i in range(33, 37)]


@office
def test_a_word_file_does_not_send_the_same_page_twice(tmp_path, monkeypatch):
    """And a page that is only a picture was "could not be drawn": it was taken for a scan."""
    import docx
    from PIL import Image
    Image.effect_noise((600, 400), 50).convert("RGB").save(tmp_path / "c.png")
    d = docx.Document()
    d.add_picture(str(tmp_path / "c.png"))
    d.save(str(tmp_path / "r.docx"))
    _reading(monkeypatch)
    a, seen = _post_agent(tmp_path, [_read(tmp_path / "r.docx"), *[{"content": "ok"}] * 3])
    a.send(_with(tmp_path, "What is this?", "r.docx"))
    assert [_images(s["messages"]) for s in seen[:2]] == [1, 1]


def test_a_changed_file_is_shown_again(tmp_path, monkeypatch):
    import os
    _reading(monkeypatch)
    p = tmp_path / "board.pdf"
    BF.deck(p, 3)
    a, _ = _post_agent(tmp_path, [{"content": "ok"}] * 3)
    a.send(_with(tmp_path, "What do you think of this?", "board.pdf"))
    BF.deck(p, 4)
    os.utime(p, ns=(p.stat().st_atime_ns, p.stat().st_mtime_ns + 10**9))
    again, seen = _post_agent(tmp_path, [_read(p), *[{"content": "ok"}] * 3])
    a._post = again._post
    a.send("I changed it, read it again")
    assert _labels(seen[1]["messages"])[-4:] == [f"board.pdf, page {i}" for i in range(1, 5)]


def test_two_decks_read_in_one_step_bring_only_what_is_kept(tmp_path, monkeypatch):
    """The last four pictures of a step are attached: the others were counted as seen."""
    _reading(monkeypatch)
    for n in ("one", "two"):
        BF.deck(tmp_path / f"{n}.pdf", 3)
    both = _read(tmp_path / "one.pdf")
    both["tool_calls"] += _read(tmp_path / "two.pdf", i=2)["tool_calls"]
    a, seen = _post_agent(tmp_path, [both, *[{"content": "ok"}] * 3])
    a.send("Compare the two decks here")
    assert _images(seen[1]["messages"]) == 4 and len(_labels(seen[1]["messages"])) == 4
    assert a._pages_seen(tmp_path / "one.pdf") == {1, 2, 3}


def test_a_question_about_a_chart_the_model_has_is_answered_from_the_picture(tmp_path):
    BF.deck(tmp_path / "board.pdf")
    a, seen = _post_agent(tmp_path, [{"content": "ok"}] * 5)
    a.send(_with(tmp_path, "What do you think of this?", "board.pdf"))
    a.send("What does the chart on page 2 show?")
    assert _images(seen[-1]["messages"]) == 6 and "You have the pictures of board.pdf from earlier" in _text(a.messages)


@pytest.mark.parametrize("words,want", [("What does slide 12 say?", [12]), ("pages 3 to 5 please", [3, 4, 5]), ("ماذا تقول الشريحة ٤؟", [4]),
                                        ("الصفحات 2 و 7", [2, 7]), ("Make it 12 slides", []), ("page de garde", [])])
def test_the_pages_a_message_names(words, want):
    assert DF._named_pages(words) == want
