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


# ---------- K02, K03: right figures called "not in your files" ---------------------------------------------------------------------
ROWS = [("start of year", 2318.40), ("hall hire", 412.75), ("match fees", 1964.10)]


def _xltx(p):
    import openpyxl
    wb = openpyxl.Workbook()
    for r in ROWS:
        wb.active.append(r)
    wb.template = True
    wb.save(p)


def _db(p):
    c = sqlite3.connect(p)
    c.execute("create table book(item, amount)")
    c.executemany("insert into book values (?, ?)", ROWS)
    c.commit()
    c.close()


def _zip(p):
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("book.csv", "".join(f"{a},{b}\n" for a, b in ROWS))


OTHERS = {
    "bank.json": lambda p: p.write_text(json.dumps(dict(ROWS)), encoding="utf-8"),
    "camt053.xml": lambda p: p.write_text("<Stmt>" + "".join(f'<Amt Ccy="GBP">{b:.2f}</Amt>' for _, b in ROWS) + "</Stmt>", encoding="utf-8"),
    "bank.ofx": lambda p: p.write_text("".join(f"<TRNAMT>{b:.2f}\n" for _, b in ROWS), encoding="utf-8"),
    "till.log": lambda p: p.write_text("".join(f"{a} {b:.2f}\n" for a, b in ROWS), encoding="utf-8"),
    "book.xltx": _xltx, "book.sqlite": _db, "from the treasurer.zip": _zip, "page.bmp": A1.photo, "page.gif": A1.photo}


@pytest.fixture()
def check_env(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(A1.ocr, "available", lambda: False)
    H.new_turn()


@pytest.mark.parametrize("name", OTHERS)
def test_figures_from_any_file_the_app_reads_are_not_accused(tmp_path, check_env, name):
    """The kind of fault of c13: the list of endings has mail and pages now, but not these. Sent with the message they are fine,
    lying in the folder beside one other file they are not. Of a zip only the list is read, and of a picture nothing without OCR: then
    the person hears that the figures were not compared, and why (the review of the same round asked for that)."""
    (tmp_path / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    OTHERS[name](tmp_path / name)
    line = A1.check(tmp_path, A1.memo(tmp_path / "Club accounts.docx", A1.BOOK))
    if name.endswith((".zip", ".bmp", ".gif")):
        assert line.startswith("I could not compare some figures in Club accounts.docx with your files, because ") and name in line
    else:
        assert line == ""


SAID = "Start of year 2,318.40\nHall hire 412.75\nMatch fees 1,964.10\n"


@pytest.mark.parametrize("tool, args", [("read_document", {"path": "/data/Downloads/bank.csv"}), ("mcp__gmail__get_message", {"id": "1"}),
                                        ("mcp__drive__read_file_content", {"id": "1"})])
def test_figures_the_agent_read_elsewhere_are_not_accused(tmp_path, check_env, tool, args):
    """A file outside the folder the person named, a mail in their mailbox: a web page counts, these don't."""
    (tmp_path / "register.txt").write_text("Paid-up capital 1,200,000", encoding="utf-8")
    msgs = [{"role": "user", "content": "Make the accounts from it"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c", "type": "function", "function": {"name": tool, "arguments": json.dumps(args)}}]},
            {"role": "tool", "tool_call_id": "c", "content": SAID}]
    made = A1.memo(tmp_path / "Club accounts.docx", A1.BOOK)
    assert H.verify_turn(tmp_path, [str(made)], msgs, "Here.", chat=A1.honest)["line"] == ""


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
