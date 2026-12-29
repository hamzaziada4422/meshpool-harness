"""Per-tool-output character limit for large vs small context windows and MH_TOOL_CHARS."""
import re
from pathlib import Path

import pytest

from meshpool_harness.core import context as CTX
from meshpool_harness.core import tools as T
from meshpool_harness.core.tools import Workspace


def _lines_of_len(total: int) -> str:
    """Distinct lines of exact total length so line-squeezing leaves the text untouched."""
    out = []
    n = 0
    i = 0
    while n < total:
        line = f"{i:05d} " + "x" * 73 + "\n"
        out.append(line)
        n += len(line)
        i += 1
    return "".join(out)[:total]


def _ws(tmp_path: Path) -> Workspace:
    (tmp_path / "proj").mkdir(exist_ok=True)
    return Workspace(str(tmp_path / "proj"), str(tmp_path / "run"))


def test_15k_chars_come_back_whole_with_large_window(tmp_path, monkeypatch):
    monkeypatch.delenv("MH_TOOL_CHARS", raising=False)
    ws = _ws(tmp_path)
    ws.max_tool_chars = CTX.tool_output_chars(200_000)
    assert ws.max_tool_chars == 16_000
    assert T.MAX_TOOL_CHARS == 16_000
    assert T.HEAD == 6000 and T.TAIL == 6000

    text = _lines_of_len(15_000)
    out = ws._cap(text, "read")
    assert out == text
    assert "chars truncated" not in out


def test_40k_chars_cut_with_head_tail_and_saved_file(tmp_path, monkeypatch):
    monkeypatch.delenv("MH_TOOL_CHARS", raising=False)
    ws = _ws(tmp_path)
    ws.max_tool_chars = CTX.tool_output_chars(200_000)
    text = _lines_of_len(40_000)

    out = ws._cap(text, "read")
    assert len(out) <= 16_500

    m = re.search(
        r"\n\.\.\. \[(\d+) chars truncated; read_file path=(\S+) reads it; full output in (\S+?)\] \.\.\.\n",
        out,
    )
    assert m is not None, f"unexpected cut note in output: {out[5900:6300]!r}"
    cut_n, fname, saved = int(m.group(1)), m.group(2), Path(m.group(3))
    head = out[:m.start()]
    tail = out[m.end():]
    assert len(head) >= 5_000 and len(tail) >= 5_000
    assert head == text[:len(head)]
    assert tail == text[-len(tail):]
    assert cut_n == len(text) - len(head) - len(tail)
    assert saved.name == fname
    assert saved.read_text(encoding="utf-8") == text


def test_small_window_16384_matches_old_formula_and_proportion(tmp_path, monkeypatch):
    monkeypatch.delenv("MH_TOOL_CHARS", raising=False)
    # Old formula: int(max(600, min(8000, 16384 * 0.10 * 3.5))) == int(5734.4) == 5734
    assert CTX.tool_output_chars(16_384) == 5734
    assert CTX.tool_output_chars(4096) == 1433
    assert CTX.tool_output_chars(1024) == 600
    assert CTX.tool_output_chars(32_768) == 8_000 and CTX.tool_output_chars(65_536) == 16_000
    monkeypatch.setenv("MH_TOOL_CHARS", "10000")
    assert CTX.tool_output_chars(32_768) == 10_000         # a number the person set is theirs
    monkeypatch.delenv("MH_TOOL_CHARS")

    ws = _ws(tmp_path)
    ws.max_tool_chars = CTX.tool_output_chars(16_384)
    text = _lines_of_len(20_000)
    out = ws._cap(text, "bash")
    m = re.search(r"\n\.\.\. \[\d+ chars truncated; .*?full output in (\S+?)\] \.\.\.\n", out)
    assert m is not None
    head = out[:m.start()]
    tail = out[m.end():]
    assert len(head) == int(5734 * 0.375) == 2150
    assert len(tail) == int(5734 * 0.375) == 2150


def test_mh_tool_chars_env_valid_and_invalid(monkeypatch, tmp_path):
    monkeypatch.setenv("MH_TOOL_CHARS", "12000")
    assert CTX.tool_output_chars(200_000) == 12_000

    monkeypatch.setenv("MH_TOOL_CHARS", "24000")
    assert CTX.tool_output_chars(200_000) == 24_000
    assert CTX.tool_output_chars(16_384) == 5734           # still capped at ~10% of a small window

    ws = _ws(tmp_path)
    ws.max_tool_chars = CTX.tool_output_chars(200_000)
    text = _lines_of_len(40_000)
    out = ws._cap(text, "read")
    m = re.search(
        r"\n\.\.\. \[\d+ chars truncated; read_file path=\S+ reads it; full output in (\S+?)\] \.\.\.\n",
        out,
    )
    assert m is not None
    assert len(out[:m.start()]) == 9000 and len(out[m.end():]) == 9000

    monkeypatch.setenv("MH_TOOL_CHARS", "600")
    assert CTX.tool_output_chars(200_000) == 600

    for bad in ("notanumber", "", "   ", "599", "0", "-100", "16000.5"):
        monkeypatch.setenv("MH_TOOL_CHARS", bad)
        assert CTX.tool_output_chars(200_000) == 16_000


@pytest.mark.parametrize("size", [9_000, 16_000, 60_000])
def test_a_chat_over_the_models_context_is_cut_as_far_as_before(size):
    """The endpoint said "too long": twelve results read at once, each under the new limit, must still get shorter. Left whole
    they fill 84% of a window of 65,536 tokens, and the next try is refused too."""
    from meshpool_harness.agent import core as C
    text = _lines_of_len(size)
    ms = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}, {"role": "assistant", "content": "", "tool_calls": []}]
    ms += [{"role": "tool", "content": text, "tool_call_id": str(i)} for i in range(12)]
    C._shrink_context(ms, 10**9, hard=True)
    for m in ms[3:]:
        assert len(m["content"]) < 6_200 and m["content"].startswith(text[:3000]) and m["content"].endswith(text[-3000:])
        assert f"[{size - 6000} chars cut" in m["content"]


@pytest.mark.parametrize("size", [9_000, 16_000, 20_000, 60_000])
def test_a_result_cut_for_a_full_chat_still_says_where_all_of_it_is(tmp_path, monkeypatch, size):
    """Otherwise the model has to run the same tool again to see the missing part."""
    from meshpool_harness.agent import core as C
    monkeypatch.delenv("MH_TOOL_CHARS", raising=False)
    ws, text = _ws(tmp_path), _lines_of_len(size)
    ms = [{"role": "user", "content": "u"}, {"role": "assistant", "content": "", "tool_calls": []},
          {"role": "tool", "content": ws._cap(text, "mcp"), "tool_call_id": "1"}]
    C._shrink_context(ms, 10**9, hard=True, save=ws.spill)
    out = ms[-1]["content"]
    assert len(out) < 6_500 and out.startswith(text[:3000]) and out.endswith(text[-3000:])
    cut, path = re.search(r"\[(\d+) chars truncated; .*?full output in (\S+?)\] \.\.\.\n", out).groups()
    assert int(cut) == size - 6000 and Path(path).read_text(encoding="utf-8") == text


def test_a_small_window_keeps_the_plain_path_at_the_usual_limit(tmp_path, monkeypatch):
    """At 8,000 characters nothing follows the path, as before: whoever reads "full output in <path>]" finds the file."""
    monkeypatch.delenv("MH_TOOL_CHARS", raising=False)
    ws = _ws(tmp_path)
    ws.max_tool_chars = CTX.tool_output_chars(32_768)
    out = ws._cap(_lines_of_len(15_400), "grep")
    assert ws.max_tool_chars == 8_000 and Path(re.search(r"full output in (\S+?)\]", out).group(1)).is_file()
