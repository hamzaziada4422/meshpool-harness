"""Found in use, 1 January 2027, eighth round: the figures of a paper that was renamed and then changed. Stand-ins, no network."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_look_review import proj  # noqa: E402,F401


RENAMES = {"renamed, then changed": ["mv '{old}' '{new}'", "cp '{made}' '{new}'"], "copied, changed, the old one removed": ["cp '{old}' '{new}'", "cp '{made}' '{new}'", "rm '{old}'"],
           "into a folder of its own": ["mkdir Lease && mv '{old}' Lease/", "cp '{made}' '{new}' && rm Lease/*"]}


@pytest.mark.parametrize("lines, accused", [(["Signed by both"], False), (["Service charge £967.85"], True)], ids=["its own figures", "a figure added"])
@pytest.mark.parametrize("how", RENAMES)
def test_the_figures_of_a_paper_renamed_and_then_changed_are_the_persons(proj, tmp_path, monkeypatch, how, lines, accused):  # noqa: F811
    from test_found_break6 import PAPER, memo, under_the_answer
    memo(tmp_path / "_new.docx", [*PAPER, *lines])
    line = under_the_answer(proj, tmp_path, monkeypatch, [c.format(old="Signed lease.docx", new="Lease 2026.docx", made=tmp_path / "_new.docx") for c in RENAMES[how]])
    assert ("967.85" in line and "4,816.75" not in line) if accused else line == ""


def test_a_file_that_was_deleted_starts_no_check(tmp_path, monkeypatch):
    """It is a source beside others. Alone it is none: a memo written after the old notes were deleted was never held against them."""
    from test_found_break6 import memo

    from meshpool_harness.agent import honesty as H
    monkeypatch.setattr(H, "_chat", lambda *a, **k: pytest.fail("asked"))
    memo(tmp_path / "Memo.docx", ["Rent £1,250.00 a month"])
    r = H.verify_turn(tmp_path, ["Memo.docx"], [], "Done.", before=lambda p: b"Budget 9,999.00" if p.name == "old.txt" else None, gone=[tmp_path / "old.txt"])
    assert r["line"] == "" and r["result"]["status"] in ("ok", "no_sources"), r
