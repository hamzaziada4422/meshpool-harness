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
    first_saved = _saved(first[first.index(quoted) + len(quoted):])[1]
    assert first_saved.read_text() == source
    cut_path = Path(retry.split("full output in ")[-1].split("]")[0])
    assert cut_path != first_saved and cut_path.parent == agent.ws.run_dir
    assert cut_path.read_text() == first
    assert quoted in retry
    assert retry == (first[:3000] + f"\n... [{len(first) - 6000} chars cut: the conversation was over the model's context"
                     f"; read_file path={cut_path.name} reads it; full output in {cut_path}] ...\n" + first[-3000:])


def test_hard_cut_saves_whole_result_ignores_quoted_notice_and_does_not_resave(tmp_path, monkeypatch):
    agent = _agent(tmp_path, monkeypatch, 65_536)
    whole = _text(12_000)
    quoted = "\n... [4000 chars truncated; read_file path=out_001_bash.txt reads it; full output in /old/out_001_bash.txt] ...\n"
    with_quoted = _text(8_300) + quoted + _text(3_500)
    monkeypatch.setattr(agent, "compact_now", lambda: None)
    monkeypatch.setattr(agent, "_guarded_tool", lambda call, state, cut=False: agent.ws._cap(whole, "bash"))

    def reject(body):
        raise RuntimeError("HTTP 400: This model's maximum context length is 65536 tokens")

    sent = _script(agent, _calls("bash", 1, {"command": "cat log"}), reject, retry=True)
    assert _turn(agent) == "Done."
    first, retry = sent[1][0], sent[2][0]
    assert first == whole
    saved = Path(retry.split("full output in ")[1].split("]")[0])
    assert saved.read_text() == whole
    assert f"read_file path={saved.name} reads it; full output in {saved}]" in retry

    # A quoted older notice near the end of the cut middle must not be named instead of the new file.
    saves = []
    real_save = agent.ws._save_output

    def spy_save(text, label):
        path = real_save(text, label)
        saves.append(path)
        return path

    msgs = [{"role": "assistant", "content": "", "tool_calls": []},
            {"role": "tool", "tool_call_id": "q1", "content": with_quoted}]
    C._shrink_context(msgs, 0, hard=True, save=spy_save)
    after_first = msgs[-1]["content"]
    assert len(saves) == 1
    new_path = Path(after_first.split("full output in ")[-1].split("]")[0])
    assert new_path == saves[0] and new_path.name != "out_001_bash.txt"
    assert new_path.read_text() == with_quoted

    # A repeated hard cut does not save again when the message is already short enough.
    C._shrink_context(msgs, 0, hard=True, save=spy_save)
    assert len(saves) == 1 and msgs[-1]["content"] == after_first

    # If saving fails, the cut text matches main (no file named).
    fail_msgs = [{"role": "assistant", "content": "", "tool_calls": []},
                 {"role": "tool", "tool_call_id": "f1", "content": whole}]
    C._shrink_context(fail_msgs, 0, hard=True, save=lambda text, label: None)
    assert fail_msgs[-1]["content"] == (
        whole[:3000] + "\n... [6000 chars cut: the conversation was over the model's context] ...\n" + whole[-3000:])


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

    # 12,000 ASCII characters are shown whole.
    ascii_text = "a" * 12_000
    assert ws._cap(ascii_text, "bash") == ascii_text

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
