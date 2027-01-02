"""What stands under a reply can't say that no problem was found when the reply names one (review round 3)."""
import pytest

from meshpool_harness import checks as CK
from meshpool_harness import filereply as FR

LOOK = "Checked: looked at Nile Q3 review (updated).pdf; no problems found."
SM = {"line": "Checked the slide layout and text, and that the file opens cleanly.", "failed": 0}


def _report(rule, message, name="Nile Q3 review.pptx"):
    return {"files": [{"file": name, "fails": [{"rule": rule, "message": message}]}]}


@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("rule, message", [("P1", "slide 4: text overlaps other text"), ("P1", "slide 4: low contrast"), ("P0", "x"), ("X4", "a total"), ("asked:name", "x"),
                                           ("P42", "Slides 2 and 5 differ")])
def test_a_named_fault_takes_the_all_clear_away(rule, message, lang):
    note = FR.problems(_report(rule, message), lang)
    assert note and FR.names_a_problem("The slide is in.\n\n" + note)
    for look in (LOOK, "Checked: found nothing to fix."):
        short, full = CK.footer(look, SM, reply=["The slide is in.\n\n" + note, look])
        assert "no problems" not in full and "all good" not in short + full and short == "Checked" and "the slide layout" in full, (short, full)
    assert "looked at Nile Q3 review (updated).pdf." in CK.footer(LOOK, SM, reply=["Done.\n\n" + note])[1]
    assert "no problems" not in CK.footer(LOOK, {}, reply=["Done.\n\n" + note])[1]


@pytest.mark.parametrize("reply", ["Slide 4 is in your deck.", "The old pages are pictures, so they cannot be edited.", "Your total of 200 is on slide 4, and the names are as you gave them.", ""])
def test_a_clean_reply_keeps_it(reply):
    assert not FR.names_a_problem(reply)
    short, full = CK.footer(LOOK, SM, reply=[reply, LOOK])
    assert short == "Checked · all good" and "no problems found" in full
