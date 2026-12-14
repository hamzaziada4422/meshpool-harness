"""Tool-call arguments that are not strict JSON (EGX real-model run, Dec 11: four dcf_from_scanned calls in a row were
replaced by {"__truncated__": true}, the office server answered "Ignored unknown argument(s): __truncated__", and the
model was told nothing it could act on). Complete arguments with a model's usual slips are repaired and run; the rest
reach every tool, MCP ones included, as a plain error with the reason; the raw text is kept in the run's trace; and the
trace records each model call's finish reason and usage. No network, no model."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import tools as T  # noqa: E402
from meshpool_harness.core import wire as W  # noqa: E402
from meshpool_harness.core.loop import _sanitize_calls  # noqa: E402

BRIEF = '{"company": "Oriental Weavers", "year": 2026, "brief": "line one\nline two\twith a tab"}'


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")


@pytest.mark.parametrize("raw,want", [
    (BRIEF, {"company": "Oriental Weavers", "year": 2026, "brief": "line one\nline two\twith a tab"}),
    ('{"a": 1, "b": [1, 2,],}', {"a": 1, "b": [1, 2]}),
    ('{"a": 1}}', {"a": 1}),
    ('```json\n{"a": "x"}\n```', {"a": "x"}),
    ('{"ok": True, "none": None, "s": "True stays"}', {"ok": True, "none": None, "s": "True stays"}),
    ('{"a": 1}\n{"b": 2}', {"a": 1, "b": 2}),
])
def test_complete_arguments_with_a_models_slips_are_repaired(raw, want):
    assert W.repair_arguments(raw) == want
    assert json.loads(W.fix_arguments(raw)) == want


@pytest.mark.parametrize("raw", ['{"a": "unfinis', '{"a": [1, 2', '{"a": 1 "b": 2}'])
def test_cut_or_unreadable_arguments_are_never_guessed(raw):
    assert W.repair_arguments(raw) is None
    assert W.fix_arguments(raw) == raw


def test_a_streamed_call_with_a_raw_newline_arrives_as_valid_json():
    args = BRIEF
    chunks = [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {
        "name": "mcp__meshpool-office__dcf_from_scanned", "arguments": args[:30]}}]}}]},
              {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": args[30:]}}]}}]},
              {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}]
    lines = [f"data: {json.dumps(c)}\n\n".encode() for c in chunks] + [b"data: [DONE]\n\n"]
    msg = W.sse_to_chat(lines)["choices"][0]["message"]
    assert json.loads(msg["tool_calls"][0]["function"]["arguments"])["brief"] == "line one\nline two\twith a tab"


def test_sanitize_says_cut_or_invalid_and_hands_back_the_raw_text():
    bad: list = []
    out = _sanitize_calls([{"id": "a", "function": {"name": "t", "arguments": '{"x": "unfinis'}},
                           {"id": "b", "function": {"name": "t", "arguments": '{"x": 1 "y": 2}'}},
                           {"id": "c", "function": {"name": "t", "arguments": '{"x": 1,}'}}], bad)
    assert json.loads(out[0]["function"]["arguments"]) == {"__truncated__": True}
    inv = json.loads(out[1]["function"]["arguments"])["__invalid_json__"]
    assert "Expecting ',' delimiter" in inv and "character" in inv
    assert json.loads(out[2]["function"]["arguments"]) == {"x": 1}           # repaired: it runs
    assert [(b["id"], b["kind"], b["raw"]) for b in bad] == [("a", "cut", '{"x": "unfinis'),
                                                             ("b", "invalid", '{"x": 1 "y": 2}')]
    with pytest.raises(T.ToolError, match="cut off"):
        T.validate("read_file", out[0]["function"]["arguments"], ["read_file"])
    with pytest.raises(T.ToolError, match="not valid JSON .*Expecting"):
        T.validate("read_file", out[1]["function"]["arguments"], ["read_file"])
    assert T.bad_args_error("x", {"__invalid_json__": "oops", "path": "a"}) == ""   # a real argument by that name


def _call(name, raw, cid="c1"):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": raw}}]}


def test_an_mcp_tool_gets_the_reason_not_the_sentinel_and_the_trace_keeps_the_raw_text(tmp_path):
    sent = []

    class FakeMcp:
        last_images = []

        def has(self, n):
            return n.startswith("mcp__")

        def call(self, n, args):
            sent.append(args)
            return "built", False

        def schemas(self):
            return []
    a = Agent(str(tmp_path), mode="auto", mcp=FakeMcp())
    seq = [_call("mcp__meshpool-office__dcf_from_scanned", '{"company": "Oriental Weavers" "year": 2026}'),
           _call("mcp__meshpool-office__dcf_from_scanned", '{"company": "Oriental Weavers", "year": 2026,}', "c2"),
           {"role": "assistant", "content": "done"}]
    a._post = lambda base, key, body, stream: ({"choices": [{"message": seq.pop(0), "finish_reason": "tool_calls"}],
                                                "usage": {"prompt_tokens": 10, "completion_tokens": 520}}, False)
    assert a.send("make the DCF") == "done"
    outs = [m["content"] for m in a.messages if m["role"] == "tool"]
    assert "not valid JSON" in outs[0] and "__truncated__" not in outs[0] and "Ignored unknown" not in outs[0]
    assert [{k: v for k, v in x.items() if k != "_asked"} for x in sent] == [{"company": "Oriental Weavers",
                                                                             "year": 2026}]   # only the repaired call
    rows = [json.loads(x) for x in (Path(a.dir) / "trace.jsonl").read_text().splitlines()]
    bad = [r for r in rows if r["ev"] == "bad_args"]
    assert len(bad) == 1 and bad[0]["raw"] == '{"company": "Oriental Weavers" "year": 2026}'
    assert bad[0]["kind"] == "invalid" and bad[0]["finish"] == "tool_calls"
    llm = [r for r in rows if r["ev"] == "llm"]
    assert llm and llm[0]["finish"] == "tool_calls" and llm[0]["usage"]["completion_tokens"] == 520
