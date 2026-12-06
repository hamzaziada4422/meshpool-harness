"""Files, projects and previews: formulas shown as values, starters from a chosen folder, files added in the page."""
import pytest

openpyxl = pytest.importorskip("openpyxl")

from meshpool_harness import xl_eval, xl_values  # noqa: E402
from meshpool_harness.ui import previews as PV  # noqa: E402
from meshpool_harness.ui import firstrun_api as FR  # noqa: E402


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))
    (tmp_path / "user").mkdir()
    monkeypatch.setattr("meshpool_harness.office_runtime.find_soffice", lambda: None)   # the Python calculator alone
    yield


def _book(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Comps"
    ws.append(["Company", "EBITDA", "Multiple", "Net debt", "EV"])
    for i, (n, e, m, d) in enumerate([("Alpha", 1200, 8.5, -300), ("Beta", 950, 7.25, 120)], start=2):
        ws.append([n, e, m, d, f"=B{i}*C{i}+D{i}"])
    ws["E5"] = "=SUM(E2:E3)"
    ws["E6"] = "=IFERROR(1/0,\"n/a\")"
    ws["E7"] = "=FOO(1)"
    ws["E8"] = "=1/0"
    p = tmp_path / "comps.xlsx"
    wb.save(p)
    return p


def test_formulas_without_stored_values_show_numbers_not_formula_text(tmp_path):
    p = _book(tmp_path)
    need = xl_values._uncached(p)
    got = xl_eval.compute(p, need)
    assert got[("Comps", "E2")] == 9900.0 and got[("Comps", "E3")] == 6.0 * 0 + 7007.5
    assert got[("Comps", "E5")] == 16907.5 and got[("Comps", "E6")] == "n/a" and got[("Comps", "E8")] == "#DIV/0!"
    assert ("Comps", "E7") not in got                              # an unknown function is not guessed


def test_preview_rows_hold_values_and_an_uncomputed_cell_is_blank_with_a_marker(tmp_path):
    p = _book(tmp_path)
    s = PV._xlsx_sheets(p)[0]
    assert s["rows"][1][4] == "9,900" and s["rows"][4][4] == "16,907.5"
    assert not any(str(c).startswith("=") for r in s["rows"] for c in r)
    assert s["formulas"]["1:4"] == "=B2*C2+D2"
    assert "6:4" in s["uncalc"] and s["rows"][6][4] == ""          # =FOO(1): blank, marked, formula kept for the bar
    assert len(s["rows"]) == 8                                      # the marked last row is not trimmed away


def test_general_numbers_get_thousands_separators_but_years_do_not():
    # a value alone never says "year" (Q2-011): the sheet decides from the column or row, see test_preview_year_columns
    assert PV._number(12582, "General") == "12,582" and PV._number(2024, "General") == "2,024"
    assert PV._plain(2024, year=True) == "2024"
    assert PV._number(0.25, "General") == "0.25"
    assert PV._number(0.251, "0.0%") == "25.1%" and PV._number(8.5, '0.0"x"') == "8.5x"


def test_starters_name_the_files_in_a_chosen_folder(tmp_path):
    d = tmp_path / "user" / "Deals"
    d.mkdir(parents=True)
    (d / "comps_draft.xlsx").write_bytes(b"x")
    (d / "holdings.csv").write_text("a,b")
    (d / "~$comps_draft.xlsx").write_bytes(b"x")
    assert FR.scan(str(d))["starters"] == []                        # a folder meshpool was never given
    r = FR.scan(str(d), picked=True)
    prompts = {s["prompt"] for s in r["starters"]}
    assert prompts == {"Check the numbers in comps_draft.xlsx.", "Summarize holdings.csv."}
    assert len(r["starters"]) <= FR.MAX_STARTERS
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "a.xlsx").write_bytes(b"x")
    assert FR.scan(str(outside), picked=True)["starters"] == []     # picked only counts inside the user's home folder


def test_the_folder_list_gives_modified_times(tmp_path):
    from meshpool_harness.ui import files_api as FA
    d = tmp_path / "w"
    d.mkdir()
    (d / "a.txt").write_text("a")
    import meshpool_harness.ui.workbench as W
    W.add_project(str(d))
    e = FA.list_dir(str(d), "")["entries"][0]
    assert e["mtime"] > 0


def test_files_chosen_in_the_page_are_staged_and_cleaned_up(tmp_path):
    from meshpool_harness import slide_library as SL
    r = SL.stage("abc123", "My template (1).pptx", b"PK")
    assert (tmp_path / "home" / "slide-library-staging" / "abc123" / "My template (1).pptx").is_file() and r["size"] == 2
    with pytest.raises(ValueError, match="not a kind of file"):
        SL.stage("abc123", "notes.exe", b"x")
    SL._run(r["folder"])                                           # an import that fails still clears the staged folder
    assert not (tmp_path / "home" / "slide-library-staging" / "abc123").exists()
