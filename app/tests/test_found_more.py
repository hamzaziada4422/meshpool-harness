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


# ---------- an answer about a file that can't be read here ------------------------------------------------------------------
def look(name):
    return {"role": "assistant", "content": None, "tool_calls": [_call(1, "read_file", {"path": name})]}


@pytest.mark.parametrize("name", ["slip.jpg", "scan.pdf", "bad.xlsx", "long.csv"])
def test_a_right_answer_about_a_file_that_was_not_read_whole_is_not_sent_back(tmp_path, monkeypatch, name):
    monkeypatch.setenv("MH_OCR", "0")
    from meshpool_harness import docread
    monkeypatch.setattr(docread, "_ocr_images", lambda *a, **k: {}, raising=False)
    a, seen, evs, root = _agent(tmp_path, [look(name), _say("The total is £412.75.")] + [_say("The total is £412.75.")] * 2)
    if name == "slip.jpg":
        photo(root / name)
    elif name == "scan.pdf":
        from PIL import Image
        Image.new("RGB", (800, 1000), "white").save(root / name)
    elif name == "bad.xlsx":
        (root / name).write_bytes(b"PK\x03\x04 cut off")
    else:
        (root / name).write_text("day,sales\n" + "".join(f"{i},{i * 7}.5\n" for i in range(60000)), encoding="utf-8")
    a.send(f"What is the total on {name}? I paid 1,250.00 before.")
    assert not _nudges(a), _nudges(a)


def test_an_invented_figure_about_a_file_that_was_read_still_goes_back(tmp_path):
    a, seen, evs, root = _agent(tmp_path, [look("fees.csv"), _say("The total is £412.75.")] + [_say("The total is £412.75.")] * 2)
    (root / "fees.csv").write_text("item,fee\nVisit,130\nPaint,90\n", encoding="utf-8")
    a.send("What is the total on fees.csv? I paid 1,250.00 before.")
    assert "412.75" in " ".join(_nudges(a))
