"""Every figure typed into a workbook that a chat writes has its source or its reason (31 Dec 2026: an input with an empty source left without a
word, and a source was loose text that led nowhere).

Doors: sheet.py of the skill excel-model.
  b.source(name, file=, page=, cell=, quote=, date=, url=, read=, other=(value, source, why))   what stands behind an input
  b.assumption(why)                                                                             a figure the writer chose, with the reason
  s.inputs([(name, value, format, one of these or plain text)], info=[names])                   info: shown to be read, no formula takes it up
  b.save(path)                                                                                  writes the sheet Sources and returns what it has to say"""
import datetime as dt
import hashlib
import importlib.util
import re
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D

SKILLS = Path(__file__).resolve().parents[1] / "defaults" / "skills"
spec = importlib.util.spec_from_file_location("sheet", SKILLS / "excel-model" / "sheet.py")
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)


def _made(tmp_path, items, use=None, **kw):
    """(what save() said, the workbook): a sheet of inputs built by items(book), and a sheet that takes up those named in `use` (all of them)."""
    b = K.Book()
    x = b.sheet("Inputs", "Inputs of the plan").inputs(items(b), **kw)
    b.sheet("Plan", "What the plan gives").table(["Line", "2027"], [[n, "=" + x[n] + "*2"] for n in (x if use is None else use)])
    said = "\n".join(map(str, b.save(tmp_path / "Plan.xlsx") or []))
    return said, load_workbook(tmp_path / "Plan.xlsx")


def _input(wb, name):
    ws = wb["Inputs"]
    return ws[D.find(ws, name, exact=True).row]


# ------------------------------------------------------------------------------------------------ what has no source
@pytest.mark.parametrize("source", ["", None], ids=["an empty text", "nothing"])
def test_an_input_without_a_source_is_named(source, tmp_path):
    said, _ = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", source), ("Wages", 900, "#,##0", "Payroll list, page 3")])
    assert "Rent" in said and "source" in said.lower() and "Wages" not in said, said


def test_an_input_that_no_formula_reads_is_named(tmp_path):
    said, _ = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", "Lease"), ("Provision", 517, "#,##0", "Note 20")], use=["Rent"])
    assert "Provision" in said and "Rent" not in said, said


def test_an_input_shown_only_to_be_read_gets_no_word(tmp_path):
    said, _ = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", "Lease"), ("Shops today", 12, "0", "Annual report")], use=["Rent"], info=["Shops today"])
    assert said == ""


def test_an_input_read_through_a_range_or_from_a_sheet_written_by_hand_is_taken_up(tmp_path):
    b = K.Book()
    b.sheet("Inputs", "Inputs of the plan").inputs([("Rent", 1200, "#,##0", "Lease"), ("Wages", 900, "#,##0", "Payroll"), ("Price", 5, "0", "Offer")])
    ws = b.wb.create_sheet("Model")
    ws["A1"], ws["B1"], ws["A2"], ws["B2"] = "Costs", "=SUM(Inputs!B4:B5)", "Sales", "=Inputs!$B$6*100"
    at = D.find(b.sheets[0].ws, "Rent").row
    ws["B1"], ws["B2"] = f"=SUM(Inputs!B{at}:B{at + 1})", f"=Inputs!$B${at + 2}*100"
    assert not b.save(tmp_path / "a.xlsx")


# ----------------------------------------------------------------------------------------- from the input to the file
def test_an_input_leads_to_its_source_and_the_source_to_the_file(tmp_path):
    D.word(tmp_path / "Lease of Maadi.docx", "A monthly rent of EGP 1,200.")
    said, wb = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", b.source("Lease of Maadi", file=tmp_path / "Lease of Maadi.docx", page=7, quote="a monthly rent of EGP 1,200", date=dt.date(2026, 12, 4)))])
    assert said == ""
    to = {D.leads_to(c) for c in _input(wb, "Rent")} - {""}
    assert len(to) == 1 and (to := to.pop()).startswith("Sources!"), to
    row = wb["Sources"][re.search(r"\d+", to.split("!")[1])[0]]
    text = " | ".join(str(c.value) for c in row if c.value is not None)
    for word in ("Lease of Maadi", "7", "a monthly rent of EGP 1,200", "2026"):
        assert word in text, text
    link = next(D.leads_to(c) for c in row if D.leads_to(c))
    assert not Path(link).is_absolute() and D.file_behind(link, tmp_path / "Plan.xlsx").is_file(), link


def test_a_figure_from_the_web_has_its_address_and_the_day_it_was_read(tmp_path):
    _, wb = _made(tmp_path, lambda b: [("Share price", 41.2, "0.00", b.source("Exchange, closing price", url="https://exchange.example/abcd", read=dt.date(2026, 12, 29)))])
    row = next(r for r in wb["Sources"].iter_rows() if any("Exchange" in str(c.value) for c in r))
    assert "https://exchange.example/abcd" in [D.leads_to(c) for c in row]
    assert any(getattr(c.value, "day", None) == 29 or "29 Dec" in str(c.value) or "2026-12-29" in str(c.value) for c in row), [c.value for c in row]


def test_an_assumption_is_called_one_with_its_reason(tmp_path):
    said, wb = _made(tmp_path, lambda b: [("Growth", 0.05, "0.0%", b.assumption("half of last year's, two shops close"))])
    text = " | ".join(str(c.value) for c in _input(wb, "Growth"))
    assert said == "" and "ssumption" in text and "half of last year's, two shops close" in text, (said, text)


def test_an_assumption_without_a_reason_is_named(tmp_path):
    try:
        said, _ = _made(tmp_path, lambda b: [("Growth", 0.05, "0.0%", b.assumption(""))])
    except ValueError as e:
        said = str(e) + " Growth"
    assert "Growth" in said and "reason" in said.lower(), said


def test_two_sources_that_disagree_are_both_shown_with_the_choice(tmp_path):
    _, wb = _made(tmp_path, lambda b: [("Shops", 210, "0", b.source("Annual report", file="report.pdf", page=4, other=(198, "Company website", "the report is audited")))])
    text = "\n".join(D.words_of(ws) for ws in wb.worksheets)
    for word in ("198", "Company website", "the report is audited", "Annual report"):
        assert word in text, text


# ------------------------------------------------------------------------------------------ right files: nothing changes
def test_a_script_with_plain_words_gives_the_same_workbook(tmp_path):
    said, wb = _made(tmp_path, lambda b: [("Rent", 1200, "#,##0", "Offer of 4 December"), ("Growth", 0.05, "0.0%", "Plan of the board, page 2")])
    assert said == "" and wb.sheetnames == ["Inputs", "Plan"]
    assert [c.value for c in _input(wb, "Rent")][:3] == ["Rent", 1200, "Offer of 4 December"]
    assert wb["Inputs"]["B4"].font.color.rgb[-6:] == "0000FF" or wb["Inputs"]["B5"].font.color.rgb[-6:] == "0000FF"


def test_a_figure_worked_out_among_the_inputs_needs_no_source(tmp_path):
    said, _ = _made(tmp_path, lambda b: [("Loan", 560, "#,##0", "Term sheet"), ("Fee", "=B4*2%", "0.0")], use=["Loan", "Fee"])
    assert said == ""


SHIPPED = {"excel-model": "db6e7b01e0e9a87942f015edbac80a186a24e9496b838ed2692a5b12404207bc", "statements-to-excel": "746cbc7172686a7c4c4844fef9f818fe17bb5ab785b3eeca89a65c5d5f37ff24"}


@pytest.mark.parametrize("name", SHIPPED)
def test_an_install_with_the_old_guide_gets_the_new_one(name):
    """The text as it was before this part: when the guide changes, its old print is on the list, or an install keeps the old one."""
    from meshpool_harness import skills as SK
    now = hashlib.sha256((SKILLS / name / "SKILL.md").read_bytes()).hexdigest()
    assert now == SHIPPED[name] or SHIPPED[name] in SK.REFRESHED_DEFAULTS[name]
