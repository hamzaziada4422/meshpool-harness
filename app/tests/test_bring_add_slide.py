"""'Add a slide about pricing' with a deck in PDF: the tools for it are offered however it is said, and add_slides makes the
slide in the deck's own look from content given in one call: new=[{after, title, body, chart or table, source}]."""
from __future__ import annotations

import json
import re

import pytest

from tests import bring_files as BF
from meshpool_harness import office_intent as OI
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.agent import toolset as TS

LABEL = "\n\nAttached files (in meshpool's attachments for this chat): /home/ann/runs/_uploads/chat-1/"
ASKS = ["add a slide about pricing", "can you add one more slide on pricing", "I need another slide for pricing", "put in a pricing slide",
        "new slide: pricing", "add a slide on pricing to this deck", "أضف شريحة عن التسعير", "محتاج سلايد زيادة عن الأسعار",
        "ad a slied abuot pricng", "ajoute une diapositive sur les prix", "ضيف slide عن pricing"]
OTHER = ["what does the slide on pricing say?", "how many slides are in it?", "summarise this", "make slide 3 lighter", "delete the pricing slide",
         "translate the slides into Arabic", "ما الذي تقوله شريحة التسعير؟"]


@pytest.mark.parametrize("file", ["Results deck.pdf", "Results deck.pptx"])
@pytest.mark.parametrize("ask", ASKS)
def test_the_tools_for_a_new_slide_are_offered(ask, file):
    assert "deck add" in TS.kinds(ask + LABEL + file), TS.kinds(ask + LABEL + file)


@pytest.mark.parametrize("file", ["Results deck.pdf", "Results deck.pptx"])
@pytest.mark.parametrize("ask", OTHER)
def test_another_request_about_the_deck_is_not_a_new_slide(ask, file):
    jobs = TS.kinds(ask + LABEL + file)
    assert not OI.adds_slides(ask + LABEL + file) and ("deck add" not in jobs or "deck edit" in jobs)


@pytest.mark.parametrize("ask", ["add a row for Tanta", "add a page about pricing", "أضف صفا جديدا"])
@pytest.mark.parametrize("file", ["ledger.xlsx", "Supply agreement.docx"])
def test_a_workbook_or_a_contract_gets_no_slide_tools(ask, file):
    assert "deck add" not in TS.kinds(ask + LABEL + file)


# ---------------------------------------------------------------- the tool
@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O, "_engine", lambda *a, **k: pytest.fail("the slides engine was asked"))
    BF.deck(tmp_path / "deck.pdf")
    return tmp_path


NEW = {"after": 6, "title": "Two plans cover most customers", "body": ["Basic is for one branch", "Pro adds stock and reports"],
       "chart": {"kind": "column", "categories": ["Basic", "Pro"], "series": {"EGP a month": [900, 2400]}}, "source": "Price list, December 2026"}


def test_without_content_the_tool_answers_with_the_pages_and_what_to_send(proj):
    said, failed = O.add_slides("deck.pdf", "a slide about pricing")
    assert not failed and "not a PowerPoint deck" not in said, said
    assert BF.SLIDES[1][0] in said and all(f'"{k}"' in said or f"{k}" in said for k in ("new", "after", "title", "chart"))


def _slides(p):
    from pptx import Presentation
    return list(Presentation(str(p)).slides)


@pytest.mark.skipif(not O._soffice(), reason="needs LibreOffice")
@pytest.mark.parametrize("after,part", [(6, "chart"), (2, "table")])
def test_a_slide_is_added_to_a_pdf_deck(proj, after, part):
    new = {**{k: v for k, v in NEW.items() if k != "chart"}, "after": after,
           **({"chart": NEW["chart"]} if part == "chart" else {"table": [["Plan", "EGP a month"], ["Basic", "900"], ["Pro", "2,400"]]})}
    said, failed = O.add_slides("deck.pdf", "a slide about pricing", new=[new])
    assert not failed, said
    decks, pdfs = list(proj.glob("*.pptx")), [p for p in proj.glob("*.pdf") if p.name != "deck.pdf"]
    assert len(decks) == 1 and len(pdfs) == 1, sorted(p.name for p in proj.iterdir())
    slides = _slides(decks[0])
    made, old = slides[after], [s for i, s in enumerate(slides) if i != after]
    words = " ".join(s.text_frame.text for s in made.shapes if s.has_text_frame)
    assert len(slides) == 7 and NEW["title"] in words and "Nile Foods" in words                   # the deck's own footer stays
    assert any(s.has_chart if part == "chart" else s.has_table for s in made.shapes)
    for s, (title, _) in zip(old, BF.SLIDES):
        assert title in " ".join(x.text_frame.text for x in s.shapes if x.has_text_frame)
    assert "EGP 412m" not in words and not re.search(r"\b20(?:20|21|22)\b", words), words          # nothing left of the slide it was copied from


def test_the_tool_list_says_a_pdf_deck_may_be_given():
    t = O.tools()["add_slides"]
    assert "PDF" in t.description and "new" in json.dumps(t.schema)
