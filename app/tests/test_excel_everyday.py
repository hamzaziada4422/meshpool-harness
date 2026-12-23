"""Everyday workbooks from the sheets engine, looked at as pictures (swarm item EXCEL): a budget, a tracker, an invoice
list, a survey, an Arabic budget. Each test is one thing a person would send back."""
import datetime as D

import openpyxl
import pytest

from engines.sheets import builder as B


def made(wb, tmp_path):
    p = tmp_path / "w.xlsx"
    wb.save(p)
    return openpyxl.load_workbook(p)


def table(tmp_path, rows, columns, name="Data", **kw):
    wb = B.table_workbook(name)
    B.table(wb.active, rows, columns=columns, **kw)
    return made(wb, tmp_path).active


# ---------------------------------------------------------------- tables
@pytest.mark.parametrize("after", [False, True], ids=["last column", "a column follows"])
def test_a_long_note_wraps_inside_its_column(tmp_path, after):
    """The tracker's note ran past the table's edge and off the page, or was cut by the next column."""
    note = "Signed off by the client on the call; the second version replaces the first one that went out in December"
    more, col = (["Link"], ["x"]) if after else ([], [])
    ws = table(tmp_path, [["Draft the brief", "Sara", "Done", note, *col], ["Order", "Omar", "Open", None, *col]],
               ["Task", "Owner", "Status", "Notes", *more])
    assert len(note) > ws.column_dimensions["D"].width
    assert ws["D2"].alignment.wrap_text and (ws.row_dimensions[2].height or 0) >= 30


def test_a_header_sits_over_its_values(tmp_path):
    ws = table(tmp_path, [["INV-1", "Nile Traders", 12500, "=C2*2"]], ["Invoice", "Customer", "Net", "Gross"])
    assert ws["B1"].alignment.horizontal in (None, "general", "left"), "a text column's header is centred"
    assert ws["C1"].alignment.horizontal == "right" and ws["D1"].alignment.horizontal == "right"


def test_a_count_in_the_first_column_keeps_the_word_total(tmp_path):
    ws = table(tmp_path, [["INV-1", 100], ["INV-2", 50]], ["Invoice", "Net"], total={"Invoice": "count", "Net": "sum"})
    row = [ws.cell(4, c) for c in range(1, 4)]
    assert ws["B4"].value == "=SUM(B2:B3)"
    assert any("Total" in str(c.value) or "Total" in c.number_format for c in row)


def test_a_long_question_does_not_make_a_number_column_huge(tmp_path):
    q = "How satisfied are you with the service overall? (1 to 5)"
    ws = table(tmp_path, [[1, 5], [2, 4]], ["Respondent", q])
    assert ws.column_dimensions["B"].width <= 30 and ws["B1"].alignment.wrap_text


@pytest.mark.parametrize("pandas", [True, False])
def test_a_date_without_a_time_shows_no_time(tmp_path, pandas):
    pd = pytest.importorskip("pandas")
    days = [D.datetime(2026, 1, 4), D.datetime(2025, 11, 20)]
    rows = pd.DataFrame({"Name": ["Ali", "Zoe"], "Joined": pd.to_datetime(days)}) if pandas else [["Ali", days[0]], ["Zoe", days[1]]]
    ws = table(tmp_path, rows, None if pandas else ["Name", "Joined"])
    assert ws["B2"].is_date and "h" not in ws["B2"].number_format.lower()


def test_widths_never_cut_a_header(tmp_path):
    wb = B.new_workbook(("Analysis",))
    B.header(wb.active, 3, ["City", "Responses", "Would recommend"])
    wb.active["A4"], wb.active["B4"], wb.active["C4"] = "Cairo", 31, .5
    B.widths(wb.active)
    ws = made(wb, tmp_path).active
    assert ws.column_dimensions["C"].width >= len("Would recommend") + 1 or ws["C3"].alignment.wrap_text


# ---------------------------------------------------------------- Arabic
def test_an_arabic_table_reads_from_the_right(tmp_path):
    ws = table(tmp_path, [["الإيجار", 12000], ["الرواتب", 85000]], ["البند", "يناير"], name="الميزانية")
    assert ws.sheet_view.rightToLeft
    en = table(tmp_path, [["Rent (الإيجار)", 12000]], ["Item", "January"])
    assert not en.sheet_view.rightToLeft


def test_an_arabic_model_is_arabic_all_through(tmp_path):
    wb = B.banker_workbook("نموذج المبيعات", "توقعات المبيعات للربع الأول", author="الإدارة المالية")
    wb["Inputs"]["A4"] = "السعر"
    B.input_cell(wb["Inputs"], "B4", 250)
    out = made(wb, tmp_path)
    assert all(ws.sheet_view.rightToLeft for ws in out.worksheets)
    words = [str(c.value) for r in out["Cover"].iter_rows() for c in r if c.value]
    assert not [w for w in words if w in ("Prepared by", "Date", "What it contains", "Legend", "Input (change me)")]


# ---------------------------------------------------------------- charts
def _chart(tmp_path, values, kind="bar"):
    wb = B.new_workbook(("S",))
    ws = wb.active
    B.header(ws, 1, ["City", "Score"])
    for r, v in enumerate(values, 2):
        ws[f"A{r}"], ws[f"B{r}"] = f"City {r}", v
    B.chart(ws, kind, (2, 1, 2, 1 + len(values)), (1, 2, 1, 1 + len(values)), "D2", "Score by city", "num")
    return made(wb, tmp_path).active._charts[0]


@pytest.mark.parametrize("values", [[2.7, 2.8, 2.9], ["=2.7*1", "=2.8*1", "=2.9*1"]], ids=["typed", "formulas"])
def test_bars_start_at_zero(tmp_path, values):
    """2.7, 2.8 and 2.9 were drawn from 2.6 up: the last bar looked three times the first."""
    assert _chart(tmp_path, values).y_axis.scaling.min == 0
    assert _chart(tmp_path, [-5, 3, 4]).y_axis.scaling.min is None          # a loss still shows


def test_one_series_has_no_legend_that_repeats_the_title(tmp_path):
    assert _chart(tmp_path, [1, 2, 3]).legend is None
    assert _chart(tmp_path, [1, 2, 3], "pie").legend is not None            # a pie's legend names its slices


# ---------------------------------------------------------------- the finish gate and the preview
@pytest.mark.parametrize("name", ["Budget 2026", "Monthly budget", "Income and expenses"])
def test_a_household_budget_is_not_sent_back_for_a_checks_sheet(tmp_path, name):
    from meshpool_harness import office_finish as F
    wb = B.table_workbook(name)
    B.table(wb.active, [["Rent", 1450, 1450], ["Groceries", 620, 600]], columns=["Category", "Jan", "Feb"],
            formats={"Jan": "usd", "Feb": "usd"}, total={"Jan": "sum", "Feb": "sum"})
    wb.save(tmp_path / "budget.xlsx")
    got = F.check_file(tmp_path, "budget.xlsx", request="make me a monthly household budget in excel")
    assert not got["error"] and [x["rule"] for x in got["fails"] if x["rule"] in ("X1", "X12")] == []


def _preview(tmp_path, monkeypatch, fill):
    from meshpool_harness.ui import previews as P
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    wb = openpyxl.Workbook()
    fill(wb.active)
    wb.save(tmp_path / "p.xlsx")
    return P._xlsx_sheets(tmp_path / "p.xlsx")[0]


@pytest.mark.parametrize("fmt,want", [("d mmm yyyy", "5 Jan 2026"), ("dd/mm/yyyy", "05/01/2026"), ("mmm-yy", "Jan-26")])
def test_the_preview_shows_a_date_as_the_cell_does(tmp_path, monkeypatch, fmt, want):
    def fill(ws):
        ws["A1"] = D.datetime(2026, 1, 5)
        ws["A1"].number_format = fmt
    assert _preview(tmp_path, monkeypatch, fill)["rows"][0][0] == want


def test_the_preview_knows_a_right_to_left_sheet(tmp_path, monkeypatch):
    def fill(ws):
        ws["A1"] = "البند"
        ws.sheet_view.rightToLeft = True
    assert _preview(tmp_path, monkeypatch, fill).get("rtl") is True
