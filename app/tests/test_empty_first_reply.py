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
