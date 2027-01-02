"""A new report brings a line that the workbook has no row for, and the workbook calls its totals otherwise than the print: 9,130 stood under EBIT beside
a printed operating profit of 8,530, and nobody was told.

Door: engines.sheets.new_report.update(workbook, fin, out)["notes"]. The company is invented."""
import pytest
from openpyxl import Workbook, load_workbook

import build_desk as D
import report_pages as P
from engines.forge.common import find_soffice
from engines.sheets import new_report as N

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
PL = [("Revenue", 42000, 39000), ("Cost of sales", -25200, -23600), ("Gross profit", 16800, 15400), ("Selling and distribution expenses", -5320, -5000), ("Administrative expenses", -2350, -2400),
      ("Impairment of goodwill", -600, 0), ("Operating profit", 8530, 8000), ("Finance costs", -1480, -1500), ("Profit before tax", 7050, 6500), ("Income tax", -1721, -1600),
      ("Profit for the year", 5329, 4900)]
WITHOUT = [(a, *v) for a, *v in P.change(PL, **{"Administrative expenses": (-2950, -2400)}) if a != "Impairment of goodwill"]      # the same totals, and no new line


def _report(pl=PL):
    return P.report("AR 2025.pdf", (2025, 2024), pl, None, units="(EUR thousand)")


def _model(path, selling="Selling and distribution expenses", admin=-2400, more=()):
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    ws["A1"], ws["A2"] = "Income statement", "EUR thousand"
    ws.append(["Line", 2023, 2024, 2025])
    typed = lambda name, a, b: ws.append([name, a, b])
    total = lambda name, f: ws.append([name, *("=" + f.replace("#", c) for c in "BCD")])
    typed("Revenue", 36000, 39000), typed("Cost of sales", -22000, -23600), total("Gross profit", "#4+#5")
    typed(selling, -4700, -5000), typed("Administrative expenses", -2300, admin), typed("Other income", 0, -2400 - admin)
    total("EBIT", "SUM(#6:#9)"), typed("Finance costs", -1400, -1500), total("PBT", "#10+#11"), typed("Income tax", -1400, -1600), total("Net income", "#12+#13")
    for row in more:
        ws.append(row)
    wb.save(path)
    return str(path)


def _notes(tmp_path, src, fin):
    got = N.update(src, fin, str(tmp_path / "new.xlsx"))
    return " ".join(got["notes"]), D.worked(tmp_path / "new.xlsx")["P&L"]


def test_a_new_printed_line_without_a_row_is_told_and_the_totals_are_set_against_the_print(tmp_path):
    said, ws = _notes(tmp_path, _model(tmp_path / "m.xlsx"), _report())
    assert [ws[c].value for c in ("D10", "D12", "D14")] == [9130, 7650, 5929]
    assert "Printed and used in none of the lines: Impairment of goodwill" in said, said
    for words in ("EBIT 2025 works out to 9,130", "8,530 is printed", "Operating profit", "PBT 2025 works out to 7,650", "7,050", "Net income 2025 works out to 5,929", "5,329"):
        assert words in said, (words, said)


def test_a_line_that_stays_empty_is_named_with_the_printed_line_that_had_its_figure(tmp_path):
    said, ws = _notes(tmp_path, _model(tmp_path / "m.xlsx", selling="Distribution costs"), _report(WITHOUT))
    assert ws["D7"].value is None and ws["D14"].value == 10649
    assert "Distribution costs 2025 stays empty" in said and "Selling and distribution expenses" in said and "Net income 2025 works out to 10,649" in said, said


def test_a_right_result_that_moves_away_from_the_print_is_told(tmp_path):
    """165 of other income stands in the administrative expenses now, and the workbook still has it in a row of its own."""
    said, ws = _notes(tmp_path, _model(tmp_path / "m.xlsx", admin=-2565), _report(WITHOUT))
    assert ws["C14"].value == 5065
    assert "Net income 2024 works out to 5,065" in said and "4,900 is printed" in said and "was the printed figure before" in said, said


def test_a_total_that_nothing_printed_can_be_found_for_is_named(tmp_path):
    src = _model(tmp_path / "m.xlsx", more=[["Contribution", "=B4+B7", "=C4+C7", "=D4+D7"]])
    said, _ = _notes(tmp_path, src, _report())
    assert "so there was nothing to compare: Contribution." in said, said


@pytest.mark.parametrize("kind", ["the same lines", "two printed lines in one of theirs", "down to gross profit"])
def test_a_workbook_that_comes_to_the_printed_totals_raises_no_question(kind, tmp_path):
    src, fin, given = _model(tmp_path / "m.xlsx"), _report(WITHOUT), None
    if kind == "two printed lines in one of theirs":
        fin, given = _report(), {"Administrative expenses": ["Administrative expenses", "Impairment of goodwill"]}
    if kind == "down to gross profit":
        wb = load_workbook(src)
        wb["P&L"].delete_rows(7, 20)
        wb.save(src)
    got = N.update(src, fin, str(tmp_path / "new.xlsx"), given)
    said = " ".join(got["notes"])
    assert "works out to" not in said and "nothing to compare" not in said, said
    assert kind == "down to gross profit" or "none of the lines" not in said, said


# --------------------------------------------------------------------------- the years before stand as links
def _statement(pl, years, name):
    return P.report(name, years, pl, None, units="(EUR thousand)")


@pytest.mark.parametrize("unit, k", [("EUR thousand", 1), ("EUR million", .001)])
def test_a_template_that_the_last_report_filled_takes_the_next_one(unit, k, tmp_path):
    """Review of 1 Jan 2027: the years of the first report are formulas on As printed, so the new column stayed empty and As printed was said to lack a year."""
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    ws["A1"], ws["A2"] = "Income statement", unit
    ws.append(["Line", "FY2023", "FY2024", "FY2025"])
    for name in ("Revenue", "Cost of sales"):
        ws.append([name])
    ws.append(["Gross profit", "=B4+B5", "=C4+C5", "=D4+D5"])
    wb.save(tmp_path / "t.xlsx")
    first = [("Revenue", 39000, 36000), ("Cost of sales", -23600, -22000), ("Gross profit", 15400, 14000)]
    N.bring_in([_statement(first, (2024, 2023), "AR 2024.pdf")], tmp_path / "t.xlsx", tmp_path / "one.xlsx")
    assert str(load_workbook(tmp_path / "one.xlsx")["P&L"]["C4"].value).startswith("='As printed'!")
    got = N.bring_in([_statement(PL[:3], (2025, 2024), "AR 2025.pdf")], tmp_path / "one.xlsx", tmp_path / "two.xlsx")
    ws = D.worked(tmp_path / "two.xlsx")["P&L"]
    assert [round(ws[c].value, 6) for c in ("C4", "C5", "D4", "D5", "D6")] == [round(v * k, 6) for v in (39000, -23600, 42000, -25200, 16800)]
    assert "no column" not in " ".join(got["notes"]) and "?" not in " ".join(got["notes"]), got["notes"]


@pytest.mark.parametrize("column", [True, False])
def test_a_sheet_that_takes_its_years_from_a_sheet_of_data(column, tmp_path):
    """With a column for 2025 on the data sheet the figure goes there alone, without one it stands in the statement."""
    wb = Workbook()
    ws, data = wb.active, wb.create_sheet("Data")
    ws.title = "P&L"
    for s in (ws, data):
        s["A1"], s["A2"] = "Income statement", "EUR thousand"
    data.append(["Line", 2023, 2024, *([2025] if column else [])])
    ws.append(["Line", 2023, 2024, 2025])
    for r, (name, a, b) in enumerate((("Revenue", 36000, 39000), ("Cost of sales", 22000, 23600)), 4):
        data.append([name, a, b])
        ws.append([name, *(f"={'-' if r == 5 else ''}Data!{c}{r}" for c in "BC")])
    ws.append(["Gross profit", "=B4+B5", "=C4+C5", "=D4+D5"])
    wb.save(tmp_path / "m.xlsx")
    got = N.bring_in([_statement(PL[:3], (2025, 2024), "AR 2025.pdf")], tmp_path / "m.xlsx", tmp_path / "o.xlsx")
    at = {x["cell"]: x["now"] for x in got["fill"]}
    assert at == ({"Data!D4": 42000, "Data!D5": 25200} if column else {"P&L!D4": 42000, "P&L!D5": -25200}), (at, got["notes"])
    assert ("Left empty" in " ".join(got["notes"])) == column


def test_a_report_in_another_language_is_told_why_nothing_was_read(tmp_path):
    """A French report gave "No statement with years was read" and no word on why."""
    from engines.sheets import own_lines as O, scanned as SN
    empty = P.report("Rapport 2025.pdf", (2025, 2024), None, None)
    src = _model(tmp_path / "m.xlsx")
    for door in (lambda: N.bring_in([empty], src, str(tmp_path / "o.xlsx")), lambda: N.update(src, empty, str(tmp_path / "o.xlsx")), lambda: O.spread([empty], src, str(tmp_path / "o.xlsx")),
                 lambda: SN.build_spread(empty, tmp_path / "o.xlsx")):
        with pytest.raises(ValueError, match="read in English and Arabic"):
            door()


# --------------------------------------------------------------------------- right workbooks that were asked about (a fresh pair of eyes, 1 Jan 2027)
def _plain(path, name, parts, pl_rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    ws["A1"], ws["A2"] = "Income statement", "EUR thousand"
    ws.append(["Line", 2023, 2024, 2025])
    for row in pl_rows:
        ws.append(row if len(row) > 2 else [row[0], *("=" + row[1].replace("#", c) for c in "BCD")])
    wb.save(path)
    return str(path)


TOP = [("Revenue", 36000, 39000), ("Cost of sales", -22000, -23600), ("Gross profit", "#4+#5"), ("Selling and distribution expenses", -4700, -5000), ("Administrative expenses", -2300, -2400)]
REST = [("Finance costs", -1400, -1500), ("PBT", "#9+#10"), ("Income tax", -1400, -1600), ("Net income", "#11+#12")]


@pytest.mark.parametrize("name", ["EBIT before impairment", "Underlying operating profit", "Adjusted EBIT"])
def test_a_total_that_says_more_than_its_measure_is_not_set_against_the_print(name, tmp_path):
    """Last year had no impairment, so the two were equal. This year 9,130 is right, and 8,530 is another thing."""
    src = _plain(tmp_path / "m.xlsx", name, None, [*TOP, (name, "SUM(#6:#8)"), ("Impairment of goodwill", 0, 0), ("Operating profit", "#9+#10")])
    got = N.update(src, _report(), str(tmp_path / "o.xlsx"))
    said = " ".join(got["notes"])
    assert "works out to" not in said and "Should" not in said, said


def test_earnings_before_interest_are_not_the_profit_before_tax_of_a_year_without_debt(tmp_path):
    pl = [("Revenue", 42000, 39000), ("Cost of sales", -25200, -23600), ("Gross profit", 16800, 15400), ("Administrative expenses", -7000, -6400), ("Finance costs", -1480, 0), ("Profit before tax", 8320, 9000)]
    src = _plain(tmp_path / "m.xlsx", "", None, [*TOP[:3], ("Administrative expenses", -6000, -6400), ("EBIT", "#6+#7"), ("Finance costs", -200, 0), ("PBT", "#8+#9")])
    said = " ".join(N.update(src, _report(pl), str(tmp_path / "o.xlsx"))["notes"])
    assert "works out to" not in said, said


@pytest.mark.parametrize("more", [[("Earnings per share", 1.25, 1.1)], [("Profit attributable to owners", 5000, 4700), ("Non-controlling interests", 329, 200)]])
def test_lines_that_no_total_misses_are_not_asked_about(more, tmp_path):
    src = _plain(tmp_path / "m.xlsx", "", None, [*TOP, ("EBIT", "SUM(#6:#8)"), *REST])
    pl = [*WITHOUT, *more]
    fin = _report(pl)
    said = " ".join(N.update(src, fin, str(tmp_path / "o.xlsx"))["notes"])
    assert "none of the lines" not in said and "works out to" not in said, said


@pytest.mark.parametrize("names", [("EBIT", "PBT", "Net income"), ("Adjusted EBIT", "Adjusted PBT", "Adjusted net income"), ("Operating result", "Result before tax", "Net result"), ("Betriebsergebnis", "Ergebnis vor Steuern", "Jahresergebnis"), ("Trading profit", "B", "C")])
def test_a_new_printed_line_is_named_whatever_their_totals_are_called(names, tmp_path):
    a, b, c = names
    src = _plain(tmp_path / "m.xlsx", "", None, [*TOP, (a, "SUM(#6:#8)"), ("Finance costs", -1400, -1500), (b, "#9+#10"), ("Income tax", -1400, -1600), (c, "#11+#12")])
    said = " ".join(N.update(src, _report(), str(tmp_path / "o.xlsx"))["notes"])
    assert "Printed and used in none of the lines: Impairment of goodwill." in said, said


def test_it_is_named_beside_a_restated_figure_too(tmp_path):
    pl = P.change(PL, **{"Administrative expenses": (-2350, -2300), "Operating profit": (8530, 8100), "Profit before tax": (7050, 6600), "Profit for the year": (5329, 5000)})
    said = " ".join(N.update(_model(tmp_path / "m.xlsx"), _report(pl), str(tmp_path / "o.xlsx"))["notes"])
    assert "Impairment of goodwill" in said and "restated" in said, said


@pytest.mark.parametrize("name", ["EBIT (adjusted)", "EBIT (before impairment)", "EBIT (excl. one-offs)"])
def test_what_stands_in_brackets_makes_another_measure(name, tmp_path):
    src = _plain(tmp_path / "m.xlsx", "", None, [*TOP, (name, "SUM(#6:#8)"), ("Impairment of goodwill", 0, 0), ("Operating profit", "#9+#10")])
    assert "works out to" not in " ".join(N.update(src, _report(), str(tmp_path / "o.xlsx"))["notes"])


@pytest.mark.parametrize("last", [[("EBITDA", "SUM(#6:#8)")], [("Adjusted EBIT", "SUM(#6:#8)")], [("EBIT (adjusted)", "SUM(#6:#8)")]])
def test_it_is_named_too_where_the_workbook_ends_at_one_such_total(last, tmp_path):
    said = " ".join(N.update(_plain(tmp_path / "m.xlsx", "", None, [*TOP, *last]), _report(), str(tmp_path / "o.xlsx"))["notes"])
    assert "none of the lines: Impairment of goodwill." in said, said


def test_a_workbook_without_any_total_hears_of_the_lines_up_to_the_next_printed_one(tmp_path):
    src = _plain(tmp_path / "m.xlsx", "", None, [("Revenue", 36000, 39000), ("Cost of sales", -22000, -23600), ("Selling and distribution expenses", -4700, -5000)])
    said = " ".join(N.update(src, _report(), str(tmp_path / "o.xlsx"))["notes"])
    assert "Administrative expenses; Impairment of goodwill" in said and "Finance costs" not in said, said
