"""A chat hides addresses and social security numbers by redact.py's own rules (what a log hides), and nothing else: no
phone or card number, and so no figure of a table. Which chats: test_private_which_chats.py."""
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meshpool_harness import redact as R  # noqa: E402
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
_WORD = re.compile(r"\[(email|ssn)-\d+\]")
_LOG_WORD = {"email": "[email]", "ssn": "[SSN]"}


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


def test_a_chat_hides_addresses_and_social_security_numbers_and_nothing_else():
    texts = [b + v + a for v in _values() for b in BEFORE for a in AFTER] + list(_tables(300))
    for text in texts:
        w = PrivateWords()
        sent = w.hide(text)
        assert _as_in_a_log(sent) == _only_addresses(text), text
        assert w.show(sent) == text
    assert all(PrivateWords().hide(t) == t for t in _tables(300))


def test_what_stands_behind_a_backslash_is_sent_as_before():
    unclear = 0
    for v in _values():
        for before, after in ESCAPES:
            text, w = f"Open {before}{v}{after} now", PrivateWords()
            sent = w.hide(text)
            if v in MAILS and before != r'\"':
                unclear += 1                                 # no word for it
                assert sent == text and not w._mark
                continue
            assert _as_in_a_log(sent) == _only_addresses(text), text
            assert w.show(sent) == text
    assert unclear == 36


def test_arguments_of_a_tool_call_are_searched_as_the_text_they_stand_for():
    for v in _values() + list(_tables(60)):
        args = json.dumps({"content": f"Row {v} 12\nRent 450 450 1200\n{v}", "n": 12}, ensure_ascii=False)
        w = PrivateWords()
        sent = w.hide_arguments(args)
        assert json.loads(_as_in_a_log(sent)) == {"content": _only_addresses(json.loads(args)["content"]), "n": 12}, args
        assert json.loads(w.show_arguments(sent)) == json.loads(args)


def test_the_name_of_a_picture_stays_in_a_chat():
    text = '<img srcset="a/logo.png 1x, a/logo@2x.png 2x">'
    assert PrivateWords().hide(text) == text
