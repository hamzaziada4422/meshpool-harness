"""What the screen reads from a chat's job sheet, and the lines a person changes on it (ui/job_api.py)."""
from __future__ import annotations

import time

import pytest

from meshpool_harness.ui import job_api as J
from tests.job_record import decision, file, read_job, write_job


class _Chat:
    """As much of a Session as job_api uses."""

    def __init__(self, sid: str, state: str = "idle"):
        self.id, self.state, self.harness, self.agent, self.notes, self.events = sid, state, {"type": "engine"}, None, [], []

    def note_undo(self, text):
        self.notes.append(text)

    def emit(self, ev):
        self.events.append(ev)


@pytest.fixture
def chat(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    write_job(tmp_path, "c1", files=[file("f1", "document", "Credit memo", limit=2), file("f2", "deck", "Slide", limit=1)], decisions=[decision("d1", "Lend?")],
              assumed=[{"what": "Currency", "value": "US dollars", "why": "the brief uses $"}])
    c = _Chat("c1")
    c.read = lambda: read_job(tmp_path, "c1")
    return c


def test_no_sheet_no_job(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    c = _Chat("none")
    assert J.view(c) is None
    J.seen(c)
    J.ended(c)
    assert c.events == []
    with pytest.raises(ValueError, match="no list of files"):
        J.change(c, {"op": "file", "id": "f1", "limit": 3})


def test_a_damaged_sheet_never_keeps_a_chat_from_opening(chat, tmp_path):
    (tmp_path / "runs" / "sessions" / "c1" / "job.json").write_text("{ not json")
    assert J.view(chat) is None


@pytest.mark.parametrize(("body", "said"), [
    ({"op": "file", "id": "f1", "limit": "3"}, "Credit memo, at most 3 pages (it was: Credit memo, at most 2 pages)."),
    ({"op": "file", "id": "f1", "limit": ""}, "Credit memo, no limit (it was: Credit memo, at most 2 pages)."),
    ({"op": "drop_file", "id": "f2"}, "Slide is no longer wanted. Do not make it."),
    ({"op": "ask", "id": "d1", "what": "Lend, and on what terms?"}, "The question is now: Lend, and on what terms? (it was: Lend?)"),
    ({"op": "assumed", "i": 0, "was": "Currency", "value": "euros"}, "Currency: euros, fixed by the person (assumed before: US dollars).")])
def test_a_change_is_said_to_the_agent(chat, body, said):
    assert J.change(chat, body)["said"] == said
    assert chat.notes and chat.notes[0].startswith(J.TAG) and said in chat.notes[0]


def test_the_same_line_saved_again_says_nothing(chat):
    J.change(chat, {"op": "file", "id": "f1", "what": "Credit memo", "limit": 2, "unit": "page"})
    assert chat.notes == []


@pytest.mark.parametrize("limit", ["two", "-1", "0.0", "9e9"])
def test_a_length_that_is_no_length_changes_nothing(chat, limit):
    with pytest.raises(ValueError, match="number"):
        J.change(chat, {"op": "file", "id": "f1", "limit": limit})
    assert chat.read()["files"][0]["limit"] == 2


def test_a_line_that_moved_is_not_mixed_up_with_another(chat):
    with pytest.raises(ValueError, match="no longer there"):
        J.change(chat, {"op": "assumed", "i": 0, "was": "Start date", "value": "x"})
    with pytest.raises(ValueError, match="no longer there"):
        J.change(chat, {"op": "file", "id": "f9", "limit": 1})


def test_what_the_person_left_out_is_not_told_back(chat):
    J.change(chat, {"op": "drop_file", "id": "f2"})
    v = J.view(chat)
    assert [f["id"] for f in v["files"]] == ["f1"] and [s["kind"] for s in v["settled"]] == ["assumed"]


def test_three_jobs_make_a_time(chat, tmp_path):
    assert J.usual(chat.read()["files"]) is None
    for i, took in enumerate((100, 300, 200)):
        write_job(tmp_path, "c1", files=[file("f1", "document", "Credit memo", state="made", took=took), file("f2", "deck", "Slide", state="made", took=0.5)])
        chat._job_began = 1.0
        J.done(chat)
        assert (J.usual(chat.read()["files"]) is None) == (i < 2)
    assert J.usual(chat.read()["files"]) == [100, 300]
    write_job(tmp_path, "c1", files=[file("f1", "document", "Credit memo", state="made"), file("f2", "deck", "Slide", state="failed")])
    chat._job_began = 1.0
    J.done(chat)                                                   # one not made: no time to go by
    assert J.usual(chat.read()["files"]) == [100, 300]


def test_a_turn_that_starts_as_the_last_one_ends_does_not_take_its_job(chat, tmp_path):
    """A queued message starts at once: the card "Working on 2 files" stood over it, though nothing was being made (GitHub, 27 Dec 2026)."""
    chat._turn_open, chat._turn_t0 = True, time.time()
    made = [file("f1", "document", "Credit memo", state="made"), file("f2", "deck", "Slide", state="made")]
    write_job(tmp_path, "c1", files=made)
    J.ended(chat)
    assert [e["type"] for e in chat.events] == ["job"]
    chat._turn_t0 = time.time()
    J.seen(chat)
    J.ended(chat)
    assert [e["type"] for e in chat.events] == ["job"]
    write_job(tmp_path, "c1", files=[*made, file("f3", "workbook", "Model")])          # a file is asked for in the new turn
    J.seen(chat)
    assert [e["type"] for e in chat.events] == ["job", "job"]
