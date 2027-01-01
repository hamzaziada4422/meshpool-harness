"""Rows and columns that move in the person's own file: everything that names a cell goes along, also what openpyxl never reads (PR 3 part b).

The book `full` has a bit of all of it as XML text. A line goes in or out, the workbook is saved into the original's parts, and each place is read back from the XML."""
import re
from pathlib import Path

import openpyxl
import pytest
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.worksheet.scenario import InputCells, Scenario, ScenarioList

from meshpool_harness import xl_carry as XC
from meshpool_harness import xl_edit as XE
from meshpool_harness import xl_package as PK
from meshpool_harness import xl_refs as XR
from meshpool_harness import xl_replay as RP
from tests import edit_books as EB
from tests.edit_books import BOOKS, DML, MAIN, MC, MS, REL, X14, XDR, XM, formulas, link, make, parts, sheet_part, snapshot, with_r

CHARTEX = "http://schemas.microsoft.com/office/drawing/2014/chartex"
SHAPE = ('<xdr:twoCellAnchor{edit} xmlns:xdr="' + XDR + '" xmlns:a="' + DML + '"><xdr:from><xdr:col>{c0}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{r0}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:to><xdr:col>{c1}</xdr:col>'
         '<xdr:colOff>0</xdr:colOff><xdr:row>{r1}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to><xdr:sp macro="" textlink="{link}"><xdr:nvSpPr><xdr:cNvPr id="{id}" name="{name}"/><xdr:cNvSpPr txBox="1"/></xdr:nvSpPr><xdr:spPr>'
         '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr><xdr:txBody><a:bodyPr/><a:p/></xdr:txBody></xdr:sp><xdr:clientData/></xdr:twoCellAnchor>')


def full(folder) -> Path:
    """Data: a list A1:D9 with formulas filled down (shared), a running balance, a total in row 10. Other reads it."""
    wb = openpyxl.Workbook()
    d, o = wb.active, wb.create_sheet("Other's")
    d.title = "Data"
    d.append(["Item", "In", "Out", "Net", "Balance"])
    for r in range(2, 10):
        d.append([f"Item {r}", 10 * r, r, f"=B{r}-C{r}", f"=E{r - 1}+D{r}" if r > 2 else "=D2"])
    d.append(["Total", "=SUM(B2:B9)", "=SUM(C2:C9)", "=SUM(D2:D9)"])
    for r, v in enumerate((25, "=Data!D10", "=SUM(Data!B:B)", "=ROW(Data!B9)", "=Data!B5"), 1):
        o[f"A{r}"] = v
    ch = BarChart()
    ch.add_data(Reference(d, min_col=2, max_col=3, min_row=1, max_row=9), titles_from_data=True)
    ch.set_categories(Reference(d, min_col=1, min_row=2, max_row=9))
    d.add_chart(ch, "H12")
    d["B5"].comment, d["B8"].comment = Comment("Five", "A"), Comment("Eight", "A")
    d.scenarios = ScenarioList(scenario=[Scenario(name="Low", count=1, inputCells=[InputCells(r="B5", val="1")])])
    o["C1"].hyperlink = openpyxl.worksheet.hyperlink.Hyperlink(ref="C1", location="Data!B5", display="see")
    o["C1"].value = "see"
    p = Path(folder) / "full.xlsx"
    wb.save(p)
    x = parts(p)
    _full(x)
    EB.write(p, x)
    return EB.as_excel(p, {("Data", f"E{r}"): 9 * sum(range(2, r + 1)) for r in range(2, 10)})


def _full(x: dict) -> None:
    n, o = "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"
    s = with_r(x[n].decode())
    s = s.replace("<f>B2-C2</f>", '<f t="shared" ref="D2:D9" si="0">B2-C2</f>').replace("<f>E2+D3</f>", '<f t="shared" ref="E3:E9" si="1">E2+D3</f>')
    for r in range(3, 10):
        s = s.replace(f"<f>B{r}-C{r}</f>", '<f t="shared" si="0"/>').replace(f"<f>E{r - 1}+D{r}</f>", '<f t="shared" si="1"/>' if r > 3 else "")
    cut = s.index("</sheetData>") + len("</sheetData>")
    s = (s[:cut] + '<protectedRanges><protectedRange sqref="B2:B9" name="Entry"/><protectedRange sqref="B5:C5" name="Five"/></protectedRanges>' + s[cut:])
    s = s.replace("</scenarios>", '</scenarios><dataConsolidate><dataRefs count="1"><dataRef ref="B2:C9" sheet="Data"/></dataRefs></dataConsolidate><customSheetViews><customSheetView guid="{00000000-1111-4111-8111-111111111111}" topLeftCell="A5">'
                  '<pane xSplit="1" ySplit="6" topLeftCell="B7" activePane="bottomRight" state="frozen"/><selection pane="bottomRight" activeCell="C7" sqref="C7:D8"/><rowBreaks count="1" manualBreakCount="1"><brk id="8" max="16383" man="1"/></rowBreaks>'
                  '<autoFilter ref="A1:D9"><filterColumn colId="3"><customFilters><customFilter val="5"/></customFilters></filterColumn></autoFilter></customSheetView></customSheetViews>', 1)
    s = EB.before(s, '<cellWatches><cellWatch r="B10"/><cellWatch r="B5"/></cellWatches><ignoredErrors><ignoredError sqref="B2:D9" numberStoredAsText="1"/></ignoredErrors>', "<drawing")
    lines = "".join(f"<x14:sparkline><xm:f>Data!B{r}:D{r}</xm:f><xm:sqref>F{r}</xm:sqref></x14:sparkline>" for r in range(2, 10))
    s = s.replace("</worksheet>", f'<extLst><ext xmlns:x14="{X14}" uri="{{78C0D931-6437-407D-A8EE-F0AAD7539E65}}"><x14:conditionalFormattings><x14:conditionalFormatting xmlns:xm="{XM}"><x14:cfRule type="expression" priority="9" id="{{DA7ABA51-0000-4000-8000-000000000001}}">'
                  "<xm:f>$B2&gt;'Other''s'!$A$1</xm:f><x14:dxf><font><b/></font></x14:dxf></x14:cfRule><xm:sqref>A2:D9</xm:sqref></x14:conditionalFormatting></x14:conditionalFormattings></ext>"
                  f'<ext xmlns:x14="{X14}" uri="{{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}}"><x14:dataValidations xmlns:xm="{XM}" count="1"><x14:dataValidation type="custom"><x14:formula1><xm:f>B2&gt;C2</xm:f></x14:formula1><xm:sqref>B2:B4 B6:B9</xm:sqref></x14:dataValidation></x14:dataValidations></ext>'
                  f'<ext xmlns:x14="{X14}" uri="{{05C60535-1F16-4FD2-B633-F4F36F0B64E0}}"><x14:sparklineGroups xmlns:xm="{XM}"><x14:sparklineGroup dateAxis="1"><x14:colorSeries rgb="FF376092"/><xm:f>Data!B1:D1</xm:f><x14:sparklines>{lines}</x14:sparklines></x14:sparklineGroup>'
                  "</x14:sparklineGroups></ext></extLst></worksheet>")
    x[n] = s.encode()
    d = next(k for k in x if re.fullmatch(r"xl/drawings/drawing\d+\.xml", k))
    frame = (f'<mc:AlternateContent xmlns:mc="{MC}"><mc:Choice xmlns:cx1="{CHARTEX}" Requires="cx1"><xdr:graphicFrame macro=""><a:graphic><a:graphicData uri="{CHARTEX}"><cx:chart xmlns:cx="{CHARTEX}" xmlns:r="{REL}" r:id="rIdEx"/></a:graphicData></a:graphic></xdr:graphicFrame></mc:Choice></mc:AlternateContent>')
    new = SHAPE.format(edit="", c0=6, r0=1, c1=8, r1=3, link="$D$10", id=50, name="Net") + SHAPE.format(edit=' editAs="oneCell"', c0=6, r0=6, c1=8, r1=8, link="'Other''s'!$A$1", id=51, name="Low") + SHAPE.format(edit=' editAs="absolute"', c0=6, r0=6, c1=8, r1=8, link="", id=52, name="Fixed")
    ex = SHAPE.format(edit="", c0=9, r0=8, c1=12, r1=20, link="", id=53, name="x")
    new += re.sub(r"<xdr:sp .*</xdr:sp>", lambda _: frame, ex)
    x[d] = re.sub(rb"</((?:\w+:)?)wsDr>", lambda m: new.encode() + m[0], x[d], count=1)
    x["xl/charts/chartEx1.xml"] = (f'<cx:chartSpace xmlns:cx="{CHARTEX}"><cx:chartData><cx:data id="0"><cx:strDim type="cat"><cx:f>Data!$A$2:$A$9</cx:f><cx:lvl ptCount="1"><cx:pt idx="0">Item 2</cx:pt></cx:lvl></cx:strDim><cx:numDim type="val"><cx:f>Data!$D$2:$D$9</cx:f>'
                                   '<cx:lvl ptCount="1" formatCode="General"><cx:pt idx="0">18</cx:pt></cx:lvl></cx:numDim></cx:data></cx:chartData><cx:chart/></cx:chartSpace>').encode()
    link(x, d, "rIdEx", "http://schemas.microsoft.com/office/2014/relationships/chartEx", "../charts/chartEx1.xml", "application/vnd.ms-office.chartex+xml")
    x[o] = re.sub(r"(<hyperlink [^>]*/>)", r'\1<hyperlink ref="C2:D3" location="Data!A5" display="five"/><hyperlink xmlns:r="' + REL + '" ref="C4" r:id="rIdUp"/>', with_r(x[o].decode())).encode()
    link(x, o, "rIdUp", REL + "/hyperlink", "#Data!B9", mode="External")
    x["xl/connections.xml"] = f'<connections xmlns="{MAIN}"><connection id="1" name="q" type="1" refreshedVersion="6"><dbPr connection="DSN=none" command="select 1"/><parameters count="1"><parameter name="p" parameterType="cell" cell="Data!$B$5"/></parameters></connection></connections>'.encode()
    link(x, "xl/workbook.xml", "rIdConn", REL + "/connections", "connections.xml", "application/vnd.openxmlformats-officedocument.spreadsheetml.connections+xml")
    x["xl/threadedComments/threadedComment1.xml"] = (f'<ThreadedComments xmlns="{MS}/spreadsheetml/2018/threadedcomments"><threadedComment ref="B5" id="{{11111111-1111-4111-8111-111111111111}}"><text>Five</text></threadedComment>'
                                                     '<threadedComment ref="B8" id="{11111111-1111-4111-8111-111111111112}"><text>Eight</text></threadedComment></ThreadedComments>').encode()
    link(x, n, "rIdThread", f"{MS}/2017/10/relationships/threadedComment", "../threadedComments/threadedComment1.xml", "application/vnd.ms-excel.threadedcomments+xml")


def places(p) -> dict:
    """Where everything points, from the XML."""
    x = {n: v.decode("utf-8", "replace") for n, v in parts(p).items()}
    d, o = x[sheet_part(p, "Data")], next(x[s["part"]] for s in PK.Package(Path(p).read_bytes()).sheets() if s["name"] != "Data")
    draw = "".join(v for n, v in x.items() if re.fullmatch(r"xl/drawings/drawing\d+\.xml", n))
    at = {m[2]: tuple(map(int, re.findall(r"<xdr:(?:col|row)>(\d+)", m[1]))) for m in re.finditer(r"<xdr:twoCellAnchor(.*?)name=\"(\w+)\"", draw)}
    note = "".join(v for n, v in x.items() if n.endswith(".vml"))

    def of(rx, text=d):
        return re.findall(rx, text)
    return {"protected": of(r'<protectedRange sqref="(.*?)"'), "consolidate": of(r'<dataRef ref="(.*?)"'), "watch": of(r'<cellWatch r="(.*?)"'), "ignored": of(r'<ignoredError sqref="(.*?)"'), "case": of(r'<inputCells r="(.*?)"'),
            "view": of(r'<customSheetView [^>]*topLeftCell="(.*?)"') + of(r'<pane xSplit="(\d+)" ySplit="(\d+)" topLeftCell="(.*?)"') + of(r'<selection pane="bottomRight" activeCell="(.*?)" sqref="(.*?)"') + of(r'<brk id="(\d+)" max="16383"') + of(r'<autoFilter ref="(.*?)"') + of(r'colId="(\d+)"'),
            "rule": of(r"<xm:f>([^<]*?)</xm:f><x14:dxf>.*?<xm:sqref>(.*?)</xm:sqref>"), "list": of(r"<x14:formula1><xm:f>(.*?)</xm:f></x14:formula1><xm:sqref>(.*?)</xm:sqref>"), "axis": of(r"<x14:colorSeries[^>]*/><xm:f>(.*?)</xm:f>"),
            "spark": of(r"<x14:sparkline><xm:f>Data!(.*?)</xm:f><xm:sqref>(.*?)</xm:sqref>"), "boxes": at, "links": re.findall(r'textlink="([^"]+)"', draw), "newer chart": of(r"<cx:f>(.*?)</cx:f>", x.get("xl/charts/chartEx1.xml", "")),
            "its figures": "cx:lvl" in x.get("xl/charts/chartEx1.xml", ""), "goes to": of(r'<hyperlink [^>]*?location="(.*?)"', o) + of(r'Target="#(.*?)"', "".join(v for n, v in x.items() if n.endswith(".rels"))), "query": of(r'\scell="(.*?)"', x["xl/connections.xml"]),
            "notes": of(r'<comment ref="(.*?)"', "".join(v for n, v in x.items() if "xl/comments" in n)), "threads": of(r'<threadedComment ref="(.*?)"', x["xl/threadedComments/threadedComment1.xml"]),
            "note boxes": list(zip(of(r"<(?:\w+:)?Row>(\d+)", note), of(r"<(?:\w+:)?Column>(\d+)", note), strict=True))}


START = {"protected": ["B2:B9", "B5:C5"], "consolidate": ["B2:C9"], "watch": ["B10", "B5"], "ignored": ["B2:D9"], "case": ["B5"], "view": ["A5", ("1", "6", "B7"), ("C7", "C7:D8"), "8", "A1:D9", "3"],
         "rule": [("$B2&gt;'Other''s'!$A$1", "A2:D9")], "list": [("B2&gt;C2", "B2:B4 B6:B9")], "axis": ["Data!B1:D1"], "spark": [(f"B{r}:D{r}", f"F{r}") for r in range(2, 10)],
         "boxes": {"Net": (6, 1, 8, 3), "Low": (6, 6, 8, 8), "Fixed": (6, 6, 8, 8)}, "links": ["$D$10", "'Other''s'!$A$1"], "newer chart": ["Data!$A$2:$A$9", "Data!$D$2:$D$9"], "its figures": True,
         "goes to": ["Data!B5", "Data!A5", "Data!B9"], "query": ["Data!$B$5"], "notes": ["B5", "B8"], "threads": ["B5", "B8"], "note boxes": [("4", "1"), ("7", "1")]}
NOW = {
    ("row", 5, 1): {"protected": ["B2:B10", "B6:C6"], "consolidate": ["B2:C10"], "watch": ["B11", "B6"], "ignored": ["B2:D10"], "case": ["B6"], "view": ["A6", ("1", "7", "B8"), ("C8", "C8:D9"), "9", "A1:D10", "3"], "rule": [("$B2&gt;'Other''s'!$A$1", "A2:D10")],
                    "list": [("B2&gt;C2", "B2:B4 B7:B10")], "spark": [(f"B{r}:D{r}", f"F{r}") for r in (2, 3, 4, 6, 7, 8, 9, 10)], "boxes": {"Net": (6, 1, 8, 3), "Low": (6, 7, 8, 9), "Fixed": (6, 6, 8, 8)}, "links": ["$D$11", "'Other''s'!$A$1"],
                    "newer chart": ["Data!$A$2:$A$10", "Data!$D$2:$D$10"], "its figures": False, "goes to": ["Data!B6", "Data!A6", "Data!B10"], "query": ["Data!$B$6"], "notes": ["B6", "B9"], "threads": ["B6", "B9"], "note boxes": [("5", "1"), ("8", "1")]},
    ("row", 1, 2): {"protected": ["B4:B11", "B7:C7"], "consolidate": ["B4:C11"], "watch": ["B12", "B7"], "ignored": ["B4:D11"], "case": ["B7"], "view": ["A7", ("1", "8", "B9"), ("C9", "C9:D10"), "10", "A3:D11", "3"], "rule": [("$B4&gt;'Other''s'!$A$1", "A4:D11")],
                    "list": [("B4&gt;C4", "B4:B6 B8:B11")], "axis": ["Data!B3:D3"], "spark": [(f"B{r}:D{r}", f"F{r}") for r in range(4, 12)], "boxes": {"Net": (6, 3, 8, 5), "Low": (6, 8, 8, 10), "Fixed": (6, 6, 8, 8)}, "links": ["$D$12", "'Other''s'!$A$1"],
                    "newer chart": ["Data!$A$4:$A$11", "Data!$D$4:$D$11"], "goes to": ["Data!B7", "Data!A7", "Data!B11"], "query": ["Data!$B$7"], "notes": ["B7", "B10"], "threads": ["B7", "B10"], "note boxes": [("6", "1"), ("9", "1")]},
    ("row", 5, -1): {"protected": ["B2:B8"], "consolidate": ["B2:C8"], "watch": ["B9"], "ignored": ["B2:D8"], "case": [], "view": ["A5", ("1", "5", "B6"), ("C6", "C6:D7"), "7", "A1:D8", "3"], "rule": [("$B2&gt;'Other''s'!$A$1", "A2:D8")],
                     "list": [("B2&gt;C2", "B2:B4 B5:B8")], "spark": [(f"B{r}:D{r}", f"F{r}") for r in range(2, 9)], "boxes": {"Net": (6, 1, 8, 3), "Low": (6, 5, 8, 7), "Fixed": (6, 6, 8, 8)}, "links": ["$D$9", "'Other''s'!$A$1"],
                     "newer chart": ["Data!$A$2:$A$8", "Data!$D$2:$D$8"], "its figures": False, "goes to": ["Data!#REF!", "Data!#REF!", "Data!B8"], "query": ["Data!#REF!"], "notes": ["B7"], "threads": ["B7"], "note boxes": [("6", "1")]},
    ("col", 3, 1): {"protected": ["B2:B9", "B5:D5"], "consolidate": ["B2:D9"], "ignored": ["B2:E9"], "view": ["A5", ("1", "6", "B7"), ("D7", "D7:E8"), "8", "A1:E9", "4"], "rule": [("$B2&gt;'Other''s'!$A$1", "A2:E9")], "list": [("B2&gt;D2", "B2:B4 B6:B9")],
                    "axis": ["Data!B1:E1"], "spark": [(f"B{r}:E{r}", f"G{r}") for r in range(2, 10)], "boxes": {"Net": (7, 1, 9, 3), "Low": (7, 6, 9, 8), "Fixed": (6, 6, 8, 8)}, "links": ["$E$10", "'Other''s'!$A$1"], "newer chart": ["Data!$A$2:$A$9", "Data!$E$2:$E$9"]},
    ("col", 2, -1): {"protected": ["B5:B5"], "consolidate": ["B2:B9"], "watch": [], "ignored": ["B2:C9"], "case": [], "view": ["A5", ("1", "6", "B7"), ("B7", "B7:C8"), "8", "A1:C9", "2"], "rule": [], "list": [], "axis": ["Data!B1:C1"],
                     "spark": [(f"B{r}:C{r}", f"E{r}") for r in range(2, 10)], "boxes": {"Net": (5, 1, 7, 3), "Low": (5, 6, 7, 8), "Fixed": (6, 6, 8, 8)}, "links": ["$C$10", "'Other''s'!$A$1"], "newer chart": ["Data!$A$2:$A$9", "Data!$C$2:$C$9"],
                     "goes to": ["Data!#REF!", "Data!A5", "Data!#REF!"], "query": ["Data!#REF!"], "notes": [], "threads": [], "note boxes": []},
}


def carried(p, out, *steps):
    """The steps (sheet, axis, at, n) made in memory and saved into the parts of `p`."""
    before = Path(p).read_bytes()
    wb, _ = XE.open_book(p)
    for sheet, axis, at, n in steps:
        XR.shift(wb, wb[sheet], axis, at, n)
        if n > 0:
            XR.look_like_before(wb[sheet], axis, at, n)
    got = XC.save(before, wb, out)
    assert got.ok, got.why
    return got


def test_the_full_book_has_it_all(tmp_path):
    assert places(full(tmp_path)) == START


@pytest.mark.parametrize("move", NOW, ids=lambda m: f"{m[0]}{m[1]}{m[2]:+d}")
def test_everything_that_names_a_cell_goes_along(tmp_path, move):
    p, out = full(tmp_path), tmp_path / "out.xlsx"
    got = carried(p, out, ("Data", *move))
    assert places(out) == {**START, **NOW[move]}
    if move == ("col", 2, -1):
        assert ["colour rule" in s for s in got.said] == [True]                              # the drop-down stood in the column itself, so nobody misses it
    assert not {n for n in ("xl/theme/theme1.xml", "docProps/app.xml") if parts(p)[n] != parts(out)[n]}


@pytest.mark.parametrize("move", [m for m in NOW if m[2] > 0], ids=lambda m: f"{m[0]}{m[1]}")
def test_in_and_out_again_is_the_same_file(tmp_path, move):
    p, one, two = full(tmp_path), tmp_path / "one.xlsx", tmp_path / "two.xlsx"
    carried(p, one, ("Data", *move))
    carried(one, two, ("Data", move[0], move[1], -move[2]))
    a, b = {**places(p), "its figures": 0}, {**places(two), "its figures": 0}
    assert a == b and snapshot(p) == snapshot(two)
    carried(p, two, ("Data", *move), ("Data", move[0], move[1], -move[2]))              # and in one call
    a, b = {**places(p), "its figures": 0}, {**places(two), "its figures": 0}
    assert a == b and snapshot(p) == snapshot(two)


def test_formulas_that_share_a_text_go_on_sharing_it_where_it_is_still_theirs(tmp_path):
    p, out = full(tmp_path), tmp_path / "out.xlsx"
    carried(p, out, ("Data", "row", 5, 1))
    s, f = parts(out)[sheet_part(out, "Data")].decode(), formulas(out)
    assert s.count('t="shared" si="0"') == 7 and 'ref="D2:D10"' in s and 'si="1"' not in s           # Net still shares; Balance reads the line above, which is another one for one of them
    assert [f["Data", f"E{r}"] for r in (4, 6, 7)] == ["=E3+D4", "=E4+D6", "=E6+D7"] and f["Data", "D10"] == "=B10-C10"


def test_only_results_that_can_be_others_are_worked_out_again(tmp_path):
    p, out = full(tmp_path), tmp_path / "out.xlsx"
    got = carried(p, out, ("Data", "row", 1, 2))
    assert {c for s, c in got.blank if s == "Data"} == set() and got.blank == {("Other's", "A3"), ("Other's", "A4")}          # a whole column, and a formula that counts rows
    got = carried(p, out, ("Data", "row", 5, -1))
    assert {("Data", "B9"), ("Data", "D9"), ("Data", "E8"), ("Other's", "A2"), ("Other's", "A3"), ("Other's", "A5")} <= got.blank and ("Data", "D3") not in got.blank


def test_a_chart_keeps_its_figures_when_it_reads_the_same_cells(tmp_path):
    p, out = full(tmp_path), tmp_path / "out.xlsx"
    x = parts(p)
    n = "xl/charts/chart1.xml"
    x[n] = re.sub(rb"(<f>[^<]*</f>)(</numRef>)", rb'\1<numCache><formatCode>General</formatCode><ptCount val="1"/><pt idx="0"><v>20</v></pt></numCache>\2', x[n])
    EB.write(p, x)
    kept = parts(p)[n].count(b"<numCache>")
    carried(p, out, ("Data", "row", 1, 1))
    assert kept >= 2 and parts(out)[n].count(b"<numCache>") == kept and b"$B$3:$B$10" in parts(out)[n]
    carried(p, out, ("Data", "row", 5, 1))
    assert b"<numCache>" not in parts(out)[n] and b"$B$2:$B$10" in parts(out)[n]


def test_a_chart_goes_with_its_figures_and_a_series_with_its_column(tmp_path):
    p, out = full(tmp_path), tmp_path / "out.xlsx"
    carried(p, out, ("Data", "col", 3, -1))
    c = parts(out)["xl/charts/chart1.xml"].decode()
    assert len(re.findall(r"<ser>", c)) == 1 and "$B$2:$B$9" in c and "#REF!" not in c
    carried(p, out, ("Data", "col", 2, -2))
    x = parts(out)
    assert "xl/charts/chart1.xml" not in x and "xl/charts/chartEx1.xml" in x and b"chart1.xml" not in x["[Content_Types].xml"] and not re.search(r"charts/chart1\.xml", "".join(v.decode() for n, v in x.items() if n.endswith(".rels")))
    assert places(out)["boxes"].keys() == START["boxes"].keys()


@pytest.mark.parametrize("name", ["xl/customthing/item1.xml", "customXml/item9.xml"])
def test_an_unknown_part_that_names_cells_of_the_sheet_is_never_left_wrong(tmp_path, name):
    p, out = full(tmp_path), tmp_path / "out.xlsx"
    x = parts(p)
    x[name] = b"<a><b>'Data'!$B$5</b></a>"
    EB.write(p, x)
    wb, _ = XE.open_book(p)
    XR.shift(wb, wb["Data"], "row", 2, 1)
    got = XC.save(p.read_bytes(), wb, out)
    assert not got.ok and name in got.why and not out.exists()
    x[name] = b"<a><b>Update! Data for 2026 is in B5</b></a>"                                 # words that name no cell stand in nobody's way
    EB.write(p, x)
    carried(p, out, ("Data", "row", 2, 1))


def test_a_move_that_nobody_noted_is_not_guessed_at(tmp_path):
    p = make("appendix", tmp_path)
    wb, _ = XE.open_book(p)
    wb["Model"].insert_rows(3)
    got = XC.save(p.read_bytes(), wb, tmp_path / "out.xlsx")
    assert not got.ok and "wasn't noted" in got.why


def test_a_sheet_moved_and_renamed_in_any_order(tmp_path):
    p, out = make("rich", tmp_path), tmp_path / "out.xlsx"
    wb, _ = XE.open_book(p)
    XR.shift(wb, wb["Model"], "col", 3, 1)
    XR.rename_sheet(wb, wb["Model"], "Plan")
    XR.shift(wb, wb["Plan"], "row", 2, 1)
    XR.rename_sheet(wb, wb["Inputs"], "Model")                                                 # the name the other one had
    got = XC.save(p.read_bytes(), wb, out)
    assert got.ok, got.why
    s = parts(out)[sheet_part(out, "Plan")].decode().replace("'", "")
    assert "<xm:f>Plan!B3:E3</xm:f><xm:sqref>F3</xm:sqref>" in s and "<xm:f>Model!$A$2:$A$4</xm:f>" in s and formulas(out)["Plan", "D3"] == "=B3*(1+'Model'!$B$2)"


# ---------------------------------------------------------------- ranges that take the new line in
def test_a_small_chart_takes_the_new_period_in(tmp_path):
    from openpyxl.formula.translate import Translator
    p, out = make("rich", tmp_path), tmp_path / "out.xlsx"
    wb, _ = XE.open_book(p)
    ws = wb["Model"]
    XR.shift(wb, ws, "col", 5, 1)
    for c in [c for c in ws["D"] if c.value is not None]:
        ws[f"E{c.row}"] = Translator(c.value, c.coordinate).translate_formula(f"E{c.row}") if str(c.value).startswith("=") else 2028 if c.row == 1 else c.value
    XR.grow_ranges(wb, ws, 4, {2}, (1, 9), range(2, 6), axis="col")
    got = XC.save(p.read_bytes(), wb, out)
    assert got.ok, got.why
    s = parts(out)[sheet_part(out, "Model")].decode()
    assert "<xm:f>Model!B2:E2</xm:f><xm:sqref>F2</xm:sqref>" in s and "</x14:cfRule><xm:sqref>B3:E3</xm:sqref>" in s and '<conditionalFormatting sqref="B3:E3"' in s
    assert any("text box" in x and "Model!D7" in x for x in got.said)


def test_a_formula_somebody_makes_longer_moves_nothing_else(tmp_path):
    p, out = make("rich", tmp_path), tmp_path / "out.xlsx"
    wb, _ = XE.open_book(p)
    wb["Summary"]["B2"] = "=SUM(Model!B7:F7)"
    wb["Model"]["F2"] = "a note"
    assert XC.save(p.read_bytes(), wb, out).ok
    assert "<xm:f>Model!B2:D2</xm:f>" in parts(out)[sheet_part(out, "Model")].decode()


# ---------------------------------------------------------------- tables and slicers
def test_a_slicer_whose_column_goes_is_not_left_without_it(tmp_path):
    p, out = make("rich", tmp_path), tmp_path / "out.xlsx"
    carried(p, out, ("Orders", "col", 2, -1))                                                  # Amount; the slicer filters by Region
    assert "xl/slicers/slicer1.xml" in parts(out)
    wb, _ = XE.open_book(p)
    XR.shift(wb, wb["Orders"], "col", 1, -1)
    got = XC.save(p.read_bytes(), wb, tmp_path / "no.xlsx")
    assert not got.ok and "slicer" in got.why


def test_a_table_that_goes_takes_its_part_along(tmp_path):
    p, out = make("table", tmp_path), tmp_path / "out.xlsx"
    had = [n for n in parts(p) if n.startswith("xl/tables/")]
    wb, _ = XE.open_book(p)
    t = next(iter(wb["Orders"].tables.values()))
    c0, r0, c1, r1 = openpyxl.utils.cell.range_boundaries(t.ref)
    carried(p, out, ("Orders", "row", r0, r0 - r1 - 1))
    x = parts(out)
    assert had and not [n for n in x if n.startswith("xl/tables/")] and "tableParts" not in x[sheet_part(out, "Orders")].decode() and b"/xl/tables/" not in x["[Content_Types].xml"]


# ---------------------------------------------------------------- the pieces
@pytest.mark.parametrize(("text", "down", "right", "want"), [("B2-C2", 3, 0, "B5-C5"), ("$B2*B$2", 1, 1, "$B3*C$2"), ("SUM(A:A)+SUM(3:3)", 2, 1, "SUM(B:B)+SUM(5:5)"), ("'My tab'!A1&\"A1\"", 1, 0, "'My tab'!A2&\"A1\""),
                                                         ("A1", 0, -0, "A1"), ("VATX2026+LOG10(B1)", 1, 0, "VATX2026+LOG10(B2)")])
def test_a_formula_filled_down_reads_as_excel_reads_it(text, down, right, want):
    assert RP.slid(text, down, right) == want


def test_every_book_is_changed_in_place(tmp_path):
    """No book of the twenty goes the old way for a line that goes in or out, or the tool refuses it as Excel does."""
    for name, b in BOOKS.items():
        p = make(name, tmp_path)
        for axis, (sheet, at) in (("row", b.row), ("col", b.column)):
            for n in (1, -1, 3):
                try:
                    carried(p, tmp_path / f"out{p.suffix}", (sheet, axis, at, n))
                except XR.Refused:
                    assert name in ("arrays", "pivot"), name


# ---------------------------------------------------------------- a sheet that goes
def test_a_sheet_that_goes_takes_only_its_own_along(tmp_path):
    p, out = make("rich", tmp_path), tmp_path / "out.xlsx"
    wb, _ = XE.open_book(p)
    XR.remove_sheet(wb, wb["Summary"])                                                         # the thread stands on it; all the rest is on the others
    got = XC.save(p.read_bytes(), wb, out)
    assert got.ok, got.why
    x = parts(out)
    assert not [n for n in x if "hreadedComment" in n or n.startswith("xl/comments")] and {"xl/slicers/slicer1.xml", "xl/ctrlProps/ctrlProp1.xml"} <= set(x)
    s = x[sheet_part(out, "Model")].decode()
    assert "<xm:f>Model!B2:D2</xm:f>" in s and "x14:dataBar" in s and openpyxl.load_workbook(out).sheetnames == ["Inputs", "Model", "Orders"]
    text = " ".join(v.decode("utf-8", "replace") for n, v in x.items() if n.endswith((".xml", ".rels")))
    targets = {r.to for n in x if not n.endswith(".rels") for r in PK.Package(out.read_bytes()).related(n).values() if not r.external}
    assert targets <= set(x) and "Summary!" not in text and all(m.lstrip("/") in x for m in re.findall(r'PartName="([^"]+)"', x["[Content_Types].xml"].decode()))


def test_names_count_the_sheets_that_are_left(tmp_path):
    p, out = make("settings", tmp_path), tmp_path / "out.xlsx"
    wb, _ = XE.open_book(p)
    first = wb.sheetnames[0]
    kept = {(ws.title, n): d.attr_text for ws in wb.worksheets if ws.title != first for n, d in ws.defined_names.items()} | {(ws.title, "area"): ws.print_area for ws in wb.worksheets if ws.title != first}
    XR.remove_sheet(wb, wb[first])
    got = XC.save(p.read_bytes(), wb, out)
    assert got.ok, got.why
    now = openpyxl.load_workbook(out)
    assert {(ws.title, n): d.attr_text for ws in now.worksheets for n, d in ws.defined_names.items()} | {(ws.title, "area"): ws.print_area for ws in now.worksheets} == kept


def test_what_read_the_sheet_that_goes_says_so_or_goes(tmp_path):
    p, out = make("rich", tmp_path), tmp_path / "out.xlsx"
    wb, _ = XE.open_book(p)
    XR.remove_sheet(wb, wb["Inputs"])
    got = XC.save(p.read_bytes(), wb, out)
    s = parts(out)[sheet_part(out, "Model")].decode()
    assert got.ok and "x14:dataValidation" not in s.replace("dataValidations", "") and "sparkline>" in s and any("drop-down on Model" in x for x in got.said)
    assert ("Model", "C2") in got.blank and formulas(out)["Model", "C2"] == "=B2*(1+#REF!)"


# ---------------------------------------------------------------- what the person reads
def test_the_reply_is_silent_about_what_is_kept(tmp_path):
    p = make("rich", tmp_path)
    for step in ({"op": "insert_rows", "sheet": "Model", "row": 2}, {"op": "insert_columns", "sheet": "Model", "column": "C"}, {"op": "delete_columns", "sheet": "Model", "column": "C"}, {"op": "delete_sheet", "sheet": "Summary"}):
        msg = EB.edit(p, step)
        assert msg.startswith(f"Changed {p}") and not re.search(r"lose|lost|copy as|doesn't have", msg), msg
    assert [x.name for x in tmp_path.glob("*.xls*")] == [p.name]                              # no copy beside it


def test_when_it_cant_be_done_in_the_file_the_person_reads_why(tmp_path):
    p = make("rich", tmp_path)
    was = p.read_bytes()
    msg = EB.edit(p, {"op": "delete_sheet", "sheet": "Orders"})
    assert p.read_bytes() == was and "Did not change rich.xlsx in place" in msg and "a slicer or a timeline on Orders" in msg and "openpyxl" not in msg
    x = parts(p)
    x["xl/customthing/item1.xml"] = b"<a>Model!B5</a>"                                         # nobody knows what it is, and openpyxl would leave it out
    q = tmp_path / "own.xlsx"
    EB.write(q, x)
    was = q.read_bytes()
    msg = EB.edit(q, {"op": "insert_rows", "sheet": "Model", "row": 2})
    assert q.read_bytes() == was and "Did not change own.xlsx in place" in msg


def test_a_small_chart_that_went_is_named_in_the_reply(tmp_path):
    p = make("rich", tmp_path)
    msg = EB.edit(p, {"op": "delete_columns", "sheet": "Model", "column": "B", "count": 3})
    assert "small chart" in msg and "sparkline>" not in parts(p)[sheet_part(p, "Model")].decode()


# ---------------------------------------------------------------- a row added at the end of a list, and filters of custom views
def test_a_new_row_of_a_list_is_taken_in_by_what_openpyxl_never_reads(tmp_path):
    p = full(tmp_path)
    msg = EB.edit(p, {"op": "add_row", "sheet": "Data", "values": ["Item 10", 100, 10]})
    assert msg.startswith(f"Changed {p}"), msg
    now = places(p)
    assert now["protected"] == ["B2:B10", "B5:C5"] and now["ignored"] == ["B2:D10"] and now["rule"][0][1] == "A2:D10" and now["list"][0][1] == "B2:B4 B6:B10" and now["newer chart"] == ["Data!$A$2:$A$10", "Data!$D$2:$D$10"]
    assert now["view"][4] == "A1:D10" and not [t for t in PK.children(parts(p)[sheet_part(p, "Data")].decode()) if t.name == "autoFilter"]      # the filter of the view, no new one on the sheet
    assert now["spark"] == START["spark"] and now["query"] == START["query"] and now["goes to"] == START["goes to"]


def test_the_filter_of_the_sheet_and_the_one_of_a_view_both_move(tmp_path):
    p, out = full(tmp_path), tmp_path / "out.xlsx"
    x = parts(p)
    n = sheet_part(p, "Data")
    x[n] = x[n].replace(b"<dataConsolidate>", b'<autoFilter ref="A1:B9"/><dataConsolidate>', 1)
    EB.write(p, x)
    carried(p, out, ("Data", "row", 1, 2))
    s = parts(out)[sheet_part(out, "Data")].decode()
    assert re.findall(r'<autoFilter ref="(.*?)"', s) == ["A3:B11", "A3:D11"]
