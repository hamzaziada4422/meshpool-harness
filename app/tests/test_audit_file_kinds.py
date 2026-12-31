"""What an audit reads from the file itself: a hidden row in a sum, a link to another file, stored values that are old, an output that is typed,
empty or fed by nothing, an input nothing uses, text in the place of a number, a circle that iteration hides (30 Dec 2026).

The rules read `Book.file`, the workbook as it was saved; here the test sets it, in the app shake.check does."""
from pathlib import Path

import pytest
from openpyxl import load_workbook

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import logic, qa
from engines.sheets.graph import Book

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _read(p) -> list:
    wb = load_workbook(p)
    vals, why = qa.values_or_why(str(p))
    assert vals is not None, why
    b = Book(wb, vals)
    b.file = str(p)
    return logic.findings(wb, vals, b)


def _found(tmp_path, wb, name="Model.xlsx") -> list:
    p = Path(tmp_path) / name
    wb.save(p)
    return _read(p)


def _said(found, sheet, *cells, level=("fault", "question"), words=()):
    """One finding on one of these cells, with its level, the words it must have, a reason and a kind of the brief."""
    here = A.at(found, sheet, *cells)
    assert here, f"nothing is said of {sheet}!{', '.join(cells)}: {A.told(found)}"
    good = [f for f in here if f.get("level") in level and all(w in f["message"] for w in words)]
    assert good, (level, words, [(f["message"], f.get("level")) for f in here])
    f = good[0]
    assert f["said"] and f["why"] and f["kind"] in set(logic.KINDS.values()), f
    return f


# ---------------------------------------------------------------------------------------------------- hidden rows and columns in a sum
def _hidden_region():
    wb = A.lender_case()
    wb["Model"].row_dimensions[3].hidden = True
    return wb, ("Model", *[f"{c}{r}" for c in "BCDEFG" for r in (3, 5)]), "300"


def _hidden_month():
    """Costs by month, March hidden, the year adds it."""
    wb = A.book(Costs=[("USD 000", "Jan", "Feb", "Mar", "Apr", "Year"), *[(n, a, a + 2, 97 + a, a + 5, f"=SUM(B{r}:E{r})") for r, (n, a) in enumerate((("Staff", 210), ("Fuel", 34), ("Repairs", 18)), 2)],
                       ("Total", *[f"=SUM({c}2:{c}4)" for c in "BCDEF"])])
    wb["Costs"].column_dimensions["D"].hidden = True
    return wb, ("Costs", *[f"{c}{r}" for c in "DF" for r in range(2, 6)]), ""


def _hidden_line_ar():
    wb = A.book(المصاريف=[("ألف ريال", 2026, 2027, 2028), ("الرواتب", 400, 410, 420), ("مكافآت", 95, 95, 95), ("الإيجار", 80, 82, 84), ("الإجمالي", *[f"=SUM({c}2:{c}4)" for c in "BCD"]),
                          ("النمو", None, "=C5/B5-1", "=D5/C5-1"), ("في الشهر", *[f"={c}5/12" for c in "BCD"])])
    wb["المصاريف"].row_dimensions[3].hidden = True
    return wb, ("المصاريف", *[f"{c}{r}" for c in "BCD" for r in (3, 5)]), "95"


@pytest.mark.parametrize("make", [_hidden_region, _hidden_month, _hidden_line_ar])
def test_a_hidden_row_or_column_inside_a_sum_is_asked_about_with_its_amount(make, tmp_path):
    wb, (sheet, *cells), amount = make()
    _said(_found(tmp_path, wb), sheet, *cells, level=("question",), words=(amount,))


# ---------------------------------------------------------------------------------------------------- links to other files
@pytest.mark.parametrize("make, sheet, cell, formula, file", [
    (A.lender_case, "Inputs", "B6", "='[Old budget.xlsx]Debt'!$B$4", "Old budget.xlsx"),
    (A.small, "Model", "B2", "='[Sales 2025.xlsx]Total'!C9", "Sales 2025.xlsx"),
    (lambda: A.bakery().wb, "Hypothèses", "B3", "='[Marges définitives.xlsx]Feuil1'!B2", "Marges définitives.xlsx")])
def test_a_link_to_another_file_names_the_file_and_says_it_is_not_there(make, sheet, cell, formula, file, tmp_path):
    wb = A.plant(make(), (sheet, cell, formula))
    f = _said(_found(tmp_path, wb), sheet, cell, words=(file,))
    assert "Fix the formula's references" not in f["message"]


# ---------------------------------------------------------------------------------------------------- stored values that are old
@pytest.mark.parametrize("make, sheet, cell, old", [(A.small, "Summary", "B1", 31.7), (A.lender_case, "Model", "G15", 212.4), (lambda: A.clinic().wb, "الملخص", "B2", 99.5)])
def test_a_stored_value_that_is_not_the_recalculated_one_is_found(make, sheet, cell, old, tmp_path):
    make().save(tmp_path / "raw.xlsx")
    fresh = A.stored(tmp_path / "raw.xlsx", tmp_path / "fresh.xlsx")
    assert A.at(_read(fresh), sheet, cell) == []
    stale = A.stored(tmp_path / "raw.xlsx", tmp_path / "stale.xlsx", {(sheet, cell): old})
    assert load_workbook(stale, data_only=True)[sheet][cell].value == old
    _said(_read(stale), sheet, cell, words=(f"{old:g}",))


def test_a_file_that_was_never_calculated_has_no_old_values(tmp_path):
    assert A.told(_found(tmp_path, A.lender_case())) == []


# ---------------------------------------------------------------------------------------------------- outputs and inputs
@pytest.mark.parametrize("make, sheet, cell, value, repair", [
    (A.lender_case, "Summary", "B1", 214.3, "=Model!G10"), (A.small, "Summary", "B1", 25.1, "=Model!D7"), (lambda: A.bakery().wb, "Synthèse", "B1", 290, "='Modèle'!D7")])
def test_an_output_typed_in_place_of_its_formula_is_found_with_the_link(make, sheet, cell, value, repair, tmp_path):
    f = _said(_found(tmp_path, A.plant(make(), (sheet, cell, value))), sheet, cell)
    assert A.same_formula(A.repaired(f), repair), f


@pytest.mark.parametrize("make, sheet, cell", [(A.lender_case, "Summary", "B3"), (A.small, "Summary", "B1"), (lambda: A.clinic().wb, "الملخص", "B1")])
def test_an_output_that_is_empty_is_found(make, sheet, cell, tmp_path):
    _said(_found(tmp_path, A.plant(make(), (sheet, cell, None))), sheet, cell)


@pytest.mark.parametrize("make, sheet, cell, formula", [(A.lender_case, "Summary", "B1", "=Model!K40"), (A.small, "Summary", "B1", "=Model!D19"), (lambda: A.subscriptions().wb, "Results", "B1", "=Plan!G30")])
def test_an_output_that_nothing_feeds_is_found(make, sheet, cell, formula, tmp_path):
    _said(_found(tmp_path, A.plant(make(), (sheet, cell, formula))), sheet, cell)


def _unused_capex():
    return A.every(A.lender_case(), 14, "=-{c}5*0.05"), "Inputs", "B8"


def _unused_growth():
    p = A.subscriptions()
    for k in range(1, 4):
        p.m[p.cell("revenue", k)] = f"={p.cell('revenue', k - 1)}*1.15"
    return p.wb, "Drivers", "B2"


def _unused_rate_fr():
    p = A.bakery()
    for k in range(3):
        p.m[p.cell("tax", k)] = f"=-{p.cell('total', k)}*0.25"
    return p.wb, "Hypothèses", "B4"


@pytest.mark.parametrize("make", [_unused_capex, _unused_growth, _unused_rate_fr])
def test_an_input_that_nothing_uses_is_found(make, tmp_path):
    wb, sheet, cell = make()
    _said(_found(tmp_path, wb), sheet, cell)


@pytest.mark.parametrize("make, sheet, cell, text, value", [
    (A.lender_case, "Inputs", "B7", "50 ", 50), (A.small, "Inputs", "B3", "0,3", 0.3), (lambda: A.clinic().wb, "المدخلات", "B2", "0.08 ", 0.08), (lambda: A.bakery().wb, "Hypothèses", "B4", "25 %", 0.25)])
def test_text_that_looks_like_a_number_in_an_input_is_found_with_the_number(make, sheet, cell, text, value, tmp_path):
    f = _said(_found(tmp_path, A.plant(make(), (sheet, cell, text))), sheet, cell, level=("fault",))
    assert A.same_formula(A.repaired(f), value), f


# ---------------------------------------------------------------------------------------------------- a circle under iteration
@pytest.mark.parametrize("make, slips", [(A.lender_case, [("Model", f"{c}{r}", f.format(c=c)) for c in "BCDEFG" for r, f in ((8, "=-({c}11+{c}13)/2*Inputs!$B$5"), (12, "=-Inputs!$B$7-{c}10*0.1"))]), (A.small, [("Model", "B4", "=-B7*0.1")]),
                                         (lambda: A.bakery().wb, [("Modèle", "B4", "=-B7*0.2")])])
def test_a_circle_with_iteration_switched_on_is_asked_about(make, slips, tmp_path):
    """Nobody says in the file that the circle is meant. The lender's: interest on the average debt, and a tenth of the profit repays debt."""
    wb = A.plant(make(), *slips)
    wb.calculation.iterate = True
    found = [f for f in _found(tmp_path, wb) if f.get("kind") == "circular reference"]
    assert found and {f["level"] for f in found} == {"question"}, A.told(found)


# ---------------------------------------------------------------------------------------------------- right files
@pytest.mark.parametrize("name", A.SOUND)
def test_a_right_workbook_raises_nothing_read_from_the_file(name, tmp_path):
    assert A.told(_found(tmp_path, A.SOUND[name]())) == []


def test_a_hidden_row_that_no_sum_reads_and_a_text_code_are_right(tmp_path):
    wb = A.lender_case()
    wb["Model"].insert_rows(16, 2)
    wb["Model"]["A17"], wb["Model"]["B17"] = "Old forecast of 2024", 812
    wb["Model"].row_dimensions[17].hidden = True
    wb["Inputs"]["A9"], wb["Inputs"]["B9"], wb["Inputs"]["A10"], wb["Inputs"]["B10"] = "Cost centre", "0410", "Scenario", "2"
    assert A.told(_found(tmp_path, wb)) == []


# ---------------------------------------------------------------------------------------------------- the same kinds in files built otherwise
def _warehouse():
    """A month in each row, a cost in each column."""
    return A.book(Costs=[("Month", "Rent", "Staff", "Power", "Repairs", "All costs"), *[(m, 40, 100 + 2 * k, 7 + k, 3, f"=SUM(B{k}:E{k})") for k, m in enumerate(("Jan 2026", "Feb 2026", "Mar 2026", "Apr 2026", "May 2026"), 2)],
                         ("Total", *[f"=SUM({c}2:{c}6)" for c in "BCDEF"])], Board=[("Costs to May", "=Costs!F7"), ("Staff to May", "=Costs!C7")])


def _hotel():
    """Quarters across, and a sheet of results that adds up another sheet."""
    return A.book(Rooms=[("SAR 000", "Q1 2026", "Q2 2026", "Q3 2026", "Q4 2026"), ("City house", 410, 420, 430, 440), ("Airport", 205, 210, 215, 220), ("Beach club", 88, 95, 120, 90), ("Sales", *[f"={c}2+{c}3+{c}4" for c in "BCDE"]),
                         ("Wages", *[f"=-{c}5*0.35" for c in "BCDE"]), ("Result", *[f"={c}5+{c}6" for c in "BCDE"])], Report=[("Sales 2026", "=SUM(Rooms!B2:E4)"), ("Result 2026", "=SUM(Rooms!B7:E7)")])


def _fund():
    """Results with rates and multiples, some of them beside figures that are typed by right."""
    wb = A.book(Terms=[("Term", "Value"), ("Purchase price", 100), ("Growth of rents", 0.03), ("Exit yield", 0.06), ("Loan rate", 0.05), ("Loan", 60)],
                Flows=[("EUR m", 2026, 2027, 2028, 2029), ("Net rent", 6, *[f"={c}2*(1+Terms!$B$3)" for c in "BCD"]), ("Interest", *["=-Terms!$B$6*Terms!$B$5"] * 4), ("Sale", 0, 0, 0, "=E2/Terms!$B$4"), ("Loan repaid", 0, 0, 0, "=-Terms!B6"),
                       ("Free cash flow", "=B2+B3+B4+B5-Terms!B2+Terms!B6", *[f"=SUM({c}2:{c}5)" for c in "CDE"]), ("DSCR", *[f"=-{c}2/{c}3" for c in "BCDE"])],
                Returns=[("Result", "Value"), ("Free cash flow 2029", "=Flows!E6"), ("Net rent 2029", "=Flows!E2"), ("Total free cash flow", "=SUM(Flows!B6:E6)"), ("Lowest DSCR", "=MIN(Flows!B7:E7)"), ("Loan repaid 2029", "=Flows!E5")])
    for c in "3456":
        wb["Terms"][f"B{c}"].number_format = "0.0%" if c != "6" else "General"
    return wb


def _shops():
    """A plain list, and its total on a sheet of its own."""
    return A.book(Shops=[("Magasin", "Loyer k€", "Ventes k€"), ("Paris", 90, 800), ("Lille", 41, 390), ("Lyon", 71, 505), ("Nantes", 38, 377), ("Nice", 44, 412)],
                  Total=[("Poste", "k€"), ("Loyers", "=SUM(Shops!B2:B6)"), ("Marge", "=B4*5-B2"), ("Ventes par magasin", "=SUM(Shops!C2:C6)/5"), ("Loyer moyen", "=B2/5"), ("Écart", "=B4-B5"), ("Le double", "=B6*2")])


def _one_sheet():
    """Assumptions, a table and its results under each other on one sheet."""
    return A.book(Deal=[("Growth", 0.05), ("Discount rate", 0.1), ("Margin", 0.4), (), ("USD m", 2026, 2027, 2028, 2029), ("Revenue", 50, *[f"={c}6*(1+$B$1)" for c in "BCD"]), ("EBITDA", *[f"={c}6*$B$3" for c in "BCDE"]), ("Tax", *[f"=-{c}7*0.2" for c in "BCDE"]),
                        ("Free cash flow", *[f"={c}7+{c}8" for c in "BCDE"]), (), ("Results",), ("NPV of the cash flow", "=NPV($B$2,B9:E9)"), ("EBITDA 2029", "=E7"), ("Total free cash flow", "=SUM(B9:E9)"), ("Revenue 2029", "=E6")])


def _hide(wb, sheet, *lines, height=False):
    ws = wb[sheet]
    for k in lines:
        d = ws.row_dimensions[k] if isinstance(k, int) else ws.column_dimensions[k]
        if height:
            d.height = 0.5
        else:
            d.hidden = True
    return wb


def _iterate(wb):
    wb.calculation.iterate = True
    return wb


def _numbered_link(wb, sheet, cell, formula, target):
    """A link as Excel writes it: =[1]Costs!$D$9, with the name of the file in a part of its own."""
    from openpyxl.packaging.relationship import Relationship
    from openpyxl.workbook.external_link.external import ExternalBook, ExternalLink, ExternalSheetNames
    link = ExternalLink(externalBook=ExternalBook(sheetNames=ExternalSheetNames(sheetName=["Costs"])))
    link.file_link = Relationship(type="externalLinkPath", Target=target, TargetMode="External", Id="rId1")
    link.externalBook.id = "rId1"
    wb._external_links.append(link)
    return A.plant(wb, (sheet, cell, formula))


def _named_link():
    from openpyxl.workbook.defined_name import DefinedName
    wb = _hotel()
    wb.defined_names["GroupWages"] = DefinedName("GroupWages", attr_text="'S:\\Finance\\[Group wages 2026.xlsx]Rates'!$C$4")
    return A.plant(wb, ("Rooms", "B6", "=-B5*GroupWages"))


def _typed_rate(cell, formula, start=A.bakery):
    p = start()
    p.m[p.cell(*cell)] = formula
    return p


OTHERS = {
    "hidden: a cost in a column of its own": (lambda: _hide(_warehouse(), "Costs", "D"), "Costs", [f"F{k}" for k in range(2, 8)], "question", ("Power", "column D"), None),
    "hidden: a row too low to be seen": (lambda: _hide(_warehouse(), "Costs", 4, height=True), "Costs", [f"{c}7" for c in "BCDEF"], "question", ("row 4", "40"), None),
    "hidden: three cells added one by one": (lambda: _hide(_hotel(), "Rooms", 3), "Rooms", [f"{c}5" for c in "BCDE"], "question", ("Airport", "row 3"), None),
    "hidden: the sum stands on another sheet": (lambda: _hide(_hotel(), "Rooms", 4), "Rooms", ["B5"], "question", ("row 4", "88"), None),
    "hidden: only another sheet adds it": (lambda: _hide(_shops(), "Shops", 4), "Total", ["B2"], "question", ("row 4", "of 'Shops'", "Lyon", "71"), None),
    "link: as Excel numbers it": (lambda: _numbered_link(_warehouse(), "Costs", "B3", "=[1]Costs!$D$9", "Head%20office%20rents.xlsx"), "Costs", ["B3"], None, ("Head office rents.xlsx", "Board!B1"), None),
    "link: a path on another disk": (lambda: A.plant(_fund(), ("Terms", "B2", "='C:\\Deals\\[Offer v3.xlsx]Price'!$B$2")), "Terms", ["B2"], None, ("Offer v3.xlsx", "Returns!B4"), None),
    "link: inside a longer formula": (lambda: A.plant(_hotel(), ("Rooms", "D3", "=SUM('[Airport 2026.xlsx]Q3'!B2:B9)/1000")), "Rooms", ["D3"], None, ("Airport 2026.xlsx",), None),
    "link: behind a name": (_named_link, "Rooms", ["B6"], None, ("Group wages 2026.xlsx",), None),
    "output: typed with its year": (lambda: A.plant(_fund(), ("Returns", "B3", 6.4)), "Returns", ["B3"], None, ("6.4",), "=Flows!E2"),
    "output: typed, a sum": (lambda: A.plant(_fund(), ("Returns", "B4", 25)), "Returns", ["B4"], None, ("25",), "=SUM(Flows!B6:E6)"),
    "output: typed, Arabic, a year in each row": (lambda: A.plant(A.clinic().wb, ("الملخص", "B1", 19)), "الملخص", ["B1"], None, ("19",), ""),
    "output: typed under the table": (lambda: A.plant(_one_sheet(), ("Deal", "B13", 24.9)), "Deal", ["B13"], None, ("24.9",), "=E7"),
    "output: a sum typed under the table": (lambda: A.plant(_one_sheet(), ("Deal", "B14", 70)), "Deal", ["B14"], None, ("70",), "=SUM(B9:E9)"),
    "output: empty": (lambda: A.plant(_fund(), ("Returns", "B6", None)), "Returns", ["B6"], None, ("Flows!E5",), "=Flows!E5"),
    "output: takes the row below the last": (lambda: A.plant(_hotel(), ("Report", "B2", "=SUM(Rooms!B9:E9)")), "Report", ["B2"], None, ("Rooms!B9:E9",), None),
    "output: takes the column beside the last": (lambda: A.plant(_fund(), ("Returns", "B2", "=Flows!F6")), "Returns", ["B2"], None, ("Flows!F6",), "=Flows!E6"),
    "output: a sum over the years, by its words": (lambda: _with(_fund(), ("Returns", "A7", "Free cash flow, all years"), ("Returns", "B7", 25)), "Returns", ["B7"], None, ("25",), "=SUM(Flows!B6:E6)"),
    "output: the lowest year is typed": (lambda: _with(_fund(), ("Returns", "A7", "Lowest free cash flow"), ("Returns", "B7", 3)), "Returns", ["B7"], None, ("lowest",), "=MIN(Flows!B6:E6)"),
    "output: the only one, typed": (lambda: A.plant(A.small(), ("Summary", "B1", 33)), "Summary", ["B1"], None, ("33",), None),
    "input: a figure no word leads to": (lambda: _with(_fund(), ("Terms", "A9", "Survey"), ("Terms", "B9", 0.0575), ("Flows", "C9", "=C6*0.0575")), "Terms", ["B9"], "question", ("0.0575",), None),
    "input: the rate is typed in one formula": (lambda: _every_year(A.subscriptions(), "tax"), "Drivers", ["B4"], "fault", ("typed in it instead",), None),
    "input: a growth is typed as 4%": (lambda: _every_year(A.clinic(), "revenue"), "المدخلات", ["B2"], "fault", (), None),
    "text: a comma before the cents": (lambda: A.plant(_fund(), ("Terms", "B6", "60,00")), "Terms", ["B6"], "fault", ("60,00",), 60),
    "text: a German amount": (lambda: A.plant(_fund(), ("Terms", "B2", "1.100,5")), "Terms", ["B2"], "fault", ("1.100,5",), 1100.5),
    "text: handed on by an IF": (lambda: _with(_fund(), ("Terms", "B9", "=IF(B2>0,B6,0)"), ("Terms", "B6", "60 "), ("Flows", "B9", "=Terms!B9*2")), "Terms", ["B6"], "fault", ("60 ",), 60),
    "text: Arabic digits": (lambda: A.plant(A.clinic().wb, ("المدخلات", "B4", "٠٫٢")), "المدخلات", ["B4"], "fault", ("٠٫٢",), 0.2),
    "text: with its currency": (lambda: A.plant(_fund(), ("Terms", "B6", "€ 60")), "Terms", ["B6"], "fault", ("€ 60",), 60),
    "circle: two sheets": (lambda: _iterate(A.plant(_fund(), ("Terms", "B6", "=Returns!B3*8"), ("Flows", "B2", "=6+Terms!B6*0.001"))), "Terms", ["B6"], "question", ("Flows",), None),
    "circle: a total that adds itself": (lambda: _iterate(A.plant(_warehouse(), ("Costs", "C7", "=SUM(C2:C7)"))), "Costs", ["C7"], "question", ("refers back to itself",), "=SUM(C2:C6)"),
    "circle: iteration is off": (lambda: A.plant(_warehouse(), ("Costs", "C7", "=SUM(C2:C7)")), "Costs", ["C7"], "fault", ("refers back to itself",), "=SUM(C2:C6)"),
}


def _every_year(p, line):
    """A formula of the plan with the figure of its assumption typed in, in every year."""
    q = p._q(p.w["inputs"])
    for k in range(1 if line == "revenue" else 0, p.n):
        at = p.cell(line, k)
        p.m[at] = p.m[at].value.replace(f"(1+{q}$B$2)", f"{1 + p.growth:g}").replace(f"{q}$B$4", f"{p.tax:g}")
    return p.wb


@pytest.mark.parametrize("name", OTHERS)
def test_the_kinds_are_found_in_files_built_otherwise(name, tmp_path):
    make, sheet, cells, level, words, repair = OTHERS[name]
    f = _said(_found(tmp_path, make()), sheet, *cells, level=(level,) if level else ("fault", "question"), words=words)
    if repair:
        assert A.same_formula(A.repaired(f), repair), f


def test_a_hidden_row_is_asked_about_once(tmp_path):
    wb = _hide(_hotel(), "Rooms", 3)
    found = _found(tmp_path, wb)
    assert [f["where"] for f in found] == ["Rooms!B5"] and "4 more totals, Report!B1 among them" in found[0]["message"], A.told(found)


def test_a_whole_row_of_numbers_stored_as_text_is_one_finding(tmp_path):
    wb = A.plant(_one_sheet(), *[("Deal", f"{c}10", v) for c, v in zip("BCDE", ("0.5", "1.5", "2.5", "3.5"))], ("Deal", "A10", "Years to the middle of the period"), *[("Deal", f"{c}11", f"={c}9/(1+$B$2)^{c}10") for c in "BCDE"], ("Deal", "A11", "Value today"))
    found = [f for f in _found(tmp_path, wb) if f["rule"] == "text_number"]
    assert [f["where"] for f in found] == ["Deal!B10"] and "up to E10" in found[0]["message"]


def test_one_formula_with_the_figure_of_an_unused_input_gets_its_repair(tmp_path):
    p = _typed_rate(("tax", 1), "", A.bakery)
    q = p._q(p.w["inputs"])
    for k in range(p.n):
        p.m[p.cell("tax", k)] = f"=-{p.cell('total', k)}*0.25" if k == 0 else f"={p.cell('tax', 0)}*{p.cell('total', k)}/{p.cell('total', 0)}"
    f = _said(_found(tmp_path, p.wb), "Hypothèses", "B4", level=("fault",))
    assert f["fix"] == {"cell": f"Modèle!{p.cell('tax', 0)}", "formula": f"=-{p.cell('total', 0)}*{q}$B$4"}


# ---------------------------------------------------------------------------------------------------- right files with something like it
def _with(wb, *slips, comment=None, sheet=None, also=()):
    if sheet:
        wb.create_sheet(sheet)
    A.plant(wb, *slips, *also)
    if comment:
        from openpyxl.comments import Comment
        wb[comment[0]][comment[1]].comment = Comment(comment[2], "Finance")
    return wb


def _grouped(wb, sheet, first, last):
    wb[sheet].row_dimensions.group(first, last, outline_level=1, hidden=True)
    return wb


def _gone_by():
    """The months of last year are hidden, the year that adds them shows."""
    wb = A.book(Sales=[("GBP 000", *[f"{m} 2025" for m in ("Oct", "Nov", "Dec")], "Q4 2025", *[f"{m} 2026" for m in ("Jan", "Feb", "Mar")], "Q1 2026"),
                       *[(n, a, a + 1, a + 2, f"=SUM(B{r}:D{r})", a + 3, a + 4, a + 5, f"=SUM(F{r}:H{r})") for r, (n, a) in enumerate((("Tea", 20), ("Cakes", 33), ("Lunches", 51)), 2)], ("Total", *[f"=SUM({c}2:{c}4)" for c in "BCDEFGHI"])])
    return _hide(wb, "Sales", "B", "C", "D")


ALIKE = {
    "hidden: the sum skips what is hidden": lambda: _hide(_with(_warehouse(), *[("Costs", f"{c}7", f"=SUBTOTAL(109,{c}2:{c}6)") for c in "BCDEF"]), "Costs", 4),
    "hidden: a group that is folded": lambda: _grouped(_warehouse(), "Costs", 2, 4),
    "hidden: the months of a quarter that shows": _gone_by,
    "hidden: a note under the table": lambda: _hide(_with(_warehouse(), ("Costs", "A9", "Row 4 is hidden: figures of one tenant, included in the total")), "Costs", 4),
    "hidden: a comment on the total": lambda: _hide(_with(_warehouse(), comment=("Costs", "F7", "Includes the hidden month of March")), "Costs", 4),
    "hidden: a French note on another sheet": lambda: _hide(_with(_hotel(), ("Report", "A5", "Rooms : la ligne 3 est masquée et reste comprise dans le total")), "Rooms", 3),
    "hidden: nothing in it": lambda: _hide(_with(_warehouse(), *[("Costs", f"D{k}", 0) for k in range(2, 7)]), "Costs", "D"),
    "hidden: a whole sheet": lambda: _sheet_away(_hotel(), "Rooms"),
    "input: a common figure is in a formula by chance": lambda: _with(_fund(), ("Terms", "A9", "Survey (for information)"), ("Terms", "B9", 12), ("Flows", "C9", "=C6/12")),
    "input: a check has a limit of its own": lambda: _with(_fund(), ("Terms", "A9", "Growth of the area (for information)"), ("Terms", "B9", 0.0575), ("Flows", "A9", "Check"), ("Flows", "B9", "=IF(B6>0.0575,0,1)")),
    "text: codes that are looked up": lambda: _with(A.lender_case(), ("Inputs", "A10", "Branch"), ("Inputs", "B10", "104"), ("Inputs", "A11", "Rate of the branch"), ("Inputs", "B11", '=IF(B10="104",0.01,0.02)'), ("Inputs", "A12", "Cost ratio of the branch"),
                                                   ("Inputs", "B12", "=B11*2")),
    "text: a case picked by its number": lambda: _with(A.lender_case(), ("Inputs", "A10", "Case"), ("Inputs", "B10", "2"), ("Inputs", "A11", "Name of the case"), ("Inputs", "B11", '=CHOOSE(B10,"Low","Base","High")'), ("Inputs", "A12", "Title"), ("Inputs", "B12", '="Case "&B10')),
    "text: ranges, phones and versions": lambda: _with(A.lender_case(), ("Inputs", "D2", "4-8"), ("Inputs", "D3", "1.2"), ("Inputs", "D4", "+44 20 7946 0958"), ("Inputs", "D5", "2026"), ("Inputs", "D6", "12/2025")),
    "input: kept for information": lambda: _with(_every_year(A.subscriptions(), "tax"), ("Drivers", "A4", "Tax rate (for information)")),
    "output: typed figures that belong there": lambda: _with(_fund(), ("Returns", "A7", "Target free cash flow"), ("Returns", "B7", 30), ("Returns", "A8", "Net rent 2025 (actual)"), ("Returns", "B8", 5.8), ("Returns", "A9", "Units let"), ("Returns", "B9", 48)),
    "output: a heading between two blocks": lambda: _with(_blocks(), ("Returns", "A5", "Lending")),
    "output: a year that is not there yet": lambda: _with(_fund(), ("Returns", "A7", "Net rent 2035")),
    "output: the sheet to come is empty": lambda: _with(_fund(), ("Returns", "A7", "Tax due"), ("Returns", "B7", "=Taxes!C4"), sheet="Taxes"),
    "output: the heading of a grid": lambda: _with(_one_sheet(), ("Deal", "A17", "Value at another rate and margin"), ("Deal", "B18", "EBITDA 2029"), *[("Deal", f"{c}19", v) for c, v in zip("BCD", (.35, .4, .45))], *[("Deal", f"A{r}", v) for r, v in ((20, .09), (21, .1), (22, .11))],
                                                   *[("Deal", f"{c}{r}", f"=NPV($A{r},$B$6:$E$6)*{c}$19*0.8") for c in "BCD" for r in (20, 21, 22)]),
    "output: notes that are taken over": lambda: _with(_fund(), *[("Terms", f"D{r}", v) for r, v in ((2, "Agreed in March"), (4, "Last year's sales"), (6, "Term sheet"))], sheet="Terms used", also=[("Terms used", f"{a}{r}", f"=Terms!{c}{r}") for a, c in (("A", "A"), ("B", "B"), ("C", "D")) for r in range(2, 7)]),
    "all on one sheet": _one_sheet,
    "a list and its total": _shops,
    "circle: iteration is on and nothing goes round": lambda: _iterate(_fund()),
    "circle: a sweep on last year's debt": lambda: _iterate(_with(A.every(A.lender_case(), 12, "=-Inputs!$B$7-{c}10*0.1"), ("Inputs", "B7", 20))),
    "circle: a switch says so": lambda: _iterate(_with(A.lender_case(), ("Inputs", "A9", "Circularity switch (1 = on)"), ("Inputs", "B9", 1), ("Inputs", "B7", 20), *[("Model", f"{c}{r}", f.format(c=c)) for c in "BCDEFG" for r, f in (
        (8, "=-IF(Inputs!$B$9=1,({c}11+{c}13)/2,{c}11)*Inputs!$B$5"), (12, "=-Inputs!$B$7-{c}10*0.1"))])),
    "circle: a French note says so": lambda: _iterate(_with(A.bakery().wb, ("Modèle", "B4", "=-B7*0.2"), ("Hypothèses", "A7", "Calcul itératif activé : la prime dépend du résultat"))),
    "link: brackets that are no link": lambda: _with(_fund(), ("Terms", "C2", "[Offer.xlsx] of March"), ("Terms", "D2", '="see [Offer.xlsx]"&TEXT(B2,"0")')),
}


def _sheet_away(wb, sheet):
    wb[sheet].sheet_state = "hidden"
    return _hide(wb, sheet, 3)


def _blocks():
    from openpyxl.styles import Font
    wb = _fund()
    ws = wb["Returns"]
    ws.insert_rows(5)
    ws["A5"].font = Font(bold=True)
    return wb


@pytest.mark.parametrize("name", ALIKE)
def test_a_right_file_with_something_like_it_raises_nothing(name, tmp_path):
    assert A.told(_found(tmp_path, ALIKE[name]())) == []


# ---------------------------------------------------------------------------------------------------- stored values, and files beside this one
def _calculated(tmp_path, wb, changes=None):
    wb.save(tmp_path / "raw.xlsx")
    return A.stored(tmp_path / "raw.xlsx", tmp_path / "Book.xlsx", changes)


@pytest.mark.parametrize("make, sheet, cell, value, last", [(_fund, "Terms", "B3", 0.05, "Returns"), (_hotel, "Rooms", "B2", 520, "Report"), (lambda: A.bakery().wb, "Hypothèses", "B2", 0.09, "Synthèse")])
def test_an_input_changed_after_the_last_calculation_is_one_finding(make, sheet, cell, value, last, tmp_path):
    """A script writes the input and saves: every figure behind it is old. That is told once, with a result."""
    p = _calculated(tmp_path, make())
    old = load_workbook(p, data_only=True)
    A.plant(make(), (sheet, cell, value)).save(tmp_path / "new.xlsx")
    q = A.stored(tmp_path / "new.xlsx", tmp_path / "Late.xlsx", {(ws.title, c.coordinate): c.value for ws in old.worksheets for row in ws.iter_rows() for c in row if isinstance(c.value, (int, float))})
    found = [f for f in _read(q) if f["rule"] == "stale"]
    assert len(found) == 1 and last in found[0]["message"], A.told(found)


@pytest.mark.parametrize("make, changes", [(lambda: A.plant(_fund(), ("Returns", "A7", "Days since the offer"), ("Returns", "B7", "=TODAY()-46000")), {("Returns", "B7"): 12}),
                                           (lambda: A.plant(_fund(), ("Returns", "A7", "A draw"), ("Returns", "B7", "=RAND()"), ("Returns", "A8", "Rent and draw"), ("Returns", "B8", "=B3+B7")), {("Returns", "B7"): .1, ("Returns", "B8"): 6.7}),
                                           (_hotel, {("Report", "B2"): 1912.95 * (1 + 1e-9)})])
def test_a_stored_value_that_may_differ_raises_nothing(make, changes, tmp_path):
    assert A.told(_read(_calculated(tmp_path, make(), changes))) == []


def test_a_link_to_a_file_beside_this_one_is_a_question_and_a_named_source_is_none(tmp_path):
    A.book(Price=[("Price", 100)]).save(tmp_path / "Offer v3.xlsx")
    wb = A.plant(_fund(), ("Terms", "B2", "='[Offer v3.xlsx]Price'!$B$1"))
    f = _said(_found(tmp_path, wb), "Terms", "B2", level=("question",), words=("Offer v3.xlsx", "beside this one"))
    assert "not beside" not in f["message"]
    wb["Terms"]["A9"] = "The price comes from the seller's file, Offer v3"
    assert [f for f in _found(tmp_path, wb) if f["rule"] == "other_file"] == []


@pytest.mark.parametrize("label", ["Actual net rent", "Contracted rent", "Net rent"])
def test_the_name_of_a_line_of_formulas_is_no_note_on_one_typed_figure(label, tmp_path):
    """'Actual contribution' over a column of formulas made a month typed over a question (30 Dec 2026)."""
    found = _found(tmp_path, A.plant(_fund(), ("Flows", "A2", label), ("Flows", "D2", 9.9)))
    assert [x for x in found if x["where"] == "Flows!D2" and x["level"] == "fault"], found
    found = _found(tmp_path, _with(_fund(), ("Flows", "A2", label), ("Flows", "D2", 9.9), ("Flows", "G2", "2028: contract signed")))
    assert not [x for x in found if x["where"] == "Flows!D2" and x["level"] == "fault"], found
