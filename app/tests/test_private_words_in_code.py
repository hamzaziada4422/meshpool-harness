"""A word in brackets that is code stays code: row[EMAIL-1] is a place in a list, not the address the chat knows."""
import json
import re
import time

import pytest

from meshpool_harness.agent import private as PRIV
from meshpool_harness.core import private_words as PW

MAIL = "sara@corp.test"
SSN = "123-45-6789"


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("MH_SCRUB_PERSONAL", raising=False)


def _words():
    w = PW.PrivateWords()
    assert w.hide(f"to {MAIL} or {SSN}") == "to [email-1] or [ssn-1]"
    return w


CODE = ["x = row[EMAIL-1]", "x = row[Email-1]", "a = d2[SSN-1]", "b = rows_[EMAIL-1]", "b = rows__[EMAIL-1]", "c = rows()[EMAIL-1]",
        "d = rows[0][EMAIL-1]", "d = [EMAIL]" + "[EMAIL-1]" * 20, "e = rows[EMAIL-1][SSN-1]", "f = {}\ng = f.get(k)[SSN-1] + 1", 'x = {0: "ok"}[EMAIL-1]',
        r"C:\reports\Cafe[EMAIL-1].txt", r"D:\bad[SSN-1]", r"D:\db[EMAIL-1]", "x" + "_" * 70 + "[EMAIL-1]"]
TEXT = ["[email-1]", "Write to [email-1].", "mailto:[email-1]", "<[email-1]>", "'[email-1]'", "To:\n[email-1]", "a=[email-1],[ssn-1]",
        "\u0625\u0644\u0649[email-1]", "alex\u674e[email-1]", r'print("To:\n[email-1]")', r'print("a\t[ssn-1]")',
        r"echo -e '\033[1m[email-1]\033[0m'", "\x1b[1m[email-1]", "?to%3A[email-1]", "[email-1][ssn-1]", "{name}[email-1]",
        "See _[email-1]_ now", "__[email-1]__ or *[ssn-1]*", "_[email-1]", "x[email-1]", "7[ssn-1]", "(1)[email-1]", "Mail [EMAIL-1] or [Ssn-1].", r'print("To:\n[EMAIL-1]")',
        r'print("To:\012[EMAIL-1]")', r'print("To:\U0000000A[EMAIL-1]")', r'print("To:\N{LINE FEED}[EMAIL-1]")', r'"To:\u{a}[EMAIL-1]"',
        r'"To:\x{0a}[EMAIL-1]"', r'content: "To:\00000a[EMAIL-1]"', r'"To:\cJ[EMAIL-1]"', r'print("\x1b[38:2::255:0:0m[EMAIL-1]\x1b[0m")', "\x1b[4:3m[EMAIL-1]",
        "\x1b[" + "1;" * 40 + "31m[EMAIL-1]", r'content: "To:\a[EMAIL-1]"',
        r'content: "\A0[EMAIL-1]";', r'content: "\AE[EMAIL-1]";', r'content: "prefix \AE[EMAIL-1]"', "Recipients: [email-9]_[EMAIL-1]", r"content: '\ab[EMAIL-1]'", r'content: "\c3\A9[EMAIL-1]";', "[email-1]" + "[ssn-1]" * 20]


@pytest.mark.parametrize("code", CODE)
def test_code_is_left_as_the_model_wrote_it(code):
    w = _words()
    assert w.show(code) == code
    args = json.dumps({"path": "a.py", "text": f"first\n{code}\n"})
    assert w.show_arguments(args) == args
    assert w.show_arguments({"text": code}) == {"text": code}
    assert w.hide(code) == code                          # and it goes out again letter for letter
    assert w.show(w.hide(code)) == code


@pytest.mark.parametrize("text", TEXT)
def test_a_placeholder_in_text_still_becomes_the_value(text):
    w = _words()
    want = re.sub(r"(?i)\[ssn-1\]", SSN, re.sub(r"(?i)\[email-1\]", MAIL, text))
    assert w.show(text) == want
    assert json.loads(w.show_arguments(json.dumps({"text": text}))) == {"text": want}
    assert json.loads(w.show_arguments(json.dumps({"text": text}, ensure_ascii=False))) == {"text": want}


def test_a_line_that_begins_with_a_placeholder_in_the_json_of_a_call():
    w = _words()
    assert w.show_arguments(r'{"text": "To:\n[email-1]\t[ssn-1]"}') == r'{"text": "To:\n' + MAIL + r'\t' + SSN + '"}'
    assert w.show_arguments(r'{"text": "x = row[EMAIL-1]\n[email-1]') == r'{"text": "x = row[EMAIL-1]\n' + MAIL      # cut off
    assert json.loads(w.show_arguments(r'{"text": "row\u005bEMAIL-1\u005d \u005bemail-1\u005d"}')) == {"text": f"row[EMAIL-1] {MAIL}"}


def test_a_bracket_the_code_itself_spells_out_stays_in_a_call_that_was_cut_off():
    text = r's = r"\u005bEMAIL-1]"' + "\n"                 # in the JSON: \\u005b, a backslash and five characters
    cut = json.dumps({"text": text})[:-2]
    got = _words().show_arguments(cut)
    assert got == cut and json.loads(got + '"}') == {"text": text}
    assert _words().show_arguments(r'{"text": "C:\\\u005bemail-1]') == r'{"text": "C:\\' + MAIL


@pytest.mark.parametrize("reply", ["[email-1]2[EMAIL-2]", "x[email-1]2", "[email-1]_old", "[email-1]\u0648[ssn-1]", "7[ssn-1]", "[ssn-1]5", "no-[ssn-1]-b", "[email-1]2[ssn-1]", "[email-1]2[email-2]", "[email-1]2-3", "[email-1]_[email-2]"])
def test_a_value_the_chat_knows_goes_out_hidden_with_anything_against_it(reply):
    w = _words()
    w.hide("and ops.team@corp.test")
    shown = w.show(reply)
    assert MAIL in shown or SSN in shown
    sent = w.hide(shown)
    assert MAIL not in sent and SSN not in sent and w.show(sent) == shown
    assert json.loads(w.hide_arguments(json.dumps({"t": shown}))) == {"t": sent}


@pytest.mark.parametrize("code", ["\x1b[38:2::255:0:0m", "\x1b[" + "1;" * 40 + "31m"])
def test_an_address_right_behind_a_colour_code_goes_out_hidden(code):
    w = _words()
    sent = w.hide(code + MAIL + "\x1b[0m")
    assert MAIL not in sent and w.show(sent) == code + MAIL + "\x1b[0m"


def test_brackets_a_text_itself_has_behind_an_address_stay_brackets():
    """With the address hidden, the brackets no longer stood behind a letter, and another person's address took their place."""
    w = _words()
    w.hide("and ben@corp.test")
    for text in (f"reports/{MAIL}_[EMAIL-2].txt", f"reports/{MAIL}2[Email-2].txt", f"reports/{SSN}_[EMAIL-2].txt", f"{MAIL}__[EMAIL-2FA]",
                 *(f"reports/{v}{'_' * n}[EMAIL-2].txt" for v in (SSN, MAIL) for n in (0, 105, 106, 113, 114, 119, 120, 121, 5000))):
        sent = w.hide(text)
        assert w.show(sent) == text and MAIL not in sent and SSN not in sent
        assert json.loads(w.show_arguments(json.dumps({"path": sent}))) == {"path": text}


def test_an_address_of_one_digit_does_not_cut_a_number_in_two():
    w = PW.PrivateWords()
    w.hide("9@corp.test")
    assert w.hide(SSN + "@corp.test2") == "[ssn-1]@corp.test2"
    assert w.hide("19@corp.test2") == "1[email-1]2"


def test_part_of_another_address_is_not_taken_for_the_known_one():
    w = PW.PrivateWords()
    w.hide("ana@acme.co")
    for text in (r"C:\ana@acme.com", "ana@acme.co.csv", "ana@acme.co2.csv", "ana@acme.co_old.x"):
        assert w.hide(text) == text
    assert w.hide("ana@acme.co2-eu.test and ana@acme.co2.") == "[email-2] and [email-1]2."


def test_many_placeholders_behind_a_long_run_of_backslashes_cost_no_time():
    w, t = _words(), time.perf_counter()
    text = "\\" * 1_000_000 + "[SSN-1] " * 50
    assert json.loads(w.show_arguments(json.dumps({"text": text})))["text"].count(SSN) == 50
    assert time.perf_counter() - t < 2


def test_a_long_word_or_many_addresses_cost_no_time():
    w = _words()
    t = time.perf_counter()
    for text in ("a" * 200_000, ("a" * 300 + "@") * 2_000, "ab@corp.test2 " * 20_000, "1-" * 100_000):
        assert w.show(w.hide(text)) == text
    assert time.perf_counter() - t < 4


@pytest.mark.parametrize("mark", ["[email-1]", "[EMAIL-1]"])
def test_a_long_run_of_backslashes_in_front_costs_no_time(mark):
    w, t = _words(), time.perf_counter()
    assert json.loads(w.show_arguments(json.dumps({"pad": "\\" * 20_000, "text": mark})))["text"] == MAIL
    assert time.perf_counter() - t < 2                   # it took a quarter of a minute


def test_a_long_row_of_placeholders_costs_no_time():
    t = time.perf_counter()
    for row in ("[EMAIL-1]" * 12_000 + ".", "[email-1]" * 12_000 + ".", '"[EMAIL-1]' * 12_000):
        w = _words()
        s = PW.Stream(w)
        assert s.feed(row) + s.end() == w.show(row)
        assert json.loads(w.show_arguments(json.dumps({"text": row})))["text"] == w.show(row)
    assert time.perf_counter() - t < 4                   # the first one alone took nine seconds


def test_code_behind_many_escapes_in_the_json_of_a_call():
    args = r'{"text": "row' + r"\u005f" * 10 + '[EMAIL-1]"}'
    assert json.loads(args) == {"text": "row__________[EMAIL-1]"}
    assert json.loads(_words().show_arguments(args)) == json.loads(args)


@pytest.mark.parametrize("text", CODE + TEXT)
def test_streamed_text_reads_the_same_however_it_is_cut(text):
    for size in (1, 2, 3, 5, 7):
        w = _words()
        s = PW.Stream(w)
        got = "".join(s.feed(text[i:i + size]) for i in range(0, len(text), size)) + s.end()
        assert got == w.show(text)


@pytest.mark.parametrize("text", [f"Sara (CFO){MAIL}", f"[1]{MAIL} and (2){SSN}", f'tag = "{MAIL}[EMAIL-1]"',
                                  f"{SSN}[SSN-1][email-1]", f"[EMAIL-1][EMAIL-1] {MAIL} [email-1][EMAIL-1]"])
@pytest.mark.parametrize("words", [PW.PrivateWords, _words])
def test_what_the_person_wrote_against_an_address_comes_back(text, words):
    w = words()
    sent = w.hide(text)
    assert MAIL not in sent and SSN not in sent
    assert w.show(sent) == text
    assert json.loads(w.show_arguments(json.dumps({"t": sent}))) == {"t": text}
    s = PW.Stream(w)
    assert "".join(s.feed(c) for c in sent) + s.end() == text


def test_a_file_the_agent_writes_holds_the_code_and_the_address():
    class Agent:
        pass
    req = PRIV.Request(Agent())
    req.body({"messages": [{"role": "user", "content": f"Write a script that mails {MAIL}"}]})
    code = "EMAIL = 3\nto = '[email-1]'\nx = row[EMAIL-1]\n"
    call = {"id": "1", "type": "function", "function": {"name": "write_file", "arguments": json.dumps({"text": code})}}
    got = req.reply({"choices": [{"message": {"role": "assistant", "content": "x = row[EMAIL-1]", "tool_calls": [call]}}]})
    m = got["choices"][0]["message"]
    assert m["content"] == "x = row[EMAIL-1]"
    assert json.loads(m["tool_calls"][0]["function"]["arguments"])["text"] == code.replace("[email-1]", MAIL)
