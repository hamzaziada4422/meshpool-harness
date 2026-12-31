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
def test_an_outside_agent_that_only_edits_has_every_excel_tool_of_the_building_part(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setenv("MH_OFFICE_TOOLS", "edit")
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
