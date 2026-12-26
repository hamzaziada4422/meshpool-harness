"""A request for a file ends with the file (file_net.py): the agent is sent back once, then meshpool saves its reply.
What was asked for stands on the job sheet a model has read. Without one the agent is asked, and no word of the message decides.
Fictional content only."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import file_net as FN
from meshpool_harness.ui import agent_api as AA
from test_ws09_turns import A, Turns, idle, mk, wait_for  # noqa: E402,F401

REPLY = ("# Water use in Harbor town\n\nThe town used 12% less water in 2026.\n\n| Month | Use (m3) | Change |\n"
         "|---|---|---|\n| Jan | 1,200 | 5% |\n| Feb | 1,100 | (8%) |\n\n- Leaks fixed\n- Meters installed")


KIND = {"xlsx": "workbook", "docx": "document", "pptx": "deck", "pdf": "pdf"}


def read(*exts, **more):
    """The chat's job sheet after a model has read a message that asks for these files."""
    from engines.review import job
    files = [{"id": f"f{i}", "kind": KIND[e], "what": KIND[e], "state": "asked", "path": ""} for i, e in enumerate(exts, 1)]
    return {**job._new(), "from": "model", "read": True, "files": files, "waits": False, **more}


def test_what_counts_as_asking_for_a_file():
    assert FN.wanted(read("xlsx")) == ["spreadsheet"] and FN.wanted(read("docx", "pdf")) == ["document", "pdf"] and FN.wanted(read("pptx")) == ["presentation"]
    assert FN.wanted(None) == FN.wanted(read()) == FN.wanted(read("pptx", now=False)) == []
    sheet = read("xlsx", "docx", "pptx", "pdf")
    for f, k in zip(sheet["files"], ("path", "held", "maybe", "closed")):
        f[k] = "x"
    assert FN.wanted(sheet, still=True) == [] and len(FN.wanted(sheet)) == 4
    assert FN.missing(["spreadsheet", "document"], ["out/Sales.xlsx"]) == ["document"]
    assert FN.missing(["document"], ["Memo.pdf"]) == []


@pytest.mark.parametrize("said,owed", [("OWED", True), ("owed.", True), ("**OWED**", True), ("DONE", False), ("", False), (None, False), ("Not OWED, DONE", False), ("I made the memo.", False),
                                       ("I think a file may be missing", False)])
def test_only_the_one_word_sends_the_agent_back(said, owed):
    assert FN.owes(said) is owed


def test_only_the_reader_says_that_the_agent_waits(tmp_path):
    """A question mark at the end, or "shall I", used to end it. The deck was then not missed after "Ready. Shall I shorten it?"."""
    for i, (reply, waits, want) in enumerate([("Which quarter's numbers should I use?", True, None), ("Please send me the numbers of the third quarter.", True, None),
                                              ("The deck is ready. Would you like me to change anything?", False, (FN.WRITE_NEXT, None)), ("The numbers are at https://acme.example/q?id=3 now.", None, (FN.WRITE_NEXT, None))]):
        assert Stub(tmp_path, "build a deck on Q3", reply, sheet=read("pptx", waits=waits), name=f"chat-file-net-{i}")._file_net(0) == want, reply


def test_the_reply_is_saved_as_the_files_asked_for(tmp_path):
    saved = FN.save_reply(tmp_path, ["document", "pdf", "spreadsheet", "presentation"], "Water use",
                          REPLY)
    assert sorted(p.suffix for p in saved) == [".docx", ".pdf", ".xlsx"]
    from openpyxl import load_workbook
    ws = load_workbook(next(p for p in saved if p.suffix == ".xlsx")).active
    assert [c.value for c in ws[1]] == ["Month", "Use (m3)", "Change"]
    assert ws["B2"].value == 1200 and abs(ws["C3"].value + 0.08) < 1e-9
    assert FN.save_reply(tmp_path, ["spreadsheet"], "x", "No table here.") == []


def test_the_kind_of_file_comes_from_the_job_sheet(tmp_path):
    """The words say "model" and "figures" and a memo is wanted: nobody is told that a workbook is asked for or missing."""
    from engines.review import job
    from meshpool_harness import capabilities as CAP
    from meshpool_harness import chat_text as CHAT
    ask = "Write a Word memo on what the figures in our Excel model and the financial model say"
    for note in (CHAT.file_note(["spreadsheet", "document"], ask), CAP.note(["spreadsheet", "document"], asked=ask)):
        assert note and "asks for a" not in note and "asks for E" not in note and "in this note" in note + "in this note" * ("not this note" in note)
    line = {"id": "f1", "kind": "document", "what": "memo", "state": "asked", "path": ""}
    s = Stub(tmp_path, ask, REPLY, sheet=read(files=[line]), name="chat-kinds")
    assert FN.wanted(FN.known("chat-kinds")) == ["document"]
    job.update("chat-kinds", lambda s: s["files"][0].update(path="memo.docx", state="made"))
    assert FN.wanted(FN.known("chat-kinds")) == ["document"] and FN.wanted(FN.known("chat-kinds"), still=True) == []
    assert s._file_net(0) is None and s.out == []


class Stub:
    _file_net, _turn_files, save_reply = AA.Session._file_net, AA.Session._turn_files, AA.Session.save_reply
    _failed_jobs = AA.Session._failed_jobs             # this chat's builds that ended without a file (0.0.52)
    _JOB_KIND = AA.Session._JOB_KIND

    def __init__(self, folder, said, reply, wrote=(), sheet=None, name=""):
        from engines.review import job
        self.id = name or f"net-{folder.name}"
        job.save(self.id, sheet or job._new())
        self.lock = threading.Lock()
        self.events = [{"type": "user", "text": said}, {"type": "assistant", "text": reply}]
        self.agent, self._stop_req, self.cp, self.workdir = object(), False, None, str(folder)
        self.goal, self.gs, self.plan, self.t_turn, self.out = None, None, False, time.time(), []
        for w in wrote:
            (Path(folder) / w).write_text("x")

    def emit(self, ev):
        self.out.append(ev)


def test_the_agent_is_sent_back_once_then_meshpool_saves_the_reply(tmp_path):
    s = Stub(tmp_path, "Write me a two page Word report on water use", REPLY, sheet=read("docx"))
    assert s._file_net(0) == (FN.WRITE_NEXT, None)
    s.events = [{"type": "user", "text": FN.WRITE_NEXT}, {"type": "assistant", "text": REPLY}]
    assert s._file_net(0) is None
    assert (tmp_path / "Water use in Harbor town.docx").is_file()
    assert any("meshpool saved its reply" in str(e.get("text")) for e in s.out)


def test_nothing_happens_when_the_file_was_saved(tmp_path):
    assert Stub(tmp_path, "make me an excel of sales by month", "Saved Sales.xlsx.", ["Sales.xlsx"], read("xlsx"))._file_net(0) is None
    assert Stub(tmp_path, "what does row 5 in this excel say", "It says 12.", sheet=read())._file_net(0) is None
    s = Stub(tmp_path, "write a word memo", REPLY, sheet=read("docx"))
    s.events.append({"type": "interrupted"})
    assert s._file_net(0) is None


def test_a_deck_is_never_faked_from_a_reply(tmp_path):
    s = Stub(tmp_path, "build a deck on Q3", REPLY, sheet=read("pptx"))
    assert s._file_net(0) == (FN.WRITE_NEXT, None)
    s.events = [{"type": "user", "text": FN.WRITE_NEXT}, {"type": "assistant", "text": REPLY}]
    assert s._file_net(0) is None
    assert not list(tmp_path.glob("*.pptx"))
    assert any(e.get("type") == "error" and "No deck was saved" in e["text"] for e in s.out)


def test_a_build_that_failed_says_why_itself_with_no_second_line(tmp_path):
    s = Stub(tmp_path, FN.WRITE_NEXT, REPLY, sheet=read("pptx"))
    s._file_net_since = time.time()
    s._failed_jobs = lambda: [{"job": "a", "engine": "slides", "error": "The deck could not be finished."}]
    assert s._file_net(0) is None and not [e for e in s.out if e.get("type") == "error"]


def test_a_build_that_already_ran_twice_is_not_sent_back_for_two_more(tmp_path):
    s = Stub(tmp_path, "build a deck on Q3", "The deck could not be finished because LibreOffice stopped.", sheet=read("pptx"))
    twice = {"job": "a", "engine": "slides", "error": "The deck could not be finished.", "retried": True}
    s._failed_jobs = lambda: [twice]
    assert s._file_net(0) is None and s.out == []                          # _job_failed says why
    s._failed_jobs = lambda: [dict(twice, retried=False)]                  # an error the agent may put right
    assert s._file_net(0) == (FN.WRITE_NEXT, None)
    s = Stub(tmp_path, "build a deck on Q3 and an excel of the sales by month", "The deck could not be finished.", sheet=read("pptx", "xlsx"))
    s._failed_jobs = lambda: [twice]                                       # the workbook was never tried
    assert s._file_net(0) == (FN.WRITE_NEXT, None)


def test_a_deck_to_be_exported_as_pdf_is_covered_by_its_build(tmp_path):
    twice = {"job": "a", "engine": "slides", "error": "The deck could not be finished.", "retried": True}
    s = Stub(tmp_path, "build a deck on Q3 and export it as PDF", "The deck could not be finished.", sheet=read("pptx", "pdf"))
    s._failed_jobs = lambda: [twice]
    assert s._file_net(0) is None and s.out == []                          # the PDF is made from the deck: no engine of its own
    s._failed_jobs = lambda: [dict(twice, retried=False)]
    assert s._file_net(0) == (FN.WRITE_NEXT, None)
    for exts in (("pptx", "docx"), ("pdf",)):
        s = Stub(tmp_path, "", "The deck could not be finished.", sheet=read(*exts))         # another file, or no deck asked for
        s._failed_jobs = lambda: [twice]
        assert s._file_net(0) == (FN.WRITE_NEXT, None), exts


def test_a_line_about_the_file_is_never_saved_as_the_file(tmp_path):
    from meshpool_harness import file_net as FN
    for reply in ("I saved it as Board memo.docx.", "Done. I created Budget.xlsx with all the figures.", ""):
        assert not FN.substance(reply)
        assert FN.save_reply(tmp_path, ["document", "spreadsheet", "pdf"], "write the board memo", reply) == []
    assert FN.substance("| a | b |\n|---|---|\n| 1 | 2 |")
    assert FN.substance("# Memo\n\n- one\n- two\n- three")
    assert list(tmp_path.iterdir()) == []


MEMO = ("# Acme Pumps\n\n## Why now?\n\nThe town bought 40 pumps in 2026 and pays within 60 days. Cover is 2.1x.\n\n## What we propose\n\nA loan of 30m over five years, with a "
        "covenant on cover.\n\n- Cover stays above 1.5x\n- Reports every quarter")
PLAIN = "Acme Pumps sells to towns. " * 12 + "\n\n" + "The committee asked what changed. " * 12


def _turns(folder, said, *replies, inside=False, makes=(), sheet=None):
    """The end of the turn with each reply in turn, as the chat runs it: (how often the agent was sent back, what the person sees)."""
    s = Stub(folder, said, replies[0], makes, sheet)
    if inside:
        s.agent = type("Own", (AA.Agent,), {"__init__": lambda self: None, "_stop": False})()
    back = 0
    for reply in [*replies[1:], replies[-1], replies[-1]]:
        go = s._file_net(0)
        if go is None:
            break
        back += 1
        s.events = [{"type": "user", "text": go[0]}, {"type": "assistant", "text": reply}]
    return back, " ".join(str(e.get("text")) for e in s.out)


TEXTS = {
    "heading": MEMO, "quotation": PLAIN + '\n\nHe wrote: "Why now?"', "table": PLAIN + "\n\n| Question | Answer |\n|---|---|\n| Why now? | The town pays |\n| Is it safe? | Yes |",
    "offer": MEMO + "\n\nShall I also send it to the board?", "bold heading": PLAIN + "\n\n**Why now?**\n\n" + PLAIN, "heading ar": MEMO.replace("Why now?", "\u0644\u0645\u0627\u0630\u0627 \u0627\u0644\u0622\u0646\u061f"),
    "offer ar": MEMO + "\n\n\u0647\u0644 \u0623\u0631\u0633\u0644\u0647\u0627\u061f", "heading fr": MEMO.replace("Why now?", "Pourquoi maintenant ?"),
    "offer fr": MEMO + "\n\nDois-je aussi l\u2019envoyer au conseil ?"}
QUESTIONS = [
    "Which year do you mean?", "There are two companies in the folder, Acme Pumps Ltd and Acme Pumps Holding. Which of the two do you want the memo on?",
    "Two things before I write it:\n\n1. Which year do you mean, 2024 or 2025?\n2. Is it for the board or for the bank?", "- Which year?\n- Which company?\n- Who reads it?\n- How long?",
    "Which year do you mean? I start as soon as I know.", "\u0623\u064a \u0633\u0646\u0629 \u062a\u0642\u0635\u062f\u061f", "Quelle ann\u00e9e voulez-vous\u00a0?", "\u60a8\u6307\u54ea\u4e00\u5e74\uff1f",
    "**Which year do you mean?**"]


@pytest.mark.parametrize("inside", [False, True])
@pytest.mark.parametrize("name", TEXTS)
def test_a_finished_text_with_a_question_in_it_still_ends_with_the_file(tmp_path, name, inside):
    """One question mark anywhere left the person without the file and without a word."""
    back, seen = _turns(tmp_path, "Write a Word memo on Acme Pumps", TEXTS[name], inside=inside, sheet=read("docx"))
    assert len(list(tmp_path.glob("*.docx"))) == 1 and "meshpool saved its reply" in seen and back <= 1


@pytest.mark.parametrize("inside", [False, True])
@pytest.mark.parametrize("reply", QUESTIONS)
def test_a_question_to_the_person_stands(tmp_path, reply, inside):
    assert _turns(tmp_path, "Write a Word memo on Acme Pumps", reply, inside=inside, sheet=read("docx", waits=True)) == (0, "") and not list(tmp_path.iterdir())


@pytest.mark.parametrize("inside", [False, True])
@pytest.mark.parametrize("reply", [*TEXTS.values(), *QUESTIONS])
def test_nothing_is_made_or_missed_from_words_alone(tmp_path, reply, inside):
    """Nobody has read the request: neither its words nor a question mark in the reply decide. The turn is marked for _late, which asks the agent."""
    s = Stub(tmp_path, "Write a Word memo on Acme Pumps", reply)
    if inside:
        s.agent = type("Own", (AA.Agent,), {"__init__": lambda self: None, "_stop": False})()
    assert s._file_net(0) is None and s._unread == 0 and s.out == [] and not list(tmp_path.iterdir())


RENT = ("hello can you tell me whos paid the rent this month, ive got a photo of the list and the statement from the building society. my son does the tax and he wants a little table to go in an "
        "email, who should pay what in december, whos paid and whats still missing\n\nAttached files (in Downloads): IMG_2207.jpg, Statement_Dec.pdf")
RENTS = "Everyone has paid December's rent except the garage.\n\n| Property | Due | Paid |\n|---|---|---|\n| Flat 1 | 1,150 | 1,150 |\n| Garage | 95 | 0 |\n\nTwo things to know:\n- One\n- Two\n- Three"
REPORT = ("Hello, I need same report like October but for November please. It is for management meeting on Tuesday. Slides like the October ones and the Excel table behind them. Trial balance, "
          "budget and mail from accounting are here.\n\nAttached files (in Downloads): October.pptx, TB.xlsx, Mail.docx")


def late(A, monkeypatch, *replies, says="", sheet=None, on_send=None, ask="Write a Word memo on Acme Pumps"):
    """A turn that ends before anybody has read its message, in the real chat: (chat, its turns, the questions to the agent the person does not see)."""
    from engines.review import job
    monkeypatch.setattr(FN, "ASK", True)
    s = mk(A)
    s.kind = "work"
    t, asked = Turns(s, hold=False, on_send=on_send), []
    send = t.send

    def go(body, images=None):
        t.reply = replies[min(len(t.sent), len(replies) - 1)]
        if sheet:
            job.save(s.id, sheet if not t.sent or body.startswith(FN.WRITE_NEXT) else read(turn="2"))        # the next message has a sheet of its own
        return send(body, images)
    s.agent.send = go

    def answer(q):
        asked.append(q)
        if isinstance(says, Exception):
            raise says
        return says
    s.agent.side_question = answer
    s.send(ask)
    wait_for(lambda: t.sent, what="the turn")
    idle(s)
    return s, t, asked


def seen(s):
    return " ".join(str(e.get("text") or "") for e in s.events if e.get("type") not in ("user", "assistant") or not str(e.get("text") or "").startswith("[meshpool"))


def test_without_a_reading_the_agent_says_whether_it_owes_a_file(A, monkeypatch):
    s, t, asked = late(A, monkeypatch, "I will write the memo.", "Saved.", says="OWED", on_send=lambda n: n == 1 and (Path(A.PROJ) / "Memo.docx").write_text("x"))
    wait_for(lambda: len(t.sent) == 2, what="the second turn")
    idle(s)
    time.sleep(0.4)
    assert t.sent[1].startswith(FN.WRITE_NEXT) and len(asked) == 1 and "Files made for the last message: none" in asked[0] and len(t.sent) == 2
    assert "[meshpool, not the person] A question" not in " ".join(str(e.get("text")) for e in s.events)       # the question is not in the chat


@pytest.mark.parametrize("says", ["DONE", "", "I made everything you asked for.", ValueError("the gateway does not answer")])
@pytest.mark.parametrize("reply", [MEMO, "Which year do you mean?", RENTS])
def test_without_a_reading_the_reply_stands_unless_the_agent_says_so(A, monkeypatch, reply, says):
    s, t, asked = late(A, monkeypatch, reply, says=says, ask=RENT if reply == RENTS else "Write a Word memo on Acme Pumps")
    wait_for(lambda: asked, what="the question")
    time.sleep(0.4)
    assert len(t.sent) == 1 and len(asked) == 1 and "No " not in seen(s) and "saved" not in seen(s) and not list(Path(A.PROJ).glob("*.*"))


def test_a_second_turn_that_saves_nothing_ends_it_too(A, monkeypatch):
    """OWED sends the agent back once. A reply to that is not made into a file either, and nothing goes round in circles."""
    s, t, asked = late(A, monkeypatch, MEMO, says="OWED")
    wait_for(lambda: len(t.sent) == 2, what="the second turn")
    idle(s)
    time.sleep(0.6)
    assert len(t.sent) == 2 and len(asked) == 1 and not list(Path(A.PROJ).glob("*.docx"))


@pytest.mark.parametrize("ask", ["\u0e17\u0e33\u0e40\u0e1b\u0e47\u0e19\u0e44\u0e1f\u0e25\u0e4c\u0e40\u0e27\u0e34\u0e23\u0e4c\u0e14\u0e43\u0e2b\u0e49\u0e2b\u0e19\u0e48\u0e2d\u0e22", "\u628a\u5b83\u505a\u6210Word\u6587\u4ef6",
                                 "Bunu Word yap", "\u0421\u0434\u0435\u043b\u0430\u0439 \u044d\u0442\u043e \u0432 Word", "\u0627\u062c\u0639\u0644\u0647\u0627 \u0645\u0644\u0641 Word"])
def test_a_short_message_whose_reading_comes_later_is_taken_up_again(A, monkeypatch, ask):
    """Thai, Chinese, Turkish, Russian and Arabic: the turn ends at once with "I will prepare it", and the reading that says a file is owed comes after it."""
    from engines.review import job
    s, t, asked = late(A, monkeypatch, "I will prepare it.", "Saved.", sheet=read("docx", waits=None, little=True, read=False, reading=time.time(), reader=job._ME), ask=ask,
                       on_send=lambda n: n == 1 and (Path(A.PROJ) / "Memo.docx").write_text("x"))
    time.sleep(0.3)
    assert len(t.sent) == 1 and s.state == "idle"                          # the turn is over; the reading goes on
    job.update(s.id, lambda j: j.update(read=True, reading=0))
    wait_for(lambda: len(t.sent) == 2, what="the turn that saves the file")
    idle(s)
    assert t.sent[1].startswith(FN.WRITE_NEXT) and asked == []


def test_the_persons_next_message_ends_the_wait_for_a_reading(A, monkeypatch):
    from engines.review import job
    s, t, asked = late(A, monkeypatch, "I will prepare it.", sheet=read("docx", waits=None, little=True, read=False, reading=time.time(), reader=job._ME), ask="Bunu Word yap")
    s.send("Never mind, tell me the total")
    wait_for(lambda: len(t.sent) == 2, what="the next message")
    time.sleep(0.6)
    assert not any(x.startswith(FN.WRITE_NEXT) for x in t.sent)


@pytest.mark.parametrize("inside", [False, True])
def test_no_third_file_beside_the_slides_and_the_workbook(tmp_path, inside):
    """ "Same report ... slides and the Excel" was guessed to want a Word document too: it was made from the reply."""
    done = "The November report is ready.\n\n" + REPLY
    assert _turns(tmp_path, REPORT, done, inside=inside, makes=("November.pptx", "November.xlsx"), sheet=read("pptx", "xlsx")) == (0, "") and not list(tmp_path.glob("*.docx"))


def test_the_name_comes_from_the_text_or_the_sheet_never_from_the_message(tmp_path):
    line = {"id": "f1", "kind": "document", "what": "credit note on Acme", "state": "asked", "path": ""}
    body = "Acme makes pumps. It sells to towns.\n\n| Year | Sales |\n|---|---|\n| 2026 | 58 |"
    for i, (reply, what, want) in enumerate([(body, "credit note on Acme", "Credit note on Acme.docx"), (body, "", "Acme makes pumps.docx"), (REPLY, "", "Water use in Harbor town.docx")]):
        (d := tmp_path / f"n{i}").mkdir()
        _turns(d, "hello can you please write me a word memo on them", reply, sheet=read(files=[{**line, "what": what}]))
        assert [p.name for p in d.glob("*.docx")] == [want]


def test_a_reply_is_saved_when_the_person_clicks_it(tmp_path):
    """Save as Word, PDF or Excel under a reply: also one that is only a line, for they asked for it."""
    s = Stub(tmp_path, "What is cover?", "Cover is 2.1x.")
    assert [p.suffix for p in s.save_reply("Cover is 2.1x.", ["document"], anyhow=True)] == [".docx"] and s.save_reply("Cover is 2.1x.", ["document"]) == []
    assert [p.suffix for p in s.save_reply(REPLY, ["spreadsheet"], anyhow=True)] == [".xlsx"] and s.save_reply("No table.", ["spreadsheet"], anyhow=True) == []
