"""Faults the standing hunt found, round 7: each test does what the person did."""
from __future__ import annotations

import docx
import openpyxl
import pytest
from pptx import Presentation
from test_hunt_b6 import budget, cell, chat, colleague, copies, rows, shared  # noqa: F401

from meshpool_harness.agent import office_mcp_server as S

# ---------- a file outside the project folder: one copy, and it goes on there ----------


@pytest.fixture()
def desk(shared, monkeypatch):  # noqa: F811
    """A folder beside the project, which this chat may read, with the budget in it."""
    monkeypatch.setattr(S, "_readable", lambda p: True)
    d = shared.parent / "Desk"
    d.mkdir()
    return budget(d)


@pytest.mark.parametrize("second", [
    lambda f: S.edit_office_file(str(f), cell("B3", 900)),
    lambda f: S.edit_office_file(str(f.with_name("Budget 2027 (edited).xlsx")), cell("B3", 900)),
    lambda f: S.write_cells(str(f), "Costs", [{"ref": "B3", "value": 900}]),
    lambda f: S.write_cells(str(f.with_name("Budget 2027 (edited).xlsx")), "Costs", [{"ref": "B3", "value": 900}])],
    ids=["same path", "the copy", "write_cells", "write_cells, the copy"])
def test_two_edits_of_a_file_outside_the_project_are_in_one_copy(desk, second):
    before = desk.read_bytes()
    said, bad = S.edit_office_file(str(desk), cell("B5", 2000))
    assert not bad and "outside the project folder" in said and "Undo" not in said
    said, bad = second(desk)
    assert not bad and "Undo in meshpool takes" not in said and "does not take this change back" in said
    assert copies(desk.parent) == {"Budget 2027 (edited).xlsx": (900, 2000)} and desk.read_bytes() == before


def test_letters_and_decks_outside_go_on_in_their_copy_too(desk):
    d = docx.Document()
    d.add_paragraph("Dear Ms Kern, the fee is 200.")
    d.save(desk.with_name("Offer.docx"))
    for a, b in (("Kern", "Korn"), ("200", "250")):
        assert not S.edit_office_file(str(desk.with_name("Offer.docx")), [{"op": "replace_text", "find": a, "replace": b}])[1]
    assert [p.name for p in desk.parent.glob("Offer*")].count("Offer (edited).docx") == 1 == len(list(desk.parent.glob("Offer (*")))
    assert docx.Document(str(desk.with_name("Offer (edited).docx"))).paragraphs[0].text == "Dear Ms Korn, the fee is 250."
    p = Presentation()
    p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = "Plan"
    p.save(desk.with_name("Plan.pptx"))
    deck = str(desk.with_name("Plan.pptx"))
    assert not S.add_table(deck, 1, [["Item", "Jan"], ["Food", "4,200"]])[1]
    assert not S.edit_office_file(deck, [{"op": "replace_text", "find": "Plan", "replace": "Budget"}])[1]
    assert [x.name for x in desk.parent.glob("Plan (*")] == ["Plan (edited).pptx"]
    shapes = Presentation(str(desk.with_name("Plan (edited).pptx"))).slides[0].shapes
    assert shapes.title.text == "Budget" and any(x.has_table for x in shapes)


def test_what_somebody_else_made_or_changed_outside_is_left_alone(desk):
    S.edit_office_file(str(desk), cell("B5", 2000))
    one = desk.with_name("Budget 2027 (edited).xlsx")
    colleague(one, lambda wb: wb["Costs"].__setitem__("B3", 7))
    kept = one.read_bytes()
    S.edit_office_file(str(desk), cell("B3", 900))                                 # the person's figure stays in his copy
    assert one.read_bytes() == kept and copies(desk.parent)["Budget 2027 (edited) (2).xlsx"] == (900, 1900)
    S.read_document(str(one))
    S.edit_office_file(str(one), cell("B3", 8))
    assert one.read_bytes() == kept and copies(desk.parent)["Budget 2027 (edited) (edited).xlsx"] == (8, 2000)
    two = desk.with_name("Budget 2027 (edited) (2).xlsx")
    chat("paul")                                                                   # another chat's copy
    kept = two.read_bytes()
    S.edit_office_file(str(two), cell("B3", 1))
    assert two.read_bytes() == kept
    two.unlink()
    own = budget(desk.parent, "Rent (edited).xlsx")                                # a name the person gave herself
    kept = own.read_bytes()
    S.edit_office_file(str(own), cell("B3", 1))
    assert own.read_bytes() == kept and rows(own.with_name("Rent (edited) (edited).xlsx"))["Staff"][0] == 1


def test_an_original_saved_since_starts_a_new_copy_also_when_no_step_goes_by_a_cell(desk):
    S.read_document(str(desk))
    S.edit_office_file(str(desk), cell("B5", 2000))
    colleague(desk)                                                                # a row more, and this chat hasn't read it
    for name in ("March", "April"):
        assert not S.edit_office_file(str(desk), [{"op": "add_sheet", "name": name}])[1]
    two = desk.with_name("Budget 2027 (edited) (2).xlsx")
    assert openpyxl.load_workbook(two).sheetnames == ["Costs", "Guests", "March", "April"] and len(copies(desk.parent)) == 2
    said, bad = S.edit_office_file(str(two), cell("B5", 1))                        # its rows are not known yet
    assert bad and "Read it again" in said
    S.read_document(str(two))
    assert not S.edit_office_file(str(two), cell("B6", 2000))[1] and copies(desk.parent)[two.name] == (6100, 2000)


def test_a_name_given_by_the_call_is_a_file_of_its_own_and_then_goes_on(desk):
    out = desk.with_name("Budget B.xlsx")
    S.edit_office_file(str(desk), cell("B5", 2000))
    assert not S.edit_office_file(str(desk), cell("B5", 2100), output=str(out))[1]
    assert not S.edit_office_file(str(out), cell("B3", 900))[1]
    assert rows(out)["Rent"][0] == 2100 and rows(out)["Van"][0] is not None
    assert sorted(p.name for p in desk.parent.iterdir()) == ["Budget 2027 (edited).xlsx", "Budget 2027.xlsx", "Budget B.xlsx"]
    assert not S.edit_office_file(str(desk), cell("B3", 800), in_place=False)[1]   # a separate copy, asked for
    assert copies(desk.parent)["Budget 2027 (edited) (2).xlsx"] == (800, 1900)
