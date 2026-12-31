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
    (tmp_path / "w.xlsx").unlink()                                             # a second copy would take the name "w (2).xlsx"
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


# ------------------------------------------------------------------------------------------- the copy, written without opening the workbook
def _parts(path) -> dict:
    import zipfile
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def test_the_changed_copy_keeps_what_openpyxl_would_lose(tmp_path):
    """Only the sheet that holds the input, the sheets with formulas and the order to work them out differ from the person's file."""
    import zipfile
    p = _book(tmp_path, A.small)
    with zipfile.ZipFile(p, "a") as z:
        z.writestr("xl/drawings/drawing9.xml", '<xdr:wsDr xmlns:xdr="x"><xdr:sp><xdr:txBody/></xdr:sp></xdr:wsDr>')
        z.writestr("customXml/item1.xml", "<theirs/>")
    text = _whatif(p, tmp_path, ["Inputs!B2=0.2"])
    was, now = _parts(p), _parts(tmp_path / "w.xlsx")
    assert was.keys() == now.keys() and "has lost" not in text, text
    assert {n for n in was if was[n] != now[n]} <= {n for n in was if n.startswith("xl/worksheets/sheet")} | {"xl/workbook.xml"}


@pytest.mark.parametrize("given, held", [("0.2", 0.2), ("-3", -3), ("1e-7", 1e-7), ("12%", 0.12), ("TRUE", True), ("A & B <c> فرع", "A & B <c> فرع"), ("  spaced ", "  spaced ")])
def test_a_value_arrives_in_the_copy_as_it_was_meant(given, held, tmp_path):
    p = _book(tmp_path, A.small)
    _whatif(p, tmp_path, [f"Inputs!B2={given}"])
    was, now = load_workbook(p)["Inputs"]["B2"], load_workbook(tmp_path / "w.xlsx")["Inputs"]["B2"]
    assert now.value == held and type(now.value) is type(held) and now.style_id == was.style_id


def test_figures_that_only_the_changed_copy_can_disprove_are_not_believed(tmp_path, count):
    """The wrong figure stands beside the change and not behind it: our evaluator is not asked about it, and the recalculated copy gives it away."""
    import re
    import zipfile

    def make():
        wb = A.small()
        wb["Summary"]["A3"], wb["Summary"]["B3"], wb["Summary"]["A4"], wb["Summary"]["B4"] = "Shops", 12, "Shops twice", "=B3*2"
        return wb
    p = _book(tmp_path, make)
    parts = _parts(p)
    n = next(n for n, b in parts.items() if b"<f>B3*2</f>" in b)
    parts[n], hits = re.subn(rb"(<f>B3\*2</f><v>)[^<]*", rb"\g<1>999", parts[n])
    assert hits == 1
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for k, b in parts.items():
            z.writestr(k, b)
    text = _whatif(p, tmp_path, ["Inputs!B2=0.2"])
    assert "999" not in text and count() == 2, text


def test_a_large_workbook_gives_the_same_answer_as_a_small_one(tmp_path, monkeypatch, capsys):
    """Above a size the file is read by processes of their own: the words stay the same."""
    import importlib.util
    from argparse import Namespace
    p = _book(tmp_path, lambda: A.big(4, 12, 12))
    monkeypatch.syspath_prepend(str(KT.MODELMAP.parent))
    spec = importlib.util.spec_from_file_location("modelmap_large", KT.MODELMAP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def said(size) -> str:
        monkeypatch.setattr(mod, "LARGE", size)
        mod.cmd_whatif(Namespace(model=p, set=["Inputs!B2=0.2"], watch=None, top=20, o=None, recalc=None))
        return capsys.readouterr().out
    small = said(10 ** 9)
    assert "Main results" in small and said(1) == small
