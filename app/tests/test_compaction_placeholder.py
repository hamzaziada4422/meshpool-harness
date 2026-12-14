"""A call whose arguments hold compaction's placeholder ("...[N chars elided at compaction]") is refused: the model
copied a past call that compaction shortened, and run it writes the placeholder as the file's content (Autodesk
real-model run: the memo shipped with 248 characters)."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from meshpool_harness.agent.core import Agent, _shrink_args  # noqa: E402


def _script(agent, replies):
    seq = list(replies)

    def fake(base, key, body, stream):
        msg = seq.pop(0)
        return {"choices": [{"message": msg, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10}}, bool(msg.get("content"))
    agent._post = fake


def _call(name, args, cid):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_shrunk_arguments_copied_into_a_new_call_are_refused_and_nothing_is_written(tmp_path):
    full = "Investment memorandum. " * 200
    hist = [_call("write_file", {"path": "memo.md", "content": full}, "a"),
            _call("write_file", {"path": "other.md", "content": "x"}, "b")]
    _shrink_args(hist)                                     # the first call is not the latest write_file: shortened
    copied = json.loads(hist[0]["tool_calls"][0]["function"]["arguments"])["content"]
    assert "chars elided at compaction" in copied
    a = Agent(str(tmp_path), mode="auto")
    _script(a, [_call("write_file", {"path": "memo.md", "content": copied}, "c1"),
                _call("write_file", {"path": "memo.md", "content": full}, "c2"),
                {"role": "assistant", "content": "done"}])
    a.send("write the memo to memo.md")
    outs = [m["content"] for m in a.messages if m["role"] == "tool"]
    assert outs[0].startswith("[meshpool] Not run:") and "placeholder" in outs[0]
    assert (tmp_path / "memo.md").read_text() == full    # only the full second call wrote the file


def test_a_normal_call_mentioning_compaction_runs(tmp_path):
    a = Agent(str(tmp_path), mode="auto")
    _script(a, [_call("write_file", {"path": "n.md", "content": "Notes on compaction and elided text."}, "c1"),
                {"role": "assistant", "content": "done"}])
    a.send("write n.md")
    assert (tmp_path / "n.md").read_text() == "Notes on compaction and elided text."
