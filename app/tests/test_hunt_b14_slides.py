"""A slide step that was refused must not leave the next ones to write on the wrong slide. Round 14 of the hunt."""
import pytest
from pptx import Presentation

from meshpool_harness.agent import office_mcp_server as O

DECK = ["Cover", "Agenda", "Prices", "Team"]


def _run(tmp_path, *steps):
    p = Presentation()
    for t in DECK:
        p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = t
    p.save(tmp_path / "Deck.pptx")
    said, _ = O.edit_office_file(path=str(tmp_path / "Deck.pptx"), operations=list(steps), in_place=True)
    return [s.shapes.title.text for s in Presentation(tmp_path / "Deck.pptx").slides], said


def _title(n, text="New"):
    return {"op": "set_title", "slide": n, "text": text}


@pytest.mark.parametrize("first, n", [
    ({"op": "delete_slide", "slide": "Agenda"}, 2), ({"op": "delete_slide", "slide": "the agenda"}, 2), ({"op": "delete_slide", "slide": 9}, 2),
    ({"op": "move_slide", "slide": 1, "to": "end"}, 2), ({"op": "move_slide", "slide": "Team", "to": 2}, 3), ({"op": "duplicate_slide", "slide": "x"}, 2),
    ({"op": "duplicate_slide", "slide": "Agenda"}, 3), ({"op": "add_slide", "after": "Cover", "title": "Plan"}, 2), ({"op": "add_slide", "after": 1, "layout": "No such", "title": "Plan"}, 2),
    ({"op": "remove_slide", "slide": 2}, 2), ({"op": "delete_slides", "slides": [2, 3]}, 3), ({"op": "reorder_slides", "order": [1, 3, 2, 4]}, 2),
    ({"op": "insert_slide", "after": 1, "title": "Plan"}, 2), ({"op": "insert_slide", "position": 2, "title": "Plan"}, 2), ({"op": "insert_slide", "where": "behind the cover", "title": "Plan"}, 2),
    ({"op": "insert_slide", "before": "Agenda", "title": "Plan"}, 2), ({"op": "add_slide", "after": 99, "title": "Plan"}, 2), ({"op": "add_slide", "before": 2, "layout": "No such", "title": "Plan"}, 2)])
@pytest.mark.parametrize("later", [_title, lambda n: {"op": "delete_slide", "slide": n}, lambda n: {"op": "replace_text", "find": "e", "replace": "E", "slides": f"slide {n}"},
                                   lambda n: {"op": "add_slide", "after": n, "title": "More"}])
def test_a_step_by_number_waits_when_the_slides_did_not_move(tmp_path, first, n, later):
    got, said = _run(tmp_path, first, later(n))
    assert got == DECK and "the numbers of the slides are not what this step counts on" in said and said.index("Not done") < said.index("counts on")


@pytest.mark.parametrize("first, later, want", [
    ({"op": "delete_slide", "slide": "Prices"}, _title(2), ["Cover", "New", "Prices", "Team"]),                # before the place
    ({"op": "duplicate_slide", "slide": "Prices"}, _title(3), ["Cover", "Agenda", "New", "Team"]),
    ({"op": "move_slide", "slide": 3, "to": "end"}, _title(2), ["Cover", "New", "Prices", "Team"]),
    ({"op": "add_slide", "layout": "No such", "title": "Plan"}, _title(4), ["Cover", "Agenda", "Prices", "New"]),      # it was to be the last
    *((x, _title(n), want) for n, want in ((2, ["Cover", "New", "Prices", "Team"]), (4, ["Cover", "Agenda", "Prices", "New"])) for x in (
        {"op": "add_slide", "after": "end", "title": "Thanks"}, {"op": "add_slide", "after": "last", "title": "Thanks"}, {"op": "insert_slide", "title": "Thanks"},
        {"op": "insert_slide", "after": 4, "title": "Thanks"}, {"op": "insert_slide", "position": "end", "title": "Thanks"}, {"op": "append_slide", "title": "Thanks", "body": "All"})),
    ({"op": "delete_slide", "slide": "x"}, {"op": "replace_text", "find": "Team", "replace": "People"}, ["Cover", "Agenda", "Prices", "People"]),
    ({"op": "delete_slide", "slide": "x"}, {"op": "add_slide", "title": "Last"}, [*DECK, "Last"]),
    ({"op": "set_title", "slide": "x", "text": "y"}, _title(2), ["Cover", "New", "Prices", "Team"]),            # steps that move nothing stop nothing
    ({"op": "set_notes", "slide": 9, "text": "y"}, _title(2), ["Cover", "New", "Prices", "Team"]), ({"op": "add_slide_number", "slide": 1}, _title(2), ["Cover", "New", "Prices", "Team"]),
    ({"op": ["hide_slide"], "slide": [1]}, _title(2), ["Cover", "New", "Prices", "Team"]),
    ({"op": "delete_slide", "slide": "2"}, _title(2), ["Cover", "New", "Team"]), ({"op": "move_slide", "slide": 1, "to": 4}, _title(1), ["New", "Prices", "Team", "Cover"])])
def test_other_steps_still_run(tmp_path, first, later, want):
    assert _run(tmp_path, first, later)[0] == want


def test_a_step_that_was_held_holds_those_that_count_on_it(tmp_path):
    got, said = _run(tmp_path, {"op": "delete_slide", "slide": "Prices"}, {"op": "move_slide", "slide": 4, "to": 1}, _title(2), _title(1))
    assert got == DECK and said.count("counts on") == 3
