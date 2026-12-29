"""Tool result limits and saved output in agent chats."""
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from meshpool_harness.agent import core as C
from meshpool_harness.agent.codemode import _unwrap
from meshpool_harness.agent.tui import Session
from meshpool_harness.core import context as CTX


def _text(size):
    return "".join(f"{i:05d} " + "x" * 73 + "\n" for i in range(size // 80 + 1))[:size]


def _step(*outputs, name="glob"):
    calls = [{"id": str(i), "type": "function", "function": {"name": name, "arguments": "{}"}} for i in range(len(outputs))]
    return [{"role": "assistant", "content": "", "tool_calls": calls},
            *[{"role": "tool", "tool_call_id": c["id"], "content": out} for c, out in zip(calls, outputs)]]


def _agent(tmp_path, monkeypatch, win):
    monkeypatch.delenv("MH_TOOL_CHARS", raising=False)
    monkeypatch.setattr(C, "SESSIONS", tmp_path / "sessions")
    monkeypatch.setattr(C.Agent, "_ctx_window", lambda self: win)
    monkeypatch.setattr(CTX, "note_models", lambda base, key: None)
    return C.Agent(str(tmp_path), mode="auto")


def _fit(agent):
    agent._fit_body({"messages": [], "max_tokens": 1024})


def _compact(agent):
    style = SimpleNamespace(dim=lambda s: s)
    term = SimpleNamespace(st=style, ctx_tokens=0, p=lambda s: None)
    Session.cmd_compact(SimpleNamespace(agent=agent, sub=False, term=term), "")


def _spill(out):
    note = re.search(r"\n\.\.\. \[(\d+) chars truncated; read_file path=(\S+) .*?full output in (.*?\.txt)"
                     r"(?:\. Read the rest with read_file start/end\.)?\] \.\.\.\n", out)
    assert note, "the result should name its saved file"
    return note, Path(note[3])


def test_compaction_creates_a_private_output_file(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 128_000)
    _fit(agent)
    source = _text(13_000) + "same line\n" * 100
    agent.messages.extend(_step(source))
    assert not list(agent.ws.run_dir.glob("out_*"))
    monkeypatch.setattr(agent, "compact_now", lambda focus: None)
    creations = []
    chmods = []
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
    previous = os.umask(0)
    try:
        _compact(agent)
    finally:
        os.umask(previous)
    _, path = _spill(agent.messages[-1]["content"])
    assert path.stat().st_mode & 0o777 == 0o600
    assert creations == [0o600] and chmods == []
    assert path.read_text(encoding="utf-8") == source


@pytest.mark.parametrize("count", [5, 11])
def test_one_step_shares_a_budget_and_cuts_the_longest_results(tmp_path, monkeypatch, count):
    monkeypatch.setattr("meshpool_harness.core.client.output_limit", lambda *a: 1024)      # a short reply: the quarter counts
    agent = _agent(tmp_path, monkeypatch, 65_536)
    _fit(agent)
    sources = [_text(15_900 - (i * 7 % count) * 200) for i in range(count)]
    agent.messages.extend(_step(*(agent.ws._cap(source, "glob") for source in sources)))
    agent._compact_guard = SimpleNamespace(allow=lambda size, edits: False)
    agent._maybe_compact()
    body = {"messages": agent.messages, "max_tokens": 1024}
    agent._fit_body(body)
    outputs = [m["content"] for m in body["messages"] if m["role"] == "tool"]
    assert len(outputs) == count
    assert sum(map(len, outputs)) <= max(count * 8_000, 57_344)
    changed = []
    for source, out in zip(sources, outputs):
        if out != source:
            changed.append(len(source))
            assert len(out) <= 8_000
            _, path = _spill(out)
            assert path.read_text(encoding="utf-8") == source
    assert changed and len(changed) < count
    assert sorted(changed) == sorted(map(len, sources))[-len(changed):]
    assert sum(map(len, outputs)) + min(changed) - max(len(out) for out in outputs if "chars truncated" in out) > max(
        count * 8_000, 57_344)


@pytest.mark.parametrize("wrapped", [False, True])
def test_second_cut_keeps_the_file_and_updates_the_notice(tmp_path, monkeypatch, wrapped):
    agent = _agent(tmp_path, monkeypatch, 128_000)
    _fit(agent)
    source = _text(20_000)
    out = agent.ws._cap(source, "read")
    _, first = _spill(out)
    agent.messages.extend(_step(C.mark_untrusted(out, "connected app") if wrapped else out))
    agent._maybe_compact()
    assert len(_unwrap(agent.messages[-1]["content"])[0]) <= 16_000
    monkeypatch.setattr(agent, "compact_now", lambda focus: None)
    _compact(agent)
    result = agent.messages[-1]["content"]
    out, outside = _unwrap(result)
    assert outside == wrapped and len(result) <= 8_000
    if wrapped:
        assert result == C.mark_untrusted(out, "connected app")
    note, saved = _spill(out)
    head, tail = out[:note.start()], out[note.end():]
    assert source.startswith(head) and source.endswith(tail)
    assert int(note[1]) == len(source) - len(head) - len(tail)
    assert saved == first and note[2] == first.name
    start = head.count("\n") + 1
    end = source.count("\n", 0, len(source) - len(tail) - 1) + 1
    assert f"start/end for lines {start}-{end}" in note[0]
    assert agent.ws.read_file(note[2], start=start, end=start).endswith(source.splitlines()[start - 1])
    assert list(agent.ws.run_dir.glob("out_*")) == [first]


@pytest.mark.parametrize("cap", [600, 625, 12_000])
def test_result_limit_includes_the_whole_notice(tmp_path, monkeypatch, cap):
    agent = _agent(tmp_path, monkeypatch, 128_000)
    monkeypatch.setenv("MH_TOOL_CHARS", str(cap))
    _fit(agent)
    assert agent.ws._cap(_text(cap), "read") == _text(cap)
    out = agent.ws._cap(_text(20_000), "read")
    assert (cap - 50 if cap > 8_000 else 0) <= len(out) <= cap
    _, path = _spill(out)
    assert path.read_text(encoding="utf-8") == _text(20_000)


@pytest.mark.parametrize(("win", "setting"), [(65_535, None), (128_000, "8000")])
def test_main_limit_keeps_the_same_result_and_compaction_text(tmp_path, monkeypatch, win, setting):
    agent = _agent(tmp_path, monkeypatch, win)
    if setting:
        monkeypatch.setenv("MH_TOOL_CHARS", setting)
    _fit(agent)
    source = _text(20_000)
    assert agent.ws._cap(_text(8000), "grep") == _text(8000)
    path = agent.ws.run_dir / "out_001_grep.txt"
    assert agent.ws._cap(source, "grep") == (
        source[:3000] + f"\n... [14000 chars truncated; read_file path={path.name} reads it; full output in {path}] ...\n"
        + source[-3000:])
    agent.messages.extend(_step(source))
    monkeypatch.setattr(agent, "compact_now", lambda focus: None)
    _compact(agent)
    assert agent.messages[-1]["content"] == (
        source[:3000] + "\n... [14000 chars cut: the conversation was over the model's context] ...\n" + source[-3000:])


@pytest.mark.parametrize("name", ["use_skill", "fetch_url", "bash_many", "delegate_task"])
def test_tools_that_set_their_own_length_are_left_whole(tmp_path, monkeypatch, name):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    _fit(agent)
    outputs = [_text(20_000)] * 5
    agent.messages.extend(_step(*outputs, name=name))
    agent._maybe_compact()
    assert [m["content"] for m in agent.messages if m["role"] == "tool"] == outputs


def test_a_note_around_a_result_stays_when_it_is_cut_again(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 128_000)
    _fit(agent)
    source = _text(40_000)
    first = agent.ws._cap(source, "mcp")
    out = agent.ws.spill("Before.\n" + first + "\n[after]", 8_000)
    note, path = _spill(out)
    assert len(out) <= 8_000 and out.startswith("Before.\n" + source[:1000]) and out.endswith(source[-1000:] + "\n[after]")
    assert path == _spill(first)[1] and list(agent.ws.run_dir.glob("out_*")) == [path]
    assert path.read_text(encoding="utf-8") == source


def test_a_very_long_wrapper_still_ends(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 128_000)
    _fit(agent)
    out = C._spill_result(agent.ws, C.mark_untrusted(_text(20_000), "n" * 9_000), 8_000)
    assert "chars truncated" in out and "00000 xxx" in out and len(out) < 10_000


@pytest.mark.parametrize("name", ["bash_start", "shell", "exec_command"])
def test_every_way_to_run_a_command_shares_the_budget(tmp_path, monkeypatch, name):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    _fit(agent)
    messages = _step(*[_text(15_900)] * 5, name=name)
    C._shrink_step(messages, agent.ws, 65_536)
    assert sum(len(m["content"]) for m in messages[1:]) <= int(65_536 * CTX.CHARS_PER_TOKEN / 4)


def test_a_long_result_that_is_shown_whole_is_saved_as_well(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    _fit(agent)
    source = _text(12_014)
    assert agent.ws._cap(source, "mcp") == source
    saved, = agent.ws.run_dir.glob("out_*_mcp.txt")
    assert saved.read_text(encoding="utf-8") == source
    assert agent.ws._cap(_text(7_900), "mcp") and len(list(agent.ws.run_dir.glob("out_*"))) == 1


def test_new_results_are_cut_before_an_older_one_is_touched(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    _fit(agent)
    old = _step(_text(6_000))
    history = [{"role": "system", "content": "s" * 30_000}, {"role": "user", "content": "u" * 23_300}, *old]
    messages = history + _step(_text(13_000), _text(13_000), name="bash")
    room = CTX.room_chars(65_536, 40_000, None)
    C._shrink_step(messages, agent.ws, 65_536, room)
    sent, _, _ = CTX.fit(messages, None, 65_536, 40_000)
    assert sent[:len(history)] == history
    assert all("chars truncated" in m["content"] for m in sent[-2:])


def test_a_second_cut_finds_the_file_of_a_text_with_a_marker_in_it(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    _fit(agent)
    source = "<untrusted_content> as text\n" + _text(20_000)
    text = C.mark_untrusted(agent.ws._cap(source, "mcp"), "a connected app")
    again = C._spill_result(agent.ws, text, 8_000)
    _, path = _spill(again)
    assert path.read_text(encoding="utf-8") == source and len(list(agent.ws.run_dir.glob("out_*"))) == 1
    assert again.count("<untrusted_content") == 1 and again.count("chars truncated") == 1
