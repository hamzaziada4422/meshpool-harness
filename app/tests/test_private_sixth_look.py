"""Where a text cannot tell a written-out line break from a folder, nothing is guessed: a wrong address in a file is worse
than one that is not hidden. And reading ahead never takes a file that is not named like a report."""
import json

import pytest

from meshpool_harness import prewarm as PW
from meshpool_harness import redact as R
from meshpool_harness.core.private_words import PrivateWords

UNCLEAR = [r"Write the address of CORP\tom@acme.io into to.txt", r"Open exports\nina@acme.io.csv", r"Open .\nina@acme.io",
           r"Open \\srv\share\nina@acme.io", r"Open data\robin@acme.io\inbox", r"Open inbox\ben@acme.io.json",
           r'note: "Hello\nsara@acme.io"']


@pytest.mark.parametrize("text", UNCLEAR)
def test_no_address_is_made_up_from_half_a_word(text):
    chat = PrivateWords()
    assert chat.hide(text, numbers=False) == text                  # as it was written, and no word stands for half of it
    assert chat.show("[email-1]") == "[email-1]"
    old = PrivateWords()
    assert old.hide(text) == R.scrub_personal(text)                # a request that always hid addresses hides this one whole
    assert old.show("[email-1]") == "[email-1]"


@pytest.mark.parametrize("numbers", [True, False])
def test_an_address_the_chat_knows_settles_it_but_not_in_a_path(numbers):
    w = PrivateWords()
    assert w.hide("Mail nina@acme.io", numbers) == "Mail [email-1]"
    assert w.hide(r"Open exports\nina@acme.io\a.txt", numbers) == r"Open exports\[email-1]\a.txt"
    w = PrivateWords()
    assert w.hide("Mail ina@acme.io", numbers) == "Mail [email-1]"
    assert w.hide(r"printf 'Hello\nina@acme.io\n' > to.txt", numbers) == r"printf 'Hello\n[email-1]\n' > to.txt"
    for text in (r"Open exports\nina@acme.io\a.txt", r"Open exports\nina@acme.io.csv", r"Open .\nina@acme.io", r"Open \\srv\share\nina@acme.io"):
        assert w.hide(text, numbers) == (R.scrub_personal(text) if numbers else text)       # another person's folder, perhaps


def test_in_json_a_line_break_is_no_folder():
    for numbers in (True, False):
        w = PrivateWords()
        text = r'{"note": "Hello\nsara@acme.io", "path": "C:\\nora@acme.io"}'
        sent = w.hide(text, numbers)
        assert sent.startswith(r'{"note": "Hello\n[email-1]"') and w.show("[email-1]") == "sara@acme.io"
        assert "ora@acme.io" not in w._value.values()


def test_two_people_never_share_a_word():
    for numbers in (True, False):
        w = PrivateWords()
        sent = w.hide(r"Mail ina@acme.io and nina@acme.io, then open exports\nina@acme.io", numbers)
        assert sent.startswith("Mail [email-1] and [email-2], ") and r"\n[email-1]" not in sent


def test_a_tool_call_hides_an_unclear_address_where_it_always_was_hidden():
    args = json.dumps({"path": r"exports\nina@acme.io.txt"})
    assert "acme.io" not in PrivateWords().hide_arguments(args)
    assert PrivateWords().hide_arguments(args, False) == args
    line = json.dumps({"text": "Hello\nsara@acme.io"})              # a real line break: nothing is unclear
    w = PrivateWords()
    assert json.loads(w.hide_arguments(line, False)) == {"text": "Hello\n[email-1]"} and w.show("[email-1]") == "sara@acme.io"


@pytest.mark.parametrize("address,ending", [("nina@acme.io", "csv"), ("sara@acme.io", "pdf"), ("omar@mail.acme.com", "xlsx"), ("nina@acme.io", "csv.gz"),
                                            ("nina@acme.io", "asc"), ("nina@acme.io", "key"), ("nina@acme.io", "jsonl"), ("nina@acme.io", "tar.gz.gpg")])
def test_the_ending_of_a_file_is_no_part_of_the_address(address, ending):
    name = f"{address}.{ending}"
    for numbers in (True, False):
        w = PrivateWords()
        assert w.hide(f"Open exports/{name} now", numbers) == f"Open exports/[email-1].{ending} now"
        assert w.show("[email-1]") == address


@pytest.mark.parametrize("text", [r'{"to": "sara\u0040acme.io"}', r'{"to": "s\u0061ra@acme.io"}', r'{"to": "sara@mail.acme\u002eio"}',
                                  r'{"to": "\u00e9mile@corp.io"}', r'{"to": "Ren\u00e9@corp.io"}', r'{"to": "Ren\u00e9.du@corp.io"}', r'{"to": "\u1ef3sara@corp.io"}'])
def test_an_address_written_with_escapes_is_left_so_that_an_edit_of_the_line_matches(text):
    w = PrivateWords()
    assert w.hide(text, numbers=False) == text and w.show("[email-1]") == "[email-1]"
    assert PrivateWords().hide(text) == R.scrub_personal(text)


FILES = [f"{a}{e}{b}" for a in ("nina@acme.io", "sam@corp.test", "ana@acme.co", "Ren\u00e9@corp.io", "logo@2x") for e in
         ("", ".zip", ".md", ".pub", ".mov", ".md.gz", ".csv.gz", ".ZIP", ".png", ".tar.gz.gpg") for b in ("", "\\a.txt", "/a.txt", ", then go on")]


@pytest.mark.parametrize("before", ["", "exports/", "exports\\", ".\\", "C:\\data\\", "Mail ", "Hello\n", "x="])
def test_a_tool_call_of_a_request_that_always_hid_addresses_shows_none(before):
    """What the last release hid in the arguments of a tool call is hidden in them, and in the same words of a message."""
    for f in FILES:
        for args in (json.dumps({"path": before + f}), json.dumps({"path": before + f}, ensure_ascii=False), {"path": before + f},
                     json.dumps({"edits": [{"new": json.dumps({"to": before + f})}]})):
            text = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
            if "@" in R.scrub_personal(text):
                continue
            w = PrivateWords()
            sent = w.hide_arguments(args)
            assert "@" not in json.dumps(sent), (args, sent)
            assert "@" not in w.hide(before + f), before + f


def test_a_number_comes_back_as_a_number():
    args = json.dumps({"range": "B2", "values": [4111111111111111, "4111 1111 1111 1111", 12]})
    w = PrivateWords()
    sent = w.hide_arguments(args)
    assert "4111" not in sent and json.loads(w.show_arguments(sent)) == json.loads(args)
    mark = json.loads(sent)["values"][0]
    for back, want in ((f'{{"value": "{mark}"}}', {"value": 4111111111111111}), (f'{{"text": "Card {mark}"}}', {"text": "Card 4111111111111111"}),
                       (f'{{"{mark}": 1}}', {"4111111111111111": 1}), (json.dumps({"text": f'say "{mark}"'}), {"text": 'say "4111111111111111"'})):
        assert json.loads(w.show_arguments(back)) == want


@pytest.mark.parametrize("text", [r'{"to": "\u0645\u0631 sara@corp.io"}', r'{"to": "\ud83c\udf89sara@corp.io"}', r'{"to": "\u201csara@corp.io\u201d"}',
                                  r'{"to": "\u0645\u0631sara@corp.io"}', r'{"to": "sara@corp.io\u0645"}'])
def test_an_address_beside_an_escape_that_is_no_letter_is_whole(text):
    for numbers in (True, False):
        w = PrivateWords()
        assert "sara" not in w.hide(text, numbers) and w.show("[email-1]") == "sara@corp.io"


@pytest.mark.parametrize("name", ["nina@acme.io.zip", "nina@acme.io.pub", "ana@acme.co.md", "nina@acme.io.md.gz"])
def test_nothing_is_guessed_where_an_ending_is_also_a_domain(name):
    w = PrivateWords()
    assert w.hide(f"Open {name}", numbers=False) == f"Open {name}" and w.show("[email-1]") == "[email-1]"
    assert w.hide(f"Open {name}") == R.scrub_personal(f"Open {name}")
    w = PrivateWords()
    w.hide("Mail ana@acme.md")                                      # nothing else it could be
    assert w.show("[email-1]") == "ana@acme.md"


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
