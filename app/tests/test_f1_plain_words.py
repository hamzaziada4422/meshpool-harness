"""qa1-007: what the user reads about a check that could not run never names LibreOffice, an environment variable or a
bundled copy. The real reason stays in the details and in the log. qa1-008 lives in test_f1_slots.py."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import assistant as AS  # noqa: E402
from meshpool_harness import checks as CK  # noqa: E402

WHY = ("meshpool's bundled LibreOffice is not available; a system LibreOffice is installed but is used only with "
       "MH_ALLOW_SYSTEM_SOFFICE=1")
BAD = ("libreoffice", "soffice", "MH_ALLOW", "bundled", "env")


def test_plain_reason_maps_the_setup_reason_to_plain_words():
    assert CK.plain_reason(WHY) == "a helper this check needs is not available on this computer"
    assert CK.plain_reason("LibreOffice could not recalculate the workbook: " + WHY) == "the formulas could not be calculated on this computer"
    assert CK.plain_reason("LibreOffice did not draw the slides") == "slide pictures could not be made on this computer"
    assert CK.plain_reason("the checker could not read the deck") == "the checker could not read the deck"   # not technical: kept


def test_the_line_under_the_reply_is_plain_and_the_details_keep_the_cause(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    CK.begin("f1-007")
    CK.not_checked("deck_render", "how the slides look when drawn", WHY, "deck.pptx")
    CK.not_checked("workbook_values", "the formula results", "LibreOffice could not recalculate the workbook: " + WHY, "m.xlsx")
    sm = CK.summary("f1-007")
    line = sm["line"]
    assert "Not checked" in line and "deck.pptx" in line
    assert not any(b.lower() in line.lower() for b in BAD), line
    assert not any(b.lower() in " ".join(sm["not_checked"]).lower() for b in BAD), sm
    assert any("MH_ALLOW_SYSTEM_SOFFICE" in d for d in sm["details"]), sm["details"]    # Details keeps the real cause


def test_the_deck_answer_says_it_plainly():
    from engines.forge.engine import checked_phrase
    out = checked_phrase({"not_checked": [("how the slides look when drawn", WHY)]})
    assert not any(b.lower() in out.lower() for b in BAD), out


def test_a_python_approval_says_what_it_will_do():
    """qa1-011: 'Run a Python step (2 steps: ls, python3)?' became a sentence a banker can judge."""
    from meshpool_harness.agent import core
    d = 'ls; python3 -c "print(revenue / margin)"'
    got = core.approval_view("bash", core._plain_command_title(d), d)
    assert got["sum"] == "Read the files in this folder and calculate the margins", got
    d2 = 'python3 -c "print(1)"'
    assert core.approval_view("bash", core._plain_command_title(d2), d2)["sum"] == "Run a calculation"


def test_the_model_is_told_not_to_mention_internals():
    # in the chat-mode paragraph (people who are not developers), not in the house style every lane carries
    assert "environment variables" in AS.CHAT_MODE and "LibreOffice" in AS.CHAT_MODE
