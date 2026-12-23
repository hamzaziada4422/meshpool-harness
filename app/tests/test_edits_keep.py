"""What an edit must leave as it was: the parts of a workbook Python's reader does not know, a PDF's other words, a
long memo when its new text has a hole in it. And the ways a weak model says a step."""
from __future__ import annotations

import io
import re
import sys
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from meshpool_harness.agent import mine, said  # noqa: E402
from meshpool_harness.agent import office_mcp_server as O  # noqa: E402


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


# ---- PDFs ----------------------------------------------------------------------------------------------------------
def pdf(proj, *lines) -> Path:
    from reportlab.pdfgen import canvas
    p = proj / "Letter.pdf"
    c = canvas.Canvas(str(p))
    for i, ln in enumerate(lines):
        c.drawString(72, 720 - 20 * i, ln)
    c.save()
    return p


def text(p) -> str:
    import pypdf
    return "\n".join(x.extract_text() for x in pypdf.PdfReader(str(p)).pages)


def test_a_word_in_a_pdf_changes_and_the_rest_stays(proj):
    p = pdf(proj, "Dear Sara,", "The fee is 1,500 EGP, due 3 March 2026.", "Total 11,500 EGP")
    edit(p, {"op": "replace_text", "find": "1,500", "replace": "2,000"})
    assert text(p).split("\n")[:3] == ["Dear Sara,", "The fee is 2,000 EGP, due 3 March 2026.", "Total 11,500 EGP"]


def test_a_pdf_that_does_not_have_the_words_is_left_byte_for_byte(proj):
    p = pdf(proj, "Dear Sara,")
    was = p.read_bytes()
    msg, err = O.edit_office_file(str(p), [{"op": "replace_text", "find": "Dear Omar", "replace": "x"}], in_place=True)
    assert err and "Dear Omar" in msg and p.read_bytes() == was


# ---- a second try at the chat's own memo ---------------------------------------------------------------------------
def write(asked, md, name="Tea memo.docx"):
    O._CALL.asked = asked
    try:
        return O.make_document(md, name)[0]
    finally:
        O._CALL.asked = None


LONG = "# Tea memo\n\nWe buy tea every month.\n\nThe price went up in May.\n\nWe should change the supplier."


def test_a_new_text_with_a_hole_in_it_does_not_replace_the_memo(proj):
    write("Write a memo about tea", LONG)
    was = (proj / "Tea memo.docx").read_bytes()
    msg = write("Change the supplier line", "# Tea memo\n\n[rest of the memo unchanged]\n\nWe keep the supplier.")
    assert (proj / "Tea memo.docx").read_bytes() == was and "left out" in msg


def test_copy_asked_two_messages_ago_is_about_another_change(proj):
    from engines.forge.units import latest_first
    for f in ("P.docx", "Invoice template.docx"):                             # files this chat made
        (proj / f).write_bytes(b"x")
        mine.note(proj / f, "c")
    assert mine.goes_in_place(proj / "P.docx", "P v2.docx", latest_first(["Make a copy of the deck", "Change the sign-off to Omar"]), "c")
    assert not mine.goes_in_place(proj / "P.docx", "P v2.docx", latest_first(["Change it in a copy", "yes"]), "c")
    assert mine.goes_in_place(proj / "P.docx", "P v2.docx", latest_first(["Change the sign-off to Omar", "yes please"]), "c")
    assert not mine.goes_in_place(proj / "Invoice template.docx", "Invoice.docx", "Change the client to Acme", "c")


def test_what_asks_for_a_new_document_and_what_for_a_change():
    for new in ("Write a memo about coffee", "Now a second memo, about parking", "Another one for juice", "write a memo with a table"):
        assert mine.is_new(new), new
    for change in ("Now make it shorter", "make a small change to the memo", "a new title please", "Create a table of prices in the memo"):
        assert not mine.is_new(change), change


# ---- capitals ------------------------------------------------------------------------------------------------------
def test_other_capitals_find_the_place_and_the_files_own_stay(proj):
    from docx import Document
    from openpyxl import load_workbook
    d = Document()
    d.add_paragraph("The fee is 100 EGP per month.")
    d.save(proj / "Offer.docx")
    edit(proj / "Offer.docx", {"op": "replace_text", "find": "the fee is 100 egp", "replace": "the fee is 120 egp"})
    assert [p.text for p in Document(proj / "Offer.docx").paragraphs] == ["The fee is 120 EGP per month."]
    p = pdf(proj, "Due on 3 March 2026")
    edit(p, {"op": "replace_text", "find": "due on 3 march", "replace": "due on 9 march"})
    assert text(p).strip() == "Due on 9 March 2026"
    workbook(proj)
    msg, err = O.edit_office_file("sales.xlsx", [{"op": "set_cell", "sheet": "sales", "cell": "b3", "value": "130"}], in_place=True)
    assert not err and load_workbook(proj / "Sales.xlsx")["Sales"]["B3"].value == 130, msg


# ---- the line under the reply --------------------------------------------------------------------------------------
def line(reply, change='"Regards, Sara" is now "Regards, Omar"', asked=""):
    return said.lines(NS(_said={"Proposal.docx": [change] if change else []}, _asked_text=asked, profile="code"), reply)


def test_the_line_under_the_reply():
    want = 'Proposal.docx: "Regards, Sara" is now "Regards, Omar".'
    for vague in ("Done.", "I have completed your request. Let me know if you need anything else!", "I updated Proposal.docx."):
        assert line(vague) == want
    assert line("The sign-off now says Omar.") == ""
    assert line("All done!", None) == "Proposal.docx was not changed."
    assert line("I could not find that sentence.", None) == ""
    assert "\u0623\u0635\u0628\u062d" in line("\u062a\u0645.") and "is now" not in line("\u062a\u0645.")


def test_a_text_files_change_in_words():
    assert said.text_change("a\nMeet on Wednesday\n", "a\nMeet on Thursday\n") == '"Wednesday" is now "Thursday"'
    assert said.text_change("a\n", "a\n") == ""


def test_edits_at_the_same_time_do_not_lose_the_list_of_files(proj):
    fs = [proj / f"n{i}.docx" for i in range(8)]
    for f in fs:
        f.write_bytes(b"x")
    ts = [threading.Thread(target=mine.note, args=(f, "c1", "s")) for f in fs]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert all(mine.untouched(f, "c1") for f in fs)
