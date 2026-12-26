"""Our calculator says a figure only when LibreOffice says the same; anything else it refuses. A wrong figure here would be told as proved."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "testkit"))
import calculator_check as C  # noqa: E402

from meshpool_harness import xl_eval as X  # noqa: E402


def test_a_wildcard_in_sumif_takes_whole_texts():
    names, share = X._Rng(["A", "AA-", "BBB+", "BBB", "BB", None, "Cash"]), X._Rng([0.2, 0.3, 0.1, 0.25, 0.05, 0.0, 0.1])
    names.shape = share.shape = (7, 1)
    calc = X.Calc.__new__(X.Calc)
    f = lambda c: calc._func("SUMIF", [names, c, share])
    assert f("A*") == pytest.approx(0.5) and f("BBB*") == pytest.approx(0.35) and f("BBB") == pytest.approx(0.25) and f("BB?") == pytest.approx(0.25)
    assert 1 - f("A*") - f("BBB*") == pytest.approx(0.15)


def _all_agree(rows):
    bad = [(f, lo, ours, its) for _, f, lo, ours, its in rows if C.differs(f, lo, ours) or C.differs(f, lo, its)]
    assert not bad, bad[:10]


def test_every_form_agrees_with_libreoffice_or_is_refused(tmp_path):
    rows = C.compare(tmp_path)
    _all_agree(rows)
    assert sum(ours is not C.REFUSES for *_, ours, _ in rows) >= 680               # refusing everything is no answer either


def test_forms_nobody_chose_agree_too(tmp_path):
    rows = C.compare(tmp_path, C.at_random(1500, 7))
    _all_agree(rows)
    assert sum(ours is not C.REFUSES for *_, ours, _ in rows) >= 1300


def test_every_function_the_calculator_knows_is_held_against_it():
    assert not {n for n in X._MORE} - set(C.FORMS)
