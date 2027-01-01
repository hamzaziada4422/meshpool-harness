"""Sheets that are ready to send: write the content, the look comes by itself (header, widths from the text, wrapped lines,
number formats, printing). The workbook is ordinary openpyxl: s.ws is the sheet, for anything that is not here.

    import os, sys; sys.path.insert(0, os.environ["TMPDIR"])      # where this file is in a chat
    from sheet import Book
    b = Book()                                                    # rtl=True for Arabic, colors=dict(main="24527A")
    s = b.sheet("Inputs", "Inputs for the 2027 budget", "Blue figures may be changed.")
    x = s.inputs([("Price rise", 0.03, "0.0%", "Offer of 4 December"), ("Rate, EGP per USD", 49.6, "0.0", "Central bank, 12 December")])
    s = b.sheet("Budget", "Sales grow 9% in 2027, most of it from exports", "EGP million")
    t = s.table(["Line", "2026", "2027", "Growth"],
                [["Home", 410, "=[2026]*(1+" + x["Price rise"] + ")", "=[2027]/[2026]-1"], ["Export", 95, 128, "=[2027]/[2026]-1"]],
                formats={"Growth": "0.0%"}, total="Total")
    s.note("Export follows the two contracts signed in November.")
    b.sheet("Checks", "Checks").checks([("Total ties to the ledger", "=" + t.at("2026", "Total"), 505)])
    b.save("Budget 2027.xlsx")

- One row for each thing: a list of buyers, risks or findings is a table, not lines of text in one cell.
- "=[Name]*2" in a cell means the cell of that column in the same row. t.at("2027") is the column for a formula on any sheet,
  t.at("2027", "Export") one cell. total="Total" adds a row of sums, and it leaves out columns shown as % or x.
- formats: by column, as Excel writes them ("0.0%", "0.0x", "#,##0"). Without one, whole numbers and tenths are chosen.
- mark=["Export"] brings out rows by their first cell. Put the rank or the answer in the first columns.
- A tab with a layout of its own (a model by year): ws = b.wb.create_sheet("Model") and plain openpyxl. save() sets its widths,
  figures' headers and printing. Without Book: from sheet import finish, and finish(wb) just before wb.save("Model.xlsx");
  finish(ws) for one new sheet in a file the person gave.
- save() prints what a reader would trip over. Fix that in the script and run it again.
"""
import datetime as dt
import math
import re
from copy import copy

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as letter

PAGE = 142                     # characters that stand on an A4 page lying down in the size they have on screen
WORDS = {"PASS": "passes", "FAIL": "fails"}      # a sheet speaks plainly
CLOCK = (dt.time, dt.timedelta)                  # a time of day, a length of time
WIDEST, LONG = 60, 22          # a column of words is at most this wide and then wraps; from here on it can give way


def _ref(ws, cell):
    return "'" + ws.title.replace("'", "''") + "'!" + cell


def _whole(v, fmt):
    """The format with as many places as the figure was typed with: 5.75% is not shown as 5.8%."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not re.search(r"0", fmt or ""):
        return fmt
    v, n = v * (100 if "%" in fmt else 1), next((len(m) for m in re.findall(r"0\.(0+)", fmt)), 0)
    need = next((k for k in range(5) if abs(round(v, k) - v) < 1e-9), 4)
    return fmt if need <= n else re.sub(r"0(?:\.0+)?(?![\d#,.0])", "0." + "0" * need, fmt)


def _excel(fmt):
    """"0.0x" as Excel has to be told it."""
    return re.sub(r'(?<!["\w])((?:#,##)?0(?:\.0+)?)(x|m|bn|k)$', r'\1"\2"', fmt)


def _dates(cells, fmt):
    """A column of days: they are never added up. Hours worked ([h]:mm, h:mm) are."""
    bare = re.sub(r'"[^"]*"|[\\_*].|\[(?!(?:h+|m+|s+)\])[^\]]*\]', "", fmt or "", flags=re.I)
    return any(isinstance(v, dt.date) or isinstance(v, str) and re.fullmatch(r"\d\d?\.\d\d?\.\d{4}", v.strip()) for v in cells) or bool(re.search(r"[dy]|^[^hs]*m[^hs]*$", bare, re.I)) and not re.search(r"[0#?\[]", bare)


class Book:
    def __init__(self, colors=None, font="Calibri", rtl=False):
        self.wb, self.rtl, self.font, self.sheets, self.faults, self.read = Workbook(), rtl, font, [], [], []
        self.wb.remove(self.wb.active)
        self.main = str((colors or {}).get("main", "1F6F68")).lstrip("#").upper()
        r, g, b = (int(self.main[i:i + 2], 16) for i in (0, 2, 4))
        self.tint = "".join(f"{round(255 - (255 - c) * 0.12):02X}" for c in (r, g, b))

    def sheet(self, name, title, under=""):
        """A sheet with its message in the first row and, under it, what it is, the unit and the date."""
        clean = name = re.sub(r"[\[\]:*?/\\]", " ", str(name)).strip("' ")[:31].strip("' ") or "Sheet"
        taken, n = {x.casefold() for x in self.wb.sheetnames}, 0
        while clean.casefold() in taken:                       # 31 characters is all that Excel takes, with the number
            n += 1
            clean = f"{name[:31 - len(str(n))]}{n}"
        s = Sheet(self, self.wb.create_sheet(clean), str(title), str(under or ""))
        self.sheets.append(s)
        return s

    def save(self, path):
        for s in self.sheets:
            s._finish()
        for ws in self.wb.worksheets:
            if ws not in [s.ws for s in self.sheets]:
                _by_hand(ws, self.rtl)
        for t, c, r in self.read:
            if t.sheet.ws.cell(r, c + 1).value is None:
                self.faults.append(f'{t.sheet.ws.title}: a formula reads the total of "{t.header[c]}", a column that has none')
        _unsigned(self.wb)
        self.wb.save(str(path))
        print(f"{path}: {len(self.wb.worksheets)} sheets")
        for f in dict.fromkeys(self.faults):
            print(f)
        if not self.faults:
            print("Every column shows its text and each sheet prints one page wide. Now recalculate it and look at the pages.")
        return self.faults


class Table:
    def __init__(self, sheet, header, first, last, total):
        self.sheet, self.header, self.first, self.last, self.total = sheet, header, first, last, total

    def _row(self, name):
        rows = range(self.first, self.last + 1 + bool(self.total))
        if isinstance(name, int):
            return self.first + name
        hit = next((r for r in rows if str(self.sheet.ws.cell(r, 1).value) == str(name)), None)
        if hit is None:
            raise KeyError(f"no row {name!r} in this table; its rows are {[self.sheet.ws.cell(r, 1).value for r in rows][:12]}")
        return hit

    def at(self, column, row=None):
        """The column, or one cell of it, as a formula on any sheet writes it. row: the first cell's text, or its number from 0."""
        if str(column) not in self.header:
            raise KeyError(f"no column {column!r}; there are {self.header}")
        at = self.header.index(str(column))
        c = letter(at + 1)
        if self.total and row is not None and self._row(row) == self.last + 1:
            self.sheet.book.read.append((self, at, self.last + 1))
        return _ref(self.sheet.ws, f"${c}${self.first}:${c}${self.last}" if row is None else f"${c}${self._row(row)}")


class Sheet:
    def __init__(self, book, ws, title, under):
        self.book, self.ws, self.row, self.tables, self.wide = book, ws, 1, [], {}
        self._say(title, 14, True)
        if under:
            self._say(under)
        self.row += 1

    # ------------------------------------------------------------------------------------------------- the parts
    def _font(self, size=11, bold=False, color="222222"):
        return Font(name=self.book.font, size=size, bold=bold, color=color)

    def _side(self, right=False, **more):
        return Alignment(horizontal="right" if right or self.book.rtl else "left", vertical="top", readingOrder=2 if self.book.rtl else 0, **more)

    def _say(self, text, size=11, bold=False):
        c = self.ws.cell(self.row, 1, str(text))
        c.font, c.alignment = self._font(size, bold), self._side()
        c.data_type = "s"
        self.long = getattr(self, "long", []) + [c]
        self.row += 1

    def note(self, *lines, head=""):
        """A few lines of text under or between tables: what was assumed, what is missing."""
        if head:
            self._say(head, bold=True)
        for x in lines:
            self._say(x)
        self.row += 1

    def inputs(self, items, title=""):
        """Figures that may be changed, in blue: (name, value, format, source or note). Returns {name: its cell for a formula}."""
        self.table(["Input", "Value", "Source"], [[it[0], it[1], it[3] if len(it) > 3 else ""] for it in items], title=title)
        t, out = self.tables[-1], {}
        for i, it in enumerate(items):
            c = self.ws.cell(t.first + i, 2)
            c.font = self._font(color="222222" if str(it[1]).startswith("=") else "0000FF")          # worked out, not typed
            c.number_format = _whole(it[1], _excel(it[2]) if len(it) > 2 and it[2] else c.number_format)
            out[it[0]] = t.at("Value", i)
        return out

    def checks(self, items, title=""):
        """(what is checked, one side, the other side): both are formulas or figures. Each line says ok or check, and so does the
        first one for all of them. Returns that cell, for the front sheet."""
        rows = [["All checks", None, None, None, None]] + [[it[0], it[1], it[2] if len(it) > 2 else 0, "=[Found]-[Should be]", None] for it in items]
        t = self.table(["Check", "Found", "Should be", "Difference", "Result"], rows, title=title, mark=["All checks"],
                       formats=dict.fromkeys(("Found", "Should be", "Difference"), '#,##0.00;-#,##0.00;"-"'))
        for r in range(t.first + 1, t.last + 1):
            self.ws.cell(r, 5).value = f'=IF(ISNUMBER(D{r}),IF(ABS(D{r})<0.01,"ok","check"),"check")'
        self.ws.cell(t.first, 5).value = f'=IF(COUNTIF(E{t.first + 1}:E{t.last},"ok")=ROWS(E{t.first + 1}:E{t.last}),"ok","check")'
        for word, color in (("ok", "2E7D4F"), ("check", "B3261E")):
            self.ws.conditional_formatting.add(f"E{t.first}:E{t.last}", CellIsRule(operator="equal", formula=[f'"{word}"'], font=Font(color=color, bold=True)))
        return t.at("Result", 0)

    def table(self, header, rows, title="", total="", formats=None, mark=()):
        """header: the column names. rows: values and formulas. total: the name of a last row of sums, such as "Total"."""
        ws, header = self.ws, [str(h) for h in header]
        rows = [[WORDS.get(v, v) if isinstance(v, str) else v for v in r] + [None] * (len(header) - len(r)) for r in rows]
        if any(len(r) > len(header) for r in rows):
            raise ValueError(f"a row has {max(map(len, rows))} cells for {len(header)} columns: {header}")
        formats = {str(k): _excel(v) for k, v in (formats or {}).items()}
        if set(formats) - set(header):
            raise KeyError(f"formats names {sorted(set(formats) - set(header))}, the columns are {header}")
        mark = [mark] if isinstance(mark, str) else [str(m) for m in mark]
        if title:
            self._say(title, bold=True)
        top, first = self.row, self.row + 1
        line, strong = Side(style="thin", color="D5DBDC"), Side(style="thin", color="222222")
        kinds = [_kind([r[c] for r in rows]) for c in range(len(header))]
        for c, name in enumerate(header):
            x = ws.cell(top, c + 1, name)
            x.font, x.fill = self._font(bold=True, color=self.book.main), PatternFill("solid", fgColor=self.book.tint)
            x.alignment = Alignment(horizontal=self._way(kinds[c]), vertical="center", wrap_text=True, indent=self._in(kinds, c))
            x.border = Border(bottom=strong)

        def shape(c, v):                                                       # the number format of a value: a time beside plain numbers has its own
            col = [q[c] for q in rows]
            return formats.get(header[c]) or _format([x for x in col if isinstance(x, CLOCK)] if isinstance(v, CLOCK) else col, kinds[c])
        body = rows + ([[total] + [None] * (len(header) - 1)] if total else [])
        for i, r in enumerate(body):
            at, last = first + i, bool(total) and i == len(body) - 1
            for c, v in enumerate(r):
                fmt = shape(c, v)
                if last and c and kinds[c] == "number" and "%" not in fmt and '"x"' not in fmt and rows and not _dates([q[c] for q in rows], fmt) \
                        and (header[c] in formats or not any(isinstance(q[c], dt.time) for q in rows)):          # from 9:05 and from 8:00 add up to nothing
                    fmt = re.sub(r"(?<!\[)\bhh?(?=:)", "[h]", fmt)                 # 25 hours are 25:00, not 1:00
                    v = f"=SUM({letter(c + 1)}{first}:{letter(c + 1)}{at - 1})"
                if isinstance(v, str) and v.startswith("="):
                    v = re.sub(r"\[([^\[\]]+)\]", lambda m: f"{letter(header.index(m[1]) + 1)}{at}" if m[1] in header else m[0], v)
                x = ws.cell(at, c + 1, v)
                x.font = self._font(bold=last or str(r[0]) in mark, color=self.book.main if str(r[0]) in mark else "222222")
                x.alignment = Alignment(horizontal=self._way(kinds[c]), vertical="top", wrap_text=kinds[c] == "words", indent=self._in(kinds, c),
                                        readingOrder=2 if self.book.rtl else 0)
                x.border = Border(top=strong if last else None, bottom=None if last else line)
                if fmt and not isinstance(v, str) or isinstance(v, str) and v.startswith("="):
                    x.number_format = fmt or "General"
        for c, name in enumerate(header):
            cells = [_shown(r[c], shape(c, r[c])) for r in rows]
            lead = max((len(w) for w in re.split(r"\s+", name)), default=0) * 1.1 + 2
            need = max([len(x) + 2.5 for x in cells] + [lead, min(len(name) * 1.1 + 2, 16), 11 if kinds[c] == "number" and total else 0])
            self.wide[c] = max(self.wide.get(c, 0), min(200, need) + self._in(kinds, c))
            if any(isinstance(r[c], dt.timedelta) and r[c] < dt.timedelta() for r in rows):
                self.book.faults.append(f'{ws.title}: "{name}" holds a length of time below zero, which Excel shows as ####: give it in hours, such as -1.5')
            shares = [r[c] for r in rows if isinstance(r[c], float)]
            if name not in formats and shares and max(map(abs, shares)) < 1 and len(shares) == sum(r[c] not in (None, "", 0) for r in rows):
                self.book.faults.append(f'{ws.title}: "{name}" holds figures under 1 such as {shares[0]:g}: when they are shares, give formats={{"{name}": "0.0%"}}')
        t = Table(self, header, first, first + len(rows) - 1, total)
        self.tables.append(t)
        self.row = first + len(body) + 1
        return t

    def _way(self, kind):
        return "right" if kind == "number" or self.book.rtl else "center" if kind == "mark" else "left"

    def _in(self, kinds, c):
        """Air between a figure and the words after it."""
        return 1 if c and kinds[c] != "number" and kinds[c - 1] == "number" else 0

    # -------------------------------------------------------------------------------------------------- the page
    def _finish(self):
        ws, wide = self.ws, dict(self.wide)
        give = {c: math.sqrt(w) for c, w in wide.items() if w > LONG}           # columns of sentences share what the others leave
        room = PAGE - sum(w for c, w in wide.items() if c not in give)
        for c in sorted(give, key=give.get):
            wide[c] = min(wide[c], WIDEST, max(LONG, room * give[c] / sum(v for k, v in give.items() if v >= give[c])))
            room -= wide[c]
        if sum(wide.values()) > 1.35 * PAGE:
            self.book.faults.append(f"{ws.title}: {len(wide)} columns are too many for one printed page: leave out what the reader does not need, or split the table")
        for c, w in wide.items():
            ws.column_dimensions[letter(c + 1)].width = round(w, 1)
        room = max(sum(wide.values()), 70)
        for c in self.long:                                                    # a long line runs over the table's width and no further
            n = _rows(c.value, room / (1.35 if c.font.size > 11 else 1.0))
            if n > 1 and len(wide) > 1:
                ws.merge_cells(start_row=c.row, end_row=c.row, start_column=1, end_column=len(wide))
                c.alignment = self._side(wrap_text=True)
                ws.row_dimensions[c.row].height = n * (19 if c.font.size > 11 else 15) + 1
        for t in self.tables:
            for r in range(t.first - 1, t.last + 1 + bool(t.total)):
                n = max(1 if str(ws.cell(r, c + 1).value).startswith("=") else _rows(_shown(ws.cell(r, c + 1).value, ws.cell(r, c + 1).number_format), wide.get(c, 10) - 1 - (ws.cell(r, c + 1).alignment.indent or 0))
                        if ws.cell(r, c + 1).alignment.wrap_text else 1 for c in range(len(t.header)))
                ws.row_dimensions[r].height = 15 * n + 3
        ws.sheet_view.showGridLines = False
        ws.sheet_view.rightToLeft = self.book.rtl
        if len(self.tables) == 1:
            t = self.tables[0]
            ws.freeze_panes = ws.cell(t.first, 2 if len(t.header) > 6 else 1)
            ws.print_title_rows = f"{t.first - 1}:{t.first - 1}"
            if t.last - t.first >= 12:
                ws.auto_filter.ref = f"A{t.first - 1}:{letter(len(t.header))}{t.last}"
        _print(ws, sum(wide.values()), self.row)


def _print(ws, wide, rows):
    """A4, one page wide, the name of the sheet and the page number at the foot."""
    flat = wide > 95
    high = sum(ws.row_dimensions[r].height or 15 for r in range(1, rows)) * max(1, wide / (PAGE if flat else 95)) ** -1
    ws.page_setup.orientation = "landscape" if flat else "portrait"
    ws.page_setup.paperSize, ws.page_setup.fitToWidth = 9, 1
    ws.page_setup.fitToHeight = 1 if high < 1.25 * (490 if flat else 740) else 0              # no second page for the last two lines
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    m = ws.page_margins
    m.left = m.right = 0.5
    m.top, m.bottom, m.footer = 0.6, 0.75, 0.35
    ws.oddFooter.left.text, ws.oddFooter.right.text = "&A", "&P / &N"


# ------------------------------------------------------------------------------------------ sheets written by hand
def finish(made):
    """Your own new workbook written with plain openpyxl, or one new sheet that you added to a file the person gave, made ready to
    send just before wb.save(): widths, headers over figures, printing. Never for a sheet of theirs: it keeps its own look."""
    _unsigned(made if hasattr(made, "worksheets") else made.parent)
    for ws in getattr(made, "worksheets", None) or [made]:
        _by_hand(ws)


def _unsigned(wb):
    """The library's name is not the author in File > Info. A name the person's own file has stays."""
    if wb.properties.creator == "openpyxl":
        wb.properties.creator = ""


def _by_hand(ws, rtl=False):
    """Widths from the text, a header of figures over its figures, and printing. Values, formulas, formats and colours stay; only a
    unit that the figure beside it shows already ("28.2%" and then "%") goes."""
    rows = [r for r in ws.iter_rows() if any(c.value not in (None, "") for c in r)]
    if not rows:
        return
    for row in rows:
        for c, x in zip(row, row[1:]):
            if x.value in ("%", "x") and re.search(r'%|"x"|\\x|x$' if x.value == "x" else "%", c.number_format or "") and (x.value != "x" or "%" not in c.number_format):
                x.value = None
    joined = {c for m in ws.merged_cells.ranges for row in ws[m.coord] for c in row}
    if rtl:
        ws.sheet_view.rightToLeft = True
    side = "right" if ws.sheet_view.rightToLeft else "left"
    says = re.compile(r'^=\s*IF(?:S|ERROR)?\(.*"[^"]*[^\W\d_][^"]*"\s*\)+$')                  # =IF(A1>0,"ok","check") gives a word, a SUMIF for "Milk" doesn't
    words = lambda c: isinstance(c.value, str) and (not c.value.startswith("=") or bool(says.match(c.value)))
    figure = lambda c: c.value not in (None, "") and not words(c) and _kind([c.value]) == "number"
    before = 0
    for row, under in zip(rows, rows[1:]):                                     # the header of a table looks like one
        full = [c for c in row if c.value not in (None, "")]
        if before < 2 and len(full) > 2 and all(map(words, full)) and any(figure(under[c.column - 1]) for c in full if c.column > full[0].column):
            for c in full:
                c.font = _bold(c.font)
                if not c.border.bottom or not c.border.bottom.style:
                    c.border = Border(left=c.border.left, right=c.border.right, top=c.border.top, bottom=Side(style="thin", color="7F7F7F"))
        before = len(full) if under[0].row == row[0].row + 1 else 0
    for col in ws.iter_cols():                                                 # amounts typed in and left bare: 21,884,310, and one number of places
        bare = [c for c in col if type(c.value) in (int, float) and c.number_format == "General"]
        places = max((len(f"{c.value:.4f}".rstrip("0").split(".")[1]) for c in bare), default=0)
        if len(bare) > 2 and (places or min(c.value for c in bare) < 0):       # a number of an order or an account is neither
            for c in bare:
                c.number_format = "#,##0" + "." * bool(places) + "0" * places
    wide = {}
    for row in rows:
        full = [c for c in row if c.value not in (None, "")]
        for c in full:
            size = len(_shown(c.value, c.number_format)) * (1.1 if c.font.b else 1.0) + 2.5
            below = [x for r in range(c.row + 1, min(c.row + 9, ws.max_row + 1)) if (x := ws.cell(r, c.column)).value not in (None, "")][:3]
            if words(c) and c.font.b and below and all(map(figure, below)):
                if c.alignment.horizontal in (None, "general", "left"):                    # a header stands over its figures
                    c.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
                size = max(max(map(len, c.value.split())) * 1.1 + 2.5, min(size, 14))
            elif words(c) and c.column > 1 and not c.alignment.indent and (
                    figure(row[c.column - 2]) or any(figure(ws.cell(x.row, c.column - 1)) and words(x) for x in below)):
                c.alignment = Alignment(horizontal=side, vertical=c.alignment.vertical, wrap_text=c.alignment.wrap_text, indent=1)
                size += 1                                                                  # air between a figure and the words after it
            if c in joined or words(c) and not c.alignment.wrap_text and len(full) == 1 and size > 30:
                continue                                                                   # a title or a note runs over the empty cells beside it
            wide[c.column] = max(wide.get(c.column, 0), min(size, WIDEST))
    dims = {col: ws.column_dimensions[letter(col)] for col in wide}
    crowded = sum(max(d.width, wide[c]) for c, d in dims.items() if not d.hidden) > PAGE           # too wide to read on paper: no spare width
    for col, d in dims.items():
        if not d.hidden and (d.width < wide[col] or crowded):
            d.width = round(wide[col], 1)
    for row in rows:                                                           # words that would run into the next filled cell wrap
        for c, x in zip(row, row[1:]):
            if isinstance(c.value, str) and not c.value.startswith("=") and x.value not in (None, "") and c not in joined:
                n = _rows(c.value, ws.column_dimensions[letter(c.column)].width)
                if n > 1:
                    c.alignment = Alignment(horizontal=c.alignment.horizontal, vertical=c.alignment.vertical or "top", wrap_text=True, indent=c.alignment.indent)
                    ws.row_dimensions[c.row].height = max(ws.row_dimensions[c.row].height or 15, 15 * n + 1)
    ws.sheet_view.showGridLines = False
    last = ws.max_column
    total = sum(ws.column_dimensions[letter(c)].width for c in range(1, last + 1) if not ws.column_dimensions[letter(c)].hidden)
    notes = [c for row in rows for c in row if isinstance(c.value, str) and not c.value.startswith("=") and c not in joined
             and all(x.value in (None, "") for x in row if x.column > c.column)]
    room = max(total, 95)
    for c in notes:                                                            # a long note breaks at the edge of the page
        left = room - sum(ws.column_dimensions[letter(k)].width for k in range(1, c.column))
        n = _rows(c.value, left)
        if n > 1 and left >= 40:
            end, w = c.column, ws.column_dimensions[letter(c.column)].width
            while w < left - 1:
                end += 1
                w += ws.column_dimensions[letter(end)].width
            if end > c.column and not any(ws.cell(c.row, k) in joined for k in range(c.column, end + 1)):
                ws.merge_cells(start_row=c.row, end_row=c.row, start_column=c.column, end_column=end)
            c.alignment = Alignment(horizontal=c.alignment.horizontal or side, vertical="top", wrap_text=True, indent=c.alignment.indent)
            ws.row_dimensions[c.row].height = max(ws.row_dimensions[c.row].height or 15, 15 * n + 1)
    for row in rows:                                                           # beside words on two lines a figure stands at the first
        if any(c.alignment.wrap_text and c.alignment.vertical == "top" for c in row):
            for c in row:
                if c.value not in (None, "") and c.alignment.vertical != "top":
                    a = copy(c.alignment)
                    a.vertical = "top"
                    c.alignment = a
    _print(ws, room if notes else total, ws.max_row + 1)
    if not ws.page_setup.fitToHeight and not ws.print_title_rows:              # the header stands on every printed page
        full = {row[0].row: sum(c.value not in (None, "") for c in row) for row in rows}
        head = next(r for r, n in full.items() if n >= max(full.values()) - 1)
        ws.print_title_rows = f"{head}:{head}"


# ------------------------------------------------------------------------------------------------------- small parts
def _bold(font):
    f = copy(font)
    f.b = True
    return f


def _kind(cells):
    full = [v for v in cells if v not in (None, "")]
    if full and all(isinstance(v, (int, float, dt.date, *CLOCK)) or isinstance(v, str) and (v.startswith("=") or re.fullmatch(r"[-\u2212+(]?[\d.,\s]+(?:%|x)?\)?", v)) for v in full):
        return "number"
    return "words"


def _format(cells, kind):
    nums = [v for v in cells if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if any(isinstance(v, dt.date) for v in cells):
        return "d mmm yyyy" + " h:mm" * any(isinstance(v, dt.datetime) and v.time() != dt.time() for v in cells)
    clock = [v for v in cells if isinstance(v, CLOCK)]
    if clock and not nums:
        return ("[h]:mm" if any(isinstance(v, dt.timedelta) for v in clock) else "h:mm") + ":ss" * any(
            v.seconds % 60 if isinstance(v, dt.timedelta) else v.second for v in clock)
    if kind != "number":
        return ""
    if nums and all(isinstance(v, int) and 1900 <= v <= 2100 for v in nums):
        return "0"
    return '#,##0.0;-#,##0.0;"-"' if any(isinstance(v, float) and v != int(v) for v in nums) or not nums and cells else '#,##0;-#,##0;"-"'


def _shown(v, fmt):
    if v is None:
        return ""
    more = (":00" if re.search("s", fmt or "", re.I) else "") + (" PM" if "/p" in (fmt or "").lower() else "")
    if isinstance(v, dt.date):
        return "30 Sep 2027" + (" 22:00" + more) * ("h" in (fmt or "").lower())
    if isinstance(v, CLOCK):                                                   # 1:30 is counted as 01:30
        return f"{int(v.total_seconds() // 3600) if isinstance(v, dt.timedelta) else 0:02d}:00{more}"
    if isinstance(v, str):
        return "0,000,000" if v.startswith("=") else v
    n = len(m[1]) if (m := re.search(r"0\.(0+)", fmt or "")) else 0
    return f"{v * 100:.{n}f}%" if "%" in (fmt or "") else f"{v:,.{n}f}"


def _rows(text, width):
    """How many lines the text takes in a column this many characters wide."""
    n = 0
    for part in str(text).split("\n"):
        at, n = 0, n + 1
        for w in part.split():
            size = len(w) * 0.92
            if at and at + 0.7 + size > width:
                n, at = n + 1, size
            else:
                at += size + 0.7 * bool(at)
            n += max(0, math.ceil(size / max(4, width)) - 1)
    return max(1, n)
