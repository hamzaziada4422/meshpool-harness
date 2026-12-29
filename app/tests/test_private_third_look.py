"""Card and phone numbers in more spellings, keys written with escapes in a log, and which file a message names."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from meshpool_harness import diagnostics as DG  # noqa: E402
from meshpool_harness import prewarm as PW  # noqa: E402
from meshpool_harness import redact as R  # noqa: E402
from meshpool_harness.agent import private as PRIV  # noqa: E402
from meshpool_harness.core import private_words as WORDS  # noqa: E402


def test_a_key_with_a_long_name_does_not_reach_the_report():
    assert "plainvalue12345" not in DG._clean("CONNECTOR_API_KEY_" + "X" * 100 + "=plainvalue12345")


def test_a_key_whose_name_is_written_with_escapes_does_not_reach_the_report():
    line = r"OPENAI_\u0041PI_\u004bEY=plainvalue12345"
    assert "plainvalue12345" not in DG._clean(line)


def test_another_word_in_brackets_at_the_end_of_a_cut_off_reply_stays():
    assert PRIV._without_piece("some text [draft") == "some text [draft"
    assert PRIV._without_piece("some text [email-1") == "some text "
    for code in ("print(row[c", "x = data[s", "a[e", "[ema"):
        assert PRIV._without_piece(code) == code


def test_a_reply_cut_off_inside_a_placeholder_does_not_leave_the_piece_in_a_file():
    class Agent:
        pass
    a = Agent()
    r = PRIV.Request(a)
    if r.words is None:
        pytest.skip("hiding is off here")
    r.body({"messages": [{"role": "user", "content": "write to tina@corp.test"}]})
    args = '{"path": "a.txt", "content": "long text [email-'
    resp = {"choices": [{"finish_reason": "length", "message": {
        "content": "", "tool_calls": [{"id": "1", "function": {"name": "write_file", "arguments": args}}]}}]}
    assert r.reply(resp)["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"].endswith("long text ")


@pytest.mark.parametrize("path, said, named", [
    ("/work/reports/metrics.pdf", "a DCF from /archive/reports/metrics.pdf", False),
    ("/work/reports/metrics.pdf", "a DCF from /reports/metrics.pdf", False),
    ("/work/reports/metrics.pdf", "a DCF from /work/reports/metrics.pdf", True),
    ("/work/reports/metrics.pdf", "a DCF from work/reports/metrics.pdf", True),
    ("/work/reports/metrics.pdf", "a DCF from reports/metrics.pdf", True),
    ("/work/reports/metrics.pdf", "a DCF from ../reports/metrics.pdf", True),
    ("/work/reports/metrics.pdf", "a DCF from ~/reports/metrics.pdf", True),
    ("/work/reports/metrics.pdf", "a DCF from old-reports/metrics.pdf", False),
    ("C:/Work/Reports/metrics.pdf", "a DCF from C:\\Work\\Reports\\metrics.pdf", True),
    ("C:/Work/Reports/metrics.pdf", "a DCF from D:\\Work\\Reports\\metrics.pdf", False),
    ("/work/Metrics Overview.pdf", "a DCF from Metrics Overview 2024.pdf", False),
    ("/work/Metrics Overview.pdf", "a DCF from Metrics Overview please", True),
    ("/work/Metrics Overview.pdf", "a DCF from Metrics Overview\nAppendix.pdf", True),
    ("/work/Metrics Overview.pdf", "a DCF from Metrics Overview\u00a02024.pdf", False),
    ("/work/Metrics Overview 2024.pdf", "a DCF from Metrics Overview 2024.pdf", True),
])
def test_only_the_file_that_is_named_is_read_ahead(path, said, named):
    assert PW.named_in(path, said) is named
