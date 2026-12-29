"""Hiding personal data, a second look: cards with their date, figures that look like cards, map keys, a reply cut off."""
import json
import time

import pytest

from meshpool_harness import diagnostics as DG
from meshpool_harness import prewarm as PW
from meshpool_harness.agent import private as PRIV
from meshpool_harness.core import private_words as W
from meshpool_harness.redact import HIDDEN, scrub_personal

MAIL = "pat@contoso-demo.com"


class _Agent:
    pass


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("MH_SCRUB_PERSONAL", raising=False)


@pytest.mark.parametrize("card", ["4111 1111 1111 1111", "4111-1111-1111-1111", "4111111111111111", "3782 822463 10005"])
def test_a_card_is_hidden_also_with_its_date_and_code_behind_it(card):
    for after in ("", " 01/27", " 01/27 123", "."):
        assert scrub_personal(f"Card {card}{after}") == f"Card [card]{after}"
        assert W.PrivateWords().hide(f"Card {card}{after}") == f"Card [card-1]{after}"


@pytest.mark.parametrize("text", [
    "Chart budget of 3000000000007", "Year 2023 2024 2025 2026", "at 1798515136002 ms", "Amount change (USD): +1234567890",
    "EGP +1234567890", "Change $+12025550142"])
def test_a_figure_that_looks_like_a_card_or_a_phone_stays(text):
    assert scrub_personal(text) == text and W.PrivateWords().hide(text) == text


def test_a_phone_number_after_words_is_still_hidden():
    assert scrub_personal("USD team, call +12025550142") == "USD team, call [phone]"


def test_an_address_that_names_a_field_goes_out_hidden_and_comes_back():
    r = PRIV.Request(_Agent())
    args = {"recipients": {MAIL: "invoice"}}
    for sent_as in (args, json.dumps(args)):
        out = r.body({"messages": [{"role": "assistant", "tool_calls": [{"function": {"name": "send", "arguments": sent_as}}]}]})
        assert MAIL not in json.dumps(out) and "[email-1]" in json.dumps(out)
    back = r.reply({"choices": [{"message": {"tool_calls": [{"function": {"name": "send", "arguments":
                                                                       {"recipients": {"[email-1]": "invoice"}}}}]}}]})
    assert back["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] == args


@pytest.mark.parametrize("why, said", [("length", "Send to "), ("stop", "Send to [email-")])
def test_a_reply_cut_off_inside_a_placeholder_keeps_no_piece_of_it(why, said):
    r, seen = PRIV.Request(_Agent()), []
    r.words.hide(MAIL)
    live = r.live(seen.append)
    live("Send to [em")
    live("ail-")
    resp = {"choices": [{"message": {"content": "Send to [email-"}, "finish_reason": why}]}
    r.end(resp)
    assert "".join(seen) == said == r.reply(resp)["choices"][0]["message"]["content"]


def test_the_model_is_told_to_quote_a_value_in_a_command():
    assert "in a command put it in quotes" in PRIV.NOTE


def test_copy_diagnostics_hides_a_whole_password_and_an_address_with_escapes():
    out = DG._clean(r'DB_PASSWORD="first\u0020secondpart" {"email":"pat\u0040contoso-demo.com"}')
    assert "secondpart" not in out and HIDDEN in out and "contoso" not in out


def test_copy_diagnostics_is_quick_on_an_empty_header():
    t0 = time.perf_counter()
    DG._clean("Authorization:" + " " * 32000)
    assert time.perf_counter() - t0 < 5


def test_reading_ahead_takes_only_the_file_that_is_named(tmp_path):
    for n in ("metrics.pdf", "client/metrics.pdf", "client_metrics.pdf", "metrics_old.pdf"):
        (tmp_path / n).parent.mkdir(exist_ok=True)
        (tmp_path / n).write_bytes(b"%PDF-1.4 x")

    def named(text):
        return {str(p.relative_to(tmp_path)).replace("\\", "/") for p in PW.candidates([], tmp_path, text)}
    assert named("Build a DCF from ./metrics.pdf") == {"metrics.pdf"}
    assert named("Build a DCF from client_metrics.pdf") == {"client_metrics.pdf"}
    assert named("Build a DCF from metrics_old") == {"metrics_old.pdf"}
    assert named("Build a DCF from ./client/metrics.pdf") == {"client/metrics.pdf"}
    assert named("Build a DCF from metrics.pdf") == {"metrics.pdf", "client/metrics.pdf"}
