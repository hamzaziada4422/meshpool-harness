"""Release review item 18: a workbook written with openpyxl has formulas and no stored results. The preview calculates
them (once per file version, through the kept LibreOffice) and a turn that wrote the file stores the results in it."""
from __future__ import annotations

import contextlib
import os
import shutil
import time

import pytest

from meshpool_harness import chats, office_runtime, xl_values
from meshpool_harness.agent import core
from meshpool_harness.ui import previews as P
from meshpool_harness.ui import workbench as W
from test_om_bugs018 import _idle, home, proj as om_proj  # noqa: F401
from turn_step import step

needs_office = pytest.mark.skipif(
    not (os.environ.get("MH_ALLOW_SYSTEM_SOFFICE") == "1" and shutil.which("soffice")) and not office_runtime.find_soffice(),
    reason="LibreOffice is not available here")


def make_book(path):
    import openpyxl
    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Area"
    ws.append(["Item", "Width", "Height", "Area"])
    for i, (w, h) in enumerate([(2, 3), (4, 5), (6, 7)], start=2):
        ws.append([f"r{i}", w, h, f"=B{i}*C{i}"])
    ws.append(["Total", None, None, "=SUM(D2:D4)"])
    ws["A1"].font = Font(bold=True)
    ws["D2"].number_format = "0.00"
    wb.save(path)


@needs_office
def test_the_preview_shows_computed_numbers_and_keeps_the_formula_on_hover(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setattr(W, "known_roots", lambda: [root])
    make_book(root / "a.xlsx")
    sheet = P.meta(str(root), "a.xlsx")["sheets"][0]
    assert [r[3] for r in sheet["rows"]] == ["Area", "6.00", "20", "42", "68"]
    assert sheet["formulas"]["1:3"] == "=B2*C2" and sheet["formulas"]["4:3"] == "=SUM(D2:D4)"
    t = time.time()
    P.meta(str(root), "a.xlsx")                                               # the same version: from the cache
    assert time.time() - t < 1


@needs_office
def test_fill_stores_the_results_and_keeps_formulas_and_formatting(tmp_path):
    import openpyxl
    f = tmp_path / "b.xlsx"
    make_book(f)
    assert xl_values.fill(f) == 4
    v = openpyxl.load_workbook(f, data_only=True)["Area"]
    assert [v[f"D{i}"].value for i in range(2, 6)] == [6, 20, 42, 68]
    w = openpyxl.load_workbook(f)["Area"]
    assert w["D2"].value == "=B2*C2" and w["D5"].value == "=SUM(D2:D4)"
    assert w["A1"].font.bold and w["D2"].number_format == "0.00"
    assert xl_values.fill(f) == 0                                            # nothing left to do
    t = time.time()                                                           # the kept session is warm now
    g = tmp_path / "c.xlsx"
    make_book(g)
    assert xl_values.fill(g) == 4
    # a warm session answers in well under a second on Linux; Windows (process and file scanning) took 1.4 s in CI. A
    # cold LibreOffice start takes 5 s or more there, so the bound still tells the two apart.
    assert time.time() - t < (3 if os.name == "nt" else 1), time.time() - t


@needs_office
def test_a_turn_that_wrote_a_workbook_leaves_cached_values_in_it(home, om_proj, monkeypatch):
    import openpyxl
    calls = []

    def fake(self, turn):
        for k, v in {"in": 100, "cached": 0, "out": 10, "calls": 1}.items():
            turn[k] += v
            self.usage[k] += v
        cp = getattr(self, "checkpoint", None)                                # as a python or write path would,
        with step(self), (cp.tool("bash", {"command": "python make.py"}) if cp else contextlib.nullcontext()):   # booked
            make_book(om_proj / "area.xlsx")
        calls.append(1)
        return {"role": "assistant", "content": "Made area.xlsx."}, False
    monkeypatch.setattr(core.Agent, "_chat", fake)
    v = chats.create({"workdir": str(om_proj), "no_mcp": True})
    s = chats.get(v["id"])
    s.send("make a workbook with areas")
    _idle(s, 60)
    d = openpyxl.load_workbook(om_proj / "area.xlsx", data_only=True)["Area"]
    assert [d[f"D{i}"].value for i in range(2, 6)] == [6, 20, 42, 68]
    assert openpyxl.load_workbook(om_proj / "area.xlsx")["Area"]["D2"].value == "=B2*C2"


def test_fill_leaves_a_workbook_that_is_open_in_excel_or_libreoffice_alone(tmp_path):
    """A workbook with a lock file next to it is open in Excel or LibreOffice: its values are not written in under it."""
    import openpyxl
    from meshpool_harness import xl_values
    for lock in ("~$book.xlsx", ".~lock.book.xlsx#"):
        d = tmp_path / lock.replace("#", "").replace("$", "")
        d.mkdir()
        f = d / "book.xlsx"
        wb = openpyxl.Workbook(); ws = wb.active; ws["A1"] = 2; ws["A2"] = "=A1*3"; wb.save(f)
        (d / lock).write_text("x")
        before = f.read_bytes()
        assert xl_values.fill(f) == 0
        assert f.read_bytes() == before


@needs_office
def test_an_empty_text_is_a_result_and_a_formula_without_one_is_still_missing(tmp_path, monkeypatch):
    """The reply said "the formulas could not be calculated on this computer" under a workbook with every result in it:
    six =IF(D4="","",...) had come out empty (27 Dec 2026)."""
    import openpyxl
    f = tmp_path / "b.xlsx"
    make_book(f)
    wb = openpyxl.load_workbook(f)
    wb["Area"]["E2"], wb["Area"]["E3"] = '=IF(F2="","",F2*2)', '=IF(B3="","",B3*2)'
    wb.save(f)
    assert xl_values.missing_after_fill(f)
    assert xl_values.fill(f) == 6 and not xl_values.missing_after_fill(f)
    v = openpyxl.load_workbook(f, data_only=True)["Area"]
    assert not v["E2"].value and v["E3"].value == 8
    wb.save(f)
    real = xl_values._compute
    monkeypatch.setattr(xl_values, "_compute", lambda *a, **k: {c: x for c, x in real(*a, **k).items() if c[1] != "D5"})
    assert xl_values.fill(f) == 5 and xl_values.missing_after_fill(f)


def test_a_formula_with_ref_written_in_it_is_named_ref_whatever_libreoffice_says(tmp_path, monkeypatch):
    """GitHub, 27 Dec 2026: LibreOffice 26.2 gives #NAME? for =C4/(1+#REF!), Excel shows #REF!. The app brings 26.2."""
    import openpyxl
    from meshpool_harness import lo_session

    def book(path, *values):
        wb = openpyxl.Workbook()
        for row, x in enumerate(values, 1):
            wb.active.cell(row, 1).value = x
        wb.save(path)
        return path
    said = book(tmp_path / "said.xlsx", 5, "#NAME?", "#NAME?", "#NAME?")
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: "soffice")
    monkeypatch.setattr(lo_session, "convert", lambda *a, **k: said)
    forms = {("Sheet", "A2"): "=A1/(1+#REF!)", ("Sheet", "A3"): "=NOSUCH(A1)", ("Sheet", "A4"): '=NOSUCH("#REF!")'}
    mine = book(tmp_path / "mine.xlsx", 5, *forms.values())
    got = core._recalc_formulas(mine, str(tmp_path / "out"), forms)
    assert [v for _, v in got.values()] == ["#REF!", "#NAME?", "#NAME?"]
    monkeypatch.setattr(xl_values, "_recalculated", lambda *a, **k: (openpyxl.load_workbook(said, data_only=True), tmp_path / "gone"))
    assert xl_values._compute(mine, 5) == {("Sheet", "A2"): "#REF!", ("Sheet", "A3"): "#NAME?", ("Sheet", "A4"): "#NAME?"}
