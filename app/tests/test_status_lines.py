"""B8: the first minutes of a turn said only "Working". A turn says it is planning, and a research tool says what it
looks up, as plain status lines (job_stage events); MH_STATUS_LINES=0 turns them off."""
import time

import pytest

from meshpool_harness.agent import core
from meshpool_harness.agent.core import Agent


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")


def _run(tmp_path):
    evs = []
    a = Agent(str(tmp_path), mode="auto", emit=evs.append)
    a._post = lambda base, key, body, stream: ({"choices": [{"message": {"role": "assistant", "content": "done"},
                                                              "finish_reason": "stop"}], "usage": {}}, False)
    a.send("hello there")
    return evs


def test_a_turn_says_it_is_planning_first(tmp_path):
    evs = _run(tmp_path)
    stages = [e["text"] for e in evs if e.get("type") == "job_stage"]
    assert stages and stages[0].startswith("Reading your request"), stages


def test_status_lines_can_be_turned_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_STATUS_LINES", "0")
    assert not [e for e in _run(tmp_path) if e.get("type") == "job_stage"]


def test_a_research_tool_names_what_it_looks_up(tmp_path):
    evs = []
    a = Agent(str(tmp_path), mode="auto", emit=evs.append)
    a._status("Researching: water cycle")
    assert evs[-1] == {"type": "job_stage", "text": "Researching: water cycle"}
