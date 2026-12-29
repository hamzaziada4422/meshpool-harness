"""Hiding personal data: the places where a value could come back wrong, a key at the cut of a log line, a file nobody named."""
from __future__ import annotations

import json
import re

import pytest

from meshpool_harness import diagnostics as DG
from meshpool_harness import prewarm as PW
from meshpool_harness.agent import compaction
from meshpool_harness.agent import private as PRIV
from meshpool_harness.core import textcalls
from meshpool_harness.core.private_words import PrivateWords


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("MH_SCRUB_PERSONAL", raising=False)


class _Agent:
    pass


@pytest.mark.parametrize("ends", [400, 401, 410])
def test_a_key_at_the_end_of_a_cut_log_line_is_hidden(ends):
    value = "a1B2c3D4e5F6g7H8i9J0k1L2"
    line = "x " * 300
    line = line[:ends - len("CUSTOM_KEY=" + value)] + "CUSTOM_KEY=" + value + "(" + "y" * 40
    assert value[:12] not in DG._log_line(line, "")


def test_a_shorter_line_after_hiding_an_address_does_not_bring_a_key_back():
    value = "a1B2c3D4e5F6g7H8i9J0k1L2"
    line = "mail acct.one.with.a.long.name@corp.test " + "x " * 300
    line = line[:400 - len("CUSTOM_KEY=" + value)] + "CUSTOM_KEY=" + value + "(provider annotation)"
    assert value[:12] not in DG._log_line(line, "")


@pytest.mark.parametrize("value", ["acct.one@corp.test", "+44 20 7946 0958", "4111 1111 1111 1111", "078-05-1120", "/home/janeroe/x"])
def test_no_half_of_a_value_stays_at_the_cut(value):
    for ends in range(390, 425):
        line = "x " * 300
        line = line[:ends - len(value) - 1] + " " + value + " and more"
        got = DG._log_line(line, "")
        assert not re.search(r"acct|one@|\d{2}|\+4|jane", got), (ends, got[-60:])


def test_a_very_long_log_line_is_read_quickly_and_hides_what_it_shows():
    assert "acct.one" not in DG._log_line("mail acct.one@corp.test " + "word " * 12000, "")
    for text in ("notoken-" * 8000, "token" * 12000, "Authorization:" + " " * 60000):
        assert len(DG._log_line(text, "")) <= 400


@pytest.mark.parametrize("said, named", [
    ('Build a DCF from "Acme 2024.pdf"', {"Acme 2024.pdf"}), ("Build a DCF from Acme 2024.pdf", {"Acme 2024.pdf"}),
    ("Build a DCF from 2024.pdf", {"2024.pdf"}), ("Build a DCF from Acme 2024.pdf and 2024.pdf", {"Acme 2024.pdf", "2024.pdf"}),
    ('Build a DCF from "Bravo 2024.pdf"', set()), ("Build a DCF from Acme 2024.pdf.xlsx", set())])
def test_the_end_of_a_name_is_not_another_file(tmp_path, said, named):
    for n in ("Acme 2024.pdf", "2024.pdf"):
        (tmp_path / n).write_bytes(b"%PDF-1.4 x")
    assert {p.name for p in PW.candidates([], tmp_path, said)} == named


def test_an_address_as_a_file_name_behind_a_drive_is_one_value():
    w = PrivateWords()
    assert w.hide(r"C:\reports\billing@corp.test", numbers=False) == r"C:\reports\[email-1]"
    assert w.show("[email-1]") == "billing@corp.test"
    assert PrivateWords().hide(r"C:\billing@corp.test", numbers=False) == r"C:\[email-1]"


def test_the_rest_of_a_long_summary_is_asked_for_without_the_values(monkeypatch):
    """A summary cut at the output limit is sent back to be continued: what the model wrote is searched too."""
    from meshpool_harness.core.client import LiveClient
    sent = []

    def send(self, *, messages, **kw):
        sent.append(json.dumps(messages))
        first = len(sent) == 1
        return {"choices": [{"message": {"content": "Write to [email-1] or call +44 20 7946 0958. " if first else "[email-1] again."},
                             "finish_reason": "length" if first else "stop"}]}
    monkeypatch.setattr(LiveClient, "_send", send)
    r = PRIV.Helper(_Agent(), "compact").chat(model="m", messages=[{"role": "user", "content": "sara.adel@contoso-demo.com"}], max_tokens=2800)
    assert len(sent) == 2 and "7946" not in sent[1] and "sara" not in sent[1] and "[email-2]" not in sent[1]
    assert r["choices"][0]["message"]["content"].count("sara.adel@contoso-demo.com") == 2


@pytest.mark.parametrize("text", [
    '{"name": "write_file", "arguments": {"path": "a.txt", "content": "[home-1]"}}',
    'Here it is:\n<tool_call>{"name": "write_file", "arguments": {"path": "a.txt", "content": "[home-1]"}}</tool_call>'])
def test_a_tool_call_written_as_text_holds_the_folder(text):
    r = PRIV.Request(_Agent(), numbers=True)
    r.body({"messages": [{"role": "user", "content": r"Write C:\Users\nick to a.txt"}]})
    msg = r.reply({"choices": [{"message": {"content": text}}]})["choices"][0]["message"]
    assert textcalls.recover(msg, {"write_file"})
    assert json.loads(msg["tool_calls"][0]["function"]["arguments"])["content"] == r"C:\Users\nick"


def test_a_folder_in_ordinary_text_comes_back_as_it_was():
    r = PRIV.Request(_Agent(), numbers=True)
    r.body({"messages": [{"role": "user", "content": r"Look in C:\Users\nick"}]})
    msg = r.reply({"choices": [{"message": {"content": "In [home-1] {see note} it is"}}]})["choices"][0]["message"]
    assert msg["content"] == r"In C:\Users\nick {see note} it is"


def test_a_summary_is_cut_between_two_words():
    class Client:
        def chat(self, **kw):
            return {"choices": [{"message": {"content": "word " * 158 + "sara.adel@contoso-demo.com"}}]}
    b = {"task": 100, "reply": 300, "note": 800}
    note = compaction._summarize_once([], "t", Client(), "m", b, "", "", 1000)
    assert note.endswith("word") and "sara" not in note


@pytest.mark.parametrize("numbers", [True, False])
@pytest.mark.parametrize("text", [
    '{"to": "sara.adel@contoso-demo.com", "to": "x"}', '{"a": [{"to": "sara.adel@contoso-demo.com", "to": 1}]}',
    '{"sara.adel@contoso-demo.com": 1, "sara.adel@contoso-demo.com": 2}'])
def test_a_key_that_stands_twice_in_a_tool_call_hides_nothing_from_the_search(text, numbers):
    sent = PrivateWords().hide_arguments(text, numbers)
    assert "sara" not in sent and json.loads(sent)


def test_a_named_link_to_a_file_outside_the_folder_is_not_read_ahead(tmp_path):
    chat, other = tmp_path / "chat", tmp_path / "other"
    (chat / "sub").mkdir(parents=True)
    other.mkdir()
    (other / "secret_report.pdf").write_bytes(b"%PDF-1.4 x")
    (chat / "real.pdf").write_bytes(b"%PDF-1.4 x")
    try:
        (chat / "results.pdf").symlink_to(other / "secret_report.pdf")
        (chat / "again_report.pdf").symlink_to(chat / "real.pdf")
        (chat / "shared").symlink_to(other)
    except OSError:
        pytest.skip("no links here")
    assert not PW.candidates([], chat, "Build a DCF from results.pdf and shared/secret_report.pdf")
    assert [p.name for p in PW.candidates([], chat)] == ["again_report.pdf"]
    assert [p.name for p in PW.candidates([], chat, "Build a DCF from again_report.pdf")] == ["again_report.pdf"]
    assert PW.candidates([chat / "results.pdf"], None)                      # attached by the person: read
