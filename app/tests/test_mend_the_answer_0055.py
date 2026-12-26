"""A finished answer is sent back at most once, and only the lines that are not right are written again (agent/sendback.py, 26 December 2026:
in real sessions one answer was written three times and took the first one off the screen). Invented companies."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import sendback as SB  # noqa: E402

WAS = ("Lend the $80m to Kestrel Ports.\n\n- **Cover** is 1.31x in the base case.\n- Volumes may fall by 30% before cover is lost.\n\n"
       "| Year | Debt |\n|---|---|\n| 2026 | 80 |\n\nThe memo is in Memo.docx. Please fill in the date of signing.")


@pytest.mark.parametrize("reply", ["", "  \n", "NO CHANGE", "**NO CHANGE.**", "no change", "OLD: a line that stands nowhere in it\nNEW: something else", "NEW: a line without its place"])
def test_the_answer_stands_when_no_line_changes(reply):
    assert SB.mend(WAS, reply) == (WAS, True)


@pytest.mark.parametrize("reply, gone, new", [
    ("OLD: Cover is 1.31x in the base case.\nNEW: Cover is 1.13x in the base case.", "1.31x", "Cover is 1.13x in the base case."),
    ("**OLD:** - Cover is 1.31x in the base case\n**NEW:** - Cover is 1.13x in the base case", "1.31x", "Cover is 1.13x in the base case"),
    ("OLD: Cover is 1.31x in the base-case.\nNEW: Cover is 1.13x in the base case.", "1.31x", "Cover is 1.13x in the base case."),
    ("OLD: | 2026 | 80 |\nNEW: | 2026 | 75 |", "| 80 |", "| 2026 | 75 |"),
    ("Here are the lines.\nOLD: Volumes may fall by 30% before cover is lost.\nNEW:\n\nNO CHANGE to the rest", "30%", "Cover** is 1.31x")])
def test_one_line_is_mended_and_the_rest_stands(reply, gone, new):
    out, mended = SB.mend(WAS, reply)
    assert mended and gone not in out and new in out
    for kept in ("Lend the $80m to Kestrel Ports.", "| Year | Debt |", "Please fill in the date of signing."):
        assert kept in out
    assert "OLD:" not in out and "NEW:" not in out and "NO CHANGE" not in out and "\n\n\n" not in out


def test_a_new_line_is_added_once_and_two_lines_are_mended_in_one_reply():
    reply = ("OLD: Lend the $80m to Kestrel Ports.\nNEW: Lend the $75m to Kestrel Ports.\nOLD: | 2026 | 80 |\nNEW: | 2026 | 75 |\n"
             "OLD:\nNEW: The table of volumes is in Volumes.xlsx.")
    out, mended = SB.mend(WAS, reply)
    assert mended and "$75m" in out and "| 75 |" in out and "80" not in out and out.endswith("The table of volumes is in Volumes.xlsx.")
    assert SB.mend(out, "OLD:\nNEW: The table of volumes is in Volumes.xlsx.") == (out, True)


def test_a_line_in_arabic_is_mended():
    was = "\u0627\u0644\u062a\u063a\u0637\u064a\u0629 1.31 \u0645\u0631\u0629. \u0627\u0644\u0642\u0631\u0636 80 \u0645\u0644\u064a\u0648\u0646\u064b\u0627."
    out, _ = SB.mend(was, "OLD: \u0627\u0644\u062a\u063a\u0637\u064a\u0629 1.31 \u0645\u0631\u0629.\nNEW: \u0627\u0644\u062a\u063a\u0637\u064a\u0629 1.13 \u0645\u0631\u0629.")
    assert out == was.replace("1.31", "1.13")


def test_a_whole_new_answer_is_not_taken_for_lines():
    assert SB.mend(WAS, "Lend the $75m. Cover is 1.13x.") == ("Lend the $75m. Cover is 1.13x.", False)


def test_the_page_is_told_that_the_answer_is_being_mended():
    assert SB.kind("[meshpool] A point." + SB.MEND) == "again" and SB.kind("[meshpool] Run the tests.") == "more"
