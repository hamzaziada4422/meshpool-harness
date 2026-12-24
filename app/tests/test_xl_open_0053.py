"""X2: a sheet whose stored size is wrong is read by its cells."""
import re
import zipfile

import openpyxl
import pytest

from meshpool_harness import docread, figures_match as FM, xl_open
from meshpool_harness.ui import previews as PV


def _clients(p, ref):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Client", "City", "Amount"])
    for i in range(150):
        ws.append([f"Client {i}", "Cairo", i * 10])
    ws["B152"], ws["C153"] = "Total", "=SUM(C2:C151)"
    wb.save(p)
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    x = parts["xl/worksheets/sheet1.xml"]
    parts["xl/worksheets/sheet1.xml"] = re.sub(rb"<dimension [^>]*/>", b'<dimension ref="%s"/>' % ref.encode() if ref else b"", x)
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)
    return p


@pytest.mark.parametrize("ref", ["A1", "A1:C100", "A1:A151", "", "A1:XFD1048576", "A1:C153"])
def test_the_reader_and_the_preview_show_every_row(tmp_path, ref):
    p = _clients(tmp_path / "orders.xlsx", ref)
    text = docread.extract(p)
    assert len(set(re.findall(r"Client \d+", text))) == 150 and text.count("Cairo") == 150
    assert "(153 rows x 3 columns)" in text and "[=SUM(C2:C151)]" in text
    s = PV._xlsx_sheets(p)[0]
    assert len(s["rows"]) == 153 and s["cols"] == 3 and not s["wide"] and s["rows"][150][:2] == ["Client 149", "Cairo"]
    assert s["formulas"] == {"152:2": "=SUM(C2:C151)"}
    assert len(FM._tables(p)[0][2]) == 152


def test_the_size_is_read_across_blocks_and_without_addresses(tmp_path, monkeypatch):
    p = _clients(tmp_path / "orders.xlsx", "A1")
    wb = xl_open.open_rows(p)
    ws = wb.worksheets[0]
    raw = ws._get_source().read()

    class Slow:
        def __init__(self, data):
            self.data = data

        def read(self, n):
            out, self.data = self.data[:7], self.data[7:]
            return out

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass
    monkeypatch.setattr(type(ws), "_get_source", lambda self: Slow(raw))
    assert xl_open._size(ws) == (153, 3)
    monkeypatch.setattr(type(ws), "_get_source", lambda self: Slow(re.sub(rb'(<c\b[^>]*?) r="\w+"', rb"\1", raw)))
    assert xl_open._size(ws) is None
    wb.close()
