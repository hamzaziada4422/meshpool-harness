"""A calm page: one exhibit over the whole width, words without a box, names at the thing itself, rows that fill the page, and a remark
from save() when a fifth of the page stays empty (the blind comparison of 31 Dec 2026 found the panels, circles and holes)."""

import contextlib
import io

import openpyxl
import pytest
from pptx import Presentation

from deck_look import Colours, cells, charts, named, opened, plain, save, saying, shapes, tables, words_over_words
from deck import Deck
from engines.forge.rtl_table import marked, turned_by_kit

YEARS = ["2023", "2024", "2025", "2026"]
SITES = [["Site", "2025", "2026"], ["Leeds", "4.1", "3.2"], ["Hull", "5.0", "5.6"], ["York", "2.2", "2.4"]]


def _said_empty(remarks):
    return [r for r in remarks if "empty" in r]


# ------------------------------------------------------------------------------------------------------ empty pages
@pytest.mark.parametrize("rows,empty", [(2, True), (8, False)])
def test_a_page_that_is_a_fifth_empty_under_its_table_is_said_with_a_cure(tmp_path, rows, empty):
    d = Deck()
    p = d.page("Leeds sells less than a year ago", source="Accounts 2026")
    p.table(p.body, [["Site", "2025", "2026"], *[[f"Site {i}", f"{4 + i}.1", f"{3 + i}.2"] for i in range(rows)]], title="Sales, EUR m")
    remarks = _said_empty(sum(save(d, tmp_path / "x.pptx"), []))
    assert bool(remarks) == empty and all("column" in r or "chart" in r for r in remarks)


def test_a_hole_beside_what_goes_on_is_said(tmp_path):
    d = Deck()
    p = d.page("Leeds sells less than a year ago", source="Accounts 2026")
    a, b = p.body.cols(1, 1)
    p.line(a, YEARS, {"Leeds": [5, 4.4, 4.1, 3.2], "Hull": [4, 4.5, 5, 5.6]}, title="Sales, EUR m")
    p.table(b, SITES[:3], title="Sales, EUR m")
    assert any("under the table" in r and "beside what goes on" in r for r in _said_empty(save(d, tmp_path / "x.pptx")[1]))


@pytest.mark.parametrize("draw", [
    lambda p: p.numbers(p.body, ("EUR 9.6m", "lost in 2026", "budget EUR 2.0m")),
    lambda p: p.text(p.body, "We would rather close one site well than run three of them badly, said the chair in May."),
    lambda p: p.line(p.body, YEARS, {"Leeds": [5, 4.4, 4.1, 3.2]}, title="Sales, EUR m")])
def test_a_page_that_is_calm_on_purpose_is_left_alone(tmp_path, draw):
    d = Deck()
    draw(d.page("Leeds sells less than a year ago", source="Accounts 2026"))
    faults, remarks = save(d, tmp_path / "x.pptx")
    assert _said_empty(faults + remarks) == []


# -------------------------------------------------------------------------------------------------- rows that grow
@pytest.mark.parametrize("rtl", [False, True])
def test_the_rows_of_a_table_grow_into_the_page_and_stay_alike(tmp_path, rtl):
    d = Deck(rtl=rtl)
    p = d.page("Leeds sells less than a year ago", source="Accounts 2026")
    p.table(p.body, [SITES[0], ["Leeds, with the two halls at the port and the shop in the old town and the yard behind the railway station", "4.1", "3.2"], *SITES[2:]], title="Sales, EUR m")
    save(d, tmp_path / "x.pptx")
    highs = [r.height / 914400 for r in tables(p.slide)[0].rows][1:]
    assert max(highs) - min(highs) < 0.02 and 0.6 < highs[0] < 1.0


# ------------------------------------------------------------------------------------------- tables from the right
def test_an_arabic_table_starts_at_the_right_in_both_programs_and_is_read_in_order(tmp_path):
    """LibreOffice knows no rtl="1" on a table and PowerPoint turns one that has it, so the kit writes the columns from the right and sets no mark."""
    from meshpool_harness.docread import extract
    d = Deck(rtl=True)
    p = d.page("باعت ليدز أقل من العام الماضي", source="الحسابات 2026")
    p.table(p.body, [["الموقع", "المبيعات"], ["ليدز", "3.2"], ["هال", "5.6"]], title="المبيعات، مليون يورو")
    save(d, tmp_path / "x.pptx")
    shape = next(s.shape for s in shapes(opened(tmp_path / "x.pptx").slides[0]) if s.shape.has_table)
    assert turned_by_kit(shape.name) and not marked(shape.table._tbl)
    assert plain(shape.table.cell(0, 1).text) == "الموقع" and cells(shape.table)[1] == ["ليدز", "3.2"]
    said = plain(extract(str(tmp_path / "x.pptx")))
    assert said.index("ليدز") < said.index("3.2")


# ------------------------------------------------------------------------------------------------- mixed languages
def test_an_english_sentence_in_an_arabic_deck_keeps_its_full_stop_at_the_end(tmp_path):
    d = Deck(rtl=True)
    p = d.page("نتائج الربع ومعها ملاحظات الفريق", source="الحسابات 2026")
    p.panel(p.body, "Sales are up 9%, but rent follows.", "العقد مع Hull Estates ينتهي في 2027.", head="ملاحظات")
    save(d, tmp_path / "x.pptx")
    english, arabic = (next(q for s in shapes(p.slide) if s.shape.has_text_frame for q in s.shape.text_frame.paragraphs if word in q.text) for word in ("Sales", "Estates"))
    assert english._p.pPr.get("rtl") == "0" or english.text[0] == english.text[-1] == "\u200e"
    assert arabic._p.pPr.get("rtl") == "1" and "\u200e" not in arabic.text


# ------------------------------------------------------------------------------------------------- decimal comma
@pytest.mark.parametrize("title,code", [("Les ventes de Lyon ont baissé en 2026 et la marge avec elles", "[$-40C]"), ("Die Umsätze in Köln sind 2026 gesunken und die Marge auch", "[$-407]"),
                                        ("Las ventas de Lugo han bajado en 2026 y el margen también", "[$-C0A]"), ("Sales in Leeds fell in 2026 and the margin with them", "")])
def test_figures_have_the_comma_of_the_language_of_the_deck(tmp_path, title, code):
    d = Deck()
    p = d.page(title, source="2026")
    a, b = p.body.cols(1, 1)
    p.bars(a, YEARS, {"Lyon": [12.5, 11.2, 10.1, 9.4]}, title="EUR m", fmt="0.0")
    p.table(b, [["", "2025", "2026"], ["Lyon", 11.2, 9.4], ["Lille", 10.7, 12.3]], title="%")
    save(d, tmp_path / "x.pptx")
    codes = {n.get("formatCode") for n in charts(p.slide)[0]._chartSpace.iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}numFmt")}
    assert any(c.startswith(code) and "0.0" in c for c in codes)
    assert cells(tables(p.slide)[0])[1][1:] == (["11,2", "9,4"] if code else ["11.2", "9.4"])


# ------------------------------------------------------------------------------------------------------------- sums
def _book(folder):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "P"
    for row in (["EUR m", ""], ["EBITDA", 151.239], ["Net debt", 310]):
        ws.append(row)
    wb.save(folder / "m.xlsx")
    return str(folder / "m.xlsx")


def test_a_sum_takes_the_figures_as_the_source_has_them(tmp_path):
    """310 / 151.239 is 2.0497, so 2.0x; the printed 151.2 gives 2.0503, so 2.1x."""
    book = _book(tmp_path)
    d = Deck()
    d.given(book)
    f = d.figures({"ebitda": (book, "P!B2", "EUR 0.0m"), "debt": (book, "P!B3", "EUR 0m"), "lev": ("2.0x", "debt / ebitda"), "typed": ("2.1x", "310 / 151.2")})
    assert str(f["lev"]) == "2.0x" and "151.239" in str(f["lev"].origin)
    p = d.page("Net debt is {lev} EBITDA, or {typed} with rounded figures", source="Accounts 2026")
    p.numbers(p.body, ("{debt}", "Net debt"), ("{ebitda}", "EBITDA"), ("{lev}", "Leverage"), ("{typed}", "From rounded figures"))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        d.save(tmp_path / "x.pptx")
    said = next(line for line in out.getvalue().splitlines() if "before it was rounded" in line)
    assert '"typed"' in said and '"lev"' not in said


# ---------------------------------------------------------------------------------------------- names at the thing
def test_the_names_of_the_series_lie_in_the_order_of_the_bars(tmp_path):
    d = Deck()
    p = d.page("Leeds sells less than a year ago", source="Accounts 2026")
    p.bars(p.body, ["Leeds", "Hull", "York"], {"2025": [4.1, 5.0, 2.2], "2026": [3.2, 5.6, 2.4]}, title="Sales, EUR m", across=True)
    save(d, tmp_path / "x.pptx")
    chart = charts(p.slide)[0]
    names = sorted((s for s in shapes(p.slide) if s.text in ("2025", "2026")), key=lambda s: s.x)
    assert [s.text for s in names] == ["2025", "2026"] and not chart.has_legend and chart.category_axis.reverse_order       # the first bar on top, the first name first


def test_a_limit_is_named_where_its_line_ends(tmp_path):
    d = Deck()
    p = d.page("Cash stays over the limit of the bank until 2026", source="Accounts 2026")
    p.bars(p.body, YEARS, {"Cash": [2.4, 2.0, 1.4, 1.1], "Bank limit": [1.0] * 4}, title="Cash, EUR m")
    save(d, tmp_path / "x.pptx")
    said = [s for s in shapes(p.slide) if s.text.startswith("Bank limit")]
    assert len(said) == 1 and said[0].r > 11 and not charts(p.slide)[0].has_legend and words_over_words(p.slide) == []


def test_an_offer_equal_in_every_row_is_a_band_across_the_ranges(tmp_path):
    d = Deck()
    p = d.page("The offer is above two of the three methods", source="Valuation 2026")
    ways = ["Peers", "Deals", "Cash flows"]
    p.bars(p.body, ways, {"Value": [(180, 220), (195, 240), (170, 232)], "Offer": [(230, 250)] * 3}, title="Value, EUR m")
    faults, remarks = save(d, tmp_path / "x.pptx")
    band = [s for s in shapes(opened(tmp_path / "x.pptx").slides[0]) if s.name == "Band"]
    assert faults == [] and len(band) == 1 and band[0].h > 3 and band[0].w < 3


# ------------------------------------------------------------------------------------------------------- the cover
@pytest.mark.parametrize("rtl", [False, True])
def test_the_cover_has_the_company_over_the_title_and_the_date_at_the_foot(tmp_path, rtl):
    d = Deck(rtl=rtl, colors={"main": "1F6F68", "dark": "183A37"})
    p = d.cover("Close Leeds in June", "Board meeting", company="Hansel Group", date="12 May 2026")
    p2 = d.page("Leeds loses money", source="Accounts 2026")
    p2.bars(p2.body, YEARS, {"Leeds": [1, 2, 3, 4]}, title="Loss, EUR m")
    assert save(d, tmp_path / "x.pptx")[0] == []
    title = next(s for s in shapes(p.slide) if s.text == "Close Leeds in June")
    company, date = named(p.slide, "Company")[0], named(p.slide, "Date")[0]
    assert company.b < title.y and title.b < date.y and len(p.slide.shapes) == 4                 # nothing else: no lines, no boxes


# ----------------------------------------------------------------------------------------------- headline figures
def test_headline_figures_stand_on_the_page_without_boxes(tmp_path):
    d = Deck()
    p = d.page("The offer leaves EUR 135m for the owners", source="Letter of 4 November")
    p.numbers(p.body, ("EUR 176m", "price"), "-", ("EUR 41m", "debt"), "=", ("EUR 135m", "for the owners"))
    save(d, tmp_path / "x.pptx")
    prs = Presentation(str(tmp_path / "x.pptx"))
    colours = Colours(prs)
    assert all(colours.fill(s.shape) is None for s in shapes(prs.slides[0]) if s.shape.shape_type is not None and s.text)
    assert len(saying(p.slide, "for the owners")) >= 1
