"""A customer's office, round 11: what an answer says of a file, held against what is on disk (core/deliver.claims_missing)."""
import openpyxl
import pytest

from meshpool_harness.core import deliver as DL

ASK = "make me a price list in excel"
IN_MARKS = ("Attached is the new list ({}).", "I made the list, *{}*.", "I made the list ({}), one sheet.", "I made the list \u2014 {}.",
            "I made the list\u2014{}.", "I created two files: the list ({}) and a memo.", "I saved it [{}].", "I saved it (\u201c{}\u201d).",
            "I saved it as \u00ab{}\u00bb.", "I saved it as \u201e{}\u201c.", "I saved it as \u2039{}\u203a.", "I saved it as <{}>.", "I saved it ({{{}}}).",
            "I saved it \u2022{}", "I saved \U0001f4c4{}", "I saved it \u200b{}", "I saved the list:{}", "I made the list...{}", "I saved list={}")
NAMES = ("Price list 2026.xlsx", "list (1).xlsx", "price list 2026.xlsx", "\u0642\u0627\u0626\u0645\u0629 \u0627\u0644\u0623\u0633\u0639\u0627\u0631 2026.xlsx",
         "Price list, spring 2026.xlsx", "Plan (final) v2.xlsx")


@pytest.mark.parametrize("name", NAMES)
def test_a_file_that_is_there_is_not_called_missing_for_the_brackets_round_its_name(tmp_path, name):
    (tmp_path / "out").mkdir()
    openpyxl.Workbook().save(tmp_path / "out" / name)
    for said in IN_MARKS:
        assert DL.claims_missing(said.format(name), tmp_path, [], ASK) == [], said
        assert DL.claims_missing(said.format("out/" + name), tmp_path, [], ASK) == [], said
        assert name != NAMES[0] or DL.claims_missing(said.format(name), tmp_path / "nowhere", [], ASK), said       # and one that is not there is


def test_a_file_in_downloads_is_found_by_its_own_letters(tmp_path, monkeypatch):
    monkeypatch.setattr(DL.Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "Downloads").mkdir()
    openpyxl.Workbook().save(tmp_path / "Downloads" / NAMES[0])
    assert DL.claims_missing(f"I saved the list to Downloads ({NAMES[0]}).", tmp_path / "chat", [], ASK) == []


@pytest.mark.parametrize("name", ["O\u2019Brien.xlsx", "L\u2019offre 2027.xlsx", "Kids\u2019 plan.xlsx", "\u201824 list.xlsx", "#1 offer.xlsx", "-5 offer.xlsx"])
@pytest.mark.parametrize("said", ["I made {}.", "The list is saved as **{}**.", 'I saved the workbook as "{}".', "Created the workbook ({})."])
def test_a_file_is_found_by_the_marks_its_name_has(tmp_path, name, said):
    (tmp_path / "Other.xlsx").write_bytes(b"x")
    assert DL.claims_missing(said.format(name), tmp_path, [], "a list in excel") or "O\u2019" in name     # lost: told, as before
    (tmp_path / name).write_bytes(b"x")
    assert DL.claims_missing(said.format(name), tmp_path, [], "a list in excel") == []
    straight = name.replace("\u2019", "'")                         # the answer wrote the plain one
    assert straight[0] == "\u2018" or DL.claims_missing(said.format(straight), tmp_path, [], "a list in excel") == []
