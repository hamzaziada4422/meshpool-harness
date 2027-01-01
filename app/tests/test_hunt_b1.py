"""Faults found by using the app in edits of workbooks and decks, round 1: each test does what the person did."""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest
from openpyxl.worksheet.table import Table
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn
from pptx.util import Inches

from engines.forge import edits
from meshpool_harness import convert_notes as CN
from meshpool_harness.agent import office_mcp_server as S

sys.path.insert(0, str(Path(S.__file__).parents[2] / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(S._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def edit(name: str, *steps) -> str:
    said, failed = S.edit_office_file(name, list(steps))[:2]
    assert not failed, said
    return said


# ------------------------------------------------------------------------------------------------ figures under a rate

def book(folder, *above):
    """A workbook whose sheet Plan holds `above` in A1:B1, and B1's number format."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Plan"
    if above:
        ws["A1"], ws["B1"], ws["B1"].number_format = above
    wb.save(folder / "plan.xlsx")


def column_b(folder) -> list:
    ws = openpyxl.load_workbook(folder / "plan.xlsx")["Plan"]
    return [(c.value, c.number_format) for c in ws["B"]]


@pytest.mark.parametrize("price, units", [("1,250.5", "300"), ("١٬٢٥٠٫٥", "٣٠٠")])
def test_a_figure_under_a_percentage_is_not_shown_as_one(folder, price, units):
    book(folder)
    edit("plan.xlsx", {"op": "set_range", "sheet": "Plan", "range": "A1:B3",
                       "values": [["Growth", "10%"], ["Price", price], ["Units", units]]})
    (rate, rate_fmt), (p, p_fmt), (u, u_fmt) = column_b(folder)
    assert (rate, p, u) == (0.1, 1250.5, 300)
    assert "%" in rate_fmt and "%" not in p_fmt and "%" not in u_fmt


@pytest.mark.parametrize("step", [
    {"op": "set_cell", "sheet": "Plan", "cell": "B2", "value": "(500)"},
    {"op": "add_row", "sheet": "Plan", "values": ["Loss", "(500)"]},
    {"op": "set_range", "sheet": "Plan", "range": "A2:B2", "values": [["Loss", "(500)"]]}])
@pytest.mark.parametrize("fmt", ["0%", '0.0"%"'])
def test_it_is_the_same_in_every_step_and_under_a_rate_that_was_there(folder, step, fmt):
    book(folder, "Growth", 0.1, fmt)
    edit("plan.xlsx", step)
    value, shown = column_b(folder)[1]
    assert value == -500 and "%" not in shown


def test_a_rate_under_an_amount_is_shown_as_a_rate(folder):
    book(folder)
    edit("plan.xlsx", {"op": "set_range", "sheet": "Plan", "range": "A1:B2",
                       "values": [["Price", "1,250"], ["Growth", "10%"]]})
    assert column_b(folder) == [(1250, "#,##0"), (0.1, "0%")]


def test_a_new_line_among_rates_keeps_their_format_when_it_can_be_a_rate(folder):
    book(folder, "North", 0.12, "0.0%")
    edit("plan.xlsx", {"op": "add_row", "sheet": "Plan", "values": ["South", "0.14"]},
         {"op": "add_row", "sheet": "Plan", "values": ["East", "9%"]})
    assert column_b(folder) == [(0.12, "0.0%"), (0.14, "0.0%"), (0.09, "0.0%")]


RATES = [("0%", (0.10, 0.12), ("0.15", "0", "-0.03", "0.2")), ("0%", (1.05, 1.12), ("1.08", "0.97", "١٫٠٨")),
         ('0"%"', (12, 14), ("15", "9.5"))]
NO_RATES = [("0%", (0.10, 0.12), ("1,250.5", "300", "(500)", "$0.50", "1.08")), ("0%", (1.05, 1.12), ("300",)),
            ('0"%"', (12, 14), ("1,250.5", "(500)"))]


@pytest.mark.parametrize("kind", ["set_cell", "set_range", "add_row"])
@pytest.mark.parametrize("fmt, above, given, rate", [(*x[:2], g, r) for r, xs in ((True, RATES), (False, NO_RATES))
                                                     for x in xs for g in x[2]])
def test_every_step_keeps_the_format_for_a_figure_that_fits_the_rates_above(folder, kind, fmt, above, given, rate):
    book(folder, "Region", "Rate", "General")
    wb = openpyxl.load_workbook(folder / "plan.xlsx")
    for name, v in zip(("North", "South"), above):
        wb["Plan"].append([name, v])
        wb["Plan"].cell(wb["Plan"].max_row, 2).number_format = fmt
    wb.save(folder / "plan.xlsx")
    edit("plan.xlsx", {"set_cell": {"op": "set_cell", "sheet": "Plan", "cell": "B4", "value": given},
                       "set_range": {"op": "set_range", "sheet": "Plan", "range": "A4:B4", "values": [["East", given]]},
                       "add_row": {"op": "add_row", "sheet": "Plan", "values": ["East", given]}}[kind])
    assert ("%" in column_b(folder)[3][1]) == rate


def test_formats_that_fit_are_still_taken_from_above(folder):
    for above, typed, want in ((0.1, "12.5%", (0.125, "0%")), (1250, "980", (980, '"€"#,##0'))):
        book(folder, "First", above, want[1])
        S.read_document("plan.xlsx")                          # written anew by this test: an edit by address wants a read first
        edit("plan.xlsx", {"op": "set_cell", "sheet": "Plan", "cell": "B2", "value": typed})
        assert column_b(folder)[1] == want
    wb = openpyxl.load_workbook(folder / "plan.xlsx")         # and a cell made for a rate keeps its own format
    wb["Plan"]["B3"].number_format = "0.0%"
    wb.save(folder / "plan.xlsx")
    S.read_document("plan.xlsx")
    edit("plan.xlsx", {"op": "set_cell", "sheet": "Plan", "cell": "B3", "value": "0.2"})
    assert column_b(folder)[2] == (0.2, "0.0%")


# ------------------------------------------------------------------------------------------------ slides

def deck(folder, name="d.pptx", n=6):
    prs = Presentation()
    for i in range(1, n + 1):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = f"Slide {i}"
    prs.save(folder / name)


def titles(path) -> list:
    return [s.shapes.title.text for s in Presentation(path).slides]


@pytest.mark.parametrize("steps, want", [
    ([{"op": "delete_slide", "slide": 3}, {"op": "duplicate_slide", "slide": 4}], [1, 2, 4, 5, 5, 6]),
    ([{"op": "delete_slide", "slide": 3}, {"op": "add_slide", "after": 1, "title": "Slide 9"}], [1, 9, 2, 4, 5, 6]),
    ([{"op": "delete_slide", "slide": 6}, {"op": "delete_slide", "slide": 1}, {"op": "duplicate_slide", "slide": 4},
      {"op": "add_slide", "title": "Slide 9"}, {"op": "duplicate_slide", "slide": 1}], [2, 2, 3, 4, 5, 5, 9])])
def test_a_slide_made_after_one_was_deleted_is_the_right_one(folder, steps, want):
    deck(folder)
    edit("d.pptx", *steps)
    assert titles(folder / "d.pptx") == [f"Slide {i}" for i in want]
    names = zipfile.ZipFile(folder / "d.pptx").namelist()
    assert len(names) == len(set(names))


def own_deck(folder):
    """A deck of meshpool's own slide kit: a cover, a divider and two pages."""
    d = Deck()
    d.cover("Shop plan 2027", "For the board")
    d.section("Where we stand")
    for title in ("Sales rose in every shop", "Costs held"):
        p = d.page(title)
        p.bullets(p.body, "One", "Two")
    d.save(str(folder / "own.pptx"))


@pytest.mark.parametrize("after", [None, 0, 1, 2, 3])
def test_a_slide_added_to_a_deck_of_our_own_is_a_page_not_a_cover(folder, after):
    own_deck(folder)
    edit("own.pptx", {"op": "add_slide", "after": after, "title": "What to pack", "body": "One mailer\nOne label"})
    new = next(s for s in Presentation(folder / "own.pptx").slides if s.shapes.title.text == "What to pack")
    assert new.slide_layout.name == "Page"
    assert "One mailer\nOne label" in [s.text_frame.text for s in new.shapes if s.has_text_frame]


@pytest.mark.parametrize("beside, want", [
    ("Title Slide", "Title and Content"), ("Section Header", "Title and Content"), ("Title Only", "Title and Content"),
    ("Two Content", "Two Content")])
def test_the_layout_of_a_slide_added_to_an_ordinary_deck(folder, beside, want):
    prs = Presentation()
    prs.slides.add_slide(next(x for x in prs.slide_layouts if x.name == beside)).shapes.title.text = "First"
    prs.save(folder / "d.pptx")
    edit("d.pptx", {"op": "add_slide", "title": "What to pack", "body": "One mailer"})
    assert Presentation(folder / "d.pptx").slides[1].slide_layout.name == want


# ------------------------------------------------------------------------------------------------ charts

def chart_of(path, slide=0):
    return next(s.chart for s in Presentation(path).slides[slide].shapes if s.has_chart)


def ends(path) -> tuple:
    axis = chart_of(path).value_axis
    return axis.minimum_scale, axis.maximum_scale


@pytest.mark.parametrize("kind, figures, low", [
    ("column", [3.1, 2.6], 0), ("bar", [3.1, None], 0), ("stacked_column", [980, 1010], 0), ("stacked_bar", [0, 5], 0),
    ("column", [3.1, -2.6], None), ("line", [3.1, 2.6], None), ("area", [3.1, 2.6], None)])
def test_columns_and_bars_start_at_zero(folder, kind, figures, low):
    deck(folder, n=1)
    edits.add_chart(str(folder / "d.pptx"), 1, kind, ["2025", "2026"], {"Debt / EBITDA": figures}, 1, 1, 8, 5)
    assert ends(folder / "d.pptx") == (low, None)


def test_new_figures_are_not_cut_off_by_the_axis_of_the_old_ones(folder):
    d = Deck()
    p = d.page("Debt fell")
    p.line(p.body, ["2025", "2026"], {"Debt": [3.1, 2.6]})
    d.save(str(folder / "line.pptx"))
    assert None not in ends(folder / "line.pptx")
    deck(folder, n=1)
    edits.add_chart(str(folder / "d.pptx"), 1, "stacked_column", ["2025", "2026"], {"A": [3, 2], "B": [1, 1]}, 1, 1, 8, 5)

    def give(name, series):
        edit(name, {"op": "set_chart_data", "slide": 1, "categories": ["2025", "2026"], "series": series})
        return ends(folder / name)
    assert None not in give("line.pptx", {"Debt": [3.0, 2.7]})        # they fit: the axis stays as it was made
    assert give("line.pptx", {"Debt": [31, 26]}) == (None, None)
    assert give("d.pptx", {"A": [30, 20], "B": [10, 10]}) == (0, None)
    assert give("d.pptx", {"A": [3, 2], "B": [1, -1]}) == (None, None)


# ------------------------------------------------------------------------------------------------ translate

COSTS = {"Rent": "Loyer", "Wages": "Salaires", "Transport": "Transport", "Costs, EUR": "Coûts, EUR"}


def costs(folder):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Rent is the largest cost"
    data = CategoryChartData(number_format="#,##0")
    data.categories = ["Rent", "Wages", "Transport"]
    data.add_series("Costs, EUR", (40, 35, 12))
    s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, 0, 0, Inches(7), Inches(4), data)
    prs.save(folder / "costs.pptx")


def sheet(chart) -> list:
    ws = openpyxl.load_workbook(io.BytesIO(chart.part.chart_workbook.xlsx_part.blob)).active
    return [[(c.value, c.number_format) for c in row] for row in ws.iter_rows()]


def test_the_words_of_a_chart_are_translated_with_its_workbook(folder):
    costs(folder)
    was = sheet(chart_of(folder / "costs.pptx"))
    said = edit("costs.pptx", {"op": "translate", "language": "fr",
                               "texts": {"Rent is the largest cost": "Le loyer est le premier poste", **COSTS}})
    chart = chart_of(folder / "costs.pptx")
    assert list(chart.plots[0].categories) == ["Loyer", "Salaires", "Transport"]
    assert [(s.name, s.values) for s in chart.plots[0].series] == [("Coûts, EUR", (40, 35, 12))]
    assert sheet(chart) == [[(COSTS.get(v, v), f) for v, f in row] for row in was]
    assert "left as they were" not in said and "4 word(s) in charts" in said


def test_words_of_a_chart_without_a_translation_are_named(folder):
    costs(folder)
    said = edit("costs.pptx", {"op": "translate", "language": "fr", "texts": {"Rent": "Loyer"}})
    left = said.partition("left as they were: ")[2]
    assert sorted(left.split(" | ")) == ["Costs, EUR", "Rent is the largest cost", "Transport", "Wages"]
    said, failed = S.edit_office_file("costs.pptx", [{"op": "translate", "language": "fr"}])[:2]
    assert failed and "Wages" in said                         # and the list of what there is to translate has them


def test_figures_in_arabic_digits_left_in_an_english_deck_are_named(folder):
    deck(folder, n=1)
    edit("d.pptx", {"op": "add_slide", "title": "النمو", "body": "٢٢٪\n22%"})
    said = edit("d.pptx", {"op": "translate", "language": "en", "texts": {"النمو": "Growth"}})
    assert "٢٢٪" in said and "22%" not in said
    deck(folder, n=1)
    edit("d.pptx", {"op": "add_slide", "title": "Growth", "body": "٢٢٪"})
    assert "٢٢٪" not in edit("d.pptx", {"op": "translate", "language": "ar", "texts": {"Growth": "النمو"}})


def test_a_table_head_in_the_charts_workbook_keeps_the_name_of_its_column(folder):
    """Excel asks to repair a workbook whose table and head cell say two things; PowerPoint's own charts have such a table."""
    costs(folder)
    prs = Presentation(folder / "costs.pptx")
    part = next(s.chart for s in prs.slides[0].shapes if s.has_chart).part.chart_workbook.xlsx_part
    wb = openpyxl.load_workbook(io.BytesIO(part.blob))
    wb.active["A1"] = "Kind"
    wb.active.add_table(Table(displayName="Table1", ref="A1:B4"))
    out = io.BytesIO()
    wb.save(out)
    part.blob = out.getvalue()
    prs.save(folder / "costs.pptx")
    edit("costs.pptx", {"op": "translate", "language": "fr", "texts": COSTS})
    ws = openpyxl.load_workbook(io.BytesIO(chart_of(folder / "costs.pptx").part.chart_workbook.xlsx_part.blob)).active
    assert [c.name for c in ws.tables["Table1"].tableColumns] == [ws["A1"].value, ws["B1"].value] == ["Kind", "Coûts, EUR"]


@pytest.mark.parametrize("texts, names, left", [
    ({"Costs": "Coûts", "Expenses": "coûts"}, ["Kind", "Coûts", "Expenses"], "Expenses"),
    ({"Costs": "Expenses"}, ["Kind", "Costs", "Expenses"], "Costs"),                            # a name that stands there
    ({"Costs": "Expenses", "Expenses": "Costs"}, ["Kind", "Expenses", "Costs"], ""),            # changed places: no double
])
def test_two_series_with_one_translation_keep_two_names_in_the_table(folder, texts, names, left):
    costs(folder)
    prs = Presentation(folder / "costs.pptx")
    chart = next(s.chart for s in prs.slides[0].shapes if s.has_chart)
    data = CategoryChartData()
    data.categories = ["2025", "2026"]
    data.add_series("Costs", (1, 2))
    data.add_series("Expenses", (3, 4))
    chart.replace_data(data)
    part = chart.part.chart_workbook.xlsx_part
    wb = openpyxl.load_workbook(io.BytesIO(part.blob))
    wb.active["A1"] = "Kind"
    wb.active.add_table(Table(displayName="Table1", ref="A1:C3"))
    out = io.BytesIO()
    wb.save(out)
    part.blob = out.getvalue()
    prs.save(folder / "costs.pptx")
    said = edit("costs.pptx", {"op": "translate", "language": "fr", "texts": {"Rent is the largest cost": "Le loyer", **texts}})
    chart = chart_of(folder / "costs.pptx")
    ws = openpyxl.load_workbook(io.BytesIO(chart.part.chart_workbook.xlsx_part.blob)).active
    assert [c.name for c in ws.tables["Table1"].tableColumns] == [c.value for c in ws[1]] == names
    assert [s.name for s in chart.plots[0].series] == names[1:]
    assert said.partition("(give another word): ")[2] == left


def test_a_chart_that_reads_a_file_elsewhere_and_a_diagram_are_named_not_half_changed(folder):
    costs(folder)
    prs = Presentation(folder / "costs.pptx")
    slide = prs.slides[0]
    part = next(s.chart for s in slide.shapes if s.has_chart).part
    data = part._element.find(qn("c:externalData"))
    part.rels.pop(data.get(qn("r:id")))
    data.set(qn("r:id"), part.relate_to("file:///budget.xlsx", RT.OLE_OBJECT, is_external=True))
    smart = (b'<dgm:dataModel xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
             b'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dgm:t><a:p><a:r><a:t>Sign the lease</a:t></a:r>'
             b'</a:p></dgm:t></dgm:dataModel>')
    slide.part.relate_to(Part(PackURI("/ppt/diagrams/data1.xml"), "application/vnd.openxmlformats-officedocument."
                              "drawingml.diagramData+xml", prs.part.package, smart), RT.DIAGRAM_DATA)
    prs.save(folder / "costs.pptx")
    said = edit("costs.pptx", {"op": "translate", "language": "fr", "texts": {
        "Rent is the largest cost": "Le loyer est le premier poste", "Sign the lease": "Signer le bail", **COSTS}})
    assert list(chart_of(folder / "costs.pptx").plots[0].categories) == ["Rent", "Wages", "Transport"]
    stuck = said.partition("can't be changed here, so left as they were: ")[2]
    assert all(x in stuck for x in ("Rent", "Wages", "Costs, EUR", "Sign the lease")) and "no translation" not in said


# ------------------------------------------------------------------------------------------------ a workbook as a PDF

def pdf(path, *lines):
    from reportlab.pdfgen.canvas import Canvas
    c = Canvas(str(path))
    for page in lines:
        for i, line in enumerate(page):
            c.drawString(72, 700 - 20 * i, line)
        c.showPage()
    c.save()
    return path


def test_figures_drawn_as_hashes_in_a_pdf_are_told(folder):
    book(folder, "North", 1204500.5, '"EUR" #,###.00')
    said = CN.too_narrow(folder / "plan.xlsx", pdf(folder / "plan.pdf", ["North ###", "South ###"], ["Total 5"], ["East ###"]))
    assert said.startswith("3 figures in it can't be read") and "pages 1, 3," in said and "Widen the columns" in said
    assert CN.too_narrow(folder / "plan.xlsx", pdf(folder / "plan.pdf", ["North 1,204,500.50"])) == ""
    assert CN.too_narrow(folder / "note.docx", pdf(folder / "note.pdf", ["### a heading"])) == ""


@pytest.mark.parametrize("own, fmt", [("###", "General"), ("Section ### 4", "General"), ('=REPT("#",5)', "General"),
                                      (4, '0" ###"')])
def test_a_workbook_that_shows_hashes_by_itself_raises_nothing(folder, own, fmt):
    book(folder, "Mark", own, fmt)
    assert CN.too_narrow(folder / "plan.xlsx", pdf(folder / "plan.pdf", ["Mark ###"])) == ""


def test_a_real_conversion_of_narrow_columns_says_it_and_leaves_the_workbook_alone(folder):
    if not S._soffice():
        pytest.skip("no LibreOffice here")
    book(folder, "North", 1204500.5, '"EUR" #,##0.00')
    was = (folder / "plan.xlsx").read_bytes()
    said, failed = S.convert_document("plan.xlsx")
    assert not failed and "Saved: " in said and "1 figure in it can't be read: it stands as ### on page 1" in said
    assert (folder / "plan.xlsx").read_bytes() == was
    edit("plan.xlsx", {"op": "set_column_width", "sheet": "Plan", "column": "B", "width": 30})
    assert "###" not in S.convert_document("plan.xlsx")[0]


@pytest.mark.parametrize("bar", ["=REPT($A$1,C2)", "=REPT(CHAR(35),C2)"])
def test_bars_drawn_with_the_hash_sign_raise_nothing_also_before_their_results_are_saved(folder, bar):
    if not S._soffice():
        pytest.skip("no LibreOffice here")
    wb = openpyxl.Workbook()
    wb.active.append(["#", "Part", "Score", "Bar"])
    wb.active.append([1, "Bolt", 5, bar])
    wb.save(folder / "bars.xlsx")
    assert "###" not in S.convert_document("bars.xlsx")[0]


def test_narrow_figures_are_told_beside_formulas_without_a_saved_result(folder):
    if not S._soffice():
        pytest.skip("no LibreOffice here")
    book(folder, "North", 1204500.5, '"EUR" #,##0.00')
    wb = openpyxl.load_workbook(folder / "plan.xlsx")
    wb["Plan"]["A2"], wb["Plan"]["B2"], wb["Plan"]["B2"].number_format = "Twice", "=B1*2", '"EUR" #,##0.00'
    wb.save(folder / "plan.xlsx")
    assert "2 figures in it can't be read" in S.convert_document("plan.xlsx")[0]
