"""After each change the reply shows what was changed and what stood there, the main results before and after, and a result that rests on the change and didn't
move, with the reason. Nothing is accused that doesn't rest on it (PR 3 part b). The two sentences this file knows by their words: a result "did not move", and
"nothing rests on" a changed input."""
import re
from pathlib import Path

import openpyxl
import pytest

from tests import audit_books as AB
from tests import edit_books as EB
from tests.edit_books import BOOKS, change, edit, formulas, make, names_cell, snapshot, worked_out

APP = Path(__file__).resolve().parents[1]
STILL, NOTHING = re.compile(r"did(?: not|n't) move", re.I), re.compile(r"nothing(?: in \S+| in this workbook)? rests on", re.I)


def put(sheet, cell, value, **more):
    return {"op": "set_cell", "sheet": sheet, "cell": cell, "value": value, **more}


def saved(tmp_path, wb):
    p = tmp_path / "b.xlsx"
    wb.save(p)
    return EB.as_excel(p)


def figures(msg) -> list[float]:
    return [float(x.replace(",", "").replace("−", "-")) for x in re.findall(r"(?<![\w.$])[-−+]?\d[\d,]*(?:\.\d+)?", msg)]


def has(msg, value, places=1) -> bool:
    return any(abs(abs(x) - abs(value)) <= .5 * 10 ** -places for x in figures(msg))


def about(msg, sheet, cell) -> str:
    """The lines of the reply that name this cell."""
    return "\n".join(line for line in msg.splitlines() if names_cell(line, sheet, cell))


# ---------------------------------------------------------------- what moved
def test_growth_from_ten_to_eight(tmp_path):
    p = make("appendix", tmp_path)
    msg = edit(p, put("Inputs", "B2", .08))
    old, new = [[((100 * (1 + g) ** k) * .3 - 5) * .75 for k in range(3)] for g in (.1, .08)]
    line = about(msg, "Inputs", "B2")
    assert has(line, 10) and has(line, 8) or has(line, .1, 2) and has(line, .08, 2)
    for cell, was, now in (("B1", old[2], new[2]), ("B2", sum(old), sum(new))):
        got = about(msg, "Summary", cell)
        assert has(got, was) and has(got, now) and has(got, now - was), (cell, msg)
    assert "Net 2027" in msg and not STILL.search(msg) and not NOTHING.search(msg)


def test_the_report_is_short(tmp_path):
    p = make("large", tmp_path)
    msg = edit(p, change("large", p))
    assert len(msg.splitlines()) <= 25 and len(msg) < 3500 and names_cell(msg, "Inputs", "B2")


def test_five_changes_and_the_third_taken_back(tmp_path):
    five = [put("Inputs", "B2", .08), put("Inputs", "B3", .35), put("Model", "C3", "=C2*0.33"), put("Model", "D4", -6), put("Summary", "A2", "All years")]
    p = make("appendix", tmp_path)
    msg = edit(p, *five)
    line = about(msg, "Model", "C3")
    assert "=C2*Inputs!$B$3" in line.replace("'", "") and has(line, 33) and "=C2*0.33" in line                                 # the formula and the figure that stood there
    assert all(names_cell(msg, o["sheet"], o["cell"]) for o in five) and "Sum" in about(msg, "Summary", "A2")
    edit(p, put("Model", "C3", re.search(r"=C2\*'?Inputs'?!\$B\$3", line).group(0)))
    undone, results = snapshot(p), worked_out(p)
    p = make("appendix", tmp_path)
    edit(p, *[o for k, o in enumerate(five) if k != 2])
    assert snapshot(p) == undone and worked_out(p) == results


def test_results_are_matched_across_a_new_row(tmp_path):
    p = make("appendix", tmp_path)
    msg = edit(p, {"op": "insert_rows", "sheet": "Summary", "row": 1}, put("Inputs", "B3", .4))
    got = about(msg, "Summary", "B2")
    assert has(got, (121 * .3 - 5) * .75) and has(got, (121 * .4 - 5) * .75) and not STILL.search(msg)


# ---------------------------------------------------------------- what should have moved and didn't
def test_a_switch_that_is_off_is_the_reason(tmp_path):
    wb = AB.book(Inputs=[["Case", 1], ["Driver", "Live", "Base", "High"], ["Growth", "=CHOOSE($B$1,C3,D3)", .05, .1]], Model=[["EUR m", 2026, 2027], ["Sales", 100, "=B2*(1+Inputs!$B$3)"]], Summary=[("Sales 2027", "=Model!C2")])
    p = saved(tmp_path, wb)
    msg = edit(p, put("Inputs", "D3", .2))                              # the high case, while the base case is on
    assert STILL.search(msg) and names_cell(msg, "Summary", "B1") and names_cell(msg, "Inputs", "B1")
    assert not STILL.search(edit(p, put("Inputs", "C3", .06)))


def test_a_typed_figure_on_the_way_is_the_reason(tmp_path):
    wb = AB.small()
    wb["Model"]["D3"] = 33                                              # typed over: the growth reaches 2026 and no longer 2027
    p = saved(tmp_path, wb)
    msg = edit(p, put("Inputs", "B2", .2))
    assert STILL.search(msg) and names_cell(msg, "Summary", "B1") and names_cell(msg, "Model", "D3")


def test_a_limit_on_the_way_is_the_reason(tmp_path):
    wb = AB.book(Inputs=[("Demand", 120), ("Capacity", 100), ("Price", 3)], Plan=[("Sold", "=MIN(Inputs!B1,Inputs!B2)"), ("Income", "=B1*Inputs!B3")])
    p = saved(tmp_path, wb)
    msg = edit(p, put("Inputs", "B1", 130))
    assert STILL.search(msg) and names_cell(msg, "Plan", "B2") and names_cell(msg, "Plan", "B1")


def test_an_input_nothing_uses_is_said(tmp_path):
    wb = AB.small()
    wb["Inputs"]["A6"], wb["Inputs"]["B6"] = "Inflation", .02
    p = saved(tmp_path, wb)
    msg = edit(p, put("Inputs", "B6", .03))
    assert NOTHING.search(msg) and names_cell(msg, "Inputs", "B6")
    assert not NOTHING.search(edit(p, put("Inputs", "B2", .11)))


# ---------------------------------------------------------------- what the change broke
def test_a_check_that_held_and_fails_now_is_named(tmp_path):
    p = saved(tmp_path, AB.lender_case())
    assert EB.shown(p, "Checks", "B2") == "OK"
    msg = edit(p, put("Model", "D12", -30, replace_formula=True))       # a repayment typed over
    assert EB.shown(p, "Checks", "B2") == "ERROR" and names_cell(msg, "Checks", "B2")
    p = saved(tmp_path, AB.lender_case())
    assert not names_cell(edit(p, put("Inputs", "B2", .07)), "Checks", "B2")


def test_a_new_error_is_named_and_an_old_one_is_not_blamed(tmp_path):
    p = make("export", tmp_path)                                        # B12 shows #DIV/0! before anybody touches it
    msg = edit(p, put("Export", "B4", 109))
    assert not re.search(r"new error[^\n]*B12", msg, re.I)
    msg = edit(p, put("Export", "D11", "=B2/0"))
    assert names_cell(msg, "Export", "D11")


# ---------------------------------------------------------------- right files: nothing is accused
@pytest.mark.parametrize("name", BOOKS)
def test_a_harmless_change_accuses_nothing(tmp_path, name):
    p = make(name, tmp_path)
    msg = edit(p, change(name, p))
    assert not STILL.search(msg) and not NOTHING.search(msg), msg
    assert names_cell(msg, *BOOKS[name].cell[:2])


def test_a_result_that_doesnt_rest_on_it_is_not_accused(tmp_path):
    p = make("appendix", tmp_path)
    msg = edit(p, put("Model", "B4", -4))                               # 2025 only: "Net 2027" doesn't read it
    assert not names_cell(msg, "Summary", "B1") or not STILL.search(msg)
    assert names_cell(msg, "Summary", "B2")


def test_a_list_gets_only_its_cells(tmp_path):
    p = tmp_path / "list.xlsx"
    AB.book(Guests=[("Name", "Table"), ("Mona", 3), ("Omar", 4)]).save(p)
    msg = edit(p, put("Guests", "B2", 5), {"op": "add_row", "values": ["Lina", 5]})
    assert names_cell(msg, "Guests", "B2") and not STILL.search(msg) and not NOTHING.search(msg) and "result" not in msg.lower()


def test_the_report_by_itself(tmp_path):
    from meshpool_harness import xl_moved
    p = make("appendix", tmp_path)
    before = p.read_bytes()
    edit(p, put("Inputs", "B2", .08))
    text = xl_moved.report(before, p, [], {("Inputs", "B2")})
    assert names_cell(text, "Summary", "B1") and names_cell(text, "Summary", "B2") and len(text.splitlines()) <= 15


# ---------------------------------------------------------------- what the skills say
EDITING = ["defaults/skills/excel-model-edit/SKILL.md", "defaults/skills/office-edit-helpers/SKILL.md", "engines/office_kits/excel/EDITING_MODELS.md"]


def test_the_guides_name_the_steps_there_are():
    from meshpool_harness.agent import office_mcp_server as OM
    known = {o.strip() for o in OM.XLSX_OPS.split(",")}
    text = (APP / EDITING[0]).read_text(encoding="utf-8")
    assert {"insert_columns", "roll_forward", "add_like"} <= known
    assert all(op in text for op in ("insert_columns", "roll_forward", "add_like"))
    for f in EDITING:
        named = set(re.findall(r"`((?:insert|delete|add|set|roll|clear|rename)_[a-z]+)", (APP / f).read_text(encoding="utf-8")))
        others = {w for w in named if re.search(rf"\b{w}\b", " ".join(OM.TOOLS_TEXT if hasattr(OM, "TOOLS_TEXT") else [str(OM.TOOLS)]))}
        assert named <= known | others, (f, named - known - others)


def test_the_guides_no_longer_say_it_cant_be_done():
    for f in EDITING:
        text = (APP / f).read_text(encoding="utf-8")
        assert not re.search(r"Edit a copy|Never the original|do the insertion in LibreOffice|do it in LibreOffice headless|does not update references", text), f


def test_the_edit_guide_is_no_longer_than_it_was():
    assert len((APP / EDITING[0]).read_text(encoding="utf-8").split()) <= 607
