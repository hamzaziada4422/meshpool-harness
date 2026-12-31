"""A check that fails stands out in red wherever sheet.py writes it, whatever its words are (31 Dec 2026: a table of the writer's own checks said
"fails" in black, and so did the link to the checks on the front page). A word that is no verdict stays black.

Doors: sheet.py of the skill excel-model. A check of two figures (=IF(ABS([Found]-[Printed])<1,"passes","fails")) is known by its form; for any other
s.table(..., bad="fails") names the word that is red."""
import importlib.util
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice

FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"
spec = importlib.util.spec_from_file_location("sheet", FILE)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)
RED = "B3261E"


def _red(path) -> dict:
    """{Sheet!cell: the word that turns it red}"""
    out = {}
    for ws in load_workbook(path).worksheets:
        for area in ws.conditional_formatting:
            for rule in area.rules:
                if rule.type == "cellIs" and rule.dxf.font.color.rgb.endswith(RED):
                    out.update({f"{ws.title}!{c.coordinate}": rule.formula[0].strip('"') for r in area.sqref.ranges for row in ws.iter_rows(r.min_row, r.max_row, r.min_col, r.max_col) for c in row})
    return out


def _own(tmp_path, formula, head=("Check", "Found", "Printed", "Result"), rtl=False, **kw):
    b = K.Book(rtl=rtl)
    t = b.sheet("Ties", "Ties").table(list(head), [["Sales", 410, 410, formula], ["Costs", 95, 99, formula]], **kw)
    b.save(tmp_path / "a.xlsx")
    return _red(tmp_path / "a.xlsx"), t


@pytest.mark.parametrize("formula, word", [
    ('=IF(ABS([Found]-[Printed])<1,"passes","fails")', "fails"), ('=IF(ABS([Found]-[Printed])<=0.5,"ok","check")', "check"), ('=IF(ABS([Found]-[Printed])>1,"differs","ties")', "differs"),
    ('=IF(ROUND([Found]-[Printed],0)=0,"passes","fails")', "fails"), ('=IF(1>ABS([Found]-[Printed]),"مطابق","غير مطابق")', "غير مطابق"), ('=IF(ISNUMBER([Found]),IF(ABS([Found]-[Printed])<1,"yes","no"),"no")', "no")])
def test_a_check_of_two_figures_is_red_when_it_fails(formula, word, tmp_path):
    assert _own(tmp_path, formula)[0] == {"Ties!D4": word, "Ties!D5": word}


def test_a_difference_in_a_column_of_its_own_counts_too(tmp_path):
    b = K.Book()
    b.sheet("Ties", "Ties").table(["Check", "Found", "Printed", "Gap", "Result"], [["Sales", 410, 405, "=[Found]-[Printed]", '=IF(ABS([Gap])<1,"passes","fails")']])
    b.save(tmp_path / "a.xlsx")
    assert _red(tmp_path / "a.xlsx") == {"Ties!E4": "fails"}


@pytest.mark.parametrize("formula", ['=IF([Found]>[Printed],"above plan","below plan")', '=IF([Found]=[Printed],"unchanged","changed")', '=IF([Found]>100,"open","shut")', '=IF(ABS([Found]/[Printed]-1)<0.05,"steady","moves")',
                                     '=[Found]-[Printed]', '=IF(ABS([Found]-[Printed])<1,0,[Found])'], ids=str)
def test_a_word_that_is_no_verdict_stays_black(formula, tmp_path):
    assert _own(tmp_path, formula)[0] == {}


def test_the_word_that_is_red_can_be_named(tmp_path):
    assert _own(tmp_path, '=IF([Found]>=[Printed],"within the limit","breach")', bad="breach")[0] == {"Ties!D4": "breach", "Ties!D5": "breach"}
    with pytest.raises(ValueError, match="broken"):
        _own(tmp_path, '=IF([Found]>=[Printed],"within the limit","breach")', bad="broken")


def test_a_link_to_a_check_is_red_with_it_on_every_sheet(tmp_path):
    b = K.Book()
    s = b.sheet("Answer", "Answer")
    red, t = {}, b.sheet("Ties", "Ties").table(["Check", "Found", "Printed", "Result"], [["Sales", 410, 405, '=IF(ABS([Found]-[Printed])<1,"passes","fails")']])
    ok = b.sheet("Checks", "Checks").checks([("Total", "=" + t.at("Found", "Sales"), 410)])
    s.table(["What", "Now"], [["Checks", "=" + ok], ["Sales tie", "=" + t.at("Result", "Sales")], ["Sales", "=" + t.at("Found", "Sales")]])
    ws = b.wb.create_sheet("By hand")
    ws["A1"], ws["B1"] = "Checks", "=" + ok
    b.save(tmp_path / "a.xlsx")
    red = _red(tmp_path / "a.xlsx")
    assert {k: v for k, v in red.items() if k[:3] in ("Ans", "By ")} == {"Answer!B4": "check", "Answer!B5": "fails", "By hand!B1": "check"}


def test_the_checks_of_an_arabic_book_are_red_in_its_words(tmp_path):
    b = K.Book(rtl=True)
    b.sheet("المراجعة", "المراجعة").checks([("المبيعات", 410, 405.5), ("الأجور", 95, 95)])
    b.save(tmp_path / "a.xlsx")
    assert _red(tmp_path / "a.xlsx") == {f"المراجعة!E{r}": K.AR["check"] for r in (4, 5, 6)}


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_the_words_themselves_are_as_the_script_wrote_them(tmp_path):
    _own(tmp_path, '=IF(ABS([Found]-[Printed])<1,"passes","fails")')
    assert [D.worked(tmp_path / "a.xlsx")["Ties"][at].value for at in ("D4", "D5")] == ["passes", "fails"]
