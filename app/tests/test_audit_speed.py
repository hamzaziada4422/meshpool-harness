"""The checks of the logic at size: what a formula costs doesn't grow with the workbook it stands in (30 Dec 2026: 53,022 formulas took 19
seconds, and with 100 sheets each formula took five times as long as with 8). The bounds are ratios of processor time, so a slow or busy computer changes nothing."""
import random
import re
import time
import zipfile
from datetime import date, timedelta

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import graph, logic
from engines.sheets.graph import Book

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _cost(p, *size) -> tuple:
    """(processor seconds for each formula, what was found)"""
    wb = A.big(*size)
    wb.save(p)
    vals = A.recalculated(p)
    b = Book(wb, vals)
    n = len(b.formulas)
    best, found = None, []
    for _ in range(5 if n < 2000 else 2):                  # the smallest of a few: a busy computer only ever adds
        t = time.process_time()
        found = logic.findings(wb, vals, b)
        t = time.process_time() - t
        best = t if best is None else min(best, t)
    return best / n, found


@pytest.mark.parametrize("small, large", [((6, 24, 20), (6, 120, 20)), ((8, 12, 6), (100, 12, 6))], ids=["longer rows", "more sheets"])
def test_a_formula_costs_the_same_in_a_large_sheet(small, large, tmp_path):
    a, one = _cost(tmp_path / "small.xlsx", *small)
    c, two = _cost(tmp_path / "large.xlsx", *large)
    assert one == two == []
    assert c < 2 * a, f"{1e6 * a:.0f} microseconds a formula in the small workbook, {1e6 * c:.0f} in the large one"


def test_what_is_too_large_to_check_is_said(tmp_path, monkeypatch):
    from engines.sheets import shake
    monkeypatch.setattr(graph, "MAX_CELLS", 20)
    p = tmp_path / "m.xlsx"
    A.lender_case().save(p)
    found, note = shake.check(str(p))
    assert found == [] and "too many cells" in note


# ------------------------------------------------------------------------------------------------ other layouts, each slow in its own way before
def _sheets(**sheets) -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    return wb


def _running(n):
    """A total that grows from row to row: its ranges hold n * n / 2 cells."""
    return _sheets(Payments=[["Day", "Payments, USD", "Paid so far, USD"], *[[45000 + r, (r * 37) % 991 + 3.5, f"=SUM(B$2:B{r})"] for r in range(2, n + 2)]])


def _links(n):
    """A report that takes over a list line by line."""
    return _sheets(Data=[["Store", "Sales, USD", "Rent, USD"], *[[f"Store {r}", 900 + r % 77, 100 + r % 13] for r in range(n)]],
                   Report=[["Store", "Sales, USD", "Rent, USD", "After rent, USD"], *[[f"=Data!A{r}", f"=Data!B{r}", f"=Data!C{r}", f"=B{r}-C{r}"] for r in range(2, n + 2)]])


def _ledger(n):
    """Totals by region over whole columns of a long list."""
    return _sheets(Ledger=[["Date", "Region", "Amount, USD", "VAT, USD"], *[[45000 + r % 360, f"R{r % 40}", (r * 37) % 991 + 3.5, f"=C{r}*0.05"] for r in range(2, n + 2)]],
                   Summary=[["Region", "Amount, USD"], *[[f"R{k}", f"=SUMIF(Ledger!$B$2:$B${n + 1},A{k + 2},Ledger!$C$2:$C${n + 1})"] for k in range(40)]])


def _loan(n):
    """A chain: every month opens with what the month before closed with."""
    return _sheets(Inputs=[["Rate", 0.06], ["Repayment, USD", 10]], Loan=[["Month", "Opening debt, USD", "Interest, USD", "Repayment, USD", "Closing debt, USD"], *[
        [r - 1, 10 * n + 500 if r == 2 else f"=E{r - 1}", f"=B{r}*Inputs!$B$1/12", "=Inputs!$B$2", f"=B{r}-D{r}"] for r in range(2, n + 2)]])


def _wide(n):
    """Few rows and very many periods."""
    c = [get_column_letter(k) for k in range(2, n + 2)]
    return _sheets(Model=[["USD", *[f"M{k}" for k in range(1, n + 1)]], ["Revenue", *[1000 + k for k in range(n)]], ["Costs", *[f"={x}2*0.6" for x in c]], ["EBITDA", *[f"={x}2-{x}3" for x in c]],
                          ["Closing cash", "=B4", *[f"={a}5+{x}4" for a, x in zip(c, c[1:])]]])


def _blocks(n):
    """Many small tables under each other, each with its totals."""
    rows, r = [["Item", 2025, 2026, 2027]], 2
    for k in range(n // 6):
        rows += [[f"Cost {k}-{j}", *[100 + j * 7 + k % 13 + y for y in range(3)]] for j in range(4)] + [[f"Total cost {k}", *[f"=SUM({c}{r}:{c}{r + 3})" for c in "BCD"]], []]
        r += 6
    return _sheets(Costs=rows)


def _prices(n):
    """A price for every day and its average over the last 14: one long line of dates, and a range in every row."""
    return _sheets(Prices=[["Date", "Close, USD", "Average, 14 days, USD"], *[[date(2010, 1, 1) + timedelta(r), 50 + r * 7919 % 97 / 10, f"=AVERAGE(B{r - 13}:B{r})" if r > 14 else None] for r in range(2, n + 2)]])


@pytest.mark.parametrize("layout", [_running, _links, _ledger, _loan, _wide, _blocks, _prices], ids=lambda f: f.__name__[1:])
def test_a_formula_costs_the_same_in_a_longer_list(layout, tmp_path):
    """Eight times the rows. Before, a formula cost 13 times as much there in the wide rows, 8 in the links, 6 in the running total and 2.6 in the small
    tables; the ledger and the loan are guards. With prices by day one part of it cost 50 of the 74 seconds of 72,794 formulas (31 Dec 2026)."""
    cost = {}
    for n in (700, 5600):
        p = tmp_path / f"{n}.xlsx"
        layout(n).save(p)
        wb, vals, best = load_workbook(p), A.recalculated(p), None
        for _ in range(3 if n < 1000 else 1):
            t = time.process_time()
            b = Book(wb, vals)
            assert logic.findings(wb, vals, b) == []
            best = min(best or 1e9, time.process_time() - t)
        cost[n] = best / len(b.formulas)
    assert cost[5600] < 2.5 * cost[700], f"{1e6 * cost[700]:.0f} microseconds a formula in 700 rows, {1e6 * cost[5600]:.0f} in 5,600"


def test_a_cell_that_is_like_those_above_and_below_it_is_not_held_against_its_row(tmp_path, monkeypatch):
    """Half the time of the logic went into it in a table of prices with averages: 7 of 13 seconds at 4,700 formulas (31 Dec 2026)."""
    rows = [["Day", "Close", "Change", "Gain", "Loss"], *[[r, 50 + r % 7, f"=B{r}-B{r - 1}" if r > 2 else None, f"=MAX(C{r},0)", f"=MAX(-C{r},0)"] for r in range(2, 302)]]
    p = tmp_path / "m.xlsx"
    _sheets(Prices=rows).save(p)
    asked, real = [], logic.Logic._lines_alike
    monkeypatch.setattr(logic.Logic, "_lines_alike", lambda self, x, *a: asked.append(x.where) or real(self, x, *a))
    assert logic.findings(load_workbook(p), A.recalculated(p)) == []
    asked = [w for w in asked if w.partition("!")[2][0] in "CDE"]
    assert len(asked) < 100, len(asked)


def test_a_fault_in_a_long_list_is_found_at_its_cell(tmp_path):
    wb = _links(3000)
    wb["Report"]["B1500"] = "=Data!C1500"
    p = tmp_path / "m.xlsx"
    wb.save(p)
    vals = A.recalculated(p)
    assert [(f["rule"], f["where"]) for f in logic.findings(wb, vals)] == [("odd_one", "Report!B1500")]


def test_a_circle_is_found_however_much_the_other_formulas_read(tmp_path):
    """The ranges of 3,200 running totals hold 5 million cells. Above 4 million, circles and old values were passed over without a word."""
    wb = _running(3200)
    ws = wb["Payments"]
    ws["F1"], ws["F2"], ws["F3"] = "Fee, USD", "=F3*0.1+5", "=F2+100"
    p = tmp_path / "m.xlsx"
    wb.save(p)
    found = logic.findings(wb, A.recalculated(p))
    assert [f["rule"] for f in found] == ["circular"] and found[0]["where"] in ("Payments!F2", "Payments!F3"), found


@pytest.mark.parametrize("area", [None, "A1:B2"], ids=["as saved", "a file that names a smaller area"])
def test_an_old_value_is_found_on_the_last_row(area, tmp_path):
    raw, p = tmp_path / "raw.xlsx", tmp_path / "old.xlsx"
    _ledger(300).save(raw)
    A.stored(raw, p, {("Ledger", "D290"): 1.25})
    if area:
        with zipfile.ZipFile(p) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        with zipfile.ZipFile(p, "w") as z:
            for n, data in parts.items():
                z.writestr(n, re.sub(rb'<dimension ref="[^"]*"', f'<dimension ref="{area}"'.encode(), data) if "worksheets/" in n else data)
        assert b'ref="A1:B2"' in zipfile.ZipFile(p).read("xl/worksheets/sheet1.xml")
    wb, vals = load_workbook(p), A.recalculated(raw)
    b = Book(wb, vals)
    b.file = str(p)
    assert [(f["rule"], f["where"]) for f in logic.findings(wb, vals, b)] == [("stale", "Ledger!D290")]


# ------------------------------------------------------------------------------------------------ the shortcuts give what looking at every cell gives
@pytest.mark.parametrize("seed", range(6))
def test_the_lookups_of_a_book_give_what_a_plain_search_gives(seed):
    rnd = random.Random(seed)
    wb = _sheets(One=[], Two=[])
    for ws in wb.worksheets:
        for _ in range(260):
            r, c = rnd.randint(1, 40), rnd.randint(1, 9)
            a, b_ = sorted((rnd.randint(1, 40), rnd.randint(1, 40)))
            d, e = sorted((rnd.randint(1, 9), rnd.choice((rnd.randint(1, 9), 9, 300))))
            on = rnd.choice(("", "One!", "Two!"))
            area = rnd.choice((f"{on}{get_column_letter(d)}{a}:{get_column_letter(e)}{b_}", f"{on}{get_column_letter(d)}{a}:{get_column_letter(d)}{b_}", f"{on}{get_column_letter(d)}:{get_column_letter(d)}"))
            ws.cell(r, c).value = rnd.choice((rnd.randint(1, 99), "Sales, USD", 2025, f"=SUM({area})", f"={on}{get_column_letter(d)}{a}*2+{get_column_letter(d)}{b_}", f"={get_column_letter(d)}{a}"))
        if rnd.random() < .7:
            ws.merge_cells("C5:E6")
    b = Book(wb)
    reads = {x.key: x for x in b.formulas}

    def held(n):
        _, sh, r1, c1, r2, c2 = n[:6]
        return [b.cells[k] for k in sorted(b.cells) if k[0] == sh and r1 <= k[1] <= r2 and c1 <= k[2] <= c2]

    for x in b.formulas:
        for n in x.refs:
            assert b.inside(n) == held(n), (x.where, x.f)
    by = {k: {x.key for x in b.formulas if any(k[0] == n[1] and n[2] <= k[1] <= n[4] and n[3] <= k[2] <= n[5] for n in x.refs)} for k in b.cells}
    order = {k: i for i, k in enumerate(reads)}
    for k in b.cells:
        assert {y.key for y in b.readers(k)} == by[k] and b.is_read(k) == bool(by[k])
        assert [y.key for y in b.users(k)] == sorted(by[k], key=order.get)
    for k in rnd.sample(sorted(b.cells), 12):
        seen, todo = {k}, [k]
        while todo:
            todo += (new := by[todo.pop()] - seen)
            seen |= new
        assert {y.key for y in b.after([k])} == seen - {k}
    left = dict(reads)
    while True:
        done = [k for k in left if not any(k in by[j] for j in left)]
        if not done:
            break
        for k in done:
            del left[k]
    assert set(b.unsettled()) == set(left)


def test_no_part_of_the_logic_replaces_a_method_of_another_part():
    """Logic is put together from four classes. A second method of the same name silently turns off the rules that use the first."""
    seen: dict = {}
    for part in logic.Logic.__mro__[:-1]:
        for name in vars(part):
            if not name.startswith("__"):
                assert name not in seen, f"{name} is in {seen[name]} and in {part.__name__}"
                seen[name] = part.__name__


# ------------------------------------------------------------------------------------------------ one check reads a workbook's formulas once
def _tables(b) -> dict:
    return {x.key: (x.tree, x.refs) for x in b.formulas}


def _named(rate="Inputs!$B$2", heads=("Sales", "Costs")) -> Workbook:
    from openpyxl.workbook.defined_name import DefinedName
    from openpyxl.worksheet.table import Table
    wb = _sheets(Inputs=[["Input", "Value"], ["Growth", .02], ["Tax rate", .25]],
                 Plan=[["Year", *heads], [2026, 100, 40], [2027, "=B2*(1+Rate)", "=C2*1.03"], [2028, "=B3*(1+Rate)", "=SUM(Lines[Sales])"]])
    wb.defined_names["Rate"] = DefinedName("Rate", attr_text=rate)
    wb["Plan"].add_table(Table(displayName="Lines", ref="A1:C3"))
    wb["Plan"].tables["Lines"]._initialise_columns()
    for c, x in zip(wb["Plan"].tables["Lines"].tableColumns, wb["Plan"][1]):
        c.name = x.value
    return wb


def test_a_formula_is_taken_apart_once_for_all_the_readers_of_one_check(monkeypatch):
    read, real = [], Book.read
    monkeypatch.setattr(Book, "read", lambda self, x: read.append(x.key) or real(self, x))
    alone = _tables(Book(_named()))
    n = len(read)
    with graph.once():
        same = [_tables(Book(_named())) for _ in range(3)]
        assert len(read) == 2 * n                          # the three of them cost what one does
    assert same == [alone] * 3
    Book(_named())
    assert len(read) == 3 * n                              # nothing is kept when the check is over


@pytest.mark.parametrize("other", [{"rate": "Inputs!$B$3"}, {"heads": ("Costs", "Sales")}])
def test_a_name_or_a_table_that_means_something_else_is_read_afresh(other):
    alone = _tables(Book(_named(**other)))
    with graph.once():
        assert _tables(Book(_named())) != alone
        assert _tables(Book(_named(**other))) == alone


def test_a_changed_formula_and_a_changed_figure_are_read_afresh():
    wb, one = _named(), _named()
    wb["Plan"]["C3"] = "=C2*1.04"
    with graph.once():
        Book(one)
        assert Book(wb).cells["Plan", 3, 3].tree == Book(wb).read(Book(wb).cells["Plan", 3, 3])[0] != Book(one).cells["Plan", 3, 3].tree
        before = graph.assumed(one)
        wb = _named()
        wb["Inputs"]["B9"], wb["Plan"]["D3"] = 7, "=B3*Inputs!B9"
        assert graph.assumed(_named()) == before != graph.assumed(wb) and ("Inputs", 9, 2) in graph.assumed(wb)
