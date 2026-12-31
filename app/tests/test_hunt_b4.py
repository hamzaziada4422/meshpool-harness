"""Faults the standing hunt found, round 4: each test does what the person did."""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

from meshpool_harness import chat_rewind as CR
from meshpool_harness import deck_state as DS
from meshpool_harness import session_store as SS
from meshpool_harness.agent import compaction as K
from meshpool_harness.agent import core as A
from meshpool_harness.agent import finish_faults as FF
from meshpool_harness.checkpoints import Checkpoints
from meshpool_harness.ui import agent_api as API

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_deck_state_followup import make_deck  # noqa: E402
from tests.test_ledger017_review import _say, _session, env  # noqa: E402,F401
from tests.test_look_review import Model, agent, text_of  # noqa: E402
from tests.test_wf_ui018 import _fake_chat, app, page  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setattr(A, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MH_COMPACT_MODEL", "0")


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    return d


# z-4: a step reads many files, and the chat is long already

def _step(ids, texts):
    return ([{"role": "assistant", "content": "", "tool_calls": [
        {"id": i, "type": "function", "function": {"name": "read_document", "arguments": "{}"}} for i in ids]}]
        + [{"role": "tool", "tool_call_id": i, "content": t} for i, t in zip(ids, texts, strict=True)])


def _chat(fresh, older=6, old_size=8000):
    ms = [{"role": "system", "content": "s"}, {"role": "user", "content": "Compare these."}]
    for k in range(older):
        ms += _step([f"o{k}"], [f"OLD{k} " + "x" * old_size])
    return ms + _step([f"f{i}" for i in range(len(fresh))], fresh)


def _outputs(ms, first):
    return [m["content"] for m in ms if m.get("role") == "tool" and m["tool_call_id"].startswith(first)]


@pytest.mark.parametrize(("n", "size", "limit"), [(8, 8000, 80_000), (6, 24_000, 120_000), (13, 8000, 120_000), (2, 30_000, 50_000)])
def test_what_the_step_just_read_reaches_the_model_whole(n, size, limit):
    fresh = [f"FILE{i} " + "1234567 " * (size // 8) for i in range(n)]
    ms = _chat(fresh)
    A._shrink_context(ms, int(limit * 0.6))
    assert _outputs(ms, "f") == fresh
    assert all(t.startswith("[elided") for t in _outputs(ms, "o"))                 # the older ones make the room


def test_results_the_model_has_answered_to_are_shortened_as_before():
    ms = _chat(["y" * 8000] * 8) + [{"role": "assistant", "content": "All read."}, {"role": "user", "content": "And now?"}]
    A._shrink_context(ms, 1000)
    assert sum(t.startswith("[elided") for t in _outputs(ms, "f")) == 7


@pytest.mark.parametrize("note", [False, True])
def test_the_handoff_note_takes_the_older_steps_and_leaves_what_was_just_read(tmp_path, monkeypatch, note):
    fresh = [f"FILE{i} " + "y" * 9000 for i in range(13)]
    a = A.Agent(str(tmp_path), emit=lambda e: None)
    a.messages = _chat(fresh)
    if note:                                            # meshpool's own word after the results is no answer to them
        a.messages.append({"role": "user", "content": "[meshpool] About 60 s are left."})
    monkeypatch.setattr(a, "_ctx_window", lambda *x, **k: 200_000)
    monkeypatch.setattr(a, "hsettings", lambda: {"compact_chars": 60_000})
    a._maybe_compact()
    assert any(str(m["content"]).startswith(K.MARK) for m in a.messages) and not _outputs(a.messages, "o")
    assert _outputs(a.messages, "f") == fresh
    called = {c["id"] for m in a.messages for c in m.get("tool_calls") or []}
    assert called == {m["tool_call_id"] for m in a.messages if m["role"] == "tool"}


def test_a_request_the_service_refused_for_its_size_is_still_cut():
    fresh = ["z" * 90_000] * 3
    ms = _chat(fresh)
    A._shrink_context(ms, 0, hard=True)
    assert all(len(t) < 40_000 for t in _outputs(ms, "f")) and A._context_size(ms) < 130_000
    assert json.dumps(ms).count("[elided at compaction]") == 6
