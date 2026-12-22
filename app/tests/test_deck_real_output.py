"""Faults seen by building decks through make_deck and looking at every slide: pages lost, typed page numbers, the engine's
own files named as a source, titles cut to a fragment."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("pptx")

from engines.forge import render as R                                     # noqa: E402


def _deck(tmp_path, *slides):
    out = tmp_path / "d.pptx"
    cover = {"archetype": "cover", "title": "Team day", "date": "December 2026"}
    R.render([cover, *slides], str(out), carry=False)
    return out


SHORT = {"archetype": "grid", "layout": "full", "title": "We shipped",
         "parts": [{"type": "stats", "items": [{"value": "12", "label": "releases"}]}]}
CARDS = {"archetype": "grid", "layout": "halves", "title": "Two things matter next year",
         "parts": [{"type": "text", "heading": "Speed", "bullets": ["Ship weekly"]},
                   {"type": "text", "heading": "Care", "bullets": ["Fix bugs first"]}]}


# ---- pages with few words

def test_a_page_with_few_words_is_not_an_empty_page(tmp_path):
    """"We shipped: 12 releases" and a two-card page were deleted from the finished deck for having under twelve words."""
    from engines.forge import codedeck as C
    empty = {"archetype": "agenda", "title": "Nothing here", "sections": []}
    out = _deck(tmp_path, SHORT, CARDS, empty, SHORT)
    assert C.bare_pages(out) == [4]
