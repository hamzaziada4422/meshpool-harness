"""Swarm item T3, whole turns written by its reviewer: several commands in one reply are each judged by the folder as
the one before left it, and a big file Full access deletes unasked really comes back."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness.agent.core import Agent  # noqa: E402
from tests.test_unasked_folder_commands import _agent, _env, proj  # noqa: E402,F401 - fixtures

pytestmark = pytest.mark.skipif(os.name == "nt", reason="a POSIX shell")


def _turn(a, monkeypatch, cmds):
    """One reply with every command in it, then the answer."""
    replies = [{"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": json.dumps({"command": c})}}
        for i, c in enumerate(cmds)]}, {"role": "assistant", "content": "Done."}]
    monkeypatch.setattr(Agent, "_post", lambda self, base, key, body, stream: (
        {"choices": [{"message": replies.pop(0), "finish_reason": "stop"}],
         "usage": {"prompt_tokens": 1, "completion_tokens": 1}}, False))
    a.checkpoint.begin_turn("t", len(a.messages), 0)
    a.send("Tidy the files in this folder.")
    a.checkpoint.end_turn()


def test_two_renames_to_one_name_in_one_reply_ask_for_the_second(proj, tmp_path, monkeypatch):  # noqa: F811
    a, ask = _agent(proj, tmp_path)
    _turn(a, monkeypatch, ["mv a.txt new.txt", "mv b.txt new.txt"])
    assert len(ask.titles) == 1 and "b.txt" in ask.titles[0]
    assert (proj / "new.txt").read_text() == "the user's a.txt" and (proj / "b.txt").is_file()


def test_a_big_file_full_access_deletes_unasked_comes_back(proj, tmp_path, monkeypatch):  # noqa: F811
    data = os.urandom(3_000_000)
    (proj / "deck.pptx").write_bytes(data)
    a, ask = _agent(proj, tmp_path, mode="auto")
    _turn(a, monkeypatch, ["rm deck.pptx"])
    assert ask.titles == [] and not (proj / "deck.pptx").exists()
    a.checkpoint.revert_to_before(1)
    assert (proj / "deck.pptx").read_bytes() == data
