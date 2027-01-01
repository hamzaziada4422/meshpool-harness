"""A roll proves its own result before the file is put in place: what was there shows what it showed, but for what follows the new end, every heading stands once and
in its order, and the new period reads its own. Otherwise nothing is changed, and the reply names the cell. Figures by the app's small calculator."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import openpyxl
import pytest
from tests.test_excel_edit_breaker_r1 import ROLL, _here, book, edit, words  # noqa: F401 (the fixture shuts LibreOffice off)
from tests.test_excel_roll_years import roll

from meshpool_harness import xl_roll

Q = ["", "Q1 26", "Q2 26", "Q3 26", "Q4 26", "FY26", "Q1 27", "Q2 27"]
MODEL = [Q, ["Sales", 1, 2, 4, 8, "=SUM(B2:E2)", 16, 32], ["Cost", *(f"={c}2*0.5" for c in "BCDE"), "=SUM(B3:E3)", "=G2*0.5", "=H2*0.5"]]
OUT = [["Year before", "=M!F2"], ["2027 so far", "=SUM(M!G2:H2)"], ["Latest quarter", "=M!H2"]]


def broken(monkeypatch, how):
    """The roll goes wrong at one place: the workbook as `how` leaves it goes on to the proof."""
    real = xl_roll._Run.on

    def on(self, group, goal):
        done = real(self, group, goal)
        how(self.wb)
        return done
    monkeypatch.setattr(xl_roll._Run, "on", on)
    book(M=MODEL, S=OUT)
    was = Path("b.xlsx").read_bytes()
    msg, bad, _, _ = edit(ROLL)
    assert bad and Path("b.xlsx").read_bytes() == was, msg
    return msg


def put(sheet, cell, v):
    def how(wb):
        wb[sheet][cell].value = v
    return how


def test_the_same_roll_unbroken():
    book(M=MODEL, S=OUT)
    msg, bad, f, v = edit(ROLL)
    assert not bad and [v["S", c] for c in ("B1", "B2", "B3")] == [15, 80, 32] and f["M", "I3"] == "=I2*0.5", msg


@pytest.mark.parametrize("sheet, cell, v, says", [
    ("M", "F2", "=SUM(B2:E2,I2)", ("M!F2 (Sales)", "would show", "for 15")), ("M", "F2", "=SUM(B2:I2)", ("M!F2 (Sales)", "could be worked out before")), ("M", "F2", "=SUM(C2:E2)", ("M!F2 (Sales)", "would no longer read", "M!B2")),   # a closed year
    ("M", "F3", 7.5, ("M!F3", "would lose its formula")), ("M", "B2", 9, ("M!B2", "would no longer say")), ("M", "G1", "Q1 2027", ("M!G1", "Q1 27")),
    ("M", "I1", "Q2 27", ("M!I1",)), ("M", "I1", "Q1 27", ("M!I1",)),                                                                                  # the new heading
    ("S", "B2", "=SUM(M!H2:I2)", ("S!B2 (2027 so far)", "would no longer read", "M!G2")), ("S", "B3", "=M!I3", ("S!B3 (Latest quarter)", "would read", "M!I3")),
    ("S", "B2", "=SUM(M!F2:I2)", ("S!B2 (2027 so far)", "would read", "M!F2")), ("S", "B1", "=M!I2", ("S!B1 (Year before)",)),
    ("M", "I3", "=H2*0.5", ("M!I3 (Cost)", "H2*0.5")), ("M", "I3", "=I2*0.5+F3", ("M!I3 (Cost)",)),                                                    # the new period's own
])
def test_a_roll_that_goes_wrong_changes_nothing_and_names_the_cell(monkeypatch, sheet, cell, v, says):
    msg = broken(monkeypatch, put(sheet, cell, v))
    assert "Put the new period in with insert_columns" in msg or "don't read as one timeline" in msg, msg
    assert all(s in msg for s in says) or "don't read as one timeline" in msg and cell == "I1", msg


# ------------------------------------------------------------------------------------------------ what the proof found
def test_totals_between_the_rows_of_years_by_month():
    """Down the page the total of a year stands between its months and the next one's, and the rows behind it can't be followed."""
    down = [["", "Sales"], ["Jan-27", 1], ["Feb-27", 2], ["Mar-27", 4], ["Total", "=SUM(B2:B4)"], ["Apr-27", 8], ["May-27", 16], ["Jun-27", 32]]
    book(M=down, S=[["Latest month", "=M!B8"], ["First quarter", "=M!B5"]])
    was = Path("b.xlsx").read_bytes()
    msg, bad, f, v = edit(ROLL)
    assert bad and Path("b.xlsx").read_bytes() == was or v["S", "B2"] == 7 and f["M", "B5"] == "=SUM(B2:B4)", msg


@pytest.mark.parametrize("more", [" YTD", " so far", " cumulative", " kumuliert", " حتى تاريخه"])
def test_a_month_and_its_year_to_date_go_on_together(more):
    heads, row = [""], ["Sales"]
    for k, m in enumerate(("Jan-27", "Feb-27", "Mar-27", "Apr-27")):
        heads += [m, m + more]
        row += [2 ** k, f"={'BDFH'[k]}2" if not k else f"={'BCEG'[k]}2+{'BDFH'[k]}2"]
    book(M=[heads, row], S=[["Year to date", "=M!I2"]])
    msg, bad, f, v = edit(ROLL)
    assert not bad and (f["M", "J1"], f["M", "K1"], f["M", "K2"]) == ("May-27", "May-27" + more, "=I2+J2") and v["S", "B1"] == v["M", "K2"], msg


def test_a_full_year_gets_its_total_or_the_reply_says_that_it_has_none():
    heads = ["Q1 26", "Q2 26", "Q3 26", "Q4 26", ("Total", "=SUM(B2:E2)"), "Q1 27", "Q2 27", "Q3 27"]
    msg, bad, now, f, v = roll(heads, rows=[["Cash", 1, 2, 3, 4, "=E3", 5, 6, 7]])
    assert not bad and now[-2:] == ["Q4 27", "Total"] and v["M", "K2"] == 16 + 32 + 64 + v["M", "J2"] and f["M", "K3"] == "=J3", f"{now}: {msg}"
    heads[4] = ("Total", "=B2+C2+D2+E2")
    msg, bad, now, _, _ = roll(heads)
    assert not bad and now[-1] == "Q4 27" and "'Total' in F1 behind every 4 periods, and none was put in behind Q4 27" in msg, f"{now}: {msg}"
    msg, bad, now, _, _ = roll(heads[:-1])
    assert not bad and now[-1] == "Q3 27" and "none was put in" not in msg, msg


def test_what_cannot_be_worked_out_is_not_called_proved():
    book(M=[["", 2026, 2027, 2028], ["Sales", 1, 2, 4]], S=[["Odd", '=WEBSERVICE("x")&SUM(M!B2:D2)'], ["Latest", "=M!D2"]])
    msg, bad, _, _ = edit(ROLL)
    assert not bad and "1 formula could not be worked out here" in msg and "it isn't proved that the roll changed nothing else" in msg, msg
    assert "compare what follows the new end: S!B1:B2" in msg, msg


@pytest.mark.parametrize("label", ["Average of 2028 so far", "Year to date", "Durchschnitt 2028 bisher", "متوسط 2028 حتى الآن"])
def test_the_average_so_far_with_one_period_in_it(label):
    """It ends on the new period and begins where it did, and never slides on to the new one alone."""
    msg, _, _, f, v = roll(["Q4 27", "Q1 28"], [[label, "=SUM(M!C2:C2)/1"]])
    assert f["S", "B1"] == "=SUM(M!C2:D2)/2" and v["S", "B1"] == 2 and "divided a sum over the periods by 1, typed, and divides it by 2 now" in msg, f"{f['S', 'B1']}: {msg}"
    assert "may count the periods" not in msg, msg


def test_a_typed_one_under_the_total_of_a_year_with_one_quarter():
    msg, _, now, f, v = roll(["Q3 27", "Q4 27", ("FY27", "=SUM(B2:C2)"), "Q1 28", ("FY28", "=SUM(E2:E2)")], [["Average", "=M!F2/1"]])
    assert f["S", "B1"] == "=M!G2/1" and v["M", "G2"] == v["M", "E2"] + v["M", "F2"] and "by a typed 1" in msg and "make it 2 if it counts them" in msg, f"{now} {f['S', 'B1']}: {msg}"


def test_a_heading_of_the_file_is_never_written_over():
    book(M=MODEL, S=OUT)
    edit({**ROLL, "periods": 3})
    heads = [c.value for c in openpyxl.load_workbook("b.xlsx")["M"][1]]
    assert heads == [None, "Q1 26", "Q2 26", "Q3 26", "Q4 26", "FY26", "Q1 27", "Q2 27", "Q3 27", "Q4 27", "FY27", "Q1 28"]


@pytest.mark.parametrize("days, new", [((1, 1), (2026, 12, 1)), ((31, 30), (2026, 12, 31)), ((15, 15), (2026, 12, 15))])
def test_two_dates_between_the_totals_of_years_are_months(days, new):
    """FY26 | 1 Oct 2026 | 1 Nov 2026 | FY27: December comes next, and not the 2nd, 31 days on."""
    heads = [("FY25", 900), ("FY26", 900), dt.datetime(2026, 10, days[0]), dt.datetime(2026, 11, days[1]), ("FY27", "=SUM(D2:E2)")]
    msg, bad, now, _, v = roll(heads, [["Sales this year", "=M!F2"]])
    assert not bad and now[4:] == [dt.datetime(*new), "FY27"] and v["S", "B1"] == 1 + 2 + v["M", "F2"], f"{now}: {msg}"


@pytest.mark.parametrize("heads, new", [(["Jan 2027", "Feb 2027", "Mär 2027", "Apr 2027"], "Mai 2027"), (["Jan 2027", "Feb 2027", "Mar 2027", "Apr 2027"], "May 2027")])
def test_the_next_month_in_the_language_of_the_others(heads, new):
    assert roll(heads)[2][-1] == new


def test_a_line_and_then_the_roll_in_one_call():
    """The typed 2 stands in the new period's column, too, and the reply says so."""
    book(M=[["", 2026, 2027, 2028], ["Shops", 1, 2, 3], ["Online", 4, 5, 6], ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)", "=SUM(D2:D3)"], ["A line", "=SUM(B2:B3)/2", "=SUM(C2:C3)/2", "=SUM(D2:D3)/2"]])
    msg, bad, f, _ = edit({"op": "add_row", "sheet": "M", "values": ["Trade", 7, 8, 9]}, ROLL)
    assert not bad and f["M", "E6"] == "=SUM(E2:E4)/2" and "M!D6 divide by a typed 2" in msg and "make it 3 if it counts them, and in what the roll copies from it" in msg, msg


def test_the_periods_one_by_one_beside_the_last_one():
    """An exit value on the last year plus the flows of every year, two lines taken by hand: one year went missing and the last but one counted twice."""
    years = [["", *range(2026, 2031)], ["Profit", 1, 2, 4, 8, 16], ["Tax", *(f"={c}2*-0.25" for c in "BCDEF")], ["Base", *(f"={c}2*2" for c in "BCDEF")]]
    by_hand = "=M!F4*10+(" + "+".join(f"M!{c}{r}" for c in "BCDEF" for r in (2, 3)) + ")"
    book(M=years, S=[["Exit and flows", by_hand]])
    msg, bad, f, _ = edit(ROLL)
    assert not bad and f["S", "B1"] == by_hand.replace("M!F4*10", "M!G4*10") and "S!B1 (Exit and flows) takes the periods up to 2030 one by one" in msg, msg
    book(M=years, S=[["Exit and flows", by_hand]])
    was = Path("b.xlsx").read_bytes()
    msg, bad, f, _ = edit({**ROLL, "periods": 2})
    assert bad and Path("b.xlsx").read_bytes() == was and "S!B1" in msg or "S!B1 (Exit and flows) takes the periods" in msg and "=M!H4*10+(M!B2" in f["S", "B1"] and "M!F2+M!F3)" in f["S", "B1"], msg


def test_the_last_one_against_the_three_before_it():
    book(M=[["", *range(2026, 2032)], ["Sales", 1, 2, 4, 8, 16, 32]], S=[["Against the average of three before", "=M!G2/((M!D2+M!E2+M!F2)/3)"]])
    msg, bad, f, v = edit(ROLL)
    assert bad or f["S", "B1"] == "=M!H2/((M!E2+M!F2+M!G2)/3)" or "S!B1" in msg, msg


def test_what_cannot_be_worked_out_is_looked_at_once():
    """A chain of 400 that starts at an unknown function: each one asked the whole chain again, and 50,000 of them took six minutes."""
    from meshpool_harness import xl_eval
    wb = openpyxl.Workbook()
    wb.active["A1"] = '=WEBSERVICE("x")'
    for r in range(2, 401):
        wb.active[f"A{r}"] = f"=A{r - 1}+1"
    calc, seen, real = xl_eval.Calc(wb, wb, fresh=True), [], xl_eval.Calc.run

    def run(self, text, sheet):
        seen.append(text)
        return real(self, text, sheet)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(xl_eval.Calc, "run", run)
        for r in range(400, 0, -1):
            with pytest.raises(xl_eval.Unsupported):
                xl_eval.deep(lambda r=r: calc.cell("Sheet", f"A{r}"))
    assert len(seen) == 400
