"""What an edit must leave as it was: the parts of a workbook Python's reader does not know."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import pytest

from meshpool_harness.agent import office_mcp_server as O


@pytest.fixture()
def proj(tmp_path, monkeypatch):
    p = tmp_path / "work"
    p.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(p))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_CLARITY", "0")
    return p


# ---- workbooks -----------------------------------------------------------------------------------------------------
SPARK = ('<extLst><ext xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main" '
         'uri="{05C60535-1F16-4fd2-B633-F4F36F0B64E0}"><x14:sparklineGroups '
         'xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"><x14:sparklineGroup><x14:sparklines>'
         "<x14:sparkline><xm:f>Sales!B2:B4</xm:f><xm:sqref>D2</xm:sqref></x14:sparkline></x14:sparklines>"
         "</x14:sparklineGroup></x14:sparklineGroups></ext></extLst>")
BOX = ('<xdr:twoCellAnchor xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
       'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><xdr:from><xdr:col>5</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>5</xdr:row><xdr:rowOff>0'
       '</xdr:rowOff></xdr:from><xdr:to><xdr:col>7</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>8</xdr:row><xdr:rowOff>0'
       '</xdr:rowOff></xdr:to><xdr:sp macro="" textlink="Sales!$B$4"><xdr:nvSpPr><xdr:cNvPr id="9" name="Box"/><xdr:cNvSpPr '
       'txBox="1"/></xdr:nvSpPr><xdr:spPr><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr><xdr:txBody><a:bodyPr/>'
       '<a:p><a:r><a:t>Mind March</a:t></a:r></a:p></xdr:txBody></xdr:sp><xdr:clientData/></xdr:twoCellAnchor>')


def workbook(proj) -> Path:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    wb = Workbook()
    ws = wb.active
    ws.title = "Sales"
    for r in (["Month", "Sales"], ["Jan", 100], ["Feb", 120], ["Mar", 90]):
        ws.append(r)
    ch = BarChart()
    ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=4), titles_from_data=True)
    ws.add_chart(ch, "F2")
    b = io.BytesIO()
    wb.save(b)
    p = proj / "Sales.xlsx"
    with zipfile.ZipFile(b) as z, zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as out:
        for n in z.namelist():
            d = z.read(n)
            if n == "xl/worksheets/sheet1.xml":
                d = d.replace(b"</worksheet>", SPARK.encode() + b"</worksheet>")
            elif n == "xl/drawings/drawing1.xml":
                d = re.sub(rb"(</(?:xdr:)?wsDr>)$", lambda m: BOX.encode() + m.group(1), d.strip())
            out.writestr(n, d)
    return p


def parts(p) -> str:
    with zipfile.ZipFile(p) as z:
        return "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".xml"))


def edit(p, *ops):
    msg, err = O.edit_office_file(str(p), [dict(o) for o in ops], in_place=True)
    assert not err, msg
    return msg


def test_a_row_put_in_moves_the_sparkline_and_the_text_box_link(proj):
    p = workbook(proj)
    edit(p, {"op": "insert_rows", "sheet": "Sales", "row": 3, "values": ["Mid", 110]})
    x = parts(p)
    assert "Sales!B2:B5" in x and "Mind March" in x
    assert re.search(r'textlink="Sales!\$B\$5"', x), re.findall(r'textlink="[^"]*"', x)


def test_a_box_whose_cell_is_deleted_loses_its_link_and_stays(proj):
    p = workbook(proj)
    edit(p, {"op": "delete_rows", "sheet": "Sales", "row": 4})
    x = parts(p)
    assert "Mind March" in x and "#" not in "".join(re.findall(r'textlink="([^"]*)"', x))


def test_a_renamed_sheet_keeps_its_sparkline_and_chart(proj):
    p = workbook(proj)
    edit(p, {"op": "rename_sheet", "sheet": "Sales", "name": "Sales 2026"})
    x = parts(p)
    assert "<c:chart" in x or "<chart" in x
    assert "'Sales 2026'!B2:B4" in x and "Sales!B" not in x and "Mind March" in x
