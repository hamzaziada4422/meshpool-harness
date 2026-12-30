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
@pytest.mark.parametrize("make, slips", [(A.lender_case, [("Model", f"{c}12", f"=-Inputs!$B$7-{c}10*0.1") for c in "BCDEFG"]), (A.small, [("Model", "B4", "=-B7*0.1")]),
                                         (lambda: A.bakery().wb, [("Modèle", "B4", "=-B7*0.2")])])
def test_a_circle_with_iteration_switched_on_is_asked_about(make, slips, tmp_path):
    """Interest that is not in the file's words: nobody says the circle is meant."""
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
