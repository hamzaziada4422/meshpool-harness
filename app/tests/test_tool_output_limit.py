"""Tool result limits and saved output in agent chats."""
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from meshpool_harness.agent import core as C
from meshpool_harness.agent.tui import Session
from meshpool_harness.core import context as CTX
from meshpool_harness.core import tools as T


def _text(size):
    return "".join(f"{i:05d} " + "x" * 73 + "\n" for i in range(size // 80 + 1))[:size]


def _calls(name, count, args=None, prefix="a"):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"{prefix}{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args or {})}}
        for i in range(count)]}


def _agent(tmp_path, monkeypatch, win, **kwargs):
    monkeypatch.delenv("MH_TOOL_CHARS", raising=False)
    monkeypatch.setattr(C, "SESSIONS", tmp_path / "sessions")
    monkeypatch.setattr(C.Agent, "_ctx_window", lambda self, model=None: win)
    monkeypatch.setattr(C.Agent, "system_prompt", lambda self: "Help with the project.")
    monkeypatch.setattr(C.Agent, "tool_schemas", lambda self: [])
    monkeypatch.setattr(C, "_env_snapshot", lambda root: "")
    monkeypatch.setattr(CTX, "note_models", lambda base, key: None)
    monkeypatch.setattr("meshpool_harness.core.client.output_limit", lambda *args: 1024)
    monkeypatch.setenv("MH_NO_PERSIST", "1")
    monkeypatch.setenv("MH_TRACE_BLOBS", "0")
    monkeypatch.setenv("MH_FINISH_CHECK", "0")
    agent = C.Agent(str(tmp_path), mode="auto", **kwargs)
    settings = agent.hsettings()
    monkeypatch.setattr(agent, "hsettings", lambda: settings)
    agent._compact_guard = SimpleNamespace(allow=lambda size, edits: False)
    return agent


def _script(agent, *replies, retry=False):
    sent = []
    seq = iter([*replies, {"role": "assistant", "content": "Done."}])

    def post(base, key, body, stream):
        sent.append([m["content"] for m in body["messages"] if m["role"] == "tool"])
        reply = next(seq)
        if callable(reply):
            reply = reply(body)
        msg, finish = reply if isinstance(reply, tuple) else (reply, "stop")
        return {"choices": [{"message": msg, "finish_reason": finish}], "usage": {}}, False

    def chat(turn):
        reply, streamed = post("", "", agent._body(), False)
        choice, = reply["choices"]
        agent._finish = choice["finish_reason"]
        return choice["message"], streamed

    if retry:
        agent._post = post
    else:
        agent._chat = chat
    return sent


def _results(agent):
    return [m["content"] for m in agent.messages if m["role"] == "tool"]


def _turn(agent):
    agent.messages.append({"role": "user", "content": "Read the log."})
    return agent._turn_inner()


def _saved(out):
    note = re.search(r"\n\.\.\. \[(\d+) chars truncated; read_file path=(\S+) .*?full output in (.*?\.txt)"
                     r"(?:\. Read the rest with read_file start/end\.)?\] \.\.\.\n", out)
    assert note, "the result should name its saved file"
    return note, Path(note[3])


@pytest.mark.parametrize(("win", "caps"), [(32_768, [8000] * 4), (65_536, [16_000, 16_000, 9557, 8000]),
                                          (200_000, [16_000, 16_000, 16_000, 8000])])
def test_calls_share_the_window_before_they_run(tmp_path, monkeypatch, win, caps):
    agent = _agent(tmp_path, monkeypatch, win)
    source = _text(20_000)
    returned = {}
    counts = [1, 2, 6, 40]

    def run(call, state, cut=False):
        output = agent.ws._cap(source, "grep")
        returned[call["id"]] = agent.ws.max_tool_chars, output
        return output

    monkeypatch.setattr(agent, "_guarded_tool", run)
    _script(agent, *[_calls("grep", count, {"pattern": str(i)}, prefix=f"{i}-") for i, count in enumerate(counts)])
    assert _turn(agent) == "Done."
    assert len(returned) == sum(counts)
    for i, (cap, count) in enumerate(zip(caps, counts)):
        for j in range(count):
            limit, out = returned[f"{i}-{j}"]
            assert limit == cap
            assert len(out) <= cap and _saved(out)[1].read_text() == source


def test_tools_with_their_own_limits_do_not_take_a_share(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    names = ["use_skill", "fetch_url", "bash_many", "delegate_task", "exec_command", "write_stdin"]
    reply = _calls("grep", 1, {"pattern": "x"}, prefix="g")
    for name in names:
        reply["tool_calls"] += _calls(name, 2, prefix=name)["tool_calls"]
    source = _text(12_000)
    preview = T.exec_result(_text(20_000), 0, 0, chunk_id="123abc")

    def run(call, state, cut=False):
        if call["id"] == "g0":
            return agent.ws._cap(source, "grep")
        return preview if call["function"]["name"] in ("exec_command", "write_stdin") else source

    monkeypatch.setattr(agent, "_guarded_tool", run)
    _script(agent, reply)
    _turn(agent)
    assert _results(agent) == [source] * 9 + [preview] * 4
    assert not list(agent.ws.run_dir.glob("out_*"))


def test_a_model_switch_applies_to_the_next_step(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    monkeypatch.setattr(agent, "_ctx_window", lambda model=None: 32_768 if (model or agent.current_model()) == "small" else 65_536)
    source = _text(12_000)
    monkeypatch.setattr(agent, "_guarded_tool", lambda call, state, cut=False: agent.ws._cap(source, "grep"))

    def switch(body):
        agent.model = "small"
        return _calls("grep", 1, {"pattern": "y"}, prefix="b")

    sent = _script(agent, _calls("grep", 1, {"pattern": "x"}), switch)
    _turn(agent)
    first, second = _results(agent)
    assert first == source and sent[1][0] == sent[2][0] == first
    assert len(second) <= 8000 and _saved(second)[1].read_text() == source


def test_a_filtered_reply_keeps_results_already_sent(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    monkeypatch.setattr("meshpool_harness.core.client.output_limit", lambda *args: 32_000)
    monkeypatch.setenv("MH_STEP_MAX_TOKENS", "1024")
    monkeypatch.setattr(agent, "_c171", lambda: False)
    source = _text(13_000)
    monkeypatch.setattr(agent, "_guarded_tool", lambda call, state, cut=False: agent.ws._cap(source, "bash"))

    def filtered(body):
        agent.messages.append({"role": "user", "content": "[meshpool] " + "a" * 84_000})
        return {"role": "assistant", "content": "", "refusal": "filtered"}, "content_filter"

    sent = _script(agent, _calls("bash", 2, {"command": "cat log"}), filtered)
    _turn(agent)
    assert sent[1:] == [[source] * 2, [source] * 2]
    assert _results(agent) == [source] * 2


def test_short_reply_limit_keeps_two_results_whole(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536, profile="code")
    monkeypatch.setattr(agent, "_c171", lambda: False)
    monkeypatch.setenv("MH_STEP_MAX_TOKENS", "1024")
    monkeypatch.setattr("meshpool_harness.core.client.output_limit", lambda *args: 32_000)
    source = _text(13_000)
    monkeypatch.setattr(agent, "_guarded_tool", lambda call, state, cut=False: agent.ws._cap(source, "bash"))
    agent.messages.append({"role": "user", "content": "a" * 84_000})

    def finish(body):
        assert body["max_tokens"] == 1024
        return {"role": "assistant", "content": "Done."}

    sent = _script(agent, _calls("bash", 2, {"command": "cat log"}), finish)
    assert _turn(agent) == "Done."
    assert sent[1] == [source] * 2


@pytest.mark.parametrize("cap", [600, 625, 12_000])
def test_result_limit_includes_the_whole_notice(tmp_path, monkeypatch, cap):
    agent = _agent(tmp_path, monkeypatch, 128_000)
    monkeypatch.setenv("MH_TOOL_CHARS", str(cap))
    results = []

    def run(call, state, cut=False):
        results.append(agent.ws._cap(_text(cap), "read"))
        return agent.ws._cap(_text(20_000), "read")

    monkeypatch.setattr(agent, "_guarded_tool", run)
    _script(agent, _calls("read_file", 1, {"path": "log.txt"}))
    _turn(agent)
    assert results == [_text(cap)]
    out, = _results(agent)
    assert (cap - 50 if cap > 8000 else 0) <= len(out) <= cap
    assert _saved(out)[1].read_text() == _text(20_000)


def test_saved_output_is_private_and_does_not_replace_an_existing_file(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    path = agent.ws.run_dir / "out_001_grep.txt"
    path.write_text("keep this")
    creations, chmods = [], []
    real_open, real_chmod = os.open, os.chmod

    def opened(path, flags, mode=0o777, **kwargs):
        fd = real_open(path, flags, mode, **kwargs)
        if flags & os.O_CREAT and Path(path).parent == agent.ws.run_dir:
            creations.append(os.fstat(fd).st_mode & 0o777)
        return fd

    def chmod(path, mode, **kwargs):
        if Path(path).parent == agent.ws.run_dir:
            chmods.append(mode)
        return real_chmod(path, mode, **kwargs)

    monkeypatch.setattr(os, "open", opened)
    monkeypatch.setattr(os, "chmod", chmod)
    monkeypatch.setattr(agent, "_guarded_tool", lambda call, state, cut=False: agent.ws._cap(_text(20_000), "grep"))
    _script(agent, _calls("grep", 1, {"pattern": "x"}))
    previous = os.umask(0)
    try:
        _turn(agent)
    finally:
        os.umask(previous)
    saved = _saved(_results(agent)[0])[1]
    assert path.read_text() == "keep this" and saved != path
    assert saved.stat().st_mode & 0o777 == 0o600
    assert creations == [0o600] and chmods == []
    assert saved.read_text() == _text(20_000)


@pytest.mark.parametrize("setting", [None, "8000"])
def test_main_limit_keeps_the_same_result_and_compaction_text(tmp_path, monkeypatch, setting):
    agent = _agent(tmp_path, monkeypatch, 65_535 if setting is None else 128_000)
    if setting:
        monkeypatch.setenv("MH_TOOL_CHARS", setting)
    agent._fit_body({"messages": [], "max_tokens": 1024})
    source = _text(20_000)
    assert agent.ws._cap(_text(8000), "grep") == _text(8000)
    path = agent.ws.run_dir / "out_001_grep.txt"
    assert agent.ws._cap(source, "grep") == (
        source[:3000] + f"\n... [14000 chars truncated; read_file path={path.name} reads it; full output in {path}] ...\n"
        + source[-3000:])
    agent.messages.extend([_calls("grep", 1), {"role": "tool", "tool_call_id": "a0", "content": source}])
    monkeypatch.setattr(agent, "compact_now", lambda focus: None)
    style = SimpleNamespace(dim=lambda text: text)
    term = SimpleNamespace(st=style, ctx_tokens=0, p=lambda text: None)
    Session.cmd_compact(SimpleNamespace(agent=agent, sub=False, term=term), "")
    assert agent.messages[-1]["content"] == (
        source[:3000] + "\n... [14000 chars cut: the conversation was over the model's context] ...\n" + source[-3000:])


def test_a_failed_save_names_no_file(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    monkeypatch.setattr(agent.ws, "_save_output", lambda *args: None)
    monkeypatch.setattr(agent, "_guarded_tool", lambda call, state, cut=False: agent.ws._cap(_text(20_000), "grep"))
    _script(agent, _calls("grep", 1, {"pattern": "x"}))
    _turn(agent)
    out, = _results(agent)
    assert len(out) <= 16_000 and "chars truncated]" in out
    assert "read_file path=" not in out and "full output in" not in out
