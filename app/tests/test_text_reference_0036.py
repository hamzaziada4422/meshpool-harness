"""0.0.36: a cell holding a reference as text is named, turned into its formula at the turn's end, and fails M43.

The 0.0.35 live DCF on an Egyptian company showed the text 'Valuation!$B$58' as its exit-multiple value per share.
"""
import types
from pathlib import Path

import openpyxl
from openpyxl import Workbook

from engines.valuation import dcf_md, dcf_substance as S

APP = Path(__file__).resolve().parents[1]


def _refs(value, sheet="Cover", label="Value per share (exit multiple)"):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws["A14"], ws["B14"] = label, value
    wb.create_sheet("Valuation")
    wb.create_sheet("Free cash flow")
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


def test_lint_names_it_and_the_turn_end_turns_it_into_its_formula(tmp_path):
    from meshpool_harness import xl_cells as XC, xl_values as XV
    wb = Workbook()
    c = wb.active
    c.title = "Cover"
    c["A14"], c["B14"], c["C14"] = "Value per share (exit multiple)", "Valuation!$B$58", "kept"
    c["A15"], c["B15"] = "Note", "Not!A1"                                  # no such sheet: plain text
    v = wb.create_sheet("Valuation")
    v["B58"] = 15.0
    s = wb.create_sheet("Sources")
    s["A2"], s["B2"] = "Exit multiple", "Valuation!B58"                    # a tab that lists locations
    p = tmp_path / "m.xlsx"
    wb.save(p)
    lint = XC.lint_workbook(openpyxl.load_workbook(p))
    assert [(x["sheet"], x["cell"], x["kind"]) for x in lint] == [("Cover", "B14", "text_reference")]
    assert "=Valuation!$B$58" in XC.lint_report(lint)
    assert XV.link_text_refs(p) == ["Cover!B14"]
    after = openpyxl.load_workbook(p)
    assert after["Cover"]["B14"].value == "=Valuation!$B$58" and after["Cover"]["C14"].value == "kept"
    assert after["Sources"]["B2"].value == "Valuation!B58" and after["Cover"]["B15"].value == "Not!A1"
    assert XV.link_text_refs(p) == []                                      # nothing left to change


def test_an_inline_string_reference_is_turned_too(tmp_path):
    import zipfile
    from meshpool_harness import xl_values as XV
    wb = Workbook()
    c = wb.active
    c.title = "Cover"
    c["A1"], c["B1"] = "Value per share", 1
    wb.create_sheet("Valuation")["B58"] = 15.0
    p, q = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    wb.save(p)
    with zipfile.ZipFile(p) as zin, zipfile.ZipFile(q, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                data = data.decode().replace('<c r="B1" t="n"><v>1</v></c>',
                                             '<c r="B1" s="0" t="inlineStr"><is><t>Valuation!$B$58</t></is></c>').encode()
                assert b"inlineStr" in data
            zout.writestr(info, data)
    assert XV.link_text_refs(q) == ["Cover!B1"]
    assert openpyxl.load_workbook(q)["Cover"]["B1"].value == "=Valuation!$B$58"


def test_the_item_is_in_the_rubric_the_checks_and_the_skill():
    assert ("M43", "text_reference") in {(i[0], i[1]) for i in dcf_md.ITEMS}
    assert S._text_reference in S.CHECKS
    sk = (APP / "defaults" / "skills" / "dcf-model" / "SKILL.md").read_text(encoding="utf-8")
    assert "Valuation!$B$58" in sk and "Terminal growth is your judgement" in sk and "never a rate you choose" not in sk
    for name in ("finance-dcf-valuation", "dcf-community-quick"):
        assert "research_pack" in (APP / "defaults" / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
