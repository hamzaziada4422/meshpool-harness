"""Callers that show or compare a workbook's recalculated values, when the one LibreOffice cannot give them: no
LibreOffice (Unavailable: said with how to install it) or LibreOffice could not recalculate the workbook
(ConvertFailed: said as a failed recalculation). Each says the values were not checked; none runs LibreOffice another
way, and none reads "found nothing" as a pass."""
import sys
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import office_runtime as OR  # noqa: E402


@pytest.fixture(params=["unavailable", "failed"])
def no_values(request, monkeypatch, tmp_path):
    """recalc_values raises as the runtime does; the not_checked records are kept."""
    from engines.sheets import qa as Q
    from meshpool_harness import checks
    monkeypatch.setattr(OR, "find_soffice", lambda: None)
    monkeypatch.setattr(OR, "is_packaged", lambda: False)
    monkeypatch.setattr(OR, "_system_copy", lambda: None)
    exc = OR.Unavailable() if request.param == "unavailable" else OR.ConvertFailed("LibreOffice could not convert "
                                                                                   "model.xlsx: it crashed twice")

    def boom(path):
        raise exc
    monkeypatch.setattr(Q, "recalc_values", boom)
    seen = []
    monkeypatch.setattr(checks, "not_checked", lambda kind, what, why="", subject="": seen.append((kind, why)))
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["A2"] = 4, "=A1*2"
    p = tmp_path / "model.xlsx"
    wb.save(p)
    return request.param, str(p), seen


def _says(kind: str, why: str) -> bool:
    if kind == "unavailable":
        return "not installed" in why and "libreoffice.org" in why          # the install hint
    return "could not recalculate" in why and "crashed twice" in why


def test_values_or_why_names_the_reason(no_values):
    from engines.sheets.qa import values_or_why
    kind, p, _ = no_values
    wv, why = values_or_why(p)
    assert wv is None and _says(kind, why)


def test_the_review_digest_says_its_values_are_not_recalculated(no_values):
    from engines.sheets.review_digest import _values_book
    kind, p, _ = no_values
    wv, note = _values_book(p)
    assert wv is not None and "not recalculated" in note and _says(kind, note)


def test_finance_pages_use_the_saved_values_and_record_it(no_values):
    from engines.forge.finance_pages import Book
    kind, p, seen = no_values
    b = Book(p)
    assert b.v.active["A1"].value == 4
    assert [k for k, _ in seen] == ["model_values"] and _says(kind, seen[0][1])


def test_the_lbo_headline_says_the_returns_were_not_calculated(no_values):
    from engines.sheets.recipe_deal import headline
    kind, p, _ = no_values
    h = headline(p)
    assert h.startswith("The returns were not calculated here") and "Excel" in h


def test_the_slide_figure_checks_are_not_run_as_a_pass(no_values):
    from engines.forge import engine as FE
    kind, p, seen = no_values
    why = FE.model_values_missing(p)
    assert _says(kind, why) and [k for k, _ in seen] == ["model_figures"]


def test_with_values_nothing_is_recorded(monkeypatch, tmp_path):
    from engines.forge import engine as FE
    from engines.sheets import qa as Q
    from meshpool_harness import checks
    monkeypatch.setattr(Q, "recalc_values", lambda p: openpyxl.Workbook())
    monkeypatch.setattr(checks, "not_checked", lambda *a, **k: pytest.fail("recorded as not checked"))
    assert FE.model_values_missing(str(tmp_path / "m.xlsx")) == ""
