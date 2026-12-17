"""0.0.37 (Edita live deck): "about 15 slides ... from my DCF workbook" came back as 4 slides, because "DCF" in "my
DCF workbook" was read as the one exhibit the user listed; and the fit step cut "a mature, defended category" at its
comma, leaving "... and a mature" on the slide."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engines.forge.engine import narrative_topics  # noqa: E402
from engines.forge.fit import shorten  # noqa: E402

FIXED = [{"archetype": "table_focus", "title": "Financial summary"}]


def test_the_source_named_is_not_an_exhibit_asked_for():
    w = "Build a sell-side initiation deck on Edita Food Industries from my DCF workbook, about 15 slides"
    assert narrative_topics(w, FIXED) == []
    assert narrative_topics("Use my DCF model and show the DCF and comps", FIXED) == ["DCF", "trading comps"]
    assert narrative_topics("Include a DCF and the key risks", FIXED) == ["DCF", "risks"]


def test_one_named_exhibit_does_not_shrink_the_deck():
    src = (ROOT / "engines/forge/build.py").read_text()
    assert "len(required_topics) < max(2, _room0 - 1)" in src


def test_a_comma_inside_a_noun_phrase_is_not_a_break():
    t = "Cake is 51% of Edita's revenue and a mature, defended category rather than the growth engine."
    for n in (9, 10, 12):
        assert shorten(t, n) == "Cake is 51% of Edita's revenue"


def test_a_comma_before_a_new_clause_is_still_a_break():
    t = "The plan adds new stores across the north, while the south holds flat because rents rose sharply."
    assert shorten(t, 10) == "The plan adds new stores across the north"


def test_a_hundred_percent_against_nothing_is_no_waffle():
    from engines.forge.parts import concept_form
    c = {"kind": "pie", "categories": ["DCF", "Rest"], "series": [{"name": "Weight", "values": [100, 0]}], "unit": "%"}
    assert concept_form(c) is None
