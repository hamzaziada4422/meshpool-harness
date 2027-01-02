"""A step for one place that took the first of several says so and how to name another (hunt 13.1-h14)."""
import docx
import pytest

from meshpool_harness.agent import office_mcp_server as O

LETTERS = ["Dear parents of Ann,", "Please bring boots.", "Dear parents of Ben,", "Please bring boots.", "Dear parents of Cy,", "Please bring boots."]
TRIP = ["#Trip", "Please bring boots.", "More about the Trip below."]
STEPS = [{"op": "insert_after", "text": "NEW"}, {"op": "insert_before", "text": "NEW"}, {"op": "tracked_insert_after", "text": " NEW"},
         {"op": "tracked_insert_after", "text": "\nNEW"}, {"op": "add_comment", "text": "which?"}]


def _edit(tmp_path, paras, *steps):
    d = docx.Document()
    for p in paras:
        d.add_heading(p[1:], 1) if p[0] == "#" else d.add_paragraph(p)
    d.save(tmp_path / "Letter.docx")
    return O.edit_office_file(path=str(tmp_path / "Letter.docx"), operations=list(steps), in_place=True)[0], [p.text for p in docx.Document(tmp_path / "Letter.docx").paragraphs]


@pytest.mark.parametrize("step", STEPS)
def test_the_first_of_several_places_is_said(tmp_path, step):
    said, _ = _edit(tmp_path, LETTERS, {**step, "find": "Please bring boots."})
    assert "stand in 3 pa" in said.replace("3 places", "3 pa") and "this is the first" in said and "quote words that stand only there" in said


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("paras, find", [
    (TRIP, "Trip"),                                        # the heading, not the line that mentions it
    (LETTERS, "Dear parents of Ben,"), (["The boots.", "A bootstrap."], "boots")])
def test_one_place_that_fits_raises_no_remark(tmp_path, step, paras, find):
    assert "stand in" not in _edit(tmp_path, paras, {**step, "find": find})[0]


def test_it_goes_where_it_went_and_the_line_next_to_it_names_another(tmp_path):
    assert _edit(tmp_path, TRIP[::-1], {**STEPS[0], "find": "Trip"})[1] == [TRIP[2], TRIP[1], "Trip", "NEW"]
    (tmp_path / "b").mkdir()
    said, got = _edit(tmp_path / "b", LETTERS, {**STEPS[1], "find": LETTERS[4]}, {**STEPS[0], "find": LETTERS[1]})
    assert got == [*LETTERS[:2], "NEW", *LETTERS[2:4], "NEW", *LETTERS[4:]] and said.count("this is the first") == 1


def test_twice_in_one_line_and_a_longer_word_that_was_taken(tmp_path):
    for i, (step, paras, find, n) in enumerate([(STEPS[4], ["The cat and the cat"], "cat", "2 places"), (STEPS[0], ["The cat and the cat"], "cat", ""),
                                                (STEPS[0], ["A bootstrap.", "The boots."], "boots", "2 paragraphs")]):
        (tmp_path / str(i)).mkdir()
        said = _edit(tmp_path / str(i), paras, {**step, "find": find})[0]
        assert f"stand in {n}" in said if n else "stand in" not in said
