"""What was hidden before stays hidden: cards beside other numbers, long names of keys, an address behind a drive. A large
folder does not hold up the turn."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from meshpool_harness import config as C
from meshpool_harness import prewarm as PW
from meshpool_harness import redact as R
from meshpool_harness.core.private_words import PrivateWords

VISA = ["4111 1111 1111 1111", "4111-1111-1111-1111", "4111 1111-1111 1111", "4111111111111111", "41111111 11111111"]
AMEX = ["3782 822463 10005", "3782-822463-10005"]


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("MH_SCRUB_PERSONAL", raising=False)


@pytest.mark.parametrize("phone", ["+33 6 12 34 56 78", "+49 30 1234 5678", "+46 70 123 45 67", "+44 20 7946 0958", "+49 30 123456 12"])
def test_a_whole_phone_number_is_one_value(phone):
    w = PrivateWords()
    assert w.hide(f"Call {phone} today") == "Call [phone-1] today" and w.show("[phone-1]") == phone


def test_an_address_behind_a_drive_is_hidden_when_its_rest_would_not_be():
    w = PrivateWords()
    sent = w.hide(r"Open C:\reports\ruser@corp.test\invoice.txt")
    assert "corp.test" not in sent and w.show(sent) == r"Open C:\reports\ruser@corp.test\invoice.txt"


@pytest.mark.parametrize("text", [r"Open \\server\share\ruser@corp.test\invoice.txt", r"Open reports\ruser@corp.test\invoice.txt"])
def test_an_address_in_a_shared_folder_is_hidden_too(text):
    w = PrivateWords()
    sent = w.hide(text)
    assert "corp.test" not in sent and w.show(sent) == text


def test_a_git_address_behind_a_written_line_break_comes_back():
    text, w = r"remote:\ngit@github.com:org/repo.git\ngit@github.com\n", PrivateWords()
    assert w.show(w.hide(text, numbers=False)) == text and w.hide("git@github.com") == "git@github.com"
    assert w.hide(text) == R.scrub_personal(text)                  # where the last release took "ngit@..." for an address


def test_deeply_nested_arguments_do_not_stop_the_request():
    text = '{"path": "x.json", "content": ' + "[" * 900 + "0" + "]" * 900 + "}"
    w = PrivateWords()
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(600)
    try:
        assert w.hide_arguments(text) == text and w.show_arguments(text) == text
        w.hide("robin@corp.test")
        assert w.show_arguments(text.replace("0", '"\\u005bemail-1\\u005d"')).count("robin@corp.test") == 1
    finally:
        sys.setrecursionlimit(limit)


def test_only_cards_and_social_security_numbers_leaves_a_folder_name_alone(monkeypatch):
    text = r"Open C:\work\robin@corp.test\info.txt"
    assert PrivateWords("sensitive").hide(text) == text


def test_one_named_file_among_thousands_is_found_quickly(tmp_path, monkeypatch):
    names = [tmp_path / f"report{i}.pdf" for i in range(10_000)]
    monkeypatch.setattr(Path, "glob", lambda self, pat: iter(names) if pat == "*.pdf" else iter(()))
    names[0].write_bytes(b"%PDF")
    real = Path.stat
    monkeypatch.setattr(Path, "stat", lambda self, **k: real(names[0], **k))
    t = time.perf_counter()
    assert PW.candidates([], tmp_path, "Build a DCF from report0.pdf") == [names[0]]
    assert PW.candidates([], tmp_path, "Build a DCF. " + "The notes name no file at all. " * 7_000) == []
    assert time.perf_counter() - t < 8


@pytest.mark.parametrize("name, said", [("Q3 final.v2.pdf", "use q3_final.v2.pdf"), ("results.pdf", "the results file"), ("a&b report.pdf", "open A&B-report.pdf"),
                                        ("\u062a\u0642\u0631\u064a\u0631 2024.pdf", "\u0627\u0641\u062a\u062d \u062a\u0642\u0631\u064a\u0631 2024.pdf")])
def test_a_named_file_is_still_found(tmp_path, name, said):
    (tmp_path / name).write_bytes(b"%PDF")
    assert PW.candidates([], tmp_path, said) == [tmp_path / name]
