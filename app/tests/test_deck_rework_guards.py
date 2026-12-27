"""Edita, 0.0.29, the 51-minute deck turn: a partial-word replace corrupted 43 "EBITDA" and a turn reworked the same
deck 28 times. A replace inside a longer word is refused; redoing the same slides is capped per turn."""
import json

import pytest
from pptx import Presentation
from pptx.util import Inches

from meshpool_harness.agent import core, office_mcp_server as O
from meshpool_harness.agent.core import Agent


@pytest.fixture(autouse=True)
def _project(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")


def _deck(tmp_path):
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
    tb.text_frame.text = "EBITDA margin 12%, EBITDA 40"
    prs.save(str(tmp_path / "d.pptx"))
    return tmp_path / "d.pptx"


def _text(path):
    return Presentation(str(path)).slides[0].shapes[0].text_frame.text


def test_a_replace_inside_a_longer_word_is_refused(tmp_path):
    p = _deck(tmp_path)
    msg, err = O.edit_office_file("d.pptx", [{"op": "replace_text", "find": "EBITD", "replace": "EBITA"}])
    assert "sits inside the longer word 'EBITDA'" in msg
    assert _text(p) == "EBITDA margin 12%, EBITDA 40"
    O.edit_office_file("d.pptx", [{"op": "replace_text", "find": "EBITDA", "replace": "EBIT"}])
    assert _text(p) == "EBIT margin 12%, EBIT 40"
    O.edit_office_file("d.pptx", [{"op": "replace_text", "find": "EBI", "replace": "X", "whole_word": False}])
    assert _text(p) == "XT margin 12%, XT 40"


def test_redoing_the_same_slides_is_capped_per_turn(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DECK_EDITS_PER_TURN", "3")
    a = Agent(str(tmp_path), mode="auto")
    a.emit = lambda e: None
    monkeypatch.setattr(a, "tool_schemas", lambda *x, **k: [], raising=False)

    def run(name, **args):
        return a._run_tool({"id": "c", "function": {"name": name, "arguments": json.dumps(args)}})
    outs = [run("revise_slides", slides=[]) for _ in range(5)]
    assert all("Stop editing" in o for o in outs[3:]) and not any("Stop editing" in o for o in outs[:3])
    # other slides, another deck and ordinary edits are other work: thirty comments to fix is not a loop
    more = [run("revise_slides", deck="d.pptx", slides=[n]) for n in range(9)] + [run("revise_slides", deck="e.pptx", slides=[])]
    more += [run("edit_office_file", path="d.pptx", edits=[{"n": n}]) for n in range(9)]
    assert not any("Stop editing" in o for o in more)


def test_a_deck_built_this_turn_is_reworked_at_most_twice(tmp_path, monkeypatch):
    """One place counts this since the same two were counted twice (agent/after_build.py): a deck that was really finished."""
    a = Agent(str(tmp_path), mode="auto")
    a.emit = lambda e: None
    _deck(tmp_path)
    said = {"make_deck": "Built.\nFiles:\n- d.pptx\n", "revise_slides": "Slide 1 was drawn again."}
    monkeypatch.setattr(a, "_run_tool", lambda c, cut=False: said[c["function"]["name"].rsplit("__", 1)[-1]])
    g = {}

    def run(name, **args):
        return a._guarded_tool({"id": "c", "function": {"name": "mcp__meshpool-office__" + name, "arguments": json.dumps(args)}}, g)
    run("make_deck", request="a deck")
    outs = [run("revise_slides", deck="d.pptx", request=f"shorter title {n}") for n in range(4)]
    assert not any("Not run" in o for o in outs[:2])
    assert all("Not run: the file is built" in o for o in outs[2:])
