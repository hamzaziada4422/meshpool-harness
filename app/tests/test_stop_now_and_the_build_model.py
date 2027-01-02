"""Stop now and the model for decks together. The turn that is left worked on the model chosen for decks; the chat goes on
with another agent, and that one is on the chat's own model, whenever the left turn comes back."""
import json
import threading
import time
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness.core import build_model as BM
from test_build_model_edges import DECK, chat, no_list, prices  # noqa: F401
from test_stop_now import READY, hung, posix  # noqa: F401
from test_ws09_turns import A, idle, wait_for  # noqa: F401
from test_ws17_acp import fake_acp, home  # noqa: F401


def _reads(agent, body):
    """A deck begins with a look at a file on a drive that does not answer."""
    if any(m["role"] == "tool" for m in body["messages"]) or "deck" not in str(body["messages"][-1]["content"]):
        return None
    return {"role": "assistant", "content": "Reading.", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": json.dumps({"path": "network/ledger.csv"})}}]}


def test_the_next_message_is_on_the_chats_own_model(chat, hung):  # noqa: F811
    s = chat("oak-large", reply=_reads, picked="ash-plain")
    s.send(DECK)
    assert hung.inside.wait(20)
    old = s.agent
    assert old.current_model() == "oak-large"
    s.stop(now=True)
    idle(s, READY)
    assert s.agent is not old and s.agent.model == s.agent.current_model() == "ash-plain"
    hung.free()
    assert chat.say(s, "What is the capital of France?") == ["ash-plain"]
    assert chat.say(s, "Make another deck, on rain") == ["oak-large"]
    assert s.agent.current_model() == "ash-plain"


def test_a_left_turn_that_reads_the_request_late_changes_nothing_for_the_next(chat, monkeypatch):  # noqa: F811
    s, inside, gate, real = chat("oak-large"), threading.Event(), threading.Event(), BM.builds
    ended = threading.Event()

    def slow(text, before=()):
        if text.startswith(DECK):
            inside.set()
            gate.wait(40)
        return real(text, before)
    monkeypatch.setattr(BM, "builds", slow)
    turn, build = {}, s._build_turn

    def watched(text):
        turn["told"] = build(text)
        ended.set()
        return turn["told"]
    monkeypatch.setattr(s, "_build_turn", watched)
    s.send(DECK)
    assert inside.wait(20)
    s.stop(now=True)
    idle(s, READY)
    new = s.agent
    ended.clear()
    gate.set()
    assert ended.wait(10)
    time.sleep(0.2)
    assert "_turn_makes" not in new.__dict__ and not s.__dict__.get("_after_user")
    assert chat.say(s, "What is the capital of France?") == ["tin-lite"]
    assert not chat.notices(s)


@posix
def test_an_outside_agent_goes_back_to_the_default(fake_acp, monkeypatch):  # noqa: F811
    """It stays on the last model it was told, also when its chat is opened again: the new one must name the default."""
    from meshpool_harness import harnesses as HR
    from meshpool_harness.ui import agent_api
    _, _, manifest = fake_acp
    monkeypatch.setenv("MH_AUTO_RESUME", "0")
    HR.add(json.dumps({k: manifest[k] for k in ("id", "name", "mode", "command", "args", "office", "share_mcp")}))
    s = agent_api.Session(str(Path(manifest["args"][0]).parent / "proj"), harness="fake", kind="cowork")
    old, gate = s.agent, threading.Event()
    try:
        wait_for(lambda: s.state == "idle", 20, "the agent")
        old = s.agent
        C.write({"MH_MODEL": "tin-lite"})
        monkeypatch.setenv("MH_MODEL", "tin-lite")
        s.agent.use_for_turn("oak-large")
        monkeypatch.setattr(s, "_build_turn", lambda text: None)               # (the fake has no models of ours to choose)
        inside = threading.Event()                                             # a step that no cancel and no restart ends
        old.send = lambda *a, **k: (inside.set(), gate.wait(40)) and ""
        s.send("SLOW job")
        assert inside.wait(20)
        s.stop(now=True)
        idle(s, 2 * READY)
        assert s.agent is not old and s.agent.model is None
        assert s.agent._model_wanted() == "tin-lite"
    finally:
        gate.set()
        s.close()
        old.close()
