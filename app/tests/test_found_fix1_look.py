"""PR 6, repairs of the first review: a look counts for the file it was at (agent/look.py), and the footer reads what the look says, not
what the files are called (checks.footer). Stand-ins only."""

import pytest

from meshpool_harness import checks as CK
from tests import test_found_a5 as A5
from tests.test_look_review import _env, proj  # noqa: F401

WRITE = {"tool": "bash", "ok": True, "arg": "python3 make.py"}


def step(tool, **args):
    """A step as the trace keeps it (agent/core.py): the path the tool was given stands in it."""
    return {"tool": tool, "ok": True, **({"path": args["path"]} if "path" in args else {})}


@pytest.mark.parametrize("names, steps, unseen", [
    (("VAT.xlsx", "Memo.docx"), [step("mcp__meshpool_office__recalc_and_read", path="VAT.xlsx")], ["Memo.docx"]),
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_browser__view_output", path="Board.pptx", pages="1-3")], ["Memo.docx"]),
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_office__read_document", path="Memo.docx")], ["Board.pptx"]),
    (("Board.pptx",), [step("mcp__meshpool_office__read_document", path="Board.pptx")], ["Board.pptx"]),                              # the text only
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_office__check_deck", path="Board.pptx"), step("mcp__meshpool_browser__view_output", path="./Memo.docx")], []),
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_office__make_deck", request="a deck", files=["Memo.docx"])], ["Memo.docx"]),
    (("Board.pptx", "My Board.pptx"), [step("mcp__meshpool_office__check_deck", path="My Board.pptx")], ["Board.pptx"]),
    (("مذكرة العمل.docx", "Board.pptx"), [step("mcp__meshpool_browser__view_output", path="مذكرة العمل.docx")], ["Board.pptx"]),
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_browser__view_output", path="out/pages/page-1.png")], []),                  # whose page is not known
    (("Board.pptx", "Memo.docx"), [step("mcp__meshpool_browser__view_output")], [])],
    ids=["workbook recalculated", "deck viewed", "memo read", "a deck's text", "both", "made by the engine", "a longer name", "arabic", "its pages", "no path"])
def test_a_look_counts_for_the_file_it_was_at(proj, tmp_path, names, steps, unseen):  # noqa: F811
    """The files it was not at are named. Nothing is sent back about them: the turn may only have fetched them."""
    draw = A5.Drawn(tmp_path)
    _, line, _ = A5.look(proj, A5.files(proj, *names), draw, trace=[WRITE, *steps])
    assert ([x for x in names if x in line.partition("not looked at: ")[2]] or draw.names) == unseen, line


@pytest.mark.parametrize("name", ["Q4. fixed costs.xlsx", "Still open: items.xlsx", "3. Fixed, still open: b.docx", "Not checked: x.docx"])
def test_a_file_is_not_counted_by_its_name(name):
    line = f"Checked: looked at {name}; "
    foot = lambda rest: CK.footer(line + rest)[0]  # noqa: E731
    assert foot("no problems found.") == "Checked · all good"
    assert foot("fixed 1 thing: placeholder text.") == "Checked · fixed 1 thing"
    assert foot("still open: placeholder text.") == "Checked · 1 to look at: placeholder text"
    assert foot(f"fixed 2 things: small text in a.pptx and in {name}; still open: 1 thing: low contrast in {name}.") == "Checked · fixed 2 things · 1 to look at"


@pytest.mark.parametrize("rest, says", [
    ("no problems found. Not checked: 1 file was not looked at: d.pdf.", "1 not checked"),
    ("no problems found. Not checked: 5 files were not looked at: d.pdf, e.pdf, f.pdf and 2 more.", "5 not checked"),
    ("no problems found. Not checked: 1 file was not looked at: 3 files were fixed. Still open: x.pdf.", "1 not checked"),
    ("fixed small text. Not checked: 1 file was not looked at: d.pdf.", "fixed 1 thing · 1 not checked")])
def test_a_look_at_some_of_the_files_says_how_many_it_left_out(rest, says):
    line = f"Checked: looked at a.pptx; {rest}"
    assert CK.footer(line)[0] == CK.footer(line, {"line": "Checked the workbook: 20 of 20 checks passed."})[0] == f"Checked · {says}"


def test_no_look_at_all_still_reads_not_checked():
    assert CK.footer("Checked: could not draw a.pptx and b.docx: LibreOffice is not installed.")[0] == "Not checked"
    assert CK.footer("Checked as a florist: fixed 2 things: the form and the contrast. Still open: no date picker.")[0] \
        == "Checked · fixed 2 things · 1 to look at: no date picker"
