"""Charts drawn with lines and bars are found on a PDF page, whatever program drew them, and a page of text with rules,
marks, boxes or a letterhead is no figure: counting drawing commands missed the first and took the second for a chart."""
from __future__ import annotations

import math
import random
import time

import pytest

from meshpool_harness import docfigures as DF

A4 = (595, 842)
WORDS = "The Supplier delivers the goods to the warehouse named in Schedule 1 within ten working days"


def _words(c, top=300, n=12):
    c.setFillColorRGB(0, 0, 0)
    c.setFont("Times-Roman", 11)
    for i in range(n):
        c.drawString(60, top - i * 16, WORDS[:88 - (i % 5) * 9])


def _axis(c):
    c.line(100, 450, 500, 450)
    c.line(100, 450, 100, 700)


def _poly(c, points, **kw):
    p = c.beginPath()
    p.moveTo(*points[0])
    for q in points[1:]:
        p.lineTo(*q)
    c.drawPath(p, **kw)


# ---------------------------------------------------------------- charts
def columns(c):
    for i, v in enumerate((60, 140, 90, 200)):
        c.rect(120 + i * 90, 450, 50, v, stroke=0, fill=1)


def two_columns(c):                                         # this year and last year
    _axis(c)
    c.rect(150, 450, 90, 120, stroke=0, fill=1)
    c.rect(320, 450, 90, 210, stroke=0, fill=1)


def lying_bars(c):
    for i, v in enumerate((60, 240, 130, 310, 180)):
        c.rect(120, 460 + i * 40, v, 22, stroke=0, fill=1)


def one_path(c):                                            # all bars of a series in one drawing command, as Excel does
    p = c.beginPath()
    for i, v in enumerate((60, 140, 90, 200)):
        p.rect(120 + i * 90, 450, 50, v)
    c.drawPath(p, stroke=0, fill=1)


def line(c):
    _axis(c)
    _poly(c, [(110 + i * 45, 480 + (i * 53) % 170) for i in range(9)])


def steps(c):
    _axis(c)
    pts = []
    for i in range(8):
        y = 470 + (i * 61) % 180
        pts += [(110 + i * 45, y), (155 + i * 45, y)]
    _poly(c, pts)


def pie(c):
    at = 0
    for i, part in enumerate((140, 100, 80, 40)):
        c.setFillGray(.2 + i * .2)
        c.wedge(200, 450, 400, 650, at, part, fill=1)
        at += part


def scatter(c):
    _axis(c)
    r = random.Random(3)
    for _ in range(30):
        c.circle(110 + r.random() * 370, 460 + r.random() * 220, 4, fill=1)


def waterfall(c):
    at = 450
    for i, v in enumerate((150, 60, -40, 50, -90)):
        c.rect(110 + i * 80, min(at, at + v), 50, abs(v), stroke=0, fill=1)
        at += v


# ---------------------------------------------------------------- right pages
def marked_lines(c):
    c.setFont("Times-Roman", 11)
    for i in range(12):
        s = WORDS[:72 - (i * 7) % 40]
        c.setFillColorRGB(1, 1, 0)
        c.rect(60, 737 - i * 16, c.stringWidth(s, "Times-Roman", 11), 13, stroke=0, fill=1)
        c.setFillColorRGB(0, 0, 0)
        c.drawString(60, 740 - i * 16, s)


def blacked_out(c):
    _words(c, 760, 30)
    for i in range(7):
        c.rect(60 + i * 17, 720 - i * 48, 60 + (i * 31) % 140, 12, stroke=0, fill=1)


def signatures(c):
    r = random.Random(4)
    for k in range(2):
        c.line(60 + k * 260, 400, 260 + k * 260, 400)
        p = c.beginPath()
        p.moveTo(70 + k * 260, 410)
        for _ in range(14):
            p.curveTo(*[v for _ in range(3) for v in (70 + k * 260 + r.random() * 150, 400 + r.random() * 45)])
        c.drawPath(p)


def merged_table(c):
    y = 740
    for r in range(12):
        h, x = 18 + (r % 4) * 11, 40
        y -= h
        for w in (120, 80, 80, 120) if r % 5 else (200, 200):
            c.setFillColorRGB(.8, .8, 1)
            c.rect(x, y, w, h, stroke=1, fill=1)
            c.setFillColorRGB(0, 0, 0)
            c.drawString(x + 4, y + 5, str(r * w))
            x += w


def three_offers(c):
    for i, h in enumerate((200, 260, 320)):
        c.setFillColorRGB(.9, .95, 1)
        c.rect(50 + i * 170, 700 - h, 155, h, stroke=0, fill=1)
        c.setFillColorRGB(0, 0, 0)
        c.drawString(60 + i * 170, 680, "Basic offer, one year")


def change_bars(c):
    _words(c, 760, 30)
    for y, h in ((700, 30), (600, 60), (480, 16), (380, 90)):
        c.rect(48, y, 4, h, stroke=0, fill=1)


def struck_out(c):
    _words(c, 760, 30)
    for i in range(9):
        c.line(60, 763 - i * 48, 60 + (200 + i * 37) % 430, 763 - i * 48)


def _pdf(path, draw, pages=1):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=A4)
    for _ in range(pages):
        c.setFont("Times-Bold", 13)
        c.drawString(60, 800, "Results of the year")
        draw(c)
        _words(c)
        c.showPage()
    c.save()
    return path


@pytest.mark.parametrize("draw", [columns, two_columns, lying_bars, one_path, line, steps, pie, scatter, waterfall], ids=lambda f: f.__name__)
def test_a_drawn_chart_is_found(tmp_path, draw):
    got = DF.figures(_pdf(tmp_path / "r.pdf", draw))
    assert [(f["page"], f["head"]) for f in got] == [(1, "Results of the year")] and "drawing" in got[0]["what"]


@pytest.mark.parametrize("draw", [marked_lines, blacked_out, signatures, merged_table, three_offers, change_bars, struck_out],
                         ids=lambda f: f.__name__)
def test_a_page_of_text_is_no_figure(tmp_path, draw):
    assert DF.figures(_pdf(tmp_path / "r.pdf", draw)) == []


def test_a_letterhead_on_every_page_is_no_figure(tmp_path):
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    logo = ImageReader(Image.effect_noise((600, 220), 60).convert("RGB"))

    def paper(c):
        p = c.beginPath()
        p.moveTo(0, 0)
        p.lineTo(0, 120)
        for i in range(60):
            p.curveTo(i * 10 + 3, 120 + 20 * math.sin(i), i * 10 + 6, 120 - 20 * math.sin(i), i * 10 + 10, 120)
        p.lineTo(595, 0)
        c.setFillColorRGB(.8, .9, 1)
        c.drawPath(p, stroke=0, fill=1)
        c.drawImage(logo, 50, 740, 200, 70)
    assert DF.figures(_pdf(tmp_path / "r.pdf", paper, 5)) == []


def test_a_map_of_a_hundred_thousand_points_does_not_hold_the_message_up(tmp_path):
    def coast(c):
        for k in range(100):
            _poly(c, [(100 + i * .4, 500 + k + 40 * math.sin(i / 9 + k)) for i in range(1000)])
    p, t = _pdf(tmp_path / "map.pdf", coast), time.monotonic()
    DF.figures(p)
    assert time.monotonic() - t < 5


def test_a_chart_word_draws_itself_is_named(tmp_path):
    """Word keeps its own charts apart from pictures, and the text of the file has nothing of them."""
    import docx
    from docx.oxml import parse_xml
    d = docx.Document()
    d.add_heading("Sales by branch", 1)
    d.add_paragraph("Cairo leads.").add_run()._r.append(parse_xml(
        '<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:a="http://schemas.openxmlformats.org/'
        'drawingml/2006/main" xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"><a:graphic><a:graphicData>'
        '<c:chart/></a:graphicData></a:graphic></w:drawing>'))
    d.save(str(tmp_path / "r.docx"))
    got = DF.figures(tmp_path / "r.docx")
    assert [(f["what"], f["head"]) for f in got] == [("a chart", "Sales by branch")]
