"""A request for a file ends with the file (file_net.py): the agent is sent back once, then meshpool saves its reply.
Fictional content only."""
from __future__ import annotations

import threading
import time
from pathlib import Path

from meshpool_harness import file_net as FN
from meshpool_harness.ui import agent_api as AA

REPLY = ("# Water use in Harbor town\n\nThe town used 12% less water in 2026.\n\n| Month | Use (m3) | Change |\n"
         "|---|---|---|\n| Jan | 1,200 | 5% |\n| Feb | 1,100 | (8%) |\n\n- Leaks fixed\n- Meters installed")


def test_what_counts_as_asking_for_a_file():
    assert FN.wanted("make me an excel of sales by month") == ["spreadsheet"]
    assert FN.wanted("write a word memo on the merger") == ["document"]
    assert FN.wanted("build a deck on Q3") == ["presentation"]
    assert FN.wanted("what does row 5 in this excel say") == []
    assert FN.wanted("summarise report.pdf") == []
    assert FN.missing(["spreadsheet", "document"], ["out/Sales.xlsx"]) == ["document"]
    assert FN.missing(["document"], ["Memo.pdf"]) == []


def test_only_the_reader_says_that_the_agent_waits(tmp_path):
    """A question mark at the end, or "shall I", used to end it. The deck was then not missed after "Ready. Shall I shorten it?". Where nobody has read
    the reply, a question stands: the agent that asked "2024 or 2025?" was told to save the file at once."""
    from engines.review import job
    for i, (reply, waits, want) in enumerate([("Which quarter's numbers should I use?", True, None), ("Please send me the numbers of the third quarter.", True, None),
                                              ("The deck is ready. Would you like me to change anything?", False, (FN.WRITE_NEXT, None)), ("Which quarter's numbers should I use?", None, None),
                                              ("\u0623\u064a \u0631\u0628\u0639 \u062a\u0642\u0635\u062f\u061f", None, None), ("The numbers are at https://acme.example/q?id=3 now.", None, (FN.WRITE_NEXT, None))]):
        s = Stub(tmp_path, "build a deck on Q3", reply)
        s.id = f"chat-file-net-{i}"
        job.save(s.id, {**job._new(), "waits": waits})
        assert s._file_net(0) == want, reply


def test_the_reply_is_saved_as_the_files_asked_for(tmp_path):
    saved = FN.save_reply(tmp_path, ["document", "pdf", "spreadsheet", "presentation"], "write a report on water",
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
    job.save("chat-kinds", {**job._new(), "from": "model", "read": True, "files": [line]})
    assert FN.wanted(ask, "chat-kinds") == ["document"] and FN.wanted("make me an excel of sales", "chat-kinds") == ["document"]
    job.update("chat-kinds", lambda s: s["files"][0].update(path="memo.docx", state="made"))
    assert FN.wanted(ask, "chat-kinds") == ["document"] and FN.wanted(ask, "chat-kinds", still=True) == []
    s = Stub(tmp_path, ask, REPLY)
    s.id = "chat-kinds"
    assert s._file_net(0) is None and s.out == []


class Stub:
    _file_net = AA.Session._file_net
    _failed_jobs = AA.Session._failed_jobs             # this chat's builds that ended without a file (0.0.52)
    _JOB_KIND = AA.Session._JOB_KIND
    id = "chat-file-net-stub"

    def __init__(self, folder, said, reply, wrote=()):
        self.lock = threading.Lock()
        self.events = [{"type": "user", "text": said}, {"type": "assistant", "text": reply}]
        self.agent, self._stop_req, self.cp, self.workdir = object(), False, None, str(folder)
        self.goal, self.gs, self.t_turn, self.out = None, None, time.time(), []
        for w in wrote:
            (Path(folder) / w).write_text("x")

    def emit(self, ev):
        self.out.append(ev)


def test_the_agent_is_sent_back_once_then_meshpool_saves_the_reply(tmp_path):
    s = Stub(tmp_path, "Write me a two page Word report on water use", REPLY)
    assert s._file_net(0) == (FN.WRITE_NEXT, None)
    s.events = [{"type": "user", "text": FN.WRITE_NEXT}, {"type": "assistant", "text": REPLY}]
    assert s._file_net(0) is None
    assert (tmp_path / "Water use in Harbor town.docx").is_file()
    assert any("meshpool saved its reply" in str(e.get("text")) for e in s.out)


def test_nothing_happens_when_the_file_was_saved(tmp_path):
    assert Stub(tmp_path, "make me an excel of sales by month", "Saved Sales.xlsx.", ["Sales.xlsx"])._file_net(0) is None
    assert Stub(tmp_path, "what does row 5 in this excel say", "It says 12.")._file_net(0) is None
    s = Stub(tmp_path, "write a word memo", REPLY)
    s.events.append({"type": "interrupted"})
    assert s._file_net(0) is None


def test_a_deck_is_never_faked_from_a_reply(tmp_path):
    s = Stub(tmp_path, "build a deck on Q3", REPLY)
    assert s._file_net(0) == (FN.WRITE_NEXT, None)
    s.events = [{"type": "user", "text": FN.WRITE_NEXT}, {"type": "assistant", "text": REPLY}]
    assert s._file_net(0) is None
    assert not list(tmp_path.glob("*.pptx"))
    assert any(e.get("type") == "error" and "No deck was saved" in e["text"] for e in s.out)


def test_a_build_that_failed_says_why_itself_with_no_second_line(tmp_path):
    s = Stub(tmp_path, FN.WRITE_NEXT, REPLY)
    s._file_net_ask, s._file_net_since = "build a deck on Q3", time.time()
    s._failed_jobs = lambda: [{"job": "a", "engine": "slides", "error": "The deck could not be finished."}]
    assert s._file_net(0) is None and not [e for e in s.out if e.get("type") == "error"]


def test_a_build_that_already_ran_twice_is_not_sent_back_for_two_more(tmp_path):
    s = Stub(tmp_path, "build a deck on Q3", "The deck could not be finished because LibreOffice stopped.")
    twice = {"job": "a", "engine": "slides", "error": "The deck could not be finished.", "retried": True}
    s._failed_jobs = lambda: [twice]
    assert s._file_net(0) is None and s.out == []                          # _job_failed says why
    s._failed_jobs = lambda: [dict(twice, retried=False)]                  # an error the agent may put right
    assert s._file_net(0) == (FN.WRITE_NEXT, None)
    s = Stub(tmp_path, "build a deck on Q3 and an excel of the sales by month", "The deck could not be finished.")
    s._failed_jobs = lambda: [twice]                                       # the workbook was never tried
    assert s._file_net(0) == (FN.WRITE_NEXT, None)


def test_a_deck_to_be_exported_as_pdf_is_covered_by_its_build(tmp_path):
    twice = {"job": "a", "engine": "slides", "error": "The deck could not be finished.", "retried": True}
    s = Stub(tmp_path, "build a deck on Q3 and export it as PDF", "The deck could not be finished.")
    s._failed_jobs = lambda: [twice]
    assert s._file_net(0) is None and s.out == []                          # the PDF is made from the deck: no engine of its own
    s._failed_jobs = lambda: [dict(twice, retried=False)]
    assert s._file_net(0) == (FN.WRITE_NEXT, None)
    for ask in ("build a deck on Q3 and a word memo as PDF", "export the workbook as a pdf"):
        s = Stub(tmp_path, ask, "The deck could not be finished.")         # another file, or no deck asked for
        s._failed_jobs = lambda: [twice]
        assert not FN.wanted(ask) or s._file_net(0) == (FN.WRITE_NEXT, None), ask


def test_a_line_about_the_file_is_never_saved_as_the_file(tmp_path):
    from meshpool_harness import file_net as FN
    for reply in ("I saved it as Board memo.docx.", "Done. I created Budget.xlsx with all the figures.", ""):
        assert not FN.substance(reply)
        assert FN.save_reply(tmp_path, ["document", "spreadsheet", "pdf"], "write the board memo", reply) == []
    assert FN.substance("| a | b |\n|---|---|\n| 1 | 2 |")
    assert FN.substance("# Memo\n\n- one\n- two\n- three")
    assert list(tmp_path.iterdir()) == []
