"""Every workbook path reads the recalculated value, never the stale value cached in the file. On a Mac and on Windows
(the one-off driver, MH_LO_RESIDENT=0) xl_values and the agent's formula check ran LibreOffice on a bare profile that
kept the cached values: an input edited elsewhere, A2 = A1*2 read 20 where it should be 30 (office audit, Dec 2026).
They now go through office_runtime.recalc, whose profile recalculates on load on every platform."""
import re
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness import lo_session as LS  # noqa: E402
from meshpool_harness import office_runtime as OR  # noqa: E402


def _reset():
    OR.shutdown()
    OR._LOCAL_JOBS.clear()
    OR._BROKER_DOWN_UNTIL[0] = 0.0


@pytest.fixture(params=["0", "1"], ids=["oneoff", "uno"])
def lo(request, monkeypatch, tmp_path):
    """Real LibreOffice through the one-off driver (Mac and Windows) and through the kept one (Linux)."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_BROKER", "0")
    monkeypatch.setenv("MH_CONVERT_CACHE", "0")            # every call converts: the stale copy is never served
    monkeypatch.setenv("MH_LO_RESIDENT", request.param)
    exe = OR.find_soffice()
    if not exe or not LS.real_office(exe):
        pytest.skip("LibreOffice is not installed here")
    if request.param == "1" and not LS.lo_python(exe):
        pytest.skip("LibreOffice's Python (uno) is not installed here")
    _reset()
    yield exe
    _reset()


def stale_workbook(tmp_path: Path, uncached: str = "") -> Path:
    """A1 = 10, A2 = A1*2, A3 = A2+1, calculated once (A2 caches 20, A3 21), then A1 edited to 15 with the cached
    results kept: the right values are A2 = 30 and A3 = 31. uncached: a cell whose cached result is dropped (as
    openpyxl writes a formula), so it has to be calculated."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["A2"], ws["A3"] = 10, "=A1*2", "=A2+1"
    wb.save(tmp_path / "src.xlsx")
    first = OR.recalc(tmp_path / "src.xlsx", tmp_path / "once")
    stale = tmp_path / "stale.xlsx"
    with zipfile.ZipFile(first) as zin, zipfile.ZipFile(stale, "w") as zout:
        for it in zin.infolist():
            data = zin.read(it.filename)
            if it.filename == "xl/worksheets/sheet1.xml":
                xml = data.decode()
                xml = re.sub(r'(<c r="A1"[^>]*>\s*<v>)10(</v>)', r"\g<1>15\g<2>", xml)    # input edited, cache kept
                if uncached:
                    xml = re.sub(rf'(<c r="{uncached}"[^>]*>\s*<f[^>]*>[^<]*</f>)\s*<v>[^<]*</v>', r"\g<1>", xml)
                data = xml.encode()
            zout.writestr(it, data)
    v = openpyxl.load_workbook(stale, data_only=True).active
    assert v["A1"].value == 15 and v["A2"].value == 20                 # the cached value is stale
    assert (v[uncached].value is None) if uncached else v["A3"].value == 21
    return stale


def test_xl_values_fill_stores_the_recalculated_value(lo, tmp_path):
    import openpyxl
    from meshpool_harness import xl_values
    p = stale_workbook(tmp_path, uncached="A3")
    assert xl_values.fill(p) == 1
    assert openpyxl.load_workbook(p, data_only=True).active["A3"].value == 31     # not 21 from the stale A2


def test_the_agents_formula_check_reads_recalculated_values(lo, tmp_path):
    from meshpool_harness.agent import core as C
    p = stale_workbook(tmp_path)
    got = C._recalc_formulas(p, str(tmp_path / "scratch"))
    assert got[("Sheet", "A2")] == ("=A1*2", 30) and got[("Sheet", "A3")] == ("=A2+1", 31)


def test_sheets_qa_reads_recalculated_values(lo, tmp_path):
    from engines.sheets.qa import recalc_values
    v = recalc_values(str(stale_workbook(tmp_path))).active
    assert v["A2"].value == 30 and v["A3"].value == 31


def test_validate_xlsx_reads_recalculated_values(lo, tmp_path):
    import openpyxl
    from engines.forge.validate_xlsx import recalc
    out = recalc(str(stale_workbook(tmp_path)), str(tmp_path / "v"))
    v = openpyxl.load_workbook(out, data_only=True).active
    assert v["A2"].value == 30 and v["A3"].value == 31


@pytest.fixture
def runtime_fails(monkeypatch, tmp_path):
    """office_runtime.recalc raises (LibreOffice ran and could not convert, or there is none); any LibreOffice run
    outside the runtime is recorded."""
    from meshpool_harness.office_runtime import proc
    runs = []
    monkeypatch.setattr(proc, "run_soffice", lambda *a, **k: runs.append(a))
    state = {"exc": OR.ConvertFailed("LibreOffice could not convert it: crashed twice")}

    def fail(*a, **k):
        raise state["exc"]
    monkeypatch.setattr(OR, "convert", fail)
    monkeypatch.setattr(OR, "available", lambda: True)
    monkeypatch.setattr(OR, "find_soffice", lambda: "/usr/bin/soffice")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    return runs, state


@pytest.mark.parametrize("why", ["failed", "unavailable"])
def test_after_the_runtime_failed_nothing_runs_libreoffice_again(runtime_fails, tmp_path, why):
    """xl_values and the formula check used to run soffice themselves on a bare profile when the kept session failed
    (stale values on a Mac). Now the runtime's answer stands: no values, the caller says they were not made, and no
    scratch folder is left."""
    import openpyxl
    from meshpool_harness import xl_values
    from meshpool_harness.agent import core as C
    runs, state = runtime_fails
    if why == "unavailable":
        state["exc"] = OR.Unavailable()
    wb = openpyxl.Workbook()
    wb.active["A1"], wb.active["A2"] = 2, "=A1*3"
    wb.save(tmp_path / "f.xlsx")
    assert xl_values.fill(tmp_path / "f.xlsx") == 0 and xl_values.missing_after_fill(tmp_path / "f.xlsx")
    assert C._recalc_formulas(tmp_path / "f.xlsx", str(tmp_path / "s")) is None
    assert runs == []
    assert list((tmp_path / "tmp").iterdir()) == []
