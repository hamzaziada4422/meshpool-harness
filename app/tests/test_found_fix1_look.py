"""PR 6, repairs of the first review: a look counts for the file it was at (agent/look.py), and the footer reads what the look says, not
what the files are called (checks.footer). Stand-ins only."""

import pytest

from meshpool_harness import checks as CK
from meshpool_harness.agent import look as L
from meshpool_harness.agent.core import _summary
from tests import test_found_a5 as A5
from tests.test_look_review import _env, proj  # noqa: F401

WRITE = {"tool": "bash", "ok": True, "arg": "python3 make.py"}


def step(tool, **args):
    """A step as the trace keeps it: agent/core.py puts the first 100 letters of its card there."""
    return {"tool": tool, "ok": True, "arg": _summary(tool, args)[:100]}


@pytest.mark.parametrize("names, steps, drawn", [
    (("VAT.xlsx", "Memo.docx"), [step("mcp__meshpool_office__recalc_and_read", path="VAT.xlsx")], ["Memo.docx"]),
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_browser__view_output", path="Board.pptx", pages="1-3")], ["Memo.docx"]),
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_office__read_document", path="Memo.docx")], ["Board.pptx"]),
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_office__read_document", path="Board.pptx")], ["Board.pptx", "Memo.docx"]),    # the text only
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_office__check_deck", path="Board.pptx"), step("mcp__meshpool_browser__view_output", path="./Memo.docx")], []),
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_office__make_deck", request="a deck", files=["Memo.docx"])], ["Memo.docx"]),
    (("Board.pptx", "My Board.pptx"), [step("mcp__meshpool_office__check_deck", path="My Board.pptx")], ["Board.pptx"]),
    (("Board.pptx",), [step("mcp__meshpool_browser__view_output", path="old/Plan.pptx")], ["Board.pptx"]),
    (("مذكرة العمل.docx", "Board.pptx"), [step("mcp__meshpool_browser__view_output", path="مذكرة العمل.docx")], ["Board.pptx"]),
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_browser__view_output", path="Board.pdf")], ["Memo.docx"])],
    ids=["workbook recalculated", "deck viewed", "memo read", "a deck's text", "both", "made by the engine", "a longer name", "another file", "arabic", "its pdf"])
def test_a_look_counts_for_the_file_it_was_at(proj, tmp_path, names, steps, drawn):  # noqa: F811
    draw = A5.Drawn(tmp_path)
    A5.look(proj, A5.files(proj, *names), draw, trace=[WRITE, *steps])
    assert sorted(draw.names) == drawn


def test_a_long_path_cut_in_the_trace_still_names_its_file(proj, tmp_path):  # noqa: F811
    made = [p.resolve() for p in A5.files(proj, "Board.pptx", "Memo.docx")]
    deep = proj / ("a folder with a long name " * 4).strip()
    deep.mkdir()
    board = made[0].rename(deep / "Board.pptx")
    look = step("mcp__meshpool_browser__view_output", path=str(board))
    assert "Board.pptx" not in look["arg"] and L._unseen([WRITE, look], [board, made[1]]) == [made[1]]


def test_the_blind_check_of_the_figures_runs_when_one_file_was_not_looked_at(proj):  # noqa: F811
    made = A5.files(proj, "Board.pptx", "Memo.docx", "chart.png")
    a, _ = A5.agent(proj)
    a.trace = [WRITE, step("mcp__meshpool_browser__view_output", path="Memo.docx")]
    assert not L.seen(a, {"trace0": 0}, made) and L.seen(a, {"trace0": 0}, made[1:])


@pytest.mark.parametrize("name", ["Q4. fixed costs.xlsx", "Still open: items.xlsx", "3. Fixed, still open: b.docx", "Not checked: x.docx"])
def test_a_file_is_not_counted_by_its_name(name):
    line = f"Checked: looked at {name}; "
    foot = lambda rest: CK.footer(line + rest)[0]  # noqa: E731
    assert foot("no problems found.") == "Checked · all good"
    assert foot("fixed 1 thing: placeholder text.") == "Checked · fixed 1 thing"
    assert foot("still open: placeholder text.") == "Checked · 1 to look at: placeholder text"
    assert foot(f"fixed 2 things: small text in a.pptx and in {name}; still open: 1 thing: low contrast in {name}.") == "Checked · fixed 2 things · 1 to look at"


@pytest.mark.parametrize("rest, says", [
    ("no problems found. Not checked: d.pdf was not looked at.", "1 not checked"),
    ("no problems found. Not checked: could not draw Report.docx: LibreOffice is not installed.", "1 not checked"),
    ("no problems found. Not checked: could not draw b.docx and c.docx: LibreOffice is not installed; d.pdf was not looked at.", "3 not checked"),
    ("no problems found. Not checked: d.pdf, e.pdf, f.pdf and 2 more were not looked at.", "5 not checked"),
    ("fixed small text. Not checked: d.pdf was not looked at.", "fixed 1 thing · 1 not checked")])
def test_a_look_at_some_of_the_files_says_how_many_it_left_out(rest, says):
    line = f"Checked: looked at a.pptx, b.docx and c.xlsx; {rest}"
    assert CK.footer(line)[0] == CK.footer(line, {"line": "Checked the workbook: 20 of 20 checks passed."})[0] == f"Checked · {says}"


def test_no_look_at_all_still_reads_not_checked():
    assert CK.footer("Checked: could not draw a.pptx and b.docx: LibreOffice is not installed.")[0] == "Not checked"
    assert CK.footer("Checked as a florist: fixed 2 things: the form and the contrast. Still open: no date picker.")[0] \
        == "Checked · fixed 2 things · 1 to look at: no date picker"
