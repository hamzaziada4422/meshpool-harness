"""The guide of the slides skill goes into every chat about a presentation, and the model writes its script from it alone. So
each part it names must be there with the arguments it shows, and each part there is must be named (28 Dec 2026: the model
read deck.py in 16 to 31 pieces, up to 67 seconds, to look up what the guide left out)."""
import inspect
import re
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import PROOFS, Deck, Page  # noqa: E402

GUIDE = (APP / "defaults" / "skills" / "slides" / "SKILL.md").read_text(encoding="utf-8").split("## Write it\n\n", 1)[1]


def _public(cls):
    return {n for n, f in vars(cls).items() if inspect.isfunction(f) and not n.startswith("_")}


@pytest.mark.parametrize("cls, by, own", [(Deck, "d", set()), (Page, "p", {"fault"})])
def test_the_guide_names_every_part_and_no_other(cls, by, own):
    named = set(re.findall(rf"\b{by}\.([a-z]+)\(", GUIDE))
    assert named == _public(cls) - own


def test_the_arguments_in_the_guide_are_there():
    calls = re.findall(r"\b([dp])\.([a-z]+)\((?=(.*))", GUIDE)
    assert len(calls) > 20
    for by, name, rest in calls:
        text = rest.split("   #")[0]
        depth, end = 1, len(text)
        for i, c in enumerate(text):
            depth += (c in "([{") - (c in ")]}")
            if not depth:
                end = i
                break
        have = inspect.signature(getattr(Deck if by == "d" else Page, name)).parameters
        for arg in re.findall(r"(?:^|, )([a-z_]+)=", text[:end]):
            assert arg in have, f"{name}({arg}=)"


def test_the_guide_names_every_proof_and_stays_short():
    said = GUIDE.split("Proof: ", 1)[1].split("\n", 1)[0].replace(" or ", ", ")
    assert [w.strip() for w in said.split(",")] == list(PROOFS)
    assert len(GUIDE.split()) < 650


@pytest.mark.parametrize("cls", [Deck, Page])
def test_help_answers_for_each_part(cls):
    for name in _public(cls) - {"fault", "cover", "section"}:
        assert len(inspect.getdoc(getattr(cls, name)) or "") > 25, name


def test_the_guide_asks_for_the_exhibit_and_for_why():
    """One exhibit over the whole page, with its reason in the title only, was the usual page of the guide. Thirty pairs of decks were compared blind, and that
    rule was named in most of those it lost: the page showed, and did not say why. A weak writer copies the examples, so a chart in them has words beside it."""
    assert "says why and what follows" in GUIDE
    assert not re.search(r"usual page|one page in four|opens five pages|over all of p\.body|take one thing away", GUIDE, re.I)
    for name in ("bars", "line", "bridge", "scatter", "compare"):
        assert set(re.findall(rf"\bp\.{name}\(([^,]+),", GUIDE)) == {"a"}, name
    assert {"b", "low"} & set(re.findall(r"\bp\.(?:bullets|text|panel)\(([^,]+),", GUIDE))
