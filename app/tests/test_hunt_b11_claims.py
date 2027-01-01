"""A customer's office, round 11: what an answer says of a file, held against what is on disk (core/deliver.claims_missing)."""
import openpyxl
import pytest

from meshpool_harness.core import deliver as DL

ASK = "make me a price list in excel"
IN_MARKS = ("Attached is the new list ({}).", "I made the list, *{}*.", "I made the list ({}), one sheet.", "I made the list \u2014 {}.",
            "I made the list\u2014{}.", "I created two files: the list ({}) and a memo.", "I saved it [{}].", "I saved it (\u201c{}\u201d).")
NAMES = ("Price list 2026.xlsx", "list (1).xlsx", "price list 2026.xlsx", "\u0642\u0627\u0626\u0645\u0629 \u0627\u0644\u0623\u0633\u0639\u0627\u0631 2026.xlsx",
         "Price list, spring 2026.xlsx", "Plan (final) v2.xlsx")


@pytest.mark.parametrize("name", NAMES)
def test_a_file_that_is_there_is_not_called_missing_for_the_brackets_round_its_name(tmp_path, name):
    (tmp_path / "out").mkdir()
    openpyxl.Workbook().save(tmp_path / "out" / name)
    for said in IN_MARKS:
        assert DL.claims_missing(said.format(name), tmp_path, [], ASK) == [], said
        assert DL.claims_missing(said.format("out/" + name), tmp_path, [], ASK) == [], said
        assert DL.claims_missing(said.format(name), tmp_path / "nowhere", [], ASK), said           # and one that is not there is


def test_a_file_in_downloads_is_found_by_its_own_letters(tmp_path, monkeypatch):
    monkeypatch.setattr(DL.Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "Downloads").mkdir()
    openpyxl.Workbook().save(tmp_path / "Downloads" / NAMES[0])
    assert DL.claims_missing(f"I saved the list to Downloads ({NAMES[0]}).", tmp_path / "chat", [], ASK) == []


MEMO = "write a one page memo in word about the year for the board"


@pytest.mark.parametrize("said,name", [
    ("The memo is ready: Board memo maintenance 2026.docx, one page, with the totals per firm.", "Board memo maintenance 2026.docx"),
    ("The memo is ready: Memo.docx, one page.", "Memo.docx"),
    ("I've made the memo: Board memo 2026.docx.", "Board memo 2026.docx"),
    ("The memo is done. It is in Board memo 2026.docx.", "Board memo 2026.docx"),
    ("The memo is ready.\n\n- Board memo 2026.docx, one page", "Board memo 2026.docx"),
    ("Done. File: Memo.pdf", "Memo.pdf"),
])
def test_work_called_done_with_a_file_that_is_nowhere_is_told(tmp_path, said, name):
    assert DL.claims_missing(said, tmp_path, [], MEMO) == [name]
    assert DL.claims_missing(said, tmp_path, [], "what was the year like?") == []                       # no file was asked for
    assert DL.claims_missing(said, tmp_path, [], MEMO, given={DL._loose(name)}) == []                   # it is the person's own
    assert DL.claims_missing(said, tmp_path, [{"name": "Report to the board.docx", "new": True}], MEMO) == []      # this turn made one
    (tmp_path / name).write_bytes(b"x")
    assert DL.claims_missing(said, tmp_path, [], MEMO) == []                                            # it is there


@pytest.mark.parametrize("said", [
    "Shall I call it Memo.docx?", "The outline is ready. The file: Memo.docx, one page. Is that the right length?",
    "I could not make Memo.docx: the disk is full.", "Memo.docx was not made, the folder is read only.",
    "I've updated the outline. The plan is:\n- Memo.docx, one page", "The outline is ready. I will write one file:\n- Memo.docx, one page",
    "I have written the outline below. Once you agree, the file is called Memo.docx.", "I have made no file. Name: Memo.docx",
    "The workbook is ready: Jobs.xlsx, one sheet.",                                                     # another kind than was asked for
])
def test_a_plan_a_question_and_a_plain_no_are_left_alone(tmp_path, said):
    assert DL.claims_missing(said, tmp_path, [], MEMO) == []
