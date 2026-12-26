"""The job sheet (engines/review/job.py): what was asked for, read once by a model, checked by code, kept for the chat. The fallback without a
model is measured at its true level, and may get better only by reading numbers and units more generally."""
from __future__ import annotations

import json
import os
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


def says(*answers, answered=(), found=(), waits=""):
    """A reader with its answers written down. What it was asked is in .seen, and the texts it looked for answers in are in .looked."""
    answered = list(answered)
    left = list(answers)

    def ask(system, user):
        if system == J.ANSWERED:                                       # the second question, at the end of a turn: which decisions and files the work holds after all, and whether the agent waits
            ask.looked.append(user)
            return json.dumps({"answers": answered, "files": list(found), "waits": waits}, ensure_ascii=False)
        ask.seen.append((system, user))
        a = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(a, Exception):
            raise a
        return a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)
    ask.seen, ask.looked = [], []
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
    assert len(lengths) == 6 and len(lost) == 6        # what the reader is for. Never made better by a phrase of that list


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


@pytest.mark.parametrize("words,n,unit", [("1.200 W\u00f6rter", 1200, "word"), ("2k words", 2000, "word"), ("1\u00bd pages", 1.5, "page"), ("4 slides and 1 cover", 5, "slide"), ("2 pages for each of the 3 funds", 6, "page"), ("under 15 pages", 14, "page"), ("two (2) pages", 2, "page"), ("a couple of pages", 2, "page")])
def test_the_reader_says_what_number_the_words_give(tmp_path, words, n, unit):
    """Code compared the digits, and a limit written any other way was lost."""
    s = J.read_request(f"Write a note on Acme, {words}", tmp_path, says({"files": [file("document", "note", "a note on Acme", (n, unit, words, "message"))]}))
    assert (s["files"][0]["limit"], s["files"][0]["unit"], s["files"][0]["limit_quote"]) == (n, unit, words)
    s = J.read_request("Write a note on Acme", tmp_path, says({"files": [file("document", "note", "a note on Acme", (n, unit, words, "message"))]}))
    assert s["files"][0]["limit"] is None              # the words have to be there


@pytest.mark.parametrize("words,n,unit", [("at most 3 pages", 5, "page"), ("2 slides", 12, "slide"), ("1,500 words", 150, "word"), ("One sheet of A4, printed both sides", 2, "page"),
                                          ("1 title, 3 on trading, 1 on covenants, 1 on asks", 6, "slide"), ("a two-page memo on the 2025 accounts", 2, "page"), ("2 pages", 2, "page")])
def test_a_number_whose_words_have_other_digits_stands_and_is_told_with_them(tmp_path, words, n, unit):
    """It was dropped as a slip of the reader, and so were lengths that were read well. The meaning is the reader's to say; the person sees their own words beside the number."""
    s = J.read_request(f"Write a note on Acme, {words}", tmp_path, says({"files": [file("document", "note", "a note on Acme", (n, unit, words, "message"))]}))
    f = s["files"][0]
    assert f["limit"] == n and not f["unclear"]
    assert (f"(\u201c{words}\u201d)." in J.long_("Note.docx", (999, J.limit_of(f)))) == (words != "2 pages")


@pytest.mark.parametrize("below,most,said,lang", [(True, 14, "asks for under 15 pages", "en"), (False, 15, "asks for at most 15 pages", "en"), (True, 14, "moins de 15", "fr")])
def test_whether_the_number_itself_is_allowed(tmp_path, below, most, said, lang):
    line = file("document", "note", "a note on Acme", (15, "page", "15 pages", "message"))
    line["limits"][0]["below"] = below
    s = J.read_request("Write a note on Acme of 15 pages", tmp_path, says({"files": [line]}))
    a = J.limit(s, "document")
    assert a.most_of() == most and a.under(15) is not below and a.under(14)
    pages(tmp_path / "Note on Acme.docx", 16)
    assert said in J.told(J.missing(s, tmp_path, "Done."), lang)


def test_a_newer_length_replaces_the_older_one_also_when_nobody_knows_its_number(tmp_path):
    chat, first, then = tmp_path / "chat", "A paper on liquidity, 15 pages at most", "the board wants it as long as last year's"
    J.begin(chat, [first], tmp_path, says({"files": [file("document", "paper on liquidity", "A paper on liquidity", (15, "page", "15 pages at most", "message"))]}))
    J.begin(chat, [first, then], tmp_path, says({"files": [{**file("document", "", then, (None, "", "as long as last year's", "message")), "id": "f1"}]}))
    s = J.load(chat)
    assert s["files"][0]["limit"] is None and J.limit(s, "document") is None and "as long as last year's" in J.note(s, True) and "15 pages" in J.note(s, True).split("No longer holds:")[1]
    pages(tmp_path / "Paper on liquidity.docx", 16)
    left = J.missing(s, tmp_path, "Done.")
    assert [m["rule"] for m in left] == ["asked:unclear"] and not left[0]["back"] and "as long as last year's" in J.told(left) and "15" not in J.told(left)
    J.begin(chat, [first, then, "10 pages then"], tmp_path, says({"files": [{**file("document", "", "10 pages then", (10, "page", "10 pages", "message")), "id": "f1"}]}))
    assert [m["rule"] for m in J.missing(J.load(chat), tmp_path, "Done.")] == ["asked:length"]


def test_a_figure_the_reader_wrote_another_way_is_kept_in_the_persons_words(tmp_path):
    s = J.read_request("Model on Acme, growth of eight per cent and an exit at 7x", tmp_path, says({"files": [file("workbook", "model", "Model on Acme")], "terms": [
        {"what": "growth", "value": "8%", "quote": "growth of eight per cent", "source": "message"}, {"what": "exit", "value": "9x", "quote": "an exit at 7x", "source": "message"}]}))
    assert [t["value"] for t in s["terms"]] == ["growth of eight per cent", "an exit at 7x"]


def test_slides_are_counted_from_the_slide_list(tmp_path):
    """A slide that was taken out leaves its part in the file. It was tested on core._slide_count_miss, which is gone."""
    from pptx import Presentation
    deck(tmp_path / "Acme deck.pptx", *"abcde")
    prs = Presentation(str(tmp_path / "Acme deck.pptx"))
    ids = prs.slides._sldIdLst
    for x in list(ids)[:2]:
        ids.remove(x)
    prs.save(str(tmp_path / "Acme deck.pptx"))
    s = J.read_request("Make a deck on Acme, 4 to 6 slides", tmp_path, says({"files": [{**file("deck", "deck on Acme", "a deck on Acme"), "limits": [
        {"n": 6, "least": 4, "unit": "slide", "hard": True, "most": False, "quote": "4 to 6 slides", "source": "message"}]}]}))
    assert "has 3 slides and 4 to 6 are asked for" in J.missing(s, tmp_path, "Done.")[0]["message"]


@pytest.mark.parametrize("msg,quote", [("Summarise the first 3 slides of the Acme deck", "the Acme deck"), ("Add 2 slides on pricing to the Acme deck", "the Acme deck")])
def test_slides_to_read_or_to_add_are_no_length(tmp_path, msg, quote):
    deck(tmp_path / "Acme deck.pptx", *"abcdefgh")
    assert [a.n for a in K.read(msg) if a.n] == []                     # not for code either
    s = J.read_request(msg, tmp_path, says({"files": [file("deck", "Acme deck", quote, there=True)], "work": True}))
    assert J.limit(s, "deck") is None and J.missing(s, tmp_path, "Done.") == []
    assert "a number of slides to add are not limits" in J.SYSTEM


# ---------------------------------------------------------------- there, though not as a file of its own
def test_one_work_in_two_formats_is_one_line(tmp_path):
    s = J.read_request("The credit memo on Acme in Word and as a PDF", tmp_path, says({"files": [file("document", "credit memo", "The credit memo on Acme", formats=["docx", ".PDF"])]}))
    assert "as Word and as PDF" in J.note(s)
    doc(tmp_path / "Credit memo.docx", "Acme")
    assert J.told(J.missing(s, tmp_path, "Done.")) == "Credit memo (PDF) was not made."
    (tmp_path / "Credit memo.pdf").write_bytes(b"%PDF-1.4")
    assert J.missing(s, tmp_path, "Done.") == []


def test_a_pdf_with_a_line_of_its_own_is_the_pdf_of_the_memo(tmp_path):
    s = J.read_request("The credit memo on Acme in Word and as a PDF", tmp_path, says({"files": [file("document", "credit memo", "The credit memo on Acme"), file("pdf", "credit memo as a PDF", "as a PDF")]}))
    doc(tmp_path / "Credit memo.docx", "Acme")
    assert [m["id"] for m in J.missing(s, tmp_path, "Done.")] == ["f2"]
    (tmp_path / "Credit memo.pdf").write_bytes(b"%PDF-1.4")
    assert J.missing(s, tmp_path, "Done.") == [] and [f["path"] for f in s["files"]] == ["Credit memo.docx", "Credit memo.pdf"]


@pytest.mark.parametrize("name,there,n,want", [("Credit memo.docx", False, 1, []), ("Credit memo.docx", False, 4, ["asked:length"]), ("Acme.docx", False, 1, ["asked:file"]), ("Acme.docx", True, 1, []), ("Acme.docx", True, 4, ["asked:length"])])
def test_a_file_that_was_there_and_keeps_to_its_limit_is_done(tmp_path, name, there, n, want):
    pages(tmp_path / name, n)
    old = time.time() - 9000
    os.utime(tmp_path / name, (old, old))
    s = J.read_request("Make sure the credit memo in this folder is no longer than two pages", tmp_path, says({"files": [
        file("document", "credit memo", "the credit memo in this folder", (2, "page", "no longer than two pages", "message"), there=there)]}))
    assert [m["rule"] for m in J.missing(s, tmp_path, "It is one page already, so I left it as it is.")] == want


def test_a_file_from_before_is_not_the_one_that_is_still_to_be_made(tmp_path):
    for n in ("Birch credit memo.docx", "Backup credit memo.docx", "Acme minutes.docx"):
        doc(tmp_path / n, "old")
        os.utime(tmp_path / n, (time.time() - 9000,) * 2)
    s = J.read_request("Write the credit memo on Acme", tmp_path, says({"files": [file("document", "credit memo on Acme", "the credit memo on Acme")]}))
    assert [m["rule"] for m in J.missing(s, tmp_path, "Done.")] == ["asked:file"]


def books(tmp_path, *names):
    from openpyxl import Workbook
    w = Workbook()
    w.active.title = names[0]
    for n in names[1:]:
        w.create_sheet(n)
    w.save(tmp_path / "Acme model.xlsx")


TWO_BOOKS = {"files": [file("workbook", "cash model", "A cash model"), file("workbook", "comparables", "a sheet with the comparables")]}


@pytest.mark.parametrize("where,quote,left", [("Acme model.xlsx", "Comparables", 0), ("Acme model.xlsx", "Peers of Acme", 1), ("the reply", "Both are in one workbook", 0), ("No such file.xlsx", "Comparables", 1)])
def test_two_workbooks_made_as_one_are_both_there(tmp_path, where, quote, left):
    s = J.read_request("A cash model and a sheet with the comparables for Acme", tmp_path, says(TWO_BOOKS))
    books(tmp_path, "Cash", "Comparables")
    gone = J.missing(s, tmp_path, "Both are in one workbook.")[0]["id"]
    ask = says({}, found=[{"id": gone, "in": where, "quote": quote}])
    assert len(J.missing(s, tmp_path, "Both are in one workbook.", ask)) == left and "Comparables" in ask.looked[0]
    assert len(J.missing(s, tmp_path, "Done.")) == left                      # once found it stays found


def test_a_script_that_stands_in_the_reply_is_there(tmp_path):
    s = J.read_request("Script for the earnings call of Acme", tmp_path, says({"files": [file("document", "script for the earnings call", "Script for the earnings call")]}))
    reply = "Good morning and welcome. " * 100
    assert J.missing(s, tmp_path, reply, says({}, found=[{"id": "f1", "in": "the reply", "quote": "Good morning and welcome"}])) == []
    s["files"][0]["held"] = ""
    assert J.missing(s, tmp_path, "The script is made.", says({}))[0]["rule"] == "asked:file"


# ---------------------------------------------------------------- how long anybody waits
def test_a_reader_that_hangs_holds_the_end_for_eight_seconds_at_most(tmp_path, monkeypatch):
    assert J.LOOK_S == 8.0
    s = sheet(tmp_path)
    t = time.monotonic()
    left = J.missing(s, tmp_path, "Done.", lambda *a: time.sleep(5), wait=0.4)
    assert time.monotonic() - t < 2 and "Deck was not made." in J.told(left) and "Lend to Acme" not in J.told(left) and 0.3 < s["took"] < 1


def test_nobody_waits_for_a_reading_that_went_with_the_app(tmp_path):
    chat = tmp_path / "chat"
    J.begin(chat, [ASKED], tmp_path, lambda *a: time.sleep(20))
    assert J.load(chat)["reading"]
    for gone in ("999999:1", f"{os.getpid()}:1", ""):                 # another program, this number used again, a sheet from before
        J.update(chat, lambda s: s.update(reader=gone))
        t = time.monotonic()
        J.of(chat, "Latest message:\n" + ASKED, tmp_path, wait=15.0)
        assert time.monotonic() - t < 1, gone


ASKED = "Prepare a credit memo and a model on Acme"
MEMO = {"files": [file("document", "credit memo", "a credit memo")]}


@pytest.mark.parametrize("how", ["stop", "failed", "half a file"])
def test_go_on_reads_the_request_that_was_never_read(tmp_path, how):
    chat = tmp_path / "chat"
    J.begin(chat, [ASKED], tmp_path, says("half {") if how == "failed" else lambda *a: time.sleep(20))
    if how == "stop":
        J.stop(chat)
    if how == "half a file":
        (chat / "job.json").write_text((chat / "job.json").read_text()[:200])
    ask = says(MEMO)
    J.begin(chat, [ASKED, "go on"], tmp_path, ask)
    assert len(ask.seen) == 1 and ASKED in ask.seen[0][1] and J.judges(J.load(chat)) and [f["what"] for f in J.load(chat)["files"]] == ["credit memo"]
    J.begin(chat, [ASKED, "go on", "thanks"], tmp_path / "chat", ask)
    assert not J.load(chat)["unread"]


@pytest.mark.parametrize("msg", ["write a haiku about audits", "c'est quoi le BFR ?", "Which of the two bids should we accept?", "thanks", "Pr\u00e9pare la note de cr\u00e9dit sur Acme"])
def test_the_first_message_is_always_read_and_nothing_waits_for_it(tmp_path, monkeypatch, msg):
    monkeypatch.setattr(J, "READER_AT_ONCE", 0.0)                      # as in the app
    chat, asked = tmp_path / "chat", threading.Event()
    J.begin(chat, ["x"], tmp_path / "warm", None)

    def slow(system, user):
        asked.set()
        time.sleep(5)
        return "{}"
    t = time.monotonic()
    assert J.begin(chat, [msg], tmp_path, slow) == "" and time.monotonic() - t < 2 and asked.wait(2) and J.load(chat)["reading"]
    t, small = time.monotonic(), J.small(msg, tmp_path)
    J.of(chat, "Latest message:\n" + msg, tmp_path, wait=2.0)
    assert (time.monotonic() - t < 1) == small                        # a file tool waits for a real request, as it did, and not for a small message


@pytest.mark.parametrize("bad", ["I cannot do that", "{\"files\": [", "[]", "{}", TimeoutError("slow"), "null"])
def test_without_a_usable_answer_code_reads_the_request(tmp_path, bad):
    s = J.read_request("A credit memo of at most 3 pages and a deck of 5 slides", tmp_path, says(bad))
    assert s["from"] == "code" and J.limit(s, "document").n == 3 and J.limit(s, "deck").n == 5


def test_an_answer_with_words_and_fences_round_it_is_read(tmp_path):
    ask = says("Here it is {as asked}:\n```json\n" + json.dumps({"files": [file("deck", "deck", "a deck")]}) + "\n```")
    assert J.read_request("Make a deck", tmp_path, ask)["from"] == "model"


def test_of_two_limits_in_one_attachment_the_one_the_reader_puts_first_holds(tmp_path):
    """Code used to take the shorter one: which of two holds is the meaning of the text, and the reader's to say."""
    f = brief(tmp_path, "Submit a paper of 5 pages.\nFormat\nThe paper is limited to 3 pages.\n")
    ask = says({"files": [file("document", "paper", "a paper", (3, "page", "limited to 3 pages", "brief.txt"), (5, "page", "a paper of 5 pages", "brief.txt"), source="brief.txt")]})
    s = J.read_request(attach("Do the assignment", f), tmp_path, ask)
    assert J.limit(s, "document").n == 3 and any("5 pages" in d["what"] for d in s["dropped"])


def test_in_one_message_the_last_word_holds(tmp_path):
    msg = "Two pages on Acme. No wait, make that three pages."
    ask = says({"files": [file("document", "paper on Acme", "on Acme", (3, "page", "three pages", "message"), (2, "page", "Two pages", "message"))]})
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
    assert J.limit(s, "deck").n == 2 and J.limit(s, "document").n == 4 and len(s["files"]) == 2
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


def test_a_slow_reader_holds_nobody_up_and_its_answer_comes_later(tmp_path):
    chat, go = tmp_path / "chat", threading.Event()

    def slow(system, user):
        go.wait(10)
        return json.dumps({"files": [file("document", "teaser", "teaser", (2, "page", "2 pages", "message"))], "decisions": [{"question": "Which bid do we take?", "quote": "which bid", "source": "message", "options": []}]})
    t0 = time.monotonic()
    n = J.begin(chat, ["A memo of 2 pages on the teaser, and which bid"], tmp_path, slow)
    assert time.monotonic() - t0 < 1.5 and "at most 2 pages" in n and J.load(chat)["from"] == "code" and J.news(chat) == ""
    assert J.missing(J.load(chat), tmp_path) == []                     # nobody has read it: nothing is held against the work
    doc(tmp_path / "Teaser.docx", "Acme makes pumps.")
    go.set()
    for _ in range(100):
        if J.load(chat)["from"] == "model":
            break
        time.sleep(0.05)
    late = J.news(chat)
    assert "d1: Which bid do we take?" in late and "takes the place of any earlier note" in late and J.news(chat) == ""       # once
    s = J.load(chat)
    J.missing(s, tmp_path)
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
@pytest.mark.parametrize("msg", ["fix this sentence", "Fix this sentence: the bank have lent 4m.", "thanks", "What is EBITDA?", "translate this into French", "\u0634\u0643\u0631\u0627", "make the title blue"])
def test_a_small_request_is_read_and_only_a_thank_you_after_one_is_not(tmp_path, msg):
    """What looks small to code was not read after a request that was, so "make it a PDF" in Thai, which has no spaces, ended with no file and no word.
    Now only a thank you is left alone."""
    ask = says({"files": [], "work": False})
    assert J.begin(tmp_path / "chat", [msg], tmp_path, ask) == "" and len(ask.seen) == 1
    assert J.begin(tmp_path / "chat", [msg, msg + " "], tmp_path, ask) == "" and len(ask.seen) == (1 if msg in ("thanks", "\u0634\u0643\u0631\u0627") else 2)
    assert J.begin(tmp_path / "other", [msg], tmp_path, None) == "" and not (tmp_path / "other").exists()        # without a reader there is nothing to note


@pytest.mark.parametrize("msg,read", [("", 0), ("  ", 0), ("/compact", 0), ("/memo on Acme", 1), ("/data/acme.xlsx", 1)])
def test_what_asks_for_nothing_for_certain_is_not_read(tmp_path, msg, read):
    ask = says({"files": [], "work": False})
    J.begin(tmp_path / "chat", [msg], tmp_path, ask)
    assert len(ask.seen) == read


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


def test_files_that_are_not_made_and_too_long_are_named(tmp_path):
    s = sheet(tmp_path)
    assert [(m["rule"], m.get("id")) for m in J.missing(s, tmp_path, "")] == [("asked:file", "f3"), ("asked:file", "f1"), ("asked:file", "f2"), ("asked:decision", "d1")]      # the model first
    deck(tmp_path / "Acme.pptx", "One", "Two", "Three")
    doc(tmp_path / "Acme credit memo.docx", "Acme makes pumps.")
    left = J.missing(s, tmp_path, "The files are there.", says({}))
    got = {m["rule"]: m for m in left}
    assert set(got) == {"asked:file", "asked:length", "asked:decision"} and s["files"][0]["path"] == "Acme credit memo.docx"
    assert "3 slides" in got["asked:length"]["message"] and "at most 2 slides" in got["asked:length"]["message"]
    told = J.told(left)
    assert told.startswith("Not finished:") and "Model was not made." in told and "3 slides" in told and "This is not answered: Lend to Acme?" in told and "settle" not in told


def test_the_persons_own_file_is_not_what_was_asked_for(tmp_path):
    given = tmp_path / "Old memo.docx"
    doc(given, "old")
    s = sheet(tmp_path)
    s["given"] = {given.name: given.stat().st_mtime}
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
    assert "  w1 |" not in said and "c11" in said and "43 of 44 requests without an answer" in said


def test_a_term_that_changes_marks_the_files_that_hold_the_old_value_and_no_other(tmp_path):
    """Every file was called out of date: a workbook without the date that moved "was not updated", for good."""
    from openpyxl import Workbook
    doc(tmp_path / "Memo.docx", "Growth is 3% a year.")
    deck(tmp_path / "Deck.pptx", "Acme makes pumps")
    wb = Workbook()
    wb.active["A1"], wb.active["B1"] = "Growth", 0.03
    wb.save(tmp_path / "Model.xlsx")
    s = {**J._new(), "from": "model", "turn": str(time.time()), "files": [{"id": f"f{i}", "kind": k, "what": k, "state": "made", "path": p, "source": "message", "quote": k, "limit": None, "unit": ""}
                                                for i, (k, p) in enumerate([("document", "Memo.docx"), ("workbook", "Model.xlsx"), ("deck", "Deck.pptx")], 1)],
         "terms": [{"id": "k1", "what": "growth", "value": "3%", "quote": "3%", "source": "Brief.docx"}]}

    def term(value, quote, **more):
        return says({"terms": [{"id": "k1", "what": "growth from 2027 on", "value": value, "quote": quote, "source": "message", **more}]})
    got = J.read_request("Take 4% growth", tmp_path, term("4%", "4% growth"), s)
    assert [(t["id"], t["value"]) for t in got["terms"]] == [("k1", "4%")] and [f["state"] for f in got["files"]] == ["stale", "stale", "made"]
    assert "no longer 3%" in got["files"][0]["behind"]["k1"]
    assert [m["file"] for m in J.missing(got, tmp_path) if m["rule"] == "asked:stale"] == ["Model.xlsx", "Memo.docx"] and "Memo.docx still has an old value (growth: 3%)." in J.told(J.missing(got, tmp_path))
    same = J.read_request("Yes, 3% growth", tmp_path, term("3%", "3% growth"), s)
    assert same["files"][0]["state"] == "made"                                              # nothing changed
    none = J.read_request("Forget the tax", tmp_path, says({"terms": [{"id": "k9", "what": "tax", "value": "none", "drop": True, "quote": "Forget the tax", "source": "message"}]}), s)
    assert none["files"][0]["state"] == "made" and len(none["terms"]) == 1


# ---------------------------------------------------------------- only the reader says which line is which
OTTER = "Need a teaser and a CIM on Project Otter. Teaser two sides, CIM no longer than 40 pages."


@pytest.mark.parametrize("msg,lines", [
    (OTTER, [file("document", "teaser on Project Otter", "a teaser", (2, "page", "Teaser two sides", "message")), file("document", "CIM on Project Otter", "a CIM", (40, "page", "CIM no longer than 40 pages", "message"))]),
    ("A covenant paper on Larch Homes: one page for the CEO, six for the credit team",
     [file("document", "covenant paper", "one page for the CEO", (1, "page", "one page for the CEO", "message"), reader="CEO"), file("document", "covenant paper", "six for the credit team", (6, "page", "six for the credit team", "message"), reader="credit team")]),
    ("Pr\u00e9sentation du budget : 6 diapositives en fran\u00e7ais, et la m\u00eame en anglais",
     [file("deck", "pr\u00e9sentation du budget", "6 diapositives", (6, "slide", "6 diapositives", "message"), lang="fr"), file("deck", "pr\u00e9sentation du budget", "la m\u00eame en anglais", (6, "slide", "6 diapositives", "message"), lang="en")]),
])
def test_two_lines_of_one_kind_stay_two(tmp_path, msg, lines):
    s = J.read_request(msg, tmp_path, says({"files": lines}))
    assert [(f["limit"], f["reader"], f["lang"]) for f in s["files"]] == [(x["limits"][0]["n"], x.get("reader", ""), x.get("lang", "")) for x in lines]
    late = J.read_request("Also a second note on the site", tmp_path, says({"files": [file("document", "note on the site", "a second note on the site")]}), s)
    assert len(late["files"]) == len(s["files"]) + 1


def test_the_file_goes_to_the_line_its_name_or_its_length_tells(tmp_path):
    s = J.read_request(OTTER, tmp_path, says({"files": [file("document", "teaser on Project Otter", "a teaser", (2, "page", "Teaser two sides", "message")),
                                                        file("document", "CIM on Project Otter", "a CIM", (40, "page", "CIM no longer than 40 pages", "message"))]}))
    pages(tmp_path / "CIM Project Otter.docx", 3)
    assert [(m["rule"], m["id"]) for m in J.missing(s, tmp_path)] == [("asked:file", "f1")]
    (tmp_path / "CIM Project Otter.docx").rename(tmp_path / "Project Otter.docx")
    s = J.read_request("x", tmp_path, says("no"), s)
    s["read"] = True
    assert [(m["rule"], m["id"]) for m in J.missing(s, tmp_path)] == [("asked:file", "f1")]


def pages(p, n):
    from docx import Document
    d = Document()
    for i in range(n):
        d.add_paragraph("Text")
        if i < n - 1:
            d.add_page_break()
    d.save(p)


@pytest.mark.parametrize("said,quote", [("No limit on the memo any more, say what you need to", "No limit on the memo any more"), ("La note peut \u00eatre aussi longue qu'il faut", "aussi longue qu'il faut"),
                                        ("\u0644\u0627 \u062d\u062f \u0644\u0637\u0648\u0644 \u0627\u0644\u0645\u0630\u0643\u0631\u0629 \u0628\u0639\u062f \u0627\u0644\u0622\u0646", "\u0644\u0627 \u062d\u062f \u0644\u0637\u0648\u0644 \u0627\u0644\u0645\u0630\u0643\u0631\u0629")])
def test_a_limit_the_person_lifts_is_gone(tmp_path, said, quote):
    chat = tmp_path / "chat"
    J.begin(chat, ["A memo of 2 pages and a deck of 5 slides"], tmp_path, says({"files": [file("document", "memo", "A memo", (2, "page", "2 pages", "message")), file("deck", "deck", "a deck", (5, "slide", "5 slides", "message"))]}))
    n = J.begin(chat, ["A memo of 2 pages and a deck of 5 slides", said], tmp_path, says({"files": [{"id": "f1", "limits": [], "quote": quote, "source": "message"}]}))
    s = J.load(chat)
    assert J.limit(s, "document") is None and J.limit(s, "deck").n == 5 and "the person lifted it" in n


def test_a_line_on_record_changes_only_where_the_reader_says_so(tmp_path):
    first = J.read_request("A memo of 2 pages", tmp_path, says({"files": [file("document", "memo", "A memo", (2, "page", "2 pages", "message"))]}))
    kept = J.read_request("for the board, please", tmp_path, says({"files": [{"id": "f1", "reader": "the board", "quote": "for the board", "source": "message"}]}), first)
    assert kept["files"][0]["reader"] == "the board" and J.limit(kept, "document").n == 2
    made_up = J.read_request("for the board, please", tmp_path, says({"files": [{"id": "f1", "quote": "for the board", "source": "message", "limits": [{"n": 9, "unit": "page", "quote": "nine pages", "source": "message"}]}]}), first)
    assert J.limit(made_up, "document").n == 2                          # a length whose words are nowhere changes nothing


# ---------------------------------------------------------------- whose words they are
MAIL = "Two pages is fine.\n\nFrom: Sara Lind\nSent: 3 May\nSubject: Hedging\n\nCould we have a 10 page paper on the hedges by Friday?"


def test_a_pasted_mail_stands_below_the_persons_own_words(tmp_path):
    ask = says({"files": [file("document", "paper on the hedges", "a 10 page paper", (10, "page", "a 10 page paper", "message"), (2, "page", "Two pages is fine", "message"))]})
    s = J.read_request(MAIL, tmp_path, ask)
    assert J.limit(s, "document").n == 2 and "=== quoted in the message ===\nFrom: Sara Lind" in ask.seen[0][1]
    assert [f["limit"] for f in J.read_request(MAIL, tmp_path)["files"]] == [2]       # and code reads nothing out of the mail


@pytest.mark.parametrize("text,own,other", [
    ("Do this\n\n> we want 20 slides\n> soon\nThanks", "Do this\n\nThanks", "> we want 20 slides\n> soon"),
    ("Voir ci-dessous\n\nDe : Paul\nObjet : Note\n\n20 pages", "Voir ci-dessous\n", "De : Paul\nObjet : Note\n\n20 pages"),
    ("\u0627\u0646\u0638\u0631 \u0623\u062f\u0646\u0627\u0647\n\u0645\u0646: \u0633\u0627\u0631\u0629\n\u0627\u0644\u0645\u0648\u0636\u0648\u0639: \u0645\u0630\u0643\u0631\u0629", "\u0627\u0646\u0638\u0631 \u0623\u062f\u0646\u0627\u0647", "\u0645\u0646: \u0633\u0627\u0631\u0629\n\u0627\u0644\u0645\u0648\u0636\u0648\u0639: \u0645\u0630\u0643\u0631\u0629"),
    ("Deck for the board.\nLength: 5 slides\nFrom: next Monday", "Deck for the board.\nLength: 5 slides\nFrom: next Monday", ""),
])
def test_what_is_quoted_is_told_from_what_is_typed(text, own, other):
    assert J.split_quoted(text) == (own, other)


def test_an_attached_mail_is_its_writers_own_words_and_what_it_forwards_is_not():
    mail = "From: a@example.com\nTo: b@example.com\n\nA one-page note please.\n\nFrom: c@example.com\nSubject: Old\n\nWe want 20 slides"
    own, other = J.split_quoted(mail, True)
    assert "one-page note" in own and "20 slides" in other and "20 slides" not in own


def test_an_attachment_cannot_loosen_or_drop_what_the_person_said(tmp_path):
    f = brief(tmp_path, "Report\nThe memo may have 9 pages. No deck is needed.\n")
    first = J.read_request("A memo of 2 pages and a deck", tmp_path, says({"files": [file("document", "memo", "A memo", (2, "page", "2 pages", "message")), file("deck", "deck", "a deck")]}))
    got = J.read_request(attach("Use this too", f), tmp_path, says({"files": [{"id": "f1", "limits": [{"n": 9, "unit": "page", "quote": "may have 9 pages", "source": "brief.txt"}], "quote": "The memo", "source": "brief.txt"},
                                                                              {"id": "f2", "drop": True, "quote": "No deck is needed", "source": "brief.txt"}]}), first)
    assert J.limit(got, "document").n == 2 and got["files"][1]["state"] == "asked"


# ---------------------------------------------------------------- what code reads informs, and is silent when it is not sure
@pytest.mark.parametrize("msg,want", [
    ("Convert the 14-slide strategy deck into a 3-page Word paper", [("document", 3)]), ("Turn the 5-page lease into a memo", []), ("Comment on the variances, each line no more than 25 words", []),
    ("R\u00e9sumez le contrat de 30 pages", []), ("Update the deck, last year's had 30 slides", []), ("is 6 slides too many?", []), ("\u0644\u062e\u0635 \u0627\u0644\u0639\u0642\u062f \u0627\u0644\u0645\u0643\u0648\u0646 \u0645\u0646 20 \u0635\u0641\u062d\u0629", []),
    ("A credit memo, 8 pages overall with a one-page summary up front", [("document", 8)]), ("A term sheet for a deal like the one with the 3-page term sheet", []),
])
def test_the_fallback_invents_no_work(tmp_path, msg, want):
    s = J.read_request(msg, tmp_path)
    assert [(f["kind"], f["limit"]) for f in s["files"] if f["limit"]] == want and J.missing(s, tmp_path, "Done.") == [] and J.too_long(s, tmp_path / "x.pptx") == ""


def test_a_mail_quoted_in_an_attached_mail_gives_the_fallback_nothing(tmp_path):
    (tmp_path / "fx.eml").write_text("From: a@example.com\nTo: b@example.com\nSubject: FX\n\nPlease look at our dollar exposure.\n\n> Deliverables\n> A deck of 20 slides\n", encoding="utf-8")
    assert J.read_request(attach("Please deal with this email", tmp_path / "fx.eml"), tmp_path)["files"] == []


@pytest.mark.parametrize("msg", ["Could you do what's in the attached by Friday", "Would you handle this one for me?", "Tu peux t'en occuper ?", "\u0647\u0644 \u064a\u0645\u0643\u0646\u0643 \u0625\u0646\u062c\u0627\u0632 \u0627\u0644\u0645\u0631\u0641\u0642\u061f", "thanks"])
def test_no_message_with_a_file_is_small_talk(tmp_path, msg):
    assert not J.small(attach(msg, brief(tmp_path)), tmp_path) and not J.small(attach(msg, tmp_path / "Rents.xlsx"), tmp_path)


# ---------------------------------------------------------------- one door for every message, and the sheet at a point of the chat
def two(tmp_path):
    chat = tmp_path / "chat"
    J.begin(chat, ["A memo on Acme"], tmp_path, says({"files": [file("document", "memo", "A memo")]}))
    J.begin(chat, ["A memo on Acme", "also a deck of 12 slides"], tmp_path, says({"files": [file("deck", "deck", "a deck", (12, "slide", "12 slides", "message"))]}))
    assert len(J.load(chat)["files"]) == 2
    return chat


def test_back_to_an_earlier_message_the_sheet_is_the_one_that_stood_then(tmp_path):
    chat = two(tmp_path)
    J.back(chat, ["A memo on Acme"])
    assert [f["what"] for f in J.load(chat)["files"]] == ["memo"] and J.missing(J.load(chat), tmp_path) == []
    J.begin(chat, ["A memo on Acme", "one page"], tmp_path, says({"files": [{"id": "f1", "limits": [{"n": 1, "unit": "page", "quote": "one page", "source": "message"}], "quote": "one page", "source": "message"}]}))
    assert [(f["what"], f["limit"]) for f in J.load(chat)["files"]] == [("memo", 1)]
    J.back(chat, [])
    assert J.load(chat)["files"] == []


def test_a_copy_of_the_chat_gets_the_sheet_of_its_point(tmp_path):
    chat, other = two(tmp_path), tmp_path / "copy"
    other.mkdir()
    J.back(chat, ["A memo on Acme"], other)
    assert len(J.load(chat)["files"]) == 2 and [f["what"] for f in J.load(other)["files"]] == ["memo"]


def test_a_message_the_reader_missed_goes_to_the_next_reading(tmp_path):
    chat, msgs = two(tmp_path), ["A memo on Acme", "also a deck of 12 slides", "and an Excel model", "in blue"]
    J.begin(chat, msgs[:3], tmp_path, says(TimeoutError("slow")))
    s = J.load(chat)
    assert len(s["files"]) == 2 and not s["read"] and J.missing(s, tmp_path) == []
    ask = says({"files": [file("workbook", "model", "an Excel model", source="earlier message")]})
    J.begin(chat, msgs, tmp_path, ask)
    assert "an Excel model" in ask.seen[0][1] and [f["kind"] for f in J.load(chat)["files"]] == ["document", "deck", "workbook"]


def test_stop_ends_the_reading_at_once(tmp_path):
    chat, go = tmp_path / "chat", threading.Event()

    def slow(system, user):
        go.wait(5)
        return json.dumps({"files": [file("deck", "deck", "A deck")]})
    J.begin(chat, ["A deck on Acme"], tmp_path, slow)
    J.stop(chat)
    go.set()
    time.sleep(0.5)
    assert J.load(chat)["from"] == "code" and J.news(chat) == "" and not J.load(chat)["reading"]


@pytest.mark.parametrize("body", ['{"v":1,"files":[', '{"v":1,"files":[]}', '{"v":1,"files":[{"id":"f1"}],"decisions":[],"at":"x"}', '{"files":["x"],"decisions":[]}', "[]", ""])
def test_a_record_that_lost_its_keys_is_no_end_of_the_sheet(tmp_path, body):
    chat = tmp_path / "chat"
    chat.mkdir()
    (chat / "job.json").write_text(body)
    for _ in range(2):
        J.begin(chat, ["A memo and a deck on Acme"], tmp_path, says({"files": [file("document", "memo", "A memo"), file("deck", "deck", "a deck")]}))
        assert {f["what"] for f in J.load(chat)["files"]} == {"memo", "deck"}


# ---------------------------------------------------------------- "missing" is said only when it is sure
def test_what_another_chat_made_in_the_folder_is_not_this_chats(tmp_path, monkeypatch):
    from meshpool_harness import config as C
    monkeypatch.setattr(C, "runs_dir", lambda: tmp_path / "runs")
    root = tmp_path / "proj"
    root.mkdir()
    for c, name in (("c1", "Acme"), ("c2", "Birch")):
        J.begin(c, [f"A credit memo on {name}"], root, says({"files": [file("document", "credit memo", "A credit memo")]}))
    doc(root / "Birch credit memo.docx", "Birch")
    second = J.load("c2")
    J.look(second, root)
    J.save("c2", second)
    assert [m["rule"] for m in J.missing(J.load("c1"), root)] == ["asked:file"]


@pytest.mark.parametrize("reply,quote,open_", [("The model is there. I would lend, at 70% of the ask.", "I would lend", False), ("Nous recommandons de pr\u00eater.", "recommandons de pr\u00eater", False),
                                              ("There are arguments on both sides.", "I would lend", True)])
def test_whether_a_decision_is_answered_is_the_readers_to_say(tmp_path, reply, quote, open_):
    s = J.read_request("Build the model for Acme. Should we lend?", tmp_path, says({"files": [file("workbook", "model", "the model for Acme")], "decisions": [{"question": "Lend to Acme?", "options": [], "quote": "Should we lend?", "source": "message"}]}))
    wb = __import__("openpyxl").Workbook()
    wb.save(tmp_path / "Acme model.xlsx")
    ask = says({}, answered=[{"id": "d1", "answer": "lend", "quote": quote}])
    left = J.missing(s, tmp_path, reply, ask)
    assert bool(left) is open_ and len(ask.looked) == 1 and reply in ask.looked[0]
    assert J.missing(J.read_request("Build the model for Acme. Should we lend?", tmp_path, says("x"), s), tmp_path, reply) == []


def test_an_agent_that_asks_first_is_not_unfinished(tmp_path):
    s = sheet(tmp_path)
    for reply in ("Which Acme do you mean, Acme Pumps or Acme Foods?", "\u0623\u064a \u0634\u0631\u0643\u0629 \u062a\u0642\u0635\u062f\u061f", "I need the lease before I can go on. Please send it."):
        assert J.missing(s, tmp_path, reply, says({}, waits=reply)) == [], reply          # with a question mark or without one: the reader says it
    assert J.missing(s, tmp_path, "Here is my view.", says({}, waits="Which Acme do you mean?"))              # words that are not in the reply


@pytest.mark.parametrize("reply", ["The memo is ready. Would you like me to change anything?", "Ready. Source: https://example.com/a?b=1", "Shall I shorten the memo?"])
@pytest.mark.parametrize("reader", [True, False])
def test_a_question_mark_hides_nothing(tmp_path, reply, reader):
    s = sheet(tmp_path)
    assert "Deck was not made." in J.told(J.missing(s, tmp_path, reply, says({}) if reader else None))


@pytest.mark.parametrize("lang,head,line", [("fr", "Pas termin\u00e9 :", "Pas encore fait : Model."), ("ar", "\u0644\u0645 \u064a\u0643\u062a\u0645\u0644 \u0628\u0639\u062f:", "Model"), ("es", "Sin terminar:", "Falta por hacer: Model."), ("de", "Nicht fertig:", "Noch nicht erstellt: Model."), ("nl", "Not finished:", "Model was not made.")])
def test_the_person_is_told_in_their_language(tmp_path, lang, head, line):
    s = sheet(tmp_path)
    deck(tmp_path / "Acme.pptx", "One", "Two", "Three")
    told = J.told(J.missing(s, tmp_path, "Done."), lang)
    assert told.startswith(head) and line in told and "Acme.pptx" in told and ("asks for" in told) == (lang == "nl")


def test_a_deck_with_too_few_slides_goes_back_to_the_agent_only(tmp_path):
    """It was a pattern of its own on the words of the message (core._slide_count_miss)."""
    s = J.read_request("Make 4 to 6 slides on Acme", tmp_path, says({"files": [file("deck", "deck", "slides on Acme")]}))
    s["files"][0].update(limit=6, unit="slide", least=4, hard=True, most=False)
    deck(tmp_path / "Acme.pptx", *"abc")
    left = J.missing(s, tmp_path, "Done.")
    assert "has 3 slides and 4 to 6 are asked for" in left[0]["message"] and left[0]["back"] and J.told(left) == ""
    deck(tmp_path / "Acme.pptx", *"abcd")
    assert J.missing(s, tmp_path, "Done.") == []


# ---------------------------------------------------------------- a file with an ending nobody thought of
def _open_after(tmp_path, line, *names, text="Acme makes pumps and sells them to towns. " * 9, ask=None, reply="Done."):
    """(what is called missing for certain, what is only open, the line) after a turn that made these files."""
    J.begin(tmp_path / "chat", [f"Please make {line['quote']}"], tmp_path, says({"files": [line]}))
    for n in names:
        (tmp_path / n).write_text(text, encoding="utf-8")
    sheet = J.load(tmp_path / "chat")
    miss = [m for m in J.missing(sheet, tmp_path, reply, ask) if m["rule"] == "asked:file"]
    return [m for m in miss if m["sure"] or m["back"]], miss, sheet["files"][0]


@pytest.mark.parametrize("name", ["memo.txt", "memo.md", "memo.eml", "memo.html", "memo.adoc", "memo.qqq", "credit_memo_final.txt", "MEMO.TXT", "memo"])
def test_a_memo_with_any_ending_is_the_memo(tmp_path, name):
    """memo.txt was made, the app said "Memo was not made." and the agent made it again. The next ending would have been missing too."""
    sure, miss, f = _open_after(tmp_path, file("document", "memo", "a memo"), name)
    assert miss == [] and f["path"] == name and f["state"] == "made"


@pytest.mark.parametrize("name", ["rates.tsv", "rates.csv", "output.tsv", "output.csv", "rates.qqq"])
def test_a_table_with_any_ending_is_the_table(tmp_path, name):
    sure, miss, f = _open_after(tmp_path, file("workbook", "rates", "a table of the rates"), name, text="year\trate\n2026\t8.5\n")
    assert sure == [] and (f["path"] or f["maybe"]) == name


@pytest.mark.parametrize("kind,what,quote,name", [("document", "memo", "a memo", "notes.txt"), ("document", "memo", "a memo", "answer.qqq"), ("workbook", "model", "a model", "table.txt"),
                                                  ("deck", "deck", "a deck", "board.html")])
def test_a_file_that_may_be_the_one_asked_for_is_not_called_missing(tmp_path, kind, what, quote, name):
    sure, miss, f = _open_after(tmp_path, file(kind, what, quote), name)
    assert sure == [] and len(miss) == 1 and not f["path"] and "not made" not in J.told([m for m in miss if m["sure"]])


def test_the_reader_settles_what_the_name_leaves_open(tmp_path):
    line, text = file("document", "memo", "a memo"), "Recommendation: lend 30m to Acme. " * 9
    sure, miss, f = _open_after(tmp_path, line, "notes.txt", text=text, ask=says({"files": [line]}, found=[{"id": "f1", "in": "notes.txt", "quote": "Recommendation: lend 30m to Acme."}]))
    assert miss == [] and f["path"] == "notes.txt"
    (tmp_path / "two").mkdir()
    sure, miss, f = _open_after(tmp_path / "two", line, "notes.txt", text="todo: open the lease", ask=says({"files": [line]}))      # it was read, and is not the memo
    assert len(sure) == 1 and not f["path"]


@pytest.mark.parametrize("kind,what,quote,name", [("document", "memo", "a memo in Word", "memo.txt"), ("document", "memo", "a memo as .docx", "memo.md"), ("workbook", "rates", "the rates in Excel", "rates.csv"),
                                                  ("deck", "deck", "a PowerPoint deck", "deck.html"), ("pdf", "memo", "the memo as a PDF", "memo.txt")])
def test_only_a_format_the_person_named_makes_another_ending_wrong(tmp_path, kind, what, quote, name):
    sure, miss, f = _open_after(tmp_path, file(kind, what, quote), name)
    assert len(sure) == 1


@pytest.mark.parametrize("kind,what,quote,name", [("document", "memo", "a memo", "deck.pptx"), ("document", "memo", "a memo", "chart.png"), ("document", "memo", "a memo", "build.py"), ("workbook", "model", "a model", "memo.docx"),
                                                  ("deck", "deck", "a deck", "memo.txt")])
def test_a_file_that_cannot_be_it_leaves_the_line_open(tmp_path, kind, what, quote, name):
    sure, miss, f = _open_after(tmp_path, file(kind, what, quote), name)
    assert len(sure) == 1 and not f["path"]


@pytest.mark.parametrize("kind,what,quote,name", [("workbook", "rates", "the rates as JSON", "rates.json"), ("document", "memo", "a memo in LaTeX, .tex", "paper.tex"), ("document", "letter", "a letter as .txt", "x.txt"),
                                                  ("document", "memo", "a 500 word memo", "memo.txt"), ("other", "picture", "a picture of the plant", "plant.png")])
def test_the_kind_a_person_names_is_the_kind_that_counts(tmp_path, kind, what, quote, name):
    sure, miss, f = _open_after(tmp_path, file(kind, what, quote), name)
    assert miss == [] and f["path"] == name


@pytest.mark.parametrize("name,kind,what,left", [
    ("Q3 letter backup.docx", "document", "letter to the bank", []), ("Annex on fees.docx", "document", "note on the fees", []), ("supporting_paper.docx", "document", "paper", []),
    ("letter-backup.md", "document", "letter", []), ("letter-backup.txt", "document", "letter", []), ("old rates.tsv", "workbook", "rates", []),
    ("Extra slides.pptx", "deck", "board slides", []), ("Appendix.docx", "deck", "board slides", ["asked:file"])])
def test_no_name_makes_a_file_count_as_absent(tmp_path, name, kind, what, left):
    """ "Letter was not made." was told about "letter-backup.md", and the agent was sent to make it again. A file of the turn that can be the one asked for is it."""
    s = J.read_request(f"Make the {what}", tmp_path, says({"files": [file(kind, what, what)]}))
    if name.endswith((".pptx", ".docx")):
        (deck if name.endswith("pptx") else doc)(tmp_path / name, "One")
    else:
        (tmp_path / name).write_text("One\t2\n")
    assert [m["rule"] for m in J.missing(s, tmp_path, "Done.")] == left


@pytest.mark.parametrize("names", [("Acme deck.pptx", "Backup deck.pptx"), ("Slides.pptx", "Acme deck old backup.pptx")])
def test_a_backup_deck_beside_the_deck_is_not_measured(tmp_path, names):
    s = J.read_request("A deck of 2 slides", tmp_path, says({"files": [file("deck", "board deck", "A deck", (2, "slide", "2 slides", "message"))]}))
    deck(tmp_path / names[0], "One", "Two")
    deck(tmp_path / names[1], *"123456")
    assert J.missing(s, tmp_path, "Done.") == [] and s["files"][0]["path"] == names[0]


def test_with_two_text_files_the_main_one_is_it(tmp_path):
    sure, miss, f = _open_after(tmp_path, file("document", "memo", "a memo"), "memo backup.txt", "memo.txt")
    assert miss == [] and f["path"] == "memo.txt"


# ---------------------------------------------------------------- whether a file is to be changed
def test_whether_a_file_is_to_be_changed_is_the_readers_to_say(tmp_path):
    """ "there" meant both: a memo to be checked and one to be changed. Nobody could say "the memo was not changed" without a guess."""
    doc(tmp_path / "Memo.docx", "Acme makes pumps.")
    chat = tmp_path / "chat"
    for i, (msg, more, want) in enumerate([("Shorten the memo", {"there": True, "change": True}, True), ("Check the memo", {"there": True, "change": False}, False), ("The memo please", {"there": True}, None),
                                           ("Look at the memo", {"there": True, "change": "yes"}, None)]):
        J.begin(chat := tmp_path / f"c{i}", [msg], tmp_path, says({"files": [file("document", "memo", "memo" if i else "the memo", **more)]}))
        f = J.load(chat)["files"][0]
        assert f["change"] is want and f["there"] is True and J.look(J.load(chat), tmp_path)["files"][0]["path"] == "Memo.docx"
    assert '"change"' in J.SYSTEM and "- change:" in J.SYSTEM


def points_at(*picks, **more):
    """A reader that gets the folder and answers with a name from the list it was given, as the prompt asks. picks: (words of the message, the file it means)."""
    def ask(system, user):
        ask.seen.append(user)
        there = user.partition("=== files in the folder ===\n")[2].splitlines()
        assert all(p in there for _, p in picks), there
        return json.dumps({"files": [file(more.get("kind", "document"), more.get("what") or q, q, there=True, change=more.get("change", True), file=more.get("wrap", "{}").format(there[there.index(p)])) for q, p in picks], "work": True})
    ask.seen = []
    return ask


def _there(tmp_path, *names):
    for n in names:
        (tmp_path / n).parent.mkdir(exist_ok=True, parents=True)
        (tmp_path / n).write_text("Dear Mr Hill, Acme will start on 3 March.")
        os.utime(tmp_path / n, (time.time() - 9000,) * 2)


@pytest.mark.parametrize("msg,quote,name,kind", [
    ("Change the date in letter.md", "letter.md", "letter.md", "document"), ('Fix "Model.xlsx"', '"Model.xlsx"', "Model.xlsx", "workbook"), ("Fix Q3.xlsx", "Q3.xlsx", "Q3.xlsx", "workbook"),
    ("Put 9% into the model", "the model", "Project Harbor v7.xlsx", "workbook"), ("Corrige la lettre", "la lettre", "sub/Hill 03-03.md", "document"),
    ("\u0639\u062f\u0651\u0644 \u0627\u0644\u0646\u0645\u0648\u0630\u062c", "\u0627\u0644\u0646\u0645\u0648\u0630\u062c", "Q3.xlsx", "workbook")])
@pytest.mark.parametrize("wrap", ["{}", '"{}"', "`{}`", "[{}]", "./{}", "/home/me/work/{}"])
def test_the_reader_names_the_file_it_means(tmp_path, msg, quote, name, kind, wrap):
    """The line said "letter.md" or "the model" and code looked for words of it in the file's name: nothing matched, and an edit that never happened went unsaid."""
    root = tmp_path / "work"
    _there(root, "letter.md", "notes.md", "Model.xlsx", "Q3.xlsx", "Project Harbor v7.xlsx", "sub/Hill 03-03.md")
    J.begin(tmp_path / "chat", [msg], root, points_at((quote, name), kind=kind, wrap=wrap))
    f = J.load(tmp_path / "chat")["files"][0]
    assert (f["path"], f["there"], f["change"]) == (name, True, True)
    assert J.look(J.load(tmp_path / "chat"), root)["files"][0]["path"] == name


def test_a_name_that_is_not_in_the_folder_or_there_twice_points_at_nothing(tmp_path):
    root = tmp_path / "work"
    _there(root, "a/letter.md", "b/letter.md", "notes.md")
    for i, name in enumerate(["memo.md", "letter.md", "", 7, ["notes.md"]]):
        J.begin(tmp_path / f"c{i}", ["Change the letter"], root, says({"files": [file("document", "a paper", "the letter", there=True, change=True, file=name)]}))
        assert J.load(tmp_path / f"c{i}")["files"][0]["path"] == ""
    J.begin(tmp_path / "c9", ["Change the letter"], root, says({"files": [file("document", "a paper", "the letter", there=True, change=True, file="b/letter.md")]}))
    assert J.load(tmp_path / "c9")["files"][0]["path"] == "b/letter.md"


@pytest.mark.parametrize("what", ["letter.md", '"letter.md"', "the file letter.md", "(letter.md)", "docs/letter.md"])
def test_a_line_that_has_the_name_and_no_file_key_is_still_that_file(tmp_path, what):
    root = tmp_path / "work"
    _there(root, "letter.md", "notes.md", "cover-letter.md")
    J.begin(tmp_path / "chat", [f"Change {what}"], root, says({"files": [file("document", what, what, there=True, change=True)]}))
    assert J.look(J.load(tmp_path / "chat"), root)["files"][0]["path"] == "letter.md"


@pytest.mark.parametrize("what,want", [("archive/letter.md", "archive/letter.md"), ("letter.md", "letter.md")])
def test_of_two_with_one_name_the_folder_tells(tmp_path, what, want):
    root = tmp_path / "work"
    _there(root, "archive/letter.md", "letter.md")
    J.begin(tmp_path / "chat", [f"Change {what}"], root, says({"files": [file("document", what, what, there=True, change=True)]}))
    assert J.look(J.load(tmp_path / "chat"), root)["files"][0]["path"] == want


def test_a_file_to_be_changed_that_is_not_there_is_asked_about_once(tmp_path):
    """The person renamed letter.md, the command found nothing and the reply said that it was changed. The agent hears it; the person reads no claim, for the file may lie elsewhere."""
    root = tmp_path / "work"
    _there(root, "letter final.md")
    for i, (change, want) in enumerate([(True, ["asked:file"]), (False, []), (None, [])]):
        J.begin(tmp_path / f"c{i}", ["Change Acme in letter.md"], root, says({"files": [file("other", "letter.md", "letter.md", there=True, change=change)]}))
        miss = J.missing(J.load(tmp_path / f"c{i}"), root, "letter.md says Globex now.")
        assert [m["rule"] for m in miss] == want and not any(m["sure"] for m in miss) and all(m["back"] and "not in this folder" in m["message"] for m in miss)


def test_another_file_of_the_turn_does_not_stand_in_for_the_one_that_was_named(tmp_path):
    """notes.md was written beside it. letter.md is as it was, and its line has to say so; a new version of the letter is the letter."""
    root = tmp_path / "work"
    _there(root, "letter.md")
    J.begin(tmp_path / "chat", ["Change the date in letter.md"], root, points_at(("letter.md", "letter.md")))
    (root / "notes.md").write_text("what I did")
    (root / "archive").mkdir()
    (root / "archive" / "letter.md").write_text("Dear Mr Hill, 4 March.")
    assert J.look(J.load(tmp_path / "chat"), root)["files"][0]["path"] == "letter.md"
    (root / "letter v2.md").write_text("Dear Mr Hill, 4 March.")
    assert J.look(J.load(tmp_path / "chat"), root)["files"][0]["path"] == "letter v2.md"


def test_a_name_in_the_folder_asks_for_nothing(tmp_path):
    """Only what the person wrote can be quoted: a file called "make a deck.md" is no request."""
    root = tmp_path / "work"
    _there(root, "make a deck.md")
    ask = says({"files": [file("deck", "a deck", "make a deck", source="files in the folder")], "work": True})
    J.begin(tmp_path / "chat", ["Hello, how is the letter coming on?"], root, ask)
    assert J.load(tmp_path / "chat")["files"] == []
    assert ask.seen[0][1].endswith("=== files in the folder ===\nmake a deck.md")


def test_the_file_of_a_line_on_record_is_not_a_second_line(tmp_path):
    root, chat, msgs = tmp_path / "work", tmp_path / "chat", ["Change the date in letter.md"]
    _there(root, "letter.md")
    J.begin(chat, msgs, root, points_at(("letter.md", "letter.md")))
    msgs.append("And the name in that letter")
    J.begin(chat, msgs, root, points_at(("that letter", "letter.md")))
    assert [(f["path"], f["change"]) for f in J.load(chat)["files"]] == [("letter.md", True)]


def test_what_an_earlier_message_wanted_changed_says_nothing_about_a_later_one(tmp_path):
    """A line on record, a file the agent made: "shorten it" wants it changed, and it is there. A deck asked for after that says nothing about the memo."""
    chat, msgs = tmp_path / "chat", ["A memo on Acme"]
    J.begin(chat, msgs, tmp_path, says({"files": [file("document", "memo", "A memo on Acme")]}))
    doc(tmp_path / "Memo.docx", "Acme makes pumps.")
    J.update(chat, lambda s: J.look(s, tmp_path))
    assert J.load(chat)["files"][0]["change"] is None and not J.load(chat)["files"][0]["there"]
    msgs.append("Shorten the memo")
    J.begin(chat, msgs, tmp_path, says({"files": [{"id": "f1", "change": True, "quote": "Shorten the memo", "source": "message"}]}))
    assert J.load(chat)["files"][0]["change"] is True and J.load(chat)["files"][0]["there"] is True
    msgs.append("Now a deck too, please")
    J.begin(chat, msgs, tmp_path, says({"files": [file("deck", "deck", "a deck")]}))
    assert [(f["kind"], f["change"]) for f in J.load(chat)["files"]] == [("document", None), ("deck", None)]


def test_an_empty_file_and_one_the_person_gave_are_not_what_was_made(tmp_path):
    sure, miss, f = _open_after(tmp_path, file("document", "memo", "a memo"), "memo.txt", text="")
    assert len(sure) == 1
    (d := tmp_path / "two").mkdir()
    (d / "memo.txt").write_text("What they sent. " * 20)
    J.begin(d / "chat", [f"Please make a memo of this\n\nAttached files (in {d}): memo.txt"], d, says({"files": [file("document", "memo", "a memo")]}))
    assert [m["sure"] for m in J.missing(J.load(d / "chat"), d, "Done.") if m["rule"] == "asked:file"] == [True]
