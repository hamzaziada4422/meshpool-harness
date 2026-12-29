"""What a request hid before is still hidden, and no figure is taken out that was not taken out before.

redact.py's own rules (what a log hides) are the measure. A request that always had them (core/wire.SimpleLedger) hides exactly
what they hide, now with numbered words. A request that never had them hides addresses and social security numbers, no more."""
import dataclasses
import json
import random
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_agent_stream import Srv, _env, agent, chunk, js, reply, sse  # noqa: E402, F401

from meshpool_harness import redact as R  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core.private_words import PrivateWords  # noqa: E402

PHONES = ["+44 20 7946 0958", "+20 100 123 4567", "+1 202 555 0142", "(202) 555-0142", "202-555-0142", "202 555 0142", "415.555.0132", "+12025550142",
          "011-234-5678", "+33 6 12 34 56 78", "+61 491 570 006", "+1-202-555-0142", "+20 (100) 123-4567", "020 7946 0958", "+49 30 123456 12"]
MAILS = ["sara@corp.test", "r.ali+x@a.b.co", "ruser@corp.test", "nour@c.test", "git@github.com", "dev@example.com"]
OTHER = ["078-05-1120", "/home/jane", "/Users/omar", r"C:\Users\nina", "/home/robin@corp.test"]
CARDS = [("4", (4, 4, 4, 4)), ("4", (16,)), ("51", (4, 4, 4, 4)), ("37", (4, 6, 5)), ("34", (15,)), ("36", (4, 6, 4)), ("62", (4, 4, 4, 4, 3)),
         ("65", (8, 8)), ("4", (13,)), ("1", (15,)), ("9792", (4, 4, 4, 4))]
BEFORE = ["", "Tel: ", "a,", "(", "\t", "|", "\u0628\u0631\u064a\u062f ", "x=", "Alice ", "No 12 ", "Ref 2002 ", "2026-12-29 ", " 1,200 ", "card ", "https://a.test/"]
AFTER = ["", " x", ",", ")", ".", "\n", "|", " 12 May", " 25%", " 3.5", " AUD", " USD 5", "\t7", " 1200", " -5", "/2", " 2026-12-29", " 12:30", "_old"]
ESCAPES = [(r"C:\work" + "\\", ""), (r"\\server\share" + "\\", r"\invoice.txt"), (r"line\n", r"\n"), (r"Q:\n", ""), ("reports\\", r"\x.txt"), (r'\"', r'\"'),
           (r"one\t", r"\ttwo")]
_WORD = re.compile(r"\[(email|phone|ssn|card|home)-\d+\]")
_LOG_WORD = {"email": "[email]", "phone": "[phone]", "ssn": "[SSN]", "card": "[card]", "home": "~"}


def _values():
    r = random.Random(11)
    out = PHONES + MAILS + OTHER
    for start, shape in CARDS:
        for sep in " -":
            d = start + "".join(r.choice("0123456789") for _ in range(sum(shape) - 1 - len(start)))
            d = next(d + c for c in "0123456789" if R._luhn(d + c))
            groups, i = [], 0
            for n in shape:
                groups.append(d[i:i + n])
                i += n
            out.append(sep.join(groups))
    return out + [x.translate(str.maketrans("0123456789", "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669")) for x in out[-6:]]


def _tables(n):
    r = random.Random(3)
    for i in range(n):
        lo, hi, wide = r.choice([(100, 1999, 3), (100, 1999, 6), (100, 9999, 6), (1000, 9999, 5), (10, 99999, 8)])
        sep = " " if i % 3 else "\t"
        yield "\n".join("Item " + sep.join(r.choice(["", "", "", "+", "-"]) + str(r.randint(lo, hi)) for _ in range(wide)) for _ in range(6)) + \
            f"\n{r.randint(1995, 2030)} 2024 2025 2026\n{1798515136000 + i}"


def _as_in_a_log(text):
    return _WORD.sub(lambda m: _LOG_WORD[m.group(1)], text)


def _only_addresses(text):
    return R._SSN.sub("[SSN]", R._EMAIL.sub(R._email, text))


def test_a_request_that_always_hid_numbers_hides_what_a_log_hides_and_no_more():
    texts = [b + v + a for v in _values() for b in BEFORE for a in AFTER] + list(_tables(300))
    for text in texts:
        w = PrivateWords()
        sent = w.hide(text)
        assert _as_in_a_log(sent) == R.scrub_personal(text), text
        assert w.show(sent) == text


def test_another_request_hides_addresses_and_social_security_numbers_and_nothing_else():
    texts = [b + v + a for v in _values() for b in BEFORE for a in AFTER] + list(_tables(300))
    for text in texts:
        w = PrivateWords()
        sent = w.hide(text, numbers=False)
        assert _as_in_a_log(sent) == _only_addresses(text), text
        assert w.show(sent) == text
    assert all(PrivateWords().hide(t, numbers=False) == t for t in _tables(300))


@pytest.mark.parametrize("numbers", [True, False])
def test_an_address_behind_a_backslash_is_hidden_and_comes_back(numbers):
    rule, unclear = _only_addresses, 0
    for v in _values():
        for before, after in ESCAPES:
            text, w = f"Open {before}{v}{after} now", PrivateWords()
            sent = w.hide(text, numbers=numbers)
            if v in MAILS and (before[-2:] in (r"\n", r"\t") or before == "reports\\" or before.startswith(r"\\server")) and \
                    sent == (R.scrub_personal(text) if numbers else text):
                unclear += 1                                 # nothing says where the address begins: exactly as before, and no word for it
                assert w.show("[email-1]") == "[email-1]"
                continue
            assert rule(sent) == sent, text                  # a log finds nothing more in it
            assert w.show(sent) == text
    assert unclear > 12


def test_whole_messages_are_hidden_as_before():
    values = _values() + list(_tables(60))
    for i, v in enumerate(values):
        said = f"Row {v} 12\nNext {values[i - 1]}"
        shapes = [{"role": "user", "content": said, "name": v}, {"role": "user", "content": [{"type": "text", "text": said}, {"type": "file", "file": {"filename": v}}]},
                  {"role": "assistant", "content": None, "refusal": said, "reasoning_content": said}, {"role": "tool", "tool_call_id": "c", "content": [{"content": said}]},
                  {"role": "user", "content": [{"type": "tool_result", "content": [{"type": "text", "text": said}]}]}]
        w = PrivateWords()
        sent = json.loads(_as_in_a_log(json.dumps(w.hide_messages(shapes), ensure_ascii=False)))
        assert sent == R.scrub_messages(shapes), said


def test_arguments_of_a_tool_call_are_hidden_as_before():
    for v in _values() + list(_tables(60)):
        if "\\" in v or "/home" in v or "/Users" in v or v == "git@github.com":     # a line break took the letter n into the word, or hid the line
            continue
        args = json.dumps({"content": f"Row {v} 12\nRent 450 450 1200\n{v}", "n": 12}, ensure_ascii=False)
        w = PrivateWords()
        sent = w.hide_arguments(args)
        assert _as_in_a_log(sent).replace("\\n[email]", "\\[email]").replace("\\n[SSN]", "\\n078-05-1120") == R.scrub_personal(args), args
        assert json.loads(w.show_arguments(sent)) == json.loads(args)


def test_the_name_of_a_picture_stays_in_a_chat():
    text = '<img srcset="a/logo.png 1x, a/logo@2x.png 2x">'
    assert PrivateWords().hide(text, numbers=False) == text


def test_both_kinds_of_request_in_a_whole_turn(tmp_path, monkeypatch):
    said = "Mail sara@corp.test, call +44 20 7946 0958, card 4111 1111 1111 1111, folder /home/jane/work\nRent 450 450 1200"
    s = Srv(sse(chunk("[email-1]"), chunk(finish="stop")), sse(chunk("[email-1] [phone-2] [card-1] [home-1]/work"), chunk(finish="stop")))
    a = agent(tmp_path, s, monkeypatch)
    a.messages = [{"role": "system", "content": "You help."}, {"role": "user", "content": said}]
    first = a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})[0]
    caps = Agent._caps
    monkeypatch.setattr(Agent, "_caps", lambda self, *a: dataclasses.replace(caps(self, *a), wire="responses"))
    second = a._chat({"in": 0, "cached": 0, "out": 0, "calls": 0})[0]
    s.close()
    chat, responses = (json.dumps(r["body"], ensure_ascii=False) for r in s.reqs)
    assert "corp.test" not in chat and all(x in chat for x in ("+44 20 7946 0958", "4111 1111 1111 1111", "/home/jane/work", "450 450 1200"))
    assert first["content"] == "sara@corp.test"
    assert not any(x in responses for x in ("corp.test", "7946", "4111", "jane"))
    assert second["content"] == "sara@corp.test +44 20 7946 0958 4111 1111 1111 1111 /home/jane/work"
