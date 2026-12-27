"""A model that thinks before it answers gets room for the thinking and gets its own thinking back between steps.

26 Dec 2026: the default model's row in model_hints.json said only that it takes pictures, and hid the row with the rest.
Its thinking and its answer shared 8,192 tokens (its maker's default is 64,000), it lost what it had worked out after every
step, and "High" in the effort menu was never sent."""
import json

import pytest

from meshpool_harness.agent import core
from meshpool_harness.core import client as CL
from meshpool_harness.core import modelcaps as MC
from meshpool_harness.core import stream as ST
from meshpool_harness.ui import agent_api as A  # noqa: F401
from ws23_kit import finish, home, new_chat, proj  # noqa: F401

BASE = "https://llm.example.com/v1"
MODEL = "deepseek-v4.1-flash"


@pytest.fixture(autouse=True)
def fresh():
    MC._CACHE.clear()
    yield
    MC._CACHE.clear()


def call(name="shell", cid="c1", **args):
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def reply(content="", think="", calls=None):
    m = {"role": "assistant", "content": content, "reasoning_content": think}
    if calls:
        m["tool_calls"] = calls
    return ({"choices": [{"message": m, "finish_reason": "tool_calls" if calls else "stop"}],
             "usage": {"prompt_tokens": 5, "completion_tokens": 1}}, False)


def script(monkeypatch, *replies):
    sent, left = [], list(replies)

    def post(self, base, key, body, stream, tok=None):
        sent.append(json.loads(json.dumps(body)))
        r = left.pop(0) if left else reply("done", "last thought")
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(core.Agent, "_post", post)
    monkeypatch.setattr(core.Agent, "current_model", lambda self: MODEL)
    return sent


def thoughts(body):
    return [m.get("reasoning_content") for m in body["messages"] if m["role"] == "assistant"]


def test_a_row_that_says_one_thing_does_not_hide_the_others():
    c = MC.resolve(BASE, MODEL)
    assert (c.reasoning, c.efforts, c.keep_reasoning, c.max_output) == ("effort", ("low", "high", "max"), "all", 64000)
    assert MC.vision_ok(BASE, MODEL)
    assert CL.output_limit(MODEL) == 64000 and CL.output_limit("openrouter:deepseek/" + MODEL) == 64000
    small = MC.resolve(BASE, "llama-3.1-8b")
    assert small.reliability == "low" and small.parallel_tools is False and not MC.vision_ok(BASE, "llama-3.1-8b")
    assert CL.output_limit("glm-5.3") == 8192 and CL.output_limit("claude-sonnet-5") == 32000


@pytest.mark.parametrize("said,sent", [("", ""), ("off", ""), ("low", "low"), ("medium", "high"), ("high", "max")])
def test_the_effort_menu_reaches_the_model(monkeypatch, said, sent):
    monkeypatch.delenv("MH_REASONING_EFFORT", raising=False)
    assert MC.resolve(BASE, MODEL).effort("task", said) == sent


def test_other_models_keep_their_own_levels():
    c = MC.resolve(BASE, "gpt-5.4")
    assert c.effort("task", "high") == "high" and c.effort("task", "medium") == "medium"


def test_a_short_side_call_has_room_to_think():
    assert MC.output_room(BASE, MODEL, 700) >= 24000
    assert MC.output_room(BASE, "glm-5.3", 700) == 700
    assert MC.output_room(BASE, MODEL, 1) == 1                          # a probe


def test_the_model_gets_its_thinking_back_in_the_turn_and_after_it(monkeypatch, proj):
    sent = script(monkeypatch, reply("", "EBITDA fell on price, not volume", [call(command="echo hi")]),
                  reply("It was price.", "so the answer is price"), reply("Yes.", "again"))
    s = new_chat(proj)
    finish(s, "Why did EBITDA fall?")
    assert sent[0]["max_tokens"] == 64000 and "reasoning_effort" not in sent[0]
    assert thoughts(sent[1]) == ["EBITDA fell on price, not volume"]
    finish(s, "Are you sure?")
    assert thoughts(sent[-1])[:2] == ["EBITDA fell on price, not volume", "so the answer is price"]
    assert "EBITDA fell on price, not volume" not in json.dumps([e for e in s.view(0)["events"] if e["type"] == "assistant"])


def test_an_older_chat_without_thinking_still_goes_on(monkeypatch, proj):
    """DeepSeek answers 400 when a step's thinking is missing: the steps that have none carry an empty one."""
    sent = script(monkeypatch, reply("First.", ""), RuntimeError(
        'HTTP 400: {"error":{"message":"The reasoning_content in the thinking mode must be passed back to the API."}}'),
        reply("Second.", "t"))
    s = new_chat(proj)
    finish(s, "one")
    finish(s, "two")
    assert thoughts(sent[1]) == [None] and thoughts(sent[2]) == [""]
    assert s.view(0)["state"] != "error" and any("Second." in str(e.get("text")) for e in s.view(0)["events"])


@pytest.mark.parametrize("said", [
    "max_tokens is too large: 64000. This model supports at most 16384 completion tokens, whereas you provided 64000.",
    "Invalid max_tokens value, the valid range of max_tokens is [1, 16384]"])
def test_an_endpoint_with_a_smaller_limit_is_asked_again_with_it(monkeypatch, proj, said):
    sent = script(monkeypatch, RuntimeError("HTTP 400: " + json.dumps({"error": {"message": said}})), reply("Fine.", "t"))
    s = new_chat(proj)
    finish(s, "one")
    assert [b["max_tokens"] for b in sent[:2]] == [64000, 16384]
    finish(s, "two")
    assert sent[-1]["max_tokens"] == 16384                               # remembered


def test_a_model_that_wants_it_only_in_the_turn_is_sent_that():
    ms = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b", "reasoning_content": "old"},
          {"role": "user", "content": "c"}, {"role": "assistant", "content": "", "reasoning_content": "new"}]
    assert [m.get("reasoning_content") for m in ST.prepare_messages(ms)] == [None, None, None, "new"]
    assert [m.get("reasoning_content") for m in ST.prepare_messages(ms, True)] == [None, "old", None, "new"]


def test_a_long_chat_drops_the_oldest_thinking_first():
    ms = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b", "reasoning_content": "x" * 5000},
          {"role": "user", "content": "c"}, {"role": "assistant", "content": "", "reasoning_content": "now"}]
    assert core._context_size(ms) > 5000
    core._shrink_context(ms, 1000)
    assert [m.get("reasoning_content") for m in ms] == [None, "", None, "now"] and core._context_size(ms) < 100


def test_a_model_nothing_is_known_about_gets_its_profiles_limit():
    """The table's silence (8,192) used to cut the 16,384 its profile asks for."""
    from meshpool_harness.core import compat as CP
    body = {"model": "glm-5.3", "max_tokens": 16384, "messages": [{"role": "user", "content": "a"}]}
    assert CP.prepare(body, MC.resolve(BASE, "glm-5.3"), BASE)["max_tokens"] == 16384


def test_a_reply_that_ran_out_while_thinking_goes_on_from_its_thinking(monkeypatch, proj):
    def cut(think):
        r = reply("", think)
        r[0]["choices"][0]["finish_reason"] = "length"
        return r
    sent = script(monkeypatch, cut("net debt is 412, EBITDA is 96, so 4.3x"), cut("the limit is 4.0x"), reply("It breaches.", "ok"))
    s = new_chat(proj)
    finish(s, "Does it breach?")
    assert "so 4.3x" in sent[1]["messages"][-1]["content"] and "the limit is 4.0x" in sent[2]["messages"][-1]["content"]
    assert any("It breaches." in str(e.get("text")) for e in s.view(0)["events"])
    assert not [e for e in s.view(0)["events"] if e["type"] in ("error", "user") and "4.3x" in str(e.get("text"))]


@pytest.mark.parametrize("ask,want", [
    ("oct actuals vs budget pls. ehab wants ONE slide with the bridge, plus the excel behind", ["presentation", "spreadsheet"]),
    ("my boss asked for a deck on this", ["presentation"]), ("IC needs a memo by tuesday", ["document"]),
    ("the CFO wants to know why the slide says 4.1", []), ("what does the slide say about margins?", [])])
def test_what_somebody_else_wants_is_heard(ask, want):
    from meshpool_harness import capabilities as CAP
    assert CAP.needs(ask) == want
