"""Bounds and missing results when reading the material for a deck."""
import sys
from pathlib import Path
from zipfile import ZipFile

import openpyxl
import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
import deck  # noqa: E402


def _rewrite_sheet(path, sheet, old, new):
    with ZipFile(path) as book:
        entries = [(entry, book.read(entry)) for entry in book.infolist()]
    with ZipFile(path, "w") as book:
        for entry, data in entries:
            if entry.filename == f"xl/worksheets/sheet{sheet}.xml":
                assert old in data
                data = data.replace(old, new, 1)
            book.writestr(entry, data)


def _notes(path, files=(), text=""):
    d = deck.Deck()
    d.given(*files, text=text)
    d.figures({"kiln rent": "EUR 47.3m"})
    p = d.page("The kilns stayed open", source="Workshop ledger")
    p.text(p.body, "The workshop stayed open through the year.")
    faults = d.save(path)
    assert not any("not found in" in line or "no figure is called unknown" in line for _, line in faults)
    return [line for _, line in d.notes]


def test_workbook_cell_cap_applies_even_below_the_text_limit(tmp_path):
    path = tmp_path / "wide.xlsx"
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["XFD100"] = 12, 13
    wb.save(path)
    _, bad = deck._read_given([path])
    assert len(bad) == 1 and "more than can be looked through" in bad[0]


def test_claimed_dimensions_alone_do_not_use_up_the_cell_cap(tmp_path):
    path = tmp_path / "claims.xlsx"
    wb = openpyxl.Workbook()
    for _ in range(200):
        wb.active.append([12, 13])
    wb.save(path)
    _rewrite_sheet(path, 1, b'ref="A1:B200"', b'ref="A1:XFD1048576"')
    got, bad = deck._read_given([path])
    assert got.split() == ["12", "13"] * 200 and bad == []


@pytest.mark.parametrize("length", [5_000_000, 5_000_001, 5_013_503])
def test_workbook_text_stops_at_the_exact_limit(tmp_path, length):
    path = tmp_path / "long.xlsx"
    width = 153
    full, rest = divmod(length - (width - 1), width)
    wb = openpyxl.Workbook()
    wb.active.append(["a" * (full + (i < rest)) for i in range(width)])
    wb.save(path)
    got, bad = deck._read_given([path])
    assert len(got) <= deck._FILE_MAX
    if length == deck._FILE_MAX:
        assert len(got) == length and bad == []
    else:
        assert len(bad) == 1 and "more than can be looked through" in bad[0]


def test_exact_combined_limit_does_not_read_another_file(tmp_path, monkeypatch):
    monkeypatch.setattr(deck, "_FILE_MAX", 12)
    paths = [tmp_path / f"{i}.txt" for i in range(3)]
    for path, content in zip(paths, ("spare", "bricks", "later")):
        path.write_text(content, encoding="utf-8")
    read, one = [], deck._read_one
    monkeypatch.setattr(deck, "_read_one", lambda p: read.append(p) or one(p))
    assert deck._read_given(paths[:2]) == ("spare\nbricks", [])
    read.clear()
    got, bad = deck._read_given(paths)
    assert read == paths[:2]
    assert got == "spare\nbricks" and len(bad) == 1 and "more than can be looked through" in bad[0]


def test_text_alone_obeys_the_limit(monkeypatch):
    monkeypatch.setattr(deck, "_FILE_MAX", 12)
    assert deck._read_given([], "a" * 12) == ("a" * 12, [])
    got, bad = deck._read_given([], "a" * 13)
    assert len(got) <= 12 and len(bad) == 1 and "more than can be looked through" in bad[0]


def test_oversize_text_without_files_names_the_text(monkeypatch):
    monkeypatch.setattr(deck, "_FILE_MAX", 12)
    _, bad = deck._read_given([], "the kiln rent")
    assert bad == ["the text you gave holds more than can be looked through, so no figure is called unknown"]


@pytest.mark.parametrize("cached,gap", [(False, False), (True, False), (True, True), (False, True)])
def test_only_formulas_without_stored_results_suppress_unknown_figures(tmp_path, monkeypatch, cached, gap):
    path = tmp_path / "rent.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append([12])
    wb.create_sheet().append([None, "=19+23"] if gap else ["=19+23"])
    wb.save(path)
    if cached:
        _rewrite_sheet(path, 2, b"<v></v>", b"<v>42</v>")
    loads, load = [], deck._open_book
    monkeypatch.setattr(deck, "_open_book", lambda p: loads.append(p) or load(p))
    notes = _notes(tmp_path / "rent.pptx", [path])
    assert loads == [path]                                 # one look tells the values and the formulas without one
    if cached:
        assert sum(line.startswith(f"not found in {path}:") for line in notes) == 1
        assert not any("without stored results" in line for line in notes)
    else:
        assert [line for line in notes if "no figure is called unknown" in line] == [
            f"{path} holds formulas without stored results, so no figure is called unknown"
        ]
        assert not any("not found in" in line for line in notes)


def test_unknown_figure_names_the_given_text_when_there_is_no_file(tmp_path):
    notes = _notes(tmp_path / "text.pptx", text="The workshop paid for bricks.")
    assert sum(line.startswith('not found in the text you gave: "kiln rent"') for line in notes) == 1


def test_a_formula_that_stored_an_empty_text_has_a_result(tmp_path):
    path = tmp_path / "rent.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append([12, '=IF(A1>50,"late","")', "bricks"])
    wb.save(path)
    _rewrite_sheet(path, 1, b'<c r="B1">', b'<c r="B1" t="str">')
    got, bad = deck._read_given([path])
    assert got.split() == ["12", "bricks"] and bad == []


@pytest.mark.parametrize("how, value", [
    ("(6.6 / 5.5) ** 0.5 - 1", 0.0954), ("1.05 ** 10", 1.6289), ("2 ** -1", 0.5), ("-2 ** 2", -4.0),
    ("0 ** -1", None), ("(-8) ** 0.5", None), ("9 ** 9 ** 9", None), ("10 ** 400", None), ("2 ** 'a'", None),
])
def test_a_sum_may_hold_a_power(how, value):
    """A yearly growth rate needs one, and the remark said the sum could not be worked out."""
    got = deck._safe_sum(how)
    assert got is None if value is None else got == pytest.approx(value, abs=1e-4)


def test_the_text_of_a_workbook_is_what_python_writes_for_its_cells(tmp_path):
    """The workbook is read as XML, which takes a third of the time; what the figures are looked up in stays the same."""
    import datetime
    path = tmp_path / "mixed.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["Rent", 12, 7.6200000000000001, -3.25, True, datetime.date(2026, 3, 31), None, "8,9 m"])
    wb.active.append([])
    wb.active.append([None, 1e-7, 100000000000, "12%"])
    wb.create_sheet().append(["ألف", 5.0])
    wb.save(path)
    assert deck._read_one(path) == ("Rent 12 7.62 -3.25 True 2026-03-31 00:00:00  8,9 m\n\n 1e-07 100000000000 12%\nألف 5", "")


@pytest.mark.parametrize("text, has, lacks", [
    ("Sales 1 234 567 in all", [1234567], []), ("70.621\n8,94", [70.621, 70621, 8.94], []), ("Rent 5 lakh", [500000], []), ("Shop 12 40.5\nShop 13 41.5", [12, 13, 40.5, 41.5], [1240.5]),
    ("(1,250)\nx 7", [1250, 7], []), ("EUR 4.5bn", [4.5e9], []),
])
def test_plain_rows_and_odd_ones_give_the_same_numbers_as_before(text, has, lacks):
    got = set(deck._blob_nums(text))
    assert all(any(abs(g - x) < 1e-6 * max(1, x) for g in got) for x in has) and not got & set(lacks)


def test_a_hundred_thousand_plain_rows_are_looked_through_in_seconds():
    import time
    rows = "\n".join(f"Shop {i} {i * 7 % 900000 + 1000} {i % 971 + 1000}.5" for i in range(100_000))
    at = time.process_time()
    assert 1970.5 in deck._blob_nums(rows)
    assert time.process_time() - at < 5
