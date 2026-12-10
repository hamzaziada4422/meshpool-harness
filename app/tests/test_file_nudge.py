"""A deck, paper, report or memo asked for, and the turn ends with the whole thing written in the chat and no file:
the turn is sent back once to build the file (stress run on the staging gateway, Dec 2026: the Ferrari board paper came
back as a 9,000-character chat reply in 56 seconds, with no file). Scripted model, no model calls."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import run_task  # noqa: E402
from meshpool_harness.agent import core as A  # noqa: E402

FERRARI = ("Should Ferrari acquire Pirelli? A board paper for Ferrari's CEO, at most 15 pages. Page one answers: "
           "acquire, partner or walk away, and why. Every number tied to a dated source.")
PAPER = "**Board paper: Ferrari / Pirelli**\n\n" + ("Ferrari should partner with Pirelli, not acquire it. " * 40)


def _script(monkeypatch, msgs, seen):
    it = iter(msgs)

    def fake_chat(self, turn):
        turn["calls"] += 1
        seen.append(json.loads(json.dumps(self.messages)))
        return next(it), False
    monkeypatch.setattr(A.Agent, "_chat", fake_chat)
    monkeypatch.setattr(A.Agent, "_office_makers", lambda self: ["make_deck", "make_document"])


def _nudges(msgs):
    return sum(m.get("role") == "user" and "this turn made none" in str(m.get("content")) for m in msgs)


def test_a_paper_written_in_the_chat_is_sent_back_once_to_build_the_file(tmp_path, monkeypatch):
    seen = []
    _script(monkeypatch, [{"role": "assistant", "content": PAPER}, {"role": "assistant", "content": PAPER},
                          {"role": "assistant", "content": PAPER}], seen)
    run_task(FERRARI, workdir=str(tmp_path), engine="agent")
    assert len(seen) == 2 and _nudges(seen[-1]) == 1, [_nudges(s) for s in seen]
    assert "make_deck, make_document" in str(seen[-1][-1].get("content"))


def test_no_nudge_when_a_file_was_written_this_turn(tmp_path, monkeypatch):
    """The paper was saved (by any tool: the tool sets differ by wire style) and the reply sums it up at length."""
    from docx import Document
    seen = []
    _script(monkeypatch, [{"role": "assistant", "content": PAPER}, {"role": "assistant", "content": PAPER}], seen)
    chat = A.Agent._chat

    def save_then_reply(self, turn):
        d = Document()
        d.add_paragraph("Ferrari should partner with Pirelli rather than acquire it.")
        d.save(Path(self.root) / "paper.docx")
        return chat(self, turn)
    monkeypatch.setattr(A.Agent, "_chat", save_then_reply)
    run_task(FERRARI, workdir=str(tmp_path), engine="agent")
    assert (tmp_path / "paper.docx").exists() and not _nudges(seen[-1])


def test_no_nudge_for_a_question_back_a_short_reply_or_a_plain_question(tmp_path, monkeypatch):
    for ask, reply in ((FERRARI, PAPER + "\n\nWhich currency should the paper use?"),
                       (FERRARI, "I can't reach any sources right now."),
                       ("What is the capital of Australia?", "Canberra. " * 200)):
        seen = []
        _script(monkeypatch, [{"role": "assistant", "content": reply}, {"role": "assistant", "content": reply}], seen)
        run_task(ask, workdir=str(tmp_path), engine="agent")
        assert len(seen) == 1 and not _nudges(seen[-1]), ask


def test_office_written_since(tmp_path):
    t0 = time.time()
    (tmp_path / "old.docx").write_text("x")
    os.utime(tmp_path / "old.docx", (t0 - 100, t0 - 100))
    assert not A._office_written_since(tmp_path, t0)
    (tmp_path / ".meshpool").mkdir()
    (tmp_path / ".meshpool" / "scratch.pptx").write_text("x")      # hidden folders are not the user's files
    assert not A._office_written_since(tmp_path, t0)
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "paper.pptx").write_text("x")
    assert A._office_written_since(tmp_path, t0)


def test_house_template_is_refused_for_a_new_deck_when_no_template_was_asked(tmp_path, monkeypatch):
    """"Turn sales.xlsx into a 6-slide board update" went to house_template + add_slides: five .pptx files. With no
    template, brand or logo in the user's words, house_template sends the model to make_deck."""
    from meshpool_harness.agent import office_mcp_server as S
    fn = S.TOOLS["house_template"][0]
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    S._CALL.asked = "Latest message:\nTurn sales.xlsx into a 6-slide board update on how the year went."
    try:
        out, failed = fn(slides="1,2", output=str(tmp_path / "board.pptx"))
        assert failed and "make_deck" in out and not (tmp_path / "board.pptx").exists()
        for asked in ("Make a 6-slide deck in our brand colours, navy #0B2545", "Build me a house template for decks"):
            S._CALL.asked = asked
            assert not S._no_template_asked(), asked
    finally:
        S._CALL.asked = None


def test_a_lean_work_chat_is_sent_to_office_task(monkeypatch):
    """A lean Work chat offers the office engines only through office_task: the check names it instead of staying
    silent (staging rerun: the Ferrari board paper still came back in the chat with no file)."""
    a = A.Agent.__new__(A.Agent)
    schema = [{"type": "function", "function": {"name": n}} for n in ("read_file", "web_research", "office_task")]
    monkeypatch.setattr(A.Agent, "tool_schemas", lambda self: schema)
    assert a._office_makers() == ["office_task"]
    schema.append({"type": "function", "function": {"name": "mcp__meshpool-office__make_deck"}})
    assert a._office_makers() == ["make_deck"]


def test_a_named_deliverable_never_goes_to_the_quick_chat_lane():
    """The chat lane has no office engines: the Ferrari board paper (pace "quick", three research words) went there
    and came back as a chat reply with no file, run after run."""
    import importlib
    R = importlib.import_module("meshpool_harness.hrouter.route")
    r = R._decide(FERRARI, [], None, "cowork")
    assert r.lane == "task" and r.spec != "chat", r
    q = R._decide("What is the capital of Australia?", [], None, "cowork")
    assert q.lane == "chat"


def test_the_check_runs_in_the_codex_wire_style_a_work_chat_uses(tmp_path, monkeypatch):
    seen = []
    _script(monkeypatch, [{"role": "assistant", "content": PAPER}] * 3, seen)
    monkeypatch.setattr(A.Agent, "_codex", lambda self: True)
    run_task(FERRARI, workdir=str(tmp_path), engine="agent")
    assert len(seen) == 2 and _nudges(seen[-1]) == 1


def test_a_reply_asking_for_a_base_deck_nobody_mentioned_is_sent_back(tmp_path, monkeypatch):
    ask = "Turn sales.xlsx into a 6-slide board update on how the year went."
    reply = ("I can create the 6-slide board update, but there isn't an existing PowerPoint deck to add the slides "
             "to. Please upload or provide the deck you want me to use as the base.")
    seen = []
    _script(monkeypatch, [{"role": "assistant", "content": reply}] * 3, seen)
    run_task(ask, workdir=str(tmp_path), engine="agent")
    assert len(seen) == 2 and _nudges(seen[-1]) == 1
    assert "needs no template or existing deck" in str(seen[-1][-1].get("content"))


def test_asking_for_the_template_the_user_named_is_not_sent_back():
    assert not A._asks_for_a_base("Please upload the template you mentioned.", "Build the deck on our brand template.")
    assert not A._asks_for_a_base("Which quarter should it cover?", "Make a 6-slide board update from sales.xlsx.")


def test_a_sentence_ending_in_a_file_name_is_not_listed_as_a_file(tmp_path):
    from meshpool_harness.core import deliver as D
    out = ("Telling the user: describe the file itself, in their words, with no qa.json in it.\n"
           "Saved to out/deck.pptx")
    evs = [{"type": "tool_end", "ok": True, "output": out}]
    got = D.paths_in_events(evs, tmp_path)
    assert len(got) == 1 and got[0].endswith("out/deck.pptx") and "qa.json" not in got[0]
