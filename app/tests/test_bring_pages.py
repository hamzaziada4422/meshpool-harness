"""A model that can see is shown the pages of a deck, not only pages with a picture on them: a finance deck in PDF, all its
charts drawn as lines and bars, got no page at all. A report's text pages are not pictures, and a model that can't see
gets none."""
from __future__ import annotations

import base64
import io
import re

import pytest

from tests import bring_files as BF
from meshpool_harness import attach_notes as AN
from meshpool_harness import docfigures as DF

LIMIT = 2_000_000                                           # characters of pictures in one message


def _ask(folder, *names, see=True):
    text = f"What do you think of these?\n\nAttached files (in this chat's folder): {', '.join(str(folder / n) for n in names)}"
    return DF.for_attachments(folder, text, see)


def _img(im):
    from PIL import Image
    return Image.open(io.BytesIO(base64.b64decode(im["data"]))).convert("L")


def _far(a, b) -> float:
    """How far two pictures are apart, 0 to 255, after making both small."""
    from PIL import ImageChops, ImageStat
    size = (96, 54)
    return ImageStat.Stat(ImageChops.difference(a.resize(size), b.resize(size))).mean[0]


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")


def test_the_pages_of_a_deck_with_drawn_charts_are_shown(tmp_path):
    BF.deck(tmp_path / "deck.pdf")
    note, images = _ask(tmp_path, "deck.pdf")
    assert [im["page"] for im in images] == [1, 2, 3, 4, 5, 6]
    assert re.search(r"6 of (?:its |the )?6 pages", note), note[-600:]


def test_a_long_deck_stays_within_the_limit_and_says_how_to_see_the_rest(tmp_path):
    BF.deck(tmp_path / "deck.pdf", 200)
    note, images = _ask(tmp_path, "deck.pdf")
    shown = sum(len(im["pages"]) for im in images)          # four pages on a picture of a long deck
    assert 0 < len(images) <= 8 < shown < 200 and sum(len(im["data"]) for im in images) < LIMIT
    assert re.search(rf"{shown} of (?:its |the )?200 pages", note) and re.search(r"read_document|view_output", note), note[-600:]


def test_a_model_that_cannot_see_gets_no_picture_and_is_told(tmp_path):
    BF.deck(tmp_path / "deck.pdf")
    note, images = _ask(tmp_path, "deck.pdf", see=False)
    assert images == [] and "Gross margin held at 42%" in note and not re.search(r"\d+ of (?:its |the )?6 pages (?:are )?shown", note)


@pytest.mark.parametrize("make", [BF.contract, BF.ruled_report, BF.searchable_scan], ids=["contract", "ruled report", "searchable scan"])
def test_a_text_report_has_no_figures_and_no_pages_are_sent(tmp_path, make):
    make(tmp_path / "r.pdf")
    note, images = _ask(tmp_path, "r.pdf")
    assert DF.figures(tmp_path / "r.pdf") == [] and images == [] and "[Figures]" not in note


def test_an_upside_down_page_is_shown_upright(tmp_path):
    from pypdf import PdfReader, PdfWriter
    BF.deck(tmp_path / "deck.pdf", 2)
    w = PdfWriter(clone_from=PdfReader(str(tmp_path / "deck.pdf")))
    for pg in w.pages:
        pg.rotate(180)
    w.write(str(tmp_path / "over.pdf"))
    want = DF.page_images(tmp_path / "deck.pdf", [{"page": 1}])[0]
    got = DF.page_images(tmp_path / "over.pdf", [{"page": 1}])[0]
    assert _far(_img(want), _img(got)) < 3 < _far(_img(want), _img(want).rotate(180))


@pytest.mark.parametrize("mark,turn", [(1, 0), (3, 180), (6, 270), (8, 90)])
def test_a_photo_is_turned_by_its_own_mark(mark, turn):
    """The camera saves the picture as it was held and a mark that says how to turn it: models read the pixels only."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (400, 300), "white")
    ImageDraw.Draw(im).rectangle([0, 0, 90, 60], fill="black")
    ex, b = im.getexif(), io.BytesIO()
    ex[274] = mark
    im.save(b, "JPEG", exif=ex)
    got = AN.shown_image("IMG_1.jpg", b.getvalue())
    out = Image.open(io.BytesIO(base64.b64decode(got["data"])))
    assert _far(out.convert("L"), im.convert("L").rotate(turn, expand=True)) < 3 and out.getexif().get(274, 1) == 1


def test_view_output_is_offered_for_files_the_person_brought():
    from meshpool_harness.agent import browser_mcp_server as B
    said = B.TOOLS["view_output"].description
    assert "you made" not in said.split(":")[0] or re.search(r"\b(?:sent|brought|attached|gave)\b", said), said
