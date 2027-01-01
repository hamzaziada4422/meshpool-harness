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


@pytest.mark.parametrize("first", [
    lambda f: S.edit_office_file(str(f), cell("B3", 900)),
    lambda f: S.write_cells(str(f), "Costs", [{"ref": "B3", "value": 900}])], ids=["edit", "write_cells"])
def test_two_edits_of_a_file_outside_the_project_are_in_one_copy(desk, first):
    """The second one by the name of the original is asked which of the two it means, before anything is written."""
    before, copy = desk.read_bytes(), desk.with_name("Budget 2027 (edited).xlsx")
    said, bad = S.edit_office_file(str(desk), cell("B5", 2000))
    assert not bad and "outside the project folder" in said and "give the path of the copy" in said and "Undo" not in said
    said, bad = first(desk)
    assert bad and said.startswith("Did not change Budget 2027.xlsx") and str(copy) in said and "`output`" in said
    assert copies(desk.parent) == {copy.name: (6100, 2000)}
    said, bad = first(copy)
    assert not bad and "Undo in meshpool takes" not in said and "does not take this change back" in said
    assert copies(desk.parent) == {copy.name: (900, 2000)} and desk.read_bytes() == before


@pytest.mark.parametrize("reread", [False, True])
def test_a_letter_for_the_next_customer_leaves_the_first_one_alone(desk, reread):
    """A template outside the project, filled for one customer after the other in one chat."""
    f = desk.with_name("Offer.docx")
    d = docx.Document()
    d.add_paragraph("Dear NAME, the fee is 200.")
    d.save(f)
    S.read_document(str(f))

    def fill(who, **to):
        S._CALL.asked = f"Fill the offer for {who}"
        return S.edit_office_file(str(f), [{"op": "replace_text", "find": "NAME", "replace": who}], **to)
    assert not fill("Kern")[1]
    if reread:
        S.read_document(str(f))
    said, bad = fill("Hall")
    assert bad and "`output`" in said
    assert not fill("Hall", output=str(f.with_name("Offer Hall.docx")))[1] and not fill("Ott", in_place=False)[1]
    assert {p.name: docx.Document(p).paragraphs[0].text.split(",")[0] for p in desk.parent.glob("Offer*")} == {
        "Offer.docx": "Dear NAME", "Offer (edited).docx": "Dear Kern", "Offer Hall.docx": "Dear Hall", "Offer (edited) (2).docx": "Dear Ott"}


def test_letters_and_decks_outside_go_on_in_their_copy_too(desk):
    d = docx.Document()
    d.add_paragraph("Dear Ms Kern, the fee is 200.")
    d.save(desk.with_name("Offer.docx"))
    for name, a, b in (("Offer.docx", "Kern", "Korn"), ("Offer (edited).docx", "200", "250")):
        assert not S.edit_office_file(str(desk.with_name(name)), [{"op": "replace_text", "find": a, "replace": b}])[1]
    assert [p.name for p in desk.parent.glob("Offer*")].count("Offer (edited).docx") == 1 == len(list(desk.parent.glob("Offer (*")))
    assert docx.Document(str(desk.with_name("Offer (edited).docx"))).paragraphs[0].text == "Dear Ms Korn, the fee is 250."
    p = Presentation()
    p.slides.add_slide(p.slide_layouts[5]).shapes.title.text = "Plan"
    p.save(desk.with_name("Plan.pptx"))
    deck = str(desk.with_name("Plan.pptx"))
    assert not S.add_table(deck, 1, [["Item", "Jan"], ["Food", "4,200"]])[1]
    deck = str(desk.with_name("Plan (edited).pptx"))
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
    two = desk.with_name("Budget 2027 (edited) (2).xlsx")
    for f, name in ((desk, "March"), (two, "April")):
        assert not S.edit_office_file(str(f), [{"op": "add_sheet", "name": name}])[1]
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
