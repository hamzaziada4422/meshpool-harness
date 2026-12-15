"""0.0.36: a cell holding a reference as text fails (M43), and M42 wants the terminal growth reason on the Cover.

The 0.0.35 live DCF on an Egyptian company showed the text 'Valuation!$B$58' as its exit-multiple value per share.
"""
import types
from pathlib import Path

import openpyxl
from openpyxl import Workbook
from openpyxl.workbook.defined_name import DefinedName

from engines.valuation import dcf_md, dcf_substance as S, terminal_rule as TR

APP = Path(__file__).resolve().parents[1]


def _refs(value, sheet="Cover", label="Value per share (exit multiple)"):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws["A14"], ws["B14"] = label, value
    return types.SimpleNamespace(f=wb)


def test_a_reference_typed_as_text_fails():
    it = S._text_reference(_refs("Valuation!$B$58"))
    assert it["id"] == "M43" and it["status"] == "fail" and it["severity"] == "blocking"
    assert "Cover!B14" in it["detail"] and "=Valuation!$B$58" in it["detail"]
    assert S._text_reference(_refs("'Free cash flow'!C12"))["status"] == "fail"


def test_a_formula_or_a_tab_that_lists_cells_passes():
    assert S._text_reference(_refs("=Valuation!$B$58"))["status"] == "pass"
    assert S._text_reference(_refs("Valuation!B58", sheet="Sources"))["status"] == "pass"
    assert S._text_reference(_refs("Valuation!B58", label="Source cell"))["status"] == "pass"
    assert S._text_reference(_refs("See the Valuation tab"))["status"] == "pass"


def _book(tmp_path, cover_text):
    wb = Workbook()
    c = wb.active
    c.title = "Cover"
    if cover_text:
        c["A20"] = cover_text
    ws = wb.create_sheet("Inputs")
    for i, (k, v) in enumerate((("WACC", 0.29), ("Terminal growth", 0.05), ("Currency", "EGP")), 1):
        ws.cell(i, 1, k)
        ws.cell(i, 2, v)
    for n, ref in (("dcf_wacc", "$B$1"), ("dcf_g", "$B$2"), ("dcf_currency", "$B$3")):
        wb.defined_names[n] = DefinedName(n, attr_text=f"Inputs!{ref}")
    p = tmp_path / "m.xlsx"
    wb.save(p)
    return dcf_md._Book(str(p), values=openpyxl.load_workbook(p, data_only=True))


def test_the_rule_rate_without_its_reason_on_the_cover_fails(tmp_path):
    it = S._terminal_rule(_book(tmp_path, ""))
    assert it["status"] == "fail" and "Cover" in it["detail"]
    reason = "Terminal growth 5.0%: " + TR.rule("EGP", "", 0.29)["reason"]
    assert S._terminal_rule(_book(tmp_path, reason))["status"] == "pass"


def test_the_item_is_in_the_rubric_the_checks_and_the_skill():
    assert ("M43", "text_reference") in {(i[0], i[1]) for i in dcf_md.ITEMS}
    assert S._text_reference in S.CHECKS
    assert "Valuation!$B$58" in (APP / "defaults" / "skills" / "dcf-model" / "SKILL.md").read_text(encoding="utf-8")
    for name in ("finance-dcf-valuation", "dcf-community-quick"):
        assert "research_pack" in (APP / "defaults" / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
