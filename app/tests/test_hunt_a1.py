"""Faults found by using the app as a customer would, round 1 (fixer A). Each test failed before its fix."""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ws09_turns import A  # noqa: E402,F401


# ---------- Undo and a change somebody else made while the turn still ran ----------------------------------------------
def _deck(p, title=None):
    from pptx import Presentation
    if title is None:
        return Presentation(str(p)).slides[0].shapes.title.text
    d = Presentation(str(p)) if p.exists() else Presentation()
    s = d.slides[0] if len(d.slides) else d.slides.add_slide(d.slide_layouts[5])
    s.shapes.title.text = title
    d.save(str(p))


def _book(p, text=None):
    import openpyxl
    if text is None:
        return openpyxl.load_workbook(p).active["A1"].value
    w = openpyxl.load_workbook(p) if p.exists() else openpyxl.Workbook()
    w.active["A1"], w.active["A2"] = text, "=1+1"
    w.save(p)


def _gate(cp, f):
    from meshpool_harness.office_finish import Gate
    Gate(f.parent, 0, own=cp.own_write, **({"left_so": cp.left_so} if hasattr(cp, "left_so") else {}))._mend()


def _agent_values(cp, f):
    from meshpool_harness.agent.core import _cache_formula_values
    _cache_formula_values(f.parent, 0, cp)


def _any_agent_values(cp, f):
    from meshpool_harness.ui.agent_api import Session
    Session._finish_values(types.SimpleNamespace(cp=cp, emit=lambda e: None))


ENDS = [("Board.pptx", _deck, _gate), ("Stock.xlsx", _book, _gate), ("Stock.xlsx", _book, _agent_values),
        ("Stock.xlsx", _book, _any_agent_values)]


@pytest.mark.parametrize("theirs", [True, False])
@pytest.mark.parametrize("name, words, end", ENDS)
def test_undo_keeps_what_somebody_else_changed_while_the_turn_ran(tmp_path, name, words, end, theirs):
    from meshpool_harness.checkpoints import Checkpoints
    f = tmp_path / "work" / name
    f.parent.mkdir()
    words(f, "Before")
    cp = Checkpoints(str(f.parent), tmp_path / "store", mode="journal", shared=tmp_path / "shared")
    cp.begin_turn("make the title shorter")
    with cp.tool("mcp__meshpool-office__edit_office_file", {"path": name}):
        words(f, "The agent's")
    if theirs:
        words(f, "The person's own")
        held = f.read_bytes()
    end(cp, f)
    if theirs:
        assert f.read_bytes() == held                # nor is their file touched
    cp.end_turn()
    cp.revert_to_before(1)
    assert words(f) == ("The person's own" if theirs else "Before")
