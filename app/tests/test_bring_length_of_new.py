"""A deck that was made from the person's PDF is not sent back for having more slides than the new ones that were asked for."""
from __future__ import annotations

import time

import pytest
from pptx import Presentation

from meshpool_harness import deck_add as DA
from meshpool_harness import office_finish as F


def _deck(p, n=8, mark=""):
    prs = Presentation()
    for i in range(1, n + 1):
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = f"Slide {i}"
    prs.core_properties.identifier = mark
    prs.save(p)


def _told(root, words) -> list:
    return [x["message"] for f in F.review(root, time.time() - 60, render=False, words=words)["files"] for x in f["fails"] if x["rule"] == "asked:length"]


@pytest.mark.parametrize("words", [
    "2 slides on pricing please, in the attached deck", "put 2 slides in the deck after slide 4", "give me one slide on the covenant after page 4",
    "the lender deck needs 2 slides on the covenant", "make 2 slides for the deck: covenant and receivables",
    "need 2 slides in the lender deck b4 tmrw 8am, one on the covenant and one on who owes us money"])
def test_the_count_asked_for_is_that_of_the_new_slides(tmp_path, words):
    """Eight slides for "2 slides": the finished deck was sent back to be cut to two, with the person's own slides in it."""
    _deck(tmp_path / "lender deck.pptx", mark=f"{DA.FROM}{'a' * 40}:{'b' * 40}#")
    assert not _told(tmp_path, words)


def test_an_ordinary_deck_that_is_too_long_is_still_told(tmp_path):
    _deck(tmp_path / "pricing deck.pptx")
    assert _told(tmp_path, "make me a deck of 2 slides on pricing")
