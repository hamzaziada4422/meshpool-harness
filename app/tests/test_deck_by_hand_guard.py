"""Slides asked for are built by the slides engine on every route (owner, Dec 2026: "the slides are not using the
engine"). Outside Work, a python-pptx deck written by the agent itself was allowed."""
from meshpool_harness.office_intent import builds_deck_by_hand

ASK = "Make me a 6 slide pitch book for a SaaS take-private with comps and an LBO summary"


def test_new_deck_in_python_pptx_is_refused():
    assert builds_deck_by_hand("python3 -c 'from pptx import Presentation; p = Presentation(); p.save(\"x.pptx\")'", ASK)


def test_add_slide_and_pptxgenjs_are_refused():
    assert builds_deck_by_hand("prs.slides.add_slide(layout)", ASK)
    assert builds_deck_by_hand("const p = new PptxGenJS();", ASK)


def test_reading_a_deck_is_fine():
    assert not builds_deck_by_hand("python3 -c 'from pptx import Presentation; print(len(Presentation(\"a.pptx\").slides))'", ASK)


def test_not_a_slides_turn_is_fine():
    assert not builds_deck_by_hand("p = Presentation()", "fix the failing test in utils.py")


def test_user_asked_for_code_is_fine():
    assert not builds_deck_by_hand("p = Presentation()", ASK + ", write it with python-pptx")
