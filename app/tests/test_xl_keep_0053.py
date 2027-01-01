"""X3: a result LibreOffice cannot calculate keeps the value it had; an error the change really makes is shown."""
import os
import re
import zipfile

import openpyxl
import pytest

from meshpool_harness import office_runtime, xl_cells as XC, xl_keep, xl_values as XV
from meshpool_harness.agent import core, office_mcp_server as O
from meshpool_harness.checkpoints import Checkpoints

pytestmark = pytest.mark.skipif(not office_runtime.find_soffice(), reason="needs LibreOffice")

FORMS = {"D1": ('=BDP("AAPL US Equity","PX_LAST")', 271.86), "D2": ("=D1*A1", 543.72), "D3": ("=MyTax(A2)", 3),
         "D4": ('=IFERROR(BDP("X","Y"),0)', 9), "D5": ("=IFERROR(D1,0)", 271.86), "D6": ("=A1/A3", 0.5),
         "D7": ('=CUBEVALUE("Model","[Sales]")', 9000), "D8": ("=SUM(A1:A3)", 9), "D9": ("=D3+D7", 9003),
         "D10": ("=1/(D1-D1)", None)}


def _book(p, forms=FORMS):
    """A workbook as Excel saved it: every formula with its result."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    for i, v in enumerate((2, 3, 4), start=1):
        ws[f"A{i}"] = v
    for c, (f, _) in forms.items():
        ws[c] = f
    wb.save(p)
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    x = parts["xl/worksheets/sheet1.xml"].decode()
    for c, (_, v) in forms.items():
        val, t = ("#DIV/0!", ' t="e"') if v is None else (v, "")
        x = re.sub(rf'<c r="{c}"([^>]*)>(<f>.*?</f>)<v\s*/?>(?:</v>)?</c>', lambda m: f'<c r="{c}"{t}>{m[2]}<v>{val}</v></c>', x)
    parts["xl/worksheets/sheet1.xml"] = x.encode()
    with zipfile.ZipFile(p, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    assert not XV._uncached(p)
    return p


def _vals(p):
    ws = openpyxl.load_workbook(p, data_only=True)["Data"]
    return {c.coordinate: c.value for r in ws.iter_rows() for c in r if c.value is not None}


def _by_openpyxl(p, **cells):
    wb = openpyxl.load_workbook(p)
    for c, v in cells.items():
        wb["Data"][c] = v
    wb.save(p)


def test_a_change_elsewhere_leaves_what_libreoffice_cannot_do_as_it_was(tmp_path):
    p = _book(tmp_path / "m.xlsx")
    before, said = p.read_bytes(), []
    _by_openpyxl(p, A1=10)
    assert XV.fill(p, before=before, notes=said) == 10
    v = _vals(p)
    assert (v["D1"], v["D3"], v["D4"], v["D7"]) == (271.86, 3, 9, 9000)
    assert v["D2"] == pytest.approx(2718.6) and v["D5"] == 271.86 and v["D9"] == 9003     # worked out from the kept value
    assert v["D6"] == 2.5 and v["D8"] == 17 and v["D10"] == "#DIV/0!"                     # and an error of its own stays
    assert len(said) == 1 and "Data!D1, D3:D4, D7" in said[0] and "BDP, CUBEVALUE, MYTAX" in said[0]
    assert "although" not in said[0]


def test_a_changed_input_and_a_new_error_are_said_and_shown(tmp_path):
    p = _book(tmp_path / "m.xlsx")
    before, said = p.read_bytes(), []
    _by_openpyxl(p, A2=7, A3=0)
    XV.fill(p, before=before, notes=said)
    v = _vals(p)
    assert v["D3"] == 3 and v["D6"] == "#DIV/0!"
    assert "although this change altered what it uses (Data!D3), until the file is opened in Excel" in said[0]


def test_the_value_follows_its_formula_when_a_row_is_put_in(tmp_path):
    p = _book(tmp_path / "m.xlsx", {"D1": ('=BDP("A","P")', 11), "D2": ('=BDP("A","P")', 12), "D3": ("=A1", 2)})
    before, said = p.read_bytes(), []
    wb = openpyxl.load_workbook(p)
    wb["Data"].insert_rows(1)
    wb["Data"]["D4"] = "=A2"
    wb.save(p)
    XV.fill(p, before=before, notes=said)
    v = _vals(p)
    assert (v["D2"], v["D3"], v["D4"]) == (11, 12, 2) and "although" not in said[0]


def test_a_formula_the_change_wrote_is_not_given_an_old_value(tmp_path):
    p = _book(tmp_path / "m.xlsx")
    before, said = p.read_bytes(), []
    _by_openpyxl(p, D1='=BDP("MSFT US Equity","PX_LAST")')
    XV.fill(p, before=before, notes=said)
    assert _vals(p)["D1"] == "#NAME?" and _vals(p)["D3"] == 3


@pytest.fixture
def proj(tmp_path, monkeypatch):
    d = tmp_path / "proj"
    d.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(d), raising=False)
    return d


@pytest.mark.parametrize("mode", ["scan", "journal"])
def test_an_ordinary_chat_takes_the_values_from_the_file_undo_kept(proj, tmp_path, mode):
    p = _book(proj / "m.xlsx")
    cp = Checkpoints(str(proj), str(tmp_path / "cp"), mode=mode)
    cp.begin_turn("change A1")
    said = []
    for n in (5, 10):                                                       # the model writes the file twice
        with cp.tool("exec_command", {"cmd": "python edit.py"}):
            _by_openpyxl(p, A1=n)
    assert core._cache_formula_values(str(proj), os.stat(p).st_mtime - 5, cp, said) == 10
    assert _vals(p)["D1"] == 271.86 and _vals(p)["D8"] == 17 and len(said) == 1
    assert xl_keep.before_turn(cp, proj / "new.xlsx") is None and xl_keep.before_turn(None, p) is None


def test_the_edit_tool_says_what_was_kept_and_asks_for_no_fix(proj):
    _book(proj / "m.xlsx")
    text, failed = O.edit_office_file("m.xlsx", [{"op": "set_cell", "sheet": "Data", "cell": "A1", "value": 10}])
    v = _vals(proj / "m.xlsx")
    assert not failed and v["D1"] == 271.86 and v["D2"] == pytest.approx(2718.6) and "#NAME?" not in text
    assert "from before" not in text                                       # D1 has nothing to do with A1: nobody touched it, so there is nothing to say
    text, _ = O.edit_office_file("m.xlsx", [{"op": "set_cell", "sheet": "Data", "cell": "A2", "value": 7}])
    assert _vals(proj / "m.xlsx")["D3"] == 3 and "Data!D3" in text and "keeps its value from before" in text and "nothing to fix" in text and "#NAME?" not in text
    text, _ = O.edit_office_file("m.xlsx", [{"op": "set_cell", "sheet": "Data", "cell": "B1", "value": "=MyRate(A1)"}])
    assert "Not calculated here: Data!B1 uses MYRATE" in text and "leave the formula as it is" in text
    assert "#NAME?" not in text and "#DIV/0! in D10" in text                # a real error is still listed


def test_unknown_functions():
    assert XC.unknown_functions('=IFERROR(BDP("x"),SUM(A1))+_xlfn.XLOOKUP(1,A:A,B:B)') == ["BDP", "XLOOKUP"]
    assert XC.unknown_functions('=CUBEVALUE("m","x")') == ["CUBEVALUE"] and XC.unknown_functions("=SUM(A1)") == []
    assert XC.own_functions('=BDP("x")+_xlfn.XLOOKUP(1,A:A,B:B)+CUBEVALUE("m","x")+SUMM(A1)') == ["BDP", "SUMM"]
    assert XC.unknown_functions("BDP(1)") == [] and XC.unknown_functions(None) == []
