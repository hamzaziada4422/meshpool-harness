"""Slides asked for are built by the slides engine on every route (owner, Dec 2026: "the slides are not using the
engine"). Outside Work, a python-pptx deck written by the agent itself was allowed."""
import pytest

from meshpool_harness.office_intent import builds_deck_by_hand
from tests.refusal_replay import Case, add, replay, sh, stopped

ASK = "Make me a 6 slide pitch book for a SaaS take-private with comps and an LBO summary"


FILLED = "prs = Presentation(); s = prs.slides.add_slide(layout); s.shapes.title.text = 'Take-private'"


def test_new_deck_in_python_pptx_is_refused():
    assert builds_deck_by_hand("from pptx import Presentation; " + FILLED, ASK)
    assert builds_deck_by_hand("const p = new PptxGenJS(); p.addSlide().addText('Take-private');", ASK)


def test_a_file_with_nothing_written_on_its_slides_is_fine():
    """An empty deck to start from and slides copied into one file were refused as decks made by hand."""
    assert not builds_deck_by_hand("python3 -c 'from pptx import Presentation; p = Presentation(); p.save(\"x.pptx\")'", ASK)
    assert not builds_deck_by_hand("prs.slides.add_slide(layout)", ASK)


def test_reading_a_deck_is_fine():
    assert not builds_deck_by_hand("python3 -c 'from pptx import Presentation; print(len(Presentation(\"a.pptx\").slides))'", ASK)


def test_not_a_slides_turn_is_fine():
    assert not builds_deck_by_hand(FILLED, "fix the failing test in utils.py")


def test_user_asked_for_code_is_fine():
    assert not builds_deck_by_hand(FILLED, ASK + ", write it with python-pptx")


@pytest.mark.parametrize("ask, told", [(ASK, True), ("Write a script that prints the sales by region", False)])
def test_a_program_that_makes_slides_is_written_and_the_model_is_told(ask, told, tmp_path, monkeypatch):
    """Writing the file was refused, also for "write me a script that makes a slide per row". Only running it makes a deck."""
    (out,) = replay(Case("x", ask, (add("build.py", "from pptx import Presentation\n" + FILLED),)), tmp_path, monkeypatch)
    assert (tmp_path / "build.py").is_file() and not stopped([out])
    assert ("call make_deck" in out[2]) is told


@pytest.mark.parametrize("ask, runs", [(ASK, False), ("Write a script that makes a slide per region, and run it", True)])
def test_the_program_that_was_written_is_then_run(ask, runs, tmp_path, monkeypatch):
    """Written, and run by the next command: the deck is held, the program that was asked for makes its slides."""
    code = ("from pptx import Presentation\nprs = Presentation()\ns = prs.slides.add_slide(prs.slide_layouts[5])\n"
            "s.shapes.title.text = 'North'\nprs.save('North.pptx')")
    outs = replay(Case("x", ask, (add("build.py", code), sh("python3 build.py")), real=True), tmp_path, monkeypatch)
    assert bool(stopped(outs)) is not runs and (tmp_path / "North.pptx").exists() is runs
