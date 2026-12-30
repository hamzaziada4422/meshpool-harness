"""Tool previews, saved files, and shortening after a context error."""
import errno
import os
import re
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
        _, path = _saved(result)
        body = result[:result.rindex("[read_file ")]
        note = re.search(r"\n\.\.\. \[\d+ chars truncated.*?\] \.\.\.\n", body)
        assert note
        start = source.count("\n", 0, note.start()) + 1
        end = source.count("\n", 0, len(source) - len(body[note.end():]) - 1) + 1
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


def test_hard_shrink_context_keeps_file_line_on_12000_char_result(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    agent.ws.max_tool_chars = 16_000
    source = _text(12_000)
    capped = agent.ws._cap(source, "bash")
    _, path = _saved(capped)
    last_line = capped.splitlines()[-1]
    assert last_line == f"[nothing cut; read_file path={path.name} reads it; full output in {path}]"
    assert path.read_text(encoding="utf-8") == source

    msgs = [_calls("bash", 1, {"command": "cat log"}),
            {"role": "tool", "tool_call_id": "a0", "content": capped}]
    C._shrink_context(msgs, 0, hard=True)
    cut = msgs[-1]["content"]
    assert "chars cut: the conversation was over the model's context" in cut
    assert cut.splitlines()[-1] == last_line
    assert path.read_text(encoding="utf-8") == source


def test_single_line_20000_chars_recommends_no_line_range(tmp_path):
    ws = T.Workspace(str(tmp_path / "proj"), str(tmp_path / "run"))
    ws.max_tool_chars = 16_000
    source = "x" * 20_000
    out = ws._cap(source, "bash")
    last_line = out.splitlines()[-1]
    _, path = _saved(last_line)
    assert last_line == f"[read_file path={path.name} reads it; full output in {path}]"
    assert path.read_text(encoding="utf-8") == source
    assert "chars truncated]" in out
    assert "start/end" not in out and "lines " not in out
    assert len(out) <= ws.max_tool_chars + len(last_line)


def test_crlf_at_cut_boundaries_is_not_split(tmp_path):
    ws = T.Workspace(str(tmp_path / "proj"), str(tmp_path / "run"))
    ws.max_tool_chars = 16_000
    # 10,000 CRLF pairs (20,000 chars): every odd index is \n preceded by \r, so any symmetric odd cut hits \r|\n
    # on both head and tail. Test both even and odd lengths so both boundaries are exercised.
    for extra in ("", "a"):
        source = extra + "\r\n" * 10_000
        out = ws._cap(source, "bash")
        _, path = _saved(out)
        assert path.read_bytes().decode("utf-8") == source
        body = out[:out.rindex("[read_file ")]
        mid = re.search(r"\n\.\.\. \[\d+ chars truncated.*?\] \.\.\.\n", body)
        assert mid, f"missing middle notice in {out!r}"
        head, tail = body[:mid.start()], body[mid.end():]
        assert not head.endswith("\r"), "head cut split CRLF"
        assert not tail.startswith("\n"), "tail cut split CRLF"
        # Verify the cut also handles a targeted CRLF landing directly on head and tail boundaries.
    probe = "a" * 7900 + "\r\n" + "b" * 4196 + "\r\n" + "c" * 7900
    assert len(probe) == 20_000
    out_probe = ws._cap(probe, "bash")
    body_probe = out_probe[:out_probe.rindex("[read_file ")]
    mid_probe = re.search(r"\n\.\.\. \[\d+ chars truncated.*?\] \.\.\.\n", body_probe)
    assert mid_probe
    assert not body_probe[:mid_probe.start()].endswith("\r")
    assert not body_probe[mid_probe.end():].startswith("\n")


def test_wide_characters_cap_rule(tmp_path):
    ws = T.Workspace(str(tmp_path / "proj"), str(tmp_path / "run_ext"))
    ws_main = T.Workspace(str(tmp_path / "proj"), str(tmp_path / "run_main"))
    ws.max_tool_chars = 16_000
    ws_main.max_tool_chars = 8_000

    wide = "𰻞" * 12_000
    out_wide = ws._cap(wide, "bash")
    out_main = ws_main._cap(wide, "bash")
    assert out_wide.replace(str(ws.run_dir), str(ws_main.run_dir)) == out_main
    assert _saved(out_wide)[1].read_text() == wide

    # Up to 8,000 characters are always shown as on main, even when 4 bytes each.
    assert ws._cap("𰻞" * 8_000, "bash") == "𰻞" * 8_000

    # 12,000 ASCII characters are shown whole, with the saved file named on the last line.
    ascii_text = "a" * 12_000
    out_ascii = ws._cap(ascii_text, "bash")
    ascii_path = _saved(out_ascii)[1]
    assert out_ascii == f"{ascii_text}\n[nothing cut; read_file path={ascii_path.name} reads it; full output in {ascii_path}]"
    assert ascii_path.read_text() == ascii_text

    # A few wide characters: more than on main, within 16,000 UTF-8 bytes. Many of them: as on main.
    few, many = "aaa𰻞" * 3_000, "a𰻞" * 6_000
    out = ws._cap(few, "bash")
    assert len(ws_main._cap(few, "bash")) < len(out) < len(few) and len(out.encode("utf-8")) <= 16_000
    assert _saved(out)[1].read_text() == few
    assert ws._cap(many, "bash").count("𰻞") == ws_main._cap(many, "bash").count("𰻞")


def test_read_file_big_wide_file_preview_is_not_longer_than_main(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "wide.txt").write_text(("𰻞" * 100 + "\n") * 4_000, encoding="utf-8")
    (proj / "ascii.txt").write_text(("x" * 100 + "\n") * 4_000, encoding="utf-8")
    ws = T.Workspace(str(proj), str(tmp_path / "run"))

    ws.max_tool_chars = 8_000
    wide_8k = ws.read_file("wide.txt")
    ascii_8k = ws.read_file("ascii.txt")
    ws.max_tool_chars = 16_000
    wide_16k = ws.read_file("wide.txt")
    ascii_16k = ws.read_file("ascii.txt")

    assert "lines not shown" in wide_16k and "lines not shown" in wide_8k
    assert len(wide_16k) <= len(wide_8k)
    assert len(wide_16k.encode("utf-8")) <= len(wide_8k.encode("utf-8"))
    assert len(ascii_16k) > len(ascii_8k)
