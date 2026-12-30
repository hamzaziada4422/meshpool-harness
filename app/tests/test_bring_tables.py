"""Workbooks and tables as other people leave them: hidden rows and columns are marked and a total over them is pointed out,
formulas never calculated are said once, and a number with two readings is not guessed. (Cells keep what the file says.)"""
from __future__ import annotations

import re

import pytest

from tests import bring_files as BF
from meshpool_harness import docread


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")


def _read(tmp_path, make, name="x.xlsx") -> str:
    make(tmp_path / name)
    return docread.extract(tmp_path / name)


def _line(text, word) -> str:
    return next(ln for ln in text.splitlines() if word in ln)


def test_a_hidden_row_and_column_are_marked(tmp_path):
    text = _read(tmp_path, BF.hidden_parts)
    assert "hidden" in _line(text, "999") and "hidden" in _line(text, "555")          # by hand, and by a filter
    assert "hidden" not in _line(text, "Rent") and "hidden" not in _line(text, "Power")
    assert re.search(r"hidden column[^\n]*\bC\b|column[^\n]*\bC\b[^\n]*hidden", text, re.I)


def test_a_total_over_hidden_rows_is_pointed_out(tmp_path):
    text = _read(tmp_path, BF.hidden_parts)
    said = [ln for ln in text.splitlines() if not ln.startswith("|") and "hidden" in ln and re.search(r"(?i)\btotal|\bB6\b", ln)]
    assert len(said) == 1, text


def test_the_management_accounts_keep_unit_numbers_and_what_is_hidden(tmp_path):
    text = _read(tmp_path, BF.management_accounts)
    for x in ("EGP 000s", "1,200", "1 350", "(50)", "1.450,00", "hidden sheet"):
        assert x in text, x
    assert "hidden" in _line(text, "Old adjustment")


def test_formulas_never_calculated_are_said_once(tmp_path):
    text = _read(tmp_path, BF.never_calculated)
    assert len(re.findall(r"(?i)never (?:been )?calculated|not (?:been )?calculated", text)) == 1, text


def test_a_hidden_helper_column_is_a_mark_and_no_warning(tmp_path):
    text = _read(tmp_path, BF.helper_column)
    assert "hidden" in text and not re.search(r"(?i)B4[^\n]*(?:includes|counts|adds)|total[^\n]*hidden|hidden[^\n]*total", text), text


def test_an_ordinary_workbook_reads_as_before(tmp_path):
    assert _read(tmp_path, BF.plain_book) == ("# x.xlsx\nSheets: Sheet\n\n## Sheet: Sheet (4 rows x 2 columns)\n| Item | 2025 |\n|---|---|\n"
                                              "| Rent | 100 |\n| Power | 200 |\n| Sum | 300 |")


def test_a_table_in_old_arabic_encoding_keeps_its_words_and_columns(tmp_path):
    text = _read(tmp_path, BF.semicolons, "sales.csv")
    assert "| القاهرة | 1250,50 | 12,5 |" in text


def test_a_web_page_called_xls_is_read_and_named_once(tmp_path):
    text = _read(tmp_path, BF.web_page_xls, "export.xls")
    assert "| Cairo | 1250 |" in text and text.count("really a web page") == 1


def test_a_long_ledger_says_how_much_was_read(tmp_path):
    text = _read(tmp_path, lambda p: BF.big_ledger(p, 3000))
    assert "first 200 of 3001 rows" in text
