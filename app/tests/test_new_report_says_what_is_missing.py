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
