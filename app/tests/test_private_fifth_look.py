"""A git address, arguments of any depth, and a large folder that does not hold up the turn."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

from meshpool_harness import prewarm as PW
from meshpool_harness.core.private_words import PrivateWords


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("MH_SCRUB_PERSONAL", raising=False)


def test_a_git_address_behind_a_written_line_break_comes_back():
    text, w = r"remote:\ngit@github.com:org/repo.git\ngit@github.com\n", PrivateWords()
    assert w.show(w.hide(text)) == text and w.hide("git@github.com") == "git@github.com"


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


def test_only_social_security_numbers_leaves_a_folder_name_alone(monkeypatch):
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
