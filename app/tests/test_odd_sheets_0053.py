"""X7 and X8: a workbook without sheets is never shown as empty, and an .xls that is something else is read as that."""
import re
import shutil
import zipfile

import openpyxl
import pytest

from meshpool_harness import docread, odd_sheets, office_runtime
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.ui import previews as PV

needs_lo = pytest.mark.skipif(not office_runtime.find_soffice(), reason="needs LibreOffice")
XML = ('<?xml version="1.0"?><?mso-application progid="Excel.Sheet"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" '
       'xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><Worksheet ss:Name="Rents"><Table><Row><Cell><Data ss:Type="String">'
       'Rent</Data></Cell><Cell ss:Index="3"><Data ss:Type="Number">1200</Data></Cell></Row></Table></Worksheet></Workbook>')
ODD = {"html": "<html><head><meta charset='utf-8'></head><body><table><tr><td>Rent<br>due</td><td></td><td>1200</td></tr></table></body></html>".encode(),
       "xml": XML.encode(), "text": b"Rent\tMay\t1200\nWater\tMay\t80\n", "utf16": "Rent\tMay\t1200\n".encode("utf-16"),
       "arabic": "إيجار الشقة;مايو;1200\nالمياه;مايو;80\n".encode("cp1256")}


@pytest.mark.parametrize("ext", [".xls", ".xlsx"])
@pytest.mark.parametrize("what", ODD)
def test_an_excel_name_on_something_else_is_read_as_what_it_is(tmp_path, what, ext):
    p = tmp_path / f"bank{ext}"
    p.write_bytes(ODD[what])
    text = docread.extract(p)
    assert "is really" in text and re.search(r"\| (Rent|Rent due|إيجار الشقة) \| (May|مايو|) *\| 1200 \|", text), text
    assert odd_sheets.WORDS["text" if what in ("utf16", "arabic") else what] in text


def _strict(p):
    wb = openpyxl.Workbook()
    wb.active.title = "Items"
    wb.active.append(["Item", "Qty", "=B1"])
    wb.active.append(["Tea", 7])
    wb.save(p)
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    with zipfile.ZipFile(p, "w") as z:
        for n, b in parts.items():
            if "docProps" not in n:
                b = b.replace(b"http://schemas.openxmlformats.org/spreadsheetml/2006/main", b"http://purl.oclc.org/ooxml/spreadsheetml/main") \
                    .replace(b"http://schemas.openxmlformats.org/officeDocument/2006/relationships", b"http://purl.oclc.org/ooxml/officeDocument/relationships")
            z.writestr(n, b)
    return p


@needs_lo
@pytest.mark.filterwarnings("ignore")
def test_a_strict_workbook_is_read_through_libreoffice(tmp_path, monkeypatch):
    p = _strict(tmp_path / "st.xlsx")
    text = docread.extract(p)
    assert text.startswith("# st.xlsx\n") and "through LibreOffice" in text and "| Tea | 7 |" in text and "Items" in text
    assert "Tea" in docread.xlsx_range(p, "Items!A1:B2")
    monkeypatch.setattr(PV, "resolve", lambda root, rel: p)
    assert PV.meta(str(tmp_path), "st.xlsx")["kind"] == "pages"


@pytest.mark.filterwarnings("ignore")
def test_a_strict_workbook_is_not_called_empty_without_libreoffice(tmp_path, monkeypatch):
    monkeypatch.setattr(office_runtime, "find_soffice", lambda: None)
    text = docread.extract(_strict(tmp_path / "st.xlsx"))
    assert "Sheets:" not in text and "It is not empty" in text


def test_real_workbooks_and_noise_stay_what_they_are(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.append(["Tea", 7])
    wb.save(tmp_path / "a.xlsx")
    assert odd_sheets.kind(tmp_path / "a.xlsx") == ""
    shutil.copy(tmp_path / "a.xlsx", tmp_path / "b.xls")
    assert "| Tea | 7 |" in docread.extract(tmp_path / "b.xls")
    (tmp_path / "c.xls").write_bytes(b"\x00\x01\xff\xfe\x02" * 50)
    assert odd_sheets.kind(tmp_path / "c.xls") == "" and "Could not read" in docread.extract(tmp_path / "c.xls")


@needs_lo
@pytest.mark.parametrize("what", ["text", "utf16", "arabic"])
def test_a_text_export_named_xls_converts_into_columns(tmp_path, monkeypatch, what):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    (tmp_path / "sap.xls").write_bytes(ODD[what])
    text, failed = O.convert_document("sap.xls", "xlsx")
    assert not failed, text
    assert [c.value for c in openpyxl.load_workbook(tmp_path / "sap.xlsx").active[1]][1:] in (["May", 1200], ["مايو", 1200])
