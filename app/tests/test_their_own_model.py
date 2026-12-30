"""A quarter rolled into the model a bank holds too (26 Dec 2026). The app asked for closure costs to be taken off twelve cells of the
person's history, and for the forecast to be worked out like the actuals. It never said that one old figure was typed over its formula."""
from __future__ import annotations

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from engines.forge.validate_xlsx import validate
from meshpool_harness.office_finish import Gate, check_file

COLS = "BCDEFG"


def _model(path, rolled=False, slip=True, deduct=False):
    wb = Workbook()
    ws, m = wb.active, wb.create_sheet("Model")
    ws.title = "Inputs"
    for c, h in zip(COLS, ("Q1 FY26", "Q2 FY26", "Q3 FY26", "Q4 FY26", "Q1 FY27", "Q2 FY27")):
        ws[f"{c}3"] = h
        m[f"{c}3"] = h + ("E" if c == "G" or c == "F" and not rolled else "")
    for r, (name, first) in enumerate((("Net sales", 500), ("Cost of goods", 280), ("Store costs", 120), ("Closure costs in the above", 6)), 4):
        ws[f"A{r}"] = m[f"A{r}"] = name
        for k, c in enumerate(COLS[:5 if rolled else 4]):
            ws[f"{c}{r}"] = first + 3 * k
            ws[f"{c}{r}"].font = Font(color="0000FF")
    ws["A10"], ws["B10"] = "Growth on last quarter", 0.02
    ws["B10"].font = Font(color="0000FF")
    for r, name in ((8, "EBITDA"), (9, "Gross result" if deduct else "Adjusted EBITDA")):
        m[f"A{r}"] = name
    for k, c in enumerate(COLS):
        for r in (4, 5, 6, 7):
            m[f"{c}{r}"] = f"=Inputs!{c}{r}" if k < (5 if rolled else 4) else f"={COLS[k - 1]}{r}*(1+Inputs!$B$10)"
        m[f"{c}8"] = f"={c}4-{c}5-{c}6"
        m[f"{c}9"] = f"={c}4+{c}6" if deduct else f"={c}8+{c}7"
    if slip:
        m["D5"] = 268
    wb.save(path)


def test_a_cost_added_back_to_the_same_measure_is_no_sign_error_and_one_added_to_sales_is(tmp_path):
    _model(tmp_path / "a.xlsx", slip=False)
    _model(tmp_path / "b.xlsx", slip=False, deduct=True)
    signs = [[f for f in validate(str(tmp_path / n))["failures"] if f["rule"] == "X14" and f["status"] == "fail"] for n in ("a.xlsx", "b.xlsx")]
    assert not signs[0] and signs[1], signs


def test_the_first_forecast_column_is_not_worked_out_like_the_actuals_before_it(tmp_path):
    from engines.sheets import shake
    _model(tmp_path / "m.xlsx", rolled=True, slip=False)
    found, _ = shake.check(str(tmp_path / "m.xlsx"))
    assert not [f for f in found if f["rule"] == "odd_one"], found


def test_what_stands_in_their_own_file_is_told_and_never_sent_back_to_be_changed(tmp_path):
    root, theirs = tmp_path / "work", tmp_path / "sent" / "model v7.xlsx"
    root.mkdir()
    theirs.parent.mkdir()
    _model(theirs)
    _model(root / "model v8.xlsx", rolled=True)
    got = check_file(root, "model v8.xlsx", request="build the board model", new=True, sent=[theirs])
    assert not [f for f in got["fails"] if "D5" in f["message"] or f["rule"] in ("X14", "md:source_missing", "logic:odd_one")], got["fails"]
    assert [(x["where"], x["level"], x["keep"]) for x in got["tell"]] == [("Model!D5", "question", True)] and "268" in got["tell"][0]["message"], got
    gate = Gate(root, 0, request="pls roll q1 in", sent=[theirs])
    asked = gate.step("Q1 is in the model.")
    assert "Model!D5" in asked and "Leave it as it is" in asked and "Fix each one" not in asked, asked
    assert gate.step("Q1 is in.") == "" and "Model!D5" in gate.note and "268" in gate.note, gate.note      # it was asked to say so and didn't: the app does (30 Dec 2026)
    said = Gate(root, 0, request="pls roll q1 in", sent=[theirs])
    assert said.step("The 268 in Model D5 is typed over the formula.") == "" and said.note == "", said.note
    assert Gate(root, 0, request="pls roll q1 in", sent=[theirs]).step() == ""      # the reply isn't known: nothing is asked
    assert load_workbook(root / "model v8.xlsx")["Model"]["D5"].value == 268
