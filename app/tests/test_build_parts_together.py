"""What only works when the parts of the building work stand together: the tools that one part writes and another registers, and the way from a
workbook a chat wrote back to the file. These tests are for the branch where all parts are merged."""
import importlib.util
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D
import report_pages as P
from engines.forge.common import find_soffice
from test_fill_their_template import parts, template
from test_statements_to_their_own_lines import theirs

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"


# ------------------------------------------------------------------------------------------------- their template
def test_a_chat_can_list_the_cells_of_a_template_and_fill_them(tmp_path):
    src = template(tmp_path / "plan.xlsx")
    text, bad = D.office("excel_template", tmp_path, path="plan.xlsx")
    assert not bad and "Plan!D5" in text and "Wages" in text and "2027" in text and "Plan!C6" not in text, text
    assert [p.name for p in tmp_path.glob("*.xlsx")] == ["plan.xlsx"]                       # only listed, nothing written
    text, bad = D.office("excel_template", tmp_path, path="plan.xlsx", values={"Plan!C4": 5000, "Plan!C5": 3000, "Plan!K40": 7}, output="filled.xlsx")
    assert not bad and "Plan!K40" in text and "Plan!D4" in text, text                        # what found no place, what is still blank
    assert D.worked(tmp_path / "filled.xlsx")["Plan"]["C6"].value == 2000
    assert set(parts(src)) <= set(parts(tmp_path / "filled.xlsx"))


def test_a_template_is_never_written_over(tmp_path):
    src = template(tmp_path / "plan.xlsx")
    before = parts(src)
    D.office("excel_template", tmp_path, path="plan.xlsx", values={"Plan!C4": 5000}, output="plan.xlsx")
    assert parts(src) == before


# ------------------------------------------------------------------------------------- a report into their own lines
def test_a_chat_can_put_a_report_into_the_persons_own_lines(tmp_path, monkeypatch):
    from engines.sheets import scanned as SN
    theirs(tmp_path / "ours.xlsx")
    D.pdf(tmp_path / "report.pdf", ["Annual report"])
    monkeypatch.setattr(SN, "read_financials", lambda path, *a, **k: P.report("report.pdf"))
    text, bad = D.office("fetch_financials", tmp_path, path="report.pdf", into="ours.xlsx", filename="filled.xlsx")
    assert not bad and "Overheads" in text and "Selling expenses" in text, text
    assert "Ignored unknown argument" not in text


def test_a_sheet_of_lines_outside_the_project_is_refused(tmp_path, monkeypatch):
    from engines.sheets import scanned as SN
    home, out = tmp_path / "chat", tmp_path / "private"
    home.mkdir()
    out.mkdir()
    theirs(out / "ours.xlsx")
    D.pdf(home / "report.pdf", ["Annual report"])
    monkeypatch.setattr(SN, "read_financials", lambda path, *a, **k: P.report("report.pdf"))
    text, bad = D.office("fetch_financials", home, path="report.pdf", into=str(out / "ours.xlsx"))
    assert bad and "outside" in text and "Overheads" not in text, text


# ------------------------------------------------------------------------------------------------ the same everywhere
def test_an_outside_agent_that_makes_files_has_every_excel_tool_of_the_building_part(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.delenv("MH_OFFICE_TOOLS", raising=False)
    assert {"fetch_financials", "document_grid", "document_tables", "excel_map", "excel_trace", "excel_audit", "excel_cases", "excel_template"} <= set(S.tools())


# -------------------------------------------------------------------------------- two clicks from a result to the file
def test_the_trace_of_a_book_that_a_chat_wrote_ends_at_the_file_and_the_words(tmp_path):
    spec = importlib.util.spec_from_file_location("sheet", FILE)
    K = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(K)
    D.word(tmp_path / "lease.docx", "A monthly rent of EGP 1,200.")
    b = K.Book()
    x = b.sheet("Inputs", "Inputs of the plan").inputs([("Rent", 1200, "#,##0", b.source("Lease of Maadi", file=tmp_path / "lease.docx", page=7, quote="a monthly rent of EGP 1,200"))])
    t = b.sheet("Plan", "Rent of a year").table(["Line", "2027"], [["Rent", "=" + x["Rent"] + "*12"]])
    b.save(tmp_path / "Plan.xlsx")
    at = t.at("2027", "Rent").replace("$", "").replace("'", "")
    text, bad = D.office("excel_trace", tmp_path, path="Plan.xlsx", cell=at)
    assert not bad and "lease.docx" in text and "7" in text and "a monthly rent of EGP 1,200" in text, text


def test_the_audit_finds_nothing_in_a_grid_with_figures(tmp_path):
    from engines.sheets import audit
    from test_grid_columns_and_links import RENT, TWO, _made
    *_, path = _made(tmp_path, TWO, [RENT, "=[Monthly rent]*12"])
    got = audit.report(path)
    assert got["opened"] and not [f for f in got["findings"] if f.get("where")], got["findings"]
    assert [c for c in D.cells(load_workbook(path)) if c.data_type == "f"]


# ------------------------------------------------------------------------------- one part's sheet under another part's hands
def _club(folder):
    """A small book as a chat writes it with sheet.py: a rent from a lease, a result on a sheet of its own."""
    spec = importlib.util.spec_from_file_location("sheet", FILE)
    K = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(K)
    D.word(folder / "lease.docx", "A monthly rent of EGP 1,200.")
    b = K.Book()
    x = b.sheet("Inputs", "Inputs of the plan").inputs([("Members", 40, "#,##0", b.assumption("as last year")), ("Fee", 90, "#,##0", b.assumption("as last year")),
                                                        ("Rent", 1200, "#,##0", b.source("Lease of Maadi", file=folder / "lease.docx", page=7, quote="a monthly rent of EGP 1,200"))])
    t = b.sheet("Plan", "A year of the club").table(["Line", "2027"], [["Sales", f"={x['Members']}*{x['Fee']}*12"], ["Rent", f"=-{x['Rent']}*12"]], total="Profit")
    s = b.sheet("Summary", "What the club brings").table(["Line", "2027"], [["Sales", "=" + t.at("2027", "Sales")], ["Profit", "=" + t.at("2027", "Profit")]])
    b.save(folder / "Club.xlsx")
    return x["Rent"].replace("$", "").replace("'", ""), s.at("2027", "Profit").replace("$", "").replace("'", "")


def test_the_answer_of_a_workbook_stays_the_answer_with_a_sheet_of_cases(tmp_path):
    """The sheet Cases reads the result to say whether it still fits; with it the map called Sales the answer (31 Dec 2026)."""
    rent, profit = _club(tmp_path)
    D.office("excel_cases", tmp_path, path="Club.xlsx", result=profit, cases=[{"input": rent, "low": 1000, "high": 1500, "reason": "the two offers"}], output="Cases.xlsx")
    for name in ("Club.xlsx", "Cases.xlsx"):
        text, bad = D.office("excel_map", tmp_path, path=name)
        assert not bad and f"The answer: {profit}" in text, text
    text, bad = D.office("excel_whatif", tmp_path, path="Cases.xlsx", sets=[f"{rent}=1300"])
    assert not bad and profit in text.partition("cells changed")[0], text


def test_a_new_figure_does_not_keep_the_source_of_the_old_one(tmp_path):
    """The rent of 1,300 was filled in and the trace went on quoting "a monthly rent of EGP 1,200" (31 Dec 2026)."""
    rent, _ = _club(tmp_path)
    text, bad = D.office("excel_template", tmp_path, path="Club.xlsx", values={rent: 1300}, sources={rent: "Addendum of 3 March, page 2"}, output="new.xlsx")
    assert not bad and "no column for sources" not in text, text
    text, bad = D.office("excel_trace", tmp_path, path="new.xlsx", cell=rent)
    assert not bad and "Addendum of 3 March, page 2" in text and "EGP 1,200" not in text, text
    text, bad = D.office("excel_template", tmp_path, path="Club.xlsx", values={rent: 1300}, output="bare.xlsx")
    assert not bad and "Lease of Maadi" in text and rent in text, text                       # no source given: the old one is named
    text, bad = D.office("excel_template", tmp_path, path="Club.xlsx", values={rent: 1200}, output="same.xlsx")
    assert not bad and "Lease of Maadi" not in text, text                                    # the same figure: its source still holds


def test_a_figure_worked_out_of_typed_ones_keeps_its_source_and_can_be_a_case(tmp_path):
    """31 Dec 2026: excel_template took "=1200+100" for a rent with its source; the trace then showed no source, and excel_cases called the cell a
    formula that can't be moved and sent the agent to the trace, which ended at the same cell."""
    rent, profit = _club(tmp_path)
    assert '"=1200*12"' in D.office("excel_template", tmp_path, path="Club.xlsx")[0]         # the list says that a formula is taken
    text, bad = D.office("excel_template", tmp_path, path="Club.xlsx", values={rent: "=1200+100"}, sources={rent: "Addendum of 3 March, page 2"}, output="new.xlsx")
    assert not bad, text
    text, bad = D.office("excel_trace", tmp_path, path="new.xlsx", cell=profit)
    assert not bad and "=1200+100" in text and "Addendum of 3 March, page 2" in text and "EGP 1,200" not in text, text
    text, bad = D.office("excel_cases", tmp_path, path="new.xlsx", result=profit, cases=[{"input": rent, "low": 1000, "high": 1500, "reason": "the two offers"}], output="cases.xlsx")
    assert not bad and "is 27,600 today, 31,200 in the low case and 25,200 in the high case" in text and "not known" not in text, text
    assert load_workbook(tmp_path / "cases.xlsx")["Inputs"][rent.partition("!")[2]].value == "=1200+100"


def test_a_formula_that_reads_a_cell_is_still_no_input(tmp_path):
    _, profit = _club(tmp_path)
    text, bad = D.office("excel_cases", tmp_path, path="Club.xlsx", result=profit, cases=[{"input": "Plan!B4", "low": 1, "high": 2, "reason": "none"}])
    assert bad and "worked out by a formula" in text, text
