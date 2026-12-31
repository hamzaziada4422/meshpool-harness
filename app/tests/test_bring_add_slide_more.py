"""A new slide in a PDF deck: whose deck it goes into, files whose ending says something else, and the names of what is saved."""
from __future__ import annotations

import shutil

import pytest

from meshpool_harness import deck_add as DA
from meshpool_harness import office_runtime
from meshpool_harness.agent import office_mcp_server as O
from tests import bring_files as BF

needs_office = pytest.mark.skipif(not office_runtime.find_soffice(), reason="needs LibreOffice")
A = {"after": 2, "title": "Two plans cover most customers", "body": ["Basic is for one branch", "Pro adds stock and reports"]}
B = {"after": 4, "title": "Hiring slows in the second half", "body": ["12 people join by June", "4 more by December"]}


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "add a slide", raising=False)
    monkeypatch.setattr(O._CALL, "chat", "one", raising=False)
    monkeypatch.setattr(O, "_engine", lambda *a, **k: pytest.fail("the slides engine was asked"))
    O._TOLD_SAME.clear()
    BF.deck(tmp_path / "Board.pdf")
    return tmp_path


def _titles(p):
    return " | ".join(t for t, _ in DA.listing(p))


@needs_office
def test_another_chat_starts_from_the_pdf_and_the_same_chat_goes_on(proj, monkeypatch):
    """The second chat got the first one's slide in its deck, and nobody there had asked for it."""
    assert not O.add_slides("Board.pdf", "x", new=[A])[1]
    first = (proj / "Board.pptx").read_bytes()
    monkeypatch.setattr(O._CALL, "chat", "two", raising=False)
    said, failed = O.add_slides("Board.pdf", "x", new=[B])
    assert not failed and (proj / "Board.pptx").read_bytes() == first, said
    other = next(p for p in proj.glob("Board*.pptx") if p.name != "Board.pptx")
    assert B["title"] in _titles(other) and A["title"] not in _titles(other)
    monkeypatch.setattr(O._CALL, "chat", "one", raising=False)
    said, failed = O.add_slides("Board.pdf", "x", new=[B])
    assert not failed and A["title"] in _titles(proj / "Board.pptx") and B["title"] in _titles(proj / "Board.pptx"), said
    assert len(list(proj.glob("*.pptx"))) == 2


@needs_office
def test_a_deck_the_person_names_is_used_whichever_chat_made_it(proj, monkeypatch):
    O.add_slides("Board.pdf", "x", new=[A])
    monkeypatch.setattr(O._CALL, "chat", "two", raising=False)
    said, failed = O.add_slides("Board.pptx", "x", new=[B])
    assert not failed and A["title"] in _titles(proj / "Board.pptx") and B["title"] in _titles(proj / "Board.pptx"), said


@needs_office
def test_a_slide_after_a_conversion_goes_into_the_converted_deck(proj):
    """The converted deck was not known as made from the PDF: the slides engine built a page in a look of its own for it."""
    assert not O.convert_document("Board.pdf", "pptx")[1]
    assert DA.origin(proj / "Board.pptx")[0] == DA.sha_of(proj / "Board.pdf")
    assert O.convert_document("Board.pdf", "pptx")[1] is False and len(list(proj.glob("*.pptx"))) == 1, "the same conversion replaces its own file"
    for name, new in (("Board.pptx", A), ("Board.pdf", B)):
        said, failed = O.add_slides(name, "x", new=[new])
        assert not failed and new["title"] in _titles(proj / "Board.pptx"), said
    assert A["title"] in _titles(proj / "Board.pptx") and len(list(proj.glob("*.pptx"))) == 1


@needs_office
def test_a_pdf_named_pptx_gets_the_slide_and_stays_as_it_is(proj):
    shutil.move(proj / "Board.pdf", proj / "deck.pptx")
    was = (proj / "deck.pptx").read_bytes()
    said, failed = O.add_slides("deck.pptx", "x")
    assert not failed and "Nothing is added yet" in said and "PackageNotFound" not in said
    said, failed = O.add_slides("deck.pptx", "x", new=[A])
    assert not failed and "Added 1 slide" in said and (proj / "deck.pptx").read_bytes() == was, said
    made = [p for p in proj.glob("*.pptx") if p.name != "deck.pptx"]
    assert len(made) == 1 and A["title"] in _titles(made[0])


@pytest.mark.parametrize("tool", ["add_slides", "revise_slides"])
def test_a_powerpoint_file_named_pdf_is_called_what_it_is(proj, tool):
    BF.look_deck(proj / "x.pptx", "light")
    shutil.move(proj / "x.pptx", proj / "deck.pdf")
    said = str((O.add_slides("deck.pdf", "x", new=[A]) if tool == "add_slides" else O.revise_slides("deck.pdf", "x", [1]))[0])
    assert "deck.pdf is really a PowerPoint file" in said and "deck.pptx" in said and "is a PDF" not in said


def test_only_the_home_folder_is_written_with_a_tilde(proj):
    from pathlib import Path
    for name in ("~$budget 2026.xlsx", "~budget.xlsx", "~nobody/x.xlsx"):
        assert O._resolve(name) == proj / name
    assert O._resolve("~/x.xlsx") == Path.home() / "x.xlsx" and O._resolve("~") == Path.home()
    assert "File not found" in str(O.convert_document("~$budget 2026.xlsx", "pdf"))


@pytest.mark.parametrize("name, copy", [("Lease (1).pdf", "Lease (1) (updated).pdf"), ("Lease v2.pdf", "Lease v2 (updated).pdf"),
                                        ("Lease (updated).pdf", None), ("Lease.pdf", "Lease (updated).pdf")])
def test_the_copy_with_a_page_keeps_the_version_in_its_name(proj, monkeypatch, name, copy):
    monkeypatch.setattr(O._CALL, "asked", "add a page on parking to the lease", raising=False)
    BF.contract(proj / name)
    said, failed = O.make_pdf("# Parking\n\nTwo places are included.", insert_into=name)
    if "call" in str(said) and failed:
        said, failed = O.make_pdf("# Parking\n\nTwo places are included.", insert_into=name)
    assert not failed, said
    new = [p.name for p in proj.glob("Lease*.pdf") if p.name != name]
    assert (new == [copy]) if copy else (len(new) == 1 and "(updated) (updated)" not in new[0]), new
