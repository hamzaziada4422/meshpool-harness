"""Faults the standing hunt found, round 7: a slash in a file's name is no folder."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from meshpool_harness.agent import office_mcp_server as S


@pytest.fixture(params=["Write our budget for 2025/26", "Write our budget as Budget 2025/26.docx"])
def folder(tmp_path, monkeypatch, request):
    return place(tmp_path, monkeypatch, request.param)


def place(tmp_path, monkeypatch, asked):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    w = tmp_path / "work"
    w.mkdir()
    monkeypatch.setattr(S, "_project", lambda: w)
    monkeypatch.setattr(S, "_CALL", SimpleNamespace(asked=asked, chat="slash", session=None))
    S._WROTE.clear()
    S._RENAMED.clear()
    return w


def made(w):
    return sorted(p.relative_to(w).as_posix() for p in w.rglob("*") if not p.name.startswith("."))


def test_a_year_with_a_slash_is_one_file_and_a_second_save_replaces_it(folder):
    for text in ("# Budget\n\nFirst.", "# Budget\n\nSecond."):
        S.make_document(text, "Budget 2025/26.docx")
    assert made(folder) == ["Budget 2025-26.docx"]
    import docx
    assert "Second." in [p.text for p in docx.Document(folder / "Budget 2025-26.docx").paragraphs]


@pytest.mark.parametrize("given,name", [
    ("reports/Plan 2025/26.docx", "reports/Plan 2025-26.docx"), ("2025/26.docx", "2025-26.docx"), ("2025/26 Budget.docx", "2025-26 Budget.docx"),
    ("reports/summary.docx", "reports/summary.docx"), ("2026/01/report.docx", "2026/01/report.docx"), ("Q3/Q4.docx", "Q3/Q4.docx"),
    ("2026/27.docx", "2026/27.docx"), ("2025/27 March.docx", "2025/27 March.docx"), ("2025/2026.docx", "2025/2026.docx"),
    ("2025/26/Plan.docx", "2025/26/Plan.docx"), ("Plan 7.docx", "Plan 7.docx"), ("", "")])
def test_only_the_slash_of_a_year_the_person_wrote_belongs_to_the_name(folder, given, name):
    assert S._whole_name(given) == name


@pytest.mark.parametrize("asked,names", [
    ("Save the January report in a new folder 2026", ["2026/01 January.docx"]), ("Put them in Q1 2026/2 Sales.docx", ["Q1 2026/2 Sales.docx"]),
    ("Save the minutes as 2026/03/15 Minutes.docx", ["2026/03/15 Minutes.docx"]), ("Minutes of 27 May, in a folder 2026", ["2026/27 May.docx"]),
    ("Two reports, one folder per year", ["2024/2024 Report.docx", "2025/2025 Report.docx"])])
def test_a_folder_that_was_asked_for_is_made(tmp_path, monkeypatch, asked, names):
    w = place(tmp_path, monkeypatch, asked)
    for n in names:
        S.make_document("# Report\n\nText.", n)
    assert sorted({n.rpartition("/")[0] for n in made(w) if n.endswith(".docx")}) == sorted({n.rpartition("/")[0] for n in names})


def test_a_folder_that_is_there_and_a_full_path_stay(folder):
    (folder / "Budget 2025").mkdir()
    assert S._whole_name("Budget 2025/26.docx") == "Budget 2025/26.docx"
    S.make_document("# Budget\n\nText.", "Budget 2025/26.docx")
    assert [n.rpartition("/")[0] for n in made(folder) if n.endswith(".docx")] == ["Budget 2025"]
    full = str(folder / "Rent 2025/26.docx")
    assert S._whole_name(full) == full and S._whole_name("~/Rent 2025/26.docx") == "~/Rent 2025/26.docx"
