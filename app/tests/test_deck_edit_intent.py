import pytest
from pptx import Presentation


@pytest.mark.parametrize("text", [
    "edit slide 3 of Board.pptx", "change the title on slide 3 of Board.pptx to X", "fix slide 4 of Board.pptx",
    "slide 2: make the chart bigger", "edit the title on slide 2"])
def test_slide_edits_are_revisions(text):
    from meshpool_harness.office_intent import deck_followup
    assert deck_followup(text, "Board.pptx")


def test_no_deck_is_not_a_followup():
    from meshpool_harness.office_intent import deck_followup
    assert not deck_followup("edit slide 3", "")


def test_new_deck_request_still_not_a_followup():
    from meshpool_harness.office_intent import deck_followup
    assert not deck_followup("make a new deck on pricing", "Board.pptx")


def _deck(path, n=4):
    prs = Presentation()
    for k in range(n):
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = f"T{k + 1}"
    prs.save(str(path))


def test_title_edit_only_touches_that_slide(tmp_path):
    from engines.forge.engine import edit_slide_title
    d = tmp_path / "Board.pptx"
    _deck(d)
    r = edit_slide_title("change the title on slide 2 of Board.pptx to Hello there", str(d), workdir=str(tmp_path / "w"))
    assert r["ok"]
    assert [s.shapes.title.text for s in Presentation(str(d)).slides] == ["T1", "Hello there", "T3", "T4"]
    assert (tmp_path / "w" / "undo" / "Board.pptx").is_file()


def test_title_edit_out_of_range(tmp_path):
    from engines.forge.engine import edit_slide_title
    d = tmp_path / "Board.pptx"
    _deck(d, 2)
    r = edit_slide_title("change the title on slide 9 to X", str(d), workdir=str(tmp_path / "w"))
    assert r["ok"] is False and "no slide 9" in r["answer"]


def test_non_title_edit_is_not_a_title_change(tmp_path):
    from engines.forge.engine import edit_slide_title
    d = tmp_path / "Board.pptx"
    _deck(d)
    assert edit_slide_title("fix slide 4", str(d), workdir=str(tmp_path / "w")) is None
