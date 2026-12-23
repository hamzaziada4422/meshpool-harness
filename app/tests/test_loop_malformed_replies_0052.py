"""0.0.52: whatever shape a reply comes in, the agent loop reads it, asks again or tells the model what was wrong. It
never ends the run, and never keeps a history the next request would be refused for (core/loop.py, core/reply.py)."""
import json
import random

import pytest

from meshpool_harness.core.client import tool_call
from meshpool_harness.core.loop import Caps, _sanitize_calls, run
from meshpool_harness.core.reply import turn_of
from meshpool_harness.core.tools import Workspace
from tests.reply_damage_0052 import JUNK, REPLIES, damage

pytestmark = pytest.mark.fast
TOOLS = ["read_file", "write_file", "bash", "todo", "finish"]


class Model:
    """Sends the given raw replies, then a check and a finish; refuses a history no provider would take."""

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def chat(self, *, messages, **kw):
        json.dumps(messages, ensure_ascii=False).encode()
        for m in messages:
            for c in m.get("tool_calls") or []:
                assert isinstance(c["id"], str) and c["function"]["name"] and isinstance(c["function"]["name"], str)
                assert isinstance(json.loads(c["function"]["arguments"]), dict)
        self.seen = messages
        if self.replies:
            return self.replies.pop(0)
        done = any(m.get("role") == "tool" and str(m["content"]).startswith("[exit 0]") for m in messages[-1:])
        m = tool_call("finish", {"answer": "ok", "evidence": ["true"]}) if done else tool_call("bash", {"command": "true"})
        return {"choices": [{"message": m}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}


def go(tmp_path, *replies):
    (tmp_path / "a.txt").write_text("hello\n")
    m = Model(*replies)
    r = run("do it", client=m, model="m", profile=None, ws=Workspace(str(tmp_path), str(tmp_path / ".run"), {}),
            ctx={"task_id": "t"}, system_text="s", tool_names=TOOLS, caps=Caps(max_turns=12), require_check=False)
    return r, "\n".join(str(x.get("content")) for x in m.seen)


def said(message, usage=None):
    return {"choices": [{"message": message}], "usage": usage}


@pytest.mark.parametrize("reply", REPLIES)
def test_a_reply_with_no_message_is_asked_again(reply, tmp_path):
    r, _ = go(tmp_path, reply)
    assert r.ok and r.turns == 3


CALL = {"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{\"path\": \"a.txt\"}"}}


@pytest.mark.parametrize("calls, told", [
    ("not a list", ""), (CALL, "hello"), (json.dumps([CALL]), "hello"), ([5, CALL, None], "hello"),
    ([dict(CALL, function=None)], "unknown tool"), ([dict(CALL, function={"name": None, "arguments": "{}"})], "unknown tool"),
    ([dict(CALL, id=7)], "hello"), ([dict(CALL, function={"name": "read_file", "arguments": False})], "missing required argument 'path'"),
    ([dict(CALL, function={"name": "read_file", "arguments": [1]})], "not valid JSON"),
    ([dict(CALL, function={"name": "read_file", "arguments": "{\"path\": [\"a\", {}]}"})], "`path` must be text"),
    ([dict(CALL, function={"name": "write_file", "arguments": "{\"path\": \"b.txt\", \"content\": \"x \\ud83d y\"}"})], "")])
def test_a_malformed_tool_call_is_answered(calls, told, tmp_path):
    r, history = go(tmp_path, said({"role": "assistant", "content": None, "tool_calls": calls}))
    assert r.ok and told in history and "Error:" not in history, history


@pytest.mark.parametrize("usage", [None, [], {"prompt_tokens": None}, {"prompt_tokens": "5", "completion_tokens": {}},
                                   {"prompt_tokens": 1, "prompt_tokens_details": [1]}])
def test_usage_that_is_no_number(usage, tmp_path):
    assert go(tmp_path, said({"role": "assistant", "content": [{"type": "text", "text": "hi"}]}, usage))[0].ok


def test_a_valid_reply_is_read_as_it_is():
    m = dict(tool_call("bash", {"command": "echo \U0001f600"}), content="thinking", reasoning_content="r")
    m["tool_calls"][0]["function"]["arguments"] = json.dumps({"command": "echo \U0001f600"})        # escaped, as sent
    u = {"prompt_tokens": 10, "completion_tokens": 2, "prompt_tokens_details": {"cached_tokens": 8, "x": None}}
    got = turn_of({"choices": [{"message": m}], "usage": u})
    assert json.dumps(got) == json.dumps((m, u))
    assert json.dumps(_sanitize_calls(m["tool_calls"])) == json.dumps(m["tool_calls"])


def test_hundreds_of_damaged_turns(tmp_path):
    rnd = random.Random(52)
    good = [{"path": "a.txt"}, {"path": "b.json", "content": "{}"}, {"command": "true", "timeout_s": 5},
            {"items": [{"text": "a", "done": True}]}, {"answer": "done", "evidence": ["true"]}]
    for i in range(120):
        replies = []
        for _ in range(4):
            k = rnd.randrange(5)
            args = damage(good[k], rnd)
            c = dict(CALL, function={"name": TOOLS[k], "arguments": rnd.choice([json.dumps(args), args, rnd.choice(JUNK)])})
            m = {"role": "assistant", "content": rnd.choice([None, "", "hm"]), "tool_calls": [c]}
            replies.append(said(damage(m, rnd) if rnd.random() < 0.4 else m, rnd.choice([None, {"prompt_tokens": 3}])))
        d = tmp_path / str(i)
        d.mkdir()
        r, history = go(d, *replies)
        assert r.reason in ("finished", "model stopped calling tools"), r.reason
        for word in ("TypeError", "AttributeError", "KeyError", "ValueError", "UnicodeEncodeError"):
            assert word not in history, history
