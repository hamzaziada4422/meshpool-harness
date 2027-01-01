"""Two chats put questions to their files at the same moment in one folder. Both grids were worked out in one file, .meshpool/grid/last.xlsx: EGP 18 and 20
stood where 1,200 and 1,212 belong, or "Bad magic number" (review, 1 Jan 2027)."""
import threading

import build_desk as D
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
