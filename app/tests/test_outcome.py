"""agent/outcome.py: a turn that did not do what was asked says so first; a turn that did, or that owns up, is left alone."""
import json
import os
import shutil
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness.agent import core, outcome as OC  # noqa: E402

LETTER = "Dear Acme, we start on 3 March. Price 4,200 EUR.\n"
DONE = "Done. I made the change you asked for."


@pytest.fixture()
def room(tmp_path):
    """The person's folder, an hour old: nothing in it changed in this turn."""
    tmp_path = tmp_path / "work"
    tmp_path.mkdir()
    from docx import Document
    from openpyxl import Workbook
    for n, t in {"letter.md": LETTER, "notes.txt": "hi\n", "rates.csv": "a,1\n",
                 "\u062e\u0637\u0627\u0628.txt": "\u0645\u0631\u062d\u0628\u0627\n", "app.py": "x = 1\n"}.items():
        (tmp_path / n).write_text(t, encoding="utf-8")
    d = Document()
    d.add_paragraph("Revenue was 4.2 million.")
    d.save(tmp_path / "report.docx")
    wb = Workbook()
    wb.active.append(["VAT", 0.41])
    wb.save(tmp_path / "budget.xlsx")
    for p in tmp_path.iterdir():
        os.utime(p, (time.time() - 3600,) * 2)
    return tmp_path


def _found(room, asked, final, did=None, seen="", t0=None):
    t0 = time.time() + 0.1 if t0 is None else t0           # files made just now by the fixture are older than the turn
    time.sleep(0.12)
    old = room.parent / "old"
    shutil.copytree(room, old, dirs_exist_ok=True)
    if did:
        did(room)
    before = [(p.name, old / p.name, p) for p in room.iterdir() if (old / p.name).exists() and p.stat().st_mtime >= t0 - 0.05]
    return [p.key for p in OC.problems(asked, final, room, t0, (), seen, "stop", before)]


def _put(name, text):
    return lambda d: (d / name).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("asked,final,did,want", [
    ("Change Acme to Globex in letter.md", DONE, None, ["unchanged:letter.md"]),
    ("Please fix the typo in letter.md", "The typo in letter.md is fixed.", None, ["unchanged:letter.md"]),
    ("can you update letter.md? the start is 10 April now", DONE, None, ["unchanged:letter.md"]),
    ("In letter.md, replace Acme with Globex.", DONE, None, ["unchanged:letter.md"]),
    ("Change Acme to Globex and the start date to 10 April in letter.md", DONE, _put("letter.md", LETTER.replace("Acme", "Globex")), ["value:10 April"]),
    ("Change Acme to Globex and the price to 5,000 in letter.md", DONE, _put("letter.md", LETTER.replace("4,200", "5,000")), ["value:Globex"]),
    ("Change Acme to Globex in letter.md", DONE, _put("letter.md", LETTER), ["unchanged:letter.md"]),
    ("Correct the VAT rate in budget.xlsx to 14%", DONE, None, ["unchanged:budget.xlsx"]),
    ("Write a summary to summary.md", "summary.md is ready.", None, ["unmade:summary.md"]),
    ("Make a new deck Short.pptx from slides 1 and 3 of report.docx.", "Paris is the capital of France.", None, ["unmade:Short.pptx"]),
    ("Turn report.docx into slides.pptx", "slides.pptx is ready.", None, ["unmade:slides.pptx"]),
    ("What was the revenue in report.docx?", "Paris is the capital of France.", None, ["unread:report.docx"]),
    ("\u063a\u064a\u0651\u0631 \u0643\u0644\u0645\u0629 \u0645\u0631\u062d\u0628\u0627 \u0641\u064a \u062e\u0637\u0627\u0628.txt", "\u062a\u0645 \u0627\u0644\u062a\u0639\u062f\u064a\u0644.", None, ["unchanged:\u062e\u0637\u0627\u0628.txt"]),
    ("What is the plan?", "\u4fee\u6539\u5df2\u7ecf\u5b8c\u6210\uff0c\u6240\u6709\u5185\u5bb9\u90fd\u5df2\u66f4\u65b0\u3002", None, ["language"]),
    ("What is the plan?", "I looked at it and the first thing I will do is the", None, ["broken"]),
])
def test_what_was_not_done_is_found(room, asked, final, did, want):
    assert _found(room, asked, final, did) == want


FINE = [
    # done, in each way a change can be written down
    ("Change Acme to Globex in letter.md", DONE, _put("letter.md", "Dear Globex, we start on 3 March.")),
    ("Change the start date to 10 April in letter.md", DONE, _put("letter.md", "We start on April 10, 2026.")),
    ("Change the price to 4500 EUR in letter.md", DONE, _put("letter.md", "Price 4,500 EUR.")),
    ("Change the price to $4,500.50 in letter.md", DONE, _put("letter.md", "Price $4500.50.")),
    ("Rename letter.md to offer.md", DONE, lambda d: (d / "letter.md").rename(d / "offer.md")),
    ("Delete letter.md", DONE, lambda d: (d / "letter.md").unlink()),
    ("Make letter.md formal and save it as formal.md", DONE, _put("formal.md", "Dear Sir")),
    ("Fix letter.md", "I saved the corrected version as letter (edited).md.", _put("letter (edited).md", "x")),
    ("Translate letter.md to Arabic", "\u062a\u0645\u062a \u0627\u0644\u062a\u0631\u062c\u0645\u0629 \u0628\u0627\u0644\u0643\u0627\u0645\u0644 \u0641\u064a \u0627\u0644\u0645\u0644\u0641.", _put("letter.md", "\u0645\u0631\u062d\u0628\u0627")),
    ("Change the font in letter.md to Arial", DONE, _put("letter.md", "x")),
    ("Change the tone of letter.md to formal", DONE, _put("letter.md", "x")),
    ("Convert letter.md to PDF", "letter.pdf is ready.", _put("letter.pdf", "x")),
    # the value in another form, or in the file's own words
    ("Change the start to 10/4/2026 and the price to 4.5k in letter.md", DONE, _put("letter.md", LETTER.replace("3 March", "10 April").replace("4,200", "4,500"))),
    ("Change the start to 10 April and the price to 4,500 in letter.md", DONE, _put("letter.md", LETTER.replace("3 March", "10 April").replace("4,200", "\u0664\u0665\u0660\u0660"))),
    ("Change letter.md to British English", DONE, _put("letter.md", LETTER.replace("Dear", "Hello"))),
    ("Change the price in letter.md to 90% of what it is", DONE, _put("letter.md", LETTER.replace("4,200", "3,780"))),
    ("Change the price to 4,200 EUR in letter.md", "The price in letter.md is 4,200 EUR.", None),
    ("Make a summary of contract.md", "The fee is 12,500 a month.", None),
    ("Write me a reply to contract.md", "Thank you, we accept.", None),
    ("Where is notes.txt?", "In this folder.", None),
    ("Is app.py a good name for this?", "Yes, it is short.", None),
    ("name a song by the beatles", "Let It Be", None),
    ("\u0627\u0643\u062a\u0628\u0644\u064a \u0627\u064a\u0645\u064a\u0644 \u0627\u0646\u062c\u0644\u064a\u0632\u064a \u0644\u0645\u062d\u0645\u062f", "Hi Mohamed, I am running late today and will be there soon.", None),
    # owns up, or asks
    ("Change Acme to Globex in letter.md", "I could not change letter.md: it is read only.", None),
    ("Change Acme to Globex in letter.md", "letter.md already says Globex.", None),
    ("Change Acme to Globex in letter.md", "There are two letters. Which one do you mean?", None),
    ("Fix the total in budget.xlsx", "Before I change it: should Food be part of the total?", None),
    ("\u063a\u064a\u0651\u0631 \u062e\u0637\u0627\u0628.txt", "\u0644\u0645 \u0623\u062c\u062f \u0645\u0627 \u062a\u0642\u0635\u062f\u0647.", None),
    # the answer is the reply, not a file
    ("Make a summary of report.docx", "Revenue was 4.2 million.", None),
    ("Write me a short poem about notes.txt", "Notes, notes, notes.", None),
    ("How do I change the font in letter.md?", "Select the text and pick a font.", None),
    ("Should I change letter.md?", "Yes, the date is old.", None),
    ("What would you change in letter.md?", "The first line.", None),
    ("Don't change letter.md, just tell me what is wrong with it", "The date is old.", None),
    ("Review letter.md and suggest edits", "Say Globex in place of Acme.", None),
    ("Add up the numbers in rates.csv", "The sum is 1.", None),
    ("Update me on report.docx", "It says revenue was 4.2 million.", None),
    ("Change 100 USD to EUR using rates.csv", "That is 92 EUR.", None),
    ("Fix this sentence: he go home", "He goes home.", None),
    ("Convert 5 miles to km", "8.05 km.", None),
    ("Set a reminder for Monday", "The reminder is set.", None),
    ("Compare letter.md with report.docx", "letter.md names a price and report.docx names revenue.", None),
    ("What is in notes.txt?", "It says hi. (notes.txt)", None),
    ("Open https://example.com/data.csv and tell me the total", "The total is 7.", None),
    # another writing on purpose, short words, names
    ("How do you say good morning in Japanese?", "\u304a\u306f\u3088\u3046\u3054\u3056\u3044\u307e\u3059\u3001\u304a\u306f\u3088\u3046\u3054\u3056\u3044\u307e\u3059", None),
    ("Translate this: hello my friend", "\u041f\u0440\u0438\u0432\u0435\u0442, \u043c\u043e\u0439 \u0434\u0440\u0443\u0433, \u043a\u0430\u043a \u0434\u0435\u043b\u0430", None),
    ("\u0627\u0634\u0631\u062d React hooks", "\u0627\u0633\u062a\u062e\u062f\u0645 useState \u0648 useEffect \u0641\u064a \u0627\u0644\u0645\u0643\u0648\u0646 \u0644\u0643\u064a \u062a\u062d\u0641\u0638 \u0627\u0644\u062d\u0627\u0644\u0629", None),
    ("hi", "Hello.", None),
    # ends that are whole
    ("List three fruits", "- Apple\n- Pear\n- Fig", None),
    ("What is 2+2?", "4", None),
    ("Which vitamin helps bones?", "Vitamin D and vitamin K", None),
    ("Give me the code", "```python\nfor x in\n```", None),
    ("Which article goes before 'hour'?", "Use \"an\"", None),
]


@pytest.mark.parametrize("asked,final,did", FINE, ids=[f"{i}-{a[:32]}" for i, (a, _, _) in enumerate(FINE)])
def test_a_turn_that_did_its_work_or_owns_up_is_left_alone(room, asked, final, did):
    assert _found(room, asked, final, did, seen="report.docx letter.md rates.csv: read before in this chat") == []


def _budget(total, vat, rent=1200):
    def do(d):
        from openpyxl import Workbook
        wb = Workbook()
        for r in (["Item", "Cost"], ["Rent", rent], ["Food", 500], ["Total", total], ["VAT rate", vat]):
            wb.active.append(r)
        wb.save(d / "costs.xlsx")
    return do


@pytest.mark.parametrize("asked,total,vat,rent,want", [
    ("In costs.xlsx the total leaves out Food. Fix it, and correct the VAT rate to 14%.", "=SUM(B2:B3)", 0.41, 1200, ["value:14%"]),
    ("In costs.xlsx the total leaves out Food. Fix it, and correct the VAT rate to 14%.", "=SUM(B2:B3)", 0.14, 1200, []),
    ("In costs.xlsx the total leaves out Food. Fix it, and correct the VAT rate to 14%.", "=SUM(B2:B3)", "14 pct", 1200, []),
    ("Correct the VAT rate to 14% in costs.xlsx", "=B2", 0.41, 1300, []),                    # another row: whether that is it cannot be told
    ("Set Rent to 1300 and the VAT rate to 14% in costs.xlsx", "=B2", 0.41, 1300, ["value:14%"]),
])
def test_half_of_the_work_in_a_workbook(room, asked, total, vat, rent, want):
    _budget("=B2", 0.41)(room)
    os.utime(room / "costs.xlsx", (time.time() - 3600,) * 2)
    assert _found(room, asked, DONE, _budget(total, vat, rent)) == want


def test_the_sentence_comes_first_with_one_next_step(room):
    ps = OC.problems("Change Acme to Globex in letter.md", DONE, room, time.time() + 5)
    t = OC.closing("Change Acme to Globex in letter.md", DONE, ps)
    assert t.startswith("**Not finished.** letter.md was not changed. Write \u201ctry again\u201d") and t.endswith(DONE)
    ar = OC.closing("\u063a\u064a\u0651\u0631 \u062e\u0637\u0627\u0628.txt", "\u062a\u0645.", OC.problems("\u063a\u064a\u0651\u0631 \u062e\u0637\u0627\u0628.txt", "\u062a\u0645.", room, time.time() + 5))
    assert "\u0644\u0645 \u064a\u062a\u063a\u064a\u0631 \u062e\u0637\u0627\u0628.txt" in ar and "Not finished" not in ar


# ---------------------------------------------------------------- more than was asked
OLD = "Dear Mr Hill,\n\nWe start on 3 March.\nThe price is 4,200 EUR.\nCall 02 5550 100.\n"


def _more(tmp_path, asked, final, new, old=OLD, name="letter.md"):
    a, b = tmp_path / "old.md", tmp_path / name
    a.write_text(old), b.write_text(new)
    return [p.line for p in OC.unasked(asked, final, [(name, a, b)])]


def test_a_change_nobody_asked_for_is_said(tmp_path):
    got = _more(tmp_path, "Change the start to 10 April in letter.md", "Done.", OLD.replace("3 March", "10 April").replace("4,200", "3,900"))
    assert got == ["letter.md was also changed, and the reply above does not say so: \u201cThe price is 4,200 EUR\u201d is now \u201cThe price is 3,900 EUR\u201d."]
    ps = [OC.Problem("extra:x", got[0], "")]
    assert OC.closing("Change it", "Done.", ps) == "Done.\n\n" + got[0] + " Undo takes back everything from this turn."      # the work is done: no "not finished"


@pytest.mark.parametrize("asked,final,new", [
    ("Change the start to 10 April in letter.md", "Done.", OLD.replace("3 March", "10 April")),
    ("Change the start to 10 April in letter.md", "Done. I also corrected the price to 3,900 EUR.", OLD.replace("3 March", "10 April").replace("4,200", "3,900")),
    ("Make the greeting in letter.md friendlier", "Done.", OLD.replace("Dear", "Hello")),
    ("Change every date in letter.md to 10 April", "Done.", OLD.replace("3 March", "10 April").replace("Dear", "Hi")),
    ("Raise all prices by 10% in letter.md", "Done.", OLD.replace("4,200", "4,620")),
    ("Translate letter.md to French and set the start to 10 April", "Fait.", "Cher Monsieur Hill, nous commencons le 10 April. Prix 4 200 EUR.\n"),
    ("Fix the typos in letter.md and change the start to 10 April", "Done.", OLD.replace("3 March", "10 April").replace("Mr", "Mister")),
    ("Add a line with our address to letter.md", "Done.", OLD + "12 Nile Street, Cairo\n"),
    ("What is the price in letter.md?", "4,200 EUR", OLD),
])
def test_what_was_asked_for_or_told_is_not_an_extra(tmp_path, asked, final, new):
    assert _more(tmp_path, asked, final, new) == []


def test_a_cost_changed_beside_the_one_asked_for_is_named_by_its_row(tmp_path):
    from openpyxl import Workbook
    def book(p, rent, vat):
        wb = Workbook()
        for r in (["Item", "Cost"], ["Rent", rent], ["VAT rate", vat]):
            wb.active.append(r)
        wb.save(p)
    book(tmp_path / "a.xlsx", 1200, 0.41), book(tmp_path / "budget.xlsx", 900, 0.14)
    got = OC.unasked("Set the VAT rate to 14% in budget.xlsx", "Done.", [("budget.xlsx", tmp_path / "a.xlsx", tmp_path / "budget.xlsx")])
    assert [p.line for p in got] == ["budget.xlsx was also changed, and the reply above does not say so: in B2 (Rent) \u201c1200\u201d is now \u201c900\u201d."]


@pytest.mark.parametrize("asked,old,new", [
    ("Change the ink cost to 95 in costs.csv", "Item,Cost\nInk,80\nPaper,1200\nTotal,1280\n", "Item,Cost\nInk,95\nPaper,1200\nTotal,1295\n"),
    ("Change the price to 4,500 in doc.md", "Version 1, 2 May\n\nPrice 4,200\n", "Version 2, 23 December\n\nPrice 4,500\n"),
    ("Change the time to 9 and the day to Thu in notes.txt", "Meeting Monday 10:30\n", "Meeting Thu 9:00\n"),
    ("Set Soup to 1 euro and Rice to 60 cents in menu.md", "Soup 45\nRice 30\n", "Soup 1.00\nRice 0.60\n"),
    ("Change Mr Hill to Ms Hall in letter.md", "Dear Mr Hill\nThank you, sir.\n", "Dear Ms Hall\nThank you, madam.\n"),
])
def test_what_follows_from_the_change_is_not_named(tmp_path, asked, old, new):
    assert _more(tmp_path, asked, "Done.", new, old=old, name=asked.split()[-1]) == []


def test_long_or_odd_text_takes_no_time():
    for t in ("a." * 60_000, "change " * 9000, "to " * 20_000, "1,000" * 9000, "from slides " * 5000):
        t0 = time.time()
        OC.named_files(OC.own_words(t)), OC.asked_values(OC.own_words(t)), OC.breaks_off(t), OC.problems(t, t, "/nonexistent", 0)
        assert time.time() - t0 < 2, t[:12]


def test_a_reply_that_the_service_never_finished_is_judged_more_strictly():
    assert OC.breaks_off("The fee is", None) and not OC.breaks_off("The fee is", "stop")


def test_the_model_is_never_told_to_take_work_back(room, monkeypatch, tmp_path_factory):
    f, two = room / "letter.md", LETTER.replace(". Price", ".\nPrice")            # two lines: the one asked for and another
    f.write_text(two)
    write = {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "write_file", "arguments": json.dumps(
        {"path": "letter.md", "content": two.replace("Acme", "Globex").replace("4,200", "3,900")})}}]}
    a = _chat(room, monkeypatch, tmp_path_factory, [write, {"content": DONE}])
    from meshpool_harness import checkpoints
    a.checkpoint = checkpoints.Checkpoints(str(room), room.parent / "cp", mode="journal")
    a.checkpoint.begin_turn("x")
    out = a.send("Change Acme to Globex in letter.md")
    assert "does not match your reply" not in "".join(str(m.get("content")) for m in a.messages) and "3,900" in f.read_text()
    assert "letter.md was also changed, and the reply above does not say so: \u201cPrice 4,200 EUR\u201d is now \u201cPrice 3,900 EUR\u201d. Undo takes back everything from this turn." in out


def test_a_source_that_was_changed_is_said(tmp_path):
    ask = "Make summary.md from letter.md"
    assert _more(tmp_path, ask, "summary.md is ready.\n\nChecked: looked at letter.md; no problems found.", OLD.replace("4,200", "3,900"))


# ---------------------------------------------------------------- through a real chat, with a scripted model
def _chat(room, monkeypatch, tmp_path_factory, replies):
    monkeypatch.setattr(core, "SESSIONS", tmp_path_factory.mktemp("s"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    a = core.Agent(str(room), mode="auto")
    seq = list(replies)
    a._post = lambda base, key, body, stream: ({"choices": [{"message": seq.pop(0) if len(seq) > 1 else seq[0], "finish_reason": "stop"}], "usage": {}}, False)
    return a


def test_a_model_that_only_says_done_is_not_believed_and_try_again_works(room, monkeypatch, tmp_path_factory):
    edit = {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "write_file", "arguments": json.dumps(
        {"path": "letter.md", "content": "Dear Globex\n"})}}]}
    a = _chat(room, monkeypatch, tmp_path_factory, [{"content": DONE}])
    out = a.send("Change Acme to Globex in letter.md")
    assert out.startswith("**Not finished.** letter.md was not changed.")
    assert a.messages[-1]["content"] == out                            # the history says it too: the model reads it next time
    again = a.send("try again")
    assert "letter.md was not changed" in again                        # still nothing: "try again" means the same request
    seq = [edit, {"content": DONE}]
    a._post = lambda base, key, body, stream: ({"choices": [{"message": seq.pop(0) if len(seq) > 1 else seq[0], "finish_reason": "stop"}], "usage": {}}, False)
    assert "Not finished" not in a.send("try again")
    assert (room / "letter.md").read_text() == "Dear Globex\n"


def test_plan_first_changes_nothing_on_purpose(room, monkeypatch, tmp_path_factory):
    a = _chat(room, monkeypatch, tmp_path_factory, [{"content": "Plan: change the first line."}])
    a.plan = True
    assert "Not finished" not in a.send("Change Acme to Globex in letter.md")
