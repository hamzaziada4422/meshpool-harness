"""Round 1 of the breaker on columns and add_like: right workbooks an ordinary person has, and what must become of them. Written without the
builders' notes. Figures are worked out by the small calculator of the app, so no LibreOffice is needed, and compared with sums made here in plain Python."""
from __future__ import annotations

import openpyxl
import pytest
from openpyxl.utils import get_column_letter as L

from meshpool_harness import xl_values
from meshpool_harness.agent import office_mcp_server as O



@pytest.fixture(autouse=True)
def _here(tmp_path, monkeypatch):
    from meshpool_harness import office_runtime
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: None)


def book(merge=(), **sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    for m in merge:
        wb.worksheets[0].merge_cells(m)
    wb.save("b.xlsx")


def edit(*steps):
    """(the reply, whether it was refused, {(sheet, cell): what is typed}, {(sheet, cell): result})"""
    msg, bad = O.edit_office_file("b.xlsx", list(steps), in_place=True)
    wb = openpyxl.load_workbook("b.xlsx")
    typed = {(ws.title, c.coordinate): c.value for ws in wb.worksheets for r in ws.iter_rows() for c in r if c.value is not None}
    got, _ = xl_values.worked_out(wb)
    return msg, bad, typed, {**{k: v for k, v in typed.items() if not str(v).startswith("=")}, **{(t, f"{L(c)}{r}"): v for (t, r, c), v in got.items()}}


def words(msg):
    """The reply without the list of cells and without the line on results that LibreOffice has to work out."""
    return "\n".join(x for x in msg.split("Cells changed")[0].split("\n") if "left out, because" not in x)


# ------------------------------------------------------------------------------------------------ add_like
@pytest.mark.parametrize("like", ["Retail", "Wholesale"])
def test_one_more_segment_beside_one_with_its_own_growth_rate(like):
    book(In=[["Segment", "Growth"], ["Retail", .1], ["Wholesale", .05]],
         M=[["USD", 2025, 2026], ["Retail", 100, "=B2*(1+In!$B$2)"], ["Wholesale", 50, "=B3*(1+In!$B$3)"], ["Total sales", "=B2+B3", "=C2+C3"]])
    msg, bad, f, v = edit({"op": "add_like", "like": like, "name": "Online"})
    assert not bad, msg                                              # it says that =B3*(1+In!$B$3) holds the figure of Retail as a typed number
    assert v["M", "C5"] == pytest.approx(162.5)


def test_a_note_that_names_it_is_no_column_heading():
    book(M=[["USD m", 2025, 2026], ["US", 100, 110], ["EU", 50, 60], ["Total", "=B2+B3", "=C2+C3"]], S=[["Total", "=M!C4"], ["US share", "=M!C2/M!C4"], ["Main market", "US"]])
    msg, bad, f, _ = edit({"op": "add_like", "like": "US", "name": "Asia"})
    assert not bad, msg
    assert not {k: x for k, x in f.items() if k[0] == "S" and k[1][0] > "B"}, "a second column of results went in beside the summary: " + msg


def test_a_list_of_sales_gets_no_line_of_another_product():
    book(Data=[["Product", "Month", "Amount"], ["Tea", "Jan", 5], ["Coffee", "Jan", 7], ["Tea", "Feb", 6]], R=[["Product", "Sales"], ["Tea", "=SUMIF(Data!A:A,A2,Data!C:C)"], ["Coffee", "=SUMIF(Data!A:A,A3,Data!C:C)"], ["Total", "=SUM(B2:B3)"]])
    msg, bad, f, _ = edit({"op": "add_like", "like": "Coffee", "name": "Juice"})
    assert not bad, msg
    assert [x for k, x in sorted(f.items()) if k[0] == "Data" and k[1][0] == "A"].count("Tea") == 2, f"a line of Tea was made: {msg}"


def test_results_under_the_first_case_are_not_written_again_under_the_new_one():
    book(In=[["Case", 1, "Base", "Upside", "Downside"], ["Growth", "=CHOOSE(B1,C2,D2,E2)", .1, .15, .02]],
         S=[["Case", "Base", "Upside", "Downside"], ["Growth", "=In!C2", "=In!D2", "=In!E2"], ["Worst", "=MIN(B2:D2)"], ["Weights", .5, .25, .25], ["Weighted", "=SUMPRODUCT(B2:D2,B4:D4)"]])
    msg, bad, f, _ = edit({"op": "add_like", "like": "Base", "name": "Severe"})
    assert not bad, msg
    assert ("S", "E3") not in f and ("S", "E5") not in f, f"{f}: {msg}"


# ------------------------------------------------------------------------------------------------ what was asked and isn't done
@pytest.mark.parametrize("step, lost", [
    ({"op": "insert_columns", "column": "B", "values": ["Budget", 7]}, "values"),
    ({"op": "insert_columns", "column": "B", "header": "Budget"}, "header"),
    ({"op": "insert_columns", "column": "B", "position": "after"}, "position"),
])
def test_an_argument_that_isnt_read_is_named(step, lost):
    book(M=[["Line", "Actual"], ["Sales", 5]])
    msg, bad, f, _ = edit({**step, "sheet": "M"})
    done = f.get(("M", "B1")) == ("Actual" if lost == "position" else "Budget")
    assert bad or lost in msg or done, msg


def test_an_amount_in_another_currency_is_not_taken_as_it_stands():
    book(I=[["USD k", "Value"], ["Sales", 1200], ["Costs", 700]], O=[["Profit", "=I!B2-I!B3"]])
    msg, bad, f, _ = edit({"op": "set_cell", "sheet": "I", "cell": "B2", "value": "EGP 500"})
    assert f["I", "B2"] == 1200 or "EGP" in words(msg), f"{f['I', 'B2']}: {msg}"        # "EGP 1.5m" is refused with the reason


# ------------------------------------------------------------------------------------------------ right already, and to stay so
def test_a_name_inside_another_name_is_another_one():
    book(M=[["", 2025, 2026], ["North", 100, 110], ["North Africa", 50, 60], ["South", 20, 30], ["Total", "=SUM(B2:B4)", "=SUM(C2:C4)"]])
    msg, bad, f, v = edit({"op": "add_like", "like": "North", "name": "East"})
    assert not bad and [f["M", f"A{r}"] for r in range(2, 7)] == ["North", "East", "North Africa", "South", "Total"] and v["M", "C6"] == 200, msg
