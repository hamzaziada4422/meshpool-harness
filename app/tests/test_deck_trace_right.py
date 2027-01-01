"""Right decks must raise nothing: a right figure called wrong is worse than a wrong one that is missed (defaults/skills/
slides/deck.py). Run this file after every change to how a figure is matched. The wrong twins are in test_deck_trace_match.py."""
import subprocess
import sys

import pytest
from trace_fixture import BUILD, CASES, FACTS, SLIDES, TWO_VALUES, all_traced, deck_of, saved


@pytest.mark.parametrize("name", CASES)
def test_a_right_deck_has_no_fault(name, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    faults, _ = saved(deck_of(name, tmp_path), tmp_path / "right.pptx")
    assert faults == []


@pytest.mark.parametrize("name", CASES)
def test_every_figure_of_a_right_deck_is_traced(name, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _, said = saved(deck_of(name, tmp_path), tmp_path / "right.pptx")
    if name == "arabic_deck_from_an_english_source":             # no name there can be compared with one of the source
        assert "8 of 8 figures found in the files. Their names are in another language there" in said and "Look at slide" not in said, said
    else:
        assert all_traced(said) >= 3, said


def test_the_owners_right_deck_is_traced_in_full(tmp_path):
    """Only deck.py, the script and its facts in the folder, as a person or another agent has them."""
    (tmp_path / "deck.py").write_bytes((SLIDES / "deck.py").read_bytes())
    (tmp_path / "facts.md").write_text(FACTS, encoding="utf-8")
    (tmp_path / "build.py").write_text(BUILD, encoding="utf-8")
    r = subprocess.run([sys.executable, "build.py"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert not TWO_VALUES.search(r.stdout) and all_traced(r.stdout) >= 20, r.stdout


def test_a_source_without_stored_results_never_accuses(tmp_path, monkeypatch):
    """A workbook a program wrote and nobody opened holds formulas and no values: it cannot say that a figure is wrong."""
    from trace_fixture import HEAD, ROWS, WORDS, Deck, book
    monkeypatch.chdir(tmp_path)
    book("model.xlsx", [HEAD, ["Revenue", "=3+4", "=4+5"], ["EBITDA", 1.2, 1.6], ["Net debt", 3.1, 2.8], ["Capital spending", 0.4, 0.7]])
    d = Deck()
    d.given("model.xlsx")
    p = d.page("The year held up against the plan", source="Model")
    a, b = p.body.cols(1, 1)
    p.table(a, [HEAD, *ROWS], title="Key figures, EUR m")
    p.bullets(b, *WORDS, head="What moved")
    faults, said = saved(d, "right.pptx")
    assert faults == [] and "model.xlsx" in said and not all_traced(said)


def test_without_any_source_nothing_is_wrong_and_nothing_is_claimed(tmp_path):
    from trace_fixture import HEAD, ROWS, WORDS, Deck
    d = Deck()
    p = d.page("The year held up against the plan", source="Model")
    a, b = p.body.cols(1, 1)
    p.table(a, [HEAD, *ROWS], title="Key figures, EUR m")
    p.bullets(b, *WORDS, head="What moved")
    faults, said = saved(d, tmp_path / "bare.pptx")
    assert faults == [] and not all_traced(said)
