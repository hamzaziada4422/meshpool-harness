"""Faults the standing hunt found, round 7: a slash in a file's name is no folder."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from meshpool_harness.agent import office_mcp_server as S


@pytest.fixture(params=["", "Write our budget", "Write our budget as Budget 2025/26.docx"])
def folder(tmp_path, monkeypatch, request):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    w = tmp_path / "work"
    w.mkdir()
    monkeypatch.setattr(S, "_project", lambda: w)
    monkeypatch.setattr(S, "_CALL", SimpleNamespace(asked=request.param, chat="slash", session=None))
    S._WROTE.clear()
    S._RENAMED.clear()
    return w


def made(w):
    return sorted(p.relative_to(w).as_posix() for p in w.rglob("*") if not p.name.startswith("."))


def test_a_year_with_a_slash_is_one_file_and_a_second_save_replaces_it(folder):
    for text in ("# Budget\n\nFirst.", "# Budget\n\nSecond."):
        S.make_document(text, "Budget 2025/26.docx")
    if S._CALL.asked:
        assert made(folder) == ["Budget 2025-26.docx"]
        import docx
        assert "Second." in [p.text for p in docx.Document(folder / "Budget 2025-26.docx").paragraphs]
    else:                                                                    # no ask known: nothing is replaced, as before
        assert made(folder) == ["Budget 2025-26 (2).docx", "Budget 2025-26.docx"]


@pytest.mark.parametrize("given,name", [
    ("Invoice 01/02/2026.docx", "Invoice 01-02-2026.docx"), ("reports/Plan 2025/26.docx", "reports/Plan 2025-26.docx"),
    ("reports/summary.docx", "reports/summary.docx"), ("2026/01/report.docx", "2026/01/report.docx"), ("Q3/Q4.docx", "Q3/Q4.docx"),
    ("2025/26.docx", "2025-26.docx"), ("Plan 7.docx", "Plan 7.docx"), ("", "")])
def test_only_a_slash_between_digits_belongs_to_the_name(folder, given, name):
    assert S._whole_name(given) == name


def test_a_folder_that_is_there_and_a_full_path_stay(folder):
    (folder / "Budget 2025").mkdir()
    (folder / "2026").mkdir()
    assert S._whole_name("Budget 2025/26.docx") == "Budget 2025/26.docx" and S._whole_name("2026/01/02.docx") == "2026/01-02.docx"
    S.make_document("# Budget\n\nText.", "Budget 2025/26.docx")
    assert [n.rpartition("/")[0] for n in made(folder) if n.endswith(".docx")] == ["Budget 2025"]
    full = str(folder / "Rent 2025/26.docx")
    assert S._whole_name(full) == full and S._whole_name("~/Rent 2025/26.docx") == "~/Rent 2025/26.docx"
