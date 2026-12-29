"""Regression tests for placeholders going out and coming back (private_words.py and agent/private.py)."""
import json
import threading

import pytest

from meshpool_harness.agent import private as PRIV
from meshpool_harness.core import private_words as PW

MAIL1 = "acct1@contoso-demo.com"
MAIL2 = "acct2@contoso-demo.com"
MAIL3 = "acct3@contoso-demo.com"
PHONE = "+20 100 123 4567"
CARD = 4111111111111111
CARD_BAD = 4111111111111112


class _Agent:
    pass


@pytest.fixture(autouse=True)
def _default_scrub(monkeypatch):
    monkeypatch.delenv("MH_SCRUB_PERSONAL", raising=False)


def _reply_msg(content="", *, reasoning_content=None, tool_calls=None):
    msg = {"role": "assistant", "content": content}
    if reasoning_content is not None:
        msg["reasoning_content"] = reasoning_content
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    return {"choices": [{"message": msg}]}


def test_literal_placeholder_already_used_is_hidden_and_restored():
    a = _Agent()
    req = PRIV.Request(a)
    first = req.body({"messages": [
        {"role": "system", "content": "You help."},
        {"role": "user", "content": f"Send invoice to {MAIL1}"},
    ]})
    assert first["messages"][1]["content"] == "Send invoice to [email-1]"
    assert PRIV.NOTE in first["messages"][0]["content"]

    second = req.body({"messages": [
        {"role": "system", "content": "You help."},
        {"role": "user", "content": f"Send invoice to {MAIL1}"},
        {"role": "user", "content": "Template [email-1], [Email-1], [email-1] and [email-5]"},
    ]})
    # NOTE is appended after hiding so its example placeholders stay untouched.
    assert second["messages"][0]["content"].endswith(PRIV.NOTE)
    sent_tpl = second["messages"][2]["content"]
    assert sent_tpl == "Template [email-2], [email-3], [email-2] and [email-5]"

    resp = req.reply(_reply_msg("Wrote [email-2], [email-3], [email-5] for [email-1]"))
    assert resp["choices"][0]["message"]["content"] == f"Wrote [email-1], [Email-1], [email-5] for {MAIL1}"

    # An unallocated placeholder seen in text keeps its number reserved.
    third = req.body({"messages": [{"role": "user", "content": f"{MAIL2} and {MAIL3}"}]})
    assert third["messages"][0]["content"] == "[email-4] and [email-6]"


def test_literal_placeholder_beside_unused_one_in_same_message():
    w = PW.PrivateWords()
    assert w.hide(f"to {MAIL1}") == "to [email-1]"
    hidden = w.hide("keep [email-1] and [email-2]")
    assert hidden == "keep [email-3] and [email-2]"
    assert w.show(hidden) == "keep [email-1] and [email-2]"


def test_card_integer_in_tool_arguments_is_hidden(monkeypatch):
    a = _Agent()
    req = PRIV.Request(a, numbers=True)
    str_args = json.dumps({
        "card": CARD,
        "nested": [{"card": CARD}],
        "bad_luhn": CARD_BAD,
        "small": 42,
        "phone_int": 4155550132,
        "neg": -CARD,
        "flag": True,
        "off": False,
        "flt": float(CARD),
    })
    obj_args = {
        "card": CARD,
        "bad_luhn": CARD_BAD,
        "flag": True,
        "flt": float(CARD),
    }
    msgs = [{"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "pay", "arguments": str_args}},
        {"id": "c2", "type": "function", "function": {"name": "pay", "arguments": obj_args}},
    ]}]
    before = json.dumps(msgs)
    sent = req.body({"messages": msgs})
    assert json.dumps(msgs) == before

    out_str = json.loads(sent["messages"][0]["tool_calls"][0]["function"]["arguments"])
    assert out_str["card"] == "[card-1]"
    assert out_str["nested"] == [{"card": "[card-1]"}]
    assert out_str["bad_luhn"] == CARD_BAD and isinstance(out_str["bad_luhn"], int)
    assert out_str["small"] == 42
    assert out_str["phone_int"] == 4155550132
    assert out_str["neg"] == -CARD
    assert out_str["flag"] is True and out_str["off"] is False
    assert out_str["flt"] == float(CARD) and isinstance(out_str["flt"], float)

    out_obj = sent["messages"][0]["tool_calls"][1]["function"]["arguments"]
    assert out_obj == {"card": "[card-1]", "bad_luhn": CARD_BAD, "flag": True, "flt": float(CARD)}

    # A time stamp in milliseconds goes out as a word when its digits pass the check of a card, as before; now it comes back, as text.
    args = json.dumps({"at": [*range(1798515136000, 1798515136010)]})
    w = PW.PrivateWords()
    for sent in (json.loads(w.show_arguments(w.hide_arguments(args))), w.show_arguments(w.hide_arguments(json.loads(args)))):
        assert [int(x) for x in sent["at"]] == json.loads(args)["at"]

    # The same digits as text have the same word.
    assert PRIV.words(a).hide(str(CARD)) == "[card-1]" and PRIV.words(a).show("[card-1]") == str(CARD)

    # Sensitive level hides card integers too.
    monkeypatch.setenv("MH_SCRUB_PERSONAL", "2")
    a2 = _Agent()
    sent2 = PRIV.Request(a2, numbers=True).body({"messages": [{"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "pay", "arguments": json.dumps({"card": CARD})}},
    ]}]})
    assert json.loads(sent2["messages"][0]["tool_calls"][0]["function"]["arguments"]) == {"card": "[card-1]"}


def test_reasoning_content_restored_on_reply_and_hidden_on_send():
    a = _Agent()
    req = PRIV.Request(a, numbers=True)
    req.body({"messages": [
        {"role": "user", "content": f"Contact {MAIL1} or {PHONE}"},
        {"role": "user", "content": "Template uses [email-1]"},
    ]})

    raw_reasoning = "Need to contact [email-1] and +20 [phone-1], keeping [email-2] and [email-9]."
    resp = req.reply(_reply_msg("Done for [email-1].", reasoning_content=raw_reasoning))
    shown_reasoning = resp["choices"][0]["message"]["reasoning_content"]
    assert shown_reasoning == f"Need to contact {MAIL1} and {PHONE}, keeping [email-1] and [email-9]."

    # Show then hide within one chat gives back the same text letter for letter.
    sent_again = req.body({"messages": [resp["choices"][0]["message"]]})
    assert sent_again["messages"][0]["reasoning_content"] == raw_reasoning

    # Old reasoning saved while hiding was off is hidden before leaving.
    a2 = _Agent()
    sent_old = PRIV.Request(a2).body({"messages": [
        {"role": "assistant", "content": "ok", "reasoning_content": f"Email {MAIL2}"},
    ]})
    assert MAIL2 not in sent_old["messages"][0]["reasoning_content"]
    assert sent_old["messages"][0]["reasoning_content"] == "Email [email-1]"


def test_escaped_placeholder_in_tool_arguments_is_restored():
    a = _Agent()
    req = PRIV.Request(a)
    req.body({"messages": [
        {"role": "user", "content": f"Send to {MAIL1} and {MAIL2}"},
        {"role": "user", "content": "Literal [email-1]"},
    ]})

    escaped_only = '{"to": "\\u005bemail-1\\u005d"}'
    mixed = '{"to": "[\\u0065mail-1]", "cc": "[email-2]"}'
    raw_with_other_escape = '{"path":  "caf\\u00e9.txt", "to": "[email-1]"}'
    unknown_escaped = '{"path":  "a.txt", "tag": "\\u005bemail-9\\u005d"}'
    literal_mark = '{"tag":  "[email-3]", "note": "caf\\u00e9"}'
    literal_escaped = '{"tag": "\\u005bemail-3\\u005d"}'
    cut_json = '{"to": "[email-1]", "more": "\\u005bemail-2\\u005d'

    calls = [
        {"id": "c1", "type": "function", "function": {"name": "f", "arguments": escaped_only}},
        {"id": "c2", "type": "function", "function": {"name": "f", "arguments": mixed}},
        {"id": "c3", "type": "function", "function": {"name": "f", "arguments": raw_with_other_escape}},
        {"id": "c4", "type": "function", "function": {"name": "f", "arguments": unknown_escaped}},
        {"id": "c5", "type": "function", "function": {"name": "f", "arguments": literal_mark}},
        {"id": "c6", "type": "function", "function": {"name": "f", "arguments": literal_escaped}},
        {"id": "c7", "type": "function", "function": {"name": "f", "arguments": cut_json}},
    ]
    resp = req.reply(_reply_msg("", tool_calls=calls))
    got = [c["function"]["arguments"] for c in resp["choices"][0]["message"]["tool_calls"]]

    assert json.loads(got[0]) == {"to": MAIL1}
    assert json.loads(got[1]) == {"to": MAIL1, "cc": MAIL2}
    # When raw text already showed all placeholders, keep formatting and other escapes letter for letter.
    assert got[2] == '{"path":  "caf\\u00e9.txt", "to": "' + MAIL1 + '"}'
    assert got[3] == unknown_escaped
    # Restoring a literal placeholder must not substitute a second time.
    assert got[4] == '{"tag":  "[email-1]", "note": "caf\\u00e9"}'
    assert json.loads(got[5]) == {"tag": "[email-1]"}
    # Cut-off JSON gets its values back too, also where the brackets are written out.
    assert got[6] == '{"to": "' + MAIL1 + '", "more": "' + MAIL2


def test_shown_calls_drops_unfinished_placeholder_at_end_only():
    a = _Agent()
    PRIV.Request(a).body({"messages": [{"role": "user", "content": f"Mail {MAIL1}"}]})

    live = {
        0: {"id": "c0", "function": {"name": "write", "arguments": '{"content": "to [email-1] and [email-'}},
        1: {"id": "c1", "function": {"name": "write", "arguments": '{"content": "to [email-1] and [em'}},
        2: {"id": "c2", "function": {"name": "write", "arguments": '{"content": "to [email-1] and [email-1'}},
        3: {"id": "c3", "function": {"name": "write", "arguments": '{"items": ['}},
        4: {"id": "c4", "function": {"name": "write", "arguments": '{"content": "to [email-1]'}},
        5: {"id": "c5", "function": {"name": "write", "arguments": '{"content": "keep [email-"}'}},
    }
    shown = PRIV.shown_calls(a, live)

    assert shown[0]["function"]["arguments"] == f'{{"content": "to {MAIL1} and '
    assert shown[1]["function"]["arguments"] == f'{{"content": "to {MAIL1} and [em'      # may be code: "row[c"
    assert shown[2]["function"]["arguments"] == f'{{"content": "to {MAIL1} and '
    # A lone "[" stays.
    assert shown[3]["function"]["arguments"] == '{"items": ['
    # A complete placeholder at the end is restored, not dropped.
    assert shown[4]["function"]["arguments"] == f'{{"content": "to {MAIL1}'
    # Complete JSON arguments are not touched.
    assert shown[5]["function"]["arguments"] == '{"content": "keep [email-"}'
    # show_arguments itself does not drop the tail.
    assert PRIV.words(a).show_arguments('{"content": "to [email-1] [email-') == f'{{"content": "to {MAIL1} [email-'


def test_two_threads_show_reads_while_hide_adds():
    w = PW.PrivateWords()
    errors: list[BaseException] = []
    done = threading.Event()
    added: list[tuple[str, str]] = []

    def writer():
        try:
            for i in range(400):
                addr = f"u{i}@contoso-demo.com"
                mark = w.hide(addr)
                added.append((mark, addr))
                if i % 20 == 0:
                    lit = w.hide(mark)
                    added.append((lit, mark))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            done.set()

    def reader():
        try:
            i = 0
            while not done.is_set() or i < 50:
                idx = (i % 400) + 1
                mark = f"[email-{idx}]"
                out = w.show(f"v={mark}")
                assert out.startswith("v=")
                arg_out = w.show_arguments(f'{{"v": "\\u005bemail-{idx}\\u005d"}}')
                val = json.loads(arg_out)["v"]
                assert val == mark or val.endswith("@contoso-demo.com") or (val.startswith("[email-") and val.endswith("]"))
                i += 1
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    t1 = threading.Thread(target=writer)
    t2 = threading.Thread(target=reader)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert not errors
    for mark, expected in added:
        assert w.show(mark) == expected
