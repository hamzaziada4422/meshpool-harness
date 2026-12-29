"""Personal data as numbered placeholders, and back (core/private_words.py)."""
import json
import random
import threading
import time

import pytest

from meshpool_harness.core import private_words as PW

A, B = "sara.adel@contoso-demo.com", "omar@contoso-demo.com"


@pytest.fixture
def w():
    return PW.PrivateWords()


def test_one_value_one_placeholder(w):
    assert w.hide(f"{A} and {B}, then {A}") == "[email-1] and [email-2], then [email-1]"
    assert w.hide(f"cc {B}") == "cc [email-2]"
    assert w.hide("call +20 100 123 4567 or (415) 555-0132") == "call [phone-1] or [phone-2]"
    assert w.hide("ssn 123-45-6789, card 4111 1111 1111 1111") == "ssn [ssn-1], card [card-1]"
    assert w.show("[Email-1] [email-9] email-1 [ssn-1]") == f"{A} [email-9] email-1 123-45-6789"


def test_arabic_text_around_an_address(w):
    t = f"ابعت الملف إلى {A} اليوم، ورقمه +20 100 123 4567."
    assert w.hide(t) == "ابعت الملف إلى [email-1] اليوم، ورقمه [phone-1]." and w.show(w.hide(t)) == t


def test_figures_dates_and_ids_stay(w):
    for t in ("+12.3% and +31.6% y-o-y", "EGP 1,234,567.89", "2026-12-28 10:00", "order 1234567890123", "git@github.com:a/b.git",
              "you@example.com", "Q1 100 Q2 200 Q3 300", "1.4155550132"):
        assert w.hide(t) == t


def test_hiding_twice_changes_nothing(w):
    once = w.hide(f"to {A}")
    assert w.hide(once) == "to [email-2]" and w.show(w.hide(once)) == once


def test_a_bracketed_word_of_the_persons_own_never_becomes_an_address(w):
    assert w.hide(f"In my template [email-1] is a field. Send it to {A}") == \
        "In my template [email-1] is a field. Send it to [email-2]"
    assert w.show("[email-1] [email-2]") == f"[email-1] {A}"


def test_messages_are_copied_and_unchanged_ones_are_the_same(w):
    img = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
    msgs = [{"role": "system", "content": "You help."},
            {"role": "user", "content": [{"type": "text", "text": f"mail {A}"}, img]},
            {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": "bash", "arguments": json.dumps({"command": f"printf 'x\n{A}\n' > a.txt"})}}]},
            {"role": "tool", "tool_call_id": "c1", "content": f"line\n{B}"}]
    before = json.dumps(msgs)
    out = w.hide_messages(msgs)
    assert json.dumps(msgs) == before and "contoso-demo" not in json.dumps(out)
    assert out[0] is msgs[0] and out[1]["content"][1] is img and out[1]["content"][0]["text"] == "mail [email-1]"
    args = out[2]["tool_calls"][0]["function"]["arguments"]
    assert json.loads(args) == {"command": "printf 'x\n[email-1]\n' > a.txt"}       # the \n stays an escape
    assert w.show_arguments(args) == msgs[2]["tool_calls"][0]["function"]["arguments"]


def test_escapes_in_a_tools_output_are_not_part_of_the_address(w):
    assert w.hide('{"text": "to\\n' + A + '\\t' + B + '"}') == '{"text": "to\\n[email-1]\\t[email-2]"}'
    assert w.show("[email-1]") == A


def test_arguments_stay_valid_json_also_when_cut(w):
    w.hide("call (415) 555-0132")
    w._value["[email-1]"] = 'a"b\\c'                              # a value JSON has to escape
    assert json.loads(w.show_arguments('{"a": "[email-1] [phone-1]"}')) == {"a": 'a"b\\c (415) 555-0132'}
    assert w.show_arguments('{"a": "to [phone-1] an') == '{"a": "to (415) 555-0132 an'


def test_the_two_levels_and_off(monkeypatch):
    w = PW.PrivateWords("sensitive")
    assert w.hide(f"{A} 123-45-6789 4111111111111111") == f"{A} [ssn-1] [card-1]"
    for v, want in (("", "all"), ("1", "all"), ("2", "sensitive"), ("0", "")):
        monkeypatch.setenv("MH_SCRUB_PERSONAL", v)
        assert PW.level() == want


def test_every_cut_of_a_stream_gives_the_same_text(w):
    w.hide(f"{A} {B} 123-45-6789")
    t = "a [email-1], [x] [email-2][ssn-1] [email-77] list[0] [em [email-1"
    want = w.show(t)
    for size in range(1, 14):
        s = PW.Stream(w)
        assert "".join(s.feed(t[i:i + size]) for i in range(0, len(t), size)) + s.end() == want
    s = PW.Stream(w)
    assert s.feed("plain text") == "plain text" and s.feed("see [1] ") == "see [1] "      # nothing held back for long


def test_text_already_searched_is_not_searched_again(w, monkeypatch):
    msgs = [{"role": "user", "content": f"{i} {A} " + "word " * 50} for i in range(200)]
    first = w.hide_messages(msgs)
    monkeypatch.setattr(w, "_sub", lambda *a: pytest.fail("searched again"))
    assert w.hide_messages(msgs) == first


def test_round_trip_of_made_up_texts(w):
    r = random.Random(7)
    bits = [A, B, "+20 100 123 4567", "+1 (415) 555-0132", "415-555-0133", "123-45-6789", "4111 1111 1111 1111", "[email-3]", "[x]",
            "12%", "EGP 4,500", "مرحبا", "\n", "\\n", "\\", "a.b@", "C:\\new\\n", "https://a.contoso-demo.com/?q=1"]
    for _ in range(300):
        t = r.choice(["", " ", ", "]).join(r.choice(bits) for _ in range(r.randint(1, 9)))
        assert w.show(w.hide(t)) == t, t


def test_from_several_threads(w):
    out = []
    ts = [threading.Thread(target=lambda i=i: out.append(w.hide(f"p{i % 5}@contoso-demo.com x{i}"))) for i in range(60)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert len({o.split()[0] for o in out}) == 5


def test_a_list_of_people_is_hidden_and_a_row_of_figures_is_not():
    w = PW.PrivateWords()
    people = "Sara 415 555 0132\nOmar 415 555 0199\nMona 628 555 0110"
    assert w.hide(people) == "Sara [phone-1]\nOmar [phone-2]\nMona [phone-3]"
    assert w.hide("My number is 415 555 0132") == "My number is [phone-1]"
    table = "Item Q1 Q2 Q3\nRent 450 450 1200\nPower 90 85 310\nTotal 540 535 1510"
    assert w.hide(table) == table
    assert w.hide("Up +12 345 678 EGP on last year") == "Up +12 345 678 EGP on last year"
    assert w.hide("Call +20 100 123 4567 EXT") == "Call [phone-4] EXT"


def test_arguments_are_read_as_the_text_they_stand_for():
    w = PW.PrivateWords()
    same = '{"path":  "a.txt", "n": 1}'
    assert w.hide_arguments(same) is same                        # nothing to hide: letter for letter as it was
    for value in ("x\nsara@contoso-demo.com", r"printf 'x\nsara@contoso-demo.com'", 'say "hi" to sara@contoso-demo.com'):
        out = w.hide_arguments(json.dumps({"c": value}))
        assert "contoso-demo" not in out and "[email-1]" in out and "[email-2]" not in out
        assert json.loads(w.show_arguments(out)) == {"c": value}
    cut = '{"content": "to sara@contoso-demo.com and'
    assert w.show_arguments(w.hide_arguments(cut)) == cut


def test_escaped_words_keep_their_other_escapes():
    w = PW.PrivateWords()
    assert w.hide(r'"\u003csara\u0040contoso-demo.com\u003e"') == r'"\u003c[email-1]\u003e"'
    assert w.hide(r'"\u0627sara@contoso-demo.com"') == r'"\u0627[email-1]"'
    assert w.hide(r"caf\u00e9 \u0041bc 10\u002d20") == r"caf\u00e9 \u0041bc 10\u002d20"


def test_long_unbroken_text_is_fast():
    w = PW.PrivateWords()
    for text in ("QUJD" * 100_000 + r"\u0040x.y", r"a\u0041" * 60_000, "415 555 0132 " * 20_000, r"\north@" * 60_000):
        t0 = time.perf_counter()
        w.hide(text)
        assert time.perf_counter() - t0 < 3
