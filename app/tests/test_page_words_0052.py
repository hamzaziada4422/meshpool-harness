"""The words of a slide or a page that go with its picture (ui/page_words.py): the title, then the text as it is read."""
from __future__ import annotations

import json
from pathlib import Path

from meshpool_harness.ui import page_words as W
from meshpool_harness.ui import previews as P
import deckfixture as DF


def test_a_decks_titles_and_text(tmp_path):
    from pptx import Presentation
    p = DF.make_deck(tmp_path / "d.pptx", 3)
    got = W.words(p, tmp_path / "none.pdf", 3, tmp_path / "k" / "words.json")
    assert [g["title"] for g in got] == DF.TITLES[:3]
    lines = got[1]["text"].split("\n")
    assert lines[0] == "Where we are today" and lines.count("Where we are today") == 1
    assert "Revenue: 2022 30, 2023 38, 2024 46, 2025 54, 2026 63" in lines             # what a chart shows
    assert json.loads((tmp_path / "k" / "words.json").read_text(encoding="utf-8")) == got      # read once per version of the file
    prs = Presentation(str(p))                                                         # a hidden slide is not drawn, so it has no words here
    prs.slides[1]._element.set("show", "0")
    prs.save(str(tmp_path / "h.pptx"))
    assert [g["title"] for g in W.words(tmp_path / "h.pptx", tmp_path / "none.pdf", 2, tmp_path / "h.json")] == [DF.TITLES[0], DF.TITLES[2]]


def test_a_pdf_sends_its_pages_words_and_a_card_does_not(tmp_path, monkeypatch):
    from reportlab.pdfgen import canvas
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    c = canvas.Canvas(str(tmp_path / "a.pdf"))
    for t in ("First page", "Second page"):
        c.drawString(60, 700, t)
        c.showPage()
    c.save()
    monkeypatch.setattr(P, "resolve", lambda root, rel: Path(root) / rel)
    assert [w["text"] for w in P.meta(str(tmp_path), "a.pdf")["words"]] == ["First page", "Second page"]
    assert "words" not in P.meta(str(tmp_path), "a.pdf", thumb=True)


def test_an_unreadable_file_has_no_words_and_no_error(tmp_path):
    (tmp_path / "x.pptx").write_bytes(b"no")
    assert W.words(tmp_path / "x.pptx", tmp_path / "x.pdf", 2, tmp_path / "w.json") == []
