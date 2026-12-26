"""A deck somebody else works on: a box and a picture added by hand, a title with two looks, notes, a covenant table, and a
chart whose own workbook holds formulas and a second sheet. One thing is asked for and that is all that changes: compared
part by part. English, French and Arabic; invented companies."""
from __future__ import annotations

import io

import openpyxl
import pytest
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from meshpool_harness.agent import office_mcp_server as O
from tests.exact_parts import differs, parts

WORDS = {
    "en": dict(co="Larkfield Storage plc", head=("Leverage falls to ", "3.1x", " by 2028 as rents recovr"), typo="recovr", good="recover", hand="Agreed with legal on Monday",
               cov="Covenant", limit="Limit", lev="Leverage", years=["2026", "2027", "2028"], ser="EBITDA", note="Say this slowly."),
    "fr": dict(co="Entrepôts Larivière SA", head=("Le levier tombe à ", "3,1x", " en 2028 avec la reprize des loyers"), typo="reprize", good="reprise", hand="Vu avec le service juridique lundi",
               cov="Engagement", limit="Seuil", lev="Levier", years=["2026", "2027", "2028"], ser="EBE", note="Parler lentement."),
    "ar": dict(co="شركة الواحة للتخزين", head=("تنخفض الرافعة إلى ", "3.1x", " بحلول 2028 مع تعافى الإيجارات"), typo="تعافى", good="تعافي", hand="اتفقنا مع القانونية يوم الاثنين",
               cov="التعهد", limit="الحد", lev="الرافعة", years=["2026", "2027", "2028"], ser="الأرباح التشغيلية", note="تكلم ببطء."),
}


def build(path, lang):
    w = WORDS[lang]
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = w["co"]
    box = s.shapes.add_textbox(Inches(1), Inches(5), Inches(4), Inches(.5))
    box.name, box.text_frame.text = "Hand box", w["hand"]
    pic = io.BytesIO()
    Image.new("RGB", (60, 40), "#1F4E79").save(pic, "PNG")
    pic.seek(0)
    s.shapes.add_picture(pic, Inches(6), Inches(5))
    s = p.slides.add_slide(p.slide_layouts[5])
    para = s.shapes.title.text_frame.paragraphs[0]
    for i, t in enumerate(w["head"]):
        r = para.add_run()
        r.text, r.font.size = t, Pt(28)
        if i == 1:
            r.font.bold, r.font.color.rgb = True, RGBColor(0xC0, 0, 0)
    s.notes_slide.notes_text_frame.text = w["note"]
    t = s.shapes.add_table(3, 2, Inches(1), Inches(3), Inches(6), Inches(1.5)).table
    for r, row in enumerate(((w["cov"], w["limit"]), (w["lev"], "3.50x"), ("ICR", "2.00x"))):
        for c, v in enumerate(row):
            t.cell(r, c).text = v
    run = t.cell(1, 1).text_frame.paragraphs[0].runs[0]
    run.font.bold, run.font.color.rgb = True, RGBColor(0, 0x60, 0)
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = w["ser"]
    d = CategoryChartData(number_format="#,##0.0")
    d.categories = w["years"]
    d.add_series(w["ser"], (10.0, 11.0, 12.1))
    ch = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(7), Inches(4), d).chart
    ch.plots[0].series[0].format.fill.solid()
    ch.plots[0].series[0].format.fill.fore_color.rgb = RGBColor(0x1F, 0x4E, 0x79)
    book = ch.part.chart_workbook.xlsx_part
    wb = openpyxl.load_workbook(io.BytesIO(book.blob))
    ws = wb.worksheets[0]
    ws["B3"], ws["B4"], ws["D1"] = "=B2*(1+Drivers!B1)", "=B3*(1+Drivers!B1)", "EUR m"
    x = wb.create_sheet("Drivers")
    x["A1"], x["B1"] = w["lev"], 0.1
    buf = io.BytesIO()
    wb.save(buf)
    book._blob = buf.getvalue()
    p.save(path)
    return w


@pytest.fixture(params=["en", "fr", "ar"])
def deck(request, tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(O._CALL, "asked", None, raising=False)
    return tmp_path / "Pack.pptx", build(tmp_path / "Pack.pptx", request.param)


def _edit(p, *ops):
    msg, err = O.edit_office_file(p.name, [dict(o) for o in ops])
    assert not err and "Not done" not in msg, msg
    return msg


def _looks(par):
    return [(r.text, r.font.bold, r.font.size, r.font.color.rgb if r.font.color.type else None) for r in par.runs]


def test_a_typo_on_one_slide(deck):
    p, w = deck
    was = p.read_bytes()
    looks = _looks(Presentation(p).slides[1].shapes.title.text_frame.paragraphs[0])
    _edit(p, {"op": "replace_text", "slides": [2], "find": w["typo"], "replace": w["good"]})
    assert differs(was, p, exact=True) == {"ppt/slides/slide2.xml"}
    now = _looks(Presentation(p).slides[1].shapes.title.text_frame.paragraphs[0])
    assert now == [(t.replace(w["typo"], w["good"]), *rest) for t, *rest in looks]


def test_a_title_sent_back_whole_changes_the_words_that_differ(deck):
    p, w = deck
    was = p.read_bytes()
    looks = _looks(Presentation(p).slides[1].shapes.title.text_frame.paragraphs[0])
    _edit(p, {"op": "set_title", "slide": 2, "text": "".join(w["head"]).replace(w["typo"], w["good"])})
    assert differs(was, p, exact=True) == {"ppt/slides/slide2.xml"}
    now = _looks(Presentation(p).slides[1].shapes.title.text_frame.paragraphs[0])
    assert "".join(x[0] for x in now) == "".join(w["head"]).replace(w["typo"], w["good"])
    assert looks[1] in now, now                                                 # the red figure is still red


def test_a_limit_in_the_table(deck):
    p, w = deck
    was = p.read_bytes()
    _edit(p, {"op": "set_table_cell", "slide": 2, "row": 2, "col": 2, "text": "3.25x"})
    assert differs(was, p, exact=True) == {"ppt/slides/slide2.xml"}
    t = next(s for s in Presentation(p).slides[1].shapes if s.has_table).table
    run = t.cell(1, 1).text_frame.paragraphs[0].runs[0]
    assert (run.text, run.font.bold, str(run.font.color.rgb)) == ("3.25x", True, "006000") and t.cell(2, 1).text == "2.00x"


def test_the_figures_of_a_chart_go_into_its_own_workbook(deck):
    p, w = deck
    was = parts(p)
    _edit(p, {"op": "set_chart_data", "slide": 3, "categories": w["years"], "series": {w["ser"]: [10.0, 11.0, 12.6]}})
    now = parts(p)
    chart = next(n for n in was if n.startswith("ppt/charts/chart"))
    book = next(n for n in was if n.startswith("ppt/embeddings/"))
    assert differs(was_bytes(was), p, exact=True) == {chart, book}
    wb = openpyxl.load_workbook(io.BytesIO(now[book]))
    ws = wb.worksheets[0]
    assert [ws[c].value for c in ("B2", "B3", "B4", "D1")] == [10, "=B2*(1+Drivers!B1)", 12.6, "EUR m"]      # only the figure that changed
    assert wb["Drivers"]["B1"].value == 0.1
    ch = next(s for s in Presentation(p).slides[2].shapes if s.has_chart).chart
    assert list(ch.plots[0].series[0].values) == [10.0, 11.0, 12.6] and str(ch.plots[0].series[0].format.fill.fore_color.rgb) == "1F4E79"


def _book(p):
    ch = next(s for s in Presentation(p).slides[2].shapes if s.has_chart).chart
    return ch, openpyxl.load_workbook(io.BytesIO(ch.part.chart_workbook.xlsx_part.blob))


def _area(ch, kind):
    return [s.find(qn(f"c:{kind}")).find(".//" + qn("c:f")).text for s in ch._chartSpace.iter(qn("c:ser"))]


def test_a_year_and_a_line_more_go_beside_the_old_ones(deck):
    p, w = deck
    _edit(p, {"op": "set_chart_data", "slide": 3, "categories": [*w["years"], "2029"], "series": {w["ser"]: [10.0, 11.0, 12.1, 13.3], "Capex": [1, 2, 3, 4]}})
    ch, wb = _book(p)                                       # the unit in D1 is not in the way, the table is A1:C5
    ws = wb.worksheets[0]
    assert ws["D1"].value == "EUR m" and ws["B3"].value == "=B2*(1+Drivers!B1)" and wb["Drivers"]["B1"].value == 0.1
    assert [ws[c].value for c in ("A5", "B5", "C1", "C2", "C5")] == ["2029", 13.3, "Capex", 1, 4]
    assert _area(ch, "val") == ["Sheet1!$B$2:$B$5", "Sheet1!$C$2:$C$5"] and len(wb.sheetnames) == 2
    assert ch.plots[0].series[1].format.fill.type is None                 # not the blue of the line before it: the theme's next color
    assert str(ch.plots[0].series[0].format.fill.fore_color.rgb) == "1F4E79"


def test_what_stands_beside_the_table_is_never_written_over(deck):
    p, w = deck
    _edit(p, {"op": "set_chart_data", "slide": 3, "categories": w["years"], "series": {w["ser"]: [10.0, 11.0, 12.1], "Capex": [1, 2, 3], "Tax": [4, 5, 6]}})
    ch, wb = _book(p)
    assert wb.worksheets[0]["D1"].value == "EUR m" and wb.worksheets[0]["B4"].value == "=B3*(1+Drivers!B1)"
    assert _area(ch, "val")[2] == "'Chart data'!$D$2:$D$4" and [wb["Chart data"][c].value for c in ("A2", "B4", "D1", "D4")] == ["2026", 12.1, "Tax", 6]


def test_a_year_less_leaves_no_old_figure_in_the_table(deck):
    p, w = deck
    _edit(p, {"op": "set_chart_data", "slide": 3, "categories": w["years"][:2], "series": {w["ser"]: [10.0, 11.0]}})
    ch, wb = _book(p)
    ws = wb.worksheets[0]
    assert ws["A4"].value is None and ws["B4"].value is None and ws["D1"].value == "EUR m" and ws["B3"].value == "=B2*(1+Drivers!B1)"
    assert list(ch.plots[0].categories) == w["years"][:2]


@pytest.mark.parametrize("more", [False, True])
def test_a_chart_linked_to_a_workbook_on_disk_says_the_workbook_still_has_its_figures(deck, more):
    p, w = deck
    d = Presentation(p)
    part = next(s for s in d.slides[2].shapes if s.has_chart).chart.part
    ext = part._element.find(qn("c:externalData"))
    ext.set(qn("r:id"), part.relate_to("file:///C:/Deals/Larkfield%20model.xlsx", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/oleObject", is_external=True))
    d.save(p)
    years, vals = ([*w["years"], "2029"], [10.0, 11.0, 12.6, 13.0]) if more else (w["years"], [10.0, 11.0, 12.6])
    msg = _edit(p, {"op": "set_chart_data", "slide": 3, "categories": years, "series": {w["ser"]: vals}})
    ch = next(s for s in Presentation(p).slides[2].shapes if s.has_chart).chart
    assert list(ch.plots[0].series[0].values) == vals and "Larkfield model.xlsx, which still has its own figures" in msg
    assert _area(ch, "val") == [f"Sheet1!$B$2:$B${5 if more else 4}"]


def test_a_chart_workbook_that_cannot_be_read_is_left_and_named(deck):
    p, w = deck
    d = Presentation(p)
    book = next(s for s in d.slides[2].shapes if s.has_chart).chart.part.chart_workbook.xlsx_part
    book._blob = b"PK an .xlsb, say"
    d.save(p)
    msg = _edit(p, {"op": "set_chart_data", "slide": 3, "categories": w["years"], "series": {w["ser"]: [10.0, 11.0, 12.6]}})
    ch = next(s for s in Presentation(p).slides[2].shapes if s.has_chart).chart
    assert list(ch.plots[0].series[0].values) == [10.0, 11.0, 12.6] and "could not be read and still has the old figures" in msg
    assert ch.part.chart_workbook.xlsx_part.blob == b"PK an .xlsb, say"


def test_a_text_box_line_by_line(deck):
    p, w = deck
    d = Presentation(p)
    box = next(s for s in d.slides[0].shapes if s.name == "Hand box").text_frame
    box.paragraphs[0].runs[0].font.italic = True
    for t, bold in (("Rent 3.0%", True), ("Capex 12.0", False)):
        r = box.add_paragraph().add_run()
        r.text, r.font.bold = t, bold
    d.save(p)
    say = [w["hand"], "Rent 2.5%", "Debt 40.0", "Capex 12.0"]
    _edit(p, {"op": "set_shape_text", "slide": 1, "shape": "Hand box", "text": "\n".join(say)})
    got = next(s for s in Presentation(p).slides[0].shapes if s.name == "Hand box").text_frame.paragraphs
    assert [(x.text, x.runs[0].font.italic, x.runs[0].font.bold) for x in got] == [
        (say[0], True, None), (say[1], None, True), (say[2], None, True), (say[3], None, False)]


_BOOKKEEPING = {"[Content_Types].xml", "ppt/presentation.xml", "ppt/_rels/presentation.xml.rels", "docProps/app.xml"}


@pytest.mark.parametrize("op,own", [
    ({"op": "set_notes", "slide": 2, "text": "Pause here."}, {"ppt/notesSlides/notesSlide1.xml"}),
    ({"op": "format_text", "slide": 2, "find": "3.50x", "bold": False}, {"ppt/slides/slide2.xml"}),
    ({"op": "move_slide", "slide": 3, "to": 1}, set()),
    ({"op": "duplicate_slide", "slide": 2}, {"new"}),
    ({"op": "add_slide", "after": 1, "title": "Next steps", "body": "Sign the term sheet"}, {"new"}),
    ({"op": "swap_picture", "slide": 1, "image": "logo.png"}, {"ppt/slides/slide1.xml", "ppt/slides/_rels/slide1.xml.rels", "new", "ppt/media/image1.png"}),
])
def test_every_other_step_leaves_the_other_parts_as_they_were(deck, op, own):
    p, w = deck
    Image.new("RGB", (90, 30), "#C00000").save(p.parent / "logo.png")
    was = parts(p)
    _edit(p, op)
    now = parts(p)
    changed = {n for n in was if now.get(n) != was[n]} - _BOOKKEEPING
    assert changed <= own, changed
    assert "new" in own or not set(now) - set(was)
    texts = [[x.text_frame.text for x in s.shapes if x.has_text_frame] for s in Presentation(p).slides]
    assert any(w["hand"] in t for t in texts)


def was_bytes(got: dict) -> bytes:
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in got.items():
            z.writestr(n, d)
    return b.getvalue()
