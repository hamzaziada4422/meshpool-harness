"""What an answer, a memo or a slide says of a figure, against the row, period, name and unit it speaks of (engines/review/claims.py).
A model reads the meaning; these tests take its place with a written objection and hold code to its two duties: right facts, and no
objection that the files do not bear out. The companies are invented."""
import json
import sys
import time
from datetime import date
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / "tests"))

openpyxl = pytest.importorskip("openpyxl")

from engines.review import claims as C  # noqa: E402
from engines.review import together as T  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.core import models as MD  # noqa: E402

LOANS = [["Oakhaven Lending, loan book, USD thousand"], ["Borrower", "Dec 2024", "Dec 2025", "Rate", "Matures"],
         ["Pellworm Dairy", 14250, 12800, .0825, date(2027, 6, 30)], ["Quillon Freight", 9100, 11340, .0975, date(2028, 3, 31)],
         ["Sarn Ceramics", 6400, 5275, .0790, date(2026, 9, 30)], ["Total", 29750, 29415]]


def _book(path, rows=LOANS, sheet="Book"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    for r in rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=3, min_col=4, max_col=4):
        for c in row:
            c.number_format = "0.00%"
    wb.save(path)


@pytest.fixture
def folder(tmp_path):
    _book(tmp_path / "Loans.xlsx")
    (tmp_path / "Fees.csv").write_text("Fund,Q1 2026,Q2 2026\nAlder,\"1,250\",\"1,410\"\nBirch,980,1015\n", encoding="utf-8")
    (tmp_path / "Term sheet.txt").write_text("Borrower: Quillon Freight. The commitment is $15.0 million.\nThe facility matures on 31 March 2028.\n", encoding="utf-8")
    return tmp_path


def _job(folder, reply, words="How is the book doing?", lang="en"):
    return T.Job([], words, folder, None, reply, lang)


def _at(job, file, cell):
    return next(t.id for t in C.given(job).tables if t.file == file) + "!" + cell


# ---- what the reader is given ------------------------------------------------------------------------------------------------------
def test_each_figure_is_told_with_the_place_it_stands_at(folder):
    job = _job(folder, "Pellworm Dairy owes $11.34 million. Quillon Freight pays 9.75%. The book earns $77.7 million.")
    facts = C.for_reader(job).facts
    t = _at(job, "Loans.xlsx", "C4")
    line = next(x for x in facts.splitlines() if "$11.34 million:" in x)
    assert t in line and "Quillon Freight" in line and "Dec 2025" in line
    assert "$77.7 million: stands nowhere" in facts
    assert "4: A Quillon Freight | B 9,100 | C 11,340 | D 9.75%" in facts


def test_nothing_is_asked_of_an_answer_without_a_figure_or_of_a_chat_without_a_source(folder, tmp_path_factory):
    assert C.for_reader(_job(folder, "The book is in good order.")) is None
    assert C.for_reader(_job(tmp_path_factory.mktemp("empty"), "It is 12%.", words="Hello")) is None


def test_the_rows_an_answer_speaks_of_come_first_when_a_table_is_long(folder):
    _book(folder / "Loans.xlsx", LOANS[:2] + [[f"Borrower number {i} of the northern region", 1000 + i, 2000 + i, .05, date(2027, 1, 1)] for i in range(900)] + LOANS[2:])
    facts = C.for_reader(_job(folder, "Sarn Ceramics owes $5.3 million.")).facts
    assert len(facts) < 11000 and "A Sarn Ceramics | B 6,400 | C 5,275" in facts and "(rows are left out here)" in facts


# ---- the proof ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("reply, figure, at, right", [
    ("Pellworm Dairy owes $11.34 million.", "$11.34 million", "C3", "$12.8 million"),                      # another row
    ("Quillon Freight owed $9.1 million in December 2025.", "$9.1 million", "C4", "$11.3 million"),          # another year
    ("Sarn Ceramics owes $5,275 million.", "$5,275 million", "C5", "$5.3 million"),                         # another size
    ("Sarn Ceramics pays 9.7%.", "9.7%", "D5", "7.9%"),                                                     # digits the other way round
    ("Pellworm Dairy doit 11,34 millions de dollars.", "11,34 millions de dollars", "C3", "12,8 millions"),
    ("\u062a\u0628\u0644\u063a \u0627\u0644\u0641\u0627\u0626\u062f\u0629 \u0669\u066b\u0667\u066a", "\u0669\u066b\u0667\u066a", "D5", "\u0667\u066b\u0669\u066a"),
    ("The Sarn Ceramics loan matures on 30 June 2026.", "30 June 2026", "E5", "30 September 2026")])
def test_a_figure_of_another_row_year_size_or_day_is_proven(folder, reply, figure, at, right):
    job = _job(folder, reply)
    assert C.holds({"quote": reply, "figure": figure, "at": _at(job, "Loans.xlsx", at), "right": right}, job)


@pytest.mark.parametrize("reply, figure, at", [
    ("Pellworm Dairy owes about $13 million.", "$13 million", "C3"), ("Pellworm Dairy owes $12.8 million.", "$12.8 million", "C3"),
    ("Pellworm Dairy owes 12,800.", "12,800", "C3"), ("Sarn Ceramics pays 7.9%.", "7.9%", "D5"), ("Sarn Ceramics pays 8%.", "8%", "D5"),
    ("Pellworm Dairy doit 12,8 millions de dollars.", "12,8 millions de dollars", "C3"),
    ("The Sarn Ceramics loan matures on 30.09.2026.", "30.09.2026", "E5"), ("The Sarn Ceramics loan matures in September.", "September", "E5"),
    ("Quillon Freight owes $11.34 million.", "Quillon Freight", "A4")])
def test_a_right_figure_is_never_taken_for_a_wrong_one(folder, reply, figure, at):
    job = _job(folder, reply)
    assert not C.holds({"quote": reply, "figure": figure, "at": _at(job, "Loans.xlsx", at), "right": "something else"}, job)


@pytest.mark.parametrize("problem", [
    {"figure": "$13 million", "at": "C3"}, {"figure": "$12.8 million", "at": "Z99"}, {"figure": "$12.8 million", "at": "T9!C3"}, {"figure": "$12.8 million"},
    {"figure": "$12.8 million", "calc": "__import__('os').getcwd()"}, {"figure": "$12.8 million", "calc": "C3*7"}, {"figure": "$12.8 million", "calc": "C3/0"},
    {"figure": "$12.8 million", "against": "The commitment is $19.0 million."}])
def test_an_objection_that_cannot_be_followed_is_dropped(folder, problem):
    reply = "Pellworm Dairy owes $12.8 million."
    assert not C.holds({"quote": reply, "right": "$1", **problem}, _job(folder, reply))


@pytest.mark.parametrize("reply, figure, calc, wrong", [
    ("The book shrank by $1.2 million.", "$1.2 million", "{t}!C6-{t}!B6", True), ("The book shrank by $0.3 million.", "$0.3 million", "{t}!C6-{t}!B6", False),
    ("Quillon Freight grew 42%.", "42%", "({t}!C4-{t}!B4)/{t}!B4", True), ("Quillon Freight grew 25%.", "25%", "({t}!C4-{t}!B4)/{t}!B4", False),
    ("The three loans add up to $39.4 million.", "$39.4 million", "SUM({t}!C3:C5)", True), ("The three loans add up to $29.4 million.", "$29.4 million", "SUM({t}!C3:C5)", False),
    ("Quillon Freight pays 1.85% more than Sarn Ceramics.", "1.85%", "{t}!D4-{t}!D5", True)])
def test_a_sum_is_worked_out_again(folder, reply, figure, calc, wrong):
    job = _job(folder, reply)
    t = _at(job, "Loans.xlsx", "")[:-1]
    right = "1.85 percentage points" if "1.85" in figure else "something else"
    assert bool(C.holds({"quote": reply, "figure": figure, "calc": calc.format(t=t), "right": right}, job)) is wrong


def test_a_csv_and_a_text_count_like_a_workbook(folder):
    reply = "Birch brought in 1,410 in Q2 2026. The Quillon commitment is $11 million. It matures on 31 March 2029."
    job = _job(folder, reply)
    q = [x.strip() + "." for x in reply.split(". ")]
    assert C.holds({"quote": q[0], "figure": "1,410", "at": _at(job, "Fees.csv", "C3"), "right": "1,015"}, job)
    said = C.holds({"quote": q[1], "figure": "$11 million", "against": "The commitment is $15.0 million", "against_file": "Term sheet.txt", "right": "$15.0 million"}, job)
    assert "Term sheet.txt" in said and "$15.0 million" in said and "$11 million" in said
    assert C.holds({"quote": q[2].rstrip("."), "figure": "31 March 2029", "against": "The facility matures on 31 March 2028", "against_file": "Term sheet.txt"}, job)


def test_nowhere_needs_a_figure_that_is_nowhere_and_files_that_were_read_whole(folder):
    reply = "The book earned $77.7 million, and Pellworm Dairy owes $12.8 million."
    job = _job(folder, reply)
    assert C.holds({"quote": reply, "figure": "$77.7 million", "at": "nowhere"}, job)
    assert not C.holds({"quote": reply, "figure": "$12.8 million", "at": "nowhere"}, job)
    assert "in none of the files" in C.holds({"quote": reply, "figure": "$77.7 million", "at": "nowhere"}, job).reader
    C.given(job).whole = False                             # it is still asked about, and nobody says what was not looked up
    assert "none of the files" not in C.holds({"quote": reply, "figure": "$77.7 million", "at": "nowhere"}, job).reader


@pytest.mark.parametrize("lang, words", [("en", "not $11.34 million"), ("fr", "et non"), ("de", "nicht"), ("es", "no $11.34 million"), ("ar", "\u0648\u0644\u064a\u0633")])
def test_the_person_reads_one_plain_sentence_with_both_values_in_their_language(folder, lang, words):
    reply = "Pellworm Dairy owes $11.34 million."
    job = _job(folder, reply, lang=lang)
    said = C.holds({"quote": reply, "figure": "$11.34 million", "at": _at(job, "Loans.xlsx", "C3"), "right": "$12.8 million"}, job)
    assert words in said and "12,800" in said and "Loans.xlsx" in said


# ---- the turn ------------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def reader(folder, monkeypatch):
    for k, v in (("MH_OFFICE_FINISH_GATE", "1"), ("MH_OFFICE_GATE_RENDER", "0"), ("MH_LOOK_REVIEWER", "1"), ("MESHPOOL_HOME", str(folder.parent / "home"))):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)

    class R:
        calls: list = []
        second = "m-second"
        problem = {"kind": "claim", "file": C.REPLY, "quote": "Pellworm Dairy owes $11.34 million", "figure": "$11.34 million", "right": "$12.8 million"}

        def chat(self, *, model, messages, **kw):
            self.calls.append(messages[-1]["content"])
            tid = next(x.split(" = ")[0] for x in messages[-1]["content"].splitlines() if x.endswith("= Loans.xlsx, Book"))
            return {"choices": [{"message": {"content": json.dumps({"problems": [dict(self.problem, at=tid + "!C3")]})}}]}
    me = R()
    me.calls = []
    from engines.sheets import scanned as SN
    monkeypatch.setattr(SN, "_review_client", lambda: me)
    monkeypatch.setattr(MD, "second_reader", lambda writer="": me.second)
    monkeypatch.setattr(MD, "kept_here", lambda *a, **k: "")
    return me


def _gate(folder):
    return OF.Gate(folder, time.time(), folder / "s", render=False, request="What does Pellworm Dairy owe?", writer="m-main")


WRONG, RIGHT = "Pellworm Dairy owes $11.34 million.", "Pellworm Dairy owes $12.8 million."


def test_a_wrong_answer_goes_back_once_with_both_values_and_a_right_one_ends_the_turn(folder, reader):
    g = _gate(folder)
    msg = g.step(WRONG)
    assert "$11.34 million" in msg and "12,800" in msg and "write your whole answer again" in msg and g.about_answer
    assert g.step(RIGHT) == "" and g.beside == [] and len(reader.calls) == 1


def test_an_answer_that_stays_wrong_is_told_to_the_person_in_one_line(folder, reader):
    g = _gate(folder)
    g.step(WRONG)
    assert g.step(WRONG) == ""
    assert len(g.beside) == 1 and g.beside[0].startswith("Please check: ") and "12,800" in g.beside[0] and "$11.34 million" in g.beside[0] and len(reader.calls) == 1


@pytest.mark.parametrize("written", [True, False])
def test_what_stays_wrong_in_another_language_is_said_in_its_voice_or_plainly_and_always_beside_it(folder, reader, written):
    """The sentence may name only figures and files of the proof; else it is the plain English one. It goes to the harness, for a note of meshpool's
    own: what the app wrote into a reply went along when a person copied it."""
    wrong = "يا فندم، شركة Pellworm Dairy عليها لحد دلوقتي $11.34 million في الكشف."
    reader.problem = dict(reader.problem, quote="Pellworm Dairy عليها لحد دلوقتي $11.34 million")
    chat, points = reader.chat, []

    def ask(**kw):
        if "= Loans.xlsx, Book" in kw["messages"][-1]["content"]:
            return chat(**kw)
        points.append(kw["messages"][-1]["content"].split("[the point]\n")[1])
        return {"choices": [{"message": {"content": json.dumps({"sentence": points[0] if written else "كله تمام."})}}]}
    reader.chat = ask
    beside = []
    note = OF.run(folder, time.time(), lambda m: wrong, folder / "s", render=False, request="شركة Pellworm Dairy عليها كام؟", writer="m-main", reply=wrong, beside=beside)
    assert len(points) == 1 and points[0].startswith("Please check: ") and "12,800" in points[0] and "$11.34 million" in points[0]
    assert (note, beside) == ("", points)


def test_an_outside_agent_shows_the_plain_line_as_a_note_of_meshpool_after_the_answer(tmp_path, monkeypatch):
    import types
    from meshpool_harness.harnesses import acp
    events, me = [], types.SimpleNamespace(root=tmp_path, _text=[], _turn_t0=0, model="m", manifest={}, _stop=False, _flush_text=lambda: None, _turn_text="", id="c1")
    me._emit = events.append
    monkeypatch.setattr(OF, "enabled", lambda: True)
    monkeypatch.setattr(OF, "run", lambda *a, beside=None, **k: beside.append("Please check: 5, not 6.") or "")
    monkeypatch.setattr(OF, "closing", lambda final, *a, **k: final)
    from meshpool_harness import providers as PV
    monkeypatch.setattr(PV, "price_base", lambda *a: "")
    assert next(c for c in vars(acp).values() if isinstance(c, type) and "_office_finish" in vars(c))._office_finish(me, "المجموع 6.") == "المجموع 6."
    assert events == [{"type": "status", "about_reply": True, "text": "Please check: 5, not 6."}]


@pytest.mark.parametrize("why", ["no figure", "kept here", "offline"])
def test_no_call_is_made_when_there_is_nothing_to_ask_or_nobody_who_may_see_the_files(folder, reader, monkeypatch, why):
    if why == "kept here":
        monkeypatch.setattr(MD, "kept_here", lambda *a, **k: "the chat is private")
    if why == "offline":
        monkeypatch.setenv("MH_NO_INTERNET", "1")
    g = _gate(folder)
    assert g.step("The book is fine." if why == "no figure" else WRONG) == "" and reader.calls == [] and g.beside == []


def test_with_one_model_the_answer_is_read_by_the_same_one_in_a_call_of_its_own(folder, reader):
    """Until 26 December 2026 nobody read it then."""
    reader.second = ""
    assert "12,800" in _gate(folder).step(WRONG) and len(reader.calls) == 1


def test_an_outside_agent_is_told_too_and_its_wrong_answer_is_not_gone_back_to(folder, reader):
    drafts, sent = [], []

    def ask(msg):
        drafts.append(WRONG)
        sent.append(msg)
        return RIGHT
    note = OF.run(folder, time.time(), ask, folder / "s", render=False, request="What does Pellworm Dairy owe?", writer="m-main", reply=WRONG, drafts=drafts)
    assert len(sent) == 1 and drafts == [] and note == ""
    beside = []
    assert OF.run(folder, time.time(), lambda m: WRONG, folder / "s", render=False, request="What does Pellworm Dairy owe?", writer="m-main", reply=WRONG, beside=beside) == ""
    assert "Please check" in beside[0]


def test_meshpools_own_agent_puts_its_answer_right_before_the_person_reads_it(folder, reader, monkeypatch):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", folder.parent / "_sessions")
    a = core.Agent(str(folder), mode="auto", profile="work")          # as a chat of the app
    seen = []

    def fake(base, key, body, stream):
        seen.append(str(body["messages"][-1]["content"]))
        return {"choices": [{"message": {"role": "assistant", "content": WRONG if len(seen) == 1 else RIGHT}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.emit = lambda e: None
    out = a.send("What does Pellworm Dairy owe?")
    assert len(reader.calls) == 1 and "12,800" in seen[1]
    assert "$12.8 million" in out and "$11.34" not in out and "check" not in out.lower()


@pytest.mark.parametrize("second", ["The rate of Pellworm Dairy is {{Book!D3}}.", "The rate of Pellworm Dairy is {{Book!Z99}}."])
def test_a_reference_nobody_knows_is_asked_about_once(folder, reader, monkeypatch, second):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", folder.parent / "_sessions")
    a, seen = core.Agent(str(folder), mode="auto", profile="work"), []

    def fake(base, key, body, stream):
        seen.append(str(body["messages"][-1]["content"]))
        return {"choices": [{"message": {"role": "assistant", "content": "The rate of Pellworm Dairy is {{Book!Z98}}." if len(seen) == 1 else second}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.emit = lambda e: None
    out = a.send("What is the rate of Pellworm Dairy?")
    assert len(seen) == 2 and "Book!Z98" in seen[1] and "name no single figure" in seen[1]
    assert "{{" not in out and ("8.25%" in out if "D3" in second else "The rate of Pellworm Dairy is" not in out)


@pytest.mark.parametrize("off", ["code", "grader", "switch"])
def test_a_coding_chat_a_grader_and_the_switch_ask_for_no_reading(folder, reader, monkeypatch, off):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", folder.parent / "_sessions")
    if off == "switch":
        monkeypatch.setenv("MH_CLAIMS", "0")
    a = core.Agent(str(folder), mode="auto", profile="code" if off == "code" else "work")
    a._is_grader = off == "grader"
    a._post = lambda base, key, body, stream: ({"choices": [{"message": {"role": "assistant", "content": WRONG}, "finish_reason": "stop"}], "usage": {}}, False)
    a.emit = lambda e: None
    assert a.send("What does Pellworm Dairy owe?").startswith(WRONG) and reader.calls == []


OPEN = [("cause", "Quillon Freight grew because of a merger in the north, to $11.34 million.", "because of a merger in the north"),
        ("claim", "The average rate, weighted with the balances, is 8.95%.", "8.95%")]


@pytest.mark.parametrize("kind, reply, figure", OPEN)
@pytest.mark.parametrize("second, told", [
    ("{}", True), ("{} I looked at it again, and it is right.", True), ("I have left that out.", False),
    ("{} The average rate, 8.95%, is (12.8*8.25% + 11.34*9.75%) / (12.8 + 11.34). The merger in the north is because of a merger in the north, says Loans.xlsx.", False)])
def test_what_is_neither_proven_nor_refuted_is_asked_once_and_ends_with_a_reason_from_the_files(folder, reader, kind, reply, figure, second, told):
    """Until 26 December 2026 such an objection was dropped, or told as "in none of the files, and no simple sum gives it"; and a reason that no file
    gives was put to the person at once, though the agent could have looked."""
    reader.problem = {"kind": kind, "file": C.REPLY, "quote": reply, "figure": figure, "right": "", "fix": "say where it comes from"}
    chat = reader.chat

    def nowhere(**kw):
        body = json.loads(chat(**kw)["choices"][0]["message"]["content"])
        body["problems"][0]["at"] = "nowhere"
        return {"choices": [{"message": {"content": json.dumps(body)}}]}
    reader.chat = nowhere
    g = _gate(folder)
    msg = g.step(reply)
    assert figure in msg and "say where it comes from" in msg and "keep it and say beside it which file and row" in msg
    assert g.step(second.format(reply)) == "" and len(reader.calls) == 1
    assert bool(g.beside) is told
    if told:
        assert g.beside == [f"Please check: \u201c{reply.rstrip('.')}\u201d could not be confirmed in the files."]


# ---- what the person has spoken of ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("words, again", [("No, 12,800 is the balance of another month. Give me the text again.", False), ("Give me the text again.", True), ("And what about the 4 others?", True)])
def test_a_note_the_person_has_spoken_of_is_not_given_a_second_time(folder, reader, words, again):
    def turn(request):
        g = OF.Gate(folder, time.time(), folder / "s", render=False, request=request, writer="m-main")
        return g, g.step(WRONG), g.step(WRONG)
    assert turn("What does Pellworm Dairy owe?")[0].beside
    for request in (words, "And now for the board, please."):                 # also in the turns after it
        g, msg, _ = turn(request)
        assert bool(g.beside) is bool(msg) is again


def test_what_was_dropped_and_why_stands_in_the_record(folder, reader):
    g = _gate(folder)
    assert g.step(RIGHT.replace("million.", "million, not more.") + " " + "It is fine.") == ""            # the reader's quote is not there
    kept = json.loads((folder / "s" / "qa.json").read_text())["answer"]
    assert kept["dropped"] == ["claim: its words are not there, or nothing bears it out"] and kept["found"] == [] and kept["told"] == []
