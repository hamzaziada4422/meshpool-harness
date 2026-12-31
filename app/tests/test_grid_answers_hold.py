"""An answer of the document grid says only what its own words show (code review, 31 Dec 2026: "3 months" was taken with the words "6 months" quoted,
the deposit as the rent, and an empty answer for a file with an unread page became "Not found in the documents").

Doors: the office tool document_grid with an agent's answers, grid.judged(...) and grid.grid(...)."""
import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.research import grid as G
from engines.research import library as R

OTHER = "This clause is about the upkeep of the stairs and the roof and says nothing else about the matter at hand. " * 3


def _sent(folder, name, question, answer, quote, page=None, **kw):
    """What the chat reads after an agent sent this one answer."""
    text, bad = D.office("document_grid", folder, model=None, files=[name], questions=[question], answers=[{"file": name, "question": question, "answer": answer, "quote": quote, "page": page}], **kw)
    assert not bad, text
    return text


def _torn(monkeypatch, page: int):
    """This page of a PDF can not be read."""
    from meshpool_harness import docread
    real = docread.extract

    def extract(path, *a, pages=None, **k):
        a_, _, b = str(pages or "1-999").partition("-")
        if int(a_) <= page <= int(b or a_):
            raise OSError("the page is damaged")
        return real(path, *a, pages=pages, **k)
    monkeypatch.setattr(docread, "extract", extract)


# ------------------------------------------------------------------------------------------ nothing there, or not all of it read
def test_an_empty_answer_for_a_file_with_an_unread_page_is_not_not_found(tmp_path, monkeypatch):
    D.pdf(tmp_path / "L.pdf", [OTHER, OTHER.replace("roof", "lift"), OTHER.replace("roof", "yard")])
    _torn(monkeypatch, 2)
    text = _sent(tmp_path, "L.pdf", "Notice period", "", "", save_as="o.xlsx")
    assert G.UNREAD in text and G.NOT_FOUND not in text and "page 2" in text and "not found in the documents" not in text, text
    assert load_workbook(tmp_path / "o.xlsx")["Grid"]["B2"].value == G.UNREAD


def test_an_unread_page_is_named_beside_an_answer_that_was_found(tmp_path, monkeypatch):
    D.pdf(tmp_path / "L.pdf", ["The monthly rent is EGP 12,000. " + OTHER, OTHER])
    _torn(monkeypatch, 2)
    text = _sent(tmp_path, "L.pdf", "Monthly rent", "EGP 12,000", "The monthly rent is EGP 12,000", 1)
    assert "EGP 12,000 (page 1)" in text and "page 2" in text, text


def test_an_empty_answer_for_a_file_read_to_its_end_is_not_found(tmp_path):
    D.pdf(tmp_path / "L.pdf", [OTHER])
    text = _sent(tmp_path, "L.pdf", "Notice period", "", "")
    assert G.NOT_FOUND in text and "not read" not in text, text
