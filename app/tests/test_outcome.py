"""agent/outcome.py: what a turn did to the files is said as facts under the reply, whatever the reply says; no verdict and no extra call."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness.agent import core, outcome as OC  # noqa: E402

LETTER = "Dear Acme, we start on 3 March.\nPrice 4,200 EUR.\n"
DONE = "Done. I made the change you asked for."


def _docx(p, *lines):
    from docx import Document
    d = Document()
    for x in lines:
        d.add_paragraph(x)
    d.save(p)


def _xlsx(p, *rows):
    from openpyxl import Workbook
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(p)


def _deck(p, *slides, note="", sales=(100, 119)):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    d = Presentation()
    for t, b in slides:
        s = d.slides.add_slide(d.slide_layouts[1])
        s.shapes.title.text, s.placeholders[1].text = t, b
    if note:
        s.notes_slide.notes_text_frame.text = note
    c = CategoryChartData()
    c.categories = ["2024", "2025"]
    c.add_series("Sales", sales)
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, 3000000, 3000000, c)
    d.save(p)


@pytest.fixture()
def chat(tmp_path_factory, monkeypatch):
    """chat(replies) -> an agent on the person's folder, an hour old, with a scripted model and Undo's journal."""
    tmp_path = tmp_path_factory.mktemp("room")             # tmp_path has the words of the request in it, file names too
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    root = tmp_path / "work"
    root.mkdir()
    (root / "letter.md").write_text(LETTER)
    (root / "app.py").write_text("x = 1\n")
    _docx(root / "Memo.docx", "Growth is 19% a year.", "We recommend to invest.")
    _xlsx(root / "Model.xlsx", ["Item", "Value"], ["Discount rate", 0.08], ["Tax rate", 0.25])
    for p in root.iterdir():
        os.utime(p, (time.time() - 3600,) * 2)
    from meshpool_harness import checkpoints
    a = core.Agent(str(root), mode="auto")
    a.checkpoint = checkpoints.Checkpoints(str(root), tmp_path / "cp", mode="journal")
    a.posts = 0

    def ask(text, *replies):
        seq = [r if isinstance(r, dict) else {"content": r} for r in replies]

        def post(*_):
            a.posts += 1
            return {"choices": [{"message": seq.pop(0) if len(seq) > 1 else seq[0], "finish_reason": "stop"}], "usage": {}}, False
        a._post = post
        a.posts = 0
        a.checkpoint.begin_turn(text)
        try:
            return a.send(text)
        finally:
            a.checkpoint.end_turn()
    a.ask = ask
    return a


def sh(cmd):
    return {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]}


@pytest.mark.parametrize("asked,steps,facts", [
    # nothing happened to a file the message is about
    ("Change Acme to Globex in letter.md", [DONE], ["letter.md has not been opened or changed."]),
    ("Change Acme to Globex in Memo.docx", [DONE], ["Memo.docx has not been opened or changed."]),
    ("Lower growth in the memo", ["The memo says 12% now."], ["No file was changed."]),
    ("Update the rate", [sh("cat letter.md"), DONE], ["No file was changed."]),
    ("Could the price in letter.md go to 4,500?", ["Sure, letter.md has 4,500 now."], ["letter.md has not been opened for this answer."]),
    ("What growth does Memo.docx use?", ["It uses 25%."], ["Memo.docx has not been opened for this answer."]),
    # something happened: what it was, in the words of the file
    ("Change Acme to Globex and the price to 5,000 in letter.md", [sh("sed -i s/Acme/Globex/ letter.md"), DONE],
     ["Changed in letter.md: \u201cDear Acme, we start on 3 March\u201d is now \u201cDear Globex, we start on 3 March\u201d. The rest of the text was not changed."]),
    ("Change Acme to Globex in letter.md", [sh("sed -i 's/Acme/Globex/;s/4,200/3,900/' letter.md"), DONE],
     ["\u201cPrice 4,200 EUR\u201d is now \u201cPrice 3,900 EUR\u201d"]),
    ("Fix the letter", [sh("sed -i '2d' letter.md"), DONE], ["\u201cPrice 4,200 EUR\u201d was removed"]),
    ("Fix the memo", [sh(f"{sys.executable} -c \"import docx; d=docx.Document('Memo.docx'); d.core_properties.author='x'; d.save('Memo.docx')\""), DONE],
     ["Memo.docx was saved again with the same text."]),
    ("Shorten letter.md", [sh(": > letter.md"), DONE], ["letter.md is empty."]),
    ("Save the memo as a PDF", [sh("printf '' > Memo.pdf"), DONE], ["Memo.pdf is empty."]),
    ("Change letter.md", [sh("cp letter.md letter_new.md"), DONE], ["New: letter_new.md.", "letter_new.md has the same text as letter.md."]),
    ("Remove the letter", [sh("rm letter.md"), DONE], ["letter.md is not there any more."]),
    ("Write a teaser on Acme", [sh("echo 'Teaser on Acme' > teaser.md"), "teaser.md is ready."], ["teaser.md has 3 words."]),
    # in the person's language
    ("Remplace Acme par Globex dans letter.md", [DONE], ["letter.md n\u2019a été ni ouvert ni modifié."]),
    ("غيّر Acme إلى Globex في letter.md", [DONE], ["لم يُفتح letter.md ولم يتغير."]),
])
def test_the_facts_stand_under_the_reply(chat, asked, steps, facts):
    out = chat.ask(asked, *steps)
    for f in facts:
        assert f in out
    assert out.startswith(steps[-1].split("\n")[0]) and "Not finished" not in out
    assert chat.posts == len(steps)                                    # and nobody was asked again


@pytest.mark.parametrize("asked,steps", [
    ("Hello", ["Hello! How can I help?"]),
    ("What is EBITDA?", ["Earnings before interest, tax, depreciation and amortisation."]),
    ("What is the price in letter.md?", [sh("cat letter.md"), "4,200 EUR."]),
    ("Change the rate in Model.xlsx", ["To what value?"]),
    ("Change x to 2 in app.py", [sh("sed -i s/1/2/ app.py"), "x is 2 now."]),
    ("Write a memo on Acme", [sh("for i in 1 2 3 4 5 6; do echo Acme makes steel in four plants $i; done > acme.md"), "acme.md has the memo."]),
])
def test_where_there_is_nothing_to_tell_nothing_is_told(chat, asked, steps):
    assert chat.ask(asked, *steps) == steps[-1]


@pytest.mark.parametrize("asked,reply", [
    ("Fix the formula in letter.md if it is wrong", "The formula is right."), ("Highlight the main risks in letter.md", "The start is close, and the price is fixed."),
    ("I just sent letter.md to Mr Hill, wish me luck", "Good luck!"), ("Correct any mistakes in letter.md", "Every figure and date in it is right."),
    ("Change it in letter.md, but show me here first", "It would read: Dear Globex, we start on 3 March."),
])
def test_a_right_answer_gets_no_verdict_and_no_second_call(chat, asked, reply):
    out = chat.ask(asked, sh("cat letter.md"), reply)
    assert out.replace(reply, "").strip() in ("", "No file was changed.") and chat.posts == 2


def test_the_answer_to_a_question_of_the_chat_belongs_to_the_request_before(chat):
    chat.ask("Change the price in letter.md", "To what value?")
    assert "letter.md has not been opened or changed." in chat.ask("5,000", "The price is 5,000 now.")
    assert chat.ask("Thanks", "You're welcome.") == "You're welcome."


def _told(tmp_path, make, old, new, name):
    a, b = tmp_path / ("a" + name), tmp_path / name
    make(a, *old[0], **old[1]), make(b, *new[0], **new[1])
    return " ".join(OC.of_files({name: (a.read_bytes(), b.read_bytes())}, "", "en", tmp_path))


S = [("Costs rose 9%", "Energy"), ("Next steps", "Hire two people")]


@pytest.mark.parametrize("make,old,new,name,line", [
    (_xlsx, ([["Item", "Value"], ["Rent", 1200]], {}), ([["Item", "Value"], ["Rent", 1350]], {}), "m.xlsx", "in B2 (Rent) \u201c1200\u201d is now \u201c1350\u201d"),
    (_xlsx, ([["Rent", "=B2*2"]], {}), ([["Rent", 1350]], {}), "m.xlsx", "in B1 (Rent) \u201c=B2*2\u201d is now \u201c1350\u201d"),
    (_deck, (S, {}), ([S[0], ("What we do", "Hire two people")], {}), "d.pptx", "on slide 2 \u201cNext steps\u201d is now \u201cWhat we do\u201d"),
    (_deck, (S, {"note": "Say hello"}), (S, {"note": "Say goodbye"}), "d.pptx", "in the notes of slide 2 \u201cSay hello\u201d is now \u201cSay goodbye\u201d"),
    (_deck, (S, {}), (S, {"sales": (100, 131)}), "d.pptx", "on slide 2 \u201cchart, Sales, 2025: 119\u201d is now \u201cchart, Sales, 2025: 131\u201d"),
    (_docx, (["One.", "Two."], {}), (["One.", "Two.", "Three."], {}), "w.docx", "\u201cThree\u201d was added"),
])
def test_a_change_is_told_with_its_place(tmp_path, make, old, new, name, line):
    assert line in _told(tmp_path, make, old, new, name)


def test_many_changes_are_counted_and_a_long_line_is_quoted_around_the_change(tmp_path):
    out = " ".join(OC.of_files({"c.csv": (b"".join(b"r%d,1\n" % i for i in range(9)), b"".join(b"r%d,2\n" % i for i in range(9)))}, "", "en", tmp_path))
    assert "\u201cr0,1\u201d is now \u201cr0,2\u201d" in out and "and 5 more" in out
    long = "The company makes steel in four plants and sells to builders in nine countries, with a price of %s per tonne agreed for the whole of next year."
    out = " ".join(OC.of_files({"a.md": ((long % "410").encode(), (long % "395").encode())}, "", "en", tmp_path))
    assert "410" in out and "395" in out and len(out) < 260


def test_a_file_that_does_not_open_and_one_with_no_copy(tmp_path):
    assert "a.docx cannot be opened." in OC.of_files({"a.docx": (None, b"nonsense")}, "a.docx is ready", "en", tmp_path)
    assert OC.of_files({"a.md": (OC.UNKNOWN, b"some text")}, "", "en", tmp_path) == []                 # new or changed: not known


def test_what_is_on_no_line_of_the_job_sheet_is_named_as_that(tmp_path):
    out = OC.of_files({"letter.md": (b"Price 4,200\n", b"Price 3,900\n")}, "", "en", tmp_path, {"letter.md"})
    assert out == ["letter.md was also changed, which is not on the list of what you asked for: \u201cPrice 4,200\u201d is now \u201cPrice 3,900\u201d. Undo takes back everything from this turn."]


def test_long_or_odd_text_takes_no_time(tmp_path):
    t0 = time.time()
    rows = b"".join(b"row %d,%d\n" % (i, i) for i in range(15_000))
    OC.of_files({"a.csv": (rows, rows.replace(b"1", b"7")), "b.txt": (b"x" * 390_000, b"x" * 200_000 + b"y" + b"x" * 180_000)}, "x" * 60_000, "en", tmp_path)
    OC.of_nothing("a.md " + "x" * 60_000, "y." * 30_000, tmp_path, "", False, False, "en")
    assert time.time() - t0 < 6


def test_a_reply_in_another_script_and_one_that_breaks_off():
    assert "Chinese" in OC.other_language("What is the price?", "价格是四千二百欧元,从三月三日开始。", "en")
    assert not OC.other_language("Translate it into Chinese", "价格是四千二百欧元,从三月三日开始。", "en")
    assert OC.breaks_off("The fee is", None) and not OC.breaks_off("The fee is", "stop")


@pytest.mark.parametrize("asked,lang", [("Put the résumé in the folder", "en"), ("Mets la date dans le fichier", "fr"), ("غيّر التاريخ", "ar"), ("4,500", "en")])
def test_which_language_a_request_is_in(asked, lang):
    assert OC.tongue(asked) == lang


def test_plan_first_says_nothing(chat):
    chat.plan = True
    assert "No file" not in chat.ask("Change Acme to Globex in letter.md", "Plan: change the first line.")


# ---------------------------------------------------------------- the job sheet (docs/plan/finance/shape.md)
class _Job:
    """The two calls of the record that are used here, as shape.md describes them."""
    def __init__(self, *files, read=True):
        self.sheet = {"files": list(files), "decisions": [], "tasks": [], "read": read}

    def load(self, _):
        return self.sheet

    def judges(self, sheet):
        return bool(sheet and sheet["read"])


def _with(monkeypatch, job):
    import engines.review
    monkeypatch.setitem(sys.modules, "engines.review.job", job)
    monkeypatch.setattr(engines.review, "job", job, raising=False)


NOTE = "If nothing had to change, say so and why. If something had to, do it."


def test_an_open_line_and_no_changed_file_is_asked_about_once_and_neutrally(chat, monkeypatch):
    job = _Job({"id": "f1", "path": "letter.md", "state": "asked"})
    _with(monkeypatch, job)
    out = chat.ask("Fix letter.md if it is wrong", sh("cat letter.md"), "The letter is right.", "Nothing had to change: every date in it is right.")
    notes = [m["content"] for m in chat.messages if m["role"] == "user" and NOTE in str(m["content"])]
    assert len(notes) == 1 and "Make the change" not in notes[0]
    assert chat.posts == 3 and out == "Nothing had to change: every date in it is right.\n\nNo file was changed."     # the line is still open


def test_a_closed_line_is_quiet(chat, monkeypatch):
    _with(monkeypatch, _Job({"id": "f1", "path": "letter.md", "state": "dropped", "why": "it is right as it is"}))
    assert chat.ask("Fix letter.md if it is wrong", sh("cat letter.md"), "The letter is right.") == "The letter is right." and chat.posts == 2


@pytest.mark.parametrize("job", [_Job({"id": "f1", "path": "letter.md", "state": "asked"}, read=False), _Job()])
def test_without_a_sheet_a_model_read_nobody_is_sent_back(chat, monkeypatch, job):
    _with(monkeypatch, job)
    chat.ask("Fix letter.md", sh("cat letter.md"), DONE)
    assert chat.posts == 2


def test_a_change_the_sheet_does_not_have_is_told(chat, monkeypatch):
    _with(monkeypatch, _Job({"id": "f1", "path": "Memo.docx", "state": "made"}))
    assert "letter.md was also changed, which is not on the list" in chat.ask("Fix the memo", sh("sed -i s/Acme/Globex/ letter.md"), DONE)


def test_the_language_is_told_under_the_app_s_own_line_too(chat):
    """The "Checked:" line of a deck is English and hid a Chinese answer (bad models, "make a deck")."""
    a = chat
    a.last_look = {"line": "Checked: opened Board.pptx and looked at every page of it."}
    said = "\u4fee\u6539\u5df2\u7ecf\u5b8c\u6210\uff0c\u6240\u6709\u5185\u5bb9\u90fd\u5df2\u6309\u7167\u60a8\u7684\u8981\u6c42\u66f4\u65b0\u3002"
    a._asked_text = "Make a new deck from slides 1 and 3 of the board deck"
    assert a._outcome({}, said + "\n\n" + a.last_look["line"]).startswith("The answer came in Chinese")


def test_a_file_that_a_job_of_its_own_wrote_counts_as_changed(chat):
    """Not through a tool the journal sees: "No file was changed." would be false."""
    post = lambda: (time.sleep(0.01), open(os.path.join(chat.root, "letter.md"), "a").write("PS\n"))      # noqa: E731
    first = chat._run_tool
    chat._run_tool = lambda *a, **k: (first(*a, **k), post())[0]
    assert chat.ask("Update the letter", sh("cat Memo.docx > /dev/null"), "Done.") == "Done."


def test_a_long_unbroken_text_does_not_hold_up_the_turn(chat):
    """80,000 characters with no space or quote: looking for the names of Office files in them took two minutes."""
    call = {"function": {"name": "write_file", "arguments": json.dumps({"path": "big.txt", "content": "x" * 80_000})}}
    t = time.process_time()
    chat._same_file_looks([call], {})
    assert time.process_time() - t < 3
    assert [m.group(1).strip() for m in chat._LOOKED_FILE.finditer("python fix.py 'Q3 board.pptx'")] == ["Q3 board.pptx"]
