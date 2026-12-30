"""Tool previews, saved files, and shortening after a context error."""
import errno
import os
from pathlib import Path

import pytest

from meshpool_harness.agent import core as C
from meshpool_harness.core import tools as T
from test_tool_output_limit import _agent, _calls, _saved, _script, _text, _turn


def test_full_disk_keeps_results_with_hook_notes(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    source = _text(7900)
    hook = "\n[Hook]\n" + "h" * 1600
    opened = os.open

    def fail(path, flags, *args, **kwargs):
        if Path(path).parent == agent.ws.run_dir and Path(path).name.startswith("out_"):
            raise OSError(errno.ENOSPC, "disk full")
        return opened(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", fail)
    monkeypatch.setattr(agent, "_guarded_tool", lambda call, state, cut=False: agent.ws._cap(source, "bash") + hook)
    sent = _script(agent, _calls("bash", 7, {"command": "cat log"}))
    _turn(agent)
    assert sent[1] == [source + hook] * 7
    assert not list(agent.ws.run_dir.glob("out_*"))


def test_wide_characters_do_not_use_the_full_extended_limit(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 128_000)
    source = "𰻞" * 12_000
    monkeypatch.setattr(agent, "_guarded_tool", lambda call, state, cut=False: agent.ws._cap(source, "bash"))
    sent = _script(agent, _calls("bash", 3, {"command": "cat log"}))
    _turn(agent)
    # Each character in this fixture needs four tokens with cl100k_base.
    assert sum(out.count("𰻞") * 4 for out in sent[1]) < 128_000
    assert all(_saved(out)[1].read_text() == source for out in sent[1])


def test_large_file_previews_keep_their_own_notice(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    (tmp_path / "log.txt").write_text(_text(400_000))
    previews = {}

    def read(call, state, cut=False):
        out = agent.ws.read_file("log.txt")
        previews[call["id"]] = out
        return out

    monkeypatch.setattr(agent, "_guarded_tool", read)
    sent = _script(agent, _calls("read_file", 6, {"path": "log.txt"}))
    _turn(agent)
    assert sent[1] == [previews[f"a{i}"] for i in range(6)]
    assert all("lines not shown" in out for out in sent[1])
    assert not list(agent.ws.run_dir.glob("out_*"))


def test_command_preview_keeps_combining_characters(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    base = T.exec_result("x" * 20_000, 0, 0, chunk_id="123abc")
    out = base[:2999] + "e\u0301" + base[3001:]
    assert len(out) > 8000 and "Warning: truncated output" in out
    monkeypatch.setattr(agent, "_guarded_tool", lambda call, state, cut=False: out)
    sent = _script(agent, _calls("exec_command", 7, {"cmd": "cat log"}))
    _turn(agent)
    assert sent[1] == [out] * 7
    assert not list(agent.ws.run_dir.glob("out_*"))


@pytest.mark.parametrize("hook", ["", "\n[Hook] Log read finished."])
def test_a_wrapped_result_keeps_the_original_file_and_lines(tmp_path, monkeypatch, hook):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    source = "<\nuntrusted_content> as text\n" + _text(20_000)
    outputs = {}

    def run(call, state, cut=False):
        result = agent.ws._cap(source, "mcp")
        note, path = _saved(result)
        start = source.count("\n", 0, note.start()) + 1
        end = source.count("\n", 0, len(source) - len(result[note.end():]) - 1) + 1
        outputs[call["id"]] = (C.mark_untrusted(result, "connected app") + hook, path, start, end)
        return outputs[call["id"]][0]

    monkeypatch.setattr(agent, "_guarded_tool", run)
    sent = _script(agent, _calls("mcp__web__fetch", 6))
    _turn(agent)
    assert len(sent[1]) == 6
    for i, out in enumerate(sent[1]):
        original, path, start, end = outputs[f"a{i}"]
        assert out == original
        assert _saved(out)[1] == path and path.read_text() == source
        assert f"start/end for lines {start}-{end}" in out
        assert out.endswith(hook)
    assert set(agent.ws.run_dir.glob("out_*")) == {value[1] for value in outputs.values()}


def test_a_quoted_notice_stays_with_the_result(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    agent.ws.max_tool_chars = 4000
    archived = agent.ws._cap(_text(7000), "bash")
    source = archived + _text(20_000)
    outputs = {}

    def run(call, state, cut=False):
        out = agent.ws._cap(source, "bash")
        outputs[call["id"]] = out
        return out

    monkeypatch.setattr(agent, "_guarded_tool", run)
    sent = _script(agent, _calls("bash", 6, {"command": "cat log"}))
    _turn(agent)
    assert sent[1] == [outputs[f"a{i}"] for i in range(6)]
    assert all(out.startswith(archived) and _saved(out[len(archived):])[1].read_text() == source for out in sent[1])
    assert len(list(agent.ws.run_dir.glob("out_*"))) == 7


def test_hard_shortening_keeps_the_file_named_in_the_removed_notice(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    quoted = "\n... [4000 chars truncated; read_file path=out_001_bash.txt reads it; full output in out_001_bash.txt] ...\n"
    source = "An old result said:" + quoted + _text(20_000)
    monkeypatch.setattr(agent, "compact_now", lambda: None)
    monkeypatch.setattr(agent, "_guarded_tool",
                        lambda call, state, cut=False: C.mark_untrusted(agent.ws._cap(source, "mcp"), "connected app")
                        + "\n[Hook] Log read finished.")

    def reject(body):
        raise RuntimeError("HTTP 400: This model's maximum context length is 65536 tokens")

    sent = _script(agent, _calls("mcp__web__fetch", 1), reject, retry=True)
    assert _turn(agent) == "Done."
    first, retry = sent[1][0], sent[2][0]
    saved, = agent.ws.run_dir.glob("out_*")
    assert quoted in retry and f"read_file path={saved.name}" in retry
    assert retry == (first[:3000] + f"\n... [{len(first) - 6000} chars cut: the conversation was over the model's context"
                     f"; read_file path={saved.name} reads it] ...\n" + first[-3000:])
    assert saved.read_text() == source
