"""Small, tested helpers so model-written workbook code stays consistent.

Conventions (financial-model standard): inputs in blue font on a light yellow fill, formulas in black,
links to other sheets in green; Inputs / Calc / Outputs sheets; named ranges for key assumptions.
"""
from __future__ import annotations

import re
import warnings

from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName

from engines.forge.axis_ids import sheet_side
from . import given as G
from . import look


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


FONT = "Calibri"
INPUT_FONT = Font(name=FONT, color="0000FF")
INPUT_FILL = PatternFill("solid", fgColor="FFF7D6")
CALC_FONT = Font(name=FONT, color="000000")
LINK_FONT = Font(name=FONT, color="007A33")
HEADER_FONT = Font(name=FONT, bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="1B2333")
TITLE_FONT = Font(name=FONT, bold=True, size=14)
TOTAL_BORDER = Border(top=Side(style="thin"))
FMT = {"usd": '$#,##0;($#,##0);"-"', "usd2": '$#,##0.00;($#,##0.00)', "pct": '0.0%', "int": '#,##0;(#,##0)',
       "x": '0.0"x";(0.0"x")', "num": '#,##0.0;(#,##0.0)',
       # names a model reaches for by analogy with the ones above
       "num0": '#,##0;(#,##0)', "num2": '#,##0.00;(#,##0.00)', "pct2": '0.00%', "usd0": '$#,##0;($#,##0);"-"',
       "text": "@", "date": "yyyy-mm-dd", "general": "General"}
_TOKEN = re.compile(r"^[A-Za-z]+\d*$")


def fmt_code(fmt: str) -> str:
    """The Excel number format for a token (usd, num2, pct, ...) or a format string given as is. An unknown bare word
    is refused: written as a format code, "num3" made Excel show every amount as a date (it reads the m as month)."""
    f = str(fmt)
    if f in FMT or f.lower() in FMT:
        return FMT.get(f) or FMT[f.lower()]
    if _TOKEN.match(f) and f.lower() != "general" and not re.fullmatch(r"[ymdhsYMDHS]+", f):   # yyyy, mmm: real codes
        raise ValueError(f"unknown number format {f!r}: use one of {', '.join(FMT)} or an Excel format string "
                         "such as '#,##0.00'")
    return f


class _Book(Workbook):
    """A workbook that sets each sheet up for printing when saved: landscape, one page wide, as many pages long as
    it needs. Without it a model printed as 74 pages with sheets split across them."""

    def save(self, filename):
        for ws in self.worksheets:
            ps = ws.page_setup
            ps.orientation = ps.orientation or "landscape"
            if not ws.sheet_properties.pageSetUpPr or not ws.sheet_properties.pageSetUpPr.fitToPage:
                ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
                ps.fitToWidth, ps.fitToHeight = 1, 0
            ws.print_options.horizontalCentered = True
            if ws.freeze_panes and not ws.print_title_rows:          # header rows repeat on every page
                row = int(_re.sub(r"\D", "", ws.freeze_panes) or 1) - 1
                if row >= 1:
                    ws.print_title_rows = f"1:{row}"
            for ch in ws._charts:                                    # openpyxl leaves "is this axis deleted" unsaid,
                for axis in (getattr(ch, "x_axis", None), getattr(ch, "y_axis", None)):   # and Excel then hides both
                    if axis is not None and axis.delete is None:     # axes: a chart with no months and no amounts
                        axis.delete = False
                _quiet_grid(ch)
                sheet_side(ch)                                       # a loss is drawn as a loss
            _show_labels(ws)
            _wrap_lines(ws)
        for ws in self.chartsheets:
            for ch in ws._charts:
                sheet_side(ch)
        look.finish(self)
        try:                                                      # File > Info: the user, not "openpyxl"
            from engines.forge.docmeta import set_workbook
            set_workbook(self)
        except Exception as _e:  # noqa: BLE001 - properties never fail a save
            swallowed(_e, "engines.sheets.builder._Book.save")
        return super().save(filename)


LINE_MAX = 130                                                        # characters across a printed landscape page
LINE_H = 15                                                           # points a line of text takes


def _copy(alignment, **new):
    from copy import copy
    al = copy(alignment)
    for k, v in new.items():
        setattr(al, k, v)
    return al


def _taller(ws, row: int, chars: int, across: float) -> None:
    lines = -(-chars * 1.1 // max(1.0, across))                       # words do not break: a tenth is lost at the edge
    dim = ws.row_dimensions[row]
    dim.height = max(dim.height or 0, LINE_H * lines)


def _text_len(v) -> int:
    """The characters a cell shows as text: a text formula shows its quoted parts and a figure in each gap."""
    if not isinstance(v, str):
        return 0
    if not v.startswith("="):
        return len(v)
    if not re.match(r'="[^"]', v) or '"&' not in v:
        return 0
    return sum(len(x) for x in re.findall(r'"([^"]*)"', v) if not re.fullmatch(r"[#,0.%x$]*", x))


def _wrap_lines(ws) -> None:
    """A sentence longer than the table under it ("Answer: over the forecast the business generates ...") wraps across
    the table's width. It ran on one line far to the right, and to fit the page Excel printed the whole tab in tiny type."""
    from openpyxl.utils import get_column_letter as gcl
    if ws.max_row > 400:                                              # a long run of data, not a page
        return
    used = [sum(ws.cell(row=r, column=c).value is not None for r in range(1, ws.max_row + 1))
            for c in range(1, min(ws.max_column, 40) + 1)]
    cols = [c for c, n in enumerate(used, 1) if n >= 3]
    if not cols:
        return
    width = lambda c: ws.column_dimensions[gcl(c)].width or 13        # noqa: E731
    taken = {(r, c) for m in ws.merged_cells.ranges for r in range(m.min_row, m.max_row + 1)
             for c in range(m.min_col, m.max_col + 1)}
    for row in list(ws.iter_rows(max_col=3)):
        for cell in row:
            n = _text_len(cell.value)
            if n < 40 or cell.alignment.wrap_text or (cell.row, cell.column) in taken:
                continue
            if any(ws.cell(row=cell.row, column=c).value is not None for c in range(cell.column + 1, ws.max_column + 1)):
                continue
            last, across = cell.column, width(cell.column)
            room = LINE_MAX - sum(width(c) for c in range(1, cell.column))
            while last < cols[-1] and across + width(last + 1) <= room:
                last += 1
                across += width(last)
            if n <= across:
                continue
            if last > cell.column:
                ws.merge_cells(start_row=cell.row, end_row=cell.row, start_column=cell.column, end_column=last)
            cell.alignment = _copy(cell.alignment, wrap_text=True, vertical="top")
            _taller(ws, cell.row, n, across)


def _quiet_grid(ch) -> None:
    """Thin light grid lines behind a chart: a chart that says nothing about them gets black ones in some programs."""
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties
    for axis in (getattr(ch, "x_axis", None), getattr(ch, "y_axis", None)):
        grid = getattr(axis, "majorGridlines", None)
        if grid is not None and grid.spPr is None:
            grid.spPr = GraphicalProperties(ln=LineProperties(solidFill="D9D9D9", w=6350))


LABEL_MAX = 60                                                        # characters: a longer label keeps its column


def _show_labels(ws) -> None:
    """Column A wide enough for its labels: a label is cut at the edge of its cell when the cell beside it is filled
    ("Capital alloc", "Regular dividend per share, first forecast year ("). Only ever widened."""
    need = 0
    for row in ws.iter_rows(min_col=1, max_col=2):
        a, b = row[0], row[1] if len(row) > 1 else None
        if (isinstance(a.value, str) and not a.value.startswith("=") and b is not None and b.value is not None
                and not a.alignment.wrap_text):
            need = max(need, min(LABEL_MAX, len(a.value)))
            if len(a.value) > max(LABEL_MAX, ws.column_dimensions["A"].width or 0):      # the rest goes on a second
                a.alignment = _copy(a.alignment, wrap_text=True, vertical="top")        # line, never under column B
                _taller(ws, a.row, len(a.value), LABEL_MAX)
    dim = ws.column_dimensions["A"]
    if need and need + 2 > (dim.width or 0):
        dim.width = need + 2


def _q(title: str) -> str:
    """A sheet title quoted for a formula or defined name: 'Bob''s Inputs'."""
    return "'" + str(title).replace("'", "''") + "'"


_BAD_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")


def check_sheet_title(name: str) -> str:
    """Excel's limits: 1-31 characters, none of [ ] : * ? / \\. LibreOffice truncates longer names on recalc and
    Excel repairs the file, so refuse them here."""
    if not name or len(name) > 31 or _BAD_SHEET_CHARS.search(name) or name.startswith("'") or name.endswith("'"):
        raise ValueError(f"invalid sheet name {name!r}: use 1-31 characters, none of [ ] : * ? / \\ , and no "
                         "leading or trailing apostrophe")
    return name


def new_workbook(sheets=("Inputs", "Calc", "Outputs")) -> Workbook:
    for _n in sheets:
        check_sheet_title(_n)
    wb = _Book()
    wb.active.title = sheets[0]
    for s in sheets[1:]:
        wb.create_sheet(s)
    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = False
    return wb


def table_workbook(sheet: str = "Data") -> Workbook:
    """A workbook for a list, a table or a simple summary: one sheet, which is the one the file opens on."""
    wb = new_workbook((check_sheet_title(sheet),))
    wb.active = 0
    return wb


_TOTALS = {"sum": "SUM", "count": "COUNTA", "average": "AVERAGE", "mean": "AVERAGE", "min": "MIN", "max": "MAX"}


def _plain_value(v):
    """A value a cell can hold: numpy numbers as Python ones, a time without its zone (Excel has none)."""
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        v = v.item()
    return v.replace(tzinfo=None) if getattr(v, "tzinfo", None) is not None else v


def table(ws, rows, columns=None, formats=None, total=None, row: int = 1, total_label: str = "Total") -> dict:
    """Write a whole table in one step: the header in `row`, then every data row. `rows` is a pandas DataFrame (read
    the input once with pandas) or a list of row lists with `columns`. It writes rows with ws.append, never cell by
    cell, so 50,000 rows take seconds. formats: {column label: fmt}. total: {column label: "sum" | "count" |
    "average" | "min" | "max"} adds one total row of live formulas under the data. The header is frozen and
    filtered. Returns {"first": first data row, "last": last data row, "cols": {label: letter}, "total_row": n}."""
    if hasattr(rows, "columns") and hasattr(rows, "itertuples"):          # a pandas DataFrame
        columns = [str(c) for c in rows.columns] if columns is None else list(columns)
        df = rows.astype(object).where(rows.notna(), None)
        data = df.values.tolist()
    else:
        data = [list(r) for r in rows or []]
    data = [[_plain_value(v) for v in r] for r in data]
    columns = list(columns or [])
    if not columns:
        raise ValueError("table() needs the column labels (columns=[...]) or a DataFrame")
    header(ws, row, columns)
    ws._current_row = row                                                 # append writes from the next row
    for r in data:
        ws.append(r)
    first, last = row + 1, row + len(data)
    cols = {lab: get_column_letter(i) for i, lab in enumerate(columns, 1)}
    formats = dict(formats or {})
    for i, lab in enumerate(columns):                                     # dates nobody gave a format: the day alone
        if lab not in formats and (day := look.date_format([r[i] for r in data if i < len(r)])):
            formats[lab] = day
    for lab, fmt in formats.items():
        if lab not in cols:
            raise ValueError(f"formats: no column {lab!r} (columns are {columns})")
        code, k = fmt_code(fmt), columns.index(lab) + 1
        for (c,) in ws.iter_rows(min_row=first, max_row=max(first, last), min_col=k, max_col=k):
            c.number_format = code
    total_row = None
    if total:
        total_row = last + 1
        ws.cell(total_row, 1, total_label).font = Font(name=FONT, bold=True)
        for lab, how in total.items():
            if lab not in cols:
                raise ValueError(f"total: no column {lab!r} (columns are {columns})")
            fn = _TOTALS.get(str(how).lower())
            if not fn:
                raise ValueError(f"total: {how!r} is not one of {', '.join(_TOTALS)}")
            L = cols[lab]
            fmt = (formats or {}).get(lab) if fn != "COUNTA" else "int"
            c = formula(ws, f"{L}{total_row}", f"={fn}({L}{first}:{L}{max(first, last)})", fmt, total=True)
            if L == "A":                                                  # the word stays with the figure: Total (4)
                word = str(total_label).replace('"', "'")
                code = c.number_format if c.number_format != "General" else "#,##0"
                c.number_format = (f'"{word} ("#,##0")"' if fn == "COUNTA" else
                                   ";".join(f'"{word} "{sec}' for sec in code.split(";")))
                c.alignment = Alignment(horizontal="right" if look.is_arabic(word) else "left")
        for i in range(1, len(columns) + 1):                              # one line across the whole table
            ws.cell(total_row, i).border = TOTAL_BORDER
    freeze(ws, f"A{row + 1}")
    ws.auto_filter.ref = f"A{row}:{get_column_letter(len(columns))}{max(row + 1, last)}"
    look.lay_out(ws, row, columns, data, summed=set(total or ()))
    ws.sheet_view.showGridLines = True
    return {"first": first, "last": last, "cols": cols, "total_row": total_row}


def title(ws, text, row=1):
    ws.cell(row=row, column=1, value=text).font = TITLE_FONT


def header(ws, row, labels, col=1):
    for i, lab in enumerate(labels):
        c = ws.cell(row=row, column=col + i, value=lab)
        c.font, c.fill = HEADER_FONT, HEADER_FILL
        c.alignment = Alignment(horizontal="center" if i else "left")     # settled over its values when saved
        look.headers_at(ws)[(row, col + i)] = c.alignment.horizontal


def input_cell(ws, ref, value, fmt=None, name=None):
    """Write a typed input, style it as an input, and optionally create a workbook-level named range."""
    c = ws[ref]
    c.value = value
    c.font, c.fill = INPUT_FONT, INPUT_FILL
    if fmt:
        c.number_format = fmt_code(fmt)
    if name:
        define_name(ws.parent, name, f"{_q(ws.title)}!${c.column_letter}${c.row}")
    return c


_VALID_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")
_CELLREF_NAME = re.compile(r"^(?:[A-Za-z]{1,3}\d+|[Rr]\d*[Cc]\d*|[Rr]|[Cc])$")


def define_name(wb, name: str, attr_text: str):
    """Workbook-level named range (replaces an existing one with the same name)."""
    if not _VALID_NAME.match(name or "") or _CELLREF_NAME.match(name):
        raise ValueError(f"invalid defined name {name!r}: use letters, digits, underscores and dots, starting with "
                         "a letter or underscore, and not looking like a cell reference (Q1, TAX2, R1C1)")
    dn = DefinedName(name, attr_text=attr_text)
    try:
        wb.defined_names[name] = dn
    except TypeError:
        wb.defined_names.append(dn)


def freeze(ws, ref):
    """Freeze panes at ref. Resets first: openpyxl stacks a new set of pane selections on every assignment, and
    Office rejects the duplicates (X0)."""
    from openpyxl.worksheet.views import Selection
    ws.freeze_panes = None
    ws.sheet_view.selection = [Selection()]
    ws.freeze_panes = ref


def formula(ws, ref, expr, fmt=None, link=False, total=False):
    c = ws[ref]
    c.value = expr if expr.startswith("=") else "=" + expr
    c.font = LINK_FONT if link else CALC_FONT
    if fmt:
        c.number_format = fmt_code(fmt)
    if total:
        c.border = TOTAL_BORDER
        c.font = Font(name=FONT, bold=True, color=c.font.color.rgb if c.font.color else "000000")
    return c


def widths(ws, mapping=None, default=14, first=34):
    labels = [str(ws.cell(r, 1).value) for r in range(1, ws.max_row + 1) if ws.cell(r, 2).value is not None
              and isinstance(ws.cell(r, 1).value, str) and (r, 1) not in look.headers_at(ws)]
    figures = any(isinstance(ws.cell(r, 1).value, (int, float)) for r in range(1, ws.max_row + 1))
    ws.column_dimensions["A"].width = default if figures and not labels else first       # numbers 1, 2, 3 need no 34
    for i in range(2, ws.max_column + 1):
        heads = [len(str(ws.cell(r, c).value or "")) for r, c in look.headers_at(ws) if c == i]
        ws.column_dimensions[get_column_letter(i)].width = max(default, min(look.HEAD_W, max(heads, default=0) + 2))
    for k, v in (mapping or {}).items():
        ws.column_dimensions[k].width = v


def chart(ws, kind, data_ref, cats_ref, anchor, title_text="", y_fmt=None, height=7.5, width=15):
    """data_ref/cats_ref: (min_col, min_row, max_col, max_row) on ws; data includes the header row."""
    ch = {"bar": BarChart, "line": LineChart, "pie": PieChart}[kind]()
    if kind == "bar":
        ch.type = "col"
        ch.gapWidth = 60
    ch.title = title_text or None
    ch.height, ch.width = height, width
    data = Reference(ws, min_col=data_ref[0], min_row=data_ref[1], max_col=data_ref[2], max_row=data_ref[3])
    cats = Reference(ws, min_col=cats_ref[0], min_row=cats_ref[1], max_col=cats_ref[2], max_row=cats_ref[3])
    ch.add_data(data, titles_from_data=True)
    ch.set_categories(cats)
    if kind != "pie" and data_ref[0] == data_ref[2]:
        ch.legend = None                                                  # one series: the title says what it is
    ch._mp_bars = kind == "bar"
    if y_fmt and kind != "pie":
        ch.y_axis.numFmt = fmt_code(y_fmt)
    sheet_side(ch)
    ws.add_chart(ch, anchor)
    return ch


# --------------------------------------------------------------------------- banker-style workbook structure
TAB_ORDER = ["Cover", "Inputs", "Calc", "Outputs", "Checks"]
TAB_COLORS = {"Cover": "1B2333", "Inputs": "F2C200", "Calc": "8A93A3", "Outputs": "2557D6", "Checks": "157347"}
SECTION_FONT = Font(name=FONT, bold=True, color="1B2333", size=11)
SECTION_FILL = PatternFill("solid", fgColor="E7ECF5")


COVER = {"by": "Prepared by", "date": "Date", "tab": "Tab", "what": "What it contains", "legend": "Legend",
         "colours": ("Input (change me)", "Formula", "Link to another tab"),
         "tabs": {"Inputs": "All assumptions and raw data. Blue cells are the only cells to change.",
                  "Calc": "Calculations. Formulas only; no typed numbers.",
                  "Model": "The statements and schedules, worked out from the inputs.",
                  "Outputs": "Summary tables and charts for review.",
                  "Checks": "Error checks. All must show OK before the file is shared."},
         "checks": ("Checks", "Check", "Difference", "Status")}
COVER_AR = {"by": "إعداد", "date": "التاريخ", "tab": "الورقة", "what": "المحتوى", "legend": "دليل الألوان",
            "colours": ("مدخل (يمكن تغييره)", "معادلة", "رابط إلى ورقة أخرى"),
            "tabs": {"Inputs": "كل الافتراضات والبيانات. الخلايا الزرقاء هي وحدها التي تُغيَّر.",
                     "Calc": "الحسابات. معادلات فقط دون أرقام مكتوبة.",
                     "Model": "القوائم والجداول محسوبة من المدخلات.",
                     "Outputs": "جداول الملخص والرسوم البيانية للمراجعة.",
                     "Checks": "اختبارات الأخطاء. يجب أن تظهر كلها OK قبل مشاركة الملف."},
            "checks": ("الاختبارات", "الاختبار", "الفرق", "الحالة")}


def banker_workbook(title_text: str, purpose: str, author: str = "", date: str = "",
                    middle=("Inputs", "Calc", "Outputs")) -> Workbook:
    """Cover -> Inputs -> Calc -> Outputs -> Checks, colored tabs, gridlines off, frozen headers, cover with tab map."""
    sheets = ["Cover", *middle, "Checks"]
    wb = new_workbook(tuple(sheets))
    for ws in wb.worksheets:
        ws.sheet_properties.tabColor = TAB_COLORS.get(ws.title, "8A93A3")
        ws.freeze_panes = "B4" if ws.title not in ("Cover", "Checks") else None
    words = COVER_AR if look.is_arabic(title_text) or look.is_arabic(purpose) else COVER
    if words is COVER_AR:
        wb._mp_arabic = True                                              # every tab reads from the right
    c = wb["Cover"]
    c["B2"] = title_text
    c["B2"].font = Font(name=FONT, bold=True, size=18, color="1B2333")
    c["B3"] = purpose
    c["B3"].font = Font(name=FONT, size=11, color="5B6577")
    c["B5"], c["C5"] = words["by"], author
    c["B6"], c["C6"] = words["date"], date
    c["B8"] = words["tab"]
    c["C8"] = words["what"]
    for cell in (c["B8"], c["C8"]):
        cell.font, cell.fill = HEADER_FONT, HEADER_FILL
    for i, s in enumerate(sheets[1:], start=9):
        c.cell(row=i, column=2, value=s).hyperlink = f"#{_q(s)}!A1"
        c.cell(row=i, column=2).font = Font(name=FONT, color="2557D6", underline="single")
        c.cell(row=i, column=3, value=words["tabs"].get(s, ""))
    r = 9 + len(sheets)
    c.cell(row=r + 1, column=2, value=words["legend"]).font = Font(name=FONT, bold=True)
    leg = list(zip(words["colours"], (INPUT_FONT, CALC_FONT, LINK_FONT), (INPUT_FILL, None, None)))
    for k, (lab, f, fill) in enumerate(leg, start=r + 2):
        cell = c.cell(row=k, column=2, value=lab)
        cell.font = f
        if fill:
            cell.fill = fill
    c.column_dimensions["A"].width = 3
    c.column_dimensions["B"].width = 24
    c.column_dimensions["C"].width = 70
    ch = wb["Checks"]
    title(ch, words["checks"][0])
    header(ch, 3, words["checks"][1:])
    return wb


def section(ws, row, text, ncols=6):
    """Shaded section band, e.g. 'Revenue build'."""
    for col in range(1, ncols + 1):
        ws.cell(row=row, column=col).fill = SECTION_FILL
    ws.cell(row=row, column=1, value=text).font = SECTION_FONT


_BARE_REF = re.compile(r"^(\$?[A-Za-z]{1,3}\$?\d+(:\$?[A-Za-z]{1,3}\$?\d+)?|\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}|"
                       r"\$?\d+:\$?\d+)$")


def qualify_refs(expr: str, sheet: str | None) -> tuple[str, list[str]]:
    """(formula, bare refs). Every cell reference in expr without a sheet name (B12, B10:G10, $C$4) gets sheet's
    name in front when sheet is given; names, functions and already-qualified references are left alone."""
    from openpyxl.formula.tokenizer import Token, Tokenizer, TokenizerError
    expr = expr if expr.startswith("=") else "=" + expr
    try:
        tok = Tokenizer(expr)
    except TokenizerError:                     # not parseable here: left as written; the workbook QA still reads it
        return expr, []
    bare = []
    for t in tok.items:
        if t.type == Token.OPERAND and t.subtype == Token.RANGE and "!" not in t.value and _BARE_REF.match(t.value):
            bare.append(t.value)
            if sheet:
                t.value = f"{_q(sheet)}!{t.value}"
    return tok.render(), bare


def add_check(wb, label: str, diff_formula: str, tol: float = 0.01, sheet: str | None = None):
    """Append a check row: difference formula must be ~0. Status shows OK / ERROR. Returns the status cell ref.

    The formula is written on the Checks tab, so a reference without a sheet name (=B12-SUM(B10:G10)) would point at
    the Checks tab's own empty cells and the check would always show OK. Name the tab holding the figures: either in
    the formula (='Budget'!B12-SUM('Budget'!B10:G10)) or with sheet="Budget", which puts it in front of every bare
    reference. A bare reference without sheet= is refused."""
    ch = wb["Checks"]
    if sheet is not None and sheet not in wb.sheetnames:
        raise ValueError(f"add_check({label!r}): no sheet named {sheet!r}; sheets are {wb.sheetnames}")
    diff_formula, bare = qualify_refs(diff_formula, sheet)
    if bare and sheet is None:
        raise ValueError(
            f"add_check({label!r}): {', '.join(bare)} in {diff_formula} has no sheet name, so on the Checks tab it "
            "would read the Checks tab's own empty cells and the check would show OK without checking anything. "
            f"Name the tab that holds the figures: B.add_check(wb, {label!r}, {diff_formula!r}, sheet='<tab>'), or "
            "write the sheet into each reference, e.g. ='Budget'!B12-SUM('Budget'!B10:G10).")
    if "check_tolerance" not in wb.defined_names:          # the tolerance is a labelled input, not a typed literal
        ch["H3"] = "Tolerance"
        ch["H3"].font = Font(name=FONT, bold=True)
        input_cell(ch, "I3", tol, "num", name="check_tolerance")
    r = max(4, max((c.row for c in ch["A"] if c.value is not None), default=3) + 1)
    ch.cell(row=r, column=1, value=label)
    formula(ch, f"B{r}", diff_formula if diff_formula.startswith("=") else "=" + diff_formula, "num", link=True)
    stored = ch["I3"].value
    if isinstance(stored, (int, float)) and abs(float(stored) - tol) > 1e-12:
        # a check with its own tolerance: kept in a labelled input beside the row, not silently dropped
        input_cell(ch, f"D{r}", tol, "num")
        formula(ch, f"C{r}", f'=IF(ABS(B{r})<=D{r},"OK","ERROR")')
    else:
        formula(ch, f"C{r}", f'=IF(ABS(B{r})<=check_tolerance,"OK","ERROR")')
    ch["E3"] = "All checks (arithmetic)"
    ch["E3"].font = Font(name=FONT, bold=True)
    # ISERROR too: COUNTIF does not count error values, so a #DIV/0! check read "All checks OK"
    formula(ch, "F3", f'=IF(SUMPRODUCT(--ISERROR(C4:C{r}))+COUNTIF(C4:C{r},"ERROR")=0,"OK","ERROR")')
    # judgement checks (REVIEW) are not arithmetic errors, but an "OK" beside them read as a contradiction: count them here
    # (never "": an empty result reads back as an uncalculated formula, and the app then says LibreOffice failed)
    formula(ch, "G3", f'=IF(COUNTIF(C4:C{r},"REVIEW")>0,COUNTIF(C4:C{r},"REVIEW")&" to review (judgement, not arithmetic)","none to review")')
    for col, wide in (("E", 24), ("G", 38)):              # the summary beside the checks is read whole too
        ch.column_dimensions[col].width = max(wide, ch.column_dimensions[col].width or 0)
    if "MasterCheck" not in wb.defined_names:
        define_name(wb, "MasterCheck", "'Checks'!$F$3")
    return f"Checks!C{r}"


# --------------------------------------------------------------------------- finance kit (investment-bank standard)
# Every block below writes live formulas only. Typed numbers live in blue input cells: the assumption book on Inputs
# (value, source, evidence/rationale, low, high) and the peer/deal rows of the comps and precedents tables (each row
# with its own Source). Results are exposed as workbook names so other tabs (football field, checks) can link to them.
import re as _re  # noqa: E402

from openpyxl.formula.tokenizer import Token as _Token, Tokenizer as _Tokenizer  # noqa: E402

BOOK_COLS = ["Assumption", "Value", "Source", "Evidence / rationale", "Low", "High"]


def disc_exp(t: str, w: str, wt: str, mid: str, n: str, year_end: bool = False) -> str:
    """The discount exponent of year t when the rate moves from w (year 1) to wt (year n), linear in log terms:
    ln(1 + w_k) = a + D (k - 1) / (n - 1), a = ln(1 + w), D = ln(1 + wt) - a. Mid-year: years before t at their full
    rate, year t for (1 - mid / 2). year_end: the end of year t (an exit price). With wt = w it is (t - mid / 2) a.
    A closed form, so the reverse DCF's solvers can use it inside one formula."""
    a, d, n1 = f"LN(1+{w})", f"(LN(1+{wt})-LN(1+{w}))", f"MAX(1,{n}-1)"
    if year_end:
        return f"(({t})*{a}+{d}*({t})*(({t})-1)/(2*{n1}))"
    return f"((({t})-1)*{a}+{d}*(({t})-1)*(({t})-2)/(2*{n1})+(1-{mid}/2)*({a}+{d}*(({t})-1)/{n1}))"


def _abs(ws, coord: str) -> str:
    col, row = _re.match(r"([A-Z]+)(\d+)", coord.replace("$", "")).groups()
    return f"{_q(ws.title)}!${col}${row}"


def _name_sheet(wb, name: str):
    for k, dn in wb.defined_names.items():
        if k.lower() == name.lower():
            dest = str(dn.attr_text)
            return dest.rpartition("!")[0].strip("'").replace("''", "'") if "!" in dest else None
    return None


def _crosses(ws, expr: str) -> bool:
    """True when the formula reads another sheet (directly or through a defined name): styled as a link (green)."""
    try:
        toks = _Tokenizer(expr).items
    except Exception:
        return "!" in expr
    for t in toks:
        if t.type == _Token.OPERAND and t.subtype == _Token.RANGE:
            v = t.value
            if "!" in v:
                if v.rpartition("!")[0].strip("'").replace("''", "'") != ws.title:
                    return True
            else:
                sh = _name_sheet(ws.parent, v)
                if sh and sh != ws.title:
                    return True
    return False


def _f(ws, coord, expr, fmt=None, total=False):
    expr = expr if expr.startswith("=") else "=" + expr
    return formula(ws, coord, expr, fmt, link=_crosses(ws, expr), total=total)


def model_constant(wb, name: str, label: str, value, fmt=None) -> str:
    """A definitional constant (e.g. the quartile point 25%), kept visible, blue and named on the Checks tab next to
    the check tolerance, so formulas never carry magic numbers. Returns the name."""
    if name in wb.defined_names:
        return name
    ch = wb["Checks"] if "Checks" in wb.sheetnames else wb.create_sheet("Checks")
    r = 4
    while ch.cell(row=r, column=8).value is not None:
        r += 1
    ch.cell(row=r, column=8, value=label)
    input_cell(ch, f"I{r}", value, fmt, name=name)
    ch.column_dimensions["H"].width = max(ch.column_dimensions["H"].width or 0, 28)
    return name


class AssumptionBook:
    """Inputs tab as an assumption book: Assumption | Value | Source | Evidence / rationale | Low | High.
    book.add(...) writes the blue value cell (the same cell input_cell would), names it, and names the range ends
    <name>_low / <name>_high so sensitivities and the football field can use them."""

    def __init__(self, ws, row: int = 3):
        self.ws, self.header_row = ws, row
        header(ws, row, BOOK_COLS)
        self.row = row + 1
        for col, w in zip("ABCDEF", (38, 14, 34, 52, 12, 12)):
            ws.column_dimensions[col].width = w

    def section(self, text: str):
        section(self.ws, self.row, text, len(BOOK_COLS))
        self.row += 1

    def add(self, label: str, value, fmt=None, name=None, source: str = "", rationale: str = "",
            low=None, high=None) -> str:
        ws, r = self.ws, self.row
        ws.cell(row=r, column=1, value=label)
        input_cell(ws, f"B{r}", value, fmt, name=name)
        ws.cell(row=r, column=3, value=source or None)
        ws.cell(row=r, column=4, value=rationale or None).alignment = Alignment(wrap_text=True, vertical="top")
        for col, v, suffix in (("E", low, "_low"), ("F", high, "_high")):
            if v is not None:
                input_cell(ws, f"{col}{r}", v, fmt, name=f"{name}{suffix}" if name else None)
        self.row += 1
        return name or _abs(ws, f"B{r}")

    def link(self, label: str, expr: str, fmt=None, name=None, source: str = "", rationale: str = "") -> str:
        """A value that is a formula over other inputs or the Historicals tab (e.g. an opening balance), named."""
        ws, r = self.ws, self.row
        ws.cell(row=r, column=1, value=label)
        _f(ws, f"B{r}", expr, fmt)
        if name:
            define_name(ws.parent, name, _abs(ws, f"B{r}"))
        ws.cell(row=r, column=3, value=source or None)
        ws.cell(row=r, column=4, value=rationale or None).alignment = Alignment(wrap_text=True, vertical="top")
        self.row += 1
        return name or _abs(ws, f"B{r}")


    def scenarios(self, cases: list[dict], switch: str = "scenario", default: int = 1) -> str:
        """Base / bull / bear on inputs already in the book, behind one switch, without touching the formulas that
        read them: each input's name moves to <name>_base and <name> becomes CHOOSE(switch, base, bull, bear).
        cases: [{"name", "label", "bull", "bear", "fmt", "source", "rationale"}]. Returns the switch name."""
        wb = self.ws.parent
        self.section("Scenarios: one switch picks the case for every judgement driver below (1 base, 2 bull, 3 bear)")
        if switch not in wb.defined_names:
            self.add("Scenario selected (1 = base, 2 = bull, 3 = bear)", default, "int", switch, "Scenario switch",
                     "Base is the researched case; bull and bear are the ends of each driver's researched range.")
        for c in cases:
            nm = c["name"]
            if nm not in wb.defined_names:
                continue
            dest = str(wb.defined_names[nm].attr_text)
            del wb.defined_names[nm]
            define_name(wb, f"{nm}_base", dest)
            fmt = c.get("fmt")
            self.add(f"{c['label']}: bull case", c["bull"], fmt, f"{nm}_bull", c.get("source") or "Research range",
                     c.get("rationale") or "The favourable end of the researched range.")
            self.add(f"{c['label']}: bear case", c["bear"], fmt, f"{nm}_bear", c.get("source") or "Research range",
                     c.get("rationale") or "The unfavourable end of the researched range.")
            self.link(f"{c['label']}: selected case", f"=CHOOSE({switch},{nm}_base,{nm}_bull,{nm}_bear)", fmt, nm,
                      "Scenario switch", "The case the switch picks; every formula reads this cell.")
        return switch


def assumption_book(ws, row: int = 3) -> AssumptionBook:
    return AssumptionBook(ws, row)


STAT_ROWS = [("mean", "Mean", "AVERAGE({rng})"), ("median", "Median", "MEDIAN({rng})"),
             ("p25", "25th percentile", "PERCENTILE({rng},pctl_low)"),
             ("p75", "75th percentile", "PERCENTILE({rng},pctl_high)")]

COMPS_INPUTS = [("price", "Share price ($)", "usd2"), ("shares", "Diluted shares (m)", "num"),
                ("debt", "Total debt ($m)", "usd"), ("cash", "Cash ($m)", "usd"),
                ("revenue", "Revenue LTM ($m)", "usd"), ("ebitda", "EBITDA LTM ($m)", "usd")]
COMPS_CALCS = [("equity", "Equity value ($m)",
                'IF({price}="","Enter price",IF(OR({price}<=0,{shares}<=0),"NM",{price}*{shares}))', "usd"),
               ("ev", "Enterprise value ($m)", 'IF(ISNUMBER({equity}),{equity}+{debt}-{cash},"NM")', "usd"),
               ("ev_rev", "EV / Revenue LTM (x)", 'IF(OR(NOT(ISNUMBER({ev})),{revenue}<=0),"NM",IF({ev}<=0,"NM",{ev}/{revenue}))', "x"),
               ("ev_ebitda", "EV / EBITDA LTM (x)", 'IF(OR(NOT(ISNUMBER({ev})),{ebitda}<=0),"NM",IF({ev}<=0,"NM",{ev}/{ebitda}))', "x"),
               ("margin", "EBITDA margin (%)", 'IF({revenue}<=0,"NM",{ebitda}/{revenue})', "pct")]
PRECEDENT_TEXT = [("date", "Announced"), ("acquirer", "Acquirer"), ("name", "Target"), ("consideration", "Consideration")]
PRECEDENT_INPUTS = [("ev", "Enterprise value ($m)", "usd"), ("revenue", "Target revenue LTM ($m)", "usd"),
                    ("ebitda", "Target EBITDA LTM ($m)", "usd"), ("offer", "Offer price ($/share)", "usd2"),
                    ("unaffected", "Unaffected price ($/share)", "usd2")]
PRECEDENT_CALCS = [("ev_rev", "EV / Revenue LTM (x)", 'IF(OR({revenue}<=0,{ev}<=0),"NM",{ev}/{revenue})', "x"),
                   ("ev_ebitda", "EV / EBITDA LTM (x)", 'IF(OR({ebitda}<=0,{ev}<=0),"NM",{ev}/{ebitda})', "x"),
                   ("premium", "Premium to unaffected (%)", 'IF({unaffected}<=0,"NM",{offer}/{unaffected}-1)', "pct")]


# ----------------------------------------------------------------------- what each block reads (given.py names the rest)
_DRIVER = dict.fromkeys(("key", "label", "fmt", "start", "growth", "step", "formula"))
_BRIDGE = ("other_claims", "minorities", "preferred", "leases", "pensions", "other_ncl", "investments")
_TAIL = _BRIDGE + ("size_premium", "tax_shield", "rf_terminal", "crp_fade", "ds_fade", "show_ronic", "ronic_spread",
                   "nci_share", "stub", "div_stub", "exit_step")
_ROW = ("source", "comments", "ccy", "price_date", "price_src", "notes", "ebit_code", "illustrative", "regional", "lacks",
        "ticker")                                                      # beside the columns: what peers.py puts on a row
_PROFILE = ("sector", "stage", "context", "drivers_traceable", "positive_ebitda", "n_peers", "peer_comparability",
            "n_precedents", "precedent_comparability", "precedents_recent", "distinct_segments", "sponsor_relevant",
            "pays_dividends", "reliable_asset_values", "tv_share", "drivers_sourced")


def _tells_unused(reads):
    """The block names every line of its arguments that it takes up nowhere: in its result ("open_points"), on the Cover
    and as a warning a script prints. "growht" for "growth" used to leave a driver flat without a word (30 Dec 2026).
    reads(arguments): the same arguments with the names the block knows, and pairs of which only the first counts."""
    from functools import wraps
    from inspect import signature

    def deco(block):
        sig = signature(block)

        @wraps(block)
        def run(*args, **kw):
            out = block(*args, **kw)
            a = sig.bind(*args, **kw)
            a.apply_defaults()
            a = a.arguments
            known, either = reads(a)
            points = G.not_used({k: a[k] for k in known}, known, {}, {})
            for rows in either:
                for d in rows:
                    points += [f"Not used: {drop} of {d.get('label') or d.get('key') or d.get('name')} ({G._shown(d[drop])}). "
                               f"The row has a {keep} too, and that is used."
                               for keep, drop in (("formula", "growth"), ("formula", "step"), ("growth", "step"),
                                                  ("cogs", "gross_margin")) if d.get(keep) and d.get(drop)]
            G.tell(a["ws"].parent, points)
            for p in points:
                warnings.warn(f"{block.__name__}: {p}", stacklevel=2)
            out["open_points"] = points
            return out
        return run
    return deco


def _peer_reads(a, text, inputs) -> tuple:
    cols = [k for k, *_ in (a["text"] or text)] + [k for k, *_ in (a["inputs"] or inputs)]
    return {("peers" if "peers" in a else "deals"): [dict.fromkeys((*cols, *_ROW))]}, []


def _peer_table(ws, row, items, text_cols, input_cols, calc_cols, stat_keys, title_text, prefix) -> dict:
    wb = ws.parent
    model_constant(wb, "pctl_low", "Lower quartile point (%)", 0.25, "pct")
    model_constant(wb, "pctl_high", "Upper quartile point (%)", 0.75, "pct")
    keys = [k for k, _ in text_cols] + [k for k, _, _ in input_cols] + [k for k, _, _, _ in calc_cols]
    if len(set(keys)) != len(keys):
        raise ValueError(f"duplicate column keys in {keys}")
    col = {k: get_column_letter(i + 1) for i, k in enumerate(keys)}
    src_col = len(keys) + 1
    fmts = {k: f for k, _, f in input_cols} | {k: f for k, _, _, f in calc_cols}
    for k in stat_keys:
        if k not in col:
            raise ValueError(f"stat column {k} is not a column")
    section(ws, row, title_text, src_col)
    hdr = row + 1
    header(ws, hdr, [lab for _, lab in text_cols] + [lab for _, lab, _ in input_cols]
           + [lab for _, lab, _, _ in calc_cols] + ["Source"])
    r = first = hdr + 1
    from openpyxl.comments import Comment
    for it in items:
        # a peer that reports in another currency shows plain numbers: a dollar sign on euros would be wrong
        other = str(it.get("ccy") or "USD").upper() != "USD"
        plain = {"usd": "num0", "usd2": "num2"}
        for k, _ in text_cols:
            ws[f"{col[k]}{r}"] = it.get(k, "")
        for k, _, f in input_cols:
            input_cell(ws, f"{col[k]}{r}", it.get(k), plain.get(f, f) if other else f)
        for k, _, expr, f in calc_cols:
            try:
                e = _re.sub(r"\{(\w+)\}", lambda m: f"{col[m.group(1)]}{r}", expr)
            except KeyError as ex:
                raise ValueError(f"calc {k}: unknown column {ex}") from None
            _f(ws, f"{col[k]}{r}", e, plain.get(f, f) if other and f in plain else f)
        for k, txt in (it.get("comments") or {}).items():          # how a figure was got, on the cell itself
            if k in col and txt:
                cm = Comment(str(txt), "meshpool")
                cm.width, cm.height = 320, 110
                ws[f"{col[k]}{r}"].comment = cm
        ws.cell(row=r, column=src_col, value=it.get("source") or None)
        r += 1
    last = r - 1
    stats = {}
    for j, (sk, lab, fn) in enumerate(STAT_ROWS):
        ws.cell(row=r, column=1, value=lab).font = Font(name=FONT, bold=True)
        for k in stat_keys:
            c = _f(ws, f"{col[k]}{r}", f'=IFERROR({fn.format(rng=f"{col[k]}{first}:{col[k]}{last}")},"NM")', fmts[k])
            if j == 0:
                c.border = TOTAL_BORDER
            nm = f"{prefix}{k}_{sk}"
            define_name(wb, nm, _abs(ws, f"{col[k]}{r}"))
            stats.setdefault(k, {})[sk] = nm
        r += 1
    if ws.freeze_panes is None:
        ws.freeze_panes = f"B{hdr + 1}"
    for i in range(1, src_col + 1):
        L = get_column_letter(i)
        ws.column_dimensions[L].width = max(ws.column_dimensions[L].width or 0, 28 if i in (1, src_col) else 15)
    return {"header_row": hdr, "first_row": first, "last_row": last, "cols": col, "stats": stats, "next_row": r + 1}


@_tells_unused(lambda a: _peer_reads(a, [("name", "")], COMPS_INPUTS))
def comps_table(ws, row, peers, inputs=None, calcs=None, stats=None, title_text="Trading comparables",
                prefix="comps_", text=None) -> dict:
    """Peers x metrics. peers: [{"name": "Peer A", "source": "10-K FY25 p.45; price 2026-11-12", "price": 41.2,
    "shares": 120, "debt": 800, "cash": 150, "revenue": 2400, "ebitda": 410}, ...]. Raw numbers are blue inputs on
    the row; equity value, EV and multiples are formulas (EV/EBITDA shows "NM" when EBITDA <= 0 and is left out of
    the statistics). Mean, median, 25th and 75th percentile rows for every multiple/margin column; each is a name
    such as comps_ev_ebitda_median. Override inputs [(key, label, fmt)] / calcs [(key, label, "{a}/{b}", fmt)] and
    the text columns (text=[("name", "Company"), ("ccy", "Reports in")]). A peer's "comments" {column key: text} become
    cell comments; its "ccy" other than USD shows its numbers without a dollar sign. An empty price shows
    "Enter price" and the multiples NM until one is typed."""
    calcs = calcs or COMPS_CALCS
    stats = stats or [k for k, _, _, f in calcs if f in ("x", "pct")]
    return _peer_table(ws, row, peers, text or [("name", "Company")], inputs or COMPS_INPUTS, calcs, stats, title_text,
                       prefix)


@_tells_unused(lambda a: _peer_reads(a, PRECEDENT_TEXT, PRECEDENT_INPUTS))
def precedents_table(ws, row, deals, inputs=None, calcs=None, stats=None, text=None,
                     title_text="Precedent transactions", prefix="prec_") -> dict:
    """Deals with multiples paid and premiums. deals: [{"date": "2025-03-14", "acquirer": "...", "name": "Target",
    "consideration": "Cash", "ev": 5200, "revenue": 1300, "ebitda": 260, "offer": 48.0, "unaffected": 36.5,
    "source": "Merger proxy DEFM14A, p.31"}]. Names: prec_ev_ebitda_median, prec_premium_p75, ..."""
    calcs = calcs or PRECEDENT_CALCS
    stats = stats or [k for k, _, _, f in calcs if f in ("x", "pct")]
    return _peer_table(ws, row, deals, text or PRECEDENT_TEXT, inputs or PRECEDENT_INPUTS, calcs, stats, title_text,
                       prefix)


DCF_NAMES = {"rf": "risk_free", "beta_u": "beta_unlevered", "erp": "equity_risk_premium", "kd": "cost_of_debt",
             "tax": "tax_rate", "debt_weight": "debt_weight", "g": "terminal_growth", "exit_multiple": "exit_multiple",
             "da_pct": "da_pct", "capex_pct": "capex_pct", "nwc_pct": "nwc_pct", "revenue_base": "revenue_base",
             "mid_year": "mid_year", "debt": "total_debt", "cash": "cash", "shares": "diluted_shares",
             "wacc_step": "wacc_step", "g_step": "g_step", "other_claims": None, "size_premium": None}



def _drop_undefined_exit(N: dict, wb) -> dict:
    """The exit-multiple method is built only when the workbook defines its multiple (a named input, or a cell
    reference given in names=): it prices the business at a market multiple rather than valuing its cash flows, so it
    is left out unless the request asked for it (owner, Dec 2026)."""
    v = N.get("exit_multiple")
    if v and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", str(v)) and str(v).lower() not in _names_in(wb):
        N["exit_multiple"] = None
    return N


@_tells_unused(lambda a: ({"names": dict.fromkeys((*DCF_NAMES, *_TAIL, "tax_start", "nwc_end")), "drivers": [_DRIVER]},
                          [a["drivers"]]))
def dcf_block(ws, row, years, drivers, revenue=None, margin="ebitda_margin", names=None, prefix="dcf_",
              title_text="DCF", capex=None) -> dict:
    """Driver-based unlevered DCF, every number linked to named inputs (put them in the assumption book first).

    years: ["2027E", ...] (ints become "2027E"). drivers: revenue drivers, one row each:
      {"key": "mw", "label": "Active capacity (MW)", "start": "mw_start", "growth": "mw_growth", "fmt": "num"}
      ("start" is the FIRST FORECAST year's value, not the last actual as in three_statement: growth applies from
      the second forecast year; "step": name for additive change; no growth/step = flat), or {"key", "label", "formula": "={a}*{b}"} with
      {key} = same year and {key@prev} = prior year.
    revenue: expression over driver keys, e.g. "{mw}*{util}*{price_per_mw}" (default: product of all drivers).
    margin: EBITDA margin input name, or (start_name, end_name) for a linear ramp to steady state.
    capex: None (capex / revenue is the capex_pct input every year), or (start_name, end_name) for a linear ramp.
    names: override the input names in DCF_NAMES (rf, beta_u, erp, kd, tax, debt_weight, g, exit_multiple, da_pct,
      capex_pct, nwc_pct, revenue_base = last actual revenue, mid_year = 1 for mid-year discounting / 0 for year-end,
      debt, cash, shares, wacc_step, g_step; optional other_claims (minorities, preferred), size_premium).
    Writes: forecast (revenue -> EBITDA -> D&A, tax, capex, working capital as negatives -> unlevered FCF, discount
    factor, PV), WACC build-up (relevered beta, CAPM), terminal value by Gordon growth with the exit-multiple
    cross-check, EV -> equity -> value per share, a 5x5 WACC x g grid of value per share, and a check that the
    grid centre equals the base case. Names: <prefix>wacc, ev, ev_exit, tv_share, equity, per_share, per_share_exit."""
    N = _drop_undefined_exit({**DCF_NAMES, **(names or {})}, ws.parent)
    labels = [y if isinstance(y, str) else f"{y}E" for y in years]
    if len(labels) < 2:
        raise ValueError("dcf_block needs at least two forecast years")
    cols = [get_column_letter(2 + i) for i in range(len(labels))]
    F0, L = cols[0], cols[-1]
    width = max(len(labels) + 1, 6)
    P = lambda k: f"{prefix}{k}"  # noqa: E731
    rows: dict[str, int] = {}
    r = row
    section(ws, r, f"{title_text}: unlevered free cash flow forecast", width)
    hdr = r + 1
    header(ws, hdr, ["Line item"] + labels)
    r = hdr + 1

    def sub(expr, i):
        def rep(m):
            k, prev = m.group(1), m.group(2)
            if k not in rows:
                raise ValueError(f"dcf_block: unknown row {{{k}}} in {expr}")
            if prev and i == 0:
                raise ValueError(f"dcf_block: {{{k}@prev}} in {expr!r} has no prior column in the first forecast "
                                 "year; give the driver a start value (growth/step) instead of a formula with @prev")
            return f"{cols[i - 1] if prev else cols[i]}{rows[k]}"
        return _re.sub(r"\{(\w+)(@prev)?\}", rep, expr)

    def line(key, label, first, nxt=None, fmt="usd", total=False):
        nonlocal r
        rows[key] = r
        ws.cell(row=r, column=1, value=label)
        for i, c in enumerate(cols):
            e = first if i == 0 or nxt is None else nxt
            _f(ws, f"{c}{r}", sub(e, i), fmt, total=total)
        r += 1

    def nm(x):
        return x[1:] if x.startswith("=") else x

    rows["t"] = r                                                  # period counter: reads the header width
    ws.cell(row=r, column=1, value="Period (years)")
    for c in cols:
        _f(ws, f"{c}{r}", f"=COLUMNS(${F0}${hdr}:{c}${hdr})", "int")
    r += 1
    for d in drivers:
        k, lab, fmt = d["key"], d.get("label", d["key"]), d.get("fmt", "num")
        if "formula" in d:
            line(k, lab, d["formula"], None, fmt)
            continue
        start = "=" + nm(d["start"])
        if d.get("growth"):
            nxt = f"={{{k}@prev}}*(1+{nm(d['growth'])})"
        elif d.get("step"):
            nxt = f"={{{k}@prev}}+{nm(d['step'])}"
        else:
            nxt = f"={{{k}@prev}}"
        line(k, lab, start, nxt, fmt)
    rev = revenue or "*".join(f"{{{d['key']}}}" for d in drivers)
    line("revenue", "Revenue ($m)", "=" + nm(rev), None, "usd", total=True)
    rb = N["revenue_base"]
    line("growth", "Revenue growth (%)", f"=IF({rb}=0,0,{{revenue}}/{rb}-1)",
         "=IF({revenue@prev}=0,0,{revenue}/{revenue@prev}-1)", "pct")
    if isinstance(margin, (tuple, list)):
        a, b = margin
        tr = f"${F0}${rows['t']}:${L}${rows['t']}"
        line("margin", "EBITDA margin (%)", f"={a}+({b}-{a})*({{t}}-1)/MAX(1,COUNT({tr})-1)", None, "pct")
    else:
        line("margin", "EBITDA margin (%)", f"={nm(margin)}", None, "pct")
    line("ebitda", "EBITDA ($m)", "={revenue}*{margin}", None, "usd", total=True)
    line("da", "Depreciation and amortisation ($m, negative)", f"=-{{revenue}}*{N['da_pct']}")
    line("ebit", "EBIT ($m)", "={ebitda}+{da}")
    if N.get("tax_start"):                  # the effective rate today, moving to the marginal rate by the last year
        tr = f"${F0}${rows['t']}:${L}${rows['t']}"
        ts = N["tax_start"]
        line("tax_rate", "Tax rate on EBIT (%): effective, moving to the marginal rate",
             f"={ts}+({N['tax']}-{ts})*({{t}}-1)/MAX(1,COUNT({tr})-1)", None, "pct")
        line("tax", "Tax on EBIT ($m, negative; none on losses)", "=-MAX(0,{ebit})*{tax_rate}")
    else:
        line("tax", "Tax on EBIT ($m, negative; none on losses)", f"=-MAX(0,{{ebit}})*{N['tax']}")
    if isinstance(capex, (tuple, list)):
        a, b = capex
        tr = f"${F0}${rows['t']}:${L}${rows['t']}"
        line("capex_pct", "Capex / revenue (%)", f"={a}+({b}-{a})*({{t}}-1)/MAX(1,COUNT({tr})-1)", None, "pct")
        line("capex", "Capex ($m, negative)", "=-{revenue}*{capex_pct}")
    else:
        line("capex", "Capex ($m, negative)", f"=-{{revenue}}*{N['capex_pct']}")
    if N.get("nwc_end"):                    # the level moves in a straight line from today's to the long-run one
        tr = f"${F0}${rows['t']}:${L}${rows['t']}"
        # reached by the year before the last, so the last year is a steady state: min(t, n - 1) as arithmetic
        lv = lambda t: (f"({N['nwc_pct']}+({N['nwc_end']}-{N['nwc_pct']})*((({t})+COUNT({tr})-1)-ABS(({t})-COUNT({tr})+1))"  # noqa: E731
                        f"/2/MAX(1,COUNT({tr})-1))")
        line("nwc_lvl", "Working capital / revenue (%): today's level, moving to the long-run level", "=" + lv("{t}"),
             None, "pct")
        line("nwc", "Investment in working capital ($m, negative)", f"=-({{revenue}}*{{nwc_lvl}}-{rb}*{N['nwc_pct']})",
             "=-({revenue}*{nwc_lvl}-{revenue@prev}*{nwc_lvl@prev})")
    else:
        line("nwc", "Investment in working capital ($m, negative)", f"=-({{revenue}}-{rb})*{N['nwc_pct']}",
         f"=-({{revenue}}-{{revenue@prev}})*{N['nwc_pct']}")
    line("fcf", "Unlevered free cash flow ($m)", "={ebitda}+{tax}+{capex}+{nwc}", None, "usd", total=True)
    line("dp", "Discount period (years from the last year end, mid-year convention)",
         f"={{t}}-{N['mid_year']}/2", None, "num")
    if N.get("rf_terminal"):               # the rate moves from today's to the long-run one with inflation, year by year
        tr = f"${F0}${rows['t']}:${L}${rows['t']}"
        n_ = f"COUNT({tr})"
        line("wacc_y", "WACC of the year (%): today's, moving to the terminal WACC by the last year",
             f"=EXP(LN(1+{P('wacc')})+(LN(1+{P('wacc_t')})-LN(1+{P('wacc')}))*({{t}}-1)/MAX(1,{n_}-1))-1", None, "pct")
        line("df", "Discount factor (x): each year at its own rate",
             "=EXP(-" + disc_exp("{t}", P("wacc"), P("wacc_t"), N["mid_year"], n_) + ")", None, "0.0000;(0.0000)")
    else:
        line("df", "Discount factor (x)", f"=1/(1+{P('wacc')})^{{dp}}", None, "0.0000;(0.0000)")
    line("pv", "PV of free cash flow ($m)", "={fcf}*{df}")
    if N.get("exit_step") is None and "exit_step" in _names_in(ws.parent):
        N["exit_step"] = "exit_step"           # a named exit step adds the WACC x exit multiple grid (MD rubric M17)
    return _dcf_tail(ws, r, hdr, rows, cols, N, prefix, width, title_text, extra_grid=bool(N.get("exit_step")))


BRIDGE_ITEMS = [("other_claims", "Less: minorities and preferred ($m)", -1),
                ("minorities", "Less: minority interest ($m)", -1), ("preferred", "Less: preferred equity ($m)", -1),
                ("leases", "Less: lease liabilities ($m)", -1), ("pensions", "Less: unfunded pensions ($m)", -1),
                ("other_ncl", "Less: other non-current liabilities ($m)", -1),
                ("investments", "Plus: equity investments and other non-operating assets ($m)", 1)]


def _dcf_tail(ws, r, hdr, rows, cols, N, prefix, width, title_text, extra_grid=False) -> dict:
    """WACC build-up, terminal value (Gordon + exit multiple), EV -> equity bridge and sensitivity grids, shared by
    dcf_block and dcf_from_statements. rows must hold t, ebitda, fcf, dp, pv (forecast columns cols)."""
    wb = ws.parent
    F0, L = cols[0], cols[-1]
    P = lambda k: f"{prefix}{k}"  # noqa: E731

    def single(key, label, expr, fmt="usd", total=False, name=None):
        nonlocal r
        rows[key] = r
        ws.cell(row=r, column=1, value=label)
        _f(ws, f"B{r}", expr, fmt, total=total)
        if name:
            define_name(wb, P(name), _abs(ws, f"B{r}"))
        r += 1
        return f"B{rows[key]}"

    r += 1
    section(ws, r, "WACC build-up", width)
    r += 1
    rf = single("rf", "Risk-free rate (%)", f"={N['rf']}", "pct")
    bu = single("beta_u", "Unlevered beta (peer median, x)", f"={N['beta_u']}", "0.00;(0.00)")
    dw = single("dw", "Target debt / total capital (%)", f"={N['debt_weight']}", "pct")
    TS = N.get("tax_shield") or N["tax"]   # the rate interest saves: the corporate rate (a profit share is not deductible)
    bl = single("beta_l", "Relevered beta (x)", f"={bu}*(1+(1-{TS})*{dw}/(1-{dw}))", "0.00;(0.00)")
    erp = single("erp", "Equity risk premium (%)", f"={N['erp']}", "pct")
    ke_expr = f"={rf}+{bl}*{erp}" + (f"+{N['size_premium']}" if N.get("size_premium") else "")
    ke = single("ke", "Cost of equity (%)", ke_expr, "pct", name="ke")
    kd = single("kd", "Pre-tax cost of debt (%)", f"={N['kd']}", "pct")
    kdat = single("kd_at", "After-tax cost of debt (%)", f"={kd}*(1-{TS})", "pct")
    single("wacc", "WACC (%)", f"=(1-{dw})*{ke}+{dw}*{kdat}", "pct", total=True, name="wacc")
    TW = P("wacc")                                # the rate the terminal value is capitalised at
    if N.get("rf_terminal"):                      # two stages: the forecast at today's rate, perpetuity at the long-run one
        rft = single("rf_t", "Terminal risk-free rate (%, long-run inflation)", f"={N['rf_terminal']}", "pct")
        if N.get("crp_fade"):                     # the country premium fades too: on equity, and its default spread on debt
            cf = single("crp_f", "Country risk premium fade by perpetuity, on equity (%)", f"={N['crp_fade']}", "pct")
            df = single("ds_f", "Default spread fade by perpetuity, on debt (%)", f"={N.get('ds_fade') or 0}", "pct")
            single("wacc_t", "Terminal WACC (%): WACC less the risk-free step-down on equity and on debt after tax, "
                   "less the country risk premium's fade on equity and the default spread's on debt",
                   f"={P('wacc')}-((1-{dw})+{dw}*(1-{TS}))*({rf}-{rft})-(1-{dw})*{cf}-{dw}*(1-{TS})*{df}", "pct",
                   total=True, name="wacc_t")
        else:
            single("wacc_t", "Terminal WACC (%): WACC less the risk-free step-down on equity and on debt after tax",
                   f"={P('wacc')}-((1-{dw})+{dw}*(1-{TS}))*({rf}-{rft})", "pct", total=True, name="wacc_t")
        TW = P("wacc_t")

    r += 1
    section(ws, r, "Terminal value and enterprise value", width)
    r += 1
    g = single("g", "Terminal growth rate (%)", f"={N['g']}", "pct")
    if N.get("show_ronic") and all(k in rows for k in ("ebitda", "tax", "capex", "revenue")):
        # the perpetuity's cash flow: the last year with working capital tied up at terminal growth (equal to the
        # last year's own when growth has faded to it; right also when it has not)
        fcfn = single("fcf_n", "Final-year free cash flow at terminal growth ($m): working capital grows at g",
                      f"={L}{rows['ebitda']}+{L}{rows['tax']}+{L}{rows['capex']}"
                      f"-{N.get('nwc_end') or N['nwc_pct']}*{L}{rows['revenue']}*{N['g']}/(1+{N['g']})")
    else:
        fcfn = single("fcf_n", "Final-year free cash flow ($m)", f"={L}{rows['fcf']}")
    tn = single("t_n", "Final discount period (years, end of year)", f"={L}{rows['t']}", "num")
    # the Gordon value continues the forecast's cash flow timing, so it is discounted with the final year's discount
    # period (N - 0.5 under the mid-year convention); an exit multiple is a price at year end and stays at N
    tng = single("t_n_gordon", "Gordon terminal value discount period (years, final-year convention)",
                 f"={L}{rows['dp']}", "num")
    VD = bool(N.get("ronic_spread")) and "ebit" in rows and "tax" in rows   # value driver: NOPAT x (1 - g / RONIC)
    if VD:
        ron = single("ronic", "Return on new capital in perpetuity (%): terminal WACC plus the spread",
                     f"={TW}+{N['ronic_spread']}", "pct", name="ronic")
        nopn = single("nopat_n", "Final-year NOPAT ($m): EBIT less tax on EBIT", f"={L}{rows['ebit']}+{L}{rows['tax']}")
        single("reinv_t", "Terminal reinvestment rate (% of NOPAT): growth / return on new capital",
               f"=IF({ron}<=0,NA(),{g}/{ron})", "pct")
        tv = single("tv", "Terminal value, value driver ($m): NOPAT next year x (1 - g / RONIC) / (WACC - g)",
                    f"=IF({TW}<={g},NA(),{nopn}*(1+{g})*(1-{g}/{ron})/({TW}-{g}))")
    else:
        if N.get("show_ronic") and all(k in rows for k in ("ebit", "tax", "capex", "da", "nwc")):
            # the terminal value continues the last year's own economics: what it reinvests out of NOPAT, and the
            # return on new capital that growth implies (g / reinvestment rate). Below the WACC, growth destroys value.
            nopn = single("nopat_n", "Final-year NOPAT ($m): EBIT less tax on EBIT", f"={L}{rows['ebit']}+{L}{rows['tax']}")
            rr = single("reinv_t", "Terminal reinvestment rate (% of NOPAT): net capex plus working capital at g",
                        f'=IF({nopn}<=0,"n/a",({nopn}-{fcfn})/{nopn})', "pct")
            single("ronic", "Implied return on new capital in perpetuity (%): terminal growth / reinvestment rate",
                   f'=IF(OR(NOT(ISNUMBER({rr})),N({rr})<=0,{g}<=0),"n/a",{g}/{rr})', "pct", name="ronic")
        tv = single("tv", "Terminal value, Gordon growth ($m; #N/A unless growth is below WACC)",
                    f"=IF({TW}<={g},NA(),{fcfn}*(1+{g})/({TW}-{g}))")
    PATH = TW != P("wacc") and "df" in rows
    nn = f"COUNT({F0}{rows['t']}:{L}{rows['t']})"
    if PATH:                                     # discounted with the last year's own factor (the same convention)
        pvtv = single("pv_tv", "PV of terminal value ($m)", f"={tv}*{L}{rows['df']}")
    else:
        pvtv = single("pv_tv", "PV of terminal value ($m)", f"={tv}/(1+{P('wacc')})^{tng}")
    spv = single("sum_pv", "Sum of PV of free cash flow ($m)", f"=SUM({F0}{rows['pv']}:{L}{rows['pv']})")
    ev = single("ev", "Enterprise value ($m)", f"={spv}+{pvtv}", total=True, name="ev")
    single("tv_share", "Terminal value share of EV (%)", f"=IF({ev}=0,0,{pvtv}/{ev})", "pct", name="tv_share")
    ebn = single("ebitda_n", "Final-year EBITDA ($m)", f"={L}{rows['ebitda']}")
    # named: the market check reads it, and a named exit multiple input may point here (scanned.py)
    single("impl_mult", "Implied exit multiple from Gordon value (x)", f'=IF({ebn}<=0,"NM",{tv}/{ebn})', "x",
           name="impl_mult")
    XM = bool(N.get("exit_multiple"))     # the exit-multiple method only when asked for (owner, Dec 2026): it prices
    evx = None                            # the business at a market multiple, it does not value its cash flows
    if XM:
        em = single("exit_mult", "Exit multiple (EV / EBITDA, x)", f"={N['exit_multiple']}", "x")
        tvx = single("tv_exit", "Terminal value, exit multiple ($m)", f"={ebn}*{em}")
        t_cell = f"{L}{rows['t']}"
        evx = single("ev_exit", "Enterprise value, exit multiple ($m)",
                     f"={spv}+{tvx}*EXP(-{disc_exp(t_cell, P('wacc'), TW, N['mid_year'], nn, True)})" if PATH
                     else f"={spv}+{tvx}/(1+{P('wacc')})^{tn}",
                     name="ev_exit")
        if VD:   # TVx (W - g) = N (1 + g)(1 - g / R): the smaller root of (N/R) g^2 - (TVx + N (1 - 1/R)) g + TVx W - N = 0
            qa_, qb_, qc_ = f"({nopn}/{ron})", f"(-({tvx}+{nopn}*(1-1/{ron})))", f"({tvx}*{TW}-{nopn})"
            single("impl_g", "Implied growth from exit-multiple value (%, at the same return on new capital)",
                   f'=IFERROR(IF({N["ronic_spread"]}=0,{tvx}*{TW}/{nopn}-1,'
                   f'(-{qb_}-SQRT({qb_}^2-4*{qa_}*{qc_}))/(2*{qa_})),"NM")', "pct")
        else:
            single("impl_g", "Implied growth from exit-multiple value (%)",
                   f'=IF({tvx}+{fcfn}=0,"NM",({tvx}*{TW}-{fcfn})/({tvx}+{fcfn}))', "pct")
        # the cross-check read out (MD rubric M12): how far apart the two methods are, and what the gap says, live
        gap = single("tv_gap", "Gap: exit-multiple EV vs Gordon EV (%)", f"=IF({ev}=0,0,{evx}/{ev}-1)", "pct",
                     name="tv_gap")
        ig_ref, im_ref = f"B{rows['impl_g']}", f"B{rows['impl_mult']}"
        tol = (model_constant(wb, "tv_gap_tolerance", "Terminal values agree within (%)", 0.25, "pct")
               if "Checks" in wb.sheetnames else "0.25")
        rows["tv_gap_read"] = r
        ws.cell(row=r, column=1, value="Reading the gap between the two terminal values (text)")
        _f(ws, f"B{r}", f'=IF(ABS({gap})<={tol},"Within "&TEXT({tol},"0%")&": the two methods agree",'
                       f'IF({gap}>0,"Exit multiple is "&TEXT({gap},"0%")&" above: it prices growth of "&'
                       f'IFERROR(TEXT({ig_ref},"0.0%"),"n/a")&" a year in perpetuity against "&TEXT({g},"0.0%")&'
                       f'" assumed; the multiple carries growth or returns the forecast does not show",'
                       f'"Exit multiple is "&TEXT(-{gap},"0%")&" below: the Gordon value implies "&'
                       f'IFERROR(TEXT({im_ref},"0.0")&"x","n/a")&" EBITDA against "&TEXT({em},"0.0")&'
                       f'"x; growth or returns in perpetuity are richer than peers trade at"))', "text")
        r += 1
        rows["tv_clock_read"] = r
        ws.cell(row=r, column=1, value="Discount clocks of the two terminal values (text)")
        _f(ws, f"B{r}", f'="The Gordon value is discounted "&TEXT({tng},"0.0")&" years (it continues the final-year cash '
                       f'flow timing); the exit multiple is a price at the end of the forecast and is discounted "&'
                       f'TEXT({tn},"0.0")&" years"&IF({tng}={tn},", so both use the same clock",'
                       f'", so the two use different clocks and part of the gap between them is timing")', "text")
    r += 1

    r += 1
    section(ws, r, "Enterprise value to equity value", width)
    r += 1
    b0 = r
    single("b_ev", "Enterprise value ($m)", f"={ev}")
    single("b_debt", "Less: total debt ($m)", f"=-{N['debt']}")
    single("b_cash", "Plus: cash ($m)", f"={N['cash']}")
    claims = ""
    NS = N.get("nci_share")                  # minorities valued at their share of the equity, not at book
    for key, lab, sign in BRIDGE_ITEMS:                       # itemised: each claim or asset on its own line
        if N.get(key) and not (NS and key == "minorities"):
            single(f"b_{key}", lab, f"={'-' if sign < 0 else ''}{N[key]}")
            claims += f"{'-' if sign < 0 else '+'}{N[key]}"
    keep, keep_add = "1", ""
    if NS:
        pre = single("equity_pre", "Equity value before minorities ($m)", f"=SUM(B{b0}:B{r - 1})")
        inv = N.get("investments") or "0"
        single("b_minorities", "Less: minorities, their share of the operating value (book share of equity; the "
               "parent's non-operating investments excluded) ($m)", f"=-({pre}-{inv})*{NS}")
        eq = single("equity", "Equity value ($m)", f"={pre}-({pre}-{inv})*{NS}", total=True, name="equity")
        keep = f"(1-{NS})"
        keep_add = f"+{inv}*{NS}"
    else:
        eq = single("equity", "Equity value ($m)", f"=SUM(B{b0}:B{r - 1})", total=True, name="equity")
    # valued at the last year end, where the debt and cash are; rolled to the valuation date at the cost of equity,
    # less the dividends paid since (they left the company), so the claims and the cash flows share one date
    roll, divx, eqv = "1", "0", eq
    if N.get("stub"):
        rl = single("roll", "Roll-forward to the valuation date (x): (1 + cost of equity) ^ years since the year end",
                    f"=(1+{P('ke')})^{N['stub']}", "0.0000;(0.0000)", name="roll")
        roll = _abs(ws, rl)
        if N.get("div_stub"):
            dv = single("div_stub", "Less: dividends paid since the year end ($m)", f"=-{N['div_stub']}")
            divx = f"(-{_abs(ws, dv)})"
            eqv = single("equity_vd", "Equity value at the valuation date ($m)", f"={eq}*{rl}+{dv}", total=True,
                         name="equity_vd")
        else:
            eqv = single("equity_vd", "Equity value at the valuation date ($m)", f"={eq}*{rl}", total=True,
                         name="equity_vd")
    sh = single("shares", "Diluted shares (m)", f"={N['shares']}", "num")
    single("per_share", "Value per share ($)", f"=IF({sh}=0,0,{eqv}/{sh})", "usd2", total=True, name="per_share")
    if XM:
        single("per_share_exit", "Value per share, exit multiple ($)",
               f"=IF({sh}=0,0,((({evx}-{N['debt']}+{N['cash']}{claims})*{keep}{keep_add})*{roll}-{divx})/{sh})", "usd2", name="per_share_exit")

    r += 1
    section(ws, r, "Sensitivity: value per share ($), WACC (rows) x terminal growth (columns)", width)
    r += 1
    gh = r
    ws.cell(row=gh, column=1, value="WACC (%) \\ terminal growth (%)").font = Font(name=FONT, bold=True)
    gcols = [get_column_letter(2 + j) for j in range(5)]
    for j, c in enumerate(gcols):
        e = f"={N['g']}-2*{N['g_step']}" if j == 0 else f"={gcols[j - 1]}{gh}+{N['g_step']}"
        _f(ws, f"{c}{gh}", e, "pct").fill = SECTION_FILL
    fr, dpr, tr_ = rows["fcf"], rows["dp"], rows["t"]
    other = claims
    step = "" if TW == P("wacc") else f"-({P('wacc')}-{TW})"      # the terminal rate moves with the row's WACC
    trng, nnn = f"${F0}${tr_}:${L}${tr_}", f"COUNT(${F0}${tr_}:${L}${tr_})"
    if PATH:          # each row's rates: the base path moved by the row's change in WACC
        pv_x = lambda w: (f"SUMPRODUCT(${F0}${fr}:${L}${fr}*EXP(-"  # noqa: E731
                          + disc_exp(trng, w, f"({w}{step})", N["mid_year"], nnn) + "))")
        dfn = lambda w: "EXP(-" + disc_exp(f"${L}${tr_}", w, f"({w}{step})", N["mid_year"], nnn) + ")"  # noqa: E731
        dfx = lambda w: "EXP(-" + disc_exp(f"${L}${tr_}", w, f"({w}{step})", N["mid_year"], nnn, True) + ")"  # noqa: E731
    else:
        pv_x = lambda w: f"SUMPRODUCT(${F0}${fr}:${L}${fr}/(1+{w})^${F0}${dpr}:${L}${dpr})"  # noqa: E731
        dfn = lambda w: f"1/(1+{w})^${L}${dpr}"  # noqa: E731
        dfx = lambda w: f"1/(1+{w})^${L}${tr_}"  # noqa: E731
    for i in range(5):
        rr = gh + 1 + i
        e = f"={P('wacc')}-2*{N['wacc_step']}" if i == 0 else f"=A{rr - 1}+{N['wacc_step']}"
        _f(ws, f"A{rr}", e, "pct").fill = SECTION_FILL
        for c in gcols:
            w, gg = f"$A{rr}", f"{c}${gh}"
            if VD:
                wt_ = f"({w}{step})"
                ev_x = pv_x(w) + (f"+{_abs(ws, nopn)}*(1+{gg})*(1-{gg}/({wt_}+{N['ronic_spread']}))/({wt_}-{gg})"
                                  f"*{dfn(w)}")
            else:
                tf = (f"(${L}${rows['ebitda']}+${L}${rows['tax']}+${L}${rows['capex']}-{N.get('nwc_end') or N['nwc_pct']}*${L}${rows['revenue']}"
                      f"*{gg}/(1+{gg}))") if N.get("show_ronic") else f"${L}${fr}"
                if N.get("show_ronic") and "ronic" in rows:
                    # growth varies at the last year's return on new capital, so reinvestment moves with growth
                    rc, nc = _abs(ws, f"B{rows['ronic']}"), _abs(ws, f"B{rows['nopat_n']}")
                    tv_g = f"IF(AND(ISNUMBER({rc}),N({rc})>0),{nc}*(1+{gg})*(1-{gg}/{rc}),{tf}*(1+{gg}))"
                    ev_x = pv_x(w) + f"+{tv_g}/({w}{step}-{gg})*{dfn(w)}"
                else:
                    ev_x = pv_x(w) + f"+{tf}*(1+{gg})/({w}{step}-{gg})*{dfn(w)}"
            _f(ws, f"{c}{rr}", f'=IF({w}{step}<={gg},"NM",IF({N["shares"]}=0,0,((({ev_x}-{N["debt"]}+{N["cash"]}{other})'
                               f'*{keep}{keep_add})*{roll}-{divx})/{N["shares"]}))', "usd2")
    centre = f"{gcols[2]}{gh + 3}"
    r = gh + 6
    out_extra = {}
    if extra_grid and XM and N.get("exit_step"):
        r += 1
        section(ws, r, "Sensitivity: value per share ($), WACC (rows) x exit multiple (columns)", width)
        r += 1
        xh = r
        ws.cell(row=xh, column=1, value="WACC (%) \\ exit multiple (x)").font = Font(name=FONT, bold=True)
        for j, c in enumerate(gcols):
            e = f"={N['exit_multiple']}-2*{N['exit_step']}" if j == 0 else f"={gcols[j - 1]}{xh}+{N['exit_step']}"
            _f(ws, f"{c}{xh}", e, "x").fill = SECTION_FILL
        er_ = rows["ebitda"]
        for i in range(5):
            rr = xh + 1 + i
            e = f"={P('wacc')}-2*{N['wacc_step']}" if i == 0 else f"=A{rr - 1}+{N['wacc_step']}"
            _f(ws, f"A{rr}", e, "pct").fill = SECTION_FILL
            for c in gcols:
                w, m = f"$A{rr}", f"{c}${xh}"
                ev_x = pv_x(w) + f"+${L}${er_}*{m}*{dfx(w)}"
                _f(ws, f"{c}{rr}", f'=IF({N["shares"]}=0,0,((({ev_x}-{N["debt"]}+{N["cash"]}{other})*{keep}{keep_add})*{roll}-{divx})'
                                   f'/{N["shares"]})', "usd2")
        out_extra = {"grid_exit": f"{_q(ws.title)}!B{xh + 1}:F{xh + 5}",
                     "grid_exit_centre": f"{_q(ws.title)}!{gcols[2]}{xh + 3}"}
        if "Checks" in wb.sheetnames:
            add_check(wb, f"{title_text}: exit-multiple grid centre equals exit-multiple value per share",
                      f"={_q(ws.title)}!{gcols[2]}{xh + 3}-{P('per_share_exit')}")
        r = xh + 6
    if "Checks" in wb.sheetnames:
        add_check(wb, f"{title_text}: terminal growth is below WACC", f"=IF({TW}>{_q(ws.title)}!{g},0,1)")
        add_check(wb, f"{title_text}: sensitivity centre equals base value per share",
                  f"={_q(ws.title)}!{centre}-{P('per_share')}")
    if ws.freeze_panes is None:
        ws.freeze_panes = f"B{hdr + 1}"
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 46)
    for c in cols + gcols:
        ws.column_dimensions[c].width = max(ws.column_dimensions[c].width or 0, 13)
    return {"header_row": hdr, "rows": rows, "cols": cols, "sheet_name": ws.title,
            "grid": f"{_q(ws.title)}!B{gh + 1}:F{gh + 5}",
            "grid_centre": f"{_q(ws.title)}!{centre}", "names": {k: P(k) for k in
            ("wacc", "ev", "ev_exit", "tv_share", "equity", "per_share", "per_share_exit")}, "next_row": r + 1,
            **out_extra}


@_tells_unused(lambda a: ({"methods": [dict.fromkeys(("label", "low", "high"))], "marker": dict.fromkeys(("label", "value"))}, []))
def football_field(ws, row, methods, fmt="usd2", marker=None, title_text="Valuation summary (football field)",
                   unit="Value per share ($)", anchor=None) -> dict:
    """Valuation ranges by method, as live links, plus a floating-bar chart.
    methods: [{"label": "Trading comps, EV/EBITDA IQR", "low": "=...", "high": "=..."}, ...] (formulas that link to
    the comps/precedents/DCF results). marker: optional {"label": "Offer price ($/share)", "value": "=offer_price"}.
    Adds a check that every low <= high."""
    wb = ws.parent
    section(ws, row, title_text, 4)
    hdr = row + 1
    header(ws, hdr, ["Method", f"Low: {unit}", f"High: {unit}", "Range width"])
    r = first = hdr + 1
    for m in methods:
        ws.cell(row=r, column=1, value=m["label"])
        _f(ws, f"B{r}", m["low"], fmt)
        _f(ws, f"C{r}", m["high"], fmt)
        _f(ws, f"D{r}", f"=C{r}-B{r}", fmt)
        r += 1
    last = r - 1
    out = {"first_row": first, "last_row": last}
    if marker:
        r += 1
        ws.cell(row=r, column=1, value=marker["label"]).font = Font(name=FONT, bold=True)
        _f(ws, f"B{r}", marker["value"], fmt)
        out["marker"] = f"{_q(ws.title)}!B{r}"
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties
    ch = BarChart()
    ch.type, ch.grouping, ch.overlap, ch.gapWidth = "bar", "stacked", 100, 60
    ch.title = title_text
    ch.height, ch.width = 7.5, 16
    ch.add_data(Reference(ws, min_col=2, min_row=hdr, max_row=last), titles_from_data=True)
    ch.add_data(Reference(ws, min_col=4, min_row=hdr, max_row=last), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=first, max_row=last))
    ch.series[0].graphicalProperties = GraphicalProperties(noFill=True, ln=LineProperties(noFill=True))
    ch.series[1].graphicalProperties = GraphicalProperties(solidFill="2557D6")
    ch.legend = None
    ch.y_axis.numFmt = fmt_code(fmt)
    ws.add_chart(ch, anchor or f"F{row}")
    if "Checks" in wb.sheetnames:
        add_check(wb, "Football field: every low is at or below its high",
                  f"=SUMPRODUCT(--({_q(ws.title)}!B{first}:B{last}>{_q(ws.title)}!C{first}:C{last}))")
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 40)
    for c in "BCD":
        ws.column_dimensions[c].width = max(ws.column_dimensions[c].width or 0, 16)
    out["next_row"] = r + 2
    return out


# --------------------------------------------------------------------------- scenarios, three statements, valuation
# The integrated model: a scenario book on Inputs (base / bull / bear per assumption, one switch), a three-statement
# model whose revenue and costs come from operating drivers and whose balance sheet comes from schedules (working-capital
# days, PP&E roll-forward with depreciation from useful lives, debt with interest on opening balances and a revolver
# that keeps minimum cash, equity roll-forward), a DCF that takes unlevered free cash flow from those statements, pinned
# copies per scenario for a scenario summary, and a valuation summary that decides which methods fit and weights them.
SCENARIOS = ("base", "bull", "bear")
SCEN_COLS = ["Assumption", "Selected case", "Base", "Bull", "Bear", "Source", "Evidence / rationale"]


class ScenarioBook:
    """Inputs as a scenario book: Assumption | Selected case | Base | Bull | Bear | Source | Evidence / rationale.
    The first row is the switch `scenario` (1 = Base, 2 = Bull, 3 = Bear). book.add(...) names the selected value
    <name> (=CHOOSE(scenario, base, bull, bear)) and the cases <name>_base / _bull / _bear; <name>_low / _high point
    at the lower / higher case. Use the plain assumption book for inputs that do not change between cases."""

    def __init__(self, ws, row: int = 3, default: int = 1):
        self.ws, self.header_row = ws, row
        header(ws, row, SCEN_COLS)
        for col, w in zip("ABCDEFG", (44, 14, 12, 12, 12, 40, 56)):
            ws.column_dimensions[col].width = max(ws.column_dimensions[col].width or 0, w)
        r = row + 1
        ws.cell(row=r, column=1, value="Scenario selected (1 = Base, 2 = Bull, 3 = Bear)").font = Font(name=FONT,
                                                                                                       bold=True)
        input_cell(ws, f"B{r}", default, "int", name="scenario")
        _f(ws, f"C{r}", '=CHOOSE(scenario,"Base case","Bull case","Bear case")')
        define_name(ws.parent, "scenario_name", _abs(ws, f"C{r}"))
        ws.cell(row=r, column=6, value="Model control: the case every Selected value and the statements use")
        ws.cell(row=r, column=7, value="Bull and bear move each driver to the end of its evidenced range; the "
                "scenario summary shows all three cases side by side")
        if "Checks" in ws.parent.sheetnames:
            add_check(ws.parent, "Scenario switch is 1, 2 or 3", "=IF(ISERROR(CHOOSE(scenario,0,0,0)),1,0)")
        self.row = r + 1

    def section(self, text: str):
        section(self.ws, self.row, text, len(SCEN_COLS))
        self.row += 1

    def add(self, label: str, base, bull=None, bear=None, fmt=None, name=None, source: str = "",
            rationale: str = "") -> str:
        if not name:
            raise ValueError("scenario inputs need a name")
        ws, r = self.ws, self.row
        bull = base if bull is None else bull
        bear = base if bear is None else bear
        ws.cell(row=r, column=1, value=label)
        cells = {}
        for col, v, s in (("C", base, "base"), ("D", bull, "bull"), ("E", bear, "bear")):
            input_cell(ws, f"{col}{r}", v, fmt, name=f"{name}_{s}")
            cells[s] = col
        _f(ws, f"B{r}", f"=CHOOSE(scenario,C{r},D{r},E{r})", fmt)
        define_name(ws.parent, name, _abs(ws, f"B{r}"))
        lo, hi = ("bull", "bear") if bull <= bear else ("bear", "bull")
        define_name(ws.parent, f"{name}_low", _abs(ws, f"{cells[lo]}{r}"))
        define_name(ws.parent, f"{name}_high", _abs(ws, f"{cells[hi]}{r}"))
        ws.cell(row=r, column=6, value=source or None)
        ws.cell(row=r, column=7, value=rationale or None).alignment = Alignment(wrap_text=True, vertical="top")
        self.row += 1
        return name

    def link(self, label: str, expr: str, fmt=None, name=None, source: str = "", rationale: str = "") -> str:
        """A value that is a formula over other inputs or the Historicals tab (e.g. an opening balance), named."""
        ws, r = self.ws, self.row
        ws.cell(row=r, column=1, value=label)
        for col in "BCDE":
            _f(ws, f"{col}{r}", expr if col == "B" else f"=B{r}", fmt)
        if name:
            define_name(ws.parent, name, _abs(ws, f"B{r}"))
        ws.cell(row=r, column=6, value=source or None)
        ws.cell(row=r, column=7, value=rationale or None).alignment = Alignment(wrap_text=True, vertical="top")
        self.row += 1
        return name or _abs(ws, f"B{r}")


def scenario_book(ws, row: int = 3, default: int = 1) -> ScenarioBook:
    return ScenarioBook(ws, row, default)


def _names_in(wb) -> set[str]:
    return {k.lower() for k in wb.defined_names.keys()}


def _resolver(wb, scenario):
    """Expression rewriter: with a pinned scenario ("bull"), every name x that has a case x_bull reads that case."""
    have = _names_in(wb)
    if not scenario:
        return lambda e: e

    def fix(expr: str) -> str:
        out, i = [], 0
        for m in _re.finditer(r'"[^"]*"|\b[A-Za-z_][A-Za-z0-9_.]*\b(?!\s*\()(?!!)', expr):
            tok = m.group(0)
            out.append(expr[i:m.start()])
            if not tok.startswith('"') and f"{tok}_{scenario}".lower() in have:
                tok = f"{tok}_{scenario}"
            out.append(tok)
            i = m.end()
        out.append(expr[i:])
        return "".join(out)
    return fix


TS_NAMES = {"tax": "tax_rate", "dso": "dso", "dio": "dio", "dpo": "dpo", "capex_pct": "capex_pct",
            "life_new": "useful_life_new", "life_existing": "remaining_life_existing", "term_rate": "term_rate",
            "revolver_rate": "revolver_rate", "cash_rate": "cash_rate", "min_cash": "min_cash",
            "revolver_capacity": "revolver_capacity", "term_draw": "term_draw", "term_amort": "term_amort",
            "payout": "payout_ratio", "buyback": "buyback",
            "cash_open": "cash_open", "ar_open": "ar_open", "inv_open": "inv_open", "other_ca_open": "other_ca_open",
            "ppe_open": "ppe_open", "other_nca_open": "other_nca_open", "ap_open": "ap_open",
            "other_cl_open": "other_cl_open", "revolver_open": "revolver_open", "term_debt_open": "term_debt_open",
            "other_ncl_open": "other_ncl_open", "equity_open": "equity_open", "sbc": None}
DEFAULT_OPEX = [{"key": "sga", "label": "Selling, general and administrative ($m, negative)", "pct": "sga_pct"}]


@_tells_unused(lambda a: (
    {"names": dict.fromkeys(TS_NAMES), "opex": [dict.fromkeys(("key", "label", "pct", "formula"))],
     "segments": [{**dict.fromkeys(("name", "revenue", "cogs", "gross_margin")), "drivers": [_DRIVER]}]},
    [a["segments"], *(s["drivers"] for s in a["segments"])]))
def three_statement(ws, row, years, segments, opex=None, capex_growth=None, names=None, scenario=None,
                    prefix="ts_", last_actual=None, title_text="Three-statement model") -> dict:
    """Integrated income statement, balance sheet and cash flow, driven from named inputs (scenario book).

    years: forecast years [2026, ...] (ints become "2026E"); column B is the last actual year (last_actual, default
      "<first year - 1>A") and holds the opening balance sheet and the drivers' last actual values.
    segments: [{"name": "Devices", "drivers": [...], "revenue": "{units}*{price}", "cogs": "{units}*{unit_cost}"}]
      drivers: {"key", "label", "start": name of the last actual value, "growth": name or (start_name, end_name)
      for a linear ramp | "step": name for an additive change | neither = flat, "fmt"}, or {"key", "label",
      "formula": "{capacity}*{utilisation}"} ({key@prev} = prior year; a formula with @prev also needs "start").
      Revenue patterns: units x price, capacity x utilisation x price per unit, customers x ARPU.
      COGS: "cogs" expression (a positive cost, e.g. "{units}*{unit_cost}") or "gross_margin": name.
    opex: [{"key", "label" (say "negative"), "pct": name of % of revenue} | {"key", "label", "formula": expr}].
    capex_growth: optional expression for growth capex, e.g. "MAX(0,{capacity}-{capacity@prev})*capex_per_unit";
      maintenance capex = revenue x capex_pct.
    names: override input names (TS_NAMES): tax, dso, dio, dpo, capex_pct, life_new (useful life of new assets,
      years), life_existing (remaining life of opening PP&E, years), term_rate, revolver_rate, cash_rate, min_cash,
      revolver_capacity, term_draw (per year), term_amort (scheduled repayment per year), payout (dividends % of
      net income), buyback (per year), and the opening balance sheet: cash_open, ar_open, inv_open, other_ca_open,
      ppe_open, other_nca_open, ap_open, other_cl_open, revolver_open, term_debt_open, other_ncl_open, equity_open.
    scenario: None reads the live switch; "base" / "bull" / "bear" pins this copy to that case.
    No circularity: interest is charged on opening balances; the revolver draws only what keeps cash at the minimum.
    Adds checks: balance sheet balances every year, cash flow closing cash equals balance sheet cash, net income on
    the cash flow equals the income statement, revolver and PP&E never negative."""
    wb = ws.parent
    N = {**TS_NAMES, **(names or {})}
    fix = _resolver(wb, scenario)
    opex = opex if opex is not None else DEFAULT_OPEX
    labels = [y if isinstance(y, str) else f"{y}E" for y in years]
    if len(labels) < 3:
        raise ValueError("three_statement needs at least three forecast years")
    if last_actual is None:
        y0 = years[0]
        last_actual = f"{y0 - 1}A" if isinstance(y0, int) else "Last actual"
    need = {N[k] for k in TS_NAMES if N[k]} | {o["pct"] for o in opex if "pct" in o}
    if N.get("sbc"):                       # share-based compensation: a real expense (in EBITDA and EPS), non-cash
        opex = list(opex) + [{"key": "sbc", "label": "Share-based compensation ($m, negative)", "pct": N["sbc"]}]
    for s in segments:
        if "gross_margin" in s:
            need.add(s["gross_margin"])
        for d in s["drivers"]:
            for k in ("start", "step"):
                if d.get(k):
                    need.add(d[k])
            g = d.get("growth")
            need |= set(g) if isinstance(g, (tuple, list)) else ({g} if g else set())
    have = _names_in(wb)
    missing = sorted(n for n in need if n.lower() not in have)
    if missing:
        raise ValueError(f"three_statement: define these named inputs first (scenario_book / assumption_book): "
                         f"{', '.join(missing)}")
    nm = lambda k: fix(N[k])  # noqa: E731
    cols = [get_column_letter(3 + i) for i in range(len(labels))]
    A0, F0, L = "B", cols[0], cols[-1]
    allc = [A0] + cols
    width = len(allc) + 1
    rows: dict[str, int] = {}
    keys_seen: set[str] = set()
    section(ws, row, title_text + (f" ({scenario} case, pinned)" if scenario else " (selected case)"), width)
    hdr = row + 1
    header(ws, hdr, ["Line item", last_actual] + labels)
    r = hdr + 1

    def sub(expr, c_idx):
        """{key} -> this column's cell of that row; {key@prev} -> previous column's. c_idx indexes allc."""
        def rep(m):
            k, prev = m.group(1), m.group(2)
            if k not in rows:
                raise ValueError(f"three_statement: unknown row {{{k}}} in {expr}")
            return f"{allc[c_idx - 1] if prev else allc[c_idx]}{rows[k]}"
        return fix(_re.sub(r"\{(\w+)(@prev)?\}", rep, expr))

    specs: dict[str, tuple] = {}

    def line(key, label, fcst=None, actual=None, fmt="usd", total=False, at=None):
        """Register a row. fcst: formula for every forecast column; actual: formula for column B (None leaves it
        empty). Formulas are written once every row exists, so a row may read rows further down."""
        nonlocal r
        if at is None:
            if key in rows:
                raise ValueError(f"three_statement: duplicate row key {key}")
            at = r
            r += 1
        rows[key] = at
        ws.cell(row=at, column=1, value=label)
        specs[key] = (at, fcst, actual, fmt, total)
        return at

    def flush():
        for key, (at, fcst, actual, fmt, total) in specs.items():
            if actual is not None:
                _f(ws, f"{A0}{at}", sub(actual, 0), fmt, total=total)
            if fcst is not None:
                for i in range(1, len(allc)):
                    _f(ws, f"{allc[i]}{at}", sub(fcst, i), fmt, total=total)

    def band(text):
        nonlocal r
        r += 1
        section(ws, r, text, width)
        r += 1

    rows["t"] = r
    ws.cell(row=r, column=1, value="Forecast year (number)")
    for c in cols:
        _f(ws, f"{c}{r}", f"=COLUMNS(${F0}${hdr}:{c}${hdr})", "int")
    r += 1
    trng = f"${F0}${rows['t']}:${L}${rows['t']}"

    # ---- revenue and cost of revenue from drivers
    band("Revenue and cost of revenue build (operating drivers)")
    seg_rev, seg_cogs = [], []
    for si, s in enumerate(segments):
        for d in s["drivers"]:
            k = d["key"]
            if k in keys_seen or k in rows:
                raise ValueError(f"three_statement: driver key {k} used twice")
            keys_seen.add(k)
            fmt = d.get("fmt", "num")
            lab = d.get("label", k)
            if "formula" in d:
                f = "=" + d["formula"].lstrip("=")
                if "@prev" in f:
                    if not d.get("start"):
                        raise ValueError(f"driver {k}: a formula with @prev needs a start value")
                    line(k, lab, f, "=" + d["start"], fmt)
                else:
                    line(k, lab, f, f, fmt)
                continue
            g = d.get("growth")
            if isinstance(g, (tuple, list)):
                a, b = g
                nxt = f"={{{k}@prev}}*(1+{a}+({b}-{a})*({{t}}-1)/MAX(1,COUNT({trng})-1))"
            elif g:
                nxt = f"={{{k}@prev}}*(1+{g})"
            elif d.get("step"):
                nxt = f"={{{k}@prev}}+{d['step']}"
            else:
                nxt = f"={{{k}@prev}}"
            line(k, lab, nxt, "=" + d["start"], fmt)
        rk = f"seg_rev_{si}"
        rev_expr = s.get("revenue") or "*".join(f"{{{d['key']}}}" for d in s["drivers"])
        line(rk, f"Revenue: {s['name']} ($m)", "=" + rev_expr, "=" + rev_expr)
        seg_rev.append(rk)
        ck = f"seg_cogs_{si}"
        if s.get("cogs"):
            line(ck, f"Cost of revenue: {s['name']} ($m, negative)", f"=-({s['cogs']})", f"=-({s['cogs']})")
        elif s.get("gross_margin"):
            line(ck, f"Cost of revenue: {s['name']} ($m, negative)", f"=-{{{rk}}}*(1-{s['gross_margin']})",
                 f"=-{{{rk}}}*(1-{s['gross_margin']})")
        else:
            raise ValueError(f"segment {s['name']}: give cogs (driver expression) or gross_margin (name)")
        seg_cogs.append(ck)

    # ---- income statement (interest and depreciation rows are filled from the schedules below)
    band("Income statement")
    sumrows = lambda ks: "=" + "+".join(f"{{{k}}}" for k in ks)  # noqa: E731
    line("revenue", "Revenue ($m)", sumrows(seg_rev), sumrows(seg_rev), total=True)
    line("growth", "Revenue growth (%)", "=IF({revenue@prev}=0,0,{revenue}/{revenue@prev}-1)", None, "pct")
    line("cogs", "Cost of revenue ($m, negative)", sumrows(seg_cogs), sumrows(seg_cogs))
    line("gross_profit", "Gross profit ($m)", "={revenue}+{cogs}", "={revenue}+{cogs}", total=True)
    line("gross_margin", "Gross margin (%)", "=IF({revenue}=0,0,{gross_profit}/{revenue})",
         "=IF({revenue}=0,0,{gross_profit}/{revenue})", "pct")
    for o in opex:
        if "pct" in o:
            line(o["key"], o["label"], f"=-{{revenue}}*{o['pct']}", f"=-{{revenue}}*{o['pct']}")
        else:
            fo = "=" + o["formula"].lstrip("=")
            line(o["key"], o["label"], fo, None if "@prev" in fo else fo)
    ebitda_f = "=" + "+".join(["{gross_profit}"] + [f"{{{o['key']}}}" for o in opex])
    line("ebitda", "EBITDA ($m)", ebitda_f, ebitda_f, total=True)
    line("ebitda_margin", "EBITDA margin (%)", "=IF({revenue}=0,0,{ebitda}/{revenue})",
         "=IF({revenue}=0,0,{ebitda}/{revenue})", "pct")
    is_da = r
    r += 1                                                    # D&A, EBIT, interest, tax: written after schedules
    is_rows = ["ebit", "int_exp", "int_inc", "ebt", "tax", "net_income"]
    is_at = {k: r + i for i, k in enumerate(is_rows)}
    rows.update(is_at, da=is_da)
    r += len(is_rows)

    # ---- working capital
    band("Working capital schedule (year-end balances from days)")
    line("ar", "Accounts receivable ($m)", f"={{revenue}}*{nm('dso')}/365", "=" + nm("ar_open"))
    line("inv", "Inventory ($m)", f"=-{{cogs}}*{nm('dio')}/365", "=" + nm("inv_open"))
    line("ap", "Accounts payable ($m)", f"=-{{cogs}}*{nm('dpo')}/365", "=" + nm("ap_open"))
    line("nwc", "Net working capital ($m)", "={ar}+{inv}-{ap}", "={ar}+{inv}-{ap}", total=True)

    # ---- PP&E roll-forward
    band("PP&E roll-forward (depreciation from useful lives)")
    line("ppe_beg", "PP&E at start of year ($m)", "={ppe_end@prev}")
    line("add_maint", "Additions: maintenance investment ($m)", f"={{revenue}}*{nm('capex_pct')}")
    adds = ["add_maint"]
    if capex_growth:
        line("add_growth", "Additions: growth investment ($m)", "=" + capex_growth.lstrip("="))
        adds.append("add_growth")
    line("additions", "Additions to PP&E, total ($m)", sumrows(adds), total=True)
    po, le = nm("ppe_open"), nm("life_existing")
    line("dep_old", "Depreciation of opening PP&E ($m)",
         f"=IF({le}<=0,0,MIN({po}/{le},MAX(0,{po}-{po}/{le}*({{t}}-1))))")
    vint = []
    ln = nm("life_new")
    for j, c in enumerate(cols):
        k = f"dep_v{j}"
        cap, tj = f"${c}${rows['additions']}", f"${c}${rows['t']}"
        line(k, f"Depreciation of {labels[j]} additions ($m)",
             f"=IF({{t}}<{tj},0,IF({ln}<=0,0,MIN({cap}/{ln},MAX(0,{cap}-{cap}/{ln}*({{t}}-{tj})))))")
        vint.append(k)
    line("dep", "Depreciation, total ($m)", "={dep_old}+" + "+".join(f"{{{k}}}" for k in vint), total=True)
    line("ppe_end", "PP&E at end of year ($m)", "={ppe_beg}+{additions}-{dep}", "=" + po, total=True)

    # ---- debt
    band("Debt schedule (interest on opening balances: no circularity)")
    line("term_beg", "Term debt at start of year ($m)", "={term_end@prev}")
    line("term_draw", "Term debt drawn ($m)", "=" + nm("term_draw"))
    line("term_repay", "Term debt repaid ($m, negative)", f"=-MIN({{term_beg}}+{{term_draw}},{nm('term_amort')})")
    line("term_end", "Term debt at end of year ($m)", "={term_beg}+{term_draw}+{term_repay}",
         "=" + nm("term_debt_open"), total=True)
    line("term_int", "Interest on term debt ($m, negative)", f"=-{{term_beg}}*{nm('term_rate')}")
    line("rev_beg", "Revolver at start of year ($m)", "={rev_end@prev}")
    cash_pre_row = rows["cash_pre"] = r
    r += 1                                                     # cash before revolver: needs the cash flow rows
    line("rev_flow", "Revolver drawn / (repaid) ($m)",
         f"=MAX(-{{rev_beg}},MIN({nm('revolver_capacity')}-{{rev_beg}},{nm('min_cash')}-{{cash_pre}}))")
    line("rev_end", "Revolver at end of year ($m)", "={rev_beg}+{rev_flow}", "=" + nm("revolver_open"), total=True)
    line("rev_int", "Interest on revolver ($m, negative)", f"=-{{rev_beg}}*{nm('revolver_rate')}")
    line("shortfall", "Cash below minimum after revolver ($m)", f"=MAX(0,{nm('min_cash')}-{{cash_pre}}-{{rev_flow}})")

    # ---- equity
    band("Equity roll-forward")
    line("eq_beg", "Equity at start of year ($m)", "={eq_end@prev}")
    eq_ni = r
    r += 1
    rows["eq_ni"] = eq_ni
    line("dividends", "Dividends paid ($m, negative)")          # formula written below, once net income exists
    line("buybacks", "Share repurchases ($m, negative)", "=-" + nm("buyback"))
    if N.get("sbc"):
        line("eq_sbc", "Share-based compensation credited to equity ($m)", "=-{sbc}")
    line("eq_end", "Equity at end of year ($m)", None, "=" + nm("equity_open"), total=True)

    # ---- balance sheet
    band("Balance sheet")
    bs_cash = r
    r += 1
    line("bs_ar", "Accounts receivable ($m)", "={ar}", "={ar}")
    line("bs_inv", "Inventory ($m)", "={inv}", "={inv}")
    line("bs_oca", "Other current assets, held flat ($m)", "={bs_oca@prev}", "=" + nm("other_ca_open"))
    line("bs_ppe", "PP&E, net ($m)", "={ppe_end}", "={ppe_end}")
    line("bs_onca", "Other non-current assets incl. goodwill, held flat ($m)", "={bs_onca@prev}",
         "=" + nm("other_nca_open"))
    rows["bs_cash"] = bs_cash
    asset_keys = ["bs_cash", "bs_ar", "bs_inv", "bs_oca", "bs_ppe", "bs_onca"]
    line("total_assets", "Total assets", sumrows(asset_keys), sumrows(asset_keys), total=True)
    line("bs_ap", "Accounts payable ($m)", "={ap}", "={ap}")
    line("bs_ocl", "Other current liabilities, held flat ($m)", "={bs_ocl@prev}", "=" + nm("other_cl_open"))
    line("bs_rev", "Revolver ($m)", "={rev_end}", "={rev_end}")
    line("bs_term", "Term debt ($m)", "={term_end}", "={term_end}")
    line("bs_oncl", "Other non-current liabilities, held flat ($m)", "={bs_oncl@prev}", "=" + nm("other_ncl_open"))
    liab_keys = ["bs_ap", "bs_ocl", "bs_rev", "bs_term", "bs_oncl"]
    line("total_liabilities", "Total liabilities", sumrows(liab_keys), sumrows(liab_keys), total=True)
    line("total_equity", "Total equity", "={eq_end}", "={eq_end}", total=True)
    line("total_le", "Total liabilities and equity", "={total_liabilities}+{total_equity}",
         "={total_liabilities}+{total_equity}", total=True)
    line("bal_check", "Check: assets minus liabilities and equity ($m)", "={total_assets}-{total_le}",
         "={total_assets}-{total_le}")

    # ---- cash flow statement
    band("Cash flow statement")
    line("cf_ni", "Net income ($m)", "={net_income}", "={net_income}")
    line("cf_da", "Add back: depreciation ($m)", "={dep}")
    if N.get("sbc"):
        line("cf_sbc", "Add back: share-based compensation ($m)", "=-{sbc}")
    line("cf_ar", "(Increase) / decrease in receivables ($m)", "={ar@prev}-{ar}")
    line("cf_inv", "(Increase) / decrease in inventory ($m)", "={inv@prev}-{inv}")
    line("cf_ap", "Increase / (decrease) in payables ($m)", "={ap}-{ap@prev}")
    line("cf_nwc", "(Increase) / decrease in working capital ($m)", "=SUM({cf_ar}:{cf_ap})")
    line("cfo", "Cash from operating activities ($m)",
         "={cf_ni}+{cf_da}+{cf_nwc}" + ("+{cf_sbc}" if N.get("sbc") else ""), total=True)
    line("cf_capex", "Capital expenditure ($m, negative)", "=-{additions}")
    line("cfi", "Cash from investing activities ($m)", "={cf_capex}", total=True)
    line("cf_draw", "Term debt drawn ($m)", "={term_draw}")
    line("cf_repay", "Term debt repaid ($m, negative)", "={term_repay}")
    line("cf_div", "Dividends paid ($m, negative)", "={dividends}")
    line("cf_buy", "Share repurchases ($m, negative)", "={buybacks}")
    line("cf_rev", "Revolver drawn / (repaid) ($m)", "={rev_flow}")
    line("cff", "Cash from financing activities ($m)", "=SUM({cf_draw}:{cf_rev})", total=True)
    line("cf_net", "Net change in cash ($m)", "={cfo}+{cfi}+{cff}", total=True)
    line("cash_beg", "Cash at start of year ($m)", "={bs_cash@prev}")
    line("cash_end", "Cash at end of year ($m)", "={cash_beg}+{cf_net}", total=True)
    line("cash_check", "Check: cash flow closing cash minus balance sheet cash ($m)", "={cash_end}-{bs_cash}")
    end_row = r

    # ---- rows reserved above, defined now that the rows they read exist
    def put(at, key, label, fcst, actual=None, fmt="usd", total=False):
        line(key, label, fcst, actual, fmt, total, at=at)
    # Column B (last actual) is rebuilt from the same drivers and the opening balances so the statement reads
    # top to bottom; replace it with reported figures when they are at hand.
    put(is_da, "da", "Depreciation and amortisation ($m, negative)", "=-{dep}",
        f"=IF({le}<=0,0,-{po}/{le})")
    put(is_at["ebit"], "ebit", "EBIT ($m)", "={ebitda}+{da}", "={ebitda}+{da}", total=True)
    put(is_at["int_exp"], "int_exp", "Interest expense ($m, negative)", "={term_int}+{rev_int}",
        f"=-{nm('term_debt_open')}*{nm('term_rate')}-{nm('revolver_open')}*{nm('revolver_rate')}")
    put(is_at["int_inc"], "int_inc", "Interest income on opening cash ($m)", f"={{bs_cash@prev}}*{nm('cash_rate')}",
        f"={nm('cash_open')}*{nm('cash_rate')}")
    put(is_at["ebt"], "ebt", "Pre-tax income ($m)", "={ebit}+{int_exp}+{int_inc}", "={ebit}+{int_exp}+{int_inc}",
        total=True)
    put(is_at["tax"], "tax", "Income tax ($m, negative; none on losses)", f"=-MAX(0,{{ebt}})*{nm('tax')}",
        f"=-MAX(0,{{ebt}})*{nm('tax')}")
    put(is_at["net_income"], "net_income", "Net income ($m)", "={ebt}+{tax}", "={ebt}+{tax}", total=True)
    put(cash_pre_row, "cash_pre", "Cash before revolver ($m)",
        "={bs_cash@prev}+{cfo}+{cfi}+{term_draw}+{term_repay}+{dividends}+{buybacks}")
    put(eq_ni, "eq_ni", "Net income ($m)", "={net_income}", "={net_income}")
    put(rows["dividends"], "dividends", "Dividends paid ($m, negative)", f"=-MAX(0,{{net_income}})*{nm('payout')}")
    put(rows["eq_end"], "eq_end", "Equity at end of year ($m)", "={eq_beg}+{eq_ni}+{dividends}+{buybacks}"
        + ("+{eq_sbc}" if N.get("sbc") else ""), "=" + nm("equity_open"), total=True)
    put(bs_cash, "bs_cash", "Cash ($m)", "={cash_end}", "=" + nm("cash_open"))
    r = end_row
    flush()

    P = lambda k: f"{prefix}{k}"  # noqa: E731
    rng = lambda k, first=F0: f"{_q(ws.title)}!${first}${rows[k]}:${L}${rows[k]}"  # noqa: E731
    define_name(wb, P("revenue_final"), _abs(ws, f"{L}{rows['revenue']}"))
    define_name(wb, P("ebitda_margin_final"), _abs(ws, f"{L}{rows['ebitda_margin']}"))
    define_name(wb, P("net_income_final"), _abs(ws, f"{L}{rows['net_income']}"))
    r += 1
    section(ws, r, "Model summary", width)
    r += 1
    ws.cell(row=r, column=1, value="Largest cash shortfall below minimum ($m)")
    _f(ws, f"B{r}", f"=MAX({rng('shortfall')})", "usd")
    define_name(wb, P("max_shortfall"), _abs(ws, f"B{r}"))
    r += 1
    ws.cell(row=r, column=1, value="Peak revolver balance ($m)")
    _f(ws, f"B{r}", f"=MAX({rng('rev_end', A0)})", "usd")
    define_name(wb, P("peak_revolver"), _abs(ws, f"B{r}"))
    r += 1
    tag = f"{title_text}" + (f" ({scenario})" if scenario else "")
    if "Checks" in wb.sheetnames:
        add_check(wb, f"{tag}: balance sheet balances, every year incl. opening",
                  f"=SUMPRODUCT(ABS({rng('bal_check', A0)}))")
        add_check(wb, f"{tag}: cash flow closing cash equals balance sheet cash",
                  f"=SUMPRODUCT(ABS({rng('cash_check')}))")
        add_check(wb, f"{tag}: net income on the cash flow equals the income statement",
                  f"=SUMPRODUCT(ABS({rng('cf_ni')}-{rng('net_income')}))")
        add_check(wb, f"{tag}: revolver and PP&E never negative",
                  f"=SUMPRODUCT(--({rng('rev_end', A0)}<0))+SUMPRODUCT(--({rng('ppe_end', A0)}<0))")
    if ws.freeze_panes is None or ws.freeze_panes == "B4":
        freeze(ws, f"B{hdr + 1}")
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 50)
    for c in allc:
        ws.column_dimensions[c].width = max(ws.column_dimensions[c].width or 0, 13)
    return {"sheet": ws.title, "header_row": hdr, "rows": rows, "cols": cols, "actual_col": A0, "labels": labels,
            "last_actual": last_actual, "names": N, "scenario": scenario, "prefix": prefix,
            "next_row": r + 1}


DCF_STMT_NAMES = {"rf": "risk_free", "beta_u": "beta_unlevered", "erp": "equity_risk_premium", "kd": "cost_of_debt",
                  "debt_weight": "debt_weight", "g": "terminal_growth", "exit_multiple": "exit_multiple",
                  "mid_year": "mid_year", "shares": "diluted_shares", "wacc_step": "wacc_step", "g_step": "g_step",
                  "exit_step": None, "other_claims": None, "size_premium": None, "minorities": None,
                  "preferred": None, "leases": None, "pensions": None, "investments": None}


@_tells_unused(lambda a: ({"names": dict.fromkeys((*DCF_STMT_NAMES, *_TAIL))}, []))
def dcf_from_statements(ws, row, model, names=None, prefix="dcf_", title_text="DCF") -> dict:
    """Unlevered DCF whose free cash flow is read from a three_statement model (live links, same year columns).

    UFCF = EBITDA + tax on EBIT (unlevered, none on losses) + capex + change in working capital, all from the
    statements. Valuation date = end of the last actual year; net debt from the opening balance sheet (term debt +
    revolver - cash). Needs named inputs (names= overrides DCF_STMT_NAMES): risk_free, beta_unlevered,
    equity_risk_premium, cost_of_debt, debt_weight, terminal_growth, exit_multiple, mid_year (1 = mid-year
    discounting), diluted_shares, wacc_step, g_step; optional exit_step (adds a WACC x exit multiple grid),
    other_claims, size_premium. Tax rate comes from the model. Names: <prefix>wacc, ev, ev_exit, tv_share, equity,
    per_share, per_share_exit (same as dcf_block)."""
    wb = ws.parent
    fix = _resolver(wb, model.get("scenario"))
    M = model["names"]
    N = {**DCF_STMT_NAMES, **(names or {})}
    if N.get("exit_step") is None and "exit_step" in _names_in(wb):
        N["exit_step"] = "exit_step"
    N = _drop_undefined_exit(N, wb)
    need = [v for k, v in N.items() if v and k not in ("other_claims", "size_premium", "exit_step", "minorities",
                                                         "preferred", "leases", "pensions", "investments")]
    missing = [n for n in need if n.lower() not in _names_in(wb)]
    if missing:
        raise ValueError(f"dcf_from_statements: define these named inputs first: {', '.join(missing)}")
    N = {k: (fix(v) if v else v) for k, v in N.items()}
    N["tax"] = fix(M["tax"])
    N["debt"] = f"({fix(M['term_debt_open'])}+{fix(M['revolver_open'])})"
    N["cash"] = fix(M["cash_open"])
    if not N.get("other_ncl") and M.get("other_ncl_open"):     # on the balance sheet, so a claim in the bridge
        N["other_ncl"] = fix(M["other_ncl_open"])
    msh = model["sheet"]
    mrow = model["rows"]
    cols = model["cols"]
    labels = model["labels"]
    width = len(cols) + 2
    rows: dict[str, int] = {}
    r = row
    section(ws, r, f"{title_text}: unlevered free cash flow from the statements", width)
    hdr = r + 1
    header(ws, hdr, ["Line item", "Valuation date"] + labels)
    r = hdr + 1
    same = msh == ws.title
    ref = lambda k, c: f"{c}{mrow[k]}" if same else f"'{msh}'!{c}{mrow[k]}"  # noqa: E731

    def line(key, label, fn, fmt="usd", total=False):
        nonlocal r
        rows[key] = r
        ws.cell(row=r, column=1, value=label)
        for c in cols:
            e = fn(c)
            _f(ws, f"{c}{r}", e if e.startswith("=") else "=" + e, fmt, total=total)
        r += 1
    line("t", "Forecast year (number)", lambda c: ref("t", c), "int")
    line("revenue", "Revenue ($m)", lambda c: ref("revenue", c))
    line("ebitda", "EBITDA ($m)", lambda c: ref("ebitda", c), total=True)
    line("da", "Depreciation and amortisation ($m, negative)", lambda c: ref("da", c))
    line("ebit", "EBIT ($m)", lambda c: f"{c}{rows['ebitda']}+{c}{rows['da']}")
    line("tax", "Tax on EBIT, unlevered ($m, negative; none on losses)",
         lambda c: f"-MAX(0,{c}{rows['ebit']})*{N['tax']}")
    line("capex", "Capital expenditure ($m, negative)", lambda c: ref("cf_capex", c))
    line("nwc", "(Increase) / decrease in working capital ($m)", lambda c: ref("cf_nwc", c))
    line("fcf", "Unlevered free cash flow ($m)",
         lambda c: f"{c}{rows['ebitda']}+{c}{rows['tax']}+{c}{rows['capex']}+{c}{rows['nwc']}", total=True)
    line("dp", "Discount period (years, mid-year convention)", lambda c: f"{c}{rows['t']}-{N['mid_year']}/2", "num")
    line("df", "Discount factor (x)", lambda c: f"1/(1+{prefix}wacc)^{c}{rows['dp']}", "0.0000;(0.0000)")
    line("pv", "PV of free cash flow ($m)", lambda c: f"{c}{rows['fcf']}*{c}{rows['df']}")
    out = _dcf_tail(ws, r, hdr, rows, cols, N, prefix, width, title_text, extra_grid=True)
    out["scenario"] = model.get("scenario")
    return out


def scenario_summary(ws, row, model_args: dict, dcf_args: dict | None = None, scenarios=SCENARIOS,
                     live_prefix: str | None = "dcf_", title_text="Scenario summary") -> dict:
    """Builds one pinned copy of the model and DCF per case (tabs "Base case", "Bull case", "Bear case", placed
    before Checks) and a side-by-side table on ws. model_args: the keyword arguments you passed to three_statement
    (years, segments, opex, capex_growth, names, last_actual); dcf_args: those of dcf_from_statements (names).
    Adds a check that the live model equals the pinned copy of the selected case. Names per case:
    <case>_dcf_per_share, <case>_dcf_ev, <case>_dcf_tv_share, <case>_ts_revenue_final, ..."""
    wb = ws.parent
    dcf_args = dict(dcf_args or {})
    dcf_args.pop("prefix", None)
    model_args = {k: v for k, v in model_args.items() if k not in ("scenario", "prefix", "title_text")}
    built = {}
    for s in scenarios:
        nm_ = f"{s.capitalize()} case"
        sh = wb[nm_] if nm_ in wb.sheetnames else wb.create_sheet(
            nm_, index=wb.sheetnames.index("Checks") if "Checks" in wb.sheetnames else None)
        sh.sheet_view.showGridLines = False
        sh.sheet_properties.tabColor = TAB_COLORS.get("Calc")
        title(sh, f"{nm_}: statements and DCF pinned to the {s} inputs")
        m = three_statement(sh, 3, scenario=s, prefix=f"{s}_ts_", title_text="Three-statement model", **model_args)
        d = dcf_from_statements(sh, m["next_row"] + 1, m, prefix=f"{s}_dcf_", title_text=f"DCF ({s})", **dcf_args)
        built[s] = (m, d)
    section(ws, row, title_text, 9)
    hdr = row + 1
    cols = ["Final-year revenue ($m)", "Final-year EBITDA margin (%)", "Enterprise value ($m)", "Equity value ($m)",
            "Value per share, Gordon ($)", "Value per share, exit multiple ($)", "Terminal value share of EV (%)",
            "Largest cash shortfall ($m)"]
    header(ws, hdr, ["Case"] + cols)
    keys = [("ts_revenue_final", "usd"), ("ts_ebitda_margin_final", "pct"), ("dcf_ev", "usd"), ("dcf_equity", "usd"),
            ("dcf_per_share", "usd2"), ("dcf_per_share_exit", "usd2"), ("dcf_tv_share", "pct"),
            ("ts_max_shortfall", "usd")]
    r = hdr + 1
    first = r
    for s in scenarios:
        ws.cell(row=r, column=1, value=f"{s.capitalize()} case")
        for j, (k, fmt) in enumerate(keys):
            _f(ws, f"{get_column_letter(2 + j)}{r}", f"={s}_{k}", fmt)
        define_name(wb, f"{s}_value_per_share", _abs(ws, f"F{r}"))
        r += 1
    out = {"first_row": first, "last_row": r - 1, "sheets": {s: built[s][0]["sheet"] for s in scenarios},
           "models": built}
    if live_prefix and f"{live_prefix}per_share" in _names_in(wb) and tuple(scenarios) == SCENARIOS:
        ws.cell(row=r, column=1, value="Selected case in the live model").font = Font(name=FONT, bold=True)
        _f(ws, f"F{r}", f"={live_prefix}per_share", "usd2")
        _f(ws, f"G{r}", f"={live_prefix}per_share_exit", "usd2")
        out["live_row"] = r
        if "Checks" in wb.sheetnames:
            add_check(wb, "Live model equals the pinned copy of the selected case (value per share)",
                      f"={live_prefix}per_share-CHOOSE(scenario,base_dcf_per_share,bull_dcf_per_share,"
                      f"bear_dcf_per_share)")
        r += 1
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 36)
    for j in range(len(cols)):
        L = get_column_letter(2 + j)
        ws.column_dimensions[L].width = max(ws.column_dimensions[L].width or 0, 16)
    out["next_row"] = r + 1
    return out


# --------------------------------------------------------------------------- valuation method selection and weighting
METHODS = {
    "dcf": "Discounted cash flow (from the statements)",
    "trading_comps": "Trading comparables",
    "precedents": "Precedent transactions",
    "sotp": "Sum of the parts",
    "nav": "Net asset value / asset-based",
    "ddm": "Dividend discount",
    "excess_return": "Excess return (residual income)",
    "lbo": "LBO (what a financial sponsor could pay)",
}
FACTORS = [("data_quality", "Data quality"), ("comparability", "Comparability"),
           ("tv", "Terminal-value dependence"), ("stage", "Stage fit"), ("context", "Control / minority fit")]
FINANCIALS = ("bank", "insurance")
ASSET_HEAVY = ("reit", "asset_heavy", "holding", "bank", "insurance")
STAGE_FIT = {
    "early": {"dcf": .6, "trading_comps": .8, "precedents": .6, "sotp": .5, "nav": .3, "ddm": .2, "excess_return": .5,
              "lbo": .2},
    "growth": {"dcf": .9, "trading_comps": 1, "precedents": .8, "sotp": .8, "nav": .4, "ddm": .5, "excess_return": .8,
               "lbo": .5},
    "mature": {"dcf": 1, "trading_comps": 1, "precedents": 1, "sotp": 1, "nav": .8, "ddm": 1, "excess_return": 1,
               "lbo": 1},
    "distressed": {"dcf": .5, "trading_comps": .5, "precedents": .5, "sotp": .6, "nav": 1, "ddm": .2,
                   "excess_return": .5, "lbo": .4},
}
STAGE_WHY = {"early": "early stage: cash flows are far out and uncertain, multiples rest on revenue",
             "growth": "growth stage: drivers are observable but margins are not yet at steady state",
             "mature": "mature: cash flows, peers and deals are all informative",
             "distressed": "distressed: value rests on assets and recovery more than on going-concern cash flows"}
CONTEXT_FIT = {
    "control": {"dcf": 1, "trading_comps": .8, "precedents": 1, "sotp": 1, "nav": 1, "ddm": 1, "excess_return": 1,
                "lbo": 1},
    "minority": {"dcf": 1, "trading_comps": 1, "precedents": .5, "sotp": .9, "nav": .8, "ddm": 1, "excess_return": 1,
                 "lbo": .3},
}
CONTEXT_WHY = {
    ("control", "trading_comps"): "share prices are minority prices; a buyer of control pays a premium over them",
    ("control", "precedents"): "deal multiples include the control premium a buyer pays",
    ("minority", "precedents"): "deal multiples include a control premium a minority holder does not get",
    ("minority", "lbo"): "a minority holder cannot lever up or sell the company",
    ("minority", "nav"): "a minority holder cannot realise the assets",
}
COMPARABILITY = {"high": 1.0, "medium": .7, "low": .4}


def select_methods(profile: dict) -> dict:
    """Rules deciding which valuation methods fit a company, and the default score of each weighting factor.

    profile keys (all optional): sector general|bank|insurance|reit|asset_heavy|holding; stage early|growth|mature|
    distressed; context minority|control; drivers_traceable (cash flows tie to observable drivers); positive_ebitda;
    n_peers, peer_comparability high|medium|low; n_precedents, precedent_comparability, precedents_recent (most
    within ~5 years); distinct_segments (business lines with different economics and peers); sponsor_relevant;
    pays_dividends; reliable_asset_values (appraisals or marks); tv_share (estimate of the DCF terminal value share,
    used only to pre-fill the weights; the workbook recomputes it live).
    Returns {method: {"applies", "role" (primary | cross-check | floor | not used), "reason",
    "factors": {factor: (score, why)}}}."""
    p = {"sector": "general", "stage": "mature", "context": "minority", "drivers_traceable": True,
         "positive_ebitda": True, "n_peers": 0, "peer_comparability": "medium", "n_precedents": 0,
         "precedent_comparability": "medium", "precedents_recent": True, "distinct_segments": 1,
         "sponsor_relevant": False, "pays_dividends": False, "reliable_asset_values": False, **profile}
    sector, stage, ctx = p["sector"], p["stage"], p["context"]
    for k, ok in (("stage", STAGE_FIT), ("context", CONTEXT_FIT), ("peer_comparability", COMPARABILITY),
                  ("precedent_comparability", COMPARABILITY)):
        if p[k] not in ok:
            raise ValueError(f"select_methods: {k} must be one of {list(ok)}, not {p[k]!r}")
    fin = sector in FINANCIALS
    out = {}

    def put(k, applies, role, reason):
        out[k] = {"applies": applies, "role": role if applies else "not used", "reason": reason}

    if fin:
        put("dcf", False, "", "Banks and insurers: debt is raw material, not financing, so unlevered free cash flow "
            "and WACC are not meaningful; value equity directly (dividend discount, excess return)")
    elif not p["drivers_traceable"]:
        put("dcf", False, "", "Cash flows cannot be tied to observable drivers (volumes, capacity, prices, "
            "customers); a DCF would rest on an assumed growth rate. Rely on market methods")
    else:
        put("dcf", True, "primary", "Cash flows tie to operating drivers that are forecast in the integrated "
            "statements" + ("; near-term cash flow is negative, so watch the terminal value share"
                            if not p["positive_ebitda"] else ""))
    n = p["n_peers"]
    if n < 3:
        put("trading_comps", False, "", f"Only {n} listed peers with similar economics; fewer than 3 gives no "
            "meaningful range")
    else:
        basis = ("P/E and price / tangible book" if fin else
                 "EV / revenue (EBITDA is negative or not yet representative)" if not p["positive_ebitda"]
                 else "EV / EBITDA")
        put("trading_comps", True, "primary", f"{n} listed peers; use {basis}, median and interquartile range")
    n = p["n_precedents"]
    if n < 3:
        put("precedents", False, "", f"Only {n} comparable transactions; fewer than 3 gives no meaningful range")
    else:
        put("precedents", True, "primary" if ctx == "control" else "cross-check",
            f"{n} comparable transactions" + ("" if ctx == "control" else
                                               "; prices include a control premium, so a cross-check here"))
    if p["distinct_segments"] >= 2:
        put("sotp", True, "primary", f"{p['distinct_segments']} business lines with different growth, margins and "
            "peer multiples; value each on its own peers and add them up")
    else:
        put("sotp", False, "", "One business line; a sum of the parts adds nothing")
    if sector in ASSET_HEAVY or stage == "distressed" or p["reliable_asset_values"]:
        put("nav", True, "primary" if sector in ("reit", "asset_heavy", "holding") or stage == "distressed"
            else "cross-check", "Value sits in separable assets with observable values (" +
            ("distressed: recovery value" if stage == "distressed" else
             {"reit": "property appraisals", "asset_heavy": "reserves, fleet or plant valuations",
              "holding": "listed and private holdings", "bank": "tangible book value",
              "insurance": "embedded value / book value"}.get(sector, "appraisals or marks")) + ")")
    else:
        put("nav", False, "", "Value comes from operating cash flows, not separable assets")
    if fin and p["pays_dividends"]:
        put("ddm", True, "primary", "Regulated capital caps what can be paid out; dividends are the cash equity "
            "holders receive")
    else:
        put("ddm", False, "", "Not a bank or insurer paying regular dividends" if not fin else
            "Pays no regular dividend")
    if fin:
        put("excess_return", True, "primary", "Value = book equity + present value of (return on equity - cost of "
            "equity) x book equity; ties value to regulatory capital")
    else:
        put("excess_return", False, "", "Used for banks and insurers, where book equity is the operating capital")
    if fin:
        put("lbo", False, "", "Financial institutions are not leveraged-buyout candidates")
    elif p["sponsor_relevant"]:
        put("lbo", True, "floor", "A financial sponsor could buy it (stable cash flow, debt capacity): what it can "
            "pay at target leverage and return is a floor in a sale; shown, not weighted")
    else:
        put("lbo", False, "", "Not a realistic sponsor target (cash flow, size or leverage capacity)")

    tvs = p.get("tv_share")
    for k, m in out.items():
        f = {}
        if k == "dcf":
            f["data_quality"] = (.9, "drivers sourced in the assumption book") if p.get("drivers_sourced", True) \
                else (.6, "drivers partly judgement")
        elif k == "trading_comps":
            f["data_quality"] = (min(1.0, p["n_peers"] / 6), f"{p['n_peers']} peers (6 or more scores 1.0)")
        elif k == "precedents":
            rec = 1.0 if p["precedents_recent"] else .6
            f["data_quality"] = (round(min(1.0, p["n_precedents"] / 6) * rec, 4),
                                 f"{p['n_precedents']} deals" + ("" if p["precedents_recent"] else
                                                                 ", mostly older than 5 years (x0.6)"))
        elif k == "nav":
            f["data_quality"] = (.9, "appraised or marked asset values") if p["reliable_asset_values"] or \
                sector in ("reit", "holding") else (.6, "book values, no recent appraisal")
        else:
            f["data_quality"] = (.8, "segment / regulatory disclosures are adequate")
        if k == "trading_comps":
            f["comparability"] = (COMPARABILITY[p["peer_comparability"]], f"{p['peer_comparability']} similarity of "
                                  "peers' business mix, growth and margins")
        elif k == "precedents":
            f["comparability"] = (COMPARABILITY[p["precedent_comparability"]], f"{p['precedent_comparability']} "
                                  "similarity of targets and deal conditions")
        else:
            f["comparability"] = (1.0, "not a peer-based method")
        if k == "dcf":
            f["tv"] = (None, "live: 1.0 when terminal value is at or below the threshold share of EV, falling to the "
                       "floor as it approaches 100%")
        else:
            f["tv"] = (1.0, "value does not hinge on a DCF terminal value")
        f["stage"] = (STAGE_FIT[stage][k], STAGE_WHY[stage])
        f["context"] = (CONTEXT_FIT[ctx][k], CONTEXT_WHY.get((ctx, k), f"{ctx} context: no adjustment"))
        m["factors"] = f
    out["_profile"] = p
    out["_tv_share_estimate"] = tvs
    return out


def tv_factor(tv_share: float, ok: float = .6, floor: float = .2) -> float:
    """DCF terminal-value dependence factor: 1 at or below `ok`, linear down to `floor` at 100%."""
    return max(floor, min(1.0, 1 - (tv_share - ok) / (1 - ok) * (1 - floor)))


def rule_weights(sel: dict, methods: list[str], tv_share: float | None = None, ok=.6, floor=.2) -> dict:
    """Normalised product of factor scores for the weighted methods (floors excluded)."""
    score = {}
    for k in methods:
        m = sel[k]
        if not m["applies"] or m["role"] == "floor":
            continue
        s = 1.0
        for fk, (v, _) in m["factors"].items():
            s *= tv_factor(tv_share if tv_share is not None else ok, ok, floor) if fk == "tv" and v is None else v
        score[k] = s
    tot = sum(score.values())
    return {k: (v / tot if tot else 0.0) for k, v in score.items()}


def _round_weights(w: dict, step: float = .05) -> dict:
    if not w:
        return {}
    r = {k: round(v / step) * step for k, v in w.items()}
    big = max(w, key=w.get)
    r[big] = round(r[big] + 1 - sum(r.values()), 10)
    return {k: round(v, 10) for k, v in r.items()}


@_tells_unused(lambda a: ({"methods": [dict.fromkeys(("key", "label", "low", "high", "mid"))],
                           "profile": dict.fromkeys(_PROFILE), "marker": dict.fromkeys(("label", "value"))}, []))
def valuation_summary(ws, row, methods, profile, marker=None, tv_share_name="dcf_tv_share", tv_ok=.6, tv_floor=.2,
                      title_text="Valuation summary") -> dict:
    """Decide which methods fit, weight the ones that do, and show the weighted value per share and a football
    field. methods: [{"key": "dcf" | "trading_comps" | "precedents" | "sotp" | "nav" | "ddm" | "excess_return" |
    "lbo", "label": optional, "low": "=formula", "high": "=formula", "mid": optional "=formula" (default the
    average)}] in value per share. profile: see select_methods. marker: {"label", "value"} for the football field.

    Writes: (1) every method with fits / role / why; (2) the weighting table: the factor scores (blue, editable, each
    with its reason), their product, the rule-based weight (live; the DCF terminal-value factor reads tv_share_name),
    the weight used (blue input, pre-filled with the rule-based weight rounded to 5%) and the justification;
    (3) weighted value per share low / mid / high (names weighted_value_low, weighted_value_per_share,
    weighted_value_high); (4) a football field with the weighted range and the marker. Methods the rules exclude are
    listed with the reason and never enter the weighting; an LBO is shown as a floor, not weighted. Check: weights
    used sum to 100%. A method the rules say fits but that was not built is listed as a gap."""
    wb = ws.parent
    sel = select_methods(profile)
    given = {m["key"]: m for m in methods}
    bad = [k for k in given if k not in METHODS]
    if bad:
        raise ValueError(f"valuation_summary: unknown methods {bad}; use {list(METHODS)}")
    have = _names_in(wb)
    tvs_live = tv_share_name if tv_share_name and tv_share_name.lower() in have else None
    r = row
    section(ws, r, f"{title_text}: which methods fit, and why", 4)
    r += 1
    header(ws, r, ["Method", "Fits?", "Role", "Why"])
    r += 1
    gaps = []
    for k, lab in METHODS.items():
        m = sel[k]
        built = k in given
        fits = "Yes" if m["applies"] else "No"
        if m["applies"] and not built:
            fits = "Yes, not built"
            gaps.append(k)
        if not m["applies"] and built:
            fits = "No (built, not weighted)"
        ws.cell(row=r, column=1, value=given.get(k, {}).get("label") or lab)
        ws.cell(row=r, column=2, value=fits)
        ws.cell(row=r, column=3, value=m["role"])
        ws.cell(row=r, column=4, value=m["reason"]).alignment = Alignment(wrap_text=True, vertical="top")
        r += 1
    r += 1
    section(ws, r, "Weighting parameters", 4)
    r += 1
    header(ws, r, ["Parameter", "Value", "Source / justification"])
    r += 1
    ws.cell(row=r, column=1, value="Terminal value share of EV above which the DCF weight falls (%)")
    input_cell(ws, f"B{r}", tv_ok, "pct", name="val_tv_ok")
    ws.cell(row=r, column=3, value="Judgement: beyond ~60% of EV in the terminal value, the answer mostly rests on "
            "the growth / exit assumption (Damodaran; McKinsey Valuation, continuing value)")
    r += 1
    ws.cell(row=r, column=1, value="Lowest DCF terminal-value factor (x)")
    input_cell(ws, f"B{r}", tv_floor, "0.00;(0.00)", name="val_tv_floor")
    ws.cell(row=r, column=3, value="Judgement: a DCF keeps some weight while its drivers are sourced")
    r += 2

    weighted = [k for k in METHODS if k in given and sel[k]["applies"] and sel[k]["role"] != "floor"]
    if not weighted:
        raise ValueError("valuation_summary: none of the methods given fits this profile; see select_methods()")
    tv_est = sel["_tv_share_estimate"]
    pre = _round_weights(rule_weights(sel, weighted, tv_est, tv_ok, tv_floor))
    section(ws, r, "Weighting: factor scores (0 to 1, editable), rule-based weight and weight used", 14)
    r += 1
    hdr = r
    header(ws, hdr, ["Method", "Low ($/share)", "High ($/share)", "Mid ($/share)"] + [f[1] for f in FACTORS]
           + ["Score (product)", "Rule-based weight (%)", "Weight used (%)", "Weighted mid ($/share)",
              "Source / justification"])
    r += 1
    first = r
    for k in weighted:
        m, g = sel[k], given[k]
        ws.cell(row=r, column=1, value=g.get("label") or METHODS[k])
        _f(ws, f"B{r}", g["low"], "usd2")
        _f(ws, f"C{r}", g["high"], "usd2")
        _f(ws, f"D{r}", g.get("mid") or f"=AVERAGE(B{r}:C{r})", "usd2")
        why = []
        for j, (fk, flab) in enumerate(FACTORS):
            c = get_column_letter(5 + j)
            v, reason = m["factors"][fk]
            if fk == "tv" and v is None:
                if tvs_live:
                    _f(ws, f"{c}{r}", f"=MAX(val_tv_floor,MIN(1,1-({tvs_live}-val_tv_ok)/(1-val_tv_ok)*"
                                      f"(1-val_tv_floor)))", "0.00;(0.00)")
                else:
                    input_cell(ws, f"{c}{r}", tv_factor(tv_est if tv_est is not None else tv_ok, tv_ok, tv_floor),
                               "0.00;(0.00)")
                    reason = "no live terminal value share found; estimate used"
            else:
                input_cell(ws, f"{c}{r}", v, "0.00;(0.00)")
            why.append(f"{flab}: {reason}")
        _f(ws, f"J{r}", f"=PRODUCT(E{r}:I{r})", "0.000;(0.000)")
        input_cell(ws, f"L{r}", pre[k], "pct")
        _f(ws, f"M{r}", f"=L{r}*D{r}", "usd2")
        ws.cell(row=r, column=14, value=f"{m['reason']}. " + "; ".join(why)).alignment = Alignment(
            wrap_text=True, vertical="top")
        r += 1
    last = r - 1
    for rr in range(first, last + 1):
        _f(ws, f"K{rr}", f"=IF(SUM($J${first}:$J${last})=0,0,J{rr}/SUM($J${first}:$J${last}))", "pct")
    ws.cell(row=r, column=1, value="Total").font = Font(name=FONT, bold=True)
    _f(ws, f"K{r}", f"=SUM(K{first}:K{last})", "pct", total=True)
    _f(ws, f"L{r}", f"=SUM(L{first}:L{last})", "pct", total=True)
    define_name(wb, "valuation_weights_total", _abs(ws, f"L{r}"))
    tot_row = r
    r += 2
    W = f"$L${first}:$L${last}"
    res = {}
    for key, lab, col in (("weighted_value_low", "Weighted value per share, low ($)", "B"),
                          ("weighted_value_per_share", "Weighted value per share, mid ($)", "D"),
                          ("weighted_value_high", "Weighted value per share, high ($)", "C")):
        ws.cell(row=r, column=1, value=lab).font = Font(name=FONT, bold=True)
        _f(ws, f"B{r}", f"=SUMPRODUCT({W},${col}${first}:${col}${last})", "usd2", total=True)
        define_name(wb, key, _abs(ws, f"B{r}"))
        res[key] = f"{_q(ws.title)}!B{r}"
        r += 1
    ws.cell(row=r, column=1, value="Largest gap between weight used and rule-based weight (%)")
    _f(ws, f"B{r}", f"=SUMPRODUCT(MAX(ABS(L{first}:L{last}-K{first}:K{last})))", "pct")
    r += 1
    floors = [k for k in given if sel[k]["applies"] and sel[k]["role"] == "floor"]
    for k in floors:
        ws.cell(row=r, column=1, value=f"Weighted value minus {METHODS[k]} low ($/share)")
        lo = given[k]["low"].lstrip("=")
        _f(ws, f"B{r}", f"=weighted_value_per_share-({lo})", "usd2")
        r += 1
    if gaps:
        ws.cell(row=r, column=1, value="Methods that fit but were not built: " + ", ".join(METHODS[k] for k in gaps)
                ).font = Font(name=FONT, bold=True, color="C00000")
        r += 1
    if "Checks" in wb.sheetnames:
        add_check(wb, "Valuation weights used sum to 100%", f"={_q(ws.title)}!L{tot_row}-1")
    r += 1
    ff_methods = [{"label": ws.cell(row=rr, column=1).value, "low": f"=B{rr}", "high": f"=C{rr}"}
                  for rr in range(first, last + 1)]
    ff_methods += [{"label": given[k].get("label") or METHODS[k], "low": given[k]["low"], "high": given[k]["high"]}
                   for k in floors]
    ff_methods.append({"label": "Weighted value (low to high)", "low": "=weighted_value_low",
                       "high": "=weighted_value_high"})
    ff = football_field(ws, r, ff_methods, marker=marker, title_text=f"{title_text}: football field",
                        anchor=f"F{r}")
    for c, w in zip("ABCDEFGHIJKLMN", (44, 14, 14, 14, 12, 13, 13, 11, 12, 12, 14, 13, 14, 80)):
        ws.column_dimensions[c].width = max(ws.column_dimensions[c].width or 0, w)
    return {"selection": {k: v for k, v in sel.items() if not k.startswith("_")}, "weighted": weighted,
            "prefilled_weights": pre, "first_row": first, "last_row": last, "total_row": tot_row, "gaps": gaps,
            "floors": floors, "football_field": ff, "names": res, "next_row": ff["next_row"]}


# --------------------------------------------------------------------------- share count and model alerts
def diluted_shares(ws, row, basic="basic_shares", price="share_price", options=(), rsus=None, converts=(),
                   name="diluted_shares", title_text="Diluted shares (treasury stock method)") -> dict:
    """Fully diluted share count from named inputs: basic shares + in-the-money options under the treasury stock
    method (n x (1 - strike / price)) + RSUs + convertibles that are in the money (if-converted). options:
    [(count_name, strike_name)], converts: [(shares_name, conversion_price_name)]. Defines `name`."""
    wb = ws.parent
    section(ws, row, title_text, 3)
    r = row + 1
    header(ws, r, ["Component", "Shares (m)", "Note"])
    r += 1
    first = r
    ws.cell(row=r, column=1, value="Basic shares outstanding (m)")
    _f(ws, f"B{r}", f"={basic}", "num")
    r += 1
    for i, (n_, k_) in enumerate(options, 1):
        ws.cell(row=r, column=1, value=f"Options tranche {i}: net new shares (m)")
        _f(ws, f"B{r}", f"=IF({price}>{k_},{n_}*(1-{k_}/{price}),0)", "num")
        ws.cell(row=r, column=3, value="Treasury stock method: exercise proceeds buy back shares at the price")
        r += 1
    if rsus:
        ws.cell(row=r, column=1, value="Restricted stock units (m)")
        _f(ws, f"B{r}", f"={rsus}", "num")
        r += 1
    for i, (sh_, cp_) in enumerate(converts, 1):
        ws.cell(row=r, column=1, value=f"Convertible {i}: shares if converted (m)")
        _f(ws, f"B{r}", f"=IF({price}>{cp_},{sh_},0)", "num")
        ws.cell(row=r, column=3, value="Counted only when in the money (dilutive)")
        r += 1
    ws.cell(row=r, column=1, value="Diluted shares (m)").font = Font(name=FONT, bold=True)
    _f(ws, f"B{r}", f"=SUM(B{first}:B{r - 1})", "num", total=True)
    define_name(wb, name, _abs(ws, f"B{r}"))
    return {"cell": f"{_q(ws.title)}!B{r}", "next_row": r + 2}


def alerts(wb, model: dict, dcf: dict | None = None, sheet: str = "Alerts") -> dict:
    """Banker sanity alerts on the forecast (they warn, they do not fail the master check): revenue growth fades,
    capex covers depreciation while growing, growth and margins rarely rise together, terminal growth at or below
    the risk-free rate, terminal value share of EV, the revolver never short. Each row shows the test and REVIEW or
    OK; thresholds are labelled constants on the Checks tab."""
    ws = wb[sheet] if sheet in wb.sheetnames else wb.create_sheet(
        sheet, index=wb.sheetnames.index("Checks") if "Checks" in wb.sheetnames else None)
    ws.sheet_view.showGridLines = False
    title(ws, "Model alerts: tests a reviewer would run (REVIEW = look again; they do not fail the model)")
    header(ws, 3, ["Alert", "Measured", "Status", "Why it matters"])
    msh, rows, cols = model["sheet"], model["rows"], model["cols"]
    F0, L = cols[0], cols[-1]
    rng = lambda k, a=F0, b=L: f"'{msh}'!{a}{rows[k]}:{b}{rows[k]}"  # noqa: E731
    cell = lambda k, c: f"'{msh}'!{c}{rows[k]}"  # noqa: E731
    tv_max = model_constant(wb, "alert_tv_share_max", "Alert: terminal value share of EV above (%)", 0.75, "pct")
    r = 4
    out = {}

    def add(key, label, measured, ok_expr, why, fmt="num"):
        nonlocal r
        ws.cell(row=r, column=1, value=label)
        _f(ws, f"B{r}", measured, fmt)
        _f(ws, f"C{r}", f'=IF({ok_expr.format(v=f"B{r}")},"OK","REVIEW")')
        ws.cell(row=r, column=4, value=why)
        out[key] = f"'{sheet}'!C{r}"
        r += 1
    add("growth_fades", "Final-year revenue growth minus first-year growth (pp)",
        f"={cell('growth', L)}-{cell('growth', F0)}", "{v}<=0",
        "Growth should generally fade toward a steady state (BIWS)", "pct")
    add("capex_vs_dep", "Forecast years where additions are below depreciation while revenue grows (#)",
        f"=SUMPRODUCT(--({rng('additions')}<{rng('dep')}),--({rng('growth')}>0))", "{v}=0",
        "A growing business usually invests more than it depreciates", "int")
    if len(cols) > 1:
        add("growth_and_margin", "Years where revenue growth and EBITDA margin both rise (#)",
            f"=SUMPRODUCT(--({rng('growth', cols[1], L)}>{rng('growth', F0, cols[-2])}),"
            f"--({rng('ebitda_margin', cols[1], L)}>{rng('ebitda_margin', F0, cols[-2])}))", "{v}=0",
            "Growth and margins rarely rise at the same time; check the drivers", "int")
    add("shortfall", "Largest cash shortfall below minimum after the revolver ($m)",
        f"=MAX({rng('shortfall')})", "{v}=0", "The plan needs more funding than the revolver provides", "usd")
    if dcf:
        p = dcf.get("names", {}).get("tv_share", "dcf_tv_share").rsplit("tv_share", 1)[0]
        add("tv_share", "Terminal value share of enterprise value (%)", f"={p}tv_share", f"{{v}}<={tv_max}",
            "Most of the value rests on the terminal assumptions; extend the forecast or cross-check", "pct")
        dr, dn = dcf["rows"], dcf["sheet_name"]
        add("g_vs_rf", "Terminal growth minus the risk-free rate (pp)", f"='{dn}'!B{dr['g']}-'{dn}'!B{dr['rf']}",
            "{v}<=0", "Long-run growth above the risk-free rate implies outgrowing the economy forever (Damodaran)",
            "pct")
    ws.column_dimensions["A"].width = 70
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 10
    ws.column_dimensions["D"].width = 70
    return {"sheet": sheet, "status": out}


# --------------------------------------------------------------------------- LBO: returns and the sponsor floor
LBO_NAMES = {"entry_multiple": "lbo_entry_multiple", "ltm_ebitda": "lbo_ltm_ebitda", "fees": "lbo_fees_pct",
             "exit_multiple": "lbo_exit_multiple", "irr_low": "lbo_irr_low", "irr_high": "lbo_irr_high",
             "tax": "tax_rate", "debt": "total_debt", "cash": "cash", "shares": "diluted_shares"}


LBO_OPTION_NAMES = {"min_cash": "min_cash", "revolver_limit": "revolver_limit", "revolver_rate": "revolver_rate",
                    "rollover": "mgmt_rollover", "recap_year": "recap_year", "recap_amount": "recap_amount"}


@_tells_unused(lambda a: (
    {"names": dict.fromkeys(LBO_NAMES), "options": dict.fromkeys(LBO_OPTION_NAMES),
     "tranches": [dict.fromkeys(("label", "multiple", "rate", "amort", "sweep", "pik"))]}, []))
def lbo(ws, row, model: dict, tranches: list[dict], names: dict | None = None, title_text="LBO",
        options: dict | None = None, debt_scale: str | None = None, support: bool = False) -> dict:
    """Leveraged buyout on the integrated model's operating forecast (EBITDA, depreciation, capex and working
    capital linked from it).

    tranches (senior first): [{"label": "Term Loan A", "multiple": "tla_x", "rate": "tla_rate",
      "amort": "tla_amort" (share of the original amount repaid each year, optional), "sweep": True,
      "pik": True (interest is added to the balance instead of paid in cash, optional)}, ...]; each value
      is a named input. Sources & uses: purchase EV = entry multiple x LTM EBITDA, fees on EV; debt = multiple x LTM
      EBITDA per tranche; sponsor equity funds the rest. Each year: interest on opening balances (no circularity),
      cash taxes on EBIT less interest, levered free cash flow, mandatory amortisation, then a cash sweep down the
      tranches in order. Exit at the exit multiple on final-year EBITDA; IRR and MOIC with no interim dividends.
    options (all optional, each a named input that is zero when off): {"min_cash": cash funded at close and kept,
      "revolver_limit" + "revolver_rate": a revolver that is drawn when cash would fall below the minimum and repaid
      first, "rollover": management's share of the equity cheque, "recap_year" + "recap_amount": new debt raised in
      that year and paid out as a dividend}. With none of them the schedule is the plain one above.
    debt_scale: a cell holding a factor that scales every tranche (leverage sensitivities). support=True builds a
      scenario block for the sensitivity tables: no workbook names, checks, ability to pay or frozen panes.
    Ability to pay: the most a sponsor could pay for the target to earn irr_high / irr_low (the LBO floor range),
    as EV and value per share after the target's net debt. Names: lbo_irr, lbo_moic,
    lbo_max_ev_at_hurdle_high / lbo_max_ev_at_hurdle_low (the most to pay at the higher / lower return hurdle),
    lbo_floor_low / lbo_floor_high ($ per share). Needs the names in LBO_NAMES (override with names=)."""
    wb = ws.parent
    N = {**LBO_NAMES, **(names or {})}
    o = dict(options or {})
    have = _names_in(wb)
    need = [v for v in N.values()] + [t[k] for t in tranches for k in ("multiple", "rate", "amort") if t.get(k)] + \
        list(o.values())
    missing = [x for x in need if x.lower() not in have]
    if missing:
        raise ValueError(f"lbo: define these named inputs first: {', '.join(missing)}")
    msh, mrow, cols = model["sheet"], model["rows"], model["cols"]
    labels = model["labels"]
    F0, L = cols[0], cols[-1]
    width = len(cols) + 2
    link = lambda k, c: f"'{msh}'!{c}{mrow[k]}"  # noqa: E731
    scale = f"*{debt_scale}" if debt_scale else ""
    r = row
    rows: dict[str, int] = {}
    late: list = []                                           # year-by-year rows, written once every row is placed

    def one(key, label, expr, fmt="usd", total=False):
        nonlocal r
        rows[key] = r
        ws.cell(row=r, column=1, value=label)
        _f(ws, f"B{r}", expr, fmt, total=total)
        r += 1
        return f"B{rows[key]}"

    def line(key, label, fn, fmt="usd", total=False):
        nonlocal r
        rows[key] = r
        ws.cell(row=r, column=1, value=label)
        late.append((r, fmt, total, fn))
        r += 1

    def flush():
        for rr, fmt, total, fn in late:
            for i, c in enumerate(cols):
                _f(ws, f"{c}{rr}", fn(c, cols[i - 1] if i else None), fmt, total=total)
    section(ws, r, f"{title_text}: sources and uses at entry", 4)
    r += 1
    ev = one("ev", "Purchase enterprise value ($m)", f"={N['entry_multiple']}*{N['ltm_ebitda']}")
    fees = one("fees", "Transaction and financing fees ($m)", f"={ev}*{N['fees']}")
    mc = one("min_cash_use", "Cash left on the balance sheet at close ($m)", f"={o['min_cash']}") \
        if "min_cash" in o else None
    uses = one("uses", "Total uses ($m)", f"={ev}+{fees}" + (f"+{mc}" if mc else ""), total=True)
    debt_cells = []
    for i, t in enumerate(tranches):
        debt_cells.append(one(f"src_{i}", f"{t['label']} ($m)", f"={t['multiple']}*{N['ltm_ebitda']}{scale}"))
    eq = one("equity", "Equity: sponsor and management ($m)" if "rollover" in o else "Sponsor equity ($m)",
             f"={uses}-" + "-".join(debt_cells) if debt_cells else f"={uses}")
    one("sources", "Total sources ($m)", "=" + "+".join(debt_cells + [eq]), total=True)
    seq = eq
    if "rollover" in o:
        mg = one("mgmt", "of which management rolls over ($m)", f"=MAX(0,{eq})*{o['rollover']}")
        seq = one("sponsor_eq", "Sponsor equity ($m)", f"={eq}-{mg}")
    else:
        rows["sponsor_eq"] = rows["equity"]
    one("lev", "Total debt / LTM EBITDA (x)", "=(" + "+".join(debt_cells or ["0"]) + f")/{N['ltm_ebitda']}", "x")
    one("eq_share", "Sponsor equity share of sources (%)", f"={seq}/{uses}", "pct")
    r += 1
    section(ws, r, f"{title_text}: cash flow and debt paydown", width)
    r += 1
    hdr = r
    header(ws, hdr, ["Line item", "Entry"] + labels)
    r += 1
    pik = {i for i, t in enumerate(tranches) if t.get("pik")}
    cash_in = [i for i in range(len(tranches)) if i not in pik]          # tranches that pay cash interest
    rt = next((i for i in cash_in if tranches[i].get("sweep")), cash_in[0] if cash_in else None)   # recap goes here
    line("ebitda", "EBITDA ($m)", lambda c, p: f"={link('ebitda', c)}")
    bal_open, closing = {}, {}
    for i, t in enumerate(tranches):
        bal_open[i] = r
        ws.cell(row=r, column=1, value=f"{t['label']}: opening balance ($m)")
        r += 1
    if "revolver_limit" in o:
        rev_open = r
        ws.cell(row=r, column=1, value="Revolver: opening balance ($m)")
        r += 1
    cash_row = None                                           # placed below; opening cash is the previous column's

    def cash_before(c, p):
        return f"{p}{cash_row}" if p else f"$B${cash_row}"
    rev_rate = o.get("revolver_rate")
    line("interest", "Cash interest on opening balances ($m, negative)",
         lambda c, p: "=-(" + "+".join([f"{c}{bal_open[i]}*{tranches[i]['rate']}" for i in cash_in] +
                                       ([f"{c}{rev_open}*{rev_rate}"] if "revolver_limit" in o and rev_rate else []) or
                                       ["0"]) + ")")
    if pik:
        line("pik_int", "Interest added to the balance, not paid in cash ($m, negative)",
             lambda c, p: "=-(" + "+".join(f"{c}{bal_open[i]}*{tranches[i]['rate']}" for i in sorted(pik)) + ")")
    line("tax", "Cash taxes on EBIT less interest ($m, negative)",
         lambda c, p: f"=-MAX(0,{c}{rows['ebitda']}-{link('dep', c)}+{c}{rows['interest']}" +
         (f"+{c}{rows['pik_int']}" if pik else "") + f")*{N['tax']}")
    line("capex", "Capital expenditure ($m, negative)", lambda c, p: f"=-{link('additions', c)}")
    line("nwc", "(Increase) / decrease in working capital ($m)", lambda c, p: f"={link('cf_nwc', c)}")
    line("fcf", "Levered free cash flow ($m)", lambda c, p: "=" + "+".join(f"{c}{rows[k]}" for k in
                                                                          ("ebitda", "interest", "tax", "capex", "nwc")),
         total=True)
    mand = {}
    for i, t in enumerate(tranches):
        if t.get("amort") and i not in pik:
            mand[i] = r
            line(f"mand_{i}", f"{t['label']}: scheduled repayment ($m, negative)",
                 lambda c, p, i=i, t=t: f"=-MIN({c}{bal_open[i]},$B${rows[f'src_{i}']}*{t['amort']})")
    mands = lambda c: "".join(f"+{c}{mand[i]}" for i in mand)  # noqa: E731
    mcr = o.get("min_cash")
    rev_rows = {}
    if "revolver_limit" in o:
        lim = o["revolver_limit"]
        pre = lambda c, p: f"({cash_before(c, p)}+{c}{rows['fcf']}{mands(c)})"  # noqa: E731
        line("rev_draw", "Revolver: drawn to keep the minimum cash ($m)",
             lambda c, p: f"=MIN(MAX(0,{mcr or 0}-{pre(c, p)}),MAX(0,{lim}-{c}{rev_open}))")
        line("rev_repay", "Revolver: repaid from cash above the minimum ($m, negative)",
             lambda c, p: f"=-MIN({c}{rev_open},MAX(0,{pre(c, p)}-{mcr or 0}))")
        rev_rows = {"draw": rows["rev_draw"], "repay": rows["rev_repay"]}
        line("rev_close", "Revolver: closing balance ($m)",
             lambda c, p: f"={c}{rev_open}+{c}{rows['rev_draw']}+{c}{rows['rev_repay']}")
    line("avail", "Cash available for the sweep ($m)",
         lambda c, p: f"=MAX(0,{cash_before(c, p)}+{c}{rows['fcf']}{mands(c)}" + (f"-{mcr}" if mcr else "") +
         (f"+{c}{rows['rev_repay']}" if rev_rows else "") + ")")
    sweep = {}
    used = []
    for i, t in enumerate(tranches):
        if not t.get("sweep") or i in pik:
            continue
        sweep[i] = r
        prior = "".join(f"+{{c}}{sweep[j]}" for j in used)
        line(f"sweep_{i}", f"{t['label']}: cash sweep ($m, negative)",
             lambda c, p, i=i, prior=prior: f"=-MIN({c}{bal_open[i]}" + (f"+{c}{mand[i]}" if i in mand else "") +
             f",{c}{rows['avail']}" + prior.format(c=c) + ")")
        used.append(i)
    recap = "recap_year" in o and "recap_amount" in o and rt is not None
    if recap:
        line("recap", "New debt raised for a dividend ($m)",
             lambda c, p: f"=IF(COLUMNS(${F0}${hdr}:{c}${hdr})={o['recap_year']},{o['recap_amount']},0)")
    for i, t in enumerate(tranches):
        closing[i] = r
        line(f"close_{i}", f"{t['label']}: closing balance ($m)",
             lambda c, p, i=i, t=t: f"={c}{bal_open[i]}" + (f"+{c}{mand[i]}" if i in mand else "") +
             (f"+{c}{sweep[i]}" if i in sweep else "") + (f"+{c}{bal_open[i]}*{t['rate']}" if i in pik else "") +
             (f"+{c}{rows['recap']}" if recap and i == rt else ""))
    rows["cash"] = r
    cash_row = r
    line("cash", "Cash balance after debt service ($m)",
         lambda c, p: f"={cash_before(c, p)}+{c}{rows['fcf']}{mands(c)}" +
         "".join(f"+{c}{sweep[i]}" for i in sweep) + (f"+{c}{rows['rev_draw']}+{c}{rows['rev_repay']}" if rev_rows else ""))
    _f(ws, f"B{cash_row}", f"={mc}" if mc else "=0", "usd")        # the cash funded at close
    tdebt = [f"{{c}}{closing[i]}" for i in closing] + ([f"{{c}}{rows['rev_close']}"] if rev_rows else [])
    line("total_debt", "Total debt, closing ($m)", lambda c, p: "=" + "+".join(x.format(c=c) for x in tdebt)
         if tdebt else "=0", total=True)
    line("lev_t", "Total debt / EBITDA (x)", lambda c, p: f'=IF({c}{rows["ebitda"]}<=0,"NM",{c}{rows["total_debt"]}/'
         f'{c}{rows["ebitda"]})', "x")
    for i, t in enumerate(tranches):                           # opening balances: entry amount, then prior closing
        late.append((bal_open[i], "usd", False,
                     lambda c, p, i=i: f"=$B${rows[f'src_{i}']}" if p is None else f"={p}{closing[i]}"))
    if "revolver_limit" in o:
        late.append((rev_open, "usd", False, lambda c, p: "=0" if p is None else f"={p}{rows['rev_close']}"))
    if recap:
        line("div", "Dividend paid to the equity holders ($m)", lambda c, p: f"={c}{rows['recap']}")
    r += 1
    section(ws, r, f"{title_text}: exit, returns and ability to pay", 4)
    r += 1
    yrs = one("years", "Holding period (years)", f"=COLUMNS(${F0}${hdr}:${L}${hdr})", "num")
    xev = one("exit_ev", "Exit enterprise value ($m)", f"={N['exit_multiple']}*{L}{rows['ebitda']}")
    xeq = one("exit_eq", "Exit equity value ($m)", f"={xev}-{L}{rows['total_debt']}+{L}{cash_row}", total=True)
    if recap:
        divs = f"${F0}${rows['div']}:${L}${rows['div']}"
        moic = one("moic", "Money multiple (MOIC, x)", f'=IF({eq}<=0,"NM",({xeq}+SUM({divs}))/{eq})', "x")
        line("eqcf", "Cash to and from the equity holders ($m)",
             lambda c, p: f"={c}{rows['div']}" + (f"+{xeq}" if c == L else ""))
        _f(ws, f"B{rows['eqcf']}", f"=-{eq}", "usd")                       # the cheque goes in at entry
        one("irr", "IRR (%)", f'=IF(OR({eq}<=0,{xeq}<=0),"NM",IF(SUM({divs})=0,({xeq}/{eq})^(1/{yrs})-1,'
            f'IRR($B${rows["eqcf"]}:${L}${rows["eqcf"]})))', "pct", total=True)
    else:
        moic = one("moic", "Money multiple (MOIC, x)", f'=IF({eq}<=0,"NM",{xeq}/{eq})', "x")
        one("irr", "IRR (%)", f'=IF(OR({eq}<=0,{xeq}<=0),"NM",({xeq}/{eq})^(1/{yrs})-1)', "pct", total=True)
    flush()
    if not support:
        define_name(wb, "lbo_moic", _abs(ws, moic))
        define_name(wb, "lbo_irr", _abs(ws, f"B{rows['irr']}"))
        debt0 = "(" + "+".join(debt_cells or ["0"]) + ")"
        for key, irr, lab in (("low", N["irr_high"], "higher"), ("high", N["irr_low"], "lower")):
            # most the sponsor can pay: equity today at the hurdle (exit equity and any dividends, discounted), plus
            # the debt raised, less the cash left on the balance sheet, net of fees on EV
            pv = f"{xeq}/(1+{irr})^{yrs}"
            if recap:
                pv += f"+SUMPRODUCT({divs}/(1+{irr})^(COLUMN({divs})-COLUMN(${F0}${rows['div']})+1))"
            mx = one(f"max_ev_{key}", f"Maximum purchase EV at the {lab} hurdle IRR ($m)",
                     f"=({pv}+{debt0}" + (f"-{mc}" if mc else "") + f")/(1+{N['fees']})")
            define_name(wb, f"lbo_max_ev_at_hurdle_{'high' if key == 'low' else 'low'}", _abs(ws, mx))
            ps = one(f"floor_{key}", f"Value per share a sponsor could pay at the {lab} hurdle IRR ($)",
                     f'=IF({N["shares"]}=0,"n/a: no listed shares",({mx}-{N["debt"]}+{N["cash"]})/{N["shares"]})', "usd2")
            define_name(wb, f"lbo_floor_{key}", _abs(ws, ps))
        if "Checks" in wb.sheetnames:
            Q = _q(ws.title)
            add_check(wb, f"{title_text}: sources equal uses", f"={Q}!B{rows['sources']}-{Q}!B{rows['uses']}")
            add_check(wb, f"{title_text}: no tranche below zero",
                      "=" + "+".join(f"SUMPRODUCT(--({Q}!{F0}{closing[i]}:{L}{closing[i]}<0))" for i in closing)
                      if closing else "=0")
            if rev_rows:
                add_check(wb, f"{title_text}: cash stays above zero once a revolver is set",
                          f"=IF({o['revolver_limit']}>0,SUMPRODUCT(--({Q}!{F0}{cash_row}:{L}{cash_row}<-check_tolerance)),0)")
                add_check(wb, f"{title_text}: the revolver stays within its limit",
                          f"=SUMPRODUCT(--({Q}!{F0}{rows['rev_close']}:{L}{rows['rev_close']}>{o['revolver_limit']}+check_tolerance))")
            if pik:
                add_check(wb, f"{title_text}: PIK balances grow by exactly the interest added",
                          "=" + "+".join(f"{Q}!{L}{closing[i]}-{Q}!B{rows[f'src_{i}']}" for i in sorted(pik)) +
                          f"+SUM({Q}!{F0}{rows['pik_int']}:{L}{rows['pik_int']})")
            if "rollover" in o:
                add_check(wb, f"{title_text}: sponsor plus management equity equals the equity cheque",
                          f"={Q}!B{rows['sponsor_eq']}+{Q}!B{rows['mgmt']}-{Q}!B{rows['equity']}")
            if recap:
                add_check(wb, f"{title_text}: the dividend recap year falls inside the hold",
                          f"=IF(AND({o['recap_year']}>0,{o['recap_year']}>{Q}!B{rows['years']}),1,0)")
                add_check(wb, f"{title_text}: dividends paid equal the new debt raised",
                          f"=SUM({Q}!{F0}{rows['div']}:{L}{rows['div']})-SUM({Q}!{F0}{rows['recap']}:{L}{rows['recap']})")
                add_check(wb, f"{title_text}: equity cash flows add up to exit equity plus dividends less the cheque",
                          f"=SUM({Q}!B{rows['eqcf']}:{L}{rows['eqcf']})-({Q}!{xeq}+SUM({Q}!{divs})-{Q}!{eq})")
        if ws.freeze_panes is None:
            freeze(ws, f"B{hdr + 1}")
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 56)
    return {"rows": rows, "cols": cols, "header_row": hdr, "opening": bal_open, "closing": closing,
            "names": {"irr": "lbo_irr", "moic": "lbo_moic", "floor_low": "lbo_floor_low",
                      "floor_high": "lbo_floor_high"}, "next_row": r + 1}


# --------------------------------------------------------------------------- merger model: accretion / dilution
MA_NAMES = {"acq_price": "acq_price", "acq_shares": "acq_shares", "acq_ni": "acq_net_income",
            "tgt_price": "tgt_price", "tgt_shares": "tgt_shares", "tgt_ni": "tgt_net_income", "premium": "offer_premium",
            "pct_stock": "pct_stock", "pct_debt": "pct_debt", "kd": "new_debt_rate", "cash_yield": "cash_yield",
            "tax": "tax_rate", "synergies": "synergies", "phase": "synergy_phase", "writeup_da": "writeup_da",
            "fees": "deal_fees", "prem_step": "premium_step", "stock_step": "stock_step"}


@_tells_unused(lambda a: ({"names": dict.fromkeys(MA_NAMES)}, []))
def merger(ws, row, names: dict | None = None, title_text="Merger: accretion / dilution") -> dict:
    """One-year accretion / dilution from named inputs. Offer = target price x (1 + premium); consideration mix:
    stock (new shares at the acquirer's price), new debt, and cash on hand (the rest). Pro forma net income =
    acquirer + target + synergies x phase-in, less after-tax interest on new debt, after-tax interest forgone on cash,
    after-tax extra D&A from write-ups, fees expensed. Also: breakeven pre-tax synergies, contribution vs ownership,
    and a 5 x 5 grid of accretion over premium (rows) and stock share (columns). Names: ma_offer_price,
    ma_pf_eps, ma_standalone_eps, ma_accretion, ma_breakeven_synergies, ma_pf_ownership, ma_ni_contribution."""
    wb = ws.parent
    N = {**MA_NAMES, **(names or {})}
    missing = [v for v in N.values() if v.lower() not in _names_in(wb)]
    if missing:
        raise ValueError(f"merger: define these named inputs first: {', '.join(missing)}")
    r = row
    cell: dict[str, str] = {}

    def one(key, label, expr, fmt="usd", total=False, name=None):
        nonlocal r
        ws.cell(row=r, column=1, value=label)
        _f(ws, f"B{r}", expr, fmt, total=total)
        cell[key] = f"B{r}"
        if name:
            define_name(wb, name, _abs(ws, f"B{r}"))
        r += 1
        return f"B{r - 1}"
    t = N["tax"]
    section(ws, r, f"{title_text}: offer and consideration", 4)
    r += 1
    op = one("offer", "Offer price per target share ($)", f"={N['tgt_price']}*(1+{N['premium']})", "usd2",
             name="ma_offer_price")
    eqv = one("eq", "Equity purchase price ($m)", f"={op}*{N['tgt_shares']}", total=True)
    stk = one("stock", "Paid in acquirer stock ($m)", f"={eqv}*{N['pct_stock']}")
    dbt = one("debt", "Funded with new debt ($m)", f"={eqv}*{N['pct_debt']}")
    csh = one("cash", "Paid from cash on hand ($m, none when stock + debt cover the price)",
              f"=MAX(0,{eqv}-{stk}-{dbt})")
    nsh = one("new_shares", "New acquirer shares issued (m)", f"={stk}/{N['acq_price']}", "num")
    r += 1
    section(ws, r, f"{title_text}: pro forma earnings", 4)
    r += 1
    one("acq", "Acquirer net income ($m)", f"={N['acq_ni']}")
    one("tgt", "Target net income ($m)", f"={N['tgt_ni']}")
    one("syn", "Synergies after tax, phased ($m)", f"={N['synergies']}*{N['phase']}*(1-{t})")
    one("int", "Interest on new debt after tax ($m, negative)", f"=-{dbt}*{N['kd']}*(1-{t})")
    one("forgone", "Interest income forgone on cash after tax ($m, negative)", f"=-{csh}*{N['cash_yield']}*(1-{t})")
    one("da", "Extra D&A from write-ups after tax ($m, negative)", f"=-{N['writeup_da']}*(1-{t})")
    one("fees", "Deal fees expensed ($m, negative)", f"=-{N['fees']}")
    pf = one("pf_ni", "Pro forma net income ($m)", f"=SUM({cell['acq']}:{cell['fees']})", total=True)
    pfs = one("pf_shares", "Pro forma shares (m)", f"={N['acq_shares']}+{nsh}", "num")
    sa = one("sa_eps", "Acquirer standalone EPS ($)", f"={N['acq_ni']}/{N['acq_shares']}", "usd2",
             name="ma_standalone_eps")
    pe = one("pf_eps", "Pro forma EPS ($)", f"={pf}/{pfs}", "usd2", total=True, name="ma_pf_eps")
    one("accretion", "Accretion / (dilution) (%)", f"={pe}/{sa}-1", "pct", total=True, name="ma_accretion")
    one("breakeven", "Pre-tax synergies needed to break even ($m)",
        f"=MAX(0,({sa}*{pfs}-({pf}-{cell['syn']}))/(1-{t})/{N['phase']})", name="ma_breakeven_synergies")
    r += 1
    section(ws, r, f"{title_text}: contribution vs ownership", 4)
    r += 1
    one("own", "Acquirer shareholders' pro forma ownership (%)", f"={N['acq_shares']}/{pfs}", "pct",
        name="ma_pf_ownership")
    one("contrib", "Acquirer share of combined net income (%)", f"={N['acq_ni']}/({N['acq_ni']}+{N['tgt_ni']})", "pct",
        name="ma_ni_contribution")
    r += 1
    section(ws, r, f"{title_text}: accretion (%) by premium (rows) and share of stock (columns)", 6)
    r += 1
    gh = r
    ws.cell(row=gh, column=1, value="Premium (%) \\ stock (%)").font = Font(name=FONT, bold=True)
    gcols = [get_column_letter(2 + j) for j in range(5)]
    for j, c in enumerate(gcols):                  # each column is set from the base, so the centre is the base case
        e = f"={N['pct_stock']}" if j == 2 else f"=MAX(0,MIN(1,{N['pct_stock']}{j - 2:+d}*{N['stock_step']}))"
        _f(ws, f"{c}{gh}", e, "pct").fill = SECTION_FILL
    for i in range(5):
        rr = gh + 1 + i
        e = f"={N['premium']}-2*{N['prem_step']}" if i == 0 else f"=A{rr - 1}+{N['prem_step']}"
        _f(ws, f"A{rr}", e, "pct").fill = SECTION_FILL
        for c in gcols:
            p_, s_ = f"$A{rr}", f"{c}${gh}"
            eq_ = f"({N['tgt_price']}*(1+{p_})*{N['tgt_shares']})"
            debt_ = f"({eq_}*{N['pct_debt']})"
            cash_ = f"({eq_}*MAX(0,1-{s_}-{N['pct_debt']}))"
            ni_ = (f"({N['acq_ni']}+{N['tgt_ni']}+{N['synergies']}*{N['phase']}*(1-{t})-{debt_}*{N['kd']}*(1-{t})"
                   f"-{cash_}*{N['cash_yield']}*(1-{t})-{N['writeup_da']}*(1-{t})-{N['fees']})")
            sh_ = f"({N['acq_shares']}+{eq_}*{s_}/{N['acq_price']})"
            _f(ws, f"{c}{rr}", f"=({ni_}/{sh_})/({N['acq_ni']}/{N['acq_shares']})-1", "pct")
    if "Checks" in wb.sheetnames:
        add_check(wb, f"{title_text}: stock and debt shares within 100% of the price",
                  f"=MAX(0,{N['pct_stock']}+{N['pct_debt']}-1)")
        add_check(wb, f"{title_text}: grid centre equals the base accretion",
                  f"={_q(ws.title)}!{gcols[2]}{gh + 3}-ma_accretion")
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 50)
    if ws.freeze_panes is None:
        freeze(ws, "B4")
    return {"cells": cell, "grid": f"{_q(ws.title)}!B{gh + 1}:F{gh + 5}", "grid_header_row": gh, "next_row": gh + 7}


# --------------------------------------------------------------------------- capital allocation
CA_NAMES = {"revenue_base": "revenue_base", "rev_growth": "rev_growth", "ocf_margin": "ocf_margin",
            "capex_base": "capex_base", "capex_growth": "capex_growth", "cash": "cash", "min_cash": "min_cash",
            "shares": "shares", "price": "share_price", "dps": "dps", "dps_growth": "dps_growth",
            "special_dps": "special_dps", "buyback": "buyback", "cash_yield": "cash_yield",
            "down_growth": None, "down_margin_cut": None, "capex_overrun": None}   # name them for a downside case


@_tells_unused(lambda a: ({"names": dict.fromkeys(CA_NAMES)}, []))
def capital_allocation(ws, row, years, names=None, prefix="ca_", growth_step=0.01, capex_step=0.1,
                       title_text="Capital allocation") -> dict:
    """Cash generation and its uses, year by year, every number a formula over named inputs (assumption book first).

    Inputs (CA_NAMES, override with names=): revenue_base (last actual revenue), rev_growth, ocf_margin (operating
    cash flow / revenue), capex_base (first forecast year's capex), capex_growth, cash (opening), min_cash (the floor
    the board keeps), shares (opening), share_price (buyback price), dps (regular dividend per share, first forecast
    year), dps_growth, special_dps (special dividend per share, paid in the first forecast year), buyback (amount
    spent each year), cash_yield (interest earned on opening cash).
    Writes: revenue -> operating cash flow -> capex -> free cash flow; opening cash, interest income, regular
    dividends, special dividend, buyback, closing cash; shares retired and closing shares; headroom over the cash
    floor and cash cover of capex; a growth x capex grid of the last year's closing cash (exact closed form over the
    forecast, interest income excluded, so the grid centre ties to closing cash less cumulative interest); checks
    that closing cash ties to its flows and that the grid centre ties. Names: <prefix>fcf_total, cash_end,
    min_headroom, uses_total, shares_end."""
    wb = ws.parent
    N = {**CA_NAMES, **(names or {})}
    labels = [y if isinstance(y, str) else f"{y}E" for y in years]
    if len(labels) < 2:
        raise ValueError("capital_allocation needs at least two forecast years")
    cols = [get_column_letter(2 + i) for i in range(len(labels))]
    width = max(len(labels) + 1, 6)
    P = lambda k: f"{prefix}{k}"  # noqa: E731
    rows: dict[str, int] = {}
    r = row
    section(ws, r, f"{title_text}: cash generated and its uses", width)
    header(ws, r + 1, ["Line item"] + labels)
    r += 2

    def line(key, label, first, nxt=None, fmt="usd", total=False):
        nonlocal r
        rows[key] = r
        ws.cell(row=r, column=1, value=label)
        for i, c in enumerate(cols):
            expr = first if i == 0 or nxt is None else nxt
            expr = expr.replace("{c}", c).replace("{p}", cols[i - 1] if i else c)
            for k, rr in rows.items():
                expr = expr.replace("{" + k + "}", str(rr))
            _f(ws, f"{c}{r}", expr, fmt, total=total)
        r += 1

    line("rev", "Revenue", f"={N['revenue_base']}*(1+{N['rev_growth']})", "={p}{rev}*(1+" + N["rev_growth"] + ")")
    line("ocf", "Operating cash flow", "={c}{rev}*" + N["ocf_margin"])
    line("capex", "Capital expenditure", f"=-{N['capex_base']}", "={p}{capex}*(1+" + N["capex_growth"] + ")")
    line("fcf", "Free cash flow", "={c}{ocf}+{c}{capex}", total=True)
    r += 1
    line("open", "Opening cash", f"={N['cash']}", "={p}{close}")
    line("int", "Interest income",
         "={c}{open}*" + N["cash_yield"])
    line("sh_open", "Opening shares", f"={N['shares']}", "={p}{sh_close}", fmt="num")
    line("dps", "Regular dividend per share", f"={N['dps']}", "={p}{dps}*(1+" + N["dps_growth"] + ")", fmt="usd2")
    line("regdiv", "Regular dividends", "=-{c}{dps}*{c}{sh_open}")
    line("special", "Special dividend", f"=-{N['special_dps']}*{{c}}{{sh_open}}", "=0")
    line("buyback", "Share buyback", f"=-{N['buyback']}")
    rows["close"] = r                      # closing cash refers to rows above; the opening row of later years to it
    ws.cell(row=r, column=1, value="Closing cash")
    for i, c in enumerate(cols):
        _f(ws, f"{c}{r}", f"={c}{rows['open']}+{c}{rows['fcf']}+{c}{rows['int']}+{c}{rows['regdiv']}"
                          f"+{c}{rows['special']}+{c}{rows['buyback']}", "usd", total=True)
    r += 1
    for i, c in enumerate(cols[1:], 1):    # now that closing cash exists, link each later opening balance to it
        _f(ws, f"{c}{rows['open']}", f"={cols[i - 1]}{rows['close']}", "usd")
    line("retired", "Shares retired", "=IF(" + N["price"] + "=0,0,{c}{buyback}/-" + N["price"] + ")", fmt="num")
    rows["sh_close"] = r
    ws.cell(row=r, column=1, value="Closing shares")
    for c in cols:
        _f(ws, f"{c}{r}", f"={c}{rows['sh_open']}-{c}{rows['retired']}", "num")
    r += 1
    for i, c in enumerate(cols[1:], 1):
        _f(ws, f"{c}{rows['sh_open']}", f"={cols[i - 1]}{rows['sh_close']}", "num")
    ws.cell(row=rows["regdiv"], column=1, value="Regular dividends (on average shares: buybacks spread over the year)")
    for c in cols:                         # the year's dividends on its average share count, not the opening count
        _f(ws, f"{c}{rows['regdiv']}", f"=-{c}{rows['dps']}*AVERAGE({c}{rows['sh_open']},{c}{rows['sh_close']})", "usd")
    ws.cell(row=rows["int"], column=1,
            value="Interest income (on the opening balance after the special dividend; conservative: the year's "
                  "free cash flow earns nothing until the next year)")
    for c in cols:                         # the bank convention: no averaging, no circularity
        _f(ws, f"{c}{rows['int']}", f"=({c}{rows['open']}+{c}{rows['special']})*{N['cash_yield']}", "usd")
    ws.cell(row=rows["special"], column=1, value="Special dividend (paid at the start of the first year, opening shares)")
    line("head", "Headroom over the cash floor", "={c}{close}-" + N["min_cash"])
    line("cover", "Cash cover of capex (x)", '=IF({c}{capex}=0,"NM",{c}{close}/-{c}{capex})', fmt="x")
    F0, L = cols[0], cols[-1]
    out = {}
    for key, expr in (("fcf_total", f"=SUM({F0}{rows['fcf']}:{L}{rows['fcf']})"),
                      ("cash_end", f"={L}{rows['close']}"),
                      ("min_headroom", f"=MIN({F0}{rows['head']}:{L}{rows['head']})"),
                      ("uses_total", f"=-SUM({F0}{rows['regdiv']}:{L}{rows['buyback']})"),
                      ("int_total", f"=SUM({F0}{rows['int']}:{L}{rows['int']})"),
                      ("shares_end", f"={L}{rows['sh_close']}")):
        ws.cell(row=r, column=1, value={"fcf_total": "Free cash flow, all years", "cash_end": "Closing cash, last year",
                                        "min_headroom": "Lowest headroom over the floor", "uses_total": "Cash returned, all years",
                                        "int_total": "Interest income, all years", "shares_end": "Closing shares"}[key])
        _f(ws, f"B{r}", expr, "num" if key == "shares_end" else "usd")
        define_name(wb, P(key), _abs(ws, f"B{r}"))
        out[key] = P(key)
        r += 1
    # downside case: growth, margin and capex all go the wrong way at once; closing cash and headroom by year
    if all(N.get(k) for k in ("down_growth", "down_margin_cut", "capex_overrun")):
        r += 1
        section(ws, r, f"{title_text}: downside case (lower growth, thinner margin, capex overrun at once)", width)
        header(ws, r + 1, ["Line item"] + labels)
        r += 2
        line("d_rev", "Revenue, downside", f"={N['revenue_base']}*(1+{N['down_growth']})",
             "={p}{d_rev}*(1+" + N["down_growth"] + ")")
        line("d_fcf", "Free cash flow, downside",
             "={c}{d_rev}*(" + N["ocf_margin"] + "-" + N["down_margin_cut"] + ")+{c}{capex}*(1+" + N["capex_overrun"] + ")",
             total=True)
        # management's response, in order: suspend the buyback first, then defer the special dividend, in any year
        # paying it would take cash below the floor; regular dividends are kept
        line("d_special", "Special dividend, downside (deferred if it breaches the floor with the buyback suspended)",
             "=IF(" + N["cash"] + "+{c}{d_fcf}+{c}{int}+{c}{regdiv}+{c}{special}<" + N["min_cash"]
             + ",0,{c}{special})")
        line("d_buyback", "Share buyback, downside (suspended in a year it would breach the floor)",
             "=IF(" + N["cash"] + "+{c}{d_fcf}+{c}{int}+{c}{regdiv}+{c}{d_special}+{c}{buyback}<" + N["min_cash"]
             + ",0,{c}{buyback})")
        line("d_close", "Closing cash, downside (regular dividends kept; buyback, then special, give way)",
             "=" + N["cash"] + "+{c}{d_fcf}+{c}{int}+{c}{regdiv}+{c}{d_special}+{c}{d_buyback}",
             "={p}{d_close}+{c}{d_fcf}+{c}{int}+{c}{regdiv}+{c}{d_special}+{c}{d_buyback}", total=True)
        for i, c in enumerate(cols[1:], 1):          # later years test last year's downside closing cash
            pc = cols[i - 1]
            base = (f"{pc}{rows['d_close']}+{c}{rows['d_fcf']}+{c}{rows['int']}+{c}{rows['regdiv']}")
            _f(ws, f"{c}{rows['d_special']}", f"=IF({base}+{c}{rows['special']}<{N['min_cash']},0,"
                                               f"{c}{rows['special']})", "usd")
            _f(ws, f"{c}{rows['d_buyback']}", f"=IF({base}+{c}{rows['d_special']}+{c}{rows['buyback']}<"
                                              f"{N['min_cash']},0,{c}{rows['buyback']})", "usd")
        line("d_head", "Headroom over the cash floor, downside", "={c}{d_close}-" + N["min_cash"])
        for key, expr, lab in (("down_cash_end", f"={cols[-1]}{rows['d_close']}", "Closing cash, downside"),
                               ("down_suspended", f"=COUNTIFS({cols[0]}{rows['d_buyback']}:{cols[-1]}{rows['d_buyback']},0,"
                                                  f"{cols[0]}{rows['buyback']}:{cols[-1]}{rows['buyback']},\"<>0\")",
                                "Years the buyback is suspended, downside"),
                               ("down_special_deferred", f"=SUM({cols[0]}{rows['d_special']}:{cols[-1]}{rows['d_special']})"
                                                         f"-SUM({cols[0]}{rows['special']}:{cols[-1]}{rows['special']})",
                                "Special dividend deferred, downside"),
                               ("down_min_headroom", f"=MIN({cols[0]}{rows['d_head']}:{cols[-1]}{rows['d_head']})",
                                "Lowest headroom, downside")):
            ws.cell(row=r, column=1, value=lab)
            _f(ws, f"B{r}", expr, "num" if key == "down_suspended" else "usd")
            define_name(wb, P(key), _abs(ws, f"B{r}"))
            out[key] = P(key)
            r += 1
    # sensitivity: last-year closing cash, interest excluded, exact over the forecast (geometric sums)
    r += 1
    section(ws, r, f"{title_text}: closing cash in {labels[-1]} by revenue growth and capex (interest excluded)", width)
    n = len(labels)
    n_name = P("years")
    model_constant(wb, n_name, "Forecast years", n, "num")
    gst = model_constant(wb, P("g_step"), "Growth step in the cash grid", growth_step, "pct")
    cst = model_constant(wb, P("c_step"), "Capex step in the cash grid", capex_step, "pct")
    eps = model_constant(wb, P("eps"), "Rate treated as zero growth", 1e-9, "num")
    hdr = r + 1
    ws.cell(row=hdr, column=1, value="Growth change (rows), investment plan change (columns)")
    for j in range(5):                       # one pattern per row and column: start at -2 steps, then add a step
        c = get_column_letter(2 + j)
        _f(ws, f"{c}{hdr}", f"=-2*{cst}" if j == 0 else f"={get_column_letter(1 + j)}{hdr}+{cst}", "pct")
    centre = f"D{hdr + 3}"
    for i in range(5):
        rr = hdr + 1 + i
        _f(ws, f"A{rr}", f"=-2*{gst}" if i == 0 else f"=A{rr - 1}+{gst}", "pct")
        q = f"(1+{N['rev_growth']}+$A{rr})"
        p = f"(1+{N['capex_growth']})"
        sum_q = f"IF(ABS({q}-1)<{eps},{n_name},{q}*({q}^{n_name}-1)/({q}-1))"
        sum_p = f"IF(ABS({p}-1)<{eps},{n_name},({p}^{n_name}-1)/({p}-1))"
        for j in range(5):
            c = get_column_letter(2 + j)
            _f(ws, f"{c}{rr}", f"={N['cash']}+{N['revenue_base']}*{N['ocf_margin']}*{sum_q}"
                               f"-{N['capex_base']}*(1+{c}${hdr})*{sum_p}-{P('uses_total')}", "usd")
    for key, fn, lab in (("grid_low", "MIN", "Grid: lowest closing cash"), ("grid_high", "MAX", "Grid: highest closing cash")):
        rr = hdr + 1 + 5 + (1 if key == "grid_low" else 2)
        ws.cell(row=rr, column=1, value=lab)
        _f(ws, f"B{rr}", f"={fn}(B{hdr + 1}:F{hdr + 5})", "usd")
        define_name(wb, P(key), _abs(ws, f"B{rr}"))
        out[key] = P(key)
    r = hdr + 1 + 5 + 3
    if "Checks" not in wb.sheetnames:
        wb.create_sheet("Checks")
    add_check(wb, f"{title_text}: closing cash ties to its flows",
              f"={_abs(ws, L + str(rows['close']))}-({N['cash']}+{P('fcf_total')}+{P('int_total')}-{P('uses_total')})")
    if centre:
        add_check(wb, f"{title_text}: grid centre = closing cash less interest",
                  f"={_abs(ws, centre)}-({P('cash_end')}-{P('int_total')})")
    if "down_cash_end" in out:                       # the downside never ends with more cash than the base
        add_check(wb, f"{title_text}: downside closing cash is not above the base",
                  f"=MAX(0,{P('down_cash_end')}-{P('cash_end')})")
    out.update({"rows": rows, "next_row": r})
    return out
