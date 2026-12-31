"""Tables as text: a quote never closed, tabs, old Arabic files, dates and figures with two readings (package B2)."""
import os
import re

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


@pytest.mark.parametrize("dates, said", [
    (("03/04/2026", "25/06/2026", "06/25/2026"), True), (("03/04/2026", "05/06/2026", "11/12/2026"), False), (("03/04/2026", "25/06/2026"), False), (("04/25/2026", "05/06/2026"), False),
    (("2026-03-04", "2026-04-05"), False)])
def test_a_date_that_could_be_day_or_month_first_is_said(tmp_path, dates, said):
    """Only when the column itself is written both ways."""
    text = _read(lambda p: BF.text_dates(p, dates), tmp_path, "d.csv")
    assert bool(_notes(text)) is said, text


@pytest.mark.parametrize("rows", [
    *([["Invoice", head, "Paid"], ["A1", "03/04/2026", "yes"], ["A2", "05/06/2026", "no"], ["A3", "07/08/2026", "no"]] for head in (
        "Date (DD/MM/YYYY)", "Date (MM/DD/YYYY)", "dd-mm-yyyy", "Date (day/month/year)", "D/M/Y", "JJ/MM/AAAA", "TT.MM.JJJJ", "يوم/شهر/سنة", "Date")),
    [["All dates are day/month/year", "", ""], ["Invoice", "Date", "Paid"], ["A1", "03/04/2026", "yes"], ["A2", "05/06/2026", "no"]],
    [["Invoice", "Date", "Date ISO"], ["A1", "03/04/2026", "2026-04-03"], ["A2", "05/06/2026", "2026-06-05"]],
    [["Invoice", "Date", "Month"], ["A1", "03/04/2026", "April"], ["A2", "05/06/2026", "June"]],
    [["Month start", "Paid"], *([f"01/{m:02d}/2026", "yes"] for m in range(1, 8))],
    [["Invoice", "Date"], ["A1", "03/04/2026"], ["All dates are day first", ""]]])
def test_dates_up_to_the_12th_are_not_called_open(tmp_path, rows):
    """The note said "nothing in the file settles it" under a heading that did. What can settle it has no end, so nothing is said."""
    csv = _read(lambda p: p.write_text("\n".join(",".join(row) for row in rows) + "\n", encoding="utf-8"), tmp_path, "d.csv")
    book = _read(lambda p: BF._save(p, {"S": rows}), tmp_path)
    assert "03/04/2026" in csv + book or "01/04/2026" in csv + book
    assert not _notes(csv) and not _notes(book), csv + book


@pytest.mark.parametrize("body, line", [
    ('Branch,Name,Sales\nCairo,"Nile Foods,100\nGiza,"Delta, Ltd",200\nTanta,Oasis,300\n', 2),
    ('Branch,Name,Sales\nCairo,Nile,100\nGiza,"Delta,200\nTanta,Oasis,300\nAswan,Luxor,400\n', 3),
    ('Branch;Name;Sales\r\nCairo;Nile;100\r\nGiza;"Delta;200\r\nTanta;"Oasis";300\r\n', 3)])
def test_a_quote_never_closed_loses_no_row(tmp_path, body, line):
    text = _read(lambda p: p.write_bytes(body.encode()), tmp_path, "q.csv")
    assert f"line {line} has a quote mark that is never closed" in text
    for word in re.findall(r"Cairo|Giza|Tanta|Aswan", body):
        assert re.search(rf"(?m)^\| {word} \| [^|]+ \| \d+ \|$", text), text


@pytest.mark.parametrize("body", [
    'Name,Address,N\nAli,"12 Nile St,\nCairo, Egypt\nFloor 3",5\nMona,Giza,6\nOmar,Tanta,7\n', 'Item,Size,N\nPipe,5",10\nTube,6,20\nRod,7,30\n',
    'Name,Said,N\nAli,"He said ""yes""",5\nMona,Giza,6\n'])
def test_good_quotes_raise_nothing(tmp_path, body):
    assert not _notes(_read(lambda p: p.write_text(body), tmp_path, "g.csv"))


def test_a_row_with_too_many_cells_is_named(tmp_path):
    text = _read(lambda p: p.write_text("a,b,c\n1,2,3\n1,1,200,5\n4,5,6\n7,8,9\n3,3,3\n3,3,3\n"), tmp_path, "w.csv")
    assert any("row 3 has more cells" in x for x in _notes(text))


@pytest.mark.parametrize("name, data, cells", [
    ("t.tsv", "Branch\tSales\nCairo\t980\n".encode(), "| Cairo | 980 |"), ("s.tsv", b"Branch;Sales\nCairo;980\n", "| Cairo | 980 |"),
    ("a.csv", "الفرع,المبيعات\nالقاهرة,1200\nالجيزة,980\n".encode("cp1256"), "| القاهرة | 1200 |")])
def test_tabs_semicolons_and_arabic_windows_files(tmp_path, name, data, cells):
    text = _read(lambda p: p.write_bytes(data), tmp_path, name)
    assert cells in text and not _notes(text)


@pytest.mark.parametrize("body, open_", [
    ("Branch;Sales\nCairo;1,200\nGiza;1,350\n", False), ("Branch;Sales\nCairo;1,200\nGiza;1.350,50\nTanta;1,350.50\n", True), ('Branch,Sales\nCairo,"1,200"\nGiza,"1,350.50"\n', False),
    ("Branch;Sales\nCairo;1,200\nGiza;1,350,000\n", False)])
def test_a_figure_with_two_readings_is_said(tmp_path, body, open_):
    assert ("can be read as" in _read(lambda p: p.write_text(body), tmp_path, "n.csv")) is open_


def test_a_big_table_cut_in_a_quote_is_not_called_broken_and_what_settles_a_figure_may_stand_far_down(tmp_path):
    p = tmp_path / "big.csv"
    p.write_text("Name,Sales\n" + '"Nile Foods, Cairo branch","1,200"\n' * 160_000)
    assert "quote mark" not in docread.extract(p)
    p.write_text("Name;Sales\n" + "Nile;1,200\n" * 5000 + "Delta;1.350,50\nOasis;1,350.50\n")
    assert "can be read as" in docread.extract(p)
    p.write_text("Name;Sales\n" + "Nile;1,200\n" * 5000 + "Delta;1,350,000\n")
    assert "can be read as" not in docread.extract(p)


# ------------------------------------------------------------------------------------------------ review round 1
_LETTER = ["Dear Mona, thank you", "The offer, as said, stands.", "", "Best regards, Omar"]


@pytest.mark.parametrize("n, line", [(700, "line {i}"), (5000, "Dear Mona, line {i}"), (700, "a, b, line {i}"), (3, "x, y")])
def test_a_quote_that_closes_is_one_cell_however_long_it_is(tmp_path, n, line):
    letter = "\n".join([*_LETTER, *(line.format(i=i) for i in range(n)), *_LETTER])
    text = _read(lambda p: p.write_text(f'id,note,state\n1,"{letter}",open\n2,short,closed\n3,"{letter}",open\n'), tmp_path, "t.csv")
    assert "4 rows x 3 columns" in text and not _notes(text) and "| 2 | short | closed |" in text


def test_a_quote_never_closed_above_a_long_table_loses_no_row(tmp_path):
    """The next quote stands 2,000 rows further down, so all the rows between would be one cell."""
    rows = [f"Shop {i},Nile {i},{i}" for i in range(2000)]
    text = _read(lambda p: p.write_text("\n".join(['Branch,Name,Sales', 'Cairo,"Nile Foods,100', *rows, 'Giza,"Delta, Ltd",200', "Tanta,Oasis,300"])), tmp_path, "t.csv")
    assert "2004 rows x 3 columns" in text and "line 2 has a quote mark that is never closed" in text


def test_many_broken_quotes_in_a_long_table_take_no_time(tmp_path):
    import time
    p = tmp_path / "t.csv"
    p.write_text("Branch,Name,Sales\n" + 'Cairo,"Nile Foods,100\nGiza,Delta,200\n' * 40_000)
    t = time.monotonic()
    text = docread.extract(p)
    assert "80001 rows" in text and time.monotonic() - t < 20


@pytest.mark.parametrize("n", [3, 40, 700])
@pytest.mark.parametrize("inner", ["{0},{1},{2}", "Street {0},Cairo,Egypt", "{0},{1}", "{0},{1},{2},{0}"])
@pytest.mark.parametrize("row", ['1,{},open', '{},1,open', '1,open,{}'])
def test_a_table_pasted_into_a_closed_cell_is_one_cell(tmp_path, n, inner, row):
    cell = '"' + "\n".join(inner.format(i, i * 2, i * 3) for i in range(n)) + '"'
    (tmp_path / "t.csv").write_text("id,note,state\n" + row.format(cell) + "\n2,short,closed\n3,other,closed\n")
    text = docread.extract(tmp_path / "t.csv")
    assert "4 rows x 3 columns" in text and "never closed" not in text, text[:300]


@pytest.mark.parametrize("n", [3, 700])
def test_a_quote_that_may_have_met_an_inch_mark_is_said_to_have_two_readings(tmp_path, n):
    """The quote closes where a cell can end and the row has its columns, so nothing proves that it is broken: one cell, and it is said."""
    (tmp_path / "t.csv").write_text('id,note,state\n1,"never closed,open\n' + "".join(f"{i},pipe,open\n" for i in range(2, n)) + f'{n},pipe 5",open\n')
    text = docread.extract(tmp_path / "t.csv")
    assert f"lines 2 to {n + 1} can be read two ways" in text and "never closed." not in text and f"{n},pipe 5" in text, text[:300]
