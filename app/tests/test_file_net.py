"""A request for a file ends with the file (file_net.py): an outside agent is sent back once, then the person is told.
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


def test_a_reply_that_asks_the_user_is_waiting_not_done():
    assert FN.asks_back("Which quarter should the deck cover?")
    assert FN.asks_back("I have the numbers. Do you want me to split it by region first")
    assert not FN.asks_back(REPLY)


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


def test_the_agent_is_sent_back_once_then_the_person_is_told(tmp_path):
    s = Stub(tmp_path, "Write me a two page Word report on water use", REPLY)
    assert s._file_net(0) == (FN.WRITE_NEXT, None)
    s.events = [{"type": "user", "text": FN.WRITE_NEXT}, {"type": "assistant", "text": REPLY}]
    assert s._file_net(0) is None
    assert any(e.get("type") == "error" and "No Word document was saved" in e["text"] for e in s.out)


def test_a_reply_is_never_saved_as_a_file(tmp_path):
    """The reply was saved as a document when the words of a request seemed to ask for one. 26 Dec 2026: a question about freight left a Word letter
    beside the right deck, and an attached PDF's name left a PDF of the reply beside the right note."""
    for ask in ("Slides like the October ones and the Excel table behind them, same report", "The note, one page, Word.\n\nAttached: SFA extract.pdf"):
        s = Stub(tmp_path, FN.WRITE_NEXT, REPLY)
        s._file_net_ask, s._file_net_since = ask, time.time()
        s._file_net(0)
        assert not list(tmp_path.iterdir()), ask


def test_nothing_happens_when_the_file_was_saved_or_the_agent_asked_back(tmp_path):
    assert Stub(tmp_path, "make me an excel of sales by month", "Saved Sales.xlsx.", ["Sales.xlsx"])._file_net(0) is None
    assert Stub(tmp_path, "build a deck on Q3", "Which quarter's numbers should I use?")._file_net(0) is None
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
