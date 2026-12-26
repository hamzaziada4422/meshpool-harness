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
    # what happened, in the words of the file
    ("Change Acme to Globex and the price to 5,000 in letter.md", [sh("sed -i s/Acme/Globex/ letter.md"), DONE],
     ["Changed in letter.md: \u201cDear Acme, we start on 3 March\u201d is now \u201cDear Globex, we start on 3 March\u201d. The rest of the text was not changed."]),
    ("Change Acme to Globex in letter.md", [sh("sed -i 's/Acme/Globex/;s/4,200/3,900/' letter.md"), DONE],
     ["\u201cPrice 4,200 EUR\u201d is now \u201cPrice 3,900 EUR\u201d"]),
    ("Fix the letter", [sh("sed -i '2d' letter.md"), DONE], ["\u201cPrice 4,200 EUR\u201d was removed"]),
    ("Fix the memo", [sh(f"{sys.executable} -c \"import docx; d=docx.Document('Memo.docx'); d.core_properties.author='x'; d.save('Memo.docx')\""), DONE],
     ["Memo.docx was saved again with the same text."]),
    ("Shorten letter.md", [sh(": > letter.md"), DONE], ["letter.md is empty."]),
    ("Save the memo as a PDF", [sh("printf '' > Memo.pdf"), DONE], ["Memo.pdf is empty."]),
    ("Change letter.md", [sh("cp letter.md letter_new.md"), DONE], ["letter_new.md has the same text as letter.md."]),
    ("Remove the letter", [sh("rm letter.md"), DONE], ["letter.md is not there any more."]),
    ("Write a teaser on Acme", [sh("echo 'Teaser on Acme' > teaser.md"), "teaser.md is ready."], ["teaser.md has 3 words."]),
])
def test_the_facts_stand_under_the_reply(chat, asked, steps, facts):
    out = chat.ask(asked, *steps)
    for f in facts:
        assert f in out
    assert out.startswith(steps[-1].split("\n")[0]) and "Not finished" not in out
    assert chat.posts == len(steps)                                    # and nobody was asked again


@pytest.mark.parametrize("asked,reply", [("Écris une note sur Acme", "La note est prête."), ("اكتب مذكرة عن Acme", "المذكرة جاهزة."),
                                         ("Schreib eine Notiz zu Acme", "Die Notiz ist fertig."), ("Write a memo on Acme", "The memo is ready.")])
def test_a_new_file_stands_on_its_card_and_not_in_the_reply(chat, asked, reply):
    """"New: acme.md." stood under the reply, in English also under one in another language. The card shows the file, and the reply is copied."""
    assert chat.ask(asked, sh("for i in 1 2 3 4 5 6; do echo Acme makes steel in four plants $i; done > acme.md"), reply) == reply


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
    assert out == reply and chat.posts == 2


def _told(tmp_path, make, old, new, name):
    a, b = tmp_path / ("a" + name), tmp_path / name
    make(a, *old[0], **old[1]), make(b, *new[0], **new[1])
    return " ".join(OC.of_files({name: (a.read_bytes(), b.read_bytes())}, "en", tmp_path))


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
    out = " ".join(OC.of_files({"c.csv": (b"".join(b"r%d,1\n" % i for i in range(9)), b"".join(b"r%d,2\n" % i for i in range(9)))}, "en", tmp_path))
    assert "\u201cr0,1\u201d is now \u201cr0,2\u201d" in out and "and 5 more" in out
    long = "The company makes steel in four plants and sells to builders in nine countries, with a price of %s per tonne agreed for the whole of next year."
    out = " ".join(OC.of_files({"a.md": ((long % "410").encode(), (long % "395").encode())}, "en", tmp_path))
    assert "410" in out and "395" in out and len(out) < 260


def test_a_file_that_does_not_open_and_one_with_no_copy(tmp_path):
    assert "a.docx cannot be opened." in OC.of_files({"a.docx": (None, b"nonsense")}, "en", tmp_path)
    assert OC.of_files({"a.md": (OC.UNKNOWN, b"some text")}, "en", tmp_path) == []                 # new or changed: not known


def test_what_is_on_no_line_of_the_job_sheet_is_named_as_that(tmp_path):
    out = OC.of_files({"letter.md": (b"Price 4,200\n", b"Price 3,900\n")}, "en", tmp_path, {"letter.md"})
    assert out == ["letter.md was also changed, which is not on the list of what you asked for: \u201cPrice 4,200\u201d is now \u201cPrice 3,900\u201d. Undo takes back everything from this turn."]


def test_long_or_odd_text_takes_no_time(tmp_path):
    t0 = time.time()
    rows = b"".join(b"row %d,%d\n" % (i, i) for i in range(15_000))
    OC.of_files({"a.csv": (rows, rows.replace(b"1", b"7")), "b.txt": (b"x" * 390_000, b"x" * 200_000 + b"y" + b"x" * 180_000)}, "en", tmp_path)
    OC.of_old([{"path": "a.md"}], "y." * 30_000, tmp_path, "z" * 60_000, {}, "en", (), "a.md " + "x" * 60_000)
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
def _sheet(chat, text, *files, read=True, change=None, tasks=(), work=True):
    """The chat's job sheet as a model wrote it from this message. change: what its lines say about a change, where the reader says so."""
    from engines.review import job
    from test_job_sheet import says
    lines = [{"kind": k, "what": w, "there": there, "quote": q, "source": "message", "limits": []} for k, w, there, q in files]
    job.begin(chat.dir, [text], chat.root, says({"files": lines, "tasks": [{"what": t, "quote": t, "source": "message"} for t in tasks], "work": work}) if read else None)
    assert bool(job.judges(job.load(chat.dir))) == (read and work)
    if change is not None:
        job.update(chat.dir, lambda s: [f.update(change=change) for f in s["files"]] and None)
    return job


FIX = "Correct the wrong date in Memo.docx"
MEMO = ("document", "memo", True, "Memo.docx")
THE_LETTER = ("document", "letter", True, "letter.md")
REFUSED = {"content": "", "tool_calls": [{"id": "c9", "type": "function", "function": {"name": "edit", "arguments": json.dumps(
    {"path": "letter.md", "old": "Heading: bilet", "new": "Heading: billed"})}}]}
FAILS = sh("python3 -c \"import sys; open('Memo.docx','rb').read(); sys.exit('no such heading')\" --save Memo.docx")
TODO = "Put 5 March in letter.md"


def test_an_edit_that_failed_is_asked_about_once_and_neutrally(chat):
    _sheet(chat, TODO, THE_LETTER, change=True)
    out = chat.ask(TODO, REFUSED, "The letter is right.", "Nothing had to change: the date in it is right.")
    notes = [m["content"] for m in chat.messages if m["role"] == "user" and "If nothing had to change, say so and why" in str(m["content"])]
    assert len(notes) == 1 and "letter.md (f1) is as it was" in notes[0] and "settle_decision" in notes[0] and "why_not" in notes[0]
    assert chat.posts == 3 and out == "Nothing had to change: the date in it is right.\n\nletter.md was not changed."


@pytest.mark.parametrize("asked,step,reply,line", [
    (TODO, None, DONE, "letter.md has not been opened or changed."),
    (TODO, sh("cat letter.md"), "The letter says 5 March.", "letter.md was not changed."),
    ("Remplace la date dans letter.md", None, "C\u2019est fait.", "letter.md n\u2019a été ni ouvert ni modifié."),
    ("غيّر التاريخ في letter.md", None, "تم التغيير.", "لم يُفتح letter.md ولم يتغير."),
    ("Setz in letter.md den 5. März ein", sh("cat letter.md"), "Der 5. März steht drin.", "letter.md was not changed."),
])
def test_a_change_the_sheet_wants_and_nobody_made_is_told(chat, asked, step, reply, line):
    _sheet(chat, asked, THE_LETTER, change=True)
    assert chat.ask(asked, *([step] if step else []), reply) == f"{reply}\n\n{line}" and chat.posts == 1 + bool(step)


LOOKS = sh("python3 -c \"import sys; sys.exit('no freight in ' + 'letter.md')\" letter.md")
NO_CHANGE = [("Vielen Dank, letter.md passt genau", None, "Gern!"), ("Grazie, letter.md era perfetto per la banca", None, "Prego!"),
             ("Tell me whether letter.md says who pays the freight", LOOKS, "It does not."), ("Sagt letter.md etwas zur Fracht", LOOKS, "Nein."),
             ("I sent letter.md to Mr Hill", None, "Good."), ("Does letter.md name a bank?", sh("grep -q bank letter.md"), "No, it does not.")]


@pytest.mark.parametrize("asked,step,reply", NO_CHANGE)
@pytest.mark.parametrize("sheet", ["none", "nothing to do", "a question", "on a line", "not to change"])
def test_a_message_that_asks_for_no_change_hears_of_none_and_sends_nobody_back(chat, asked, step, reply, sheet):
    """Read from the job sheet and not from the words. "not to change" is what the reader may say of a file it has a line for."""
    if sheet != "none":
        lines = [THE_LETTER] if sheet in ("on a line", "not to change") else []
        _sheet(chat, asked, *lines, work=sheet != "nothing to do", tasks=[asked] if sheet == "a question" else [], change=False if sheet == "not to change" else None)
    out = chat.ask(asked, *([step] if step else []), reply)
    assert chat.posts == 1 + bool(step)
    assert out == reply or not step and sheet in ("a question", "on a line", "not to change") and out == reply + "\n\n" + OC.say("unread", OC.tongue(asked), f="letter.md")


def test_an_answer_about_a_file_nobody_opened_says_so(chat):
    asked = "What growth does Memo.docx use?"
    _sheet(chat, asked, tasks=[asked])
    assert chat.ask(asked, "It uses 25%.") == "It uses 25%.\n\nMemo.docx has not been opened for this answer."


def test_a_line_closed_with_a_reason_is_quiet(chat):
    job = _sheet(chat, FIX, MEMO)
    job.look(s := job.load(chat.dir), chat.root)
    job.close(chat.dir, "f1", "The date is right as it is.")
    assert s["files"][0]["path"] == "Memo.docx"
    assert chat.ask(FIX, sh("cat Memo.docx > /dev/null"), "The date is right as it is.") == "The date is right as it is." and chat.posts == 2


@pytest.mark.parametrize("read", [True, False])
def test_nobody_is_sent_back_for_a_file_that_was_only_read(chat, read):
    """A line about a file that is there may want it checked or kept: that no step tried to write it is no unfinished work."""
    _sheet(chat, FIX, *([MEMO] if read else []), read=read)
    chat.ask(FIX, sh("cat Memo.docx > /dev/null"), "The date is right.")
    assert chat.posts == 2


def test_a_change_the_sheet_does_not_have_is_told(chat):
    _sheet(chat, "Fix Memo.docx", MEMO)
    from engines.review import job
    job.look(s := job.load(chat.dir), chat.root)
    job.save(chat.dir, s)
    assert "letter.md was also changed, which is not on the list" in chat.ask("Fix Memo.docx", sh("sed -i s/Acme/Globex/ letter.md"), DONE)


@pytest.mark.parametrize("asked,reply,line", [
    ("Make the heading say billed", "The heading now says billed.", "letter.md was not changed."),
    ("\u0627\u062c\u0639\u0644 \u0627\u0644\u0639\u0646\u0648\u0627\u0646 \u064a\u0642\u0648\u0644 \u0645\u0641\u0648\u062a\u0631", "\u0627\u0644\u0639\u0646\u0648\u0627\u0646 \u064a\u0642\u0648\u0644 \u0627\u0644\u0622\u0646 \u0645\u0641\u0648\u062a\u0631.",
     "\u0644\u0645 \u064a\u062a\u063a\u064a\u0631 letter.md."),
    ("Mets le mot factur\u00e9 dans le titre", "Le titre dit maintenant factur\u00e9.", "letter.md n\u2019a pas \u00e9t\u00e9 modifi\u00e9."),
])
@pytest.mark.parametrize("other", [False, True])
def test_an_edit_that_was_refused_is_told_beside_the_reply(chat, asked, reply, line, other):
    """A person read "the heading now says billed" as the answer, and every step of the turn had failed."""
    steps = [REFUSED] + ([sh("echo note > other.txt")] if other else [])           # another file that did change hides nothing
    _sheet(chat, asked, ("document", "letter", True, asked))
    out = chat.ask(asked, *steps, reply)
    assert chat.posts == len(steps) + 1                                     # the line does not say that a change is wanted: nobody is sent back
    assert out.startswith(reply + "\n\n") and out.endswith(line) and out.count("letter.md") == 1, out


def test_a_file_left_as_it_is_with_a_reason_is_told_once(chat):
    """The agent closed the line after a step that failed: the reason stands under the reply and says it already."""
    from types import SimpleNamespace as NS
    _sheet(chat, FIX, MEMO, change=True)
    chat.ask(FIX, FAILS, "The date is right.")
    chat._asked_text = FIX
    gate = NS(report={"missing": [{"rule": "asked:closed", "was": "kept", "file": "Memo.docx", "why": "The date is right as it is.", "sure": True, "back": False, "message": ""}]})
    first = next(i for i, m in enumerate(chat.messages) if m.get("tool_calls"))
    assert "Memo.docx" in chat._outcome({"msg0": first}, "The date is right.")
    assert "Memo.docx" not in chat._outcome({"msg0": first, "office_gate": gate}, "The date is right.")


@pytest.mark.parametrize("asked,reply", [
    ("What is the price in letter.md?", "letter.md gives a price of 4,200 EUR."),
    ("Check letter.md and tell me what you think", "letter.md is clear and short. The price is 4,200 EUR."),
    ("\u0645\u0627 \u0627\u0644\u0633\u0639\u0631 \u0641\u064a letter.md\u061f", "\u0627\u0644\u0633\u0639\u0631 \u0641\u064a letter.md \u0647\u0648 4,200."),
    ("Quel est le prix dans letter.md ?", "Le prix dans letter.md est de 4,200 EUR."),
])
def test_an_answer_about_a_file_that_was_only_read_gets_no_line(chat, asked, reply):
    assert chat.ask(asked, sh("cat letter.md"), reply) == reply


def test_the_language_is_told_under_the_app_s_own_line_too(chat):
    """The "Checked:" line of a deck is English and hid a Chinese answer (bad models, "make a deck")."""
    a = chat
    a.last_look = {"line": "Checked: opened Board.pptx and looked at every page of it."}
    said = "\u4fee\u6539\u5df2\u7ecf\u5b8c\u6210\uff0c\u6240\u6709\u5185\u5bb9\u90fd\u5df2\u6309\u7167\u60a8\u7684\u8981\u6c42\u66f4\u65b0\u3002"
    a._asked_text = "Make a new deck from slides 1 and 3 of the board deck"
    assert a._outcome({}, said + "\n\n" + a.last_look["line"]).startswith("The answer came in Chinese")


def test_a_file_that_a_job_of_its_own_wrote_counts_as_changed(chat):
    """Not through a tool the journal sees: "letter.md was not changed." would be false."""
    _sheet(chat, "Update letter.md", THE_LETTER, change=True)
    post = lambda: (time.sleep(0.01), open(os.path.join(chat.root, "letter.md"), "a").write("PS\n"))      # noqa: E731
    first = chat._run_tool
    chat._run_tool = lambda *a, **k: (first(*a, **k), post())[0]
    assert chat.ask("Update letter.md", sh("cat Memo.docx > /dev/null"), "Done.") == "Done."


def test_a_long_unbroken_text_does_not_hold_up_the_turn(chat):
    """80,000 characters with no space or quote: looking for the names of Office files in them took two minutes."""
    call = {"function": {"name": "write_file", "arguments": json.dumps({"path": "big.txt", "content": "x" * 80_000})}}
    t = time.process_time()
    chat._same_file_looks([call], {})
    assert time.process_time() - t < 3
    assert [m.group(1).strip() for m in chat._LOOKED_FILE.finditer("python fix.py 'Q3 board.pptx'")] == ["Q3 board.pptx"]
