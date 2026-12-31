"""The workbooks of the edit tests: twenty that differ in trade, language, layout and in the program that made them. All companies are invented, nothing is
fetched, and no file is kept in the repository: each is built when a test asks for it.

    p = make("rich", tmp_path)          the workbook on disk, written the way Excel writes it, with its results stored in it
    BOOKS["rich"]                       where a harmless cell is, where a column and a row can go in, whether it has periods
    parts(p), sheet_xml(p, "Model")     its parts, one sheet's XML
    edit(p, step), refused(p, step)     the tool's reply when all is done, and when nothing may be
    by_libreoffice((p, out, "Model", "col", 4, 1))      the same change made by LibreOffice itself, to compare with

`as_excel` gives a file what openpyxl does not write (spans, ids, stored results, a calculation chain, shared formulas), so a test sees what a load and a save
do to a file openpyxl didn't make. The parts openpyxl doesn't know (sparklines, slicer, text box, pivot) are XML text put into the zip."""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import NamedTuple
from xml.sax.saxutils import escape

import openpyxl
from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.chart import LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as L
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
from openpyxl.worksheet.table import Table

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_books as AB  # noqa: E402

BLUE, GREY = Font(color="0000FF"), PatternFill("solid", fgColor="D9D9D9")
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MS = "http://schemas.microsoft.com/office"


# ------------------------------------------------------------------------------------------------ the files
def parts(p) -> dict[str, bytes]:
    with zipfile.ZipFile(p) as z:
        return {n: z.read(n) for n in z.namelist()}


def write(p, new: dict) -> Path:
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in new.items():
            z.writestr(n, data)
    return Path(p)


def sheet_part(p, title: str) -> str:
    x = parts(p)
    rid = re.search(rf'<sheet\b[^>]*\bname="{re.escape(escape(title))}"[^>]*?r:id="(\w+)"', x["xl/workbook.xml"].decode()).group(1)
    rel = next(m for m in re.findall(r"<Relationship\b[^>]*>", x["xl/_rels/workbook.xml.rels"].decode()) if f'Id="{rid}"' in m)
    to = re.search(r'Target="([^"]+)"', rel).group(1)
    return to.lstrip("/") if to.startswith("/") else "xl/" + to


def sheet_xml(p, title: str) -> str:
    return parts(p)[sheet_part(p, title)].decode()


def cell_xml(p, title: str) -> dict[str, str]:
    """The XML of each cell of a sheet, by its address."""
    return {m.group(1): m.group(0) for m in re.finditer(r'<c r="([A-Z]+\d+)"[^>]*?(?:/>|>.*?</c>)', sheet_xml(p, title), re.S)}


def stored(p) -> dict:
    """{(sheet, cell): the result kept in the file, None where there is none} of every formula."""
    f, v = openpyxl.load_workbook(p), openpyxl.load_workbook(p, data_only=True)
    return {(ws.title, c.coordinate): v[ws.title][c.coordinate].value for ws in f.worksheets for r in ws.iter_rows() for c in r if c.data_type == "f"}


def formulas(p) -> dict:
    """{(sheet, cell): what is typed there}, an array or a data table as (range, text)."""
    out = {}
    for ws in openpyxl.load_workbook(p).worksheets:
        for r in ws.iter_rows():
            for c in r:
                v = c.value
                if isinstance(v, DataTableFormula):
                    v = ("table", v.ref, v.r1, v.r2)
                elif isinstance(v, ArrayFormula):
                    v = (v.ref, v.text)
                if v is not None:
                    out[ws.title, c.coordinate] = v
    return out


def worked_out(p) -> dict:
    """{(sheet, cell): result} of the formulas, by the small calculator, never read from the file."""
    from meshpool_harness import xl_eval
    need = {k: v for k, v in formulas(p).items() if isinstance(v, str) and v.startswith("=")}
    return xl_eval.compute(str(p), need)


def _result(xml: str, ref: str, v) -> str:
    kind, text = ("b", str(int(v))) if isinstance(v, bool) else ("", repr(v)) if isinstance(v, (int, float)) else ("e", v) if str(v).startswith("#") else ("str", escape(str(v)))

    def sub(m):
        attrs = re.sub(r'\st="\w+"', "", m[1])
        return f'<c r="{ref}"{attrs}' + (f' t="{kind}"' if kind else "") + f">{m[2]}<v>{text}</v></c>"
    return re.sub(rf'<c r="{ref}"([^>]*)>(<f\b[^>]*?(?:/>|>[^<]*</f>))<v\s*/?>(?:</v>)?</c>', sub, xml, count=1)


def as_excel(p, results: dict | None = None) -> Path:
    """The file as Excel would have left it: results stored, spans and ids on rows and sheets, a calculation chain, its own settings. results: those the
    small calculator can't give, {(sheet, cell): value}."""
    p, got = Path(p), {**worked_out(p), **(results or {})}
    x, chain, texts = parts(p), [], {}
    for k, ws in enumerate(openpyxl.load_workbook(p, read_only=True).sheetnames, 1):
        n = sheet_part(p, ws)
        s = x[n].decode()
        for (sheet, ref), v in got.items():
            if sheet == ws and v is not None and not isinstance(v, (dt.date, dt.datetime)):
                s = _result(s, ref, v)
        chain += [f'<c r="{r}" i="{k}"/>' for r in re.findall(r'<c r="([A-Z]+\d+)"[^>]*><f', s)]
        s = re.sub(r"^(<\?xml[^>]*\?>)?\s*<worksheet\b([^>]*)>", lambda m: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet' + m[2]
                   + ("" if "xmlns:r=" in m[2] else f' xmlns:r="{REL}"') + ' xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" mc:Ignorable="x14ac xr" '
                   f'xmlns:x14ac="{MS}/spreadsheetml/2009/9/ac" xmlns:xr="{MS}/spreadsheetml/2014/revision" xr:uid="{{0000000{k}-0001-0000-0000-000000000000}}">', s, count=1)
        s = re.sub(r'<row r="(\d+)"', r'\g<0> x14ac:dyDescent="0.25"', s)
        s = re.sub(r't="inlineStr"><is>((?:(?!</is>).)*)</is>', lambda m: m[0] if KEEP_INLINE in m[1] else f't="s"><v>{texts.setdefault(m[1], len(texts))}</v>', s, flags=re.S)
        x[n] = s.encode()
    x["docProps/app.xml"] = (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
                             b'extended-properties"><Application>Microsoft Excel</Application><AppVersion>16.0300</AppVersion></Properties>')
    x["xl/styles.xml"] = x["xl/styles.xml"].replace(b"</styleSheet>", b'<extLst><ext uri="{EB79DEF2-80B8-43e5-95BD-54CBDDF9020C}" xmlns:x14="' + MS.encode()
                                                    + b'/spreadsheetml/2009/9/main"><x14:slicerStyles defaultSlicerStyle="SlicerStyleLight1"/></ext></extLst></styleSheet>')
    x["xl/sharedStrings.xml"] = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<sst xmlns="{MAIN}" count="{len(texts)}" uniqueCount="{len(texts)}">'
                                 + "".join(f"<si>{t}</si>" for t in texts) + "</sst>").encode()
    if b"/xl/sharedStrings.xml" not in x["[Content_Types].xml"]:
        link(x, "xl/workbook.xml", "rIdStrings", REL + "/sharedStrings", "sharedStrings.xml", MS_CT + ".sharedStrings+xml")
    if chain:
        x["xl/calcChain.xml"] = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<calcChain xmlns="{MAIN}">{"".join(chain)}</calcChain>'.encode()
        link(x, "xl/workbook.xml", "rIdChain", REL + "/calcChain", "calcChain.xml", f"{MS_CT}.calcChain+xml")
    return write(p, x)


KEEP_INLINE = 'xml:space="preserve"'
MS_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml"


def link(x: dict, part: str, rid: str, kind: str, target: str, content: str = "", mode: str = "") -> None:
    """A relation from `part` to `target` (as written from the part's folder), and the target's content type."""
    folder, _, name = part.rpartition("/")
    rels = f"{folder}/_rels/{name}.rels"
    old = x.get(rels, b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>').decode()
    x[rels] = old.replace("</Relationships>", f'<Relationship Id="{rid}" Type="{kind}" Target="{target}"' + (f' TargetMode="{mode}"' if mode else "") + "/></Relationships>").encode()
    if content:
        here = [q for q in folder.split("/") if q]
        for q in target.split("/"):
            here = here[:-1] if q == ".." else [*here, q]
        x["[Content_Types].xml"] = x["[Content_Types].xml"].replace(b"</Types>", f'<Override PartName="/{"/".join(here)}" ContentType="{content}"/></Types>'.encode())


def with_r(s: str) -> str:
    """The sheet's own element knows the prefix r:."""
    return s if "xmlns:r=" in s[:s.index(">", s.index("<worksheet"))] else s.replace("<worksheet ", f'<worksheet xmlns:r="{REL}" ', 1)


def before(s: str, new: str, *tags: str) -> str:
    """`new` put in front of the first of these elements that the sheet has: the order of a sheet's elements is fixed."""
    at = min((s.find(t) for t in tags if t in s), default=s.rfind("</worksheet>"))
    return s[:at] + new + s[at:]


# ------------------------------------------------------------------------------------------------ the workbooks
def appendix() -> Workbook:
    """Appendix B with a chart, a name, a colour rule and a drop-down in place."""
    wb = AB.small()
    i, m = wb["Inputs"], wb["Model"]
    chart(m, "F2", rows=2, cols=(2, 4))
    m.conditional_formatting.add("B7:D7", CellIsRule(operator="lessThan", formula=["0"], fill=PatternFill("solid", bgColor="FF9999")))
    dv = DataValidation(type="list", formula1='"Base,High,Low"')
    dv.add("B5")
    i.add_data_validation(dv)
    wb.defined_names["net"] = DefinedName("net", attr_text="Model!$B$7:$D$7")
    m.freeze_panes, m.print_area = "B2", "A1:D7"
    m.column_dimensions["A"].width = 22
    for c in "BCD":
        m[f"{c}2"].number_format, m[f"{c}4"].font = "#,##0.0", BLUE
    for r in (2, 3, 4):
        i[f"B{r}"].number_format, i[f"B{r}"].font = "0.0%", BLUE
    return wb


def chart(ws, at: str, rows: int, cols: tuple, head: int = 1) -> None:
    ch = LineChart()
    ch.add_data(Reference(ws, min_col=cols[0] - 1, max_col=cols[1], min_row=rows), from_rows=True, titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=cols[0], max_col=cols[1], min_row=head))
    ws.add_chart(ch, at)


def mixed() -> Workbook:
    """Months, the quarters over them and the year on one tab: B to D Jan to Mar, E Q1, F to H Apr to Jun, I Q2, J the half year."""
    head = ["USD 000", "Jan 2026", "Feb 2026", "Mar 2026", "Q1 2026", "Apr 2026", "May 2026", "Jun 2026", "Q2 2026", "H1 2026"]
    wb = AB.book(Inputs=[("Input", "Value"), ("Monthly growth", .02), ("Cost share", .6)], Months=[head])
    m, months = wb["Months"], "BCDFGH"
    for r, (label, first, then) in enumerate((("Sales", 500, "={p}2*(1+Inputs!$B$2)"), ("Costs", "=-{c}2*Inputs!$B$3", "=-{c}2*Inputs!$B$3"), ("Profit", "={c}2+{c}3", "={c}2+{c}3")), 2):
        m[f"A{r}"] = label
        for k, c in enumerate(months):
            v = then if k else first
            m[f"{c}{r}"] = v.format(c=c, p=months[k - 1]) if isinstance(v, str) else v
        m[f"E{r}"], m[f"I{r}"], m[f"J{r}"] = f"=SUM(B{r}:D{r})", f"=SUM(F{r}:H{r})", f"=E{r}+I{r}"
    for r in range(1, 5):
        m[f"E{r}"].fill = m[f"I{r}"].fill = m[f"J{r}"].fill = GREY
    return wb


def monthly() -> Workbook:
    """Twelve months as real dates, six of them typed as they came in."""
    wb = AB.book(Inputs=[("Input", "Value"), ("Monthly growth", .01), ("Cost share", .55)], Months=[["EUR 000", *[dt.date(2026, k, 1) for k in range(1, 13)]]], Summary=[("Profit of the plan",)])
    m, cols = wb["Months"], [L(c) for c in range(2, 14)]
    m.append(["Sales", 210, 214, 209, 220, 226, 231, *[f"={cols[k - 1]}2*(1+Inputs!$B$2)" for k in range(6, 12)]])
    m.append(["Costs", *[f"=-{c}2*Inputs!$B$3" for c in cols]])
    m.append(["Rent", *[-12] * 12])
    m.append(["Profit", *[f"=SUM({c}2:{c}4)" for c in cols]])
    for k, c in enumerate(cols):
        m[f"{c}1"].number_format = "mmm yy"
        if k < 6:
            m[f"{c}2"].font = BLUE
    wb["Summary"]["B1"] = "=SUM(Months!B5:M5)"
    return wb


def quarterly() -> Workbook:
    """Quarters, French and Arabic-style headings are other books: this one says Q1 26A, Q2 26E."""
    heads = ["Q1 26A", "Q2 26E", "Q3 26E", "Q4 26E"]
    return AB.book(Inputs=[("Input", "Value"), ("Growth a quarter", .03), ("Margin", .25), ("Quarterly fee", -2)],
                   Model=[["GBP m", *heads], ["Revenue", 40, *[f"={p}2*(1+Inputs!$B$2)" for p in "BCD"]], ["EBITDA", *[f"={c}2*Inputs!$B$3" for c in "BCDE"]],
                          ["Fee", *["=Inputs!$B$4"] * 4], ["Cash flow", *[f"={c}3+{c}4" for c in "BCDE"]], ["Closing cash", "=100+B5", *[f"={p}6+{c}5" for p, c in ("BC", "CD", "DE")]]],
                   Summary=[("Closing cash", "=Model!E6"), ("Cash flow, all quarters", "=SUM(Model!B5:E5)")])


def down() -> Workbook:
    """Periods down the side: a line of figures for each year, the total read from another sheet."""
    wb = AB.book(Inputs=[("Input", "Value"), ("Growth", .08), ("Margin", .4)], Plan=[("Year", "Revenue", "EBITDA", "Capex", "Cash"), (2026, 60, "=B2*Inputs!$B$3", -4, "=C2+D2")],
                 Summary=[("Cash of the plan", "=SUM(Plan!E2:E5)"), ("Cash 2029", "=Plan!E5")])
    for r in (3, 4, 5):
        wb["Plan"].append((2023 + r + 1, f"=B{r - 1}*(1+Inputs!$B$2)", f"=B{r}*Inputs!$B$3", -4, f"=C{r}+D{r}"))
    return wb


def arabic() -> Workbook:
    """Right to left, Arabic labels, the years in Arabic digits as text."""
    wb = AB.book(المدخلات=[("البند", "القيمة"), ("النمو", .1), ("الهامش", .35)],
                 النموذج=[["ألف جنيه", "٢٠٢٥", "٢٠٢٦", "٢٠٢٧"], ["الإيرادات", 900, "=B2*(1+المدخلات!$B$2)", "=C2*(1+المدخلات!$B$2)"],
                          ["الربح", *[f"={c}2*المدخلات!$B$3" for c in "BCD"]]], الملخص=[("إجمالي الربح", "=SUM(النموذج!B3:D3)"), ("ربح ٢٠٢٧", "=النموذج!D3")])
    for ws in wb.worksheets:
        ws.sheet_view.rightToLeft = True
    return wb


def french() -> Workbook:
    """In French, quarters as T1 2026, a cost line and a total on its own sheet."""
    return AB.book(Hypothèses=[("Hypothèse", "Valeur"), ("Croissance", .02), ("Taux de charges", .7)],
                   Résultat=[["k€", "T1 2026", "T2 2026"], ["Chiffre d'affaires", 820, "=B2*(1+Hypothèses!$B$2)"], ["Charges", *[f"=-{c}2*Hypothèses!$B$3" for c in "BC"]],
                             ["Résultat net", *[f"={c}2+{c}3" for c in "BC"]]], Synthèse=[("Résultat cumulé", "=SUM(Résultat!B4:C4)")])


def table() -> Workbook:
    """An Excel table with a calculated column and structured references to it from another sheet."""
    wb = AB.book(Orders=[("Order", "Units", "Price", "Amount"), *[(f"R-{k}", 3 + k, 12.5, f"=B{k + 1}*C{k + 1}") for k in range(1, 7)]], Summary=[("Amount", "=SUM(Orders[Amount])"), ("Units", "=SUM(Orders[Units])")])
    wb["Orders"].add_table(Table(displayName="Orders", ref="A1:D7"))
    for r in range(2, 8):
        wb["Orders"][f"D{r}"] = "=Orders[[#This Row],[Units]]*Orders[[#This Row],[Price]]"
    return wb


def arrays() -> Workbook:
    """A multi-cell array (F2:F4) and a what-if data table (B9:B11) that reads the rate in B1."""
    wb = AB.book(S=[("Rate", .1), ("Loan", 500), ("Interest", "=B1*B2"), (), ("Units", 2, 3, 4), ("Price", 5, 6, 7), (), (None, "=B3"), (.05,), (.1,), (.15,)])
    ws = wb["S"]
    ws["F2"], ws["F3"], ws["F4"] = ArrayFormula("F2:F4", "=TRANSPOSE(B5:D5*B6:D6)"), 18, 28
    ws["B9"], ws["B10"], ws["B11"] = DataTableFormula(ref="B9:B11", dt2D=False, dtr=False, r1="B1"), 50, 75
    return wb


def merged() -> Workbook:
    """A heading merged over the periods, a merged title, merged labels on the left."""
    wb = AB.book(Plan=[("Hotel plan",), ("", "Actual", None, "Plan", None), ("USD 000", 2025, 2026, 2027, 2028), ("Rooms", 410, 430, 455, 480), ("Food", 120, 125, 130, 136),
                       ("Total", *[f"=SUM({c}4:{c}5)" for c in "BCDE"])])
    ws = wb["Plan"]
    for area in ("A1:E1", "B2:C2", "D2:E2"):
        ws.merge_cells(area)
    ws["D2"].alignment = ws["B2"].alignment = Alignment(horizontal="center")
    return wb


def hidden() -> Workbook:
    """A hidden sheet and a protected one, folded columns, a hidden column."""
    wb = AB.lender_case()
    wb["Checks"].sheet_state, wb["Summary"].protection.sheet = "hidden", True
    m = wb["Model"]
    for c in "CD":
        m.column_dimensions[c].outlineLevel, m.column_dimensions[c].hidden = 1, True
    m.column_dimensions["F"].hidden, m.column_dimensions["G"].width = True, 18
    return wb


def names() -> Workbook:
    """Names that point nowhere, a name of one sheet only, a name for a constant."""
    wb = AB.small()
    for n, to in (("gone", "#REF!"), ("old_total", "Old!$B$2"), ("tax_rate", "0.25"), ("last_net", "Model!$D$7")):
        wb.defined_names[n] = DefinedName(n, attr_text=to)
    wb["Model"].defined_names["row"] = DefinedName("row", attr_text="Model!$B$2:$D$2")
    wb["Summary"]["A3"], wb["Summary"]["B3"] = "By name", "=last_net"
    return wb


def linked() -> Workbook:
    """Formulas that read another workbook, which is gone. The link is put in by `_link`."""
    return AB.book(Model=[("USD m", 2025, 2026, 2027), ("Revenue", "=[1]Group!B2", "=[1]Group!C2", "=[1]Group!D2"), ("Costs", -40, -42, -45), ("Net", *[f"={c}2+{c}3" for c in "BCD"])],
                   Group=[("A sheet of the same name", 1, 2, 3), ("Here", 4, 5, 6)])


def _link(x: dict) -> None:
    cells = "".join(f'<cell r="{c}2"><v>{v}</v></cell>' for c, v in zip("BCD", (100, 110, 120), strict=True))
    x["xl/externalLinks/externalLink1.xml"] = (f'<externalLink xmlns="{MAIN}"><externalBook xmlns:r="{REL}" r:id="rId1"><sheetNames><sheetName val="Group"/></sheetNames><sheetDataSet>'
                                               f'<sheetData sheetId="0"><row r="2">{cells}</row></sheetData></sheetDataSet></externalBook></externalLink>').encode()
    link(x, "xl/externalLinks/externalLink1.xml", "rId1", REL + "/externalLinkPath", "Group%20plan.xlsx", mode="External")
    link(x, "xl/workbook.xml", "rIdLink", REL + "/externalLink", "externalLinks/externalLink1.xml", MS_CT + ".externalLink+xml")
    x["xl/workbook.xml"] = re.sub(rb"(</sheets>)", rb'\1<externalReferences><externalReference xmlns:r="' + REL.encode() + rb'" r:id="rIdLink"/></externalReferences>', x["xl/workbook.xml"])
    n = "xl/worksheets/sheet1.xml"
    for c, v in zip("BCD", (100, 110, 120), strict=True):
        x[n] = _result(x[n].decode(), f"{c}2", v).encode()


def settings() -> Workbook:
    """Iteration on, dates from 1904, precision as displayed."""
    wb = AB.loop_on_purpose()
    wb.epoch = openpyxl.utils.datetime.CALENDAR_MAC_1904
    wb["Cash"]["F1"], wb["Cash"]["F2"] = "As of", dt.datetime(2026, 3, 31)
    wb.calculation.fullPrecision = False
    return wb


def macros() -> Workbook:
    wb = AB.whole_number_rates()
    return wb


def _macros(x: dict) -> None:
    x["xl/vbaProject.bin"] = bytes(range(256)) * 8                          # not a real project: only its bytes matter here
    x["[Content_Types].xml"] = x["[Content_Types].xml"].replace(b"spreadsheetml.sheet.main+xml", b"MAIN").replace(
        b"application/vnd.openxmlformats-officedocument.MAIN", b"application/vnd.ms-excel.sheet.macroEnabled.main+xml")
    link(x, "xl/workbook.xml", "rIdVba", f"{MS}/2006/relationships/vbaProject", "vbaProject.bin", "application/vnd.ms-office.vbaProject")


def pivot() -> Workbook:
    """A list, and a pivot table over it on a sheet of its own. The pivot is put in by `_pivot`."""
    wb = AB.book(Sales=[("Region", "Product", "Amount"), ("North", "Bread", 10), ("South", "Bread", 20), ("North", "Cake", 30), ("South", "Cake", 40)],
                 Pivot=[("Region", "Sum of Amount"), ("North", 40), ("South", 60), ("Total", 100)], Summary=[("All sales", "=SUM(Sales!C2:C5)")])
    return wb


def _pivot(x: dict) -> None:
    pc, pt = "xl/pivotCache/pivotCacheDefinition1.xml", "xl/pivotTables/pivotTable1.xml"
    x[pc] = (f'<pivotCacheDefinition xmlns="{MAIN}" xmlns:r="{REL}" r:id="rId1" refreshOnLoad="1" recordCount="4"><cacheSource type="worksheet"><worksheetSource ref="A1:C5" sheet="Sales"/></cacheSource>'
             '<cacheFields count="3"><cacheField name="Region" numFmtId="0"><sharedItems count="2"><s v="North"/><s v="South"/></sharedItems></cacheField><cacheField name="Product" numFmtId="0">'
             '<sharedItems count="2"><s v="Bread"/><s v="Cake"/></sharedItems></cacheField><cacheField name="Amount" numFmtId="0"><sharedItems containsSemiMixedTypes="0" containsString="0" '
             'containsNumber="1" containsInteger="1" minValue="10" maxValue="40"/></cacheField></cacheFields></pivotCacheDefinition>').encode()
    x["xl/pivotCache/pivotCacheRecords1.xml"] = (f'<pivotCacheRecords xmlns="{MAIN}" count="4">' + "".join(f'<r><x v="{a}"/><x v="{b}"/><n v="{n}"/></r>' for a, b, n in ((0, 0, 10), (1, 0, 20), (0, 1, 30), (1, 1, 40)))
                                                 + "</pivotCacheRecords>").encode()
    x[pt] = (f'<pivotTableDefinition xmlns="{MAIN}" name="Regions" cacheId="1" dataCaption="Values" updatedVersion="6" createdVersion="6"><location ref="A1:B4" firstHeaderRow="1" firstDataRow="1" firstDataCol="1"/>'
             '<pivotFields count="3"><pivotField axis="axisRow" showAll="0"><items count="3"><item x="0"/><item x="1"/><item t="default"/></items></pivotField><pivotField showAll="0"/><pivotField dataField="1" showAll="0"/></pivotFields>'
             '<rowFields count="1"><field x="0"/></rowFields><rowItems count="3"><i><x/></i><i><x v="1"/></i><i t="grand"><x/></i></rowItems><colItems count="1"><i/></colItems>'
             '<dataFields count="1"><dataField name="Sum of Amount" fld="2" baseField="0" baseItem="0"/></dataFields><pivotTableStyleInfo name="PivotStyleLight16" showRowHeaders="1" showColHeaders="1"/></pivotTableDefinition>').encode()
    link(x, "xl/workbook.xml", "rIdPivot", REL + "/pivotCacheDefinition", "pivotCache/pivotCacheDefinition1.xml", MS_CT + ".pivotCacheDefinition+xml")
    link(x, pc, "rId1", REL + "/pivotCacheRecords", "pivotCacheRecords1.xml", MS_CT + ".pivotCacheRecords+xml")
    link(x, pt, "rId1", REL + "/pivotCacheDefinition", "../pivotCache/pivotCacheDefinition1.xml")
    link(x, "xl/worksheets/sheet2.xml", "rIdPivot", REL + "/pivotTable", "../pivotTables/pivotTable1.xml", MS_CT + ".pivotTable+xml")
    book_ = x["xl/workbook.xml"].decode()
    x["xl/workbook.xml"] = book_.replace("</workbook>", f'<pivotCaches><pivotCache xmlns:r="{REL}" cacheId="1" r:id="rIdPivot"/></pivotCaches></workbook>').encode()


def rich() -> Workbook:
    """A model with what openpyxl drops: a sparkline, 2010 data bars and list, a text box, a check box, a slicer, a threaded comment. Put in by `_rich`."""
    wb = AB.small()
    m, s = wb["Model"], wb["Summary"]
    chart(m, "F9", rows=2, cols=(2, 4))
    s["B1"].comment = Comment("[Threaded comment]\n\nYour version of Excel lets you read this comment.\n\nComment:\n    See the model", "tc={11111111-1111-4111-8111-111111111111}")
    t = wb.create_sheet("Orders")
    for r in (("Region", "Amount"), ("North", 5), ("South", 7), ("North", 9)):
        t.append(r)
    t.add_table(Table(displayName="Orders", ref="A1:B4"))
    return wb


X14, X15 = f"{MS}/spreadsheetml/2009/9/main", f"{MS}/spreadsheetml/2010/11/main"
XM, MC = f"{MS}/excel/2006/main", "http://schemas.openxmlformats.org/markup-compatibility/2006"
XDR, DML = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing", "http://schemas.openxmlformats.org/drawingml/2006/main"


def _rich(x: dict) -> None:
    n = "xl/worksheets/sheet2.xml"                                             # Model
    s = x[n].decode()
    s = with_r(s)
    s = before(s, '<conditionalFormatting sqref="B3:D3"><cfRule type="dataBar" priority="1"><dataBar><cfvo type="min"/><cfvo type="max"/><color rgb="FF638EC6"/></dataBar>'
               f'<extLst><ext xmlns:x14="{X14}" uri="{{B025F937-C7B1-47D3-B67F-A62EFF666E3E}}"><x14:id>{{DA7ABA51-AAAA-BBBB-0001-000000000001}}</x14:id></ext></extLst></cfRule></conditionalFormatting>',
               "<dataValidations", "<hyperlinks", "<printOptions", "<pageMargins", "<drawing")
    s = before(s, f'<legacyDrawing r:id="rIdVml"/><mc:AlternateContent xmlns:mc="{MC}"><mc:Choice xmlns:x14="{X14}" Requires="x14"><controls><mc:AlternateContent><mc:Choice Requires="x14"><control shapeId="1025" r:id="rIdCtrl" name="Check Box 1">'
               f'<controlPr defaultSize="0" autoFill="0" autoLine="0" autoPict="0"><anchor moveWithCells="1" xmlns:xdr="{XDR}"><from><xdr:col>1</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>8</xdr:row><xdr:rowOff>0</xdr:rowOff></from><to><xdr:col>3</xdr:col>'
               '<xdr:colOff>0</xdr:colOff><xdr:row>10</xdr:row><xdr:rowOff>0</xdr:rowOff></to></anchor></controlPr></control></mc:Choice></mc:AlternateContent></controls></mc:Choice></mc:AlternateContent>', "<tableParts")
    s = s.replace("</worksheet>", f'<extLst><ext xmlns:x14="{X14}" uri="{{78C0D931-6437-407D-A8EE-F0AAD7539E65}}"><x14:conditionalFormattings><x14:conditionalFormatting xmlns:xm="{XM}"><x14:cfRule type="dataBar" id="{{DA7ABA51-AAAA-BBBB-0001-000000000001}}">'
                  '<x14:dataBar minLength="0" maxLength="100"><x14:cfvo type="autoMin"/><x14:cfvo type="autoMax"/><x14:negativeFillColor rgb="FFFF0000"/><x14:axisColor rgb="FF000000"/></x14:dataBar></x14:cfRule><xm:sqref>B3:D3</xm:sqref></x14:conditionalFormatting></x14:conditionalFormattings></ext>'
                  f'<ext xmlns:x14="{X14}" uri="{{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}}"><x14:dataValidations xmlns:xm="{XM}" count="1"><x14:dataValidation type="list" allowBlank="1"><x14:formula1><xm:f>Inputs!$A$2:$A$4</xm:f></x14:formula1><xm:sqref>D9</xm:sqref></x14:dataValidation></x14:dataValidations></ext>'
                  f'<ext xmlns:x14="{X14}" uri="{{05C60535-1F16-4FD2-B633-F4F36F0B64E0}}"><x14:sparklineGroups xmlns:xm="{XM}"><x14:sparklineGroup displayEmptyCellsAs="gap"><x14:colorSeries rgb="FF376092"/><x14:sparklines><x14:sparkline><xm:f>Model!B2:D2</xm:f><xm:sqref>E2</xm:sqref></x14:sparkline>'
                  "</x14:sparklines></x14:sparklineGroup></x14:sparklineGroups></ext></extLst></worksheet>")
    x[n] = s.encode()
    link(x, n, "rIdVml", REL + "/vmlDrawing", "../drawings/vmlDrawing9.vml")
    link(x, n, "rIdCtrl", REL + "/ctrlProp", "../ctrlProps/ctrlProp1.xml", "application/vnd.ms-excel.controlproperties+xml")
    if b'Extension="vml"' not in x["[Content_Types].xml"]:
        x["[Content_Types].xml"] = re.sub(rb"(<Types[^>]*>)", rb'\1<Default Extension="vml" ContentType="application/vnd.openxmlformats-officedocument.vmlDrawing"/>', x["[Content_Types].xml"])
    x["xl/ctrlProps/ctrlProp1.xml"] = f'<formControlPr xmlns="{X14}" objectType="CheckBox" checked="Checked" fmlaLink="$D$10" lockText="1" noThreeD="1"/>'.encode()
    x["xl/drawings/vmlDrawing9.vml"] = ('<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel"><v:shapetype id="_x0000_t201" coordsize="21600,21600" o:spt="201" path="m,l,21600r21600,l21600,xe"/>'
                                        '<v:shape id="_x0000_s1025" type="#_x0000_t201" style="position:absolute;margin-left:60pt;margin-top:120pt;width:90pt;height:20pt"><v:textbox><div>Use the high case</div></v:textbox><x:ClientData ObjectType="Checkbox"><x:Anchor>1, 0, 8, 0, 3, 0, 10, 0</x:Anchor>'
                                        "<x:FmlaLink>$D$10</x:FmlaLink><x:Checked>1</x:Checked></x:ClientData></v:shape></xml>").encode()
    d = next(k for k in x if re.fullmatch(r"xl/drawings/drawing\d+\.xml", k))          # the chart's drawing gets a text box that shows a cell
    x[d] = re.sub(rb"</((?:\w+:)?)wsDr>", lambda m: (f'<xdr:twoCellAnchor xmlns:xdr="{XDR}" xmlns:a="{DML}"><xdr:from><xdr:col>3</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>7</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:to><xdr:col>5</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>10</xdr:row>'
                  '<xdr:rowOff>0</xdr:rowOff></xdr:to><xdr:sp macro="" textlink="Model!$D$7"><xdr:nvSpPr><xdr:cNvPr id="90" name="Note"/><xdr:cNvSpPr txBox="1"/></xdr:nvSpPr><xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1200000" cy="400000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr>'
                  '<xdr:txBody><a:bodyPr/><a:p><a:r><a:rPr lang="en-US"/><a:t>Net of the last year</a:t></a:r></a:p></xdr:txBody></xdr:sp><xdr:clientData/></xdr:twoCellAnchor>').encode() + m[0], x[d], count=1)
    x["xl/threadedComments/threadedComment1.xml"] = (f'<ThreadedComments xmlns="{MS}/spreadsheetml/2018/threadedcomments"><threadedComment ref="B1" dT="2026-12-01T10:00:00.00" personId="{{22222222-2222-4222-8222-222222222222}}" id="{{11111111-1111-4111-8111-111111111111}}">'
                                                     "<text>See the model</text></threadedComment></ThreadedComments>").encode()
    x["xl/persons/person.xml"] = f'<personList xmlns="{MS}/spreadsheetml/2018/threadedcomments"><person displayName="A Reader" id="{{22222222-2222-4222-8222-222222222222}}" userId="reader" providerId="None"/></personList>'.encode()
    link(x, "xl/worksheets/sheet3.xml", "rIdThread", f"{MS}/2017/10/relationships/threadedComment", "../threadedComments/threadedComment1.xml", "application/vnd.ms-excel.threadedcomments+xml")
    link(x, "xl/workbook.xml", "rIdPerson", f"{MS}/2017/10/relationships/person", "persons/person.xml", "application/vnd.ms-excel.person+xml")
    o = "xl/worksheets/sheet4.xml"                                             # Orders, with a slicer on its table
    s = x[o].decode()
    s = with_r(s)
    x[o] = s.replace("</worksheet>", f'<extLst><ext xmlns:x15="{X15}" uri="{{3A4CF648-6AED-40F4-86FF-DC5316D8AED3}}"><x14:slicerList xmlns:x14="{X14}"><x14:slicer r:id="rIdSlicer"/></x14:slicerList></ext></extLst></worksheet>').encode()
    link(x, o, "rIdSlicer", f"{MS}/2007/relationships/slicer", "../slicers/slicer1.xml", "application/vnd.ms-excel.slicer+xml")
    link(x, "xl/workbook.xml", "rIdSlicerCache", f"{MS}/2007/relationships/slicerCache", "slicerCaches/slicerCache1.xml", "application/vnd.ms-excel.slicerCache+xml")
    x["xl/slicers/slicer1.xml"] = f'<slicers xmlns="{X14}"><slicer name="Region" cache="Slicer_Region" caption="Region" rowHeight="241300"/></slicers>'.encode()
    x["xl/slicerCaches/slicerCache1.xml"] = (f'<slicerCacheDefinition xmlns="{X14}" name="Slicer_Region" sourceName="Region"><extLst><x:ext xmlns:x="{MAIN}" uri="{{2F2917AC-EB37-4324-AD4E-5DD8C200BD13}}">'
                                             f'<x15:tableSlicerCache xmlns:x15="{X15}" tableId="1" column="1"/></x:ext></extLst></slicerCacheDefinition>').encode()
    b = x["xl/workbook.xml"].decode()
    x["xl/workbook.xml"] = b.replace("</workbook>", f'<extLst><ext xmlns:x15="{X15}" uri="{{46BE6895-7355-4a93-B00E-2C351335B9C9}}"><x15:slicerCaches xmlns:x14="{X14}"><x14:slicerCache xmlns:r="{REL}" r:id="rIdSlicerCache"/></x15:slicerCaches></ext></extLst></workbook>').encode()


def export() -> Workbook:
    """What a system writes: shared formulas, inline strings, bold words in a cell, a comment, an error, true and false. Rewritten by `_export`."""
    wb = AB.book(Export=[("Account", "Debit", "Credit", "Balance"), *[(f"40{k:02d}", 100 + k, 40 + k, f"=B{k + 1}-C{k + 1}") for k in range(1, 9)], ("Total", None, None, "=SUM(D2:D9)"), ("Balanced", "=D10=480"), ("Ratio", "=B2/B20")])
    ws = wb["Export"]
    ws["F1"] = CellRichText("Closed on ", TextBlock(InlineFont(b=True), "31 March"))
    ws["B2"].comment = Comment("From the ledger", "Accounts")
    return wb


def _export(x: dict) -> None:
    s = x["xl/worksheets/sheet1.xml"].decode()
    s = s.replace("<f>B2-C2</f>", '<f t="shared" ref="D2:D9" si="0">B2-C2</f>')
    for r in range(3, 10):
        s = s.replace(f"<f>B{r}-C{r}</f>", '<f t="shared" si="0"/>')
    x["xl/worksheets/sheet1.xml"] = s.replace("<is><t>4002</t></is>", f"<is><t {KEEP_INLINE}>4002</t></is>").encode()


def _cash() -> dict:
    """The circle of `settings`, solved: closing = opening + 50 + 3% of the average of the two."""
    out, opening = {}, 100
    for c in "BCD":
        closing = (opening * 1.015 + 50) / .985
        out.update({("Cash", f"{c}4"): (opening + closing) / 2 * .03, ("Cash", f"{c}5"): closing} | ({("Cash", f"{c}2"): opening} if c != "B" else {}))
        opening = closing
    return out | {("Summary", "B1"): opening}


# the results the small calculator can't give, as Excel shows them
RESULTS = {"table": {**{("Orders", f"D{r}"): (r + 2) * 12.5 for r in range(2, 8)}, ("Summary", "B1"): 487.5, ("Summary", "B2"): 39},
           "arrays": {("S", "F2"): 10, ("S", "B9"): 25}, "settings": _cash()}


class Book(NamedTuple):
    build: object                 # () -> Workbook
    xml: object                   # what is put into its parts afterwards, or None
    cell: tuple                   # (sheet, cell, new value): a typed figure that may change
    column: tuple                 # (sheet, column) before which a new one can go in
    row: tuple                    # (sheet, row) above which a new one can go in
    roll: str = ""                # the sheet with its periods, "" when it has none to roll


BOOKS = {
    "appendix": Book(appendix, None, ("Inputs", "B2", .08), ("Model", 4), ("Model", 4), "Model"),
    "mixed": Book(mixed, None, ("Inputs", "B2", .03), ("Months", 4), ("Months", 3), "Months"),
    "monthly": Book(monthly, None, ("Inputs", "B2", .02), ("Months", 9), ("Months", 4), "Months"),
    "quarterly": Book(quarterly, None, ("Inputs", "B2", .04), ("Model", 4), ("Model", 4), "Model"),
    "down": Book(down, None, ("Inputs", "B2", .09), ("Plan", 4), ("Plan", 4), "Plan"),
    "arabic": Book(arabic, None, ("المدخلات", "B2", .12), ("النموذج", 3), ("النموذج", 3), "النموذج"),
    "french": Book(french, None, ("Hypothèses", "B2", .03), ("Résultat", 3), ("Résultat", 3), "Résultat"),
    "table": Book(table, None, ("Orders", "B3", 11), ("Orders", 3), ("Orders", 4)),
    "arrays": Book(arrays, None, ("S", "B2", 600), ("S", 5), ("S", 1)),
    "pivot": Book(pivot, _pivot, ("Sales", "C2", 11), ("Sales", 3), ("Sales", 3)),
    "merged": Book(merged, None, ("Plan", "C4", 431), ("Plan", 3), ("Plan", 5)),
    "hidden": Book(hidden, None, ("Inputs", "B2", .07), ("Model", 5), ("Model", 8), "Model"),
    "names": Book(names, None, ("Inputs", "B2", .08), ("Model", 3), ("Model", 4), "Model"),
    "linked": Book(linked, _link, ("Model", "C3", -43), ("Model", 3), ("Model", 3)),
    "settings": Book(settings, None, ("Inputs", "B3", 55), ("Cash", 3), ("Cash", 3)),
    "macros": Book(macros, _macros, ("Inputs", "B2", 7), ("Model", 3), ("Model", 3), "Model"),
    "rich": Book(rich, _rich, ("Inputs", "B2", .08), ("Model", 3), ("Model", 3), "Model"),
    "export": Book(export, _export, ("Export", "B4", 109), ("Export", 3), ("Export", 5)),
    "tracker": Book(AB.tracker, None, ("Invoices", "D5", 200), ("Invoices", 3), ("Invoices", 6)),
    "large": Book(AB.big, None, ("Inputs", "B2", None), ("Inputs", 2), ("Inputs", 2), ""),
}


def make(name: str, folder) -> Path:
    b, p = BOOKS[name], Path(folder) / f"{name}.xlsx"
    b.build().save(p)
    if b.xml is not None:
        x = parts(p)
        b.xml(x)
        write(p, x)
    if name == "macros":
        p = p.rename(p.with_suffix(".xlsm"))
    return as_excel(p, RESULTS.get(name))


def change(name: str, p) -> dict:
    """The harmless step of a book: one typed figure."""
    sheet, cell, value = BOOKS[name].cell
    if value is None:
        value = openpyxl.load_workbook(p)[sheet][cell].value * 1.1
    return {"op": "set_cell", "sheet": sheet, "cell": cell, "value": value}


# ------------------------------------------------------------------------------------------------ LibreOffice as the other hand
_UNO = '''
import json, sys, time, subprocess, uno
from com.sun.star.beans import PropertyValue
prof, exe, jobs = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
pipe = "meshpool" + str(abs(hash(prof)))
p = subprocess.Popen([exe, "-env:UserInstallation=" + prof, "--headless", "--norestore", "--accept=pipe,name=" + pipe + ";urp;"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    local = uno.getComponentContext()
    find = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
    for _ in range(80):
        try:
            ctx = find.resolve("uno:pipe,name=" + pipe + ";urp;StarOffice.ComponentContext")
            break
        except Exception:
            time.sleep(.25)
    desk = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
    def pv(k, v):
        x = PropertyValue(); x.Name = k; x.Value = v
        return x
    for src, dst, sheet, axis, at, n in jobs:
        doc = desk.loadComponentFromURL(uno.systemPathToFileUrl(src), "_blank", 0, (pv("Hidden", True),))
        if n:
            s = doc.Sheets.getByName(sheet)
            if s.isProtected():
                s.unprotect("")
            lines = s.Columns if axis == "col" else s.Rows
            (lines.insertByIndex if n > 0 else lines.removeByIndex)(at - 1, abs(n))
        doc.storeToURL(uno.systemPathToFileUrl(dst), (pv("FilterName", "Calc MS Excel 2007 XML"),))
        doc.close(True)
    try:
        desk.terminate()
    except Exception:
        pass
    p.wait(20)
finally:
    if p.poll() is None:
        p.kill()
'''
SYSTEM_PYTHON = "/usr/bin/python3"


def no_uno() -> str:
    """Why LibreOffice can't be driven from here, "" when it can."""
    if not Path(SYSTEM_PYTHON).exists() or not shutil.which("soffice"):
        return "no LibreOffice with a system Python here"
    got = subprocess.run([SYSTEM_PYTHON, "-c", "import uno"], capture_output=True, timeout=30)
    return "" if got.returncode == 0 else "the system Python has no uno module"


def by_libreoffice(*jobs) -> None:
    """Each job (src, dst, sheet, "row" or "col", at, n): `src` with n lines put in before line `at` (n < 0: taken out, 0: only saved again) by LibreOffice
    itself, saved as .xlsx. One office does twenty of them, then the next: 150 in one go ran out of time on a busy computer."""
    if len(jobs) > 20:
        for i in range(0, len(jobs), 20):
            by_libreoffice(*jobs[i:i + 20])
        return
    jobs = [(str(src), str(dst), sheet, axis, at, n) for src, dst, sheet, axis, at, n in jobs]
    prof = (Path(jobs[0][1]).parent / "office").as_uri()
    got = subprocess.run([SYSTEM_PYTHON, "-c", _UNO, prof, shutil.which("soffice"), json.dumps(jobs)], capture_output=True, text=True, timeout=85)
    missing = [Path(j[1]).name for j in jobs if not Path(j[1]).exists()]
    assert not missing, (missing, got.stderr[-800:])


def snapshot(p) -> dict:
    """What a workbook says and where it points: cells, names, charts, colour rules, drop-downs, tables, merges, print areas, panes, filters."""
    from meshpool_harness import xl_refs as XR
    wb = openpyxl.load_workbook(p)
    out = {"cells": formulas(p), "names": {k: d.attr_text for k, d in wb.defined_names.items()}, "charts": sorted(r.f for _, _, c in XR._all_charts(wb) for r in XR._chart_refs(c))}
    for ws in wb.worksheets:
        out[ws.title] = {"names": {k: d.attr_text for k, d in ws.defined_names.items()}, "print": str(ws.print_area or ""), "titles": (ws.print_title_rows, ws.print_title_cols),
                         "panes": str(ws.freeze_panes), "filter": ws.auto_filter.ref, "merged": sorted(map(str, ws.merged_cells.ranges)), "state": ws.sheet_state,
                         "colours": sorted((str(cf.sqref), str(r.type), str(r.formula)) for cf in ws.conditional_formatting for r in cf.rules),
                         "lists": sorted((str(d.sqref), str(d.formula1)) for d in ws.data_validations.dataValidation),
                         "tables": {t.displayName: (t.ref, [c.name for c in t.tableColumns]) for t in ws.tables.values()}}
    return out


def widths(p, title: str) -> dict[int, tuple]:
    """{column number: (width, hidden, outline level)} of a sheet, read from its XML, so columns written as one group count one by one."""
    out = {}
    for m in re.findall(r"<col\b[^>]*>", sheet_xml(p, title)):
        a = dict(re.findall(r'(\w+)="([^"]*)"', m))
        for c in range(int(a["min"]), min(int(a["max"]), 60) + 1):
            out[c] = (round(float(a["width"]), 2) if "width" in a else None, a.get("hidden") in ("1", "true"), int(a.get("outlineLevel", 0)))
    return out


# ------------------------------------------------------------------------------------------------ the tool
def edit(p, *steps, **kw) -> str:
    """The steps done in the file itself, all of them; the reply."""
    from meshpool_harness.agent import office_mcp_server as OM
    msg, err = OM.edit_office_file(str(p), list(steps), in_place=True, **kw)
    assert not err and "Not done" not in msg, msg
    return msg


def refused(p, *steps) -> str:
    """The whole call is refused: an error in one plain sentence, the file the same bytes, nothing new beside it. The reply."""
    from meshpool_harness.agent import office_mcp_server as OM
    was, beside = Path(p).read_bytes(), sorted(Path(p).parent.iterdir())
    msg, err = OM.edit_office_file(str(p), list(steps), in_place=True)
    assert Path(p).read_bytes() == was and sorted(Path(p).parent.iterdir()) == beside, f"the file was changed: {msg}"
    assert err, msg
    assert not re.search(r"Traceback|openpyxl|unknown op|Error\b|invalid literal|must be between|NoneType|object has no", msg), f"not in plain words: {msg}"
    return msg


def shown(p, sheet: str, cell: str):
    """What the cell shows: typed, or the result stored in the file, else worked out here."""
    v = openpyxl.load_workbook(p, data_only=True)[sheet][cell].value
    return v if v is not None else worked_out(p).get((sheet, cell))


def names_cell(msg: str, sheet: str, cell: str) -> bool:
    """The reply names this cell, with or without the quotes a sheet's name may need: on its own, or in a range that holds it."""
    from openpyxl.utils.cell import coordinate_from_string, range_boundaries
    col, row = coordinate_from_string(cell)
    c = openpyxl.utils.column_index_from_string(col)
    for m in re.finditer(re.escape(sheet) + r"'?!\$?([A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?(?:, [A-Z]{1,3}\d+(?::[A-Z]{1,3}\d+)?(?!!))*)", msg):
        for piece in m.group(1).replace("$", "").split(", "):
            c0, r0, c1, r1 = range_boundaries(piece)
            if c0 <= c <= c1 and r0 <= row <= r1:
                return True
    return False
