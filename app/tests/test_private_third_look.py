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


@pytest.mark.parametrize("text", [
    "4000 0000 0000 0000 006",                           # a card of 19 digits
    "4111-1111-1111-1111",
    "6759 0000 0000 0011 15",                            # a card of 18 digits
    "9792000000000003",
])
def test_a_card_in_groups_is_hidden_whole(text):
    assert WORDS.PrivateWords("all").hide(f"pay with {text} today") == "pay with [card-1] today"


@pytest.mark.parametrize("text, out", [
    ("4111 1111 1111 1111 42", "[card-1] 42"), ("4111 1111 1111 1111 123", "[card-1] 123"),
    ("4111 1111 1111 1111 01/27", "[card-1] 01/27"), ("4000 0000 0000 0000 006/01/27", "[card-1]/01/27"),
    ("Card: 4222 2222 2222 2", "Card: [card-1]"),
])
def test_what_stands_behind_a_card_is_not_part_of_it(text, out):
    assert WORDS.PrivateWords("all").hide(text) == out


@pytest.mark.parametrize("text", [
    "Office: (011) 234-5678",
    "Phone: +44.20.7946.0958",
    "Office (Johannesburg): 011-234-5678",
    "Customer 202 555 0142\nTotals 100 200 300",
])
def test_a_phone_number_beside_figures_or_with_dots_is_hidden(text):
    assert "[phone]" in R.scrub_personal(text)


@pytest.mark.parametrize("text", [
    "Revenue variance +1 234 567.00",
    "Revenue 4000000000006",
    "2023 2024 2025 2026 100",
])
def test_figures_stay(text):
    assert R.scrub_personal(text) == text


@pytest.mark.parametrize("text", ["Card: 4222222222222", "Visa card no. 4222222222222", "\u0628\u0637\u0627\u0642\u0629: 4222222222222"])
def test_behind_the_word_card_an_old_short_number_is_hidden(text):
    assert R.scrub_personal(text).endswith("[card]")


def test_a_key_with_a_long_name_does_not_reach_the_report():
    assert "plainvalue12345" not in DG._clean("CONNECTOR_API_KEY_" + "X" * 100 + "=plainvalue12345")


def test_a_long_run_of_digits_is_judged_quickly():
    text = ("+" + "2" * 40 + " ") * 9000
    t = time.perf_counter()
    R.scrub_personal(text)
    assert time.perf_counter() - t < 2


def test_a_key_whose_name_is_written_with_escapes_does_not_reach_the_report():
    line = r"OPENAI_\u0041PI_\u004bEY=plainvalue12345"
    assert "plainvalue12345" not in DG._clean(line)


def test_another_word_in_brackets_at_the_end_of_a_cut_off_reply_stays():
    assert PRIV._without_piece("some text [draft") == "some text [draft"
    assert PRIV._without_piece("some text [email-1") == "some text "


def test_a_reply_cut_off_inside_a_placeholder_does_not_leave_the_piece_in_a_file():
    class Agent:
        pass
    a = Agent()
    r = PRIV.Request(a)
    if r.words is None:
        pytest.skip("hiding is off here")
    r.body({"messages": [{"role": "user", "content": "write to tina@corp.test"}]})
    args = '{"path": "a.txt", "content": "long text [ema'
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
