"""An operating model as a finance team has it, in English, French or Arabic: inputs with names, notes, a drop-down and data
bars, forty months of formulas with their results stored, a chart with its own look, sparklines, a text box, a hidden
sheet, a sensitivity table, a table, frozen rows and print titles. Invented company."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import openpyxl
from openpyxl.chart import LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule, DataBarRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter as L
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table

MONTHS, FIRST = 40, 5
WORDS = {
    "en": dict(inputs="Inputs", model="Monthly model", hidden="Lists", debt="Debt", rent="Rent growth", occ="Occupancy", cost="Cost ratio",
               revenue="Revenue", costs="Costs", ebitda="EBITDA", total="Total", title="Harbour Lane Storage Ltd, operating model"),
    "fr": dict(inputs="Hypothèses", model="Modèle mensuel", hidden="Listes", debt="Dette", rent="Croissance des loyers", occ="Taux d'occupation",
               cost="Ratio de charges", revenue="Chiffre d'affaires", costs="Charges", ebitda="EBE", total="Total", title="Entrepôts du Quai SAS, modèle"),
    "ar": dict(inputs="الافتراضات", model="النموذج الشهري", hidden="القوائم", debt="الدين", rent="نمو الإيجار", occ="نسبة الإشغال", cost="نسبة التكاليف",
               revenue="الإيرادات", costs="التكاليف", ebitda="الأرباح التشغيلية", total="الإجمالي", title="شركة مرسى للتخزين، النموذج التشغيلي"),
}
SPARK = ('<extLst><ext xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main" uri="{05C60535-1F16-4fd2-B633-F4F36F0B64E0}">'
         '<x14:sparklineGroups xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"><x14:sparklineGroup lineWeight="1.25">'
         "<x14:colorSeries rgb=\"FF1F4E79\"/><x14:sparklines><x14:sparkline><xm:f>%s</xm:f><xm:sqref>B7</xm:sqref></x14:sparkline></x14:sparklines>"
         "</x14:sparklineGroup></x14:sparklineGroups></ext></extLst>")
BOX = ('<xdr:twoCellAnchor xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
       'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><xdr:from><xdr:col>8</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>22</xdr:row>'
       '<xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:to><xdr:col>12</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>26</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
       '<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="9" name="Box"/><xdr:cNvSpPr txBox="1"/></xdr:nvSpPr><xdr:spPr><a:prstGeom prst="rect">'
       "<a:avLst/></a:prstGeom></xdr:spPr><xdr:txBody><a:bodyPr/><a:p><a:r><a:t>Draft for the lenders</a:t></a:r></a:p></xdr:txBody></xdr:sp>"
       "<xdr:clientData/></xdr:twoCellAnchor>")


def build(path: Path, lang: str = "en") -> dict:
    """Write the model and return its words."""
    w = WORDS[lang]
    wb = openpyxl.Workbook()
    a = wb.active
    a.title = w["inputs"]
    a["A1"] = w["title"]
    a["A1"].font = Font(bold=True, size=14, color="1F4E79")
    for r, (name, value, fmt) in enumerate(((w["rent"], 0.03, "0.0%"), (w["occ"], 0.88, "0.0%"), (w["cost"], 0.42, "0.0%"), (w["debt"], 12500000, "#,##0")), 3):
        a[f"A{r}"], a[f"B{r}"] = name, value
        a[f"B{r}"].number_format, a[f"B{r}"].font = fmt, Font(color="0000FF")
    a["A9"], a["B9"] = w["hidden"], "Base"
    a.row_dimensions[8].hidden = True
    a["B3"].comment = Comment("From the broker's letter", "Lina")
    a["B6"].hyperlink = "https://example.com/facility"
    for n, ref in (("Rent_growth", "$B$3"), ("Occupancy", "$B$4"), ("Cost_ratio", "$B$5"), ("Net_debt", "$B$6")):
        wb.defined_names[n] = DefinedName(n, attr_text=f"'{w['inputs']}'!{ref}")
    m = wb.create_sheet(w["model"])
    m["A1"], m["A2"] = w["title"], "EUR"
    last = FIRST + MONTHS - 1
    for r, h in enumerate(("Unit A", "Unit B", w["revenue"], w["costs"], w["ebitda"], "Net debt / EBITDA"), 5):
        m[f"A{r}"] = h
    for i, c in enumerate(range(FIRST, last + 1)):
        col, prev = L(c), L(c - 1)
        m[f"{col}4"] = f"M{i + 1}"
        for r, base in ((5, 210000.5), (6, 98000.25)):
            m[f"{col}{r}"] = base if i == 0 else f"={prev}{r}*(1+Rent_growth/12)"
        m[f"{col}7"] = f"=SUM({col}5:{col}6)*Occupancy"
        m[f"{col}8"] = f"=-{col}7*Cost_ratio"
        m[f"{col}9"] = f"={col}7+{col}8"
        m[f"{col}10"] = f"=Net_debt/({col}9*12)"
        for r in range(5, 11):
            m[f"{col}{r}"].number_format = "#,##0" if r < 10 else '0.00"x"'
    m["B4"], m["B7"] = w["total"], f"=SUM({L(FIRST)}7:{L(last)}7)"
    m["A12"], m["B12"] = "Tax memo", 1200
    m["B13"] = "=B12*2"
    for c in m[4]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E79")
    m.freeze_panes, m.print_title_cols, m.print_title_rows = "E5", "A:D", "4:4"
    m.print_area = f"A1:{L(last)}13"
    m.column_dimensions["A"].width, m.column_dimensions["C"].hidden = 34, True
    m.merge_cells("A2:C2")
    m.conditional_formatting.add(f"E10:{L(last)}10", CellIsRule(operator="greaterThan", formula=["9"], fill=PatternFill(bgColor="F8CBAD")))
    ch = LineChart()
    ch.add_data(Reference(m, min_col=1, max_col=last, min_row=9), from_rows=True, titles_from_data=True)
    m.add_chart(ch, "A16")
    lists = wb.create_sheet(w["hidden"])
    for row in (("Case", "Weight"), ("Base", 1), ("Low", 2), ("High", 3)):
        lists.append(row)
    lists.add_table(Table(displayName="Cases", ref="A1:B4"))
    lists.sheet_state = "hidden"
    dv = DataValidation(type="list", formula1=f"'{w['hidden']}'!$A$2:$A$4")
    a.add_data_validation(dv)
    dv.add("B9")
    a.conditional_formatting.add("B3:B5", DataBarRule("num", 0, "num", 1, color="638EC6"))
    if lang == "ar":
        for ws in wb.worksheets:
            ws.sheet_view.rightToLeft = True
    wb.active = 1
    b = io.BytesIO()
    wb.save(b)
    path.write_bytes(b.getvalue())
    from meshpool_harness import xl_values
    xl_values.fill(path)
    _extras(path, w)
    return w


def _extras(path: Path, w: dict) -> None:
    """What openpyxl cannot write: colours of its own, a chart's look, sparklines, a text box, a sensitivity table."""
    ref = f"'{w['model']}'!E7:{L(FIRST + MONTHS - 1)}7"
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    x = parts["xl/worksheets/sheet1.xml"].decode()
    table = ('<row r="12"><c r="A12"><f>B4</f><v>0.88</v></c><c r="B12"><v>0.8</v></c><c r="C12"><v>0.9</v></c></row><row r="13"><c r="A13"><v>0.02</v></c>'
             '<c r="B13"><f t="dataTable" ref="B13:C13" dt2D="1" dtr="1" r1="B4" r2="B3"/><v>0.81</v></c><c r="C13"><v>0.91</v></c></row>')
    x = x.replace("</sheetData>", table + "</sheetData>").replace("</worksheet>", SPARK % ref + "</worksheet>")
    parts["xl/worksheets/sheet1.xml"] = x.encode()
    s = parts["xl/styles.xml"].decode()
    parts["xl/styles.xml"] = s.replace("</styleSheet>", '<colors><indexedColors><rgbColor rgb="00112233"/></indexedColors><mruColors><color rgb="FF1F4E79"/>'
                                       "</mruColors></colors></styleSheet>").encode()
    b = parts["xl/workbook.xml"].decode()
    parts["xl/workbook.xml"] = re.sub(r"<calcPr [^>]*/>", '<calcPr calcId="191029" iterate="1" iterateCount="50"/>', b).encode()
    d = parts["xl/drawings/drawing1.xml"].decode().strip()
    parts["xl/drawings/drawing1.xml"] = re.sub(r"(</(?:xdr:)?wsDr>)$", lambda m: BOX + m.group(1), d).encode()
    c = parts["xl/charts/chart1.xml"].decode()
    parts["xl/charts/chart1.xml"] = re.sub(r"(</(?:c:)?chartSpace>)", r'<!-- house style 7 -->\1', c).encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in parts.items():
            z.writestr(n, data)


def shown(path: Path) -> dict:
    """{(sheet, cell): stored value} of every cell that has one."""
    wb = openpyxl.load_workbook(path, data_only=True)
    return {(ws.title, c.coordinate): c.value for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None}


def held(path: Path) -> dict:
    """{(sheet, cell): what it holds, formula or value}."""
    wb = openpyxl.load_workbook(path)
    return {(ws.title, c.coordinate): getattr(c.value, "ref", c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None}
