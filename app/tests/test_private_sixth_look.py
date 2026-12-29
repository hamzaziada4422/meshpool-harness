"""Where a text cannot tell a written-out line break from a folder, nothing is guessed: a wrong address in a file is worse
than one that is not hidden. And reading ahead never takes a file that is not named like a report."""
import json
import random
import time

import pytest

from meshpool_harness import prewarm as PW
from meshpool_harness.core.private_words import PrivateWords


UNCLEAR = [r"Write the address of CORP\tom@acme.io into to.txt", r"Open exports\nina@acme.io.csv", r"Open .\nina@acme.io", r"C:\\nora@acme.io",
           r"Open \\srv\share\nina@acme.io", r"Open data\robin@acme.io\inbox", r"Open inbox\ben@acme.io.json", r"Open C:\work\sara@acme.io",
           r"printf 'Hello\nsara@acme.io\n' > to.txt", r'note: "Hello\nsara@acme.io"', r"s\x61ra@acme.io", r"sara@mail.acme\x2eio",
           r"sara\u0040acme.io", r"s\u0061ra@acme.io", r"sara@mail.acme\u002eio", r"\u00e9mile@corp.io", r"Ren\u00e9@corp.io", r"Ren\u00e9.du@corp.io",
           r"\u1ef3sara@corp.io", r"\u0645\u0631sara@corp.io", r"sara@corp.io\u0645", "o'brien@corp.io", "Rene\u0301.du@corp.io", "to=%3Csara@corp.io",
           "\x1b[01;31msara@corp.io", "jane@acme.co.uk_2024.csv", "sara@corp.io-old", "\u00e9mile@corp.io", r"\u003csara@corp.io\u003e"]
UNCLEAR += [f"Open {before}{address}.{ending} now" for before in ("", "exports/", "exports\\") for address in ("nina@acme.io", "omar@mail.acme.com", "Ren\u00e9@corp.io")
            for ending in ("csv", "pdf", "xlsx", "csv.gz", "asc", "key", "jsonl", "tar.gz.gpg", "zip", "md", "pub", "md.gz", "ZIP", "PNG")]


@pytest.mark.parametrize("known", ["", "Mail nina@acme.io, ina@acme.io and sara@corp.io"])
def test_an_unclear_address_is_sent_exactly_as_before(known):
    """In a message and in a tool call, also when the chat knows the address from elsewhere."""
    for text in UNCLEAR:
        shapes = {"path": text, "edits": [{"new": f"{text}\nThe end"}]}
        w = PrivateWords()
        w.hide(known)
        words = dict(w._value)
        assert w.hide(text) == text and w.hide_arguments(shapes) == shapes
        for ascii_only in (True, False):
            assert json.loads(w.hide_arguments(json.dumps(shapes, ensure_ascii=ascii_only))) == shapes
        assert w._value == words                                    # and nothing stands for half of it


def test_random_texts_and_tool_calls_come_back_letter_for_letter():
    r = random.Random(5)
    names = ["nina@acme.io", "tom@corp.test", "bob@acme.co.uk", "ana@acme.co", "ren\u00e9@corp.io"]
    bits = [*names, *names, "123-45-6789", "4111 1111 1111 1111", "(555) 123-4567", "/home/janedoe", "C:\\Users\\janedoe", ".zip", ".md", ".csv", ".gz",
            "\\", "\\n", "\\t", "\\u0061", "\\u00e9", "\n", "\t", "/", ",", ":", "=", '"', "'", "(", ")", "data", "exports"]
    shown = 0
    for i in range(4000):
        text = " ".join("".join(r.choice(bits) for _ in range(r.randint(1, 3))) for _ in range(3))
        w = PrivateWords()
        got = w.hide(text)
        assert w.show(got) == text
        shown += "@" in got
        for ascii_only in (True, False):
            args = json.dumps({"text": text}, ensure_ascii=ascii_only)
            w = PrivateWords()
            sent = w.hide_arguments(args)
            assert json.loads(sent) == {"text": got} and json.loads(w.show_arguments(sent)) == {"text": text}
    assert 100 < shown < 3900


def test_two_people_never_share_a_word():
    w = PrivateWords()
    sent = w.hide(r"Mail ina@acme.io and nina@acme.io, then open exports\nina@acme.io")
    assert sent.startswith("Mail [email-1] and [email-2], ") and r"\n[email-1]" not in sent


def test_a_real_line_break_in_a_tool_call_is_clear():
    args = json.dumps({"path": r"exports\nina@acme.io.txt"})
    assert PrivateWords().hide_arguments(args) == args
    line = json.dumps({"text": "Hello\nsara@acme.io"})              # a real line break: nothing is unclear
    w = PrivateWords()
    assert json.loads(w.hide_arguments(line)) == {"text": "Hello\n[email-1]"} and w.show("[email-1]") == "sara@acme.io"


@pytest.mark.parametrize("text", [r'{"to": "\u0645\u0631 sara@corp.io"}', r'{"to": "sara@corp.io\nbob"}', r'{"to": "\"sara@corp.io\""}', r"see sara@corp.io\inbox"])
def test_an_address_with_clear_ends_has_its_word_beside_escapes_too(text):
    w = PrivateWords()
    assert "sara" not in w.hide(text) and w.show("[email-1]") == "sara@corp.io"


def test_an_address_at_a_domain_that_is_also_an_ending_is_an_address():
    w = PrivateWords()
    assert w.hide("Mail ana@acme.md, omar@acme.zip") == "Mail [email-1], [email-2]" and w.show("[email-1]") == "ana@acme.md"


@pytest.mark.parametrize("text,want", [
    ("DCF from fy2024.pdf. Do not open passport.pdf, it is private", ["fy2024.pdf"]),
    ("DCF from fy2024.pdf; salary costs grow 5% and payroll 3%", ["fy2024.pdf"]),
    ("Build a DCF for the company from fy2024.pdf", ["fy2024.pdf"]),
    ("Build a DCF from passport.pdf", []),
])
def test_only_reports_are_read_ahead(tmp_path, text, want):
    for n in ("fy2024", "statements", "passport", "salary", "payroll", "company"):
        (tmp_path / f"{n}.pdf").write_bytes(b"%PDF-1.4 x")
    assert [p.name for p in PW.candidates([], tmp_path, text)] == want
    assert set(want) <= {p.name for p in PW.candidates([], tmp_path)}


def test_reading_ahead_never_takes_a_file_the_last_release_would_not(tmp_path):
    """The last release took every PDF named like a report, at the top of the chat's folder and one level down."""
    names = ["fy2024", "statements", "passport", "salary", "2023", "Acme 2024", "company", "metrics", "audit letter", "q3", "\u062a\u0642\u0631\u064a\u0631"]
    for d in ("", "reports", "private", ".hidden", "a/b"):
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
        for n in names:
            (tmp_path / d / f"{n}.pdf").write_bytes(b"%PDF-1.4 x")
    before = {p for p in [*tmp_path.glob("*.pdf"), *tmp_path.glob("*/*.pdf")] if not p.parent.name.startswith(".") and PW.REPORT_NAME.search(p.stem)}
    taken = 0
    for n in names:
        for said in ("DCF from {0}", "DCF from {0}.pdf", "DCF, but do not open {0}.pdf", "DCF from reports/{0}.pdf", 'DCF from "private/{0}.pdf"', "DCF from a/b/{0}.pdf",
                     "DCF from fy2024.pdf and {0}.pdf", "DCF from .hidden/{0}.pdf"):
            got = set(PW.candidates([], tmp_path, said.format(n)))
            assert got <= before, (said, n)
            taken += len(got)
    assert taken > 20


@pytest.mark.parametrize("text", [r'echo -e "\033[32msara@corp.io"', r"\x1b[1;31msara@corp.io", "\x1b[38;2;100;200;100;48;2;100;200;100msara@corp.io",
                                  "\u0645\u062d\u0645\u062f2024@corp.io", "\u0418\u0432\u0430\u043d_petrov@corp.io", "\u0645\u062d\u0645\u062f.ali@corp.io"])
def test_a_name_in_two_scripts_and_a_colour_code_are_sent_as_before(text):
    w = PrivateWords()
    assert w.hide(text) == text and not w._value
    assert not PrivateWords().hide_arguments(json.dumps({"v": text})).count("[email-")


def test_a_name_with_an_accent_beside_an_escaped_letter_is_not_cut_in_two():
    for args in (r'{"v": "m\u00fcller.anna@corp.io\u0647"}', r'{"v": "andr\u00e9.smith@corp.io\u0647"}'):
        w = PrivateWords()
        assert w.hide_arguments(args) == args and not w._value


def test_what_is_written_against_an_address_is_no_part_of_it():
    """The signs of a list of changes and an Arabic "to" and "and" stay, and the word stands for the address alone."""
    w = PrivateWords()
    assert w.hide("-admin@corp.io\n+ops@corp.io\n ...nina@acme.io") == "-[email-1]\n+[email-2]\n ...[email-3]"
    assert w.hide("\u0627\u0628\u0639\u062a \u0644\u0640admin@corp.io \u0648ops@corp.io") == "\u0627\u0628\u0639\u062a \u0644\u0640[email-1] \u0648[email-2]"
    assert w.hide("\u5b9b\u5148\u306fnina@acme.io\u3001") == "\u5b9b\u5148\u306f[email-3]\u3001"
    assert w.show("[email-1] [email-2] [email-3]") == "admin@corp.io ops@corp.io nina@acme.io"


def test_a_value_beside_an_escaped_letter_of_a_tool_call_comes_back():
    args = r'{"note": "SSN 123-45-6789 \u3067\u3059 mail sara@corp.io\u3067\u3059 \u0661\u0662"}'
    w = PrivateWords()
    sent = w.hide_arguments(args)
    assert "6789" not in sent and "\u3059 mail [email-1]" not in sent and json.loads(w.show_arguments(sent)) == json.loads(args)


def test_a_very_long_name_is_read_at_once():
    t = time.perf_counter()
    for text in ("u@h." + "a" * 60000 + ".com", "u@" + "a." * 30000 + "md", "\u0644" * 60000 + "u@h.com", "+" * 60000 + "u@h.com"):
        PrivateWords().hide(text)
    assert time.perf_counter() - t < 5
