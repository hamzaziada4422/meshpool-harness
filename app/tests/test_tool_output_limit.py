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
    return agent._turn()                 # as the product runs it: what belongs to a turn ends with it


def _saved(out):
    note = re.search(r"read_file path=(\S+) reads it; full output in (.*?\.txt)"
                     r"(?:\. Read the rest with read_file start/end\.)?\]", out)
    assert note, "the result should name its saved file"
    return note, Path(note[2])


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
    results = _results(agent)
    g0_path = _saved(results[0])[1]
    assert results[0] == f"{source}[nothing cut; read_file path={g0_path.name} reads it; full output in {g0_path}]"
    assert g0_path.read_text() == source
    assert results[1:] == [source] * 8 + [preview] * 4
    assert list(agent.ws.run_dir.glob("out_*")) == [g0_path]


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
    first_path = _saved(first)[1]
    assert first == f"{source}[nothing cut; read_file path={first_path.name} reads it; full output in {first_path}]"
    assert first_path.read_text() == source and sent[1][0] == sent[2][0] == first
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
    results = _results(agent)
    assert len(results) == 2 and sent[1:] == [results, results]
    for out in results:
        path = _saved(out)[1]
        assert out == f"{source}\n[nothing cut; read_file path={path.name} reads it; full output in {path}]"
        assert path.read_text() == source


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
    assert len(sent[1]) == 2
    for out in sent[1]:
        path = _saved(out)[1]
        assert out == f"{source}\n[nothing cut; read_file path={path.name} reads it; full output in {path}]"
        assert path.read_text() == source


@pytest.mark.parametrize("cap", [12_000])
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
    fit, = results
    fit_path = _saved(fit)[1]
    assert fit == f"{_text(cap)}[nothing cut; read_file path={fit_path.name} reads it; full output in {fit_path}]"
    assert fit_path.read_text() == _text(cap)
    assert len(fit) <= cap + len(fit.splitlines()[-1])
    out, = _results(agent)
    assert cap - 50 <= len(out) <= cap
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
            creations.append(mode)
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
    if os.name != "nt":                       # Windows keeps no such rights in the mode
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
    # When a result fits the extended cap and cannot be saved, the last line is left out.
    agent.ws.max_tool_chars = 16_000
    fit = _text(12_000)
    assert agent.ws._cap(fit, "grep") == fit


def test_fourteen_results_of_12000_chars_in_one_step_are_all_saved(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 230_000)
    sources = {f"a{i}": f"result-{i:02d}\n" + _text(12_000 - len(f"result-{i:02d}\n")) for i in range(14)}
    assert len(set(sources.values())) == 14 and all(len(s) == 12_000 for s in sources.values())
    monkeypatch.setattr(agent, "_guarded_tool",
                        lambda call, state, cut=False: agent.ws._cap(sources[call["id"]], "bash"))
    sent = _script(agent, _calls("bash", 14, {"command": "cat log"}))
    assert _turn(agent) == "Done."
    assert len(sent[1]) == 14
    paths = set()
    for i, out in enumerate(sent[1]):
        source = sources[f"a{i}"]
        last_line = out.splitlines()[-1]
        _, path = _saved(last_line)
        assert last_line == f"[nothing cut; read_file path={path.name} reads it; full output in {path}]"
        assert path.exists() and path.read_text(encoding="utf-8") == source
        assert out == source + ("" if source.endswith("\n") else "\n") + last_line
        paths.add(path)
    assert len(paths) == 14


def test_mh_tool_chars_respects_small_window_and_ignores_invalid_values(monkeypatch):
    monkeypatch.setenv("MH_TOOL_CHARS", "16000")
    assert CTX.agent_tool_chars(32_768) <= 8_000
    assert CTX.agent_tool_chars(32_768) == 8_000
    assert CTX.agent_tool_chars(65_535) == 8_000
    assert CTX.agent_tool_chars(65_536) == 16_000

    monkeypatch.setenv("MH_TOOL_CHARS", "4000")
    assert CTX.agent_tool_chars(32_768) == 4_000

    for bad in ("599", "0", "-10", "not-a-number", ""):
        monkeypatch.setenv("MH_TOOL_CHARS", bad)
        assert CTX.agent_tool_chars(32_768) == 8_000
        assert CTX.agent_tool_chars(65_536) == 16_000


def test_main_and_below_caps_equal_fixed_main_output(tmp_path, monkeypatch):
    def main_expected(text, cap, label, path):
        if len(text) <= cap:
            return text
        head = tail = 3000 if cap >= 8000 else max(250, int(cap * 0.375))
        more = {"read": " Read the rest with read_file start/end.", "grep": " Narrow the pattern or the path.",
                "glob": " Use a narrower pattern."}.get(label, "") if cap < 8000 else ""
        cut = len(text) - head - tail
        if path is None:
            return text[:head] + f"\n... [{cut} chars truncated{'.' + more if more else ''}] ...\n" + text[-tail:]
        return (text[:head] + f"\n... [{cut} chars truncated; read_file path={path.name} reads it; full output in {path}"
                f"{'.' + more if more else ''}] ...\n" + text[-tail:])

    source = _text(20_000)
    for cap, label in [(8000, "bash"), (8000, "read"), (4000, "read"), (4000, "grep"), (4000, "glob"), (600, "bash")]:
        ws = T.Workspace(str(tmp_path / f"proj_{cap}_{label}"), str(tmp_path / f"run_{cap}_{label}"))
        ws.max_tool_chars = cap
        assert ws._cap(_text(cap), label) == _text(cap)
        out = ws._cap(source, label)
        path = ws.run_dir / f"out_001_{label}.txt"
        assert out == main_expected(source, cap, label, path)
        assert path.read_text(encoding="utf-8") == source

        monkeypatch.setattr(ws, "_save_output", lambda *args: None)
        assert ws._cap(source, label) == main_expected(source, cap, label, None)


def test_a_file_whose_middle_was_left_out_is_printed_again(tmp_path):
    """Just under the limit the notice makes up for what is missing, so the length alone does not tell."""
    ws = T.Workspace(tmp_path, run_dir=tmp_path / ".run")
    ws.max_tool_chars = 16_000
    ws.visible = lambda text: True
    (tmp_path / "data.txt").write_text(_text(15_999), encoding="utf-8")
    for _ in range(2):
        out = ws.shell("cat data.txt")
        assert "chars truncated" in out and "already in this conversation" not in out
    (tmp_path / "data.txt").write_text(_text(12_000), encoding="utf-8")
    assert _text(12_000) in ws.shell("cat data.txt")
    assert "already in this conversation" in ws.shell("cat data.txt")


@pytest.mark.parametrize("blank", ["", "\n"])
def test_the_notice_names_the_first_line_that_is_missing(tmp_path, blank):
    ws = T.Workspace(tmp_path, run_dir=tmp_path / ".run")
    ws.max_tool_chars = 16_000
    on_a_line_end = 0
    for first in range(40, 122):                 # one of them lets the cut fall on the end of a line, blank or not
        text = "a" * first + "\n" + blank + "".join(f"{i:04d}" + "x" * 75 + "\n" + blank for i in range(300))
        out = ws._cap(text, "bash")
        start = int(re.search(r"use start/end for lines (\d+)-", out).group(1))
        head = out.split("\n... [")[0]
        whole = bool(head) and head[-1] != "\n" and text[len(head)] == "\n"
        on_a_line_end += text[len(head)] == "\n"
        assert start == head.count("\n") + 1 + whole
    assert on_a_line_end
