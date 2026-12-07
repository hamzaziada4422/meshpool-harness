"""Callers that show or compare a workbook's recalculated values, when the one LibreOffice cannot give them: no
LibreOffice (Unavailable: said with how to install it) or LibreOffice could not recalculate the workbook
(a failed run: said as a failed recalculation). Each says the values were not checked; none runs LibreOffice another
way, and none reads "found nothing" as a pass."""
import sys
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import office_runtime as OR  # noqa: E402
from meshpool_harness.lo_run import RunFailed  # noqa: E402


def _failed_run():
    """A LibreOffice run that ended with an error, as lo_run raises it."""
    import subprocess
    return RunFailed(subprocess.CompletedProcess(["soffice"], 1, "", "it crashed twice"), "soffice")


@pytest.fixture(params=["unavailable", "failed"])
def no_values(request, monkeypatch, tmp_path):
    """recalc_values raises as the runtime does; the not_checked records are kept."""
    from engines.sheets import qa as Q
    from meshpool_harness import checks
    monkeypatch.setattr(OR, "find_soffice", lambda: None)
    monkeypatch.setattr(OR, "is_packaged", lambda: False)
    monkeypatch.setattr(OR, "_system_copy", lambda: None)
    monkeypatch.setattr(OR, "missing_reason", lambda: "install it from https://www.libreoffice.org/download/")
    exc = OR.Unavailable() if request.param == "unavailable" else _failed_run()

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
    return "could not recalculate" in why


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


def test_a_timeout_is_said_too(monkeypatch, tmp_path):
    import subprocess
    from engines.sheets import qa as Q

    def slow(path):
        raise subprocess.TimeoutExpired(["soffice"], 180)
    monkeypatch.setattr(Q, "recalc_values", slow)
    wv, why = Q.values_or_why(str(tmp_path / "m.xlsx"))
    assert wv is None and "did not finish in time" in why


def test_no_recalc_scratch_folder_is_left(monkeypatch, tmp_path):
    """qa.recalc used to put a copy made without out_dir in a recalc_* folder removed only at exit (the app runs for
    days); validate_xlsx removed its own only on the normal path. Every scratch copy now lives in a with-block."""
    import inspect
    import tempfile
    from engines.forge import validate_xlsx as V
    from engines.sheets import qa as Q
    assert inspect.signature(Q.recalc).parameters["out_dir"].default is inspect.Parameter.empty   # the caller's
    scratch = tmp_path / "tmp"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["A2"] = 4, "=A1*2"
    p = tmp_path / "model.xlsx"
    wb.save(p)

    def fake(src, out_dir, *a, **k):                   # what LibreOffice writes: a copy in out_dir
        made = Path(out_dir) / "model.xlsx"
        made.write_bytes(Path(src).read_bytes())
        return str(made)
    monkeypatch.setattr(Q, "recalc", fake)
    monkeypatch.setattr(V, "recalc", fake)
    assert Q.recalc_values(str(p)).sheetnames
    V.validate(str(p), do_recalc=True)
    assert list(scratch.iterdir()) == []

    def boom(*a, **k):
        raise _failed_run()
    monkeypatch.setattr(V, "recalc", boom)
    assert any(f["rule"] == "X5" and f["status"] == "not_run" for f in V.validate(str(p), do_recalc=True)["failures"])
    assert list(scratch.iterdir()) == []
