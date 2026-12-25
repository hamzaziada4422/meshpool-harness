"""The job sheet (engines/review/job.py): what was asked for, read once by a model, checked by code, kept for the chat. The fallback without a
model is measured at its true level, and may get better only by reading numbers and units more generally."""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP), str(APP.parent / "testkit")]
from engines.review import asks as K  # noqa: E402
from engines.review import job as J  # noqa: E402
from engines.review import together as T  # noqa: E402

BRIEF = """Assignment: Harbour Cold Storage
Please prepare the following for the investment committee.
Deliverables
Investment memo (up to 4 pages)
Short presentation, 6 slides at most
Excel model
Tasks
Compare the rent per pallet with three peers.
Show what happens when the largest tenant leaves.
Loan terms
Interest rate: 8.5%
Should we lend the 40m term loan?
"""


def says(*answers):
    """A reader with its answers written down. What it was asked is in .seen."""
    left = list(answers)

    def ask(system, user):
        ask.seen.append((system, user))
        a = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(a, Exception):
            raise a
        return a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)
    ask.seen = []
    return ask


def file(kind, what, quote, *limits, source="message", **more):
    return {"kind": kind, "what": what, "quote": quote, "source": source, "limits": [
        {"n": n, "unit": u, "quote": q, "source": s, "hard": True, "most": True, "outside": ""} for n, u, q, s in limits], **more}


def attach(msg, *files):
    return msg + f"\n\nAttached files (in meshpool's attachments for this chat): {', '.join(map(str, files))}"


def brief(tmp_path, text=BRIEF, name="brief.txt"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_the_fallback_reads_numbers_and_units_and_no_more_than_that():
    import ways_to_ask as W
    lengths = [t for t, kind, want in W.LENGTHS if next((a.n for a in K.read(t) if a.kind == kind and a.n), None) != want]
    lost = [d for d in W.DECISIONS if not T.decisions("Latest message:\n" + d)]
    assert len(lengths) == 3 and len(lost) == 6        # what the reader is for. Never made better by a phrase of that list


# ---------------------------------------------------------------- the reader
def test_a_brief_becomes_one_record_and_the_message_wins(tmp_path):
    f = brief(tmp_path)
    ask = says({"files": [file("document", "investment memo", "Investment memo", (4, "page", "up to 4 pages", "brief.txt"), (2, "page", "memo of two pages", "message"), source="brief.txt"),
                          file("deck", "presentation", "Short presentation", (6, "slide", "6 slides at most", "brief.txt"), source="brief.txt"),
                          file("workbook", "model", "Excel model", source="brief.txt")],
                "decisions": [{"question": "Lend the 40m term loan to Harbour Cold Storage?", "options": ["lend", "decline"], "quote": "Should we lend the 40m term loan?", "source": "brief.txt"}],
                "tasks": [{"what": "Compare the rent per pallet with three peers", "quote": "Compare the rent per pallet with three peers", "source": "brief.txt"}],
                "terms": [{"what": "interest rate", "value": "8.5%", "quote": "Interest rate: 8.5%", "source": "brief.txt"}], "work": True})
    s = J.read_request(attach("Do this please, but a memo of two pages", f), tmp_path, ask)
    assert s["from"] == "model" and [x["kind"] for x in s["files"]] == ["document", "deck", "workbook"]
    memo = J.limit(s, "document")
    assert (memo.n, memo.unit, memo.source) == (2, "page", "") and J.limit(s, "deck").n == 6 and J.limit(s, "workbook") is None
    assert any("4 pages" in d["what"] and "the message says 2" in d["why"] for d in s["dropped"])
    assert s["decisions"][0]["id"] == "d1" and s["terms"][0]["value"] == "8.5%" and s["tasks"]
    assert "8.5%" in ask.seen[0][1] and len(ask.seen) == 1


def test_a_quote_that_is_nowhere_takes_its_line_with_it(tmp_path):
    ask = says({"files": [file("document", "note", "a note", (3, "page", "at most three pages", "message")), file("deck", "board deck", "a board deck of 20 slides", (20, "slide", "20 slides", "message"))],
                "decisions": [{"question": "Sell the plant?", "options": [], "quote": "Should we sell the plant?", "source": "message"}], "tasks": [], "terms": []})
    s = J.read_request("Write a note on the plant, at most three pages", tmp_path, ask)
    assert [f["what"] for f in s["files"]] == ["note"] and not s["decisions"] and J.limit(s, "deck") is None


def test_a_number_that_is_not_in_its_quote_is_no_limit(tmp_path):
    ask = says({"files": [file("document", "note", "a note", (5, "page", "at most 3 pages", "message"))]})
    s = J.read_request("Write a note, at most 3 pages", tmp_path, ask)
    assert len(s["files"]) == 1 and s["files"][0]["limit"] is None


@pytest.mark.parametrize("bad", ["I cannot do that", "{\"files\": [", "[]", "{}", TimeoutError("slow"), "null"])
def test_without_a_usable_answer_code_reads_the_request(tmp_path, bad):
    s = J.read_request("A credit memo of at most 3 pages and a deck of 5 slides", tmp_path, says(bad))
    assert s["from"] == "code" and J.limit(s, "document").n == 3 and J.limit(s, "deck").n == 5


def test_an_answer_with_words_and_fences_round_it_is_read(tmp_path):
    ask = says("Here it is {as asked}:\n```json\n" + json.dumps({"files": [file("deck", "deck", "a deck")]}) + "\n```")
    assert J.read_request("Make a deck", tmp_path, ask)["from"] == "model"


def test_two_limits_of_one_attachment_the_shorter_holds(tmp_path):
    f = brief(tmp_path, "Submit a paper of 5 pages.\nFormat\nThe paper is limited to 3 pages.\n")
    ask = says({"files": [file("document", "paper", "a paper", (5, "page", "a paper of 5 pages", "brief.txt"), (3, "page", "limited to 3 pages", "brief.txt"), source="brief.txt")]})
    s = J.read_request(attach("Do the assignment", f), tmp_path, ask)
    assert J.limit(s, "document").n == 3 and any("5 pages" in d["what"] for d in s["dropped"])


def test_in_one_message_the_last_word_holds(tmp_path):
    msg = "Two pages on Acme. No wait, make that three pages."
    ask = says({"files": [file("document", "paper on Acme", "on Acme", (2, "page", "Two pages", "message"), (3, "page", "three pages", "message"))]})
    assert J.limit(J.read_request(msg, tmp_path, ask), "document").n == 3


def test_pages_and_words_hold_together(tmp_path):
    ask = says({"files": [file("document", "note", "note", (2, "page", "two pages", "message"), (800, "word", "800 words", "message"))]})
    s = J.read_request("A note: two pages, 800 words at most", tmp_path, ask)
    assert J.limit(s, "document").unit == "page" and s["files"][0]["also"][0]["n"] == 800 and not s["dropped"]


@pytest.mark.parametrize("text,quote", [
    ("Investment\nmemo, no more\nthan two   pages", "Investment memo, no more than two pages"),
    ("\u2022 Investment memo\n\u2022 Length: 2 pages", "Investment memo ... Length: 2 pages"),
    ("| File | Length |\n|---|---|\n| Investment memo | 2 pages |", "Investment memo ... 2 pages"),
    ("The investment memo[^3] must not exceed\u00b2 2 pages", "The investment memo must not exceed 2 pages"),
    ("The invest-\nment memo: 2\u00a0pages", "The investment memo: 2 pages"),
    ("lnvestment rnemo for the credit committee, 2 pages in total", "Investment memo for the credit committee, 2 pages in total"),   # a scan
    ("\u0645\u0630\u0643\u0651\u0631\u0629 \u0645\u0646 \u0662 \u0635\u0641\u062d\u0627\u062a", "\u0645\u0630\u0643\u0631\u0629 \u0645\u0646 2 \u0635\u0641\u062d\u0627\u062a"),
    ("Une note de synth\u00e8se de 2 pages", "Une note de synthese de 2 pages"),
])
def test_a_quote_survives_the_way_a_file_is_set(text, quote):
    assert J._where(quote, J._flat(text)) >= 0


@pytest.mark.parametrize("text,quote", [
    ("Investment memo for the credit committee, 2 pages in total", "Investment memo for the credit committee, 3 pages in total"),
    ("A memo", "A deck"), ("Length: 2 pages ... memo", ""), ("abc", "a"),
])
def test_other_words_and_other_digits_are_no_quote(text, quote):
    assert J._where(quote, J._flat(text)) == -1


@pytest.mark.parametrize("msg,quote,n", [
    ("\u0645\u0630\u0643\u0631\u0629 \u0627\u0626\u062a\u0645\u0627\u0646 \u0645\u0646 \u0635\u0641\u062d\u062a\u064a\u0646 \u0644\u0644\u062c\u0646\u0629", "\u0645\u0630\u0643\u0631\u0629 \u0627\u0626\u062a\u0645\u0627\u0646 \u0645\u0646 \u0635\u0641\u062d\u062a\u064a\u0646", 2),
    ("Une note de cr\u00e9dit, trois pages au plus", "trois pages au plus", 3),
])
def test_arabic_and_french_requests(tmp_path, msg, quote, n):
    ask = says({"files": [file("document", "note", quote, (n, "page", quote, "message"), lang="ar")]})
    s = J.read_request(msg, tmp_path, ask)
    assert s["from"] == "model" and J.limit(s, "document").n == n
    assert J.limit(J.read_request(msg, tmp_path), "document").n == n          # and without a reader


# ---------------------------------------------------------------- a chat of several messages
def test_a_limit_that_changes_halfway(tmp_path):
    chat = tmp_path / "chat"
    f = brief(tmp_path)
    first = says({"files": [file("document", "investment memo", "Investment memo", (4, "page", "up to 4 pages", "brief.txt"), source="brief.txt"),
                            file("deck", "presentation", "Short presentation", (6, "slide", "6 slides at most", "brief.txt"), source="brief.txt")]})
    msgs = [attach("Do the attached", f)]
    n = J.begin(chat, msgs, tmp_path, first)
    assert "at most 4 pages (brief.txt)" in n and n.startswith("\n\n\u200b[meshpool] ")
    s = J.load(chat)
    s["files"][1].update(path="Deck.pptx", state="made")
    J.save(chat, s)
    again = says({"files": [{**file("deck", "presentation", "2 slides", (2, "slide", "max 2 slides", "message")), "id": "f2"}]})
    n = J.begin(chat, [*msgs, "it says max 2 slides"], tmp_path, again)
    s = J.load(chat)
    assert J.limit(s, "deck").n == 2 and J.limit(s, "document").n == 4 and s["files"][1]["state"] == "stale" and len(s["files"]) == 2
    assert "f2: presentation" in again.seen[0][0] and "Harbour" not in again.seen[0][1]            # only the new message is read again
    assert "the message says 2 slides" in n and "How to work from it" not in n


def test_an_earlier_message_of_a_chat_without_a_sheet_counts_less(tmp_path):
    msgs = ["A deck of 12 slides on Acme", "2 slides max!!"]
    s = J.read_request(J.words_of(msgs), tmp_path)
    assert J.limit(s, "deck").n == 2 and len(s["files"]) == 1


def test_what_the_person_takes_back_is_dropped(tmp_path):
    chat = tmp_path / "chat"
    J.begin(chat, ["A memo and a deck on Acme"], tmp_path, says({"files": [file("document", "memo", "A memo"), file("deck", "deck", "a deck")]}))
    J.begin(chat, ["A memo and a deck on Acme", "forget the deck"], tmp_path, says({"files": [{**file("deck", "deck", "forget the deck"), "id": "f2", "drop": True}]}))
    s = J.load(chat)
    assert s["files"][1]["state"] == "dropped" and "deck" not in J.told(J.missing(s, tmp_path)).lower() and s["dropped"][0]["why"] == "the person took it back"


def test_a_settled_decision_stays_settled_until_its_question_changes(tmp_path):
    chat = tmp_path / "chat"
    d = {"question": "Buy the shares of Acme?", "options": ["buy", "hold"], "quote": "should we buy Acme", "source": "message"}
    J.begin(chat, ["A memo: should we buy Acme"], tmp_path, says({"files": [file("document", "memo", "A memo")], "decisions": [d]}))
    J.answer(chat, "d1", "Hold until the refinancing is signed", ["Debt is 5x"], "Loses 60%", ["Refinancing"])
    with pytest.raises(ValueError, match="d1: Buy the shares"):
        J.answer(chat, "d7", "Hold")
    J.begin(chat, ["A memo: should we buy Acme", "make the memo shorter"], tmp_path, says({"files": [], "decisions": []}))
    assert J.load(chat)["decisions"][0]["answer"].startswith("Hold")
    J.begin(chat, ["x", "should we buy Acme's bonds instead"], tmp_path, says({"decisions": [{**d, "id": "d1", "question": "Buy the 2030 bonds of Acme instead of anything else?", "quote": "should we buy Acme's bonds instead"}]}))
    assert J.load(chat)["decisions"][0]["answer"] == ""


def test_a_slow_reader_holds_nobody_up_and_its_answer_is_still_used(tmp_path):
    chat, go = tmp_path / "chat", threading.Event()

    def slow(system, user):
        go.wait(10)
        return json.dumps({"files": [file("document", "teaser", "teaser", (2, "page", "2 pages", "message"))], "decisions": [{"question": "Which bid do we take?", "quote": "which bid", "source": "message", "options": []}]})
    t0 = time.monotonic()
    n = J.begin(chat, ["A teaser of 2 pages, and which bid"], tmp_path, slow, wait=0.1)
    assert time.monotonic() - t0 < 5 and "at most" in n and J.load(chat)["from"] == "code"
    J.update(chat, lambda s: s["files"][0].update(path="Teaser.docx", state="made"))
    go.set()
    for _ in range(100):
        if J.load(chat)["from"] == "model":
            break
        time.sleep(0.05)
    s = J.load(chat)
    assert s["decisions"] and s["files"][0]["path"] == "Teaser.docx"


def test_two_turns_at_once_lose_nothing(tmp_path):
    chat = tmp_path / "chat"
    J.save(chat, J._new())

    def add(i):
        J.update(chat, lambda s: s["assumed"].append({"what": str(i), "value": "", "why": ""}))
    ts = [threading.Thread(target=add, args=(i,)) for i in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(J.load(chat)["assumed"]) == 20


# ---------------------------------------------------------------- small requests
@pytest.mark.parametrize("msg", ["fix this sentence", "Fix this sentence: the bank have lent 4m.", "thanks", "What is EBITDA?", "translate this into French", "\u0634\u0643\u0631\u0627", "make the title blue", ""])
def test_a_small_request_makes_no_record_and_no_call(tmp_path, msg):
    ask = says({"files": []})
    assert J.begin(tmp_path / "chat", [msg], tmp_path, ask) == "" and not ask.seen and not (tmp_path / "chat").exists()


@pytest.mark.parametrize("msg", ["Make a deck on Acme", "Prepare a teaser for the sale", "Put together the pack for Monday's committee", "Work out the return and tell me if we should buy", "Two sides of A4 on the bond please", "R\u00e9dige une note de cr\u00e9dit sur Acme", "\u0645\u0630\u0643\u0631\u0629 \u0645\u0646 \u0635\u0641\u062d\u062a\u064a\u0646"])
def test_real_work_is_not_small(tmp_path, msg):
    assert not J.small(msg, tmp_path)


def test_a_thank_you_in_a_chat_with_a_sheet_is_not_about_the_work(tmp_path):
    chat = tmp_path / "chat"
    J.begin(chat, ["A memo and a deck on Acme"], tmp_path, says({"files": [file("document", "memo", "A memo"), file("deck", "deck", "a deck")]}))
    ask = says({})
    assert J.begin(chat, ["A memo and a deck on Acme", "thanks"], tmp_path, ask) == "" and not ask.seen and J.load(chat)["now"] is False


# ---------------------------------------------------------------- what is missing
def doc(p, *lines):
    from docx import Document
    d = Document()
    for x in lines:
        d.add_paragraph(x)
    d.save(p)


def deck(p, *titles):
    from pptx import Presentation
    prs = Presentation()
    for t in titles:
        prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = t
    prs.save(p)


def sheet(tmp_path, **more):
    words = "A credit memo, a deck of 2 slides and a model on Acme. Should we lend to Acme?"
    got = {"files": [file("document", "credit memo", "A credit memo"), file("deck", "deck", "a deck", (2, "slide", "2 slides", "message")), file("workbook", "model", "a model")],
           "decisions": [{"question": "Lend to Acme?", "options": ["lend", "decline"], "quote": "Should we lend to Acme?", "source": "message"}], **more}
    return J.read_request(words, tmp_path, says(got))


def test_files_that_are_not_made_too_long_or_silent_are_named(tmp_path):
    s = sheet(tmp_path)
    rules = [(m["rule"], m.get("id")) for m in J.missing(s, tmp_path)]
    assert rules == [("asked:file", "f3"), ("asked:file", "f1"), ("asked:file", "f2"), ("asked:decision", "d1")]      # the model first
    deck(tmp_path / "Acme.pptx", "One", "Two", "Three")
    doc(tmp_path / "Acme credit memo.docx", "Acme makes pumps.")
    got = {m["rule"]: m for m in J.missing(s, tmp_path) if m["rule"] != "asked:file"}
    assert "3 slides" in got["asked:length"]["message"] and "at most 2 slides" in got["asked:length"]["message"] and got["asked:decision"]["sure"]
    s["decisions"][0]["answer"] = "Decline the loan"
    assert any("no file says so" in m["message"] for m in J.missing(s, tmp_path))
    doc(tmp_path / "Acme credit memo.docx", "Decline the loan to Acme.")
    left = J.missing(s, tmp_path)
    assert {m["rule"] for m in left} == {"asked:file", "asked:length"} and s["files"][0]["path"] == "Acme credit memo.docx"
    told = J.told(left)
    assert told.startswith("Not finished:") and "Model was not made." in told and "3 slides" in told and "settle" not in told


def test_the_persons_own_file_and_a_backup_deck_are_not_what_was_asked_for(tmp_path):
    given = tmp_path / "Old memo.docx"
    doc(given, "old")
    s = sheet(tmp_path)
    s["given"] = {given.name: given.stat().st_mtime}
    deck(tmp_path / "Backup deck.pptx", "One")
    assert [m["id"] for m in J.missing(s, tmp_path) if m["rule"] == "asked:file"] == ["f3", "f1", "f2"]


def test_what_a_limit_does_not_count_is_left_out(tmp_path):
    s = sheet(tmp_path)
    s["files"][1]["outside"] = "the cover"
    deck(tmp_path / "Acme.pptx", "Cover", "Two", "Three")
    assert not [m for m in J.missing(s, tmp_path) if m["rule"] == "asked:length"]


def test_the_limit_of_the_right_document(tmp_path):
    ask = says({"files": [file("document", "investment memo", "a memo", (2, "page", "2 pages", "message")), file("document", "cover letter", "a letter", (1, "page", "one page", "message"))]})
    s = J.read_request("a memo of 2 pages and a letter of one page", tmp_path, ask)
    assert J.limit(s, "document", "Cover letter").n == 1 and J.limit(s, "document", "Acme investment memo").n == 2
    assert J.limit(s, "document", "Minutes") is None and J.limit(s, "document", "Memo appendix") is None


def test_in_arabic_the_person_is_told_in_arabic(tmp_path):
    assert "\u0644\u0645 \u064a\u0643\u062a\u0645\u0644" in J.told(J.missing(sheet(tmp_path), tmp_path), "ar")


def test_a_brief_in_a_word_table_and_one_in_an_email(tmp_path):
    from docx import Document
    d = Document()
    d.add_paragraph("Deliverables")
    t = d.add_table(2, 2)
    for i, (a, b) in enumerate([("Investment memo", "max. 2 pages"), ("Pitch", "5 slides")]):
        t.cell(i, 0).text, t.cell(i, 1).text = a, b
    d.save(tmp_path / "Brief.docx")
    (tmp_path / "ask.eml").write_text("From: a@example.com\nTo: b@example.com\nSubject: Monday\n\nPlease prepare a board note, one page.\n", encoding="utf-8")
    ask = says({"files": [file("document", "investment memo", "Investment memo ... max. 2 pages", (2, "page", "Investment memo ... max. 2 pages", "Brief.docx"), source="Brief.docx"),
                          file("deck", "pitch", "Pitch", (5, "slide", "Pitch ... 5 slides", "brief"), source="brief"),
                          file("document", "board note", "a board note", (1, "page", "one page", "ask.eml"), source="ask.eml")]})
    s = J.read_request(attach("See both", tmp_path / "Brief.docx", tmp_path / "ask.eml"), tmp_path, ask)
    assert [(f["what"], f["limit"], f["source"]) for f in s["files"]] == [("investment memo", 2, "Brief.docx"), ("pitch", 5, "Brief.docx"), ("board note", 1, "ask.eml")]


def test_a_scanned_brief_is_read_for_the_reader_only(tmp_path, monkeypatch):
    from PIL import Image

    from meshpool_harness import docread
    Image.new("RGB", (600, 800), "white").save(tmp_path / "scan.pdf")
    modes = []
    monkeypatch.setattr(docread, "extract", lambda p, max_chars=0, ocr="", **k: modes.append(ocr) or ("lnvestment memo for the credit committee, at most 2 pages" if ocr == "auto" else "Page 1"))
    ask = says({"files": [file("document", "memo", "Investment memo for the credit committee, at most 2 pages", (2, "page", "Investment memo for the credit committee, at most 2 pages", "scan.pdf"), source="scan.pdf")]})
    s = J.read_request(attach("Do this", tmp_path / "scan.pdf"), tmp_path, ask)
    assert J.limit(s, "document").n == 2 and "auto" in modes
    modes.clear()
    J.read_request(attach("Do this", tmp_path / "scan.pdf"), tmp_path)
    assert "auto" not in modes                                         # nobody waits for it without a reader


def test_an_agent_can_be_the_reader(tmp_path, capsys):
    import read_requests as R
    more = tmp_path / "more.jsonl"
    more.write_text(json.dumps({"id": "w1", "text": "Do the attached", "files": {"brief.txt": "Board paper, 3 pages at most"}, "want": [{"kind": "document", "n": 3}]}) + "\n", encoding="utf-8")
    assert R.main("prompts", str(tmp_path / "out"), str(more)) == 0
    assert "Board paper, 3 pages at most" in (tmp_path / "out" / "w1.txt").read_text() and len(list((tmp_path / "out").glob("*.txt"))) == 44
    (tmp_path / "out" / "w1.json").write_text(json.dumps({"files": [file("document", "board paper", "Board paper", (3, "page", "3 pages at most", "brief.txt"), source="brief.txt")]}))
    assert R.main("score", str(tmp_path / "out"), str(more)) == 1
    said = capsys.readouterr().out
    assert "w1" not in said and "c11" in said and "43 of 44 requests without an answer" in said


def test_a_term_that_changes_is_known_by_its_number_and_marks_what_is_made(tmp_path):
    s = {**J._new(), "files": [{"id": "f1", "kind": "document", "what": "memo", "state": "made", "path": "Memo.docx", "source": "message", "quote": "a memo"},
                               {"id": "f2", "kind": "workbook", "what": "model", "state": "asked", "path": "", "source": "message", "quote": "a model"}],
         "terms": [{"id": "k1", "what": "growth", "value": "3%", "quote": "3%", "source": "Brief.docx"}]}

    def term(value, quote, **more):
        return says({"terms": [{"id": "k1", "what": "growth from 2027 on", "value": value, "quote": quote, "source": "message", **more}]})
    got = J.read_request("Take 4% growth", tmp_path, term("4%", "4% growth"), s)
    assert [(t["id"], t["value"]) for t in got["terms"]] == [("k1", "4%")] and [f["state"] for f in got["files"]] == ["stale", "asked"]
    more = J.read_request("No, 5% growth", tmp_path, term("5%", "5% growth"), got)
    assert more["files"][0]["behind"] == {"k1": "growth from 2027 on: 5%"}                                  # said once, with the last word
    same = J.read_request("Yes, 3% growth", tmp_path, term("3%", "3% growth"), s)
    assert same["files"][0]["state"] == "made"                                              # nothing changed
    none = J.read_request("Forget the tax", tmp_path, says({"terms": [{"id": "k9", "what": "tax", "value": "none", "drop": True, "quote": "Forget the tax", "source": "message"}]}), s)
    assert none["files"][0]["state"] == "made" and len(none["terms"]) == 1
