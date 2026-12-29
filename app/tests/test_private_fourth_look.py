"""Cards in any spacing, one chat's values in that chat only, and the file that was named."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from meshpool_harness import prewarm as PW
from meshpool_harness import redact as R
from meshpool_harness.agent import private as PRIV
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import compat
from meshpool_harness.core.private_words import PrivateWords


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("MH_SCRUB_PERSONAL", raising=False)


def test_a_new_chat_does_not_know_the_values_of_the_last_one(tmp_path):
    a = Agent(str(tmp_path), mode="auto", sessions_dir=str(tmp_path / "_s"))
    assert PRIV.words(a).hide("Write to robin@corp.test") == "Write to [email-1]"
    a.reset()
    assert PRIV.shown(a, "Write to [email-1]") == "Write to [email-1]"


def test_an_address_as_a_folder_behind_a_drive_is_read_whole():
    w = PrivateWords()
    sent = w.hide(r"Open C:\work\robin@corp.test\info.txt")
    assert sent == r"Open C:\work\[email-1]\info.txt"
    assert w.show("Mail [email-1]") == "Mail robin@corp.test"


@pytest.mark.parametrize("text", [r"Q:\nsara@corp.test", r"Q:\nHello there\nsara@corp.test", r"Note:\nsara@corp.test", r"out: a\nsara@corp.test"])
def test_a_line_break_written_out_is_no_folder(text):
    w = PrivateWords()
    w.hide(text)
    assert w.show("[email-1]") == "[email-1]"                      # it may be one all the same: no word for a guess
    w.hide("Mail sara@corp.test")
    w.hide(text + " again")
    assert w.show("[email-1] [email-2]") == "sara@corp.test [email-2]"


@pytest.mark.parametrize("content", ["Mail robin@corp.test", [{"type": "text", "text": "Mail robin@corp.test"}]])
def test_a_model_without_system_messages_is_told_about_the_placeholders(content):
    msgs = compat.normalize_roles([{"role": "system", "content": "Be brief."}, {"role": "user", "content": content}], strict=True)
    sent = PRIV.Request(SimpleNamespace()).body({"messages": msgs})["messages"]
    text = json.dumps(sent, ensure_ascii=False)
    assert PRIV.NOTE.split(".")[0] in text and "robin@corp.test" not in text and "Be brief." in text
    assert [m["role"] for m in sent] == ["user"] and "robin@corp.test" in json.dumps(msgs)


def _reply(args, why):
    a = SimpleNamespace()
    r = PRIV.Request(a)
    r.body({"messages": [{"role": "user", "content": "Mail robin@corp.test"}]})
    out = r.reply({"choices": [{"finish_reason": why, "message": {"tool_calls": [{"function": {"name": "write_file", "arguments": args}}]}}]})
    return out["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]


@pytest.mark.parametrize("why", ["length", "tool_calls", "stop"])
def test_arguments_that_stop_inside_a_placeholder_lose_the_piece_whatever_the_reason(why):
    assert _reply('{"path": "a.txt", "content": "Mail [ema', why) == '{"path": "a.txt", "content": "Mail '


def test_a_placeholder_with_written_out_brackets_comes_back_in_cut_arguments():
    assert _reply('{"path": "a.txt", "content": "Mail \\u005bemail-1\\u005d and', "length") == \
        '{"path": "a.txt", "content": "Mail robin@corp.test and'


@pytest.mark.parametrize("said, named", [
    ("Build a DCF from 'Client A/results.pdf'", ["Client A"]),
    ('Build a DCF from "Client A/results.pdf"', ["Client A"]),
    ("Build a DCF from Client A/results.pdf", ["Client A"]),
    ("Build a DCF from A/results.pdf", ["A"]),
    ("Build a DCF from 'A/results.pdf'", ["A"]),
    ("Build a DCF from 'Client A/results.pdf' and A/results.pdf", ["A", "Client A"]),
    ("Use the client's file A/results.pdf", ["A"]),
])
def test_only_the_named_folder_is_read_ahead(tmp_path, said, named):
    for d in ("Client A", "A", "B"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "results.pdf").write_bytes(b"%PDF-1.4 " + d.encode())
    assert sorted(p.parent.name for p in PW.candidates([], tmp_path, said)) == named


def test_a_quoted_folder_that_is_not_there_reads_no_other(tmp_path):
    (tmp_path / "A").mkdir()
    (tmp_path / "A" / "results.pdf").write_bytes(b"%PDF-1.4")
    assert PW.candidates([], tmp_path, "Build a DCF from 'Client A/results.pdf'") == []
