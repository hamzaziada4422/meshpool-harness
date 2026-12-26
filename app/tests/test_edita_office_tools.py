"""The office tools the Edita PE/DCF run needed (docs/dev/EDITA_RUN_PLAN.md, Phase 2 items 2-6): read a cell range with
its formulas, recalculate and read without converting to CSV, checks that name every cell they fail on, a formula
lint that catches what LibreOffice silently accepts, and a complete list of error cells after every recalculation.

Fixture: tests/fixtures/edita/edita_sensitivities_broken.xlsx is the owner's Edita workbook cut to four sheets
(1. Spreading, 2. Assumptions, 3. DCF, 5. Sensitivities) with the breaks that run made put back by hand:
  table A '5. Sensitivities'!B8:F13 and B41 carry "*(1+=(" / "+((=" (a stray "=" after the first character),
  table B B19:F19 lost its last ")" (LibreOffice closes it silently and computes a wrong number),
  B29 points at a sheet that does not exist ('2. Inputs'),
  H2:H4 hold comparisons and a quoted "=" that must NOT be flagged (>=, <>, "a=b").
"""

import shutil
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from meshpool_harness import xl_cells as XC  # noqa: E402

FIX = APP / "tests" / "fixtures" / "edita" / "edita_sensitivities_broken.xlsx"
SENS = "5. Sensitivities"
HAS_LO = bool(shutil.which("soffice") or shutil.which("libreoffice"))
needs_lo = pytest.mark.skipif(not HAS_LO, reason="needs LibreOffice")


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")     # a source checkout uses the system LibreOffice
    shutil.copy(FIX, tmp_path / "edita.xlsx")
    return tmp_path


def _no_libreoffice(monkeypatch):
    from engines.sheets import qa as Q
    from meshpool_harness import office_runtime as OR
    monkeypatch.setattr(OR, "unavailable_reason", lambda: "LibreOffice is not installed")
    monkeypatch.setattr(OR, "missing_reason", lambda: "install it from https://www.libreoffice.org/download/")

    def none(*a, **k):
        raise OR.Unavailable()
    monkeypatch.setattr(Q, "recalc", none)


def _model(path: Path, *, error_cells=(), checks=None):
    """A small model: inputs, a formula row with a defined name and a 'Value per share' label."""
    from openpyxl import Workbook
    from openpyxl.workbook.defined_name import DefinedName
    wb = Workbook()
    ws = wb.active
    ws.title = "Model"
    ws["A1"], ws["B1"] = "Revenue", 100
    ws["A2"], ws["B2"] = "Margin", 0.2
    ws["A3"], ws["B3"] = "Shares", 10
    ws["A4"], ws["B4"] = "Value per share", "=B1*B2/B3"
    for ref, err in error_cells:
        ws[ref] = err
    if checks is not None:
        c = wb.create_sheet("Checks")
        for i, ok in enumerate(checks, start=1):
            c[f"A{i}"], c[f"B{i}"] = f"check {i}", bool(ok)
    try:
        wb.defined_names["per_share"] = DefinedName("per_share", attr_text="Model!$B$4")
    except TypeError:
        wb.defined_names.append(DefinedName("per_share", attr_text="Model!$B$4"))
    wb.save(path)
    return path


# ------------------------------------------------------------------ item 2: range reads, no fixed truncation
def test_read_document_range_returns_values_and_formulas(proj):
    from meshpool_harness.agent import office_mcp_server as O
    out, failed = O.read_document("edita.xlsx", range=f"'{SENS}'!A17:F20")
    assert not failed
    assert f"'{SENS}'!A17:F20" in out and "| 18 | Entry price / exit multiple |" in out
    assert "B19: =((((((" in out                       # table B's formula itself, not only its value
    assert "recalc_and_read" in out                    # the file holds no values: the result says how to get them


def test_a_range_given_as_the_sheet_is_read_as_a_range(proj):
    from meshpool_harness.agent import office_mcp_server as O
    out, failed = O.read_document("edita.xlsx", sheet=f"'{SENS}'!B29")
    assert not failed and "B29: =" in out and "'2. Inputs'!$B$43" in out


def test_a_range_on_a_document_that_is_not_a_workbook_reads_the_document(proj):
    # 0.0.37: a range on the DCF inputs JSON came back as an error and cost the agent a round
    from meshpool_harness.agent import office_mcp_server as O
    (proj / "n.txt").write_text("hello", encoding="utf-8")
    out, failed = O.read_document("n.txt", range="A1:B2")
    assert not failed and "hello" in out


def test_a_long_sheet_is_written_whole_into_the_chat_folder_not_cut(proj, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "READ_CHARS", 3000)
    out, failed = O.read_document("edita.xlsx", sheet=SENS)
    assert not failed and len(out) < 6000
    assert ".meshpool/reads/" in out and "tool-output" not in out
    files = list((proj / ".meshpool" / "reads").glob("*.md"))
    assert len(files) == 1
    whole = files[0].read_text(encoding="utf-8")
    assert "B41: =" in whole and "B29: =" in whole     # the end of the sheet is in the file, nothing dropped
    assert f"'{SENS}'!A16:" in out                     # the sections guide names ranges to read next


# ------------------------------------------------------------------ item 3: recalc_and_read
@needs_lo
def test_recalc_and_read_returns_computed_values_and_leaves_the_file_unchanged(proj):
    from meshpool_harness.agent import office_mcp_server as O
    x = _model(proj / "m.xlsx")
    before = x.read_bytes()
    out, failed = O.recalc_and_read("m.xlsx", cells=["Model!B4", "per_share", "Model!A1:B3"])
    assert not failed, out
    assert out.startswith("Recalculated by LibreOffice (the file itself is unchanged)")
    assert "Model!B4 = 2" in out and "per_share -> Model!$B$4" in out and "[=B1*B2/B3]" in out
    assert "| 3 | Shares | 10 |" in out
    assert x.read_bytes() == before
    out, _ = O.recalc_and_read("m.xlsx")               # no cells: defined names and labelled key outputs
    assert "per_share: Model!B4 = 2" in out and "Value per share" in out


@needs_lo
def test_recalc_and_read_saves_the_values_only_when_asked(proj):
    from openpyxl import load_workbook
    from meshpool_harness.agent import office_mcp_server as O
    x = _model(proj / "m.xlsx")
    O.recalc_and_read("m.xlsx", cells=["Model!B4"], save=True)
    assert load_workbook(x, data_only=True)["Model"]["B4"].value == 2
    assert load_workbook(x)["Model"]["B4"].value == "=B1*B2/B3"      # the formula is kept


@needs_lo
def test_recalc_and_read_shows_a_short_workbook_with_no_labelled_result(proj):
    """A reconciliation has no name and no "key output": the answer was only "ask for cells", a step for nothing (26 Dec 2026)."""
    from openpyxl import Workbook
    from meshpool_harness.agent import office_mcp_server as O
    wb = Workbook()
    ws, items = wb.active, wb.create_sheet("Items")
    ws.title = "Rec"
    for r in (["Orders after midnight", "=COUNT(Items!B1:B70)", "=SUM(Items!B1:B70)"], ["Bank", None, 71]):
        ws.append(r)
    for i in range(70):
        items.append([i, 1])
    wb.save(proj / "rec.xlsx")
    out, failed = O.recalc_and_read("rec.xlsx")
    assert not failed and "ask for cells" not in out and "| 1 | Orders after midnight | 70 | 70 |" in out and "C1: =SUM(Items!B1:B70)" in out, out
    assert "Items!A1" not in out                      # typed rows are not read back


def test_recalc_and_read_without_libreoffice_says_not_checked_and_still_lints(proj, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    _no_libreoffice(monkeypatch)
    out, failed = O.recalc_and_read("edita.xlsx", cells=[f"'{SENS}'!B8"])
    assert not failed and out.startswith("Values not checked") and "libreoffice.org" in out.lower()
    assert "B8:F13" in out and "'='" in out              # the broken formulas are named even without values


def test_recalc_and_read_runs_without_asking():
    from meshpool_harness.agent import office_mcp_server as O
    from meshpool_harness.harnesses.safe_tools import SAFE_MCP
    assert "mcp__meshpool_office__recalc_and_read" in SAFE_MCP
    assert "recalc_and_read" in O.TOOLS and "range" in O.TOOLS["read_document"][2]


# ------------------------------------------------------------------ item 4: every failing check names its cells
def test_every_failing_check_names_its_cells_and_what_is_wrong(tmp_path):
    from openpyxl import Workbook
    from engines.forge import validate_xlsx as V
    wb = Workbook()
    ws = wb.active
    ws.title = "Model"
    ws["A1"], ws["B1"], ws["C1"], ws["D1"] = "Year", 2024, 2025, 2026
    ws["A2"], ws["B2"], ws["C2"], ws["D2"] = "Revenue", 100, "=B2*1.1", "=C2*1.1"
    ws["A3"], ws["B3"], ws["C3"], ws["D3"] = "Costs", "=B2*0.5", "=C2*0.5", "=D2*0.4+1"
    ws["A4"], ws["D4"] = "Margin", "=#REF!/D2"
    c = wb.create_sheet("Checks")
    c["A1"], c["B1"] = "Balance", "=1=2"
    c["A2"], c["B2"] = "Cash", "=1=1"
    x = tmp_path / "m.xlsx"
    wb.save(x)
    res = V.validate(str(x), do_recalc=False)
    digest = res["digest"]
    by_rule = {d.split()[0]: d for d in digest}
    assert "X2" in by_rule and "Model!C2:D2" in by_rule["X2"] and "a number typed inside a formula" in by_rule["X2"]
    for rule, st in res["rules"].items():                     # every rule that did not pass has a digest line
        if st in ("fail", "warn"):
            assert rule in by_rule, (rule, digest)
    text = V.report_text(res)                                  # the model reads the proven one; the typed 0.5 is an opinion (0.0.55)
    assert "Every place, by kind:" in text and "- " + by_rule["X5"].split(": ", 1)[1] in text and "X5" not in text
    assert "a number typed inside a formula" not in text


def test_x12_names_every_false_check_cell():
    from engines.forge import validate_xlsx as V
    f = {"rule": "X12", "status": "fail", "severity": "error", "message": "2 integrity checks are FALSE: ...",
         "cells": ["Checks!B3", "Checks!B4"]}
    line = V.rule_digest([f], {"X12": "fail"})[0]
    assert line.startswith("X12 fail:") and "Checks!B3:B4 (2 cell(s))" in line


# ------------------------------------------------------------------ item 5: formula lint
@pytest.mark.parametrize("formula,kind", [
    ("=C5*=B7", "stray_equals"),
    ("=SUM(=A1)", "stray_equals"),
    ("==A1", "stray_equals"),
    ("=B4*(1+=('2. Assumptions'!$B$41))", "stray_equals"),
    ("=(A1+B1", "unbalanced_brackets"),
    ("=A1+B1)", "unbalanced_brackets"),
    ('=IF(A1="x,1,0)', "unclosed_quote"),
    ("='No Such'!A1*2", "missing_sheet"),
    ("=#REF!*2", "ref_error"),
])
def test_lint_flags_broken_formulas(formula, kind):
    found = XC.lint_formula(formula, ["Model", "2. Assumptions"])
    assert kind in {f["kind"] for f in found}, found


@pytest.mark.parametrize("formula", [
    "=IF(B8>=0,\"ok\",\"neg\")", "=IF(A8<>\"\",1,0)", "=A1<=B1", "=A1=B1", "=\"a=b\"&A2",
    "='2. Assumptions'!B4+Model!C3", "=[1]Sheet9!A1", "=SUM(A1:A3)*-1",
])
def test_lint_leaves_valid_formulas_alone(formula):
    assert XC.lint_formula(formula, ["Model", "2. Assumptions"]) == []


def test_check_workbook_reports_each_broken_formula_with_its_cell_and_text():
    from engines.forge import validate_xlsx as V
    res = V.validate(str(FIX), do_recalc=False)
    x5 = [f for f in res["failures"] if f["rule"] == "X5" and f["check"].startswith("formula_")]
    kinds = {f["check"]: f for f in x5}
    assert set(kinds) >= {"formula_stray_equals", "formula_unbalanced_brackets", "formula_missing_sheet"}
    stray = kinds["formula_stray_equals"]
    assert len(stray["cells"]) == 31 and "B41" in stray["cells"] and ">>" in stray["message"]
    assert kinds["formula_unbalanced_brackets"]["cells"] == ["B19", "C19", "D19", "E19", "F19"]
    assert "'2. Inputs'" in kinds["formula_missing_sheet"]["message"]
    assert not any(c.startswith("H") for f in x5 for c in f.get("cells") or [])   # comparisons are fine
    assert any(d.startswith("X5 fail") and "B8:F13, B19:F19, B29, B41" in d for d in res["digest"])


# ------------------------------------------------------------------ item 6: error scan after every recalculation
def test_error_report_groups_by_sheet_and_counts_every_cell():
    errs = {"DCF": [(f"B{r}", "#VALUE!") for r in range(1, 61)] + [("C1", "#DIV/0!")],
            "Checks": [("B2", "#NAME?"), ("B3", "Err:502")]}
    text = XC.error_report(errs, cap=10)
    assert text.startswith("Error cells after recalculation: 63 in 2 sheet(s)")
    assert "#VALUE! in" in text and "(60 cell(s))" in text and "B1:B60" in text
    assert "#DIV/0! in C1" in text and "#NAME? in B2" in text and "Err:502" in text


def test_error_cells_finds_every_error_value(tmp_path):
    from openpyxl import load_workbook
    x = _model(tmp_path / "m.xlsx", error_cells=[("C1", "#DIV/0!"), ("C2", "#REF!"), ("D9", "#N/A")])
    errs = XC.error_cells(load_workbook(x, data_only=True))
    assert sorted(errs["Model"]) == [("C1", "#DIV/0!"), ("C2", "#REF!"), ("D9", "#N/A")]


def test_an_edit_reports_the_error_cells_and_broken_formulas_it_leaves(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    x = _model(tmp_path / "m.xlsx", error_cells=[("C1", "#DIV/0!")])
    from openpyxl import load_workbook
    wb = load_workbook(x)
    wb["Model"]["C2"] = "=B1*=B2"
    wb.save(x)
    text = O._workbook_scan(x)
    assert "#DIV/0! in C1" in text and "C2" in text and "'='" in text


@needs_lo
def test_recalc_and_read_lists_every_error_cell_and_the_formulas_behind_them(proj):
    from meshpool_harness.agent import office_mcp_server as O
    out, failed = O.recalc_and_read("edita.xlsx", cells=[f"'{SENS}'!B19"])
    assert not failed, out
    assert "Error cells after recalculation: 33 in 1 sheet(s)" in out
    assert "#VALUE! in H2, B8:F13, B41 (32 cell(s))" in out and "#NAME? in B29" in out
    assert "B19:F19" in out and "brackets" in out      # computes a number, but the lint names it
