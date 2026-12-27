"""A long file is read to its last row (engines/forge/whole.py): the slide maker used to see the first 299 rows of 1,000 and total those."""
import csv
import datetime as dt
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engines.forge import engine as E  # noqa: E402
from engines.forge import whole as H  # noqa: E402

CITIES = ("Cairo", "Giza", "Tanta")


def orders(n):
    day = dt.date(2026, 1, 1)
    return [["Order", "Date", "City", "Amount EUR", "Rating"]] + [[f"O-{i:04}", (day + dt.timedelta(days=i % 330)).isoformat(), CITIES[i % 3], 100 + i, 3 + i % 3] for i in range(n)]


def put(path, rows, sep=","):
    if path.suffix == ".xlsx":
        import openpyxl
        wb = openpyxl.Workbook()
        for r in rows:
            wb.active.append(r)
        wb.save(path)
    else:
        with path.open("w", newline="", encoding="utf-8") as f:
            csv.writer(f, delimiter=sep).writerows(rows)
    return path


@pytest.mark.parametrize("name", ["orders.csv", "orders.tsv", "orders.xlsx"])
@pytest.mark.parametrize("n", [61, 300, 1000, 5000])
def test_every_total_is_of_every_row(tmp_path, name, n):
    rows = orders(n)
    said = E._brief("Make a deck", str(tmp_path), [str(put(tmp_path / name, rows, "\t" if name.endswith("tsv") else ","))])
    total = sum(r[3] for r in rows[1:])
    assert f"total {total:,}" in said and f"{n:,} rows" in said
    for c in CITIES:
        mine = [r[3] for r in rows[1:] if r[2] == c]
        assert re.search(rf"\| {c} \| {len(mine):,} \| {sum(mine):,} \|", said), c
    assert f"| 1 | O-{n - 1:04} |" in said                  # the largest order, wherever it stands in the file
    assert len(said) < 22_000
    assert ("never add these up" in said) != (f"All {n:,} rows" in said)
    if f"All {n:,} rows" in said:
        assert said.count("| O-") >= n


def test_a_score_or_a_price_is_averaged_and_never_added_up(tmp_path):
    said = H.in_brief(put(tmp_path / "o.csv", orders(300)))
    assert "- Rating: average 4," in said and "Average Rating" in said


@pytest.mark.parametrize("n", [3, 60])
def test_a_short_table_goes_in_as_it_is(tmp_path, n):
    p = put(tmp_path / "o.csv", orders(n))
    assert H.in_brief(p) == ""
    assert E._brief("x", str(tmp_path), [str(p)]).count("O-") == n


def test_the_months_of_a_file_are_added_up_in_order(tmp_path):
    said = H.in_brief(put(tmp_path / "o.csv", orders(330)))
    months = re.findall(r"(?m)^\| (\w{3} 2026) \| ", said)
    assert months == [f"{m} 2026" for m in "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov".split()]


@pytest.mark.parametrize("raw, value", [("1,200", 1200), ("$1.2m", 1.2e6), ("(500)", -500), ("12%", 12), ("1.234,50", 1234.5), ("EUR 40k", 4e4), ("SAR 1,200", 1200), ("−7", -7), ("-7", -7), (" 3 ", 3),
                                        ("007123", None), ("2026-01-01", None), ("DP-01", None), ("", None), (None, None), (True, None), ("n/a", None), ("12 of 30", None)])
def test_a_number_is_read_however_it_is_written(raw, value):
    assert H.number(raw) == value


def test_a_day_that_could_be_two_days_is_left_alone():
    assert H._slashed(["31/12/2026", "01/02/2026"]) == [dt.date(2026, 12, 31), dt.date(2026, 2, 1)]
    assert H._slashed(["12/31/2026", "01/02/2026"]) == [dt.date(2026, 12, 31), dt.date(2026, 1, 2)]
    assert H._slashed(["01/02/2026", "03/04/2026"]) is None
    assert H.day("Marketing 2027") is None and H.day("Mar 2027") == dt.date(2027, 3, 1)


def test_european_numbers_a_last_line_of_totals_and_a_title_above_the_table(tmp_path):
    rows = [["Umsatz 2026"], [], ["Filiale", "Stadt", "Umsatz EUR"]] + [[f"F{i}", CITIES[i % 3], f"1.{i:03},50"] for i in range(100)] + [["Total", "", "104.950,00"]]
    said = H.in_brief(put(tmp_path / "u.csv", rows, ";"))
    assert "100 rows" in said and "total 104,995" in said or "total 105,000" in said, said[:400]


def test_a_hidden_sheet_stays_out(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    for r in orders(100):
        wb.active.append(r)
    ws = wb.create_sheet("Secret")
    for r in orders(80):
        ws.append(["S" + str(r[0]), *r[1:]])
    ws.sheet_state = "hidden"
    wb.save(tmp_path / "o.xlsx")
    said = H.in_brief(tmp_path / "o.xlsx")
    assert "100 rows" in said and "80 rows" not in said


def test_a_file_that_is_cut_says_so(tmp_path):
    (tmp_path / "memo.txt").write_text("\n".join(f"Paragraph {i} speaks of the plan and of nothing else." for i in range(2000)))
    said = E._brief("Make a deck", str(tmp_path), [str(tmp_path / "memo.txt")])
    assert "only its first part is here" in said and "State no total" in said


@pytest.mark.parametrize("junk", [b"", b"\x00\x01\x02" * 400, b"a,b\n" * 200, b"one\n" * 200, b'"open quote,1\n' * 90])
def test_a_broken_file_never_stops_the_deck(tmp_path, junk):
    (tmp_path / "x.csv").write_bytes(junk)
    assert isinstance(E._brief("Make a deck", str(tmp_path), [str(tmp_path / "x.csv")]), str)
    (tmp_path / "x.xlsx").write_bytes(junk)
    assert isinstance(E._brief("Make a deck", str(tmp_path), [str(tmp_path / "x.xlsx")]), str)
