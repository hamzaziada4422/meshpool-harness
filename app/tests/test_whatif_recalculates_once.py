"""excel_whatif on a workbook whose stored figures are right recalculates once, not twice (31 Dec 2026: one changed input took 97 s in a workbook
of a million cells), and its answer stays the same. A workbook that can't be trusted to hold its figures goes the full way.

The recalculations are counted by a script in the place of recalc.py (XLSX_RECALC), which calls the real one."""

import pytest
from openpyxl import load_workbook

import audit_books as A
from engines.forge.common import find_soffice
from engines.office_kits import tools as KT

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
REAL = KT.EXCEL / "third_party" / "xlsx" / "recalc.py"


def _book(tmp_path, make, stored=True) -> str:
    p = tmp_path / "m.xlsx"
    make().save(p)
    if stored:
        assert "failed" not in KT._recalc(str(p))
        assert load_workbook(p, data_only=True)["Summary"]["B1"].value is not None
    return str(p)


@pytest.fixture()
def count(tmp_path, monkeypatch):
    log, script = tmp_path / "count.txt", tmp_path / "recalc_counted.py"
    script.write_text(f"import subprocess, sys\nopen({str(log)!r}, 'a').write('x')\n"
                      f"sys.exit(subprocess.run([sys.executable, {str(REAL)!r}, *sys.argv[1:]], cwd={str(REAL.parent)!r}).returncode)\n", encoding="utf-8")
    monkeypatch.setenv("XLSX_RECALC", str(script))
    return lambda: len(log.read_text()) if log.exists() else 0


def _whatif(path, tmp_path, sets, name="w.xlsx") -> str:
    text, bad = KT.excel_whatif(path, sets, output=str(tmp_path / name))
    assert not bad, text
    return text


def _with(cell, formula):
    def make():
        wb = A.small()
        wb["Summary"]["A3"], wb["Summary"][cell] = "Looked at", formula
        return wb
    return make


@pytest.mark.parametrize("make", [A.small, lambda: A.bakery().wb, A.lender_case], ids=["small", "French", "a lender case"])
def test_right_stored_figures_are_not_worked_out_again(make, tmp_path, count):
    if make is not A.small:
        make().save(tmp_path / "m.xlsx")
        assert "failed" not in KT._recalc(str(tmp_path / "m.xlsx"))
        path = str(tmp_path / "m.xlsx")
        wb = load_workbook(path)
        ws, c = next((ws, c) for ws in wb for row in ws.iter_rows() for c in row if type(c.value) is float or type(c.value) is int and c.value not in range(1900, 2101))
        sets = [f"{ws.title}!{c.coordinate}={c.value * 1.1:.6g}"]
    else:
        path, sets = _book(tmp_path, make), ["Inputs!B2=0.2"]
    _whatif(path, tmp_path, sets)
    assert count() == 1


def test_the_answer_is_the_one_of_the_full_way(tmp_path, count):
    stored = _whatif(_book(tmp_path, A.small), tmp_path, ["Inputs!B2=0.2", "Inputs!B3=0.4"])
    n = count()
    bare = _whatif(_book(tmp_path, A.small, stored=False), tmp_path, ["Inputs!B2=0.2", "Inputs!B3=0.4"])
    assert stored == bare and count() - n == 2


FULL = {"RAND": _with("B3", "=RAND()*Model!D7"), "NOW": _with("B3", "=NOW()-Model!D7")}


@pytest.mark.parametrize("name", FULL)
def test_a_workbook_that_moves_by_itself_goes_the_full_way(name, tmp_path, count):
    text = _whatif(_book(tmp_path, FULL[name]), tmp_path, ["Inputs!B2=0.2"])
    assert count() == 2 and "Net 2027" in text


def test_a_formula_written_in_goes_the_full_way(tmp_path, count):
    _whatif(_book(tmp_path, A.small), tmp_path, ["Inputs!B2==0.1+0.1"])
    assert count() == 2


def test_wrong_stored_figures_are_not_believed(tmp_path, count):
    """A program wrote an input and left the results as they were: before and after are both worked out."""
    import re
    import zipfile
    p = _book(tmp_path, A.small)
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    n = next(n for n, b in parts.items() if n.startswith("xl/worksheets/") and b"<f>Model!D7</f>" in b)
    parts[n], hits = re.subn(rb"(<f>Model!D7</f><v>)[^<]*", rb"\g<1>999", parts[n])
    assert hits == 1
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for k, b in parts.items():
            z.writestr(k, b)
    text = _whatif(p, tmp_path, ["Inputs!B2=0.2"])
    assert "999" not in text and count() == 2, text
