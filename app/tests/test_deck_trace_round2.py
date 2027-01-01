"""The second review's findings on the trace of a deck, each with other inputs of the same kind. Every company is invented. No model, no network."""
from __future__ import annotations

import deck_trace_cases as K
import pytest
from test_deck_trace_breaker import D, _by_hand, _pages, _raised, _trace, _wrong, here  # noqa: F401 - here is a fixture
from trace_fixture import Deck, saved

FIN = {"p.csv": "EUR m,2024,2025\nRevenue,231.0,247.7\nEBITDA,41.2,44.6\n"}


def _open(t):
    """What stands otherwise in a source, and is not proven wrong: [(figure, reason)]."""
    return [(x.item.shown, x.why) for x in t.untraced if x.doubt]


# ------------------------------------------------------------------------------- what is read
def _line(slide, *parts):
    from pptx.util import Inches
    _raised(slide.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(.6)).text_frame.paragraphs[0], *parts)


@pytest.mark.parametrize("mark", ["1", "12", "*", "a", "1,2", "(3)", "†"])
def test_a_raised_mark_neither_hides_a_figure_nor_joins_it(here, mark):
    t = _by_hand(FIN, lambda s: _line(s, ("Revenue rose to EUR 247.7m", 0), (mark, 1), (" in 2025", 0)))
    assert t.total == 1 and len(t.traced) == 1, [(x.item.shown, x.state) for x in t.found]
    t = _by_hand(FIN, lambda s: _line(s, ("Revenue rose to EUR 274.7m", 0), (mark, 1), (" in 2025", 0)))
    assert t.total == 1 and not t.traced


@pytest.mark.parametrize("typed", ["¹", "²", "¹²"])
def test_a_mark_typed_as_a_small_digit(here, typed):
    t = _trace(FIN, ("table", "Key figures, EUR m", [["EUR m", "2024", f"2025{typed}"], [f"Revenue{typed}", "231.0", f"247.7{typed}"], ["EBITDA", "41.2", "44.6"]]))
    assert len(t.traced) == t.total == 4, [(x.item.shown, x.state, x.why) for x in t.found]


def test_a_raised_mark_in_a_table_cell_and_over_a_year(here):
    from pptx.util import Inches

    def build(slide):
        table = slide.shapes.add_table(3, 3, Inches(1), Inches(2), Inches(8), Inches(2)).table
        for i, row in enumerate([["EUR m", "2024", "2025"], ["Revenue", "231.0", "247.7"], ["EBITDA", "41.2", "44.6"]]):
            for j, text in enumerate(row):
                _raised(table.cell(i, j).text_frame.paragraphs[0], (text, 0), *([("1", 1)] if text in ("2025", "247.7", "EBITDA") else []))
    t = _by_hand(FIN, build)
    assert len(t.traced) == t.total == 4, [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("parts,unit", [((("The hall has 1,200 m", 0), ("2", 1), (" of floor", 0)), "sqm")])
def test_the_raised_2_of_a_square_metre_is_no_note(here, parts, unit):
    t = _by_hand({"p.csv": "Item,2025\nFloor of the hall (sqm),1200\n"}, lambda s: _line(s, *parts))
    assert [x.item.unit for x in t.found] == [unit]


def test_raised_marks_in_the_sources(here, tmp_path):
    from docx import Document
    doc = Document()
    p = doc.add_paragraph("Revenue was EUR 247.7m")
    for text, up in (("1", True), (" in 2025. The company has 1,310", False), ("2", True), (" staff.", False)):
        r = p.add_run(text)
        r.font.superscript = up or None
    doc.save("r.docx")
    (tmp_path / "r.html").write_text("<p>Revenue was EUR 247.7m<sup>1</sup> in 2025. The company has 1,310<sup>2</sup> staff.</p>", encoding="utf-8")
    for name in ("r.docx", str(tmp_path / "r.html")):
        facts, why, _ = D._facts(D._Source("r", name))
        assert not why and [f.value for f in facts] == [247.7e6, 1310], (name, [(f.shown, f.value) for f in facts])


JOINED = [["Region", "Product", "2024", "2025"], ["North", "Pumps", "40", "44"], ["", "Valves", "21", "19"], ["South", "Pumps", "33", "35"], ["", "Valves", "12", "16"]]


@pytest.mark.parametrize("swap", [False, True])
def test_a_joined_name_cell_names_every_row_it_covers(here, swap):
    from pptx.util import Inches
    rows = [list(r) for r in JOINED]
    if swap:
        rows[2][2:], rows[4][2:] = rows[4][2:], rows[2][2:]

    def build(slide):
        table = slide.shapes.add_table(5, 4, Inches(1), Inches(2), Inches(8), Inches(3)).table
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                table.cell(i, j).text = text
        table.cell(1, 0).merge(table.cell(2, 0))
        table.cell(3, 0).merge(table.cell(4, 0))
    t = _by_hand({"r.csv": "Region,Product,2024,2025\nNorth,Pumps,40,44\nNorth,Valves,21,19\nSouth,Pumps,33,35\nSouth,Valves,12,16\n"}, build)
    assert len(t.traced) == (4 if swap else 8), [(x.item.shown, x.state, x.why) for x in t.found]
    assert len(t.wrong) == (4 if swap else 0), _wrong(t)


def test_a_joined_name_cell_in_a_workbook_and_a_word_file(here):
    import docx
    import openpyxl
    wb = openpyxl.Workbook()
    for row in JOINED:
        wb.active.append([int(v) if v.isdigit() and len(v) < 4 else v or None for v in row])
    wb.active.merge_cells("A2:A3")
    wb.active.merge_cells("A4:A5")
    wb.save("r.xlsx")
    doc = docx.Document()
    table = doc.add_table(5, 4)
    for i, row in enumerate(JOINED):
        for j, text in enumerate(row):
            table.cell(i, j).text = text
    table.cell(1, 0).merge(table.cell(2, 0))
    table.cell(3, 0).merge(table.cell(4, 0))
    doc.save("r.docx")
    for name in ("r.xlsx", "r.docx"):
        facts = D._facts(D._Source(name, name))[0]
        assert [f.label.split(",")[0].split(" ")[0] for f in facts] == ["North"] * 4 + ["South"] * 4, (name, [f.quote for f in facts])


def test_a_message_names_the_file_and_the_unit_of_the_column(here):
    """"uploads/a1b2/hospital.csv says 3,120 (CHF k)" for visits in thousands."""
    import os
    os.makedirs("uploads/a1b2")
    files = {"uploads/a1b2/hospital.csv": "\"All amounts in CHF k\"\n\nSite,Visits 2025 (thousand),Income 2025\nLenz,3120,84200\nMurg,2475,61300\n"}
    t = _trace(files, ("table", "Sites in 2025", [["Site", "Visits (thousand)", "Income, CHF m"], ["Lenz", "3,210", "84.2"], ["Murg", "2,475", "61.3"]]))
    assert len(t.wrong) == 1 and len(t.traced) == 3, [(x.item.shown, x.state, x.why) for x in t.found]
    said = _wrong(t)[0]
    assert "hospital.csv says 3120 (k)" in said and "uploads" not in said and "CHF" not in said, said


ANSWERS = [("shares", "Question,Yes,No\nWould buy again,62%,38%\nPrice is fair,55%,45%\n", "38%", "45%", "54%"), ("counts", "Question,Yes,No\nWould buy again,620,380\nPrice is fair,550,450\n", "380", "450", "540"),
           ("only no", "Question,No\nWould buy again,380\nPrice is fair,450\n", "380", "450", "540"), ("not sure", "Question,In favour,No,Not sure\nWould buy again,620,310,70\nPrice is fair,550,390,60\n", "310", "390", "930")]


@pytest.mark.parametrize("name,csv,first,second,wrong", ANSWERS, ids=[a[0] for a in ANSWERS])
def test_a_column_of_the_answer_no_is_no_row_number(here, name, csv, first, second, wrong):
    head, *rows = [r.split(",") for r in csv.strip().split("\n")]
    many = sum(len(r) - 1 for r in rows)
    t = _trace({"s.csv": csv}, ("table", "Would buy again, and price", [head, *rows]))
    assert len(t.traced) == t.total == many
    rows[1][head.index("No")] = wrong
    t = _trace({"s.csv": csv}, ("table", "Would buy again, and price", [head, *rows]))
    assert t.total == many and [x.item.shown for x in t.wrong] == [wrong] and second in _wrong(t)[0], [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("head,ids", [("No", ["1", "2", "3"]), ("No.", ["104", "271", "330"]), ("Nr", ["1001", "1002", "1005"]), ("Shop no.", ["12", "7", "31"])])
@pytest.mark.parametrize("first", [True, False])
def test_a_column_of_numbers_of_rows_is_still_left_out(here, head, ids, first):
    rows = [["Shop", "Sales"], ["Alba", "42"], ["Brisa", "30"], ["Cala", "12"]]
    rows = [[n, *r] if first else [r[0], n, r[1]] for n, r in zip([head, *ids], rows)]
    t = _trace({"s.csv": "\n".join(",".join(r) for r in rows)}, ("table", "Shops", rows))
    assert [x.item.shown for x in t.traced] == ["42", "30", "12"] and t.total == 3


@pytest.mark.parametrize("ours,theirs", [("Queue time hours", "Queue time, hours"), ("Queue time (hours)", "Queue time hours"), ("Queue time in hours", "Queue time hours"), ("Queue time hours", "Queue time hours")])
def test_a_name_that_ends_in_its_unit_of_time(here, ours, theirs):
    files = {"s.csv": f'Measure,2024,2025\n"{theirs}",24.1,22.8\nAverage stay days,5.2,4.9\n'}
    for shown, state in (("22.8", "traced"), ("28.2", "differs")):
        t = _trace(files, ("table", "Key figures", [["", "2024", "2025"], [ours, "24.1", shown], ["Average stay (days)", "5.2", "4.9"]]))
        assert [x.state for x in t.found] == ["traced", state, "traced", "traced"], [(x.item.shown, x.state, x.why) for x in t.found]


def test_sick_days_are_still_a_name(here):
    t = _trace({"s.csv": "Measure,2024,2025\nSick days,9.1,8.4\nWorking days,251,250\n"}, ("table", "People", [["", "2024", "2025"], ["Sick days", "9.1", "8.4"], ["Working days", "251", "250"]]))
    assert len(t.traced) == 4


# ------------------------------------------------------------------------------- right figures that were called wrong
YEARS = {"p.csv": "EUR m,2023,2024,2025\nRevenue,212.4,231.0,247.7\nEBITDA,33.9,41.2,44.6\nStaff,2102,2210,2287\n"}
RATES = {"w.csv": "Metric,2024,2025\nConversion rate,2.0%,2.4%\nOccupancy,70.0%,77.0%\n"}
MONTHS = {"m.csv": "EUR k,Jan 2025,Feb 2025,Mar 2025,Apr 2025,May 2025,Jun 2025\nSales,310,290,330,340,360,370\nStaff,41,42,42,44,45,47\n"}
FRENCH = {"m.csv": "k€;Janvier 2025;Février 2025;Mars 2025\nVentes;310;290;330\n"}
PARTS = {"r.csv": "Region,Sales 2024 (EUR m),Sales 2025 (EUR m)\nNorth,120,132\nSouth,80,84\nWest,50,59\nTotal,250,275\n"}


@pytest.mark.parametrize("files,say,many", [
    (YEARS, "Revenue rose EUR 16.7m in 2025, EBITDA EUR 3.4m.", 2), (YEARS, "Revenue rose by EUR 16.7m to EUR 247.7m in 2025, EBITDA by EUR 3.4m to EUR 44.6m.", 4), 
    (YEARS, "Staff grew by 77 in 2025.", 1), (MONTHS, "Staff rose to 47 by June 2025.", 1),
    (RATES, "The conversion rate is up 20% on 2024.", 1), (RATES, "Occupancy is up 10% on 2024.", 1), (RATES, "Occupancy rose 7 points in 2025.", 1),
])
def test_a_figure_worked_out_from_its_own_row_is_traced(here, files, say, many):
    t = _trace(files, ("words", [say]))
    assert len(t.traced) == t.total == many, [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("files,say,shown,right", [
    (MONTHS, "Sales in June 2025 were EUR 730k.", "EUR 730k", "370"), (RATES, "Occupancy was 71% in 2025.", "71%", "77.0%"),
])
def test_a_wrong_figure_of_the_same_kind_is_still_named(here, files, say, shown, right):
    t = _trace(files, ("words", [say]))
    assert [x.item.shown for x in t.wrong] == [shown] and right in _wrong(t)[0], [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("say,shown,right", [("Revenue rose to EUR 247.7m, EBITDA to EUR 46.4m in 2025.", "EUR 46.4m", "44.6"), ("Revenue grew by EUR 16.7m in 2025, EBITDA by EUR 4.3m.", "EUR 4.3m", "")])
def test_the_second_figure_of_a_sentence_is_not_passed(here, say, shown, right):
    t = _trace(YEARS, ("words", [say]))
    assert not t.wrong and [x.item.shown for x in t.untraced] == [shown] and right in t.untraced[0].why, [(x.item.shown, x.state, x.why) for x in t.found]


def test_a_wrong_sum_up_to_a_month_is_not_traced(here):
    t = _trace(MONTHS, ("words", ["Sales up to June 2025 were EUR 2.4m."]))
    assert not t.traced and not t.wrong and "sum up to 2025-06" in t.untraced[0].why


QUARTERS = {"q.csv": "EUR m,Q1 2025,Q2 2025,Q3 2025,Q4 2025\nNurses,2.3,2.4,2.6,2.8\nDoctors,1.8,1.9,1.9,2.0\n"}


@pytest.mark.parametrize("year,wrong", [("10.1", []), ("11.0", ["11.0"])])
def test_half_years_and_the_year_from_four_quarters(here, year, wrong):
    t = _trace(QUARTERS, ("table", "Pay, EUR m", [["EUR m", "H1 2025", "H2 2025", "2025"], ["Nurses", "4.7", "5.4", year], ["Doctors", "3.7", "3.9", "7.6"]]))
    assert [x.item.shown for x in t.wrong] == wrong and len(t.traced) == 6 - len(wrong), [(x.item.shown, x.state, x.why) for x in t.found]
    assert not wrong or "10.1" in _wrong(t)[0]


def test_a_running_total_needs_three_figures(here):
    """1.2 and 1.6 add up to 2.8, which is what the row under it holds: two figures in each other's place, no running total."""
    t = _trace({"a.csv": "EUR m,2025,2026\nRevenue,8.0,8.9\nEBITDA,1.2,1.6\nNet debt,3.08,2.79\n"},
               ("table", "Key figures, EUR m", [["EUR m", "2025", "2026"], ["Revenue", "8.0", "8.9"], ["EBITDA", "1.2", "2.8"], ["Net debt", "3.1", "1.6"]]))
    assert sorted(x.item.shown for x in t.wrong) == ["1.6", "2.8"]


@pytest.mark.parametrize("head", ["Savings, EUR m", "What we have put by, EUR m", "Savings since the start, EUR m"])
def test_one_wrong_point_of_a_running_total_is_not_traced(here, head):
    files = {"s.csv": "EUR m,2024,2025,2026\nSavings,2.0,3.1,4.2\n"}
    assert len(_trace(files, ("bars", head, ["2024", "2025", "2026"], {"Savings": [2.0, 5.1, 9.3]})).traced) == 3
    t = _trace(files, ("bars", head, ["2024", "2025", "2026"], {"Savings": [2.0, 5.1, 3.9]}))
    assert not any(x.item.shown == "3.9" for x in t.traced)


def test_a_figure_that_stands_in_the_year_of_its_heading(here):
    """"20" is part of "2026": Plant B was read as a sentence and counted for nothing."""
    t = _trace({"plants.csv": "Plant,Output 2026\nPlant A,30\nPlant B,20\n"}, ("table", "", [["Plant", "Output 2026"], ["Plant A", "20"], ["Plant B", "20"]]))
    assert [x.state for x in t.found] == ["differs", "traced"]


def test_a_workbook_cell_shown_in_thousands(here):
    import openpyxl
    from pptx import Presentation
    wb = openpyxl.Workbook()
    for row in (["EUR", "2024", "2025"], ["Revenue", 212400, 231000], ["Costs", 150200, 161900]):
        wb.active.append(row)
    for row in wb.active["B2:C3"]:
        for c in row:
            c.number_format = "#,##0,"
    wb.save("b.xlsx")
    for head, rows, wrong in (("EUR k", [["Revenue", "212", "231"], ["Costs", "150", "162"]], 0), ("EUR k", [["Revenue", "212", "231"], ["Costs", "150", "126"]], 1)):
        p = K.make(K.Case("x", "", "", {}, [("The year", [("table", f"Key figures, {head}", [[head, "2024", "2025"], *rows])])], made="plain"), here)
        t = D._trace(Presentation(str(p)), [D._Source("b.xlsx", "b.xlsx")], ())
        assert len(t.wrong) == wrong and len(t.traced) == 4 - wrong
        facts = D._facts(D._Source("b.xlsx", "b.xlsx"))[0]
        assert facts[1].value == 231000


# ------------------------------------------------------------------------------- differences and tables in another language
NETWORK = {"n.csv": "Region,Income 2024,Income 2025,Costs 2024,Costs 2025\nZurich,148200,151900,92400,95100\nBern,88100,86700,61300,62900\nVaud,79400,83200,54800,55700\nTicino,31200,29800,27900,28300\nBasel,69800,72100,46100,46900\n"}


def _left(last):
    rows = [["Zurich", "151,900", "95,100"], ["Bern", "86,700", "62,900"], ["Vaud", "83,200", "55,700"], ["Ticino", "29,800", "28,300"]]
    return ("table", "What the regions leave in 2025", [["Region", "Income", "Costs", "Left"], *[[*r, x] for r, x in zip(rows, last)]])


def test_what_is_left_is_of_one_year(here):
    t = _trace(NETWORK, _left(["56,800", "23,800", "27,500", "1,500"]))
    assert len(t.traced) == 8 and not t.wrong, [(x.item.shown, x.state, x.why) for x in t.found]          # what is left is not worked out
    t = _trace(NETWORK, _left(["59,500", "25,400", "28,400", "1,900"]))      # the income of 2025 less the costs of 2024
    assert not t.wrong and [x.item.shown for x in t.untraced] == ["59,500", "25,400", "28,400", "1,900"]


@pytest.mark.parametrize("say", ["Ticino left 1,900 in 2025.", "Zurich keeps 59,500 in 2025."])
def test_words_with_a_difference_of_two_years_are_not_traced(here, say):
    assert not _trace(NETWORK, ("words", [say])).traced


TITLES = {"arabic": "2025", "greek": "2025", "french": "Produits et charges par région en 2025", "german": "Erträge und Aufwand je Region 2025"}          # they say which language the names are in
OTHER_NAMES = {
    "arabic": (["المنطقة", "الدخل", "التكاليف"], ["زيورخ", "برن", "فو", "تيتشينو"]), "french": (["Région", "Produits", "Charges"], ["Zurich", "Berne", "Vaud", "Tessin"]),
    "german": (["Region", "Erträge", "Aufwand"], ["Zürich", "Bern", "Waadt", "Tessin"]), "greek": (["Περιοχή", "Έσοδα", "Έξοδα"], ["Ζυρίχη", "Βέρνη", "Βω", "Τιτσίνο"])}


@pytest.mark.parametrize("which", OTHER_NAMES)
def test_a_table_with_names_in_another_language_is_laid_over_its_source(here, which):
    head, names = OTHER_NAMES[which]
    rows = [["151,900", "95,100"], ["86,700", "62,900"], ["83,200", "55,700"], ["29,800", "28,300"]]
    table = lambda rs: ("table", TITLES[which], [head, *[[n, *r] for n, r in zip(names, rs)]])
    t = _trace(NETWORK, table(rows))
    assert len(t.traced) == t.total == 8, [(x.item.shown, x.state, x.why) for x in t.found]
    t = _trace(NETWORK, table([["83,200", "95,100"], rows[1], ["151,900", "55,700"], rows[3]]))          # the income of two regions in each other's place
    assert not t.wrong and not [x for x in t.traced if x.item.shown in ("83,200", "151,900")]


def test_an_odd_figure_in_a_line_of_another_language_is_held_against_its_cell(here):
    files = {"s.csv": "Measure,2023,2024,2025\nNet sales (SAR thousand),184200,201500,228400\nStores,44,47,51\n"}
    t = _trace(files, ("table", "المبيعات", [["مليون ريال", "2023", "2024", "2025"], ["صافي المبيعات", "184.2", "210.5", "228.4"]]))
    assert [x.state for x in t.found if x.item.shown == "210.5"] != ["traced"]
    assert any("201,500" in x.why or "201500" in x.why or x.should.replace(",", "").startswith("2015") for x in t.found if x.item.shown == "210.5"), [(x.item.shown, x.state, x.why, x.should) for x in t.found]


# ------------------------------------------------------------------------------- which year a figure in words is of
POTTERY = {"g.csv": "Measure,2023,2024,2025\nBreakage rate,0.0412,0.0467,0.0384\nRecycled share,0.312,0.287,0.341\nNet sales (GBP thousand),52100,54800,57900\nGlaze cost (GBP thousand),4390,4020,3840\n"
                    "Repair cost (GBP thousand),4210,4675,3840\nStaff,812,843,874\nBottles filled,6915000,7215000,7864000\nCracks,2184,2057,1893\nGuests from abroad,4410,4985,5230\n"}


@pytest.mark.parametrize("say", [
    "The breakage rate fell to 3.8%, below its 2023 level.", "The breakage rate fell to 3.8%, below 2023.", "The recycled share rose to 34.1%, above its 2023 level.", "Net sales rose to £57.9m, topping the 2023 peak.",
    "Staff rose to 874, topping the 2023 level.", "Glaze cost fell to £3.8m, beneath its 2023 level.", "Net sales rose to £57.9m and beat 2023.", "Staff rose to 874, well clear of the 2024 number.", "Glaze cost fell 13% below 2023.",
])
def test_a_year_that_is_only_compared_with_is_not_when_the_figure_was(here, say):
    t = _trace(POTTERY, ("words", [say]))
    assert t.total == 1 and not t.wrong and t.traced, [(x.item.shown, x.item.period, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("say", ["Die Bruchquote sank auf 3,8 %, unter das Niveau von 2023.", "Die Mitarbeiterzahl stieg auf 874, über den Wert von 2023.", "Der Umsatz stieg auf 57,9 Mio. EUR und übertraf 2023.",
                                 "Le taux de casse est tombé à 3,8 %, sous le niveau de 2023.", "Les ventes ont atteint 57,9 M€, plus que le pic de 2023."])
def test_a_year_that_is_only_compared_with_in_german_and_french(here, say):
    files = {"g.csv": "Kennzahl;2023;2024;2025\nBruchquote;4,12%;4,67%;3,84%\nMitarbeiterzahl;812;843;874\nUmsatz (Mio. EUR);52,1;54,8;57,9\n", "f.csv": "Mesure;2023;2024;2025\nTaux de casse;4,12%;4,67%;3,84%\nVentes (M€);52,1;54,8;57,9\n"}
    t = _trace(files, ("words", [say]))
    assert t.total == 1 and not t.wrong, [(x.item.shown, x.item.period, x.state, x.why) for x in t.found]
    assert t.traced or t.found[0].remark and "3,84%" in t.found[0].why, [(x.item.shown, x.state, x.why) for x in t.found]          # "tombé .. sous le niveau" is more than the source says: its line is named


@pytest.mark.parametrize("say,right", [("The breakage rate was 3.8% in 2023.", "0.0412"), ("Staff rose to 874 in 2024, topping the 2023 level.", "843"), ("In 2024 net sales were £57.9m.", "54800"),
                                       ("Repair cost was £3.4m.", "3840"), ("Repair cost was £3.8bn.", "3840"), ("Bottles filled were 7.68 million.", "7864000"), ("Bottles filled were 7.68 million in 2025.", "7864000"),
                                       ("The breakage rate is 8.34% in 2025.", "0.0384")])
def test_a_figure_of_no_year_of_its_row_is_not_passed(here, say, right):
    t = _trace(POTTERY, ("words", [say]))
    if say.startswith("Bottles filled"):                         # without a year too: it is the figure of none of them, and the newest is named
        assert len(t.wrong) == 1 and right in _wrong(t)[0], [(x.item.shown, x.item.period, x.state, x.why) for x in t.found]
    else:                                                        # no year on the slide, a decimal for a percentage, £ for GBP, a verb: open
        assert not t.wrong and len(_open(t)) == 1 and right in _open(t)[0][1].replace(",", ""), [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("say,new", [("Cracks fell to 2,057.", "1893"), ("Guests from abroad rose to 4,985.", "5230"), ("Staff rose to 843, more than in 2023.", "874"), ("The recycled share fell to 28.7%.", "0.341")])
def test_the_figure_of_an_older_year_is_not_traced_without_its_year(here, say, new):
    t = _trace(POTTERY, ("words", [say]))
    assert not t.traced and not t.wrong and new in t.found[0].why, [(x.item.shown, x.state, x.why) for x in t.found]


# ------------------------------------------------------------------------------- units, months, changes
SCALES = {"a.csv": "Region,Sales EUR\nAlps,8412345.1\nCoast,10233410.5\nTotal,18645755.6\n", "c.csv": "\"Cargo, thousand tonnes\",2024,2025\nGrain,19440,20885\nOre,8120,8455\n",
          "o.csv": "Hotel,2024,2025\nOccupancy,0.744,0.768\nRepeat rate,1.104,1.117\nNet revenue retention,1.02,1.08\n", "m.csv": "Shop,Margin\nQuay,0.38\nHill,0.41\n"}


@pytest.mark.parametrize("say,state", [
    ("Total sales were €18.6m.", "traced"), ("Total sales were €18.65bn.", "differs"), ("Sales in the Alps were €8.41bn.", "differs"), ("Sales in the Alps were €8.41k.", "differs"), ("Sales in the Alps were €8.41m.", "traced"),
    ("We moved 20.9 million tonnes of grain in 2025.", "traced"), ("Grain, 2025: 20.9 thousand tonnes.", "differs"), ("Occupancy was 76.8% in 2025.", "traced"), ("Occupancy was 76.3% in 2025.", "untraced"),
    ("The repeat rate was 111.7% in 2025.", "traced"), ("The repeat rate was 117.1% in 2025.", "untraced"), ("Net revenue retention was 108% in 2025.", "traced"), ("Net revenue retention was 118% in 2025.", "untraced"),
    ("The margin of Quay was 38.0%.", "traced"), ("Quay keeps 38.0% of its sales.", "untraced"), ("Quay keeps 43.0% of its sales.", "untraced"),
])
def test_slips_of_scale_and_shares_stored_as_decimals(here, say, state):
    t = _trace(SCALES, ("words", [say]))
    assert [x.state for x in t.found] == [state], [(x.item.shown, x.state, x.why) for x in t.found]


MONTHLY = {"m.csv": "EUR k,Jan 2025,Feb 2025,Mar 2025,Apr 2025\nSales,310,290,330,340\nCosts,250,240,260,265\n"}


def test_a_month_without_its_year_is_the_only_one_the_sources_have(here):
    good = [["EUR k", "Jan", "Feb", "Mar"], ["Sales", "310", "290", "330"], ["Costs", "250", "240", "260"]]
    assert len(_trace(MONTHLY, ("table", "Three months", good)).traced) == 6
    t = _trace(MONTHLY, ("table", "Three months", [good[0], ["Sales", "290", "310", "330"], good[2]]))
    assert [x.item.shown for x in t.wrong] == ["290", "310"] and len(t.traced) == 4 and "jan\"" not in str([x.why for x in t.found])
    two = {"m.csv": "EUR k,Jan 2024,Feb 2024,Jan 2025,Feb 2025\nSales,300,280,310,290\n"}
    t = _trace(two, ("table", "Two months", [["EUR k", "Jan", "Feb"], ["Sales", "300", "280"]]))
    assert not t.wrong


RATES_3 = {"p.csv": "EUR m,2022,2023,2024,2025\nNet interest margin,2.05%,2.12%,2.20%,2.31%\nRevenue,200.0,212.4,231.0,247.7\nEBIT,24.0,25.1,29.8,37.7\nBreakage rate,8.0%,6.1%,5.0%,3.8%\nStaff,200,205,217,230\n"}


@pytest.mark.parametrize("say,state", [
    ("The net interest margin widened to 2.31%.", "traced"), ("The net interest margin widened to 2.41% in 2025.", "untraced"), ("The breakage rate fell 4.2 points in three years.", "untraced"), ("The breakage rate fell 4.2% in three years.", "untraced"),
    ("The breakage rate fell by 1.2% in 2025.", "untraced"), ("The breakage rate fell by 1.2 points in 2025.", "traced"), ("Staff grew by 13 people in a year.", "untraced"), ("Staff grew by 40 people in three years.", "untraced"), ("Staff grew 15% in three years.", "untraced"),
])
def test_changes_over_a_time_that_is_said(here, say, state):
    t = _trace(RATES_3, ("words", [say]))
    assert [x.state for x in t.found] == [state], [(x.item.shown, x.state, x.why) for x in t.found]


def test_a_table_of_growth_is_worked_out(here):
    for title in ("Growth on the year before", "Change vs 2024"):
        t = _trace(RATES_3, ("table", title, [["", "2025"], ["Revenue", "7.2%"], ["EBIT", "26.5%"]]))
        assert len(t.traced) == 2, [(x.item.shown, x.state, x.why) for x in t.found]


# ------------------------------------------------------------------------------- whose figure it is, and what was only wanted, assumed or claimed
OURS = {"o.csv": "Measure,2025\nCustomers,541\nFTE,1240\nBranches,140\nStaff,1856\nClients,300000\nSites,90\nBeds,875\n"}


@pytest.mark.parametrize("say", ["Rival Aldra serves 300,000 clients with 1,856 staff.", "Aldra runs 90 sites with 875 beds.", "Post offices manage with 140 branches and 1,856 staff.",
                                 "Kvist: the competitor serves 541 customers with 1,240 FTE.", "Our largest competitor has 140 branches and 1,856 staff."])
def test_who_it_is_about_holds_for_the_whole_sentence(here, say):
    t = _trace(OURS, ("words", ["We serve 541 customers with 1,240 FTE.", say]))
    assert [x.item.shown for x in t.traced] == ["541", "1,240"], [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("say", ["We serve 300,000 clients with 1,856 staff.", "The group runs 90 sites with 875 beds.", "We run 140 branches with 1,856 staff."])
def test_our_own_sentence_is_traced(here, say):
    t = _trace(OURS, ("words", [say]))
    assert len(t.traced) == t.total == 2, [(x.item.shown, x.state, x.why) for x in t.found]


REGIONS = {"r.csv": "Region,Sales 2025 (EUR m),Cost 2025 (EUR m)\nNorth,42,30\nSouth,21,15\n"}


@pytest.mark.parametrize("say,state", [
    ("The North sells EUR 30m.", "untraced"), ("The North made EUR 30m of revenue.", "untraced"), ("The South brought in EUR 15m.", "untraced"), ("The South earns EUR 15m.", "untraced"), ("The North sold EUR 46m.", "untraced"),
    ("The North sells EUR 42m.", "traced"), ("The North brought in EUR 42m.", "traced"), ("The North spent EUR 30m.", "traced"), ("Costs in the South are EUR 15m.", "traced"),
])
def test_a_verb_says_which_column_it_is(here, say, state):
    t = _trace(REGIONS, ("words", [say]))
    assert [x.state for x in t.found] == [state], [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("say,state", [("The North sold EUR 46m and we assume 3% growth.", "untraced"), ("The North sold EUR 46m (assumption: 3% growth).", "untraced"), ("Assumptions: sales in the North were EUR 46m.", "untraced"),
                                       ("We assume sales of EUR 50m in the North in 2027.", "traced")])
def test_an_assumption_is_only_about_its_own_figure(here, say, state):
    t = _trace(REGIONS, ("words", [say]))
    assert t.found[0].state == state, [(x.item.shown, x.state, x.why) for x in t.found]
    assert all(x.state == "traced" for x in t.found[1:])


WANTED = {"k.csv": "Measure,2025,Target 2027\nNPS,38,45\nComplaints,410,300\nCosts (EUR m),7.9,6.5\nOn-time delivery,91%,95%\n"}


@pytest.mark.parametrize("say", ["NPS has to rise to 45.", "Complaints have to come down to 300.", "Costs have to fall to EUR 6.5m.", "On-time delivery has to improve to 95%.", "NPS must go up to 45.", "On-time delivery needs to rise to 95% by 2027."])
def test_what_has_to_be_reached_comes_from_the_goals(here, say):
    t = _trace(WANTED, ("words", [say]))
    assert len(t.traced) == 1, [(x.item.shown, x.state, x.why) for x in t.found]
    only_now = {"k.csv": "\n".join(line.rpartition(",")[0] for line in WANTED["k.csv"].splitlines()) + "\n"}
    assert not _trace(only_now, ("words", [say])).wrong


def test_what_is_wanted_is_still_no_state(here):
    assert _trace(WANTED, ("words", ["NPS is 45."])).wrong


LIMITS = {"b.md": "The bank asks for a leverage below 3.0x; we stand at 2.4x. Occupancy must stay above 80%; it is 76%. Sick leave may not pass 5%.\n"}


def test_a_limit_is_not_what_it_is(here):
    t = _trace(LIMITS, ("words", ["Leverage stands at 3.0x.", "Occupancy is 80%.", "Sick leave is 5%."]))
    assert not t.traced and [x.item.shown for x in t.differs] == ["3.0x", "80%"], [(x.item.shown, x.state, x.why) for x in t.found]
    assert "2.4x" in D._wrong_said(t.differs[0]) and "76%" in D._wrong_said(t.differs[1])          # what it is, and not the limit; no source says how high the sick leave is
    t = _trace(LIMITS, ("words", ["Leverage stands at 2.4x.", "Occupancy is 76%.", "The limit for leverage is 3.0x.", "Sick leave may not pass 5%.", "Leverage is 2.4x, below the 3.0x the bank asks for."]))
    assert len(t.traced) == t.total, [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("figures,excused", [({"price rise": ("12%", "assumed")}, False), ({"snacks": ("12%", "6 / 50")}, True), ({"lift": ("12%", "(43 - 31) / 100")}, True), ({"snacks share": ("12%", "assumed")}, True)])
def test_a_claim_excuses_only_its_own_figure(here, figures, excused):
    """An assumption is about the figure it is named after. A sum that works out may be this figure's under any name: then it is not called wrong,
    and it is not traced either while no source has its numbers."""
    with open("s.csv", "w", encoding="utf-8") as f:
        f.write("Category,Private label share\nDairy,31%\nSnacks,0%\nFrozen,0%\n")
    d = Deck()
    d.given("s.csv")
    d.figures(figures)
    p = d.page("Private label share by category", source="Company figures")
    p.table(p.body, [["Category", "Private label share"], ["Dairy", "31%"], ["Snacks", "12%"], ["Frozen", "0%"]], title="Share by category")
    faults, said = saved(d, "claim.pptx")
    assert bool([w for _, w in faults if "the slide says" in w]) is not excused, (faults, said)
    if excused:
        assert "s.csv says" in said, said
    if "6 / 50" in str(figures) or "43 - 31" in str(figures):
        assert "12%" in [x.item.shown for x in d._trace.untraced], said


# ------------------------------------------------------------------------------- growth kept as a bare number, and what is told
@pytest.mark.parametrize("say,state", [("Revenue grew 12.5% in 2025.", "traced"), ("Revenue grew 12.5% to EUR 4,200,000 in 2025.", "traced"), ("Revenue grew 21.5% in 2025.", "untraced"), ("Headcount grew 12.5% in 2025.", "untraced")])
def test_a_row_called_growth_is_that_of_the_rows_over_it(here, say, state):
    t = _trace({"m.csv": "EUR,2025,2026\nRevenue,4200000,4725000\nCosts,3100000,3487500\nGrowth,0.125,\nDiscount rate,0.08,\n"}, ("words", [say]))
    assert t.found[0].state == state, [(x.item.shown, x.state, x.why) for x in t.found]


def test_the_writer_is_told_where_a_figure_stands_under_another_name():
    from meshpool_harness import deck_trace as DT
    figure = {"slide": 2, "shown": "EUR 2.9m", "label": "Research cost", "told": False}
    said = lambda **more: DT.tell({"files": [{"file": "d.pptx", "figures": {"tell": [{**figure, **more}], "sources": [{"kind": "file", "name": "f.md"}], "why_unread": []}}]})
    assert "not found under the name they have on the slide (looked at: f.md), and" in said() and "none of the sources" not in said()
    told = said(near='EUR 2.9m is in f.md for another one: line 1, "Marketing cost EUR 2.9m."')
    assert "Marketing cost EUR 2.9m." in told and "not found under the name they have on the slide (looked at: f.md)" in told


def test_an_assumption_beside_another_value_in_a_source_is_said_in_the_line():
    from meshpool_harness import checks as CK
    line = CK._traced_said({"source": True, "done": 4, "total": 4, "slides": [], "unread": [], "differ": [[[2], "", "facts.md"]]})
    assert "facts.md has another figure than slide 2" in line


# ------------------------------------------------------------------------------- the column, the title and the rows beside it say what is measured
BANK = {"branches.csv": "Region,Income 2024 (CHF k),Income 2025 (CHF k),Cost/income 2025\nZurich,148200,151900,0.626\nBern,88100,86700,0.725\nVaud,79400,83200,0.669\nTicino,31200,29800,0.950\n",
        "notes.md": "The board wants a cost/income ratio of 60% by 2028.\n"}


@pytest.mark.parametrize("head", ["Income, CHF m", "Income 2025, CHF m", "Income"])
@pytest.mark.parametrize("cells,wrong", [((151.9, 86.7, 83.2, 29.8), {}), ((151.9, 68.7, 83.2, 29.8), {"68.7": "86,700"}), ((151.9, 86.7, 38.2, 29.8), {"38.2": "83,200"}), ((86.7, 151.9, 83.2, 29.8), {"86.7": "151,900", "151.9": "86,700"})])
def test_the_rest_of_a_column_says_its_year(here, head, cells, wrong):
    t = _trace(BANK, ("table", "By region" if "CHF" in head else "By region, CHF m", [["Region", head], *[[r, str(c)] for r, c in zip(("Zurich", "Bern", "Vaud", "Ticino"), cells)]]))
    told = {x.item.shown: x.should.replace("151900", "151,900").replace("86700", "86,700").replace("83200", "83,200").split(" ")[0] for x in t.wrong}
    assert told == (wrong if "2025" in head else {}) and {x.item.shown for x in t.wrong + t.untraced} == set(wrong), [(x.item.shown, x.state, x.why) for x in t.found]          # without a year on the slide it stays open
    assert len(t.traced) == t.total - len(wrong)


@pytest.mark.parametrize("title", ["Cost/income ratio by region against the goal, %", "Cost/income ratio by region vs target, %", "Cost/income ratio by region and the 60% target, %", "Cost/income ratio by region, %"])
def test_a_title_that_names_the_goal_makes_no_goal_of_the_other_series(here, title):
    chart = lambda vaud: ("bars", title, ["Zurich", "Bern", "Vaud", "Ticino"], {"2025": [62.6, 72.5, vaud, 95.0], "Goal": [60, 60, 60, 60]})
    t = _trace(BANK, chart(69.6))                                # 0.669 without a percent sign: the bars beside it show how the table is written
    named = [x.item.shown for x in t.wrong]
    assert named == ([] if "goal" in title or "target" in title else ["69.6"]) and "69.6" not in [x.item.shown for x in t.traced]          # beside a goal it is open which is meant
    t = _trace(BANK, chart(66.9))
    assert len(t.traced) == t.total == 5, [(x.item.shown, x.state, x.why) for x in t.found]


TIDY = {"s.csv": "Shop,Region,Year,Sales EUR k,Staff\nLeeds,North,2024,5100,14\nLeeds,North,2025,5722,17\nDover,South,2024,4100,33\nDover,South,2025,4310,35\nTruro,West,2024,2920,21\nTruro,West,2025,3050,22\n"}


@pytest.mark.parametrize("title,lead", [("Sales by shop", ""), ("Good places pay", ""), ("", "Shops in good places do better"), ("Where the money comes from", "Leeds did well")])
def test_neighbours_count_whatever_stands_over_the_table(here, title, lead):
    rows = lambda *v: ("table", title, [["Shop", "Sales 2024, EUR k", "Sales 2025, EUR k", "Staff 2025"], ["Leeds", "5,100", v[0], "17"], ["Dover", "4,100", v[1], "35"], ["Truro", "2,920", v[2], "22"]])
    text = [("words", [lead])] if lead else []
    t = _pages(TIDY, [("Shops", [*text, rows("5,759", "4,347", "3,087")])])          # a whole year that differs: told, each with its own value
    assert [x.item.shown for x in t.differs] == ["5,759", "4,347", "3,087"], [(x.item.shown, x.state, x.why) for x in t.found]
    t = _pages(TIDY, [("Shops", [*text, rows("5,759", "4,310", "3,050")])])
    assert [x.item.shown for x in t.wrong] == ["5,759"], [(x.item.shown, x.state, x.why) for x in t.found]
    t = _pages(TIDY, [("Shops", [*text, rows("5,722", "4,310", "3,050")])])
    assert len(t.traced) == t.total == 9, [(x.item.shown, x.state, x.why) for x in t.found]


def test_another_measure_beside_right_rows_is_still_not_accused(here):
    t = _trace(TIDY, ("table", "Shops", [["Shop", "Sales 2025, EUR k", "Savings"], ["Leeds", "5,722", "310"], ["Dover", "4,310", "120"], ["Truro", "3,050", "95"]]))
    assert not t.wrong


def test_worked_out_figures_beside_a_long_list_are_read_in_time(here):
    """40 slides with 640 worked-out figures beside 2,000 rows took 47 s: each looked at every row of the list again. A quarter of that here."""
    import time
    n = lambda i, y, k: (1000 + (i * 7919 + y * 6151) % 8000, 800 + (i * 5501 + y * 977) % 7000, 3 + (i * 31 + y) % 57)[k]
    text = "Shop,Region,Year,Sales EUR k,Cost EUR k,Staff\n" + "".join(f"Shop {i + 1},{('North', 'South', 'East', 'West')[i % 4]},{2024 + y},{n(i, y, 0)},{n(i, y, 1)},{n(i, y, 2)}\n" for i in range(1000) for y in (0, 1))
    pages = [("Sales by shop", [("table", "", [["Shop", "Sales 2025, EUR k", "Profit 2025, EUR k", "Sales per head 2025, EUR k"],
                                               *[[f"Shop {i + 1}", f"{n(i, 1, 0):,}", f"{n(i, 1, 0) - n(i, 1, 1):,}", f"{n(i, 1, 0) / n(i, 1, 2):.1f}"] for i in range(s * 8, s * 8 + 8)]])]) for s in range(10)]
    start = time.process_time()
    t = _pages({"shops.csv": text}, pages)
    assert not t.wrong and len(t.traced) >= 70 and time.process_time() - start < 5, f"{time.process_time() - start:.1f} s for {t.total} figures"


# ------------------------------------------------------------------------------- figures a reader works out from two others
BOOKS = {"s.csv": "GBP m,2024,2025\nIncome,410.0,423.7\nCosts,405.1,431.9\nSurplus / (deficit),4.9,-8.2\n",
         "r.csv": "Region,Income 2024 (CHF m),Income 2025 (CHF m),Cost 2025 (CHF m)\nZurich,148.2,151.9,95.1\nBern,88.1,86.7,62.9\nVaud,79.4,83.2,55.7\nTotal,315.7,321.8,213.7\n",
         "b.csv": "EUR m,Budget 2025,Actual 2025\nRevenue,120.0,126.0\nEBITDA,21.5,20.0\n", "u.csv": "Country,Users,Paying users\nFrance,42000,3360\nSpain,30000,1500\n"}


@pytest.mark.parametrize("say,state", [
    ("The trust closed the year with a deficit of GBP 8.2m.", "untraced"), ("The surplus was GBP 8.2m.", "untraced"), ("The surplus was GBP 4.9m in 2024.", "traced"), ("The deficit was GBP 4.9m in 2024.", "untraced"), ("The deficit was GBP 2.8m.", "untraced"),
    ("Costs of CHF 213.7m against income of CHF 321.8m leave CHF 108.1m.", "untraced"), ("Costs of CHF 213.7m against income of CHF 321.8m leave CHF 118.1m.", "untraced"),
    ("Bern's income fell by CHF 1.4m.", "traced"), ("Bern's income rose by CHF 1.4m.", "untraced"), ("Bern's income fell by CHF 2.4m.", "untraced"), ("Vaud's income rose by CHF 3.8m.", "traced"),
    ("EBITDA missed the budget by EUR 1.5m.", "untraced"), ("Revenue beat the budget by EUR 6.0m.", "untraced"), ("Revenue beat the budget by 5%.", "untraced"), ("EBITDA missed the budget by EUR 2.5m.", "untraced"),
    ("8% of users in France pay.", "untraced"), ("5% of users in Spain pay.", "untraced"), ("8% of users in Spain pay.", "untraced"), ("Zurich brings 47% of income.", "traced"),
])
def test_what_is_worked_out_from_two_figures_of_the_source(here, say, state):
    t = _trace(BOOKS, ("words", [say]))
    assert t.found[-1].state == state, [(x.item.shown, x.state, x.why, x.should) for x in t.found]
    assert all(x.state == "traced" for x in t.found[:-1])


@pytest.mark.parametrize("bern,wrong", [(27, []), (31, ["31"])])
@pytest.mark.parametrize("title", ["Share of income, 2025, %", "Share of total income in 2025, %"])
def test_a_chart_of_shares_is_worked_out_from_the_column(here, title, bern, wrong):
    t = _trace(BOOKS, ("bars", title, ["Zurich", "Bern", "Vaud"], {"2025": [47, bern, 26]}))
    assert [x.item.shown for x in t.untraced] == wrong and not t.wrong, [(x.item.shown, x.state, x.why) for x in t.found]


def test_a_total_that_does_not_fit_is_not_wrong(here):
    costs = {"c.csv": "Cost,EUR m 2025\nPay,54.2\nEnergy,30.1\n"}
    rows = lambda n: ("table", "Costs 2025, EUR m", [["Cost", "2025"], ["Pay", "54.2"], ["Rent", n], ["Energy", "30.1"], ["Total", "94.4"]])
    t = _trace(costs, rows("11.0"))
    assert not t.wrong and [x.item.shown for x in t.untraced] == ["11.0", "94.4"]          # how the rows of a table belong together is a guess, and they are not added up
    assert not _trace(costs, rows("10.1")).wrong


@pytest.mark.parametrize("nurses,wrong", [("10.1", []), ("11.0", ["11.0"])])
def test_the_right_total_is_not_blamed_for_a_wrong_row(here, nurses, wrong):
    t = _trace({"h.csv": "Staff group,FTE 2024,FTE 2025\nDoctors,5.2,5.4\nNurses,9.8,10.1\nTherapists,3.1,3.0\n"},
               ("table", "Staff", [["Staff group", "FTE 2025"], ["Doctors", "5.4"], ["Nurses", nurses], ["Therapists", "3.0"], ["Total", "18.5"]]))
    assert [x.item.shown for x in t.wrong] == wrong, [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("say,state", [("Electric cars make up 18% of the fleet at the end of 2024.", "untraced"), ("Electric cars made up 11% of the fleet at the end of 2024.", "traced"), ("Electric cars are up 18% on the end of 2024.", "untraced")])
def test_to_make_up_is_no_rise(here, say, state):
    t = _trace({"t.md": "Electric cars make up 18% of the fleet at the end of 2025, against 11% at the end of 2024.\n"}, ("words", [say]))
    assert [x.state for x in t.found] == [state], [(x.item.shown, x.state, x.why) for x in t.found]


VISITS = {"sites.csv": "Site,Area,Year,Visits,Staff\nAshby,North,2024,18420,41\nAshby,North,2025,19360,43\nDunmore,South,2024,22750,52\nDunmore,South,2025,24180,55\nDunmore,East,2024,900,5\nDunmore,East,2025,950,5\nCorwen,West,2024,12110,29\nCorwen,West,2025,11870,28\n"}


@pytest.mark.parametrize("say,state", [("Visits in Ashby rose by 940.", "untraced"), ("Visits in Ashby rose by 490.", "untraced"), ("Visits in Corwen fell by 240.", "untraced"), ("Corwen's visits fell by 2%.", "untraced"),
                                       ("Visits in Corwen fell by 420.", "untraced"), ("Visits in Dunmore rose by 1,430.", "untraced"), ("Visits in Ashby could rise by 490.", "untraced")])
def test_a_change_from_a_list_with_a_row_for_each_year(here, say, state):
    t = _trace(VISITS, ("words", [say]))
    assert [x.state for x in t.found] == [state], [(x.item.shown, x.state, x.why) for x in t.found]


PLAN = {"plan.md": "# Works plan\n\nThe bank asks for a net debt below 3.5x EBITDA; we stand at 2.6x.\n\nOn-time delivery is 88%, and it has to reach 94% by 2027.\n", "m.csv": "EUR k,2024,2025\nMilk,4120,4390\n"}


@pytest.mark.parametrize("say,states", [
    ("Net debt stands at 2.6x EBITDA.", ["traced"]), ("Net debt stands at 2.9x EBITDA, and the bank asks for less than 3.5x.", ["untraced", "untraced"]),
    ("On-time delivery has to rise from 88% to 94%.", ["traced", "traced"]), ("On-time delivery has to rise from 83% to 94%.", ["untraced", "traced"]), ("On-time delivery is 94%.", ["untraced"]),          # both sentences of the source say more than this check understands
])
def test_what_a_plan_says_of_today_counts(here, say, states):
    t = _trace(PLAN, ("words", [say]))
    assert [x.state for x in t.found] == states, [(x.item.shown, x.state, x.why) for x in t.found]


CANTONS = {"b.csv": "Region,Income 2024 (CHF k),Income 2025 (CHF k),Costs 2025 (CHF k)\nZurich,148200,151900,95100\nBern,88100,86700,62900\nTotal,236300,238600,158000\n"}


@pytest.mark.parametrize("say,found", [
    ("Le chiffre d'affaires de Zurich atteint 151,9 millions de francs en 2025.", True), ("Les coûts de Berne sont de 62,9 millions de francs.", True), ("Der Ertrag in Bern liegt bei 86,7 Mio. CHF.", True),
    ("بلغت تكاليف برن 62.9 مليون فرنك", True), ("Les coûts de Zurich sont de 62,9 millions de francs.", False), ("Les coûts de Berne sont de 86,7 millions de francs.", False),
    ("Le chiffre d'affaires de Berne atteint 151,9 millions de francs.", False), ("Le chiffre d'affaires de Lausanne atteint 151,9 millions de francs.", False), ("Der Ertrag in Bern liegt bei 62,9 Mio. CHF.", False),
])
def test_a_statement_in_another_language_than_its_table(here, say, found):
    """No word of it but the canton is in the source, so its value proves nothing: "Les coûts" beside the 151,900 of the income would pass as
    well. The line that has the value is named, and the person can compare the two."""
    t = _trace(CANTONS, ("words", [say]))
    assert not t.wrong and not t.traced and (not found or "b.csv" in t.found[0].why), [(x.item.shown, x.state, x.why) for x in t.found]


HOTEL = {"hotel.md": "The hotel has 252 rooms and sold 71% of the nights in 2025, up from 66% in 2024. The average rate was EUR 142 a night, up from EUR 131. Staff: 118.\n"}
GRID = {"grid.csv": "Month,Load GWh,Wind GWh,Solar GWh\nJan 2025,412,96,8\nFeb 2025,377,88,14\nMar 2025,361,71,29\nApr 2025,318,60,44\n"}
COSTS = {"co.csv": "EUR k,2024,2025\nMaterials,41200,43900\nWages,28700,30150\nTransport,9400,8800\nTotal,79300,82850\n"}


@pytest.mark.parametrize("files,say,states", [
    (HOTEL, "The average rate was EUR 142", ["traced"]), (HOTEL, "The average rate rose from EUR 131 to EUR 142", ["traced", "traced"]), (HOTEL, "The average rate was EUR 152 a night", ["differs"]),
    (GRID, "Load in the first quarter came to 1,150 GWh, of which wind gave 255 GWh", ["traced", "traced"]), (GRID, "Wind gave 255 GWh in the first quarter", ["traced"]), (GRID, "Load in Q1 was 1,150 GWh", ["untraced"]),
    (GRID, "Load over the season came to 1,150 GWh", ["untraced"]), (GRID, "Wind gave 60 GWh in April", ["traced"]), (GRID, "Wind gave 66 GWh in April", ["untraced"]),
])
def test_what_it_was_before_and_a_quarter_said_in_words(here, files, say, states):
    t = _trace(files, ("words", [say]))
    assert [x.state for x in t.found] == states, [(x.item.shown, x.state, x.why) for x in t.found]


def test_savings_so_far_are_a_running_total(here):
    t = _trace({"savings.csv": "EUR m,2024,2025,2026\nSavings,2.0,3.1,4.2\n"}, ("bars", "Savings so far, EUR m", ["2024", "2025", "2026"], {"Savings": [2.0, 5.1, 9.3]}))
    assert [x.state for x in t.found] == ["traced"] * 3, [(x.item.shown, x.state, x.why) for x in t.found]


@pytest.mark.parametrize("title,page,rows", [
    ("Costs as planned, EUR m", "Costs as planned", {"Materials": [40.0, 42.5], "Wages": [29.0, 30.0]}),
    ("What was paid in cash, EUR m", "What was paid in cash", {"Materials": [39.8, 42.7], "Wages": [28.7, 30.2], "Transport": [9.1, 9.0]}),
    ("EUR m", "What was paid in cash", {"Materials": [39.8, 42.7], "Wages": [28.7, 30.2], "Transport": [9.1, 9.0]}),
])
def test_a_chart_of_something_else_with_a_few_equal_bars(here, title, page, rows):
    """A plan is no actual figure. "Paid in cash" over the names and years of the source is told with both values: that is a fair question."""
    t = _trace(COSTS, ("bars", title, ["2024", "2025"], rows), title=page)
    assert [x.item.shown for x in t.wrong] == ([] if "planned" in page else ["39.8", "42.7", "9.1", "9"]), [(x.item.shown, x.state, x.why) for x in t.found]


def test_a_wrong_bar_beside_right_ones_is_still_named(here):
    t = _trace(COSTS, ("bars", "Key figures, EUR m", ["2024", "2025"], {"Materials": [41.2, 49.3], "Wages": [28.7, 30.2], "Transport": [9.4, 8.8]}), title="Costs by kind")
    assert [x.item.shown for x in t.wrong] == ["49.3"]


def test_a_wrong_price_is_held_against_the_new_one_not_the_old_one(here):
    clinic = {"r.md": "The price of a visit was EUR 88 a day against EUR 79. The average stay was 4.6 days, compared with 5.3 days in 2023.\n"}
    t = _trace(clinic, ("words", ["The price of a visit is EUR 98"]))
    assert not t.traced and not any("EUR 79" in (x.should or "") for x in t.found), [(x.item.shown, x.state, x.should, x.why) for x in t.found]
    t = _trace(clinic, ("words", ["The average stay was 6.4 days"]))
    assert "4.6 days" in [x.should for x in t.wrong], [(x.item.shown, x.state, x.should, x.why) for x in t.found]
