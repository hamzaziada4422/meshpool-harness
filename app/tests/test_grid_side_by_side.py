"""Two chats put questions to their files at the same moment in one folder. Both grids were worked out in one file, .meshpool/grid/last.xlsx: EGP 18 and 20
stood where 1,200 and 1,212 belong, or "Bad magic number" (review, 1 Jan 2027)."""
import threading
import time

import build_desk as D
import pytest
from openpyxl import load_workbook

QS = ["Monthly rent in EGP", "Yearly: =[Monthly rent in EGP]*12"]


class Rent(D.Reader):
    def chat(self, *, messages, **kw):
        n = next(n for n in range(100, 108) if f"EGP {n} " in str(messages))
        self_ = D.Reader({"Monthly rent": (f"EGP {n}", f"EGP {n}", f"EGP {n}")})
        return self_.chat(messages=messages, **kw)


def _both(tmp_path, monkeypatch, **kw):
    D.stand_in(monkeypatch, Rent({}))
    for n in range(8):
        D.word(tmp_path / f"Lease {n}.docx", f"The monthly rent of this shop is EGP {100 + n} and it is paid in advance. " * 2)
    said, start = {}, threading.Barrier(8)

    def run(n):
        start.wait()
        said[n] = D.office("document_grid", tmp_path, _chat=f"chat{n}", files=[f"Lease {n}.docx"], questions=QS, **kw)
    ts = [threading.Thread(target=run, args=(n,)) for n in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(120)
    return said


def test_each_grid_shows_its_own_figures(tmp_path, monkeypatch):
    for n, (text, bad) in _both(tmp_path, monkeypatch).items():
        assert not bad and f"{(100 + n) * 12:,}" in text, (n, text)
    assert not [p for p in tmp_path.rglob("*") if p.suffix == ".xlsx"], "a table nobody asked to save leaves no workbook"


def test_each_grid_has_a_file_of_its_own_under_the_same_name(tmp_path, monkeypatch):
    said = _both(tmp_path, monkeypatch, save_as="Rents.xlsx")
    files = {text.split("Saved as: ")[1].split(". A click")[0] for text, bad in said.values() if not bad}
    assert len(files) == 8, said
    got = sorted(load_workbook(f, data_only=True)["Grid"]["C2"].value for f in files)
    assert got == [(100 + n) * 12 for n in range(8)]


def _two(run):
    start, said = threading.Barrier(2), {}

    def one(n):
        start.wait()
        try:
            said[n] = run(n)
        except BaseException as e:  # noqa: BLE001
            said[n] = (repr(e), True)
    ts = [threading.Thread(target=one, args=(n,)) for n in (0, 1)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(120)
    return said


@pytest.mark.parametrize("tool", ["excel_cases", "excel_template"])
def test_two_copies_of_one_workbook_at_the_same_moment_are_two_files(tmp_path, monkeypatch, tool):
    """Both found the name free and wrote to it, one after the other."""
    from engines.office_kits import tools as K
    from test_excel_cases import shop
    wb = shop()
    wb["Inputs"]["A6"] = "Rebate"
    wb["Model"]["B4"] = "=B2+B3-Inputs!B6"                  # B6 waits for a figure
    wb.save(tmp_path / "shop.xlsx")
    real = K._out_path

    def out_path(*a, **k):
        got = real(*a, **k)
        time.sleep(0.5)                                     # the other call looks for a name meanwhile
        return got
    monkeypatch.setattr(K, "_out_path", out_path)

    def run(n):
        kw = {"values": {"Inputs!B6": 7 + n}} if tool == "excel_template" else {
            "result": "Summary!B1", "cases": [{"input": "Inputs!B2", "low": 7 + n, "high": 12, "reason": "the offers of November"}]}
        return D.office(tool, tmp_path, _chat=f"chat{n}", path=str(tmp_path / "shop.xlsx"), **kw)
    said = _two(run)
    files = sorted(p.name for p in tmp_path.glob("*.xlsx") if p.name != "shop.xlsx")
    assert len(files) == 2 and not any(bad for _, bad in said.values()), (files, said)
    for n, (text, _) in said.items():
        mine = next(f for f in files if f in text and (f.endswith(").xlsx") or not any(x != f and x in text for x in files)))
        assert str(7 + n) in {str(c.value) for ws in load_workbook(tmp_path / mine).worksheets for row in ws.iter_rows() for c in row}, (mine, text)
