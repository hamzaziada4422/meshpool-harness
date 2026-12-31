"""Workbooks and tables as people bring them (package B2): what Excel hides, what a total counts, and values that can be read
two ways are said; an ordinary file gets no new sentence."""
import os
import re
import shutil

import pytest

from meshpool_harness import docread
from tests import bring_files as BF


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch):
    monkeypatch.setitem(os.environ, "MH_DOC_CACHE", "0")


def _read(make, tmp_path, name="book.xlsx", **kw) -> str:
    p = tmp_path / name
    make(p)
    return docread.extract(p, **kw)


def _notes(text: str) -> list[str]:
    return [x for x in text.splitlines() if x.startswith("[Note: ")]


# ------------------------------------------------------------------------------------------------ hidden cells and totals
def test_a_filter_hides_rows_and_only_the_total_that_counts_them_is_named(tmp_path):
    text = _read(BF.filtered_ledger, tmp_path)
    assert "| Giza | 7 | [hidden row: filtered out]" in text and "| Cairo | 200 |\n" in text
    total = [x for x in _notes(text) if "total" in x]
    assert len(total) == 1 and "B9" in total[0] and "27" in total[0] and "B8" not in total[0]


@pytest.mark.parametrize("formula, value, named", [
    ("=SUM(B2:B4)", 1030, True), ("=SUBTOTAL(9,B2:B4)", 1030, True), ("=B2+B3+B4", 1030, False), ("=AVERAGE(B2:B4)", 343.33, False), ("=SUBTOTAL(109,B2:B4)", 31, False), ("=SUM(B2:B4)-B3", 31, False),
    ("=B2+B4", 31, False), ("=MAX(D2:D4)", 0, False)])
def test_a_total_is_named_only_when_a_hidden_row_counts_in_it(tmp_path, formula, value, named):
    p = tmp_path / "t.xlsx"
    BF._save(p, {"S": [["Item", "2025"], ["Rent", 11], ["Old", 999], ["Power", 20], ["Total", formula]]},
             lambda wb: setattr(wb["S"].row_dimensions[3], "hidden", True))
    BF.calculated(p, {(1, "B5"): value})
    text = docread.extract(p)
    assert "| Old | 999 | [hidden row]" in text
    assert bool([x for x in _notes(text) if "B5" in x]) is named


def test_a_total_over_a_hidden_column_and_over_a_hidden_row_of_another_sheet(tmp_path):
    p = tmp_path / "t.xlsx"

    def look(wb):
        wb["S"].column_dimensions["C"].hidden = True
        wb["S"].row_dimensions[3].hidden = True
    BF._save(p, {"S": [["Item", "Jan", "Feb", "All"], ["Rent", 10, 77, "=SUM(B2:C2)"], ["Old", 5, 6, 11]], "Front": [["Costs", "=SUM(S!B2:B3)"]]}, look)
    BF.calculated(p, {(1, "D2"): 87, (2, "B1"): 15})
    notes = _notes(docread.extract(p))
    assert any("D2" in x and "column C" in x and "77" in x for x in notes), notes
    assert any("the total in B1 includes hidden row 3 of the sheet S]" in x for x in notes), notes      # no amount: a subtotal there could hold it too


def test_a_range_carries_the_same_marks(tmp_path):
    p = tmp_path / "book.xlsx"
    BF.hidden_parts(p)
    text = docread.xlsx_range(p, "Costs!A4:B6")
    assert "hidden" in text and "999" in text, text


def test_closed_groups_are_marked_and_their_subtotals_raise_nothing(tmp_path):
    text = _read(BF.closed_groups, tmp_path)
    assert text.count("[hidden row: in a closed group]") == 4
    assert not [x for x in _notes(text) if "total" in x]


def test_a_long_workbook_names_the_sheets_that_were_cut(tmp_path):
    p = tmp_path / "tabs.xlsx"
    BF.thirty_tabs(p, 120)
    text = docread.extract(p, 20000)
    top = text.split("## Sheet:")[0]
    assert "Branch 30" in top and re.search(r"Not read yet: Branch \d\d", top)
    assert "Not shown at all" in text[-900:]
    assert "Not read yet" not in docread.extract(p)


def test_a_short_workbook_of_thirty_tabs_is_whole_and_says_nothing(tmp_path):
    text = _read(BF.thirty_tabs, tmp_path)
    assert text.count("## Sheet: ") == 30 and not _notes(text)


# ------------------------------------------------------------------------------------------------ headings, units, text numbers
def test_headings_on_three_lines_are_read_down(tmp_path):
    note = next(x for x in _notes(_read(BF.three_line_headings, tmp_path)) if "headings" in x)
    assert "C = 2025 / H1 / Budget" in note and "G = 2024 / H1 / Budget" in note


def test_a_cell_merged_down_counts_for_its_rows(tmp_path):
    assert any('A2:A4 "Cairo"' in x and 'A5:A6 "Giza"' in x for x in _notes(_read(BF.merged_down, tmp_path)))


def test_one_column_written_four_ways(tmp_path):
    notes = " ".join(_notes(_read(BF.one_column_four_ways, tmp_path)))
    assert '"1 200" = 1200' in notes and '"1.200,00" = 1200' in notes and '"(50)" = -50' in notes
    assert '"1,200" in B2 can be read as 1200 or as 1.2' in notes and '"1,200" =' not in notes


def test_a_figure_with_two_readings_is_listed_without_a_value(tmp_path):
    text = _read(lambda p: BF._save(p, {"S": [["Item", "Sales"], ["Cairo", "1,200"], ["Giza", "1,350.50"], ["Tanta", 900]]}), tmp_path)
    assert "can be read" not in text and '"1,200";' in text and '"1,350.50" = 1350.5' in text, text


@pytest.mark.parametrize("others, open_", [
    (["5.01%", "0.98"], False), (["5,01%", "0,98"], False), (["1.250.000", "0,98"], False), (["1.350"], False), ([900], False), (["1,200,000.00", "12.5"], False),
    (["1,250.50", "1.250,50"], True), (["1 200", "1,250.50"], True), (["12.5", "12,5"], True)])
def test_a_figure_is_open_only_where_its_own_column_is_written_in_more_than_one_way(tmp_path, others, open_):
    rows = [["Item", "Sales"], ["Cairo", "2.375"], *(["Giza", x] for x in others)]
    text = _read(lambda p: BF._save(p, {"S": rows}), tmp_path)
    assert ("can be read as" in text) is open_ and '"2.375" =' not in text, text
    if all(isinstance(x, str) for x in others):
        (tmp_path / "t.tsv").write_text("\n".join("\t".join(row) for row in rows) + "\n")
        text = docread.extract(tmp_path / "t.tsv")
        assert ("can be read as" in text) is open_ and '"2.375" is' not in text, text


@pytest.mark.parametrize("head", ["Cost centre", "GL", "Kostenstelle", "Drawing", "Nr.", "Uhrzeit"])
@pytest.mark.parametrize("codes", [["10.100", "10.200", "10.300"], ["1.1", "1.2", "2.1"], ["14.30", "15.45", "16.00"]])
@pytest.mark.parametrize("amounts", [["1.250", "3.400", "7.900"], ["1,250", "3,400", "7,900"], [1250, 3400, 7900]])
def test_codes_items_and_times_settle_nothing_and_are_not_called_open(tmp_path, head, codes, amounts):
    """1.1 in the first column was taken as proof that 1.250 in the last is 1.25, and 10.100 was called open."""
    notes = " ".join(_notes(_read(lambda p: BF._save(p, {"S": [[head, "Betrag"], *map(list, zip(codes, amounts))]}), tmp_path)))
    assert "can be read as" not in notes and "=" not in notes and codes[0] not in notes, notes


def test_version_numbers_are_not_figures(tmp_path):
    assert not _notes(_read(lambda p: BF._save(p, {"S": [["Item", "Version"], ["App", "1.200"], ["Site", "1.350"]]}), tmp_path))


@pytest.mark.parametrize("make, unit", [(BF.lakhs, "lakhs"), (BF.arabic_figures, "بالألف"), (BF.shown_in_thousands, "EGP 000s")])
def test_the_unit_of_the_title_stays_with_the_figures(tmp_path, make, unit):
    assert any("unit in the title" in x and unit in x for x in _notes(_read(make, tmp_path)))


def test_arabic_digits_and_lakh_grouping_are_one_number(tmp_path):
    arabic = " ".join(_notes(_read(BF.arabic_figures, tmp_path, "a.xlsx")))
    assert "= 1200" in arabic and "= -50" in arabic and "= 12.5" in arabic
    assert '"1,20,000" = 120000' in " ".join(_notes(_read(BF.lakhs, tmp_path, "l.xlsx")))


def test_figures_excel_shows_in_thousands_say_what_the_file_holds(tmp_path):
    assert any("1,235" in x and "1234567" in x for x in _notes(_read(BF.shown_in_thousands, tmp_path)))


def test_links_macros_and_pivots_are_said_once(tmp_path):
    links = _notes(_read(BF.linked, tmp_path, "l.xlsx"))
    assert len(links) == 1 and "prices 2024.xlsx" in links[0] and "mona" not in links[0]
    macros = _notes(_read(BF.macro_book, tmp_path, "m.xlsm"))
    assert len(macros) == 1 and "macros" in macros[0]
    pivots = _notes(_read(BF.pivot, tmp_path, "p.xlsx"))
    assert len(pivots) == 1 and "pivot table" in pivots[0] and "Data!A1:B4" in pivots[0] and "05 January 2026" in pivots[0]


def test_ordinary_workbooks_get_no_new_sentence(tmp_path):
    for name, p in BF.ordinary_books(tmp_path / "ok").items():
        text = docread.extract(p)
        gap = ["[Note: row 3 is empty and not shown]"] if name == "layout" else []       # the one with an empty row under its title
        assert _notes(text) == gap and "hidden" not in text, (name, text)


def test_real_dates_that_were_swapped_are_pointed_out(tmp_path):
    assert any("swapped" in x and "15/04/2026" in x for x in _notes(_read(BF.swapped_dates, tmp_path)))


@pytest.mark.skipif(not shutil.which("soffice"), reason="needs LibreOffice to write an .xls")
def test_an_old_xls_marks_what_is_hidden_and_reads_its_dates(tmp_path):
    import datetime
    import subprocess
    BF.hidden_parts(tmp_path / "hidden.xlsx")
    BF._save(tmp_path / "dates.xlsx", {"L": [["Date", "Paid", "Sales"], [datetime.datetime(2026, 5, 3), True, 1250]]})
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/prof", "--headless", "--convert-to", "xls", "--outdir", str(tmp_path),
                    str(tmp_path / "hidden.xlsx"), str(tmp_path / "dates.xlsx")], capture_output=True, timeout=120, check=True)
    text = docread.extract(tmp_path / "hidden.xls")
    assert "| Old provision | 999.0 | c | [hidden row" in text and "hidden column C" in text and "Rent | 100.0 | a |\n" in text
    plain = docread.extract(tmp_path / "dates.xls")
    assert "| 2026-05-03 00:00:00 | True | 1250.0 |" in plain and not _notes(plain)


# ------------------------------------------------------------------------------------------------ review round 1
_ROWS = [["Item", "2025"], ["Rent", 11], ["Old", 999], ["Power", 20]]


def _hidden3(tmp_path, sheets, values, look=None) -> list[str]:
    """What is said of totals in a book whose third row (999) is hidden in the first sheet."""
    def hide(wb):
        wb.worksheets[0].row_dimensions[3].hidden = True
        if look:
            look(wb)
    p = tmp_path / "t.xlsx"
    BF._save(p, sheets, hide)
    BF.calculated(p, values)
    return [x for x in _notes(docread.extract(p)) if "include" in x or "hidden sheet" in x]


@pytest.mark.parametrize("last, value", [
    ("=B5-SUM(B2:B4)", 0), ("=SUM(B2:B4)-B5", 0), ("=ROUND(SUM(B2:B4)-B5,0)", 0), ("=SUM(B2:B4)-1030", 0), ('=IF(SUM(B2:B4)=B5,"OK","Check")', "OK"),
    ("=SUM(B2:B4)-B5+B6", 0), ("=SUM(B2:B4)-B5+50", 50), ("=2000-SUM(B2:B4)+B5", 2000)])
def test_a_check_or_a_sum_that_is_taken_away_is_not_a_total_with_the_hidden_row(tmp_path, last, value):
    said = _hidden3(tmp_path, {"S": [*_ROWS, ["Total", "=SUM(B2:B4)"], ["Adjustment", 0], ["Check", last]]}, {(1, "B5"): 1030, (1, "B7"): value})
    assert len(said) == 1 and "B5" in said[0] and "B7" not in said[0], said


@pytest.mark.parametrize("last, value", [
    ("=B2+B3", 1010), ("=B2-B3", -988), ("=B2+B4-B3", -968), ("=SUM(B2:B4)-SUM(C2:C4)", 1030), ("=SUM(B2:B4)/1000", 1.03), ("=SUM(B2:B4)*1.14", 1174.2),
    ("=ROUND(SUM(B2:B4),0)", 1030), ("=AVERAGE(B2:B4)", 343.33), ('=SUMIF(A2:A4,"Old",B2:B4)', 999), ("=SUM(B2:B3,B4)", 1030), ("=-SUM(B2:B4)", -1030),
    ("=5000-SUM(B2:B4)", 3970), ("=AGGREGATE(9,6,B2:B4)", 1030), ("=SUM(B3)", 999), ("=B2/SUM(B2:B4)", 0.01)])
def test_only_a_sum_over_one_range_is_called_a_total(tmp_path, last, value):
    """A due date, a variance and twelve months rolled on were called totals. Now any other formula gets no sentence, also one that is a total."""
    assert not _hidden3(tmp_path, {"S": [*_ROWS, ["Result", last]]}, {(1, "B5"): value})


@pytest.mark.parametrize("formula, value, says", [
    ("=Old!B2", 7, "the figure in B5 comes from the hidden sheet Old"), ("=SUM(Old!B1:B2)", 12, "the total in B5 includes cells of the hidden sheet Old"), ("=SUM(B2,B4)+Old!B1", 36, ""),
    ("=B2+Old!B1", 16, ""), ("=B2*Old!B1", 55, ""), ("=VLOOKUP(A2,Old!A1:B2,2,0)", 5, ""),
    ("=IF(Old!B1>3,B2,B4)", 11, ""), ("=Old!A1", "x", "")])
def test_a_figure_from_a_hidden_sheet_is_said_and_a_rate_or_a_list_there_is_not(tmp_path, formula, value, says):
    p = tmp_path / "t.xlsx"
    BF._save(p, {"S": [*_ROWS, ["Total", formula]], "Old": [["x", 5], ["y", 7]]}, lambda wb: setattr(wb["Old"], "sheet_state", "hidden"))
    BF.calculated(p, {(1, "B5"): value})
    said = [x for x in _notes(docread.extract(p)) if "hidden sheet" in x]
    assert (len(said) == 1 and says in said[0]) if says else not said, said


@pytest.mark.parametrize("rows", [
    [["Item", "Description", "Qty"], ["1.100", "Excavation", 120], ["1.200", "Backfill", 80], ["2.100", "Concrete", 55]],
    [["WBS", "Task", "Days"], ["1.100", "Design", 20], ["1.200", "Permits", 35]],
    [["", "Text", "Pages"], ["4.100", "Payment", 3], ["4.2.10", "Retention", 2]],
    [["بند", "الوصف"], ["1.100", "حفر"], ["1.200", "ردم"]],
    [["Pair", "Rate", "Sales"], ["GBPUSD", "1.250", "1,200"], ["EURUSD", "1.085", "3,400"], ["USDJPY", "149.250", 950]],
    [["Bond", "Coupon", "Price"], ["T27", "4.125", "98.500"], ["T29", "3.875", "96.250"]],
    [["Shop", "Sales KWD"], ["Salmiya", "1.250"], ["Hawalli", "2.375"]]])
def test_numbering_rates_and_three_decimals_are_not_open(tmp_path, rows):
    text = _read(lambda p: BF._save(p, {"S": rows}), tmp_path)
    assert "can be read as" not in text, text
    if rows[1][0][0].isdigit():
        assert "stored as text" not in text, text


@pytest.mark.parametrize("text, note", [
    ("site;lat;lon\nCairo;30.044;31.235\nTanta;30.788;31.000\n", ""), ("site;lat\nCairo;30,044\nTanta;30,788\n", ""),
    ("shop;KWD\nA;1.250\nB;2.375\n", ""), ("Item;Text\n1.100;Dig\n1.200;Fill\n", ""), ("m,score\nA,3-1-20\nB,2-2-20\n", ""), ("m,score\nA,3-14-20\nB,14-2-20\n", ""),
    ("shop;sales\nA;1.250\nB;2.375\n", ""), ("shop;sales\nA;1.250\nB;2.375,50\nC;2,375.50\n", "can be read as"), ("d,x\n03/04/2026,1\n04/05/2026,2\n", ""),
    ("Paid,x\n3-1-20,1\n2-2-20,2\n", ""),
    ("Paid,x\n3-14-20,1\n14-2-20,2\n", "with the month first")])
def test_the_heading_of_a_csv_settles_its_figures_and_dates(tmp_path, text, note):
    (tmp_path / "t.csv").write_text(text)
    notes = " ".join(_notes(docread.extract(tmp_path / "t.csv")))
    assert (note in notes) if note else not notes, notes


# ------------------------------------------------------------------------------------------------ review round 2
_KEYS = [["Item", "Cost", "Key", "Weight", "Flag"], ["Rent", 10, "x", 0.5, 1], ["Old", 999, "y", 0.1, 0], ["Power", 20, "x", 0.4, 1], ["Switch", None, None, 2, None]]


@pytest.mark.parametrize("formula, value, says", [
    # the hidden row is in the formula and not in its result: nothing to say
    ('=SUMPRODUCT(--(C2:C4="x"),B2:B4)', 30, ""), ('=SUMPRODUCT(N(C2:C4="x"),B2:B4)', 30, ""), ('=SUMPRODUCT(1*(C2:C4="x"),B2:B4)', 30, ""),
    ('=SUMPRODUCT((C2:C4="x")*B2:B4)', 30, ""), ("=SUMPRODUCT(E2:E4,B2:B4)", 30, ""), ("=CHOOSE(D5,SUM(B2:B4),B2+B4)", 30, ""),
    ("=IFERROR(B2+B4,SUM(B2:B4))", 30, ""), ("=IF(D5=1,SUM(B2:B4),B2+B4)", 30, ""), ("=SUM(B2:B4)*(D5-2)+30", 30, ""), ("=MIN(SUM(B2:B4),30)", 30, ""),
    ('=IF(SUM(B2:B4)>500,B2,B4)', 10, ""), ('=SUM(B2:B4)-SUMIF(C2:C4,"y",B2:B4)', 30, ""), ("=AGGREGATE(9,5,B2:B4)", 30, ""),
    # a function that is not known here, and a result that does not fit: nothing is proven
    ("=SUM(B2:B4)+NOSUCH(B2)", 1040, ""), ("=ROUND(SUM(B2:B4),0)", 30, ""),
    # more than a sum: nothing is said, whatever the hidden row does there. Working these out cost minutes and called shares totals
    ("=SUMPRODUCT(D2:D4,B2:B4)", 112.9, ""), ("=IF(D5=2,SUM(B2:B4),SUM(D2:D4))", 1029, ""), ("=IF(SUM(B2:B4)>500,SUM(B2:B4),0)", 1029, ""),
    ("=MAX(SUM(B2:B4),0)", 1029, ""), ("=SUM(B2:B4)*D5", 2058, ""), ('="Total "&SUM(B2:B4)', "Total 1029", ""),
    # it is in the sum, with the amount it is there with
    ("=SUM(B2:B4)", 1029, "the total in B6 includes hidden row 3, which adds 999]"), ("= sum( $B$2:$B$4 ) ", 1029, "which adds 999]")])
def test_a_total_is_named_by_what_the_hidden_row_does_to_its_result(tmp_path, formula, value, says):
    said = _hidden3(tmp_path, {"S": [*_KEYS, ["Total", formula]]}, {(1, "B6"): value})
    assert (len(said) == 1 and said[0].endswith(says)) if says else not said, said


def test_a_subtotal_of_what_is_seen_names_only_the_rows_it_counts(tmp_path):
    """SUBTOTAL(9) leaves out what a filter hides and counts what was hidden by hand; a column total beside it names both."""
    def look(wb):
        wb["S"].auto_filter.ref = "A1:B4"
        wb["S"].auto_filter.add_filter_column(0, ["Rent"])
        wb["S"].row_dimensions[5].hidden = True
    said = _hidden3(tmp_path, {"S": [*_ROWS, ["Late", 7], ["Seen", "=SUBTOTAL(9,B2:B5)"], ["All", "=SUM(B2:B5)"]]}, {(1, "B6"): 38, (1, "B7"): 1037}, look)
    assert len(said) == 2 and "B6 includes hidden row 5, which adds 7]" in said[0] and "B7 includes hidden rows 3 and 5, which add 1006]" in said[1], said


def test_a_total_that_was_never_calculated_is_named_too(tmp_path):
    p = tmp_path / "t.xlsx"
    BF._save(p, {"S": [*_KEYS, ["Total", "=SUM(B2:B4)"], ["Kept", "=IF(D5=1,SUM(B2:B4),B2)"]]}, lambda wb: setattr(wb["S"].row_dimensions[3], "hidden", True))
    said = [x for x in _notes(docread.extract(p)) if "include" in x]
    assert len(said) == 1 and "B6 includes hidden row 3, which adds 999]" in said[0], said


@pytest.mark.parametrize("formula, value, says", [
    ("=CHOOSE(2,SUM(Old!B1:B2),B2)", 11, ""), ("=IFERROR(B2,Old!B1)", 11, ""), ("=SUM(Old!B1:B2)", 12, "cells of the hidden sheet Old"),
    ("=B2-SUM(Old!B1:B2)", -1, "")])
def test_a_hidden_sheet_is_named_only_when_the_result_needs_it(tmp_path, formula, value, says):
    said = _hidden3(tmp_path, {"S": [*_ROWS, ["Total", formula]], "Old": [["x", 5], ["y", 7]]}, {(1, "B5"): value},
                    lambda wb: setattr(wb["Old"], "sheet_state", "hidden"))
    assert (len(said) == 1 and says in said[0]) if says else not said, said


def test_long_formulas_take_time_by_their_length(tmp_path):
    """The signs were found by reading the formula from its start again at every sign: 60 long ones took eight seconds."""
    import time
    rows = [[f"i{r}", r] for r in range(1, 1400)]
    for r in range(60):
        rows[r].append("=" + "-".join(f"B{i}" for i in range(1, 1400)))
    BF._save(tmp_path / "t.xlsx", {"S": rows}, lambda wb: setattr(wb["S"].row_dimensions[3], "hidden", True))
    t = time.process_time()
    docread.extract(tmp_path / "t.xlsx")
    assert time.process_time() - t < 5


@pytest.mark.parametrize("rows, open_", [
    ([["Client", "Montant", "Taux"], ["A", "1.250", "1,085"], ["B", "3.400", "1,120"]], False),
    ([["Client", "Betrag", "Menge"], ["A", "1.250", "1,085"], ["B", "3.400", "2,120"]], False), ([["Client", "Sales"], ["A", "1,200"], ["B", "3.400,50"], ["C", "3,400.50"]], True),
    ([["Client", "Rate", "Sales"], ["A", "1.250", "1,200,000"], ["B", "1.120", "3,400"]], False),
    ([["Client", "Rate", "Sales"], ["A", "1.250", "1,200.50"], ["B", "1.120", "3,400"]], False),
    ([["Client", "Sales"], ["A", "1,200"], ["B", "3,400"]], False)])
def test_only_a_figure_with_one_reading_settles_another(tmp_path, rows, open_):
    text = _read(lambda p: BF._save(p, {"S": rows}), tmp_path)
    assert ("can be read as" in text) is open_, text
    (tmp_path / "t.txt").write_text("\n".join("\t".join(row) for row in rows) + "\n")
    (tmp_path / "t.txt").rename(tmp_path / "t.tsv")
    assert ("can be read as" in docread.extract(tmp_path / "t.tsv")) is open_


@pytest.mark.parametrize("title, head, dates", [
    ("Ledger", "Date", True), ("Version 3", "Posted", True), ("Score sheet", "Due", True), ("Results", "Score", False), ("March", "Size", False)])
def test_the_heading_right_above_says_what_a_column_holds(tmp_path, title, head, dates):
    text = _read(lambda p: BF._save(p, {"S": [[title], [head, "Amount"], ["25/04/2026", 5], ["05/26/2026", 6]]}), tmp_path)
    assert ("with the month first" in text) is dates, text


def test_a_title_does_not_make_the_figures_below_it_codes(tmp_path):
    text = _read(lambda p: BF._save(p, {"S": [["Account 2025"], ["Amount", "Site"], ["1,200", "A"], ["3,400", "B"]]}), tmp_path)
    assert 'stored as text: A3 "1,200"; A4 "3,400"]' in text, text


# ------------------------------------------------------------------------------------------------ review round 3
_IN = [["Rent", 11], ["Old", 999], ["Power", 20], ["Paid", 5]]


@pytest.mark.parametrize("cells", [
    # a balance carried on, a change since the line before, a figure that runs along with its list
    {f"C{r}": f"=C{r - 1}+B{r}-1" if r > 2 else "=B2-1" for r in range(2, 7)}, {f"C{r}": f"=B{r}-B{r - 1}" for r in range(3, 7)},
    {f"C{r}": f"=SUM(B$2:B{r})" for r in range(2, 6)}, {f"C{r}": f"=C{r - 1}+D$1" for r in range(3, 7)},
    # a share, a rate, an average by hand, tax, a projection
    {"B6": "=B2/SUM(B2:B5)"}, {"B6": "=SUM(B2:B5)/SUM(B2:B3)-1"}, {"B6": "=SUM(B2:B5)/4"}, {"B6": "=SUM(B2:B5)/COUNT(B2:B5)"}, {"B6": "=SUM(B2:B5)*0.14"},
    {"B6": "=SUM(B2:B5)*(1+Rates!B1)"}, {"B6": "=SUM(B2,B4)*(1+Rates!B1)"}, {"B6": "=SUM(B2,B4)/Rates!B1"}, {"B6": "=B2*(1+Rates!B1)"}, {"B6": "=(B2+B4)*Rates!B1+B5"},
    # a subtotal is left out of a subtotal, hidden or not
    {"B6": "=AGGREGATE(9,3,B2:B5)"}])
def test_right_workbooks_with_a_hidden_row_and_a_hidden_sheet_of_rates_say_nothing(tmp_path, cells):
    p = tmp_path / "t.xlsx"

    def look(wb):
        for at, f in cells.items():
            wb["S"][at] = f
        wb["S"].row_dimensions[3].hidden = True
        wb["Rates"].sheet_state = "hidden"
    BF._save(p, {"S": [["Item", "2025", None, 3], *_IN], "Rates": [["growth", 0.05]]}, look)
    said = [x for x in _notes(docread.extract(p)) if "include" in x or "come" in x]
    assert not said, said


def test_a_filtered_bank_statement_says_only_what_is_hidden(tmp_path):
    p = tmp_path / "t.xlsx"
    rows = [["Date", "In", "Out", "Balance"], ["1 May", 2, 1, "=B2-C2"], *([f"{r} May", r, 1, f"=D{r - 1}+B{r}-C{r}"] for r in range(3, 62))]
    BF._save(p, {"Bank": rows}, lambda wb: [setattr(wb["Bank"].row_dimensions[r], "hidden", True) for r in range(3, 62, 2)])
    assert not [x for x in _notes(docread.extract(p)) if "include" in x]


@pytest.mark.parametrize("formula, says", [
    ("=SUM(B2:B5)", "which adds 999]"), ("=SUM($B$2:$B$5)", "which adds 999]"), ("=SUBTOTAL(9,B2:B5)", "which adds 999]"),
    ("=SUM(2:5)", "which adds 999]"), ("=SUBTOTAL(109,B2:B5)", "")])
def test_plain_sums_with_a_hidden_row_are_still_named(tmp_path, formula, says):
    p = tmp_path / "t.xlsx"
    BF._save(p, {"S": [["Item", "2025"], *_IN, ["Total", formula]]}, lambda wb: setattr(wb["S"].row_dimensions[3], "hidden", True))
    said = [x for x in _notes(docread.extract(p)) if "include" in x]
    assert (len(said) == 1 and said[0].endswith(says)) if says else not said, said


def test_a_grand_total_counts_the_hidden_row_as_often_as_its_subtotals_do(tmp_path):
    p = tmp_path / "t.xlsx"
    BF._save(p, {"S": [["Item", "2025"], *_IN, ["Costs", "=SUM(B2:B5)"], ["All", "=SUM(B2:B6)"], ["Rest", "=SUM(B2:B5)-B6+7"]]},
             lambda wb: setattr(wb["S"].row_dimensions[3], "hidden", True))
    said = [x for x in _notes(docread.extract(p)) if "include" in x]
    assert said == ["[Note: the totals in B6:B7 include hidden row 3]"], said              # 999 in one, 1998 in the other: no amount


def test_many_totals_over_a_long_list_with_hidden_rows_are_read_in_time(tmp_path):
    """There is no limit on the work any more, so its size is held here: 4,000 rows, half of them hidden, and 8,000 sums."""
    import time
    rows = [["Item", "Cost", "So far", "All"], *([f"i{r}", r, f"=SUM(B$2:B{r})", "=SUM(B$2:B$4001)" if r % 2 else f"=SUM(B2:B{r})"] for r in range(2, 4002))]
    BF._save(tmp_path / "t.xlsx", {"S": rows}, lambda wb: [setattr(wb["S"].row_dimensions[r], "hidden", True) for r in range(3, 4001, 2)])
    t = time.process_time()
    docread.extract(tmp_path / "t.xlsx", sheet="S")
    assert time.process_time() - t < 12


@pytest.mark.parametrize("rows, open_", [
    ([["A", "125.000,00", "1.250"], ["B", "98.500,00", "3.400"]], False), ([["A", "1 250 000", "1,085"], ["B", "790 000", "1,045"]], False),
    ([["A", "1 250 000", "2,375"], ["B", "790 000", "12,5"]], False), ([["A", "1,250,000", "2.375"], ["B", "790,000", "1.125"]], False),
    ([["A", "1 350", "1,200"], ["B", "1.450,00", "3,400"]], False), ([["A", "1 350", "1,200"], ["B", "7", "1 350"], ["C", "8", "1.450,00"]], True)])
def test_no_value_is_stated_for_a_figure_with_two_readings(tmp_path, rows, open_):
    """Neither the heading nor the other columns settle it: each rule that let them do so stated a wrong amount in some right file."""
    two = [v for row in rows for v in row if re.fullmatch(r"\d[.,]\d{3}", v)]
    for head in ("Coupon", "Amount"):
        text = " ".join(_notes(_read(lambda p, h=head: BF._save(p, {"S": [["Bond", "Nominal", h], *rows]}), tmp_path, f"{head}.xlsx")))
        assert not [v for v in two if f'"{v}" =' in text] and ("can be read as" in text) is open_, text


@pytest.mark.parametrize("rows", [
    [["Item", "Share"], ["A", "12.500"], ["B", "37.250"], ["C", "50.250"], ["Total %", "100.000"]], [["Item", "Share %"], ["A", "12.500"], ["B", "37.250"]],
    [["Item", "Sales"], ["A", "1,200"], ["B", "3,400"]], [["Bond", "Coupon"], ["A", "4.125"], ["B", "3.875"]]])
def test_what_nobody_would_ask_is_not_called_open_and_gets_no_value(tmp_path, rows):
    text = " ".join(_notes(_read(lambda p: BF._save(p, {"S": rows}), tmp_path)))
    assert "can be read as" not in text and "=" not in text, text


# ------------------------------------------------------------------------------------------------ empty rows
GAP = "[Note: rows 2, 5 and 6 are empty and not shown]"
GAPS = [["Input", "Value"], [], ["Capacity, MW", 50], ["Load factor", 0.31], [], [], ["Price, USD/MWh", 62]]


def test_empty_rows_that_are_left_out_are_named_in_every_kind_of_table(tmp_path):
    """The price stands in row 7. Shown under three others without a word, a model said row 4 and wrote formulas to B4."""
    import subprocess
    new, text = tmp_path / "gap.xlsx", tmp_path / "gap.csv"
    BF._save(new, {"Inputs": GAPS, "Plain": [["Item", "Value"], ["Rent", 5]]})
    for to in ("xls", "ods"):
        subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/prof", "--headless", "--convert-to", to, "--outdir", str(tmp_path),
                        str(new)], capture_output=True, timeout=120, check=True)
    text.write_text("\n".join(";".join(map(str, row)) for row in GAPS) + "\n\n\n")
    for p in (new, tmp_path / "gap.xls", tmp_path / "gap.ods", text):
        said = docread.extract(p)
        assert _notes(said) == [GAP] and said.index(GAP) < said.index("| Capacity"), (p.name, said)


@pytest.mark.parametrize("empty, says", [
    ([3], "row 3 is empty"), ([3, 4], "rows 3 and 4 are empty"), (range(3, 90), "rows 3 to 89 are empty"),
    (range(2, 190, 2), "rows 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24 and 82 more are empty"),
    ([1, 2, 5], "rows 1, 2 and 5 are empty"), ([], ""), ([195, 196, 197], "")])
def test_long_runs_and_many_gaps_stay_one_short_line(tmp_path, empty, says):
    """Only what is left out before the last filled row counts."""
    empty = set(empty)
    last = 190 if 195 in empty else 197
    body = "\n".join("" if n in empty else f"Item {n};{n}" for n in range(1, last + 1))
    p = tmp_path / "list.csv"
    p.write_text(body + "\n")
    assert _notes(docread.extract(p)) == ([f"[Note: {says} and not shown]"] if says else [])


def test_only_the_rows_that_are_shown_are_looked_at_for_gaps(tmp_path):
    p = tmp_path / "long.xlsx"
    BF._save(p, {"S": [[] if n in (4, 260) else [f"Item {n}", n] for n in range(1, 400)]})
    assert _notes(docread.extract(p)) == ["[Note: row 4 is empty and not shown]"]
