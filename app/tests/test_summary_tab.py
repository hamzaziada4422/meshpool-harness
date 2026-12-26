"""The first tab of a workbook that carries a decision: its figures are links, the cases stand side by side with the limit they
breach in red, the charts are real, and it prints on one page. The workbooks are invented (decision_books.py)."""
import re
import subprocess
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).resolve().parents[1])]

import decision_books as DB                                     # noqa: E402
from engines.sheets import front as F                           # noqa: E402
from meshpool_harness.agent import office_mcp_server as OM      # noqa: E402

HOME = Path(__file__).resolve().parents[1]


def shown(ws):
    return {str(c.value): c for row in ws.iter_rows() for c in row if c.value is not None}


@pytest.mark.parametrize("which", list(DB.ALL))
def test_the_page_is_first_linked_and_printed_on_one_page(which, tmp_path):
    wb, spec = DB.ALL[which]()
    name = F.add(wb, spec)
    f = tmp_path / "b.xlsx"
    wb.save(f)
    wb = load_workbook(f)
    ws = wb.worksheets[0]
    assert ws.title == name and wb.active is ws
    assert not [c.coordinate for row in ws.iter_rows() for c in row if isinstance(c.value, (int, float))], "every figure is a link"
    assert ws.page_setup.fitToWidth == ws.page_setup.fitToHeight == 1 and ws.sheet_properties.pageSetUpPr.fitToPage and ws.print_area
    assert len(ws._charts) == len(spec["charts"]) and bool(ws.sheet_view.rightToLeft) == (which == "arabic")
    said = shown(ws)
    lines = ["".join(re.findall(r'"((?:[^"]|"")*)"', t)) if t.startswith("=") else t for t in said]       # a sentence's words, its figures being cells
    for text in [*([] if "{{" in spec["title"] else [spec["title"]]), *(d["answer"] for d in spec["decisions"]), *spec["cases"]["columns"], *(t for b in spec["side"] for t in b["lines"])]:
        bare = re.sub(r"\{\{[^}]*\}\}", "", text)
        assert any(re.sub(r"[\d.,%]", "", bare) == re.sub(r"[\d.,%]", "", t) for t in lines), text
    assert not [t for t in said if "—" in t]
    for c in said.values():                                    # nothing under the size a person reads
        assert c.font.sz >= 10


def test_an_arabic_chart_is_read_from_the_right(tmp_path):
    """The base case stood at the left end, against the table over it, and "10%" had its sign at the far side of the label."""
    wb, spec = DB.ALL["arabic"]()
    name = F.add(wb, spec)
    wb.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")[name]
    assert ws._charts and all(c.x_axis.scaling.orientation == "maxMin" for c in ws._charts)
    linked = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=") and c.value.endswith('&"\u200f"')]
    assert len(linked) >= len(ws._charts)                      # one label in each chart ends in a sign
    wb, spec = DB.lending()
    F.add(wb, spec)
    assert all(c.x_axis.scaling.orientation == "minMax" for c in wb.worksheets[0]._charts)


def test_whoever_writes_the_tab_hears_what_the_limits_say():
    """"The return clears the cost of capital in every case" stood over five cases of six that do not. Code gives the facts, the writer reads the sentence."""
    wb, spec = DB.lending()
    said = []
    F.add(wb, spec, said=said)
    line = next(t for t in said if spec["charts"][0]["title"][:30] in t)
    assert "the limit is 1.2" in line and "under it: " in line and "1.08" in line
    q = next(c.value for row in wb.worksheets[0].iter_rows() for c in row if isinstance(c.value, str) and "Do we lend" in c.value)
    assert q.startswith("=") and "Inputs" in q                # the question moves with the amount, like the title over it


def test_the_figures_are_those_of_the_model(tmp_path):
    wb, spec = DB.treasury()
    F.add(wb, spec)
    wb.save(tmp_path / "t.xlsx")
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/lo", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(tmp_path / "o"), str(tmp_path / "t.xlsx")],
                   check=True, capture_output=True, timeout=120)
    ws = load_workbook(tmp_path / "o" / "t.xlsx", data_only=True).worksheets[0]
    rows = {r[1].value: [c.value for c in r[2:8]] for r in ws.iter_rows(max_col=8) if r[1].value}
    assert [round(v, 1) for v in rows["Lowest cash with the draw"][:4]] == [16.1, 15.2, 12.9, 11.9]
    assert rows["Lowest cash with it, worst case"][:3] == [pytest.approx(11.94, abs=.01), 8, "Meets it"]
    assert rows["Weeks under the floor without a draw"][0] == 2


def test_a_breach_is_red_only_while_it_is_one():
    wb, spec = DB.lending()
    ws = wb[F.add(wb, spec)]
    rules = [(str(rng.sqref), r) for rng in ws.conditional_formatting for r in rng.rules]
    at = shown(ws)["Cover with the reserve"].row
    assert {f"{c}{at}" for c in "CDEF"} <= {a for a, _ in rules}
    assert all(r.dxf.font.color.rgb.endswith(F.RED) and r.formula[0].startswith("NOT($") for _a, r in rules)
    assert all(ws.cell(at, c).font.color.rgb.endswith(F.INK) for c in range(3, 7)), "the colour is the rule's, not typed in"


@pytest.mark.parametrize("change, said", [
    ({"outputs": [{"label": "Cover", "cell": "1.43"}]}, "has to be a cell of this workbook"),
    ({"outputs": [{"label": "Cover", "cell": "Nowhere!B2"}]}, "no sheet 'Nowhere'"),
    ({"outputs": [{"label": "Cover", "cell": "Cases!Z99"}]}, "is empty"),
    ({"outputs": [{"label": "Cover", "cell": "Cases!B10", "limit": "Inputs!B8"}]}, "`test`"),
    ({"charts": [{"title": "Cover", "categories": ["Base"], "series": [{"name": "Cover", "values": "Cases!B10"}]}]}, "one figure is not a chart"),
    ({"cases": {"columns": ["Base"], "rows": [{"label": "Cover", "cells": "Cases!B10:C10"}]}}, "2 cells for 1 cases"),
    ({"title": ""}, "what to do and why")])
def test_what_cannot_stand_on_the_page_is_refused_and_nothing_is_written(change, said):
    wb, spec = DB.lending()
    with pytest.raises(ValueError, match=said.replace("(", r"\(")):
        F.add(wb, {**spec, **change})
    assert wb.sheetnames == ["Inputs", "Cases"]


def test_a_new_decision_writes_the_same_tab_again_and_never_a_persons_own():
    wb, spec = DB.lending()
    F.add(wb, spec)
    F.add(wb, {**spec, "title": "Decline the loan"})
    assert wb.sheetnames == ["Summary", "Inputs", "Cases"] and "Decline the loan" in shown(wb["Summary"])
    wb, spec = DB.lending()
    wb.create_sheet("Summary")["A1"] = "Notes of the team"
    assert F.add(wb, spec) == "Decision summary" and wb["Summary"]["A1"].value == "Notes of the team"


def test_inputs_without_blue_or_a_source_are_named():
    wb, _ = DB.lending()
    assert F.faults(wb) == []
    wb["Inputs"]["B9"].font, wb["Inputs"]["C13"].value = Font(color="000000"), None
    got = F.faults(wb)
    assert "not in blue: Inputs!B9" in got[0] and "no source or basis beside them: Inputs!B13" in got[1] and len(got) == 2


def test_the_step_of_the_edit_tool_writes_it(tmp_path, monkeypatch):
    monkeypatch.setattr(OM, "_project", lambda: tmp_path)
    wb, spec = DB.treasury()
    wb["Inputs"]["B4"].font = Font(color="000000")
    wb.save(tmp_path / "cash.xlsx")
    text, err = OM.edit_office_file(str(tmp_path / "cash.xlsx"), [{"op": "add_summary", "summary": spec}], in_place=True)
    assert not err and "wrote the first tab 'Summary'" in text and "not in blue: Inputs!B4" in text, text
    wb = load_workbook(tmp_path / "cash.xlsx")
    assert wb.sheetnames[0] == "Summary" and len(wb["Summary"]._charts) == 2
    assert wb["Cash"].sheet_properties.pageSetUpPr.fitToPage and wb["Cash"].page_setup.fitToHeight == 0 and wb["Cash"].print_title_rows
    text, err = OM.edit_office_file(str(tmp_path / "cash.xlsx"), [{"op": "add_summary", "summary": {"title": "x"}}], in_place=True)
    assert err and "add_summary: outputs or cases" in text


def test_the_workbook_engine_accepts_a_book_that_opens_on_it(tmp_path):
    from engines.sheets import builder as B
    from engines.sheets.engine import finish_check
    wb = B.banker_workbook("Rent budget", "What the new office costs a year", "Finance", "2026-12-11")
    i, c, o = wb["Inputs"], wb["Calc"], wb["Outputs"]
    book = B.assumption_book(i, 3)
    book.section("Rent")
    book.add("Rent per desk ($)", 5200, "usd", name="desk_rent", source="Lease offer, 2 December 2026", rationale="Signed offer", low=5000, high=5400)
    book.add("Desks", 84, "int", name="desks", source="Staff plan 2027", rationale="Heads at year end", low=80, high=90)
    book.add("Budget ($)", 450000, "usd", name="budget", source="Board paper, November 2026", rationale="Approved", low=450000, high=450000)
    B.header(c, 3, ["$", "Year"])
    c["A4"] = "Rent for the year ($)"
    B.formula(c, "B4", "=desk_rent*desks", "usd")
    B.header(o, 3, ["$", "Year"])
    o["A4"] = "Rent for the year ($)"
    B.formula(o, "B4", "=Calc!B4", "usd", link=True)
    B.add_check(wb, "Outputs tie to Calc", "=Outputs!B4-Calc!B4")
    cell = next(f"Inputs!{x.coordinate}" for row in i.iter_rows() for x in row if x.value == 450000)
    assert B.summary_tab(wb, "Sign the lease: the rent fits the budget", decisions=[{"question": "Do we sign?", "answer": "Yes", "why": "It fits the budget"}],
                         outputs=[{"label": "Rent for the year", "cell": "Calc!B4", "limit": cell, "test": "<="}]) == "Summary"
    wb.save(tmp_path / "rent.xlsx")
    assert load_workbook(tmp_path / "rent.xlsx").sheetnames[:2] == ["Summary", "Cover"]
    msg = finish_check("done", [str(tmp_path / "rent.xlsx")], tmp_path)
    assert "Summary" not in str(msg or ""), msg


def test_the_skill_and_the_engine_say_how():
    skill = (HOME / "defaults/skills/excel-model/SKILL.md").read_text(encoding="utf-8")
    from engines.sheets.engine import SYSTEM
    for word in ('"decisions"', '"outputs"', '"cases"', '"charts"', '"side"', '"test"'):
        assert word in skill and word.strip('"') in SYSTEM


def worked(path, tmp_path):
    """The first tab as an office app shows it."""
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/lo", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(tmp_path / "o"), str(path)],
                   check=True, capture_output=True, timeout=120)
    return [str(c.value) for r in load_workbook(tmp_path / "o" / path.name, data_only=True).worksheets[0].iter_rows() for c in r if c.value is not None]


def test_the_sentences_follow_the_model_and_say_when_they_no_longer_hold(tmp_path):
    wb, spec = DB.lending()
    F.add(wb, spec)
    wb.save(tmp_path / "a.xlsx")
    now = worked(tmp_path / "a.xlsx", tmp_path)
    assert spec["title"] in now and spec["decisions"][0]["why"] in now and F.WORDS["en"]["stale"] not in now
    assert F.WORDS["en"]["holds"].format(spec["cases"]["columns"][0]) in now
    wb["Inputs"]["B4"].value = 55.0
    wb.save(tmp_path / "b.xlsx")
    then = worked(tmp_path / "b.xlsx", tmp_path)
    assert any("€55 million to Talmere" in t for t in then) and not any("€40 million to" in t for t in then) and F.WORDS["en"]["stale"] in then


def test_a_figure_the_model_does_not_have_is_no_reason():
    wb, spec = DB.lending()
    with pytest.raises(ValueError, match="1.99x stands in no cell of this workbook"):
        F.add(wb, {**spec, "title": "Lend: cover never falls below 1.99x"})
    F.add(wb, {**spec, "title": "Lend €{{Inputs!B4}} million"})
    assert wb["Summary"]["B2"].value == "=\"Lend €\"&FIXED('Inputs'!B4,1,FALSE)&\" million\""


def test_no_english_word_stands_on_a_french_page():
    wb, spec = DB.lending()
    fr = {**spec, "title": "Prêter à Talmere", "about": "", "decisions": [{"question": "Prêter ?", "answer": "Oui", "why": "La couverture tient"}], "lang": "fr", "side": []}
    ws = wb[F.add(wb, fr)]
    assert ws.title == "Synthèse" and not [w for k, w in F.WORDS["en"].items() if k != "tab" and w in [str(c.value) for r in ws.iter_rows() for c in r]]
    wb, spec = DB.lending()
    with pytest.raises(ValueError, match="which language"):
        F.add(wb, {**spec, "title": "Prêter : le rendement est de 6,75 %"})
    with pytest.raises(ValueError, match="own heads in its language"):
        F.add(wb, {**spec, "lang": "sv"})


def test_a_formula_that_reads_the_first_row_of_a_list_with_room_is_named():
    """Corrections stand in B5:B8 and one is filled today: a formula that takes B5 alone loses the second one next month."""
    wb = Workbook()
    ws, rp = wb.active, wb.create_sheet("Report")
    ws.title = "Inputs"
    ws["A5"], ws["B5"] = "Late invoice", 40
    rp["A1"], rp["B1"], rp["C1"] = 100, "=A1+SUM(Inputs!B5:B8)", "=Inputs!$B$5/1000"
    said = [t for t in F.faults(wb) if "Report!C1" in t]
    assert len(said) == 1 and "Inputs!B5" in said[0] and "B5:B8" in said[0]
    ws["B6"] = 12                                                    # a list that holds more than one: a row of it may be meant
    assert not [t for t in F.faults(wb) if "Report!C1" in t]
    ws["B6"], rp["C1"] = None, "=SUM(Inputs!B5:B8)/1000"
    assert not [t for t in F.faults(wb) if "B5:B8" in t]
