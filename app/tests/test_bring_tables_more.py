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
    ("=B2+B3+B4", 1030, True), ("=AVERAGE(B2:B4)", 343.33, True), ("=SUBTOTAL(109,B2:B4)", 31, False), ("=SUM(B2:B4)-B3", 31, False),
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
    assert any("B1" in x and "row 3" in x and "5" in x for x in notes), notes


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
    assert '"1,200" in B2 can be read as 1200 or as 1.2' in notes


def test_a_text_thousands_that_nothing_contradicts_is_one_number(tmp_path):
    text = _read(lambda p: BF._save(p, {"S": [["Item", "Sales"], ["Cairo", "1,200"], ["Giza", "1,350.50"], ["Tanta", 900]]}), tmp_path)
    assert "can be read" not in text and '"1,200" = 1200' in text


@pytest.mark.parametrize("others, open_", [(["5.01%", "0.98"], False), (["5,01%", "0,98"], False), (["1.250.000", "0,98"], False),
                                           (["1.350"], True), ([900], True)])
def test_a_point_before_three_digits_is_open_only_where_points_are_not_the_decimals(tmp_path, others, open_):
    text = _read(lambda p: BF._save(p, {"S": [["Item", "Sales"], ["Cairo", "2.375"], *(["Giza", x] for x in others)]}), tmp_path)
    assert ("can be read as" in text) is open_, text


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
        assert not _notes(text) and "hidden" not in text, (name, text)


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
