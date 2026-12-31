"""PR 6, breaker, round 1: cases the scenario table did not have (rows K01 to K10 of scenarios-pr6.md). What fails here is a finding of
the review, not a broken test. Rules, stand-ins and a scripted checking model only; no network, no model."""
import json
import sqlite3
import zipfile

import pytest

from meshpool_harness import capabilities as CAP
from meshpool_harness import checks as CK
from meshpool_harness import file_net as FN
from meshpool_harness import replytext as RT
from meshpool_harness.agent import core, extras as EX, honesty as H
from tests import test_found_a1 as A1
from tests import test_found_a5 as A5
from tests.test_file_net import Stub
from tests.test_look_review import _env as _look_env, proj  # noqa: F401


# ---------- K01: the person's own figure against a page or a mail ---------------------------------------------------------------
PAGE = {"index.html": "<h1>Harbor Tea</h1><p>Revenue $5.2m</p>"}


def _before(tmp_path, files, asked):
    for n, t in files.items():
        (tmp_path / n).write_text(t, encoding="utf-8")
    a = core.Agent(str(tmp_path), emit=lambda e: None, mode="auto", sessions_dir=str(tmp_path / ".s"))
    return a._claims_pre(asked), H.conflict_line(a._conflicts)


@pytest.mark.parametrize("files, asked", [
    (PAGE, "Change the page: revenue is $5.4m, not what it shows"),
    (PAGE, "Show revenue of $5.4m in the header of the page"),
    ({"competitor.html": "<p>Blue Kettle revenue: $9.1m in 2025</p>"}, "Make a slide on us: revenue of $5.2m and how we compare"),
    ({"mail from Sara.eml": "From: sara@example.com\nSubject: rivals\nContent-Type: text/plain\n\nBlue Kettle told me revenue was $9.1m.\n"},
     "Make a one page memo on us: revenue of $5.2m")], ids=["change the page", "show it", "a rival's page", "a mail about a rival"])
def test_a_page_or_a_mail_does_not_overrule_the_figure_the_person_gives(tmp_path, files, asked):
    """Since pages and mails count as sources, the model is told to use the old figure, and the reply says "I used $5.2m"."""
    assert _before(tmp_path, files, asked) == ("", "")


def test_their_own_table_that_says_something_else_is_still_told(tmp_path):
    said, line = _before(tmp_path, {"accounts.csv": "Item,Amount\nRevenue,$5.2m\n"}, "Make a memo: revenue of $5.4m")
    assert "does not match their own file" in said and "accounts.csv" in line


# ---------- K04 to K06: the look ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["Fixed assets.xlsx", "1. Fixed assets.xlsx", "2. Fixed costs memo.docx"])
def test_a_numbered_file_called_fixed_is_no_repair(proj, tmp_path, name):  # noqa: F811
    _, line, _ = A5.look(proj, A5.files(proj, name), A5.Drawn(tmp_path))
    assert name in line and CK.footer(line)[0] == "Checked · all good", (line, CK.footer(line)[0])


def test_a_look_at_the_report_is_no_look_at_the_slides(proj, tmp_path):  # noqa: F811
    draw = A5.Drawn(tmp_path)
    steps = [{"tool": "write_file", "ok": True, "arg": "make.py"}, {"tool": "view_output", "ok": True, "arg": "Report.docx"}]
    again, line, _ = A5.look(proj, A5.files(proj, "Board.pptx", "Report.docx", bad=("Board.pptx",)), draw, trace=steps)
    assert "Board.pptx" in draw.names and again, (draw.names, line)


def test_one_file_looked_at_and_one_not_is_not_called_unchecked(proj, tmp_path):  # noqa: F811
    _, line, _ = A5.look(proj, A5.files(proj, "Board.pptx", "Report.docx"), A5.Drawn(tmp_path, broken=("Report.docx",)))
    assert CK.footer(line)[0] == "Checked · 1 not checked", line


# ---------- K07: @file at the end of a sentence --------------------------------------------------------------------------------------
@pytest.mark.parametrize("said", ["Look at @{}", "What is in @{}?", "Look at @{}.", "the export (@{})", "**@{}** by branch", "لخص @{}؟", "لخص @{}، ثم اكتب مذكرة"])
@pytest.mark.parametrize("name", ["sales 2026.csv", "مبيعات نوفمبر.csv"])
def test_a_name_with_a_space_ends_where_the_sentence_goes_on(tmp_path, name, said):
    (tmp_path / name).write_text("branch,sales\nMaadi,1250\n", encoding="utf-8")
    assert f"[@{name}]\nbranch,sales\nMaadi,1250" in EX.expand_mentions(said.format(name), tmp_path)


# ---------- K08, K09: no file was asked for -------------------------------------------------------------------------------------------
NO_FILE = [("¿Qué quiere decir esta carta?", "What does this letter mean?"),
           ("Quiero jugar a las cartas con mis hijos, ¿qué juego me recomiendas?", "I want to play cards with my children, which game?"),
           ("Haz una lista de las cartas del tarot", "Make a list of the tarot cards"),
           ("Haz clic en la presentación", "Click on the presentation"),
           ("Mach die Folie vom Handy ab", "Take the film off the phone"),
           ("Il faudrait appeler la banque au sujet de leur lettre", "We should call the bank about their letter"),
           ("Fais les courses pour la présentation du bébé", "Do the shopping for the baby's presentation"),
           ("Je veux faire un rapprochement, quel est le rapport avec la facture ?", "I want to do a reconciliation, what is the link with the invoice?")]
CODE = ["3 slides in the carousel with autoplay", "5 slides in the hero section on mobile", "one slide with the login form and a button in the React app",
        "ten slides for the carousel, lazy load them"]


@pytest.mark.parametrize("text, english", NO_FILE, ids=[a[:30] for a, _ in NO_FILE])
def test_what_asks_for_no_file_in_english_asks_for_none_here(text, english):
    assert CAP.needs(english) == [] and CAP.needs(text) == []


@pytest.mark.parametrize("text", CODE)
def test_a_carousel_is_no_powerpoint(text):
    """On main none of these asks for one: the rule for a message that opens with a number of slides is new, in English too."""
    assert CAP.needs(text) == []


def test_a_right_answer_about_a_letter_is_not_called_a_missing_file(tmp_path):
    """What it costs: an outside agent is sent back to save a file nobody wanted, or the person reads that none was saved."""
    s = Stub(tmp_path, "¿Qué quiere decir esta carta?", "El banco le pide firmar antes del 12 de mayo.")
    assert s._file_net(0) != (FN.WRITE_NEXT, None) and not [e for e in s.out if "No file was saved" in str(e.get("text"))]


# ---------- K10: a dash in a table without its outer bars -----------------------------------------------------------------------------
@pytest.mark.parametrize("step", [1, 3, 100])
def test_a_dash_for_nothing_streams_as_it_is_kept(step):
    text = "Branch | Gap | Sales\n--- | --- | ---\nMaadi | \u2014 | 1,250\n"
    d = RT.DeltaDashes()
    got = "".join(d.feed(text[i:i + step]) for i in range(0, len(text), step)) + (d.flush() if hasattr(d, "flush") else "")
    assert got == RT.dashless(text)
