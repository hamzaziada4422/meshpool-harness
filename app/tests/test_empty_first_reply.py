"""The first reply of a turn comes back empty: the same request goes out once more, then the person is told."""
import pytest

from meshpool_harness.agent import core


@pytest.mark.parametrize("replies,calls,final", [(["", "Hello."], 2, "Hello."), (["", "", ""], 2, ""), (["Hello."], 1, "Hello.")])
def test_an_empty_first_reply_is_asked_for_once_more(tmp_path, monkeypatch, replies, calls, final):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    events, sent = [], []
    a = core.Agent(str(tmp_path), mode="auto", emit=events.append)

    def post(base, key, body, stream):
        sent.append([m["role"] for m in body["messages"]])
        return {"choices": [{"message": {"role": "assistant", "content": replies[len(sent) - 1]}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    assert a.send("hi") == final and len(sent) == calls
    assert all(s == sent[0] for s in sent)                                    # nothing was added to the chat for it
    assert any("empty reply" in str(e.get("text")) for e in events if e["type"] == "error") is (not final)


def _agent(tmp_path, monkeypatch, reply):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "s")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setattr(core.Agent, "_sleep", lambda *a, **k: None)
    events, sent = [], []
    a = core.Agent(str(tmp_path), mode="bypass", emit=events.append)
    a._post = lambda *x: (sent.append(1), (reply(len(sent)), False))[1]
    return a, events, sent


@pytest.mark.parametrize("finish", ["refusal", "safety", "SAFETY", "PROHIBITED_CONTENT", "blocked", "recitation"])
def test_a_reply_the_provider_declined_is_not_asked_for_again(tmp_path, monkeypatch, finish):
    a, _, sent = _agent(tmp_path, monkeypatch, lambda n: {"choices": [{"message": {"role": "assistant", "content": ""}, "finish_reason": finish}], "usage": {}})
    assert "declined to answer" in a.send("hi") and len(sent) == 1


def test_a_reply_a_filter_emptied_is_asked_for_once_more_not_nine_times(tmp_path, monkeypatch):
    a, events, sent = _agent(tmp_path, monkeypatch, lambda n: {"choices": [{"message": {"role": "assistant", "content": ""}, "finish_reason": "content_filter"}], "usage": {}})
    try:
        out = a.send("hi")
    except RuntimeError as e:
        out = str(e)
    assert len(sent) <= 2 and "content filter" in out + "".join(str(e.get("text")) for e in events)


def test_after_a_step_the_old_rule_holds(tmp_path, monkeypatch):
    call = {"role": "assistant", "content": "", "tool_calls": [{"id": "c", "type": "function", "function": {"name": "bash", "arguments": '{"command": "echo a"}'}}]}
    a, _, sent = _agent(tmp_path, monkeypatch, lambda n: {"choices": [{"message": call if n == 1 else {"role": "assistant", "content": ""}, "finish_reason": "stop"}], "usage": {}})
    a.send("run echo a")
    assert len(sent) == 4                                                     # the step, and an empty reply asked for twice with a note


def test_the_words_of_a_streamed_refusal_are_kept():
    from meshpool_harness.core.wire import sse_to_chat
    lines = [b'data: {"choices": [{"index": 0, "delta": {"refusal": "I cannot "}}]}', b"", b'data: {"choices": [{"index": 0, "delta": {"refusal": "help with that."}, "finish_reason": "stop"}]}', b"", b"data: [DONE]", b""]
    assert sse_to_chat(iter(lines))["choices"][0]["message"]["refusal"] == "I cannot help with that."
