"""Which requests have numbered words, whatever is written against a value.

An ordinary chat has them: a value leaves as "[email-1]" and comes back. A chat on the Responses interface and the summary of a
long chat always had plain words ("[email]"), which are not put back: they send exactly what redact.py's rules leave."""
import dataclasses
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_agent_stream import Srv, _env, agent, chunk, js, reply, sse  # noqa: E402, F401

from meshpool_harness import redact as R  # noqa: E402
from meshpool_harness.agent import private as PRIV  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core import textcalls  # noqa: E402
from meshpool_harness.core.private_words import PrivateWords  # noqa: E402

VALUES = {"[email]": "sara@corp.test", "[phone]": "+44 20 7946 0958", "[SSN]": "123-45-6789", "[card]": "4111 1111 1111 1111", "~": "/home/janeroe"}
MARKS = {"[email]": "[email-1]", "[SSN]": "[ssn-1]"}
BESIDE = ["", " ", "-", "_", ".", "/", "\\", "x", "7", "+", "@", "'", '"', "(", ")", "[", "]", "=", ":", ",", "%", "\n", "-backup", "_report.csv", ".csv",
          "\u00e9", "\u0645", "\u200f"]


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("MH_SCRUB_PERSONAL", raising=False)
    monkeypatch.setattr("meshpool_harness.core.wire.time.sleep", lambda s: None)


def _turn(a):
    return a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})[0]


def _beside():
    return [(kind, b, a) for kind in VALUES for b in BESIDE for a in BESIDE]


def _call(args):
    return {"id": "c1", "type": "function", "function": {"name": "write_file", "arguments": json.dumps(args)}}


def _texts(v):
    """Every text in v, also those inside a tool call's JSON."""
    if isinstance(v, str):
        yield v
    for x in v.values() if isinstance(v, dict) else v if isinstance(v, list) else ():
        yield from _texts(x)


def test_an_ordinary_chat_puts_back_exactly_what_it_took_out():
    """The model writes the word with anything against it, and it comes back with that. No word stands for more or less."""
    for kind, b, a in _beside():
        text, w = f"See {b}{VALUES[kind]}{a} now", PrivateWords()
        w.hide(f"{VALUES['[email]']} {VALUES['[SSN]']}")
        assert w.show(w.hide(text)) == text
        args = json.dumps({"path": text})
        assert json.loads(w.show_arguments(w.hide_arguments(args))) == {"path": text}
        if kind in MARKS:
            assert w.show(f"See {b}{MARKS[kind]}{a} now") == text
            assert json.loads(w.show_arguments(json.dumps({"path": f"See {b}{MARKS[kind]}{a} now"}))) == {"path": text}


def _responses(monkeypatch):
    monkeypatch.setenv("MH_WIRE", "responses")
    caps = Agent._caps
    monkeypatch.setattr(Agent, "_caps", lambda self, *a: dataclasses.replace(caps(self, *a), wire="responses"))


def _answer(text):
    return js({"id": "r", "status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}],
               "usage": {"input_tokens": 1, "output_tokens": 1}})


def test_a_chat_on_the_responses_interface_sends_the_plain_words(tmp_path, monkeypatch):
    """Also after ordinary turns of the same chat, and whatever a file or an earlier answer has written against a value."""
    s = Srv(sse(chunk("Saved [email-1]_report.csv and [ssn-1]-backup"), chunk(finish="stop")), _answer("[email]_report.csv, [email-1], [ssn-1]"))
    a = agent(tmp_path, s, monkeypatch)
    a.messages = [{"role": "system", "content": "You help."}, {"role": "user", "content": " ".join(VALUES.values())}]
    first = _turn(a)
    assert first["content"] == "Saved sara@corp.test_report.csv and 123-45-6789-backup"
    lines = [f"See {b}{VALUES[kind]}{x} now" for kind, b, x in _beside()]
    a.messages += [first, {"role": "user", "content": "And this?"}, {"role": "assistant", "content": "", "tool_calls": [_call({"path": "a.txt", "content": lines})]},
                   {"role": "tool", "tool_call_id": "c1", "content": "\n".join(lines)}, {"role": "user", "content": "Go on"}]
    _responses(monkeypatch)
    want = list(_texts(R.scrub_messages(a._body()["messages"])))
    answer = _turn(a)
    s.close()
    body = s.reqs[-1]["body"]
    sent = list(_texts(body.get("input") or body["messages"]))
    said = [t for t in want if len(t) > 20 and "You help." not in t]
    assert len(said) >= 4 and all(t in sent for t in said)
    assert PRIV.NOTE not in json.dumps(body) and not any(t.count("[email-1]") for t in sent)
    assert answer["content"] == "[email]_report.csv, [email-1], [ssn-1]"            # nothing is put back here


@pytest.mark.parametrize("b,a", [("", "-backup"), ("", "_report.csv"), ("card_", ""), ("x-", ""), ("", "")])
def test_a_summary_that_is_cut_off_and_continued_shows_no_value(tmp_path, monkeypatch, b, a):
    marks = " ".join(f"{b}{m}{a}" for m in ("[email-1]", "[phone-1]", "[ssn-1]", "[card-1]", "[email]", "[SSN]"))
    cut = reply("Files: " + marks)
    cut["choices"][0]["finish_reason"] = "length"
    s = Srv(js(cut), js(reply(" and more.")))
    ag = agent(tmp_path, s, monkeypatch)
    ag.messages = [{"role": "system", "content": "You help."}, {"role": "user", "content": "Main task: " + ", ".join(VALUES.values())}]
    PRIV.Request(ag).body({"messages": ag.messages})                    # an ordinary turn gave the values their words
    for i in range(8):
        ag.messages += [{"role": "assistant", "content": f"Step {i}: " + ", ".join(VALUES.values())}, {"role": "user", "content": f"Continue {i}"}]
    got = ag.compact_now()
    s.close()
    assert got and got["model"] is True and len(s.reqs) >= 2
    for r in s.reqs:
        text = json.dumps(r["body"], ensure_ascii=False)
        assert not [v for v in VALUES.values() if v in text]
    assert "Files: " + marks in ag.messages[2]["content"]                # as the model wrote it


# ---- a tool call the model wrote as text
SPELLED = r'{"path": "a.txt", "content": "to \u005bemail-1\u005d, [\u0065mail-2]"}'
STYLES = ['<tool_call>{"name": "write_file", "arguments": %s}</tool_call>', '{"name": "write_file", "arguments": %s}', '[TOOL_CALLS][{"name": "write_file", "arguments": %s}]']


@pytest.mark.parametrize("style", STYLES)
def test_a_call_written_as_text_holds_the_real_value_however_it_is_spelled(style):
    a = SimpleNamespace()
    r = PRIV.Request(a)
    r.body({"messages": [{"role": "user", "content": "Mail sara@corp.test"}, {"role": "user", "content": "My template has the field [email-1]"}]})
    msg = r.reply({"choices": [{"message": {"role": "assistant", "content": style % SPELLED}}]})["choices"][0]["message"]
    msg = PRIV.read_calls(a, msg, lambda m: (textcalls.recover(m, ["write_file"]), m)[1])
    args = json.loads(msg["tool_calls"][0]["function"]["arguments"])
    assert args == {"path": "a.txt", "content": "to sara@corp.test, [email-1]"}      # the person's own word stays their word


def test_text_that_is_no_call_stays_as_it_was_shown():
    a = SimpleNamespace()
    r = PRIV.Request(a)
    r.body({"messages": [{"role": "user", "content": "Mail sara@corp.test"}]})
    msg = r.reply({"choices": [{"message": {"content": r"Write \u005b and [email-1]"}}]})["choices"][0]["message"]
    assert PRIV.read_calls(a, dict(msg), lambda m: (textcalls.recover(m, ["write_file"]), m)[1]) == msg == {"content": r"Write \u005b and sara@corp.test"}


@pytest.mark.parametrize("takes_tools", [True, False])
@pytest.mark.parametrize("style", STYLES)
def test_a_file_written_by_such_a_call_holds_the_real_value(tmp_path, monkeypatch, style, takes_tools):
    call = style % r'{"path": "to.txt", "content": "to \u005bemail-1\u005d"}'
    refused = [] if takes_tools else [js({"error": "this model does not support tools"}, 400)]
    s = Srv(*refused, sse(chunk(call), chunk(finish="stop")), js(reply("Saved.")))
    a = agent(tmp_path, s, monkeypatch)
    a.send("Put sara@corp.test in to.txt")
    s.close()
    assert (Path(a.root) / "to.txt").read_text(encoding="utf-8").strip() == "to sara@corp.test"


def test_the_same_when_the_reply_comes_in_one_piece_from_a_model_without_tools(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_STREAM", "0")
    call = STYLES[0] % r'{"path": "to.txt", "content": "to \u005bemail-1\u005d"}'
    s = Srv(js({"error": "this model does not support tools"}, 400), js(reply("For [email-1]:\n" + call)), js(reply("Saved.")))
    a = agent(tmp_path, s, monkeypatch)
    a.send("Put sara@corp.test in to.txt")
    s.close()
    assert (Path(a.root) / "to.txt").read_text(encoding="utf-8").strip() == "to sara@corp.test"
    said = [m["content"] for m in a.messages if m.get("tool_calls")]
    assert said and "[email-1]" not in str(said), said                       # nor in the words around the call


def test_a_side_answer_in_between_does_not_change_how_a_call_is_read():
    """A side question is answered in the same chat while the main reply is still being read."""
    a = SimpleNamespace()
    r = PRIV.Request(a)
    r.body({"messages": [{"role": "user", "content": "Mail sara@corp.test"}]})
    text = "For [email-1]:\n" + STYLES[0] % SPELLED
    msg, side = [r.reply({"choices": [{"message": {"role": "assistant", "content": c}}]})["choices"][0]["message"]
                 for c in (text, r"In JSON a bracket is \u005b")]
    read = lambda m: (textcalls.recover(m, ["write_file"]), m)[1]  # noqa: E731
    got = PRIV.read_calls(a, msg, read)
    assert "to sara@corp.test" in json.loads(got["tool_calls"][0]["function"]["arguments"])["content"]
    assert got["content"].strip() == "For sara@corp.test:"
    assert not PRIV.read_calls(a, side, read).get("tool_calls")
