"""PR 6, repairs of the second review: a look at one file is no look at another of the same name (agent/look.py)."""
from pathlib import Path

import pytest

from meshpool_harness.agent import core, look as LK

MADE = {"tool": "write_file", "ok": True, "arg": "make.py"}
W = Path("/w")
LILLE, LYON, TOP = W / "Lille/Report.docx", W / "Lyon/Report.docx", W / "Report.docx"


def left(files, *paths, tool="mcp__meshpool_office__view_output", known=True):
    steps = [MADE] + [{"tool": tool, "ok": True, "arg": core._summary(tool, {"path": p})[:100], **({"path": p} if known else {})} for p in paths]
    return LK._unseen(steps, files)


@pytest.mark.parametrize("files, paths, want", [
    ([LILLE, LYON], ["Lille/Report.docx"], [LYON]), ([LILLE, LYON], ["Lille/Report.docx", "/w/Lyon/Report.docx"], []), ([LILLE, LYON], ["Report.docx"], [LILLE, LYON]),
    ([TOP, LYON], ["Report.docx"], [LYON]), ([TOP, LYON], ["./Lyon/Report.docx"], [TOP]), ([LILLE, LYON], ["Lyon\\Report.docx"], [LILLE]),
    ([LILLE, LYON], ["Lyon/Report.pdf"], [LILLE]), ([LILLE, W / "Board.pptx"], ["Report.docx"], [W / "Board.pptx"]), ([LILLE, LYON], ["Lille/Other.docx"], [LILLE, LYON])])
def test_a_look_counts_for_the_file_whose_path_it_was(files, paths, want):
    assert left(files, *paths) == want


def test_without_the_path_the_files_of_one_name_are_still_drawn():
    assert left([LILLE, LYON, W / "Board.pptx"], "Lille/Report.docx", known=False) == [LILLE, LYON, W / "Board.pptx"]
    assert left([LILLE, W / "Board.pptx"], "Lille/Report.docx", known=False) == [W / "Board.pptx"]


def test_a_step_keeps_the_path(tmp_path):
    import inspect
    assert 'step["path"] = args["path"]' in inspect.getsource(core.Agent)
