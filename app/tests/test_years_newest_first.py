"""Years that stand newest first as plain numbers (2025, 2024, 2023) head a table as "FY2025" does: a report filled nothing there, a restated figure was not
compared, and the template and the trace lost the year (review of 1 Jan 2027)."""
import pytest
from openpyxl import Workbook, load_workbook

import report_pages as P
from engines.forge.common import find_soffice
from engines.sheets import fill_in as F, graph as G, new_report as N, words as W


def _wb(path, years, rows, fmt="General", first="Line"):
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    ws["A1"], ws["A2"] = "Income statement", "EGP thousand"
    ws.append([first, *years])
    for row in rows:
        ws.append(row)
    for row in ws.iter_rows(min_row=3):
        for c in row[1:]:
            c.number_format = fmt
    wb.save(path)
    return str(path)


ROWS = [["Net sales", None, 11300, 10100], ["Cost of sales", None, -6900, -6100], ["Gross profit", "=B4+B5", "=C4+C5", "=D4+D5"]]


def _heads(path):
    return G.Book(load_workbook(path)).head_rows["P&L"]


@pytest.mark.parametrize("years, first", [((2025, 2024, 2023), "Line"), ((2025, 2024), "Line"), ((2025, 2024, 2023), "EGP thousand"), ((2025, 2024, 2023), None)])
def test_plain_years_newest_first_are_headings(tmp_path, years, first):
    got = _heads(_wb(tmp_path / "a.xlsx", years, [r[:len(years) + 1] for r in ROWS], first=first))
    assert list(got) == [3] and [h.period for c, h in sorted(got[3].items()) if c > 1] == [("Y", y) for y in years]


@pytest.mark.parametrize("figures, name, fmt", [((2010, 2009, 2008), "Trade payables", "#,##0"), ((2030, 2027, 2011), "Trade payables", "General"), ((2010, 2009), "Revenue", "General"), ((2012, 2011, 2010), "Pallets", "General")])
def test_figures_that_look_like_years_stay_figures(tmp_path, figures, name, fmt):
    rows = [["Cash", 500, 400, 300], [name, *figures], ["Inventory", 900, 800, 700]]
    assert not {r for r in _heads(_wb(tmp_path / "a.xlsx", ("FY2025", "FY2024", "FY2023"), rows, fmt)) if r > 3}


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_a_report_fills_and_compares_them(tmp_path):
    src = _wb(tmp_path / "a.xlsx", (2025, 2024, 2023), ROWS)
    got = N.bring_in([P.report("AR 2025.pdf", (2025, 2024), [("Net sales", 12900, 11500), ("Cost of sales", -7900, -7100), ("Gross profit", 5000, 4400)], None)], src, str(tmp_path / "o.xlsx"))
    assert {x["cell"]: x["now"] for x in got["fill"]} == {"P&L!B4": 12900, "P&L!B5": -7900} and {x["cell"] for x in got["changes"]} == {"P&L!C4", "P&L!C5"}, got


def test_the_template_names_the_year(tmp_path):
    places = {p["cell"]: p.get("period") for p in F.read(_wb(tmp_path / "a.xlsx", (2025, 2024, 2023), ROWS))["fill"]}
    assert places["P&L!B4"] == "2025" and places["P&L!C4"] == "2024", places


@pytest.mark.parametrize("years", [("FY2025", "FY2024", "FY2023"), (2025, 2024, 2023)])
@pytest.mark.parametrize("counts", [(2012, 2011, 2010), (2026, 2025, 2024)])
@pytest.mark.parametrize("name", ["Employees", "Stores", "عدد الفروع"])
def test_a_count_in_the_first_row_is_a_line(years, counts, name, tmp_path):
    assert list(_heads(_wb(tmp_path / "a.xlsx", years, [[name, *counts], ["Revenue", 900, 800, 700]]))) == [3]


@pytest.mark.parametrize("name", ["Employees", "Stores", "Rent"])
def test_a_count_under_headings_that_are_words_is_a_line(name, tmp_path):
    assert list(_heads(_wb(tmp_path / "a.xlsx", ("Cairo", "Giza", "Alexandria"), [[name, 2012, 2011, 2010], ["Revenue", 900, 800, 700]]))) == [3]


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
@pytest.mark.parametrize("first", ["Net income", "Cash flow", "Costs", "Line"])
def test_a_second_table_with_years_of_its_own_is_left_alone(first, tmp_path):
    """Two tables on one sheet: the figures of 2021 were replaced by those of 2024, because the second table took the years of the first."""
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    for row in (["Results"], ["EGP thousand"], [first, 2025, 2024, 2023], ["Net sales", None, 11300, 10100], ["Cost of sales", None, -6900, -6100], [], [first, 2022, 2021, 2020], ["Net sales", 9100, 8800, 8000], ["Cost of sales", -5100, -5000, -4900]):
        ws.append(row)
    wb.save(tmp_path / "a.xlsx")
    fin = P.report("AR 2025.pdf", (2025, 2024), [("Net sales", 12900, 11300), ("Cost of sales", -7900, -6900), ("Gross profit", 5000, 4400)], None)
    try:
        got = N.bring_in([fin], str(tmp_path / "a.xlsx"), str(tmp_path / "o.xlsx"))
    except ValueError:
        got = {"changes": [], "ask": [], "fill": []}                            # read as no table of years: nothing is touched
    assert not got["changes"] and not got["ask"] and {x["cell"] for x in got["fill"]} <= {"P&L!B4", "P&L!B5"}, got


@pytest.mark.parametrize("heads", [("FY2025", "FY2024", "FY2023"), ("Cairo", "Giza", "Alexandria"), ("Low", "Base", "High"), (2025, 2024, 2023)])
@pytest.mark.parametrize("gap", [False, True])
def test_a_count_after_an_empty_row_or_under_cases_is_a_line(heads, gap, tmp_path):
    rows = [["Revenue", 900, 800, 700], []] if gap else []
    assert list(_heads(_wb(tmp_path / "a.xlsx", heads, [*rows, ["Employees", 2012, 2011, 2010], ["Selling expenses", 90, 80, 70]]))) == [3]


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
@pytest.mark.parametrize("newest", [False, True])
@pytest.mark.parametrize("name, years", [("Balance sheet", (2022, 2023, 2024)), ("Employees", (2024, 2025, 2026))])
def test_below_another_row_of_years_nothing_is_written_over(name, years, newest, tmp_path):
    """Review of 2 Jan 2027: 5,000 of 2023 became 5,480 of 2024, because "Balance sheet | 2024 | 2023 | 2022" was no heading. The report has two of the lines below, and they don't agree."""
    turn = (lambda row: [row[0], *row[:0:-1]]) if newest else list
    wb = Workbook()
    ws = wb.active
    for row in (["Results", None, None, None], ["EGP thousand", None, None, None], ["Line", 2023, 2024, 2025], ["Net sales", 10100, 11300, None], ["Cost of sales", -6100, -6900, None], [None] * 4,
                [name, *years], ["Inventories", 4800, 5000, 5300], ["Trade receivables", 1900, 2000, 2200]):
        ws.append(turn(row))
    wb.save(tmp_path / "a.xlsx")
    fin = P.report("AR 2025.pdf", (2025, 2024), [("Net sales", 12900, 11300), ("Cost of sales", -7900, -6900), ("Gross profit", 5000, 4400)], [("Inventories", 5900, 5480), ("Trade receivables", 2300, 2100), ("Total assets", 8200, 7580)])
    got = N.bring_in([fin], str(tmp_path / "a.xlsx"), str(tmp_path / "o.xlsx"))
    col = "B" if newest else "D"
    assert {x["cell"] for x in got["fill"]} == {f"Sheet!{col}4", f"Sheet!{col}5"} and not got["changes"] and not got["ask"], got
    assert f"Sheet, rows 7 to 9: {name}" in " ".join(got["notes"]), got["notes"]
