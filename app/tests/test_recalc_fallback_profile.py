"""The one-off LibreOffice runs that back up the shared one recalculate formulas on load. With a bare new profile
they read back the values cached in the file, so an input edited by openpyxl gave the old result."""
from __future__ import annotations

import shutil

import pytest

openpyxl = pytest.importorskip("openpyxl")


def _soffice():
    from meshpool_harness import office_runtime
    return office_runtime.find_soffice() or shutil.which("soffice")


def _stale(tmp_path):
    """A workbook whose cached A2 is 20 while its formula gives 30 (A1 edited after the last calculation)."""
    wb = openpyxl.Workbook()
    wb.active["A1"] = 2
    wb.active["A2"] = "=A1*10"
    p = tmp_path / "m.xlsx"
    wb.save(p)
    import zipfile
    tmp = tmp_path / "x.xlsx"
    with zipfile.ZipFile(p) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for it in zin.infolist():
            data = zin.read(it.filename)
            if it.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b"<v>2</v>", b"<v>3</v>").replace(b"<f>A1*10</f><v></v>", b"<f>A1*10</f><v>20</v>")
                data = data.replace(b"<f>A1*10</f>", b"<f>A1*10</f><v>20</v>") if b"<v>20</v>" not in data else data
            zout.writestr(it, data)
    return tmp


def test_the_fallback_profile_recalculates_on_load(tmp_path):
    from meshpool_harness.xl_values import _recalc_profile
    _recalc_profile(tmp_path / "prof")
    xcu = (tmp_path / "prof" / "user" / "registrymodifications.xcu").read_text(encoding="utf-8")
    assert "OOXMLRecalcMode" in xcu and "ODFRecalcMode" in xcu


@pytest.mark.skipif(not _soffice(), reason="needs LibreOffice")
def test_xl_values_fallback_reads_fresh_values(tmp_path, monkeypatch):
    from meshpool_harness import lo_session, xl_values
    monkeypatch.setattr(lo_session, "convert", lambda *a, **k: None)      # the shared LibreOffice is not there
    monkeypatch.setenv("MH_SOFFICE", _soffice())
    p = _stale(tmp_path)
    assert openpyxl.load_workbook(p, data_only=True).active["A2"].value == 20     # what the file has cached
    wb, tmp = xl_values._recalculated(p, 120)
    try:
        assert wb.active["A2"].value == 30
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
