"""What meshpool said itself below an answer is known to the agent in the next turn, whichever agent runs the chat. "What does that note mean?" is the
natural next message, and the agent had never seen the note. It gets it as meshpool's word: not the person's, and no source for a figure."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ws17_acp import fake_acp, fake_pi, home  # noqa: E402,F401  (the fake outside agents)

from meshpool_harness import office_finish as OF  # noqa: E402
from meshpool_harness.agent import sources as SRC, voice as V  # noqa: E402
from meshpool_harness.ui import agent_api as A  # noqa: E402

LINE = "Please check: Loans.xlsx, sheet Book, C3 (Pellworm Dairy) says 12,800, not $11.34 million."


def _wait(s, turns):
    end = time.time() + 60
    while time.time() < end and not (s.state == "idle" and sum(e.get("type") == "turn_end" for e in s.events) >= turns):
        time.sleep(0.02)
    assert sum(e.get("type") == "turn_end" for e in s.events) >= turns, [e.get("type") for e in s.events][-12:]


@pytest.fixture
def once(monkeypatch):
    """The check at the end of the first turn has one line that no model could say in the answer's voice, and none in the second."""
    lines = [LINE]
    monkeypatch.setattr(OF, "enabled", lambda: True)
    monkeypatch.setattr(OF, "run", lambda *a, beside=None, **k: beside.extend(lines[:1]) or lines.clear() or "")
    monkeypatch.setattr(OF, "closing", lambda final, *a, **k: final)


def _asked_about_it(s, got):
    """Three turns: the note stands after the first answer, goes with the second message, and is not said again with the third."""
    s.send("First question")
    _wait(s, 1)
    kinds = [e.get("type") for e in s.events]
    at = next(i for i, e in enumerate(s.events) if e.get("about_reply"))
    assert s.events[at]["text"] == LINE and at > max(i for i, k in enumerate(kinds) if k == "assistant")
    s.send("What does that note mean?")
    _wait(s, 2)
    s.send("Thanks")
    _wait(s, 3)
    first, second, third = got()
    words, _, hidden = second.partition("\n\n\u200b")
    assert LINE not in first and words.endswith("What does that note mean?") and LINE in hidden and LINE not in third
    assert "The user did not write it" in hidden
    assert [e["text"] for e in s.events if e.get("type") == "user"][1] == "What does that note mean?"         # on the page only their words
    return second


def _outside(tmp_path, agent, manifest):
    s = A.Session(workdir=str(tmp_path / "proj"), mode="auto", harness="meshpool-work", kind="cowork", no_mcp=True)
    s.agent, s.harness = agent, {**s.harness, **manifest}
    agent.emit_cb = s.emit
    return s


def test_an_acp_agent_hears_the_note_with_the_next_message(fake_acp, home, once):  # noqa: F811
    make, calls, manifest = fake_acp
    s = _outside(home, make(mode="auto"), manifest)
    _asked_about_it(s, lambda: [c["params"]["prompt"][0]["text"] for c in calls("session/prompt")])


def test_pi_hears_the_note_with_the_next_message(fake_pi, home, once):  # noqa: F811
    make, rows = fake_pi
    s = _outside(home, make([]), {"id": "pi", "type": "pi", "name": "Pi"})
    log = lambda: [json.loads(x)["user"] for p in home.rglob("s.jsonl") for x in p.read_text().splitlines()]  # noqa: E731
    _asked_about_it(s, log)


def test_meshpools_own_agent_hears_the_note_with_the_next_message_and_takes_no_figure_from_it(tmp_path, monkeypatch):
    from meshpool_harness.agent import core
    from test_deck_state_followup import Model, text_of
    (tmp_path / "proj").mkdir()
    s = A.Session(workdir=str(tmp_path / "proj"), mode="auto", harness="meshpool-work", kind="cowork", no_mcp=True)
    m, lines = Model(monkeypatch, ["Done."] * 9), [LINE]

    def beside(self, g):
        while lines:
            self.emit({"type": "status", "about_reply": True, "text": lines.pop()})
    monkeypatch.setattr(core.Agent, "_beside", beside)

    def got():
        last = {}
        for b in m.bodies:
            said = [text_of(x) for x in b["messages"] if x.get("role") == "user"]
            for key in ("First question", "What does that note mean?", "Thanks"):
                last.setdefault(key, next((x for x in reversed(said) if x.startswith(key)), None)) if any(x.startswith(key) for x in said) else None
        return [last[k] for k in ("First question", "What does that note mean?", "Thanks")]
    second = _asked_about_it(s, got)
    assert SRC.own_words(second) == "What does that note mean?" and SRC.attached(second, tmp_path) == []


@pytest.mark.parametrize("events, there", [
    ([{"type": "user", "text": "a"}, {"type": "status", "about_reply": True, "text": LINE}, {"type": "turn_end"}], True),
    ([{"type": "user", "text": "a"}, {"type": "status", "about_reply": True, "text": LINE}, {"type": "turn_end"}, {"type": "user", "text": "b", "pre": True}], True),
    ([{"type": "status", "about_reply": True, "text": LINE}, {"type": "turn_end"}, {"type": "user", "text": "b"}, {"type": "turn_end"}], False),
    ([{"type": "user", "text": "a"}, {"type": "status", "text": "Searched the web: x"}, {"type": "turn_end"}], False), ([], False)])
def test_only_the_note_of_the_last_turn_goes_along(events, there):
    assert (LINE in V.shown_beside(events)) is there


def test_an_outside_agent_also_hears_what_stands_below_its_answer_on_the_page():
    events = [{"type": "user", "text": "a"}, {"type": "assistant", "text": "Le solde est de 5."}, {"type": "reply_trim", "text": "Le solde est de 5.\n\nVérifiez : 5, et non 6."}, {"type": "turn_end"}]
    assert "- Vérifiez : 5, et non 6." in V.shown_beside(events, outside=True) and V.shown_beside(events) == ""       # our own agent has it in its history
    events[2]["text"] = "Le solde est de 6."                # an answer put in other words is no note
    assert V.shown_beside(events, outside=True) == ""
