"""Edita, 0.0.29, the 51-minute deck turn: a partial-word replace corrupted 43 "EBITDA" and a turn reworked the same
deck 28 times. A replace inside a longer word is refused; the rework of one deck is capped per turn."""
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


def test_rework_calls_are_capped_per_turn(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DECK_EDITS_PER_TURN", "3")
    a = Agent(str(tmp_path), mode="auto")
    a.emit = lambda e: None
    monkeypatch.setattr(a, "tool_schemas", lambda *x, **k: [], raising=False)

    def run(name):
        return a._run_tool({"id": "c", "function": {"name": name, "arguments": json.dumps({"slides": []})}})
    outs = [run("revise_slides") for _ in range(5)]
    assert all("Stop editing" in o for o in outs[3:]) and not any("Stop editing" in o for o in outs[:3])


def test_a_deck_built_this_turn_is_reworked_at_most_twice(tmp_path, monkeypatch):
    a = Agent(str(tmp_path), mode="auto")
    a.emit = lambda e: None

    def run(name):
        return a._run_tool({"id": "c", "function": {"name": name, "arguments": json.dumps({})}})
    run("make_deck")
    outs = [run("revise_slides") for _ in range(4)]
    assert not any("already been reworked" in o for o in outs[:2])
    assert all("already been reworked" in o for o in outs[2:])


def test_what_the_person_asked_for_in_many_files_is_not_rework(tmp_path, monkeypatch):
    """0.0.52: the caps counted every file tool call of the turn, so letters 9 to 12 of twelve were not changed."""
    from meshpool_harness.agent import call_rules as CR
    tally = {}
    for i in range(1, 13):
        assert not CR.rework_refusal(tally, 1, "edit_office_file", {"path": f"Letter {i}.docx"})
        assert not CR.rework_refusal(tally, 1, "make_deck", {"request": f"branch {i}", "save_as": f"Branch {i}.pptx"})
        assert not CR.rework_refusal(tally, 1, "add_slides", {"deck": "Branch 1.pptx", "request": f"topic {i}"})
    for deck in ("Old.pptx", "Older.pptx"):               # decks of the person's own, not the ones built in this turn
        assert not any(CR.rework_refusal(tally, 1, "revise_slides", {"deck": deck}) for _ in range(8))
        assert "already been reworked 8 times" in CR.rework_refusal(tally, 1, "revise_slides", {"deck": deck})
    assert not any(CR.rework_refusal(tally, 1, t, {"deck": "Branch 1.pptx", "path": "Branch 1.pptx"})
                   for t in ("revise_slides", "edit_office_file"))
    assert "was built in this turn" in CR.rework_refusal(tally, 1, "revise_slides", {"deck": "Branch 1.pptx"})
    assert not CR.rework_refusal(tally, 2, "revise_slides", {"deck": "Branch 1.pptx"}), "a new message starts again"


def test_a_deck_saved_under_a_name_of_its_own_is_known_as_built(tmp_path):
    from meshpool_harness.agent import call_rules as CR
    tally = {}
    CR.rework_refusal(tally, 1, "make_deck", {"request": "tea"})
    CR.deck_built(tally, ["/x/Tea in 2026.pptx"])
    assert not any(CR.rework_refusal(tally, 1, "revise_slides", {"deck": "Other.pptx"}) for _ in range(5))
    outs = [CR.rework_refusal(tally, 1, "revise_slides", {"deck": "tea in 2026.pptx"}) for _ in range(3)]
    assert outs[:2] == ["", ""] and "was built in this turn" in outs[2]
