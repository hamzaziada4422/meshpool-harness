"""How an unreadable sum is reported and checked against the material."""
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "defaults" / "skills" / "slides"))
from deck import Deck  # noqa: E402


def _save(d, path):
    assert d.save(path) == []
    assert path.is_file()
    return [w for _, w in d.notes]


@pytest.mark.parametrize("how", ["(25 + 15", "10 / 0", "25 + * 15", "25 +", "5 // 2", "0 ** -1", "9 ** 9 ** 9", "(0 - 4) ** 0.5"])
def test_bad_sum_is_one_remark_with_an_example(tmp_path, how):
    d = Deck()
    d.figures({"margin": ("40", how)})
    notes = _save(d, tmp_path / "deck.pptx")
    assert len(notes) == 1
    assert '"margin"' in notes[0] and f'"{how}"' in notes[0] and "25 + 15" in notes[0]


def test_only_five_bad_sums_are_named_in_one_remark(tmp_path):
    d = Deck()
    hows = {f"line {i}": f"{i} / 0" for i in range(1, 8)}
    d.figures({key: ("40", how) for key, how in hows.items()})
    notes = _save(d, tmp_path / "deck.pptx")
    assert len(notes) == 1
    for i, (key, how) in enumerate(hows.items(), 1):
        assert (f'"{key}"' in notes[0]) == (i <= 5)
        assert (f'"{how}"' in notes[0]) == (i <= 5)


def test_bad_sums_leave_figures_to_be_checked_against_material(tmp_path):
    d = Deck()
    d.given(text="The rent was 40.")
    d.figures({"rent": ("40", "(25 + 15"), "fees": ("37", "10 / 0"), "stock": "58"})
    notes = _save(d, tmp_path / "deck.pptx")
    missing = [w for w in notes if w.startswith("not found in")]
    assert len(missing) == 1
    assert '"fees" (37)' in missing[0] and '"stock" (58)' in missing[0] and '"rent"' not in missing[0]
    assert len(notes) == 2


@pytest.mark.parametrize("how", [
    "assumed", "from the lease", "2026-12-31", "31/12/2026", "12.2026", "12-31-2026", "31.12.2026",
    "+1 (202) 555-0142", "202-555-0142", "020 7946 0139", "p. 12", "25", "-25", ".75", "(25)", "", " ",
])
def test_a_how_that_isnt_a_sum_is_silent(tmp_path, how):
    d = Deck()
    d.figures({"margin": ("40", how)})
    if how.strip():
        d.given(text="The rent was 59.")
    assert _save(d, tmp_path / "deck.pptx") == []


def test_each_save_replaces_the_previous_bad_sum_remark(tmp_path, capsys):
    d = Deck()
    d.figures({"margin": ("40", "(25 + 15")})
    path = tmp_path / "deck.pptx"
    first = _save(d, path)
    assert len(first) == 1 and capsys.readouterr().out.count(first[0]) == 1
    assert _save(d, path) == first and capsys.readouterr().out.count(first[0]) == 1
    d.figures({"margin": ("40", "25 + 15")})
    assert _save(d, path) == [] and first[0] not in capsys.readouterr().out


def test_compact_arithmetic_still_gives_the_value(tmp_path):
    d = Deck()
    d.figures({"margin": ("45", "=18/3/2"), "rent": ("45", "=(25+17)"), "stock": ("45", "1940-1610")})
    notes = _save(d, tmp_path / "deck.pptx")
    assert notes == ['the figure "margin" says 45, its sum gives 3 (=18/3/2)', 'the figure "rent" says 45, its sum gives 42 (=(25+17))']
