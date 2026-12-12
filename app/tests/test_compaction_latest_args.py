"""Compaction keeps the arguments of the latest call to each tool whole. EGX run, Dec 2026: the office server answered a
long DCF build with "call dcf_from_scanned again with exactly the same arguments", but compaction had already cut that
call's brief to "...[406 chars elided at compaction]", so the model could not repeat it."""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.core import context as CTX  # noqa: E402

DCF = "mcp__meshpool-office__dcf_from_scanned"
DOC = "mcp__meshpool-office__make_document"


def _call(cid, name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def _history():
    brief = "Value Oriental Weavers on FY2025 statements, " + "with sourced inputs " * 60
    return [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "Make a DCF and memo"},
        _call("c1", DCF, company="Oriental Weavers", brief=brief + "first"),
        {"role": "tool", "tool_call_id": "c1", "content": "Still reading the pages. " + "x" * 3000},
        _call("c2", DCF, company="Oriental Weavers", brief=brief + "second"),
        {"role": "tool", "tool_call_id": "c2", "content": "Still reading the pages. Call dcf_from_scanned again "
                                                          "with exactly the same arguments. " + "y" * 3000},
        _call("c3", DOC, filename="memo.docx", markdown="# Memo\n" + "body " * 400),
        {"role": "tool", "tool_call_id": "c3", "content": "Saved memo.docx " + "z" * 3000},
    ]


def _args(msgs, i):
    return json.loads(msgs[i]["tool_calls"][0]["function"]["arguments"])


def test_latest_calls_marks_the_newest_call_of_each_tool():
    assert CTX.latest_calls(_history()) == {(4, 0), (6, 0)}


def test_shrink_args_keeps_the_latest_call_to_each_tool_whole():
    msgs = _history()
    want = copy.deepcopy(msgs)
    core._shrink_args(msgs)
    assert "elided at compaction" in _args(msgs, 2)["brief"]          # an older call is still shortened
    assert _args(msgs, 4) == _args(want, 4)                           # the call a "same arguments" retry repeats
    assert _args(msgs, 6) == _args(want, 6)


def test_hard_shrink_keeps_the_latest_arguments_too():
    msgs = _history()
    want = copy.deepcopy(msgs)
    core._shrink_context(msgs, limit=100, hard=True)
    assert "elided at compaction" in _args(msgs, 2)["brief"]
    assert _args(msgs, 4) == _args(want, 4) and _args(msgs, 6) == _args(want, 6)


def test_fit_keeps_the_latest_arguments_and_leaves_the_callers_history_alone():
    msgs = _history()
    want = copy.deepcopy(msgs)
    out, _tools, _ = CTX.fit(msgs, None, win=2400)
    assert msgs == want                                               # fit works on copies: history keeps its args
    assert "chars elided" in _args(out, 2)["brief"]
    assert _args(out, 4) == _args(want, 4)


def test_a_latest_call_too_long_to_repeat_is_still_shortened():
    msgs = [_call("w", "write_file", path="f.txt", content="y" * 40000)]
    assert CTX.latest_calls(msgs) == set()
    core._shrink_args(msgs)
    a = _args(msgs, 0)
    assert a["path"] == "f.txt" and "elided at compaction" in a["content"]
