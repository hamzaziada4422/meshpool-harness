"""PR 6: what the builders saw beside their own work and was small enough to repair with it (found.md, "pr6 A1" to "pr6 A5").
The models and the outside agent are scripts; no network."""
import json
import re
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from meshpool_harness import checks as CK
from meshpool_harness import harnesses as HR
from tests.test_deck_state_followup import make_deck
from tests.test_finish_recovery import _agent, _call, _env, _nudges, _say  # noqa: F401
from tests.test_found_a1 import photo
from tests.test_found_a2 import PNG, ask, chat, proj  # noqa: F401
from tests.test_found_b1 import start
from tests.test_look_review import Model


# ---------- the line under the answer --------------------------------------------------------------------------------------
@pytest.mark.parametrize("lang", ["en", "ar"])
@pytest.mark.parametrize("files", [1, 2])
@pytest.mark.parametrize("after", ["", "\n\nIt has two pages.\n\nOpen it from the card."])
def test_never_all_good_under_a_word_about_figures_that_are_in_no_file(lang, files, after):
    from meshpool_harness.agent import honesty
    bad = [{"file": "report.docx", "line": "Fees were EGP 4,120", "text": "4,120"}] * files
    said = honesty.compare_reply({"unsupported": bad}, "The report is ready.", lang=lang)
    assert CK.footer("Checked: looked at report.docx; no problems found.", {}, reply=f"The report is ready.\n\n{said}{after}")[0] == "Checked"


def test_never_all_good_under_a_check_that_was_not_made():
    from meshpool_harness.agent import honesty
    reply = "The report is ready.\n\nI checked the totals against the annual report.\n\nIt has two pages."
    fixed = honesty.rewrite_unbacked(reply, honesty.unbacked_claims(reply, []))
    assert fixed != reply and CK.footer("Checked: looked at report.docx; no problems found.", {}, reply=fixed)[0] == "Checked"


@pytest.mark.parametrize("reply", ["The report is ready.", "Everything in it comes from your files.", "الملف جاهز، وكل الأرقام من ملفاتك."])
def test_a_plain_answer_keeps_its_all_good(reply):
    assert CK.footer("Checked: looked at report.docx; no problems found.", {}, reply=reply)[0] == "Checked · all good"


@pytest.mark.parametrize("name", ["Fixed assets.xlsx", "Fixed income.pptx", "Plan and fixed costs.docx", "fixed.xlsx"])
def test_a_file_called_fixed_is_no_repair(name):
    assert CK.footer(f"Checked: looked at {name}; no problems found.", {})[0] == "Checked · all good"
    assert CK.footer(f"Checked: looked at Budget.xlsx and {name}; no problems found.", {})[0] == "Checked · all good"
    assert CK.footer(f"Checked: looked at {name}; fixed text over other text.", {})[0] == "Checked · fixed 1 thing"


@pytest.mark.parametrize("line, short", [
    ("Checked: fixed low contrast on 'See prices' and a console error.", "Checked · fixed 2 things"),
    ("Checked as a guest: fixed 2 things: the order form error and low contrast.", "Checked · fixed 2 things"),
    ("Checked as a guest. Fixed the total.", "Checked · fixed 1 thing"),
    ("Checked as a guest: fixed nothing.", "Checked · all good")])
def test_a_repair_is_still_counted(line, short):
    assert CK.footer(line, {})[0] == short
