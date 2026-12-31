"""Filling one cell of a workbook of a million cells took 44 s (31 Dec 2026): the template was opened, then the filled copy recalculated and opened
whole once more. A large file is now recalculated in a process of its own while the template is opened. The file and the answer stay the same."""
import zipfile

import pytest
from openpyxl import load_workbook

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import fill_in as F, qa

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _small():
    wb = A.small()
    for row in (["Check", "=IF(Inputs!B2>0.15,FALSE,TRUE)"], ["Growth of the net", "=Model!D7/(Inputs!B2-0.2)"], ["Remark", '=IF(Inputs!B2>0,"","none")']):
        wb["Summary"].append(row)
    ws = wb.create_sheet("Q1's P&L")                           # a name with a quote and a sign that XML escapes
    ws["A1"], ws["B1"] = "Net", "=Model!D7*2"
    return wb


BOOKS = {"errors, checks and empty texts": _small, "French": lambda: A.bakery().wb, "a lender case": A.lender_case}


@pytest.fixture()
def opened(monkeypatch):
    """How often the filled copy was recalculated and opened whole in this process."""
    n, real = [], qa.values_or_why
    monkeypatch.setattr(qa, "values_or_why", lambda p: n.append(p) or real(p))
    return n


def _parts(path):
    with zipfile.ZipFile(path) as z:
        return [(i.filename, z.read(i)) for i in z.infolist()]


def _both(tmp_path, monkeypatch, make, values, **more):
    make().save(tmp_path / "bare.xlsx")
    (tmp_path / "t.xlsx").write_bytes(open(qa.recalc(str(tmp_path / "bare.xlsx"), str(tmp_path / "stored")), "rb").read())      # with its figures, as Excel stores them
    got = []
    for name, large in (("whole", 10 ** 12), ("beside", 0)):
        monkeypatch.setattr(F, "LARGE", large)
        said = F.write(tmp_path / "t.xlsx", values, tmp_path / f"{name}.xlsx", **more)
        got.append(({k: v for k, v in said.items() if k != "xlsx"}, _parts(tmp_path / f"{name}.xlsx")))
    return got


@pytest.mark.parametrize("name", BOOKS)
def test_the_same_file_and_the_same_answer_without_opening_it_twice(name, tmp_path, monkeypatch, opened):
    make = BOOKS[name]
    wb = make()
    cell = "Inputs!B2" if "Inputs" in wb.sheetnames else None
    if cell is None:
        wb.save(tmp_path / "look.xlsx")
        cell = next(p["cell"] for p in F.read(tmp_path / "look.xlsx")["fill"] if type(p.get("value")) in (int, float))
    whole, beside = _both(tmp_path, monkeypatch, make, {cell: 0.2})
    assert whole == beside and whole[0]["placed"] == [cell.replace("'", "")]
    assert [str(p).endswith("whole.xlsx") for p in opened] == [True]


def test_errors_and_failing_checks_are_told_the_same(tmp_path, monkeypatch):
    whole, beside = _both(tmp_path, monkeypatch, _small, {"Inputs!B2": 0.2})
    assert whole == beside and beside[0]["errors"] == ["Summary!B4 #DIV/0!"]


@pytest.mark.parametrize("values, more", [({"Inputs!B2": 0.2, "Model!B7": 5}, {}), ({"Inputs!B2": "20%"}, {}), ({"Inputs!B2": 0.2}, {"sources": {"Inputs!B2": "Report, page 3"}}), ({"Inputs!B2": "=0.1+0.1"}, {})],
                         ids=["one was refused", "a figure as words", "with a source", "a formula"])
def test_what_was_worked_out_for_other_values_is_not_taken(values, more, tmp_path, monkeypatch, opened):
    whole, beside = _both(tmp_path, monkeypatch, _small, values, **more)
    assert whole == beside and len(opened) == 2
    assert load_workbook(tmp_path / "beside.xlsx", data_only=True)["Model"]["C2"].value == pytest.approx(120)
