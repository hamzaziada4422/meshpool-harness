"""Sheets that are ready to send: write the content, the look comes by itself (header, widths from the text, wrapped lines,
number formats, printing). The workbook is ordinary openpyxl: s.ws is the sheet, for anything that is not here.

    import os, sys; sys.path.insert(0, os.environ["TMPDIR"])      # where this file is in a chat
    from sheet import Book
    b = Book(small=True)                                          # rtl=True for Arabic, colors=dict(main="24527A")
    s = b.sheet("Inputs", "Inputs for the 2027 budget", "Blue figures may be changed.")
    x = s.inputs([("Price rise", 0.03, "0.0%", "Offer of 4 December"), ("Export contracts", 128, "#,##0", "The two contracts of November")])
    s = b.sheet("Budget", "Sales grow 9% in 2027, most of it from exports", "EGP million")
    t = s.table(["Line", "2026", "2027", "Growth"],
                [["Home", 410, "=[2026]*(1+" + x["Price rise"] + ")", "=[2027]/[2026]-1"], ["Export", 95, "=" + x["Export contracts"], "=[2027]/[2026]-1"]],
                formats={"Growth": "0.0%"}, total="Total")
    s.note("Export follows the two contracts signed in November.")
    s.checks([("Total ties to the ledger", "=" + t.at("2026", "Total"), 505)], title="Checks")
    b.save("Budget 2027.xlsx")

- One row for each thing: a list of buyers or risks is a table, not lines of text in one cell. "=[Name]*2" is the cell of that column in the same row. t.at("2027") is the column for a formula on any sheet, t.at("2027", "Export") one cell. total="Total" adds a row of sums where the column can be added: no years, running numbers, prices, shares. total=("Total", "Litres", "Sales") adds these columns.
- Few sheets: tables stand under each other on one, each with its title=, a column of words last. The front sheet is made first and filled last: a = b.sheet("Answer", "the answer in a sentence"), then a.table(...) of the few results and the word of checks().
  small=True tells each source beside its input and makes no sheet for sources or checks. For a large model leave it out: a sheet Sources, or s.sources() after s.checks([...]) to put them on that sheet.
- Their data is a workbook: b = Book(small=True, file="Sales 2026.xlsx") puts your sheets before theirs, which stay as they are. Read them by formula ("=SUMIFS('Sales'!C2:C90,'Sales'!A2:A90,[Site])"), never typed again. Save under another name or in another folder: theirs is not written over.
- formats: by column, as Excel writes them ("0.0%", "0.0x", "#,##0"). mark=["Export"] brings out rows by their first cell. bad="breach": the word of a check of your own that shows red. b.words(text): words out of a document that are no formula, also when they start with "=".
- Where a figure comes from, in inputs() or any cell of a table: b.source("Lease", file="lease.pdf", page=7, quote="...", date=...), cell="Costs!B4" in a workbook, for the web url= and read= (the day), and other=(210, "Website", "why the first is used") when a second one disagrees. A figure you
  chose: b.assumption("why"). save() compares each figure with the cell of the file that you named, and a row of figures with a range of as many cells. inputs(..., info=["Shops"]): there to be read, no formula needs it.
- A model by period: b.periods([2026, 2027, 2028], units=True) gives each its column on every sheet, after one for the unit. s.lines([("Units", [10, 11, 12]), ("Price", [5, "=[Price -1]*1.02"]), ("Sales", "=[Units]*[Price]", "#,##0", "EGP k")]): [Units -1] is the period before, [Debt!Loan, closing]
  another sheet, also in the column 2027 of a table. s.roll("Loan", "=" + x["Loan"], [("Repaid", [-3, -3, -3]), ("Interest", "=[Opening]*" + x["Rate"])]): opening, moves, closing and its own check.
- Outcomes over two inputs: s.grid("Value", "=" + cash + "/([Rate]-[Growth])", down=("Rate", x["Rate"], 0.01), across=("Growth", x["Growth"], 0.005), result=cell).
- A layout of its own: ws = b.wb.create_sheet("Model") and plain openpyxl; b.cite(ws["H5"], source) writes a source into an empty cell, or beside the figure that stands there; b.column(2027) is a period's column. Without Book: from sheet import finish, and finish(wb) just before wb.save("Model.xlsx"); finish(ws) for one new sheet in a file the person gave.
- save() prints what a reader would trip over. Fix that in the script and run it again. A newer function (=XLOOKUP) gets the prefix that the file needs from save() and finish().
"""
import csv
import datetime as dt
import io
import itertools
import math
import os
import re
import zipfile
from copy import copy
from pathlib import Path
from urllib.parse import quote as escaped

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.formula import Tokenizer
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.numbers import is_date_format
from openpyxl.utils import FORMULAE, column_index_from_string
from openpyxl.utils import get_column_letter as letter
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.pagebreak import Break, RowBreak

PAGE = 142                     # characters that stand on an A4 page lying down in the size they have on screen
WORDS = {"PASS": "passes", "FAIL": "fails"}      # a sheet speaks plainly
BESIDE = "A file opens with a click while it stays in the same place beside this workbook."
STAYS = "A file opens with a click while it and this workbook stay where they are."
AR = {"Source": "المصدر", "File": "الملف", "Page": "الصفحة", "Cell": "الخلية", "Words": "النص المنقول", "Date": "التاريخ", "Link": "الرابط", "Read on": "تاريخ الاطلاع", "page": "صفحة",
      "Line": "البند", "Unit": "الوحدة", "opening": "أول المدة", "closing": "آخر المدة", "Assumption": "افتراض", "Sources": "المصادر", "Checks": "المراجعة",
      "Where the figures come from": "من أين جاءت الأرقام", BESIDE: "يفتح الملف بنقرة ما دام في مكانه بجانب هذا المصنف.", STAYS: "يفتح الملف بنقرة ما دام هو وهذا المصنف في مكانيهما.",
      "Where two sources disagree": "حيث يختلف مصدران", "Figure": "الرقم", "Used": "المستخدم", "Other figure": "الرقم الآخر", "Other source": "المصدر الآخر", "Why the first is used": "لماذا استُخدم الأول",
      "Input": "المدخل", "Value": "القيمة", "Check": "الفحص", "Found": "الموجود", "Should be": "المطلوب", "Difference": "الفرق", "Result": "النتيجة", "All checks": "كل الفحوص", "ok": "مطابق", "check": "غير مطابق",
      "Place": "الموضع", "File or link": "الملف أو الرابط", "step": "الخطوة", "down": "رأسيًا", "across": "أفقيًا", "the middle is the result of today": "الوسط هو نتيجة اليوم",
      "another source differs": "مصدر آخر يختلف", "Used instead of": "استُخدم بدلًا من", "for information": "للعلم", "open": "فتح", "closing is the first opening and every move": "الرصيد الأخير هو أول رصيد وكل الحركات"}
MONTHS = "يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر".split()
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


class Source(str):
    """The words that stand beside a figure ("Lease of Maadi, page 7") and, in .on, all that is known of where it comes from."""
    on = None                      # None: words alone, an assumption; .bare says that its reason is missing
    bare = False


def _said(v):
    """Words out of a document: they stay words, also when they start with "="."""
    return Source(v) if isinstance(v, str) and v.startswith("=") else v


def _label(v, names=(), wb=None):
    """A row's name or a heading. It stays words, also when it starts with "=", unless it can only be meant as a formula: it reads a cell or a named
    column, or calls a function, and leads nowhere outside the workbook."""
    if not _live(v):
        return v
    text = re.sub(r"\[([^\[\]]+)\]", lambda m: "A1" if m[1] in names else m[0], v)
    given = {n.casefold() for n in wb.defined_names} if wb else set()
    try:
        parts = Tokenizer(text).items
    except Exception:                                                          # a text that isn't built like a formula
        return Source(v)
    calls = [p.value.rstrip("(").upper() for p in parts if p.type == "FUNC" and p.subtype == "OPEN"]
    reads = [p.value for p in parts if p.type == "OPERAND" and p.subtype == "RANGE"]
    meant = (calls or reads) and all(c in FORMULAE or c in NEWER or c.startswith("_XL") for c in calls) and all(_CELLS.fullmatch(r) and "|" not in r or r.casefold() in given for r in reads)
    out = calls and any(re.search(r"://|\\\\|mailto:", p.value, re.I) for p in parts if p.subtype == "TEXT")
    return v if meant and not out else Source(v)


def _live(v):
    return isinstance(v, str) and not isinstance(v, Source) and v.startswith("=")


def _words(cell, text):
    """Writes words that are never a formula, now or when someone goes over the cell in Excel."""
    cell.value = str(text)
    if cell.data_type == "f":
        cell.data_type, cell.quotePrefix = "s", True


class Book:
    def __init__(self, colors=None, font="Calibri", rtl=False, small=False, file=None):
        """small: each source is told beside its input, with its words, and the checks of the balances stand under the working: no sheet is made for
        them. file: the person's own workbook. The new sheets go before theirs, which stay as they are and are read by formula ("=Sales!C4")."""
        self.when, self.units, self.cites, self.typed, self.later, self.rolls, self.tests, self.files = [], False, [], [], [], [], [], []
        self.reds, self.grids, self.home, self.rolled = set(), [], None, None
        self.beside, self.figured, self.added, self.empty, self.open = [], [], [], [], []
        self.aside = {}
        self.small, self.file, self.theirs = small, file and Path(file), []
        self.wb, self.rtl, self.font, self.sheets, self.faults, self.sizes = Workbook() if not file else load_workbook(file, rich_text=True, keep_vba=self.file.suffix.lower() == ".xlsm"), rtl, font, [], [], {}
        if file:
            self.theirs = [*self.wb._sheets]
        else:
            self.wb.remove(self.wb.active)
        self.main = str((colors or {}).get("main", "1F6F68")).lstrip("#").upper()
        r, g, b = (int(self.main[i:i + 2], 16) for i in (0, 2, 4))
        self.tint = "".join(f"{round(255 - (255 - c) * 0.12):02X}" for c in (r, g, b))

    def sheet(self, name, title, under=""):
        """A sheet with its message in the first row and, under it, what it is, the unit and the date."""
        clean = re.sub(r"[\[\]:*?/\\]", " ", str(name)).strip()[:31]
        s = Sheet(self, self.wb.create_sheet(clean, self.wb._sheets.index(self.theirs[0]) if self.theirs else None), str(title), str(under or ""))
        self.sheets.append(s)
        return s

    def _t(self, word):
        """A word that this file writes by itself, in the language of the book."""
        return AR.get(word, word) if self.rtl else word

    # -------------------------------------------------------------------------------------- where a figure comes from
    def source(self, name, file=None, page=None, cell=None, quote="", date=None, url="", read=None, other=None):
        """What stands behind a figure. file: from the folder the script runs in; page or cell: the place in it; quote: its words; date: of the
        figure or the paper; url and read: the address and the day it was read; other: (value, source, why the first is used)."""
        name, own = str(name), Path(file).name if file else ""
        say = own if own and Path(own).stem.casefold() == name.casefold() else f"{name} ({own})" if own and own.casefold() not in name.casefold() else name
        when = self._day(date) if date else f"{self._t('Read on').lower()} {self._day(read)}" if read else ""
        place = (f"{self._t('page')} {page}" if re.search(r"\d", str(page)) else str(page)) if page else ""
        s = Source(", ".join([say, *(x for x in (place, str(cell or ""), when) if x and x not in name)]))
        if self.small and str(quote or "").strip():
            s = Source(f'{s}: "{str(quote).strip()}"')
        if other:
            if len(other) != 3 or not str(other[2] or "").strip():
                raise ValueError(f"{name}: other is (the other value, its source, why the first is used)")
            s = s if self.small else Source(f"{s} ({self._t('another source differs')})")
        s.on = {"Source": str(name), "File": Path(file) if file else None, "Page": page, "Cell": cell, "Words": quote, "Date": date,
                "Link": url if not url or "://" in url else "https://" + url, "Read on": read, "other": other}
        return s

    def _day(self, d):
        return f"{d.day} {MONTHS[d.month - 1] if self.rtl else format(d, '%b')} {d.year}" if isinstance(d, dt.date) else str(d)

    def assumption(self, why):
        """A figure you chose, with the reason."""
        s = Source(f"{self._t('Assumption')}: {str(why or '').strip()}")
        s.bare = not str(why or "").strip()
        return s

    def words(self, text):
        """Words out of a document for any cell of a table: never a formula, also when they start with "="."""
        return Source(text)

    def cite(self, cell, source):
        """Writes a source into an empty cell of a sheet made by hand, with its link. What stands in the cell stays: save() puts the source beside it,
        or into a comment on it when that place is taken."""
        if cell.value in (None, "") or cell.data_type == "s" and (cell.value == str(source) or any(c is cell for c, *_ in self.cites)):
            self.cites = [x for x in self.cites if x[0] is not cell]
            _words(cell, source)
            if getattr(source, "on", None):
                self.cites.append((cell, source, None))
        elif not any(c is cell and s == source for c, s in self.beside):
            self.beside.append((cell, source))

    def _placed(self):
        """The sources of cells that hold something already, once the sheets are filled: in the next cell when it is free, else in a comment."""
        late = [x for x in self.cites if x[2] is None and x[0].value is not None and x[0].data_type != "s"]        # a figure came into the cell after its source
        asked, self.beside = [x[:2] for x in late if x[:2] not in self.beside] + self.beside, []
        self.cites = [x for x in self.cites if x not in late]
        spots = {(c.parent.title.casefold(), c.row, c.column + 1) for c, _ in asked}
        for sheet, _, text in _formulas(self.wb) if asked else ():             # words would spoil what reads the empty cell
            spots -= {k for sh, r1, c1, r2, c2 in _areas(text, sheet) for k in spots if k[0] == sh.casefold() and r1 <= k[1] <= r2 and c1 <= k[2] <= c2}
        for cell, s in asked:
            ws, r, c = cell.parent, cell.row, cell.column + 1
            tables = [t for own in self.sheets if own.ws is ws for t in own.tables]
            near = [ws._cells.get((k, c)) for k in (r, r - 1, r + 1)]          # an empty cell between figures is a gap among them, no place for words
            free = (ws.title.casefold(), r, c) in spots and not isinstance(near[0], MergedCell) and (near[0] is None or near[0].value in (None, "")) and not any(
                x is not None and x.value is not None and x.data_type != "s" for x in near[1:])
            if free and (not tables or any(t.first <= r <= t.last and c <= len(t.header) for t in tables)):
                spot = ws.cell(r, c)
                _words(spot, s)
                spot.alignment = Alignment(horizontal="right" if self.rtl else "left", vertical=cell.alignment.vertical, wrap_text=bool(tables), indent=1)
            else:
                spot = cell
                _remark(cell, s)
            if getattr(s, "on", None):
                label = next((x.value for x in ws[r] if x.data_type == "s" and x is not spot), cell.coordinate)
                self.cites.append((spot, s, (label, "=" + _ref(ws, f"${letter(cell.column)}${r}"), cell.number_format)))
                self.figured.append((cell, label, s))

    def _told(self, folder):
        """The sources of a small book: beside each figure stands also what another source says, and a click opens the file or the address."""
        for cell, s, of in self.cites:
            if s.on["other"]:
                v, name, why = s.on["other"]
                shown = _shown(v, _whole(v, of[2])) if of and type(v) in (int, float) else str(v)
                more = f"{self._t('Used instead of')} {shown} ({name}): {why}"
                _words(cell, f"{cell.value}. {more}") if cell.data_type == "s" and cell.value.startswith(s) else _remark(cell, more)
            if s.on["Link"] and not s.on["Read on"]:
                self.faults.append(f'{cell.parent.title}: "{s.on["Source"]}" has an address and no day: give read=, the day it was read')
            if s.on["File"] and s.on["File"].exists():
                self.files.append((cell, s.on["File"].resolve(), s.on["Cell"] if "!" in str(s.on["Cell"]) else None))
            elif s.on["Link"]:
                _link(cell, self, target=s.on["Link"])
            if s.on["File"] and not s.on["File"].exists():
                self.faults.append(f"{cell.parent.title}: {s.on['File']} was not found, so nothing leads to it: give its path from the folder the script runs in")
        self.cites = []
        for cell, file, place in self.files:                                   # from where this copy of the workbook stands
            _link(cell, self, target=_beside(file, folder), location=place)

    def _sources(self, folder):
        """The sheet Sources: a row for each, a link from every cell that names it and from the row to the file or the address."""
        key, rows, spot = lambda s: repr([v for k, v in s.on.items() if k != "other"]), {}, self.home
        for _, s, _ in self.cites:
            rows.setdefault(key(s), s)
        show = {k: dict(s.on) for k, s in rows.items()}
        if spot and spot.tables:                                               # under other tables: few columns, the words last, so that they widen none of theirs
            for on in show.values():
                on["Place"] = ", ".join(str(x) for x in (f"{self._t('page')} {on['Page']}" if on["Page"] else "", on["Cell"] or "") if x)
                on["File or link"], on["Link"] = on["File"] or on["Link"], on["Link"] if on["File"] else None
                if not on["Date"] and on["Read on"]:
                    on["Date"], on["Read on"] = f"{self._t('Read on').lower()} {self._day(on['Read on'])}", None
        order = ("Source", "Place", "Date", "File or link", "Read on", "Link", "Words") if spot and spot.tables else ("Source", "File", "Page", "Cell", "Words", "Date", "Link", "Read on")
        have = [k for k in order if any(on[k] not in (None, "") for on in show.values())]
        files = any(s.on["File"] for s in rows.values())
        near = all(folder in s.on["File"].resolve().parents for s in rows.values() if s.on["File"])
        if rows:
            words, beside = self._t("Where the figures come from"), self._t(BESIDE if near else STAYS) if files else ""
            page = spot or next((s for s in self.sheets if s.ws.title.casefold() == self._t("Sources").casefold()), None) or self.sheet(self._t("Sources"), words, beside)
            t = page.table([self._t(k) for k in have], [[_said(v.name if isinstance(v := on[k], Path) else v) for k in have] for on in show.values()], typed=False, title=words if spot else "")
            if spot and beside:
                page.note(beside)
            page.firm = [have.index(k) for k in ("File", "Link", "File or link") if k in have]
        col = lambda k: have.index(k if k in have else "File or link") + 1
        at = {k: t.first + i for i, k in enumerate(rows)}
        for cell, s, _ in self.cites:
            _link(cell, self, location=_ref(page.ws, f"A{at[key(s)]}"))
        for k, s in rows.items():
            if s.on["Link"]:
                _link(page.ws.cell(at[k], col("Link")), self, target=s.on["Link"])
                if not s.on["Read on"]:
                    self.faults.append(f'{page.ws.title}: "{s.on["Source"]}" has an address and no day: give read=, the day it was read')
            if s.on["File"] and s.on["File"].exists():
                self.files.append((page.ws.cell(at[k], col("File")), s.on["File"].resolve(), s.on["Cell"] if "!" in str(s.on["Cell"]) else None))
            elif s.on["File"]:
                self.faults.append(f"{page.ws.title}: {s.on['File']} was not found, so nothing leads to it: give its path from the folder the script runs in")
        both = [(s, of) for _, s, of in self.cites if s.on["other"]]
        if both:
            heads = [self._t(k) for k in ("Figure", "Used", "Source", "Other figure", "Other source", "Why the first is used")]
            t = page.table(heads, [[*(of or ("", ""))[:2], _said(s.on["Source"]), s.on["other"][0], *map(_said, s.on["other"][1:])] for s, of in both], title=self._t("Where two sources disagree"), typed=False)
            for i, (s, of) in enumerate(both):
                for c in (2, 4):
                    page.ws.cell(t.first + i, c).number_format = _whole(s.on["other"][0], of[2]) if of else "General"
        self.cites = []
        for cell, file, place in self.files:                                   # from where this copy of the workbook stands
            _link(cell, self, target=_beside(file, folder), location=place)

    def _asks(self):
        """A formula of the script that asks a check of an Arabic book whether it says "ok" asks for the word that stands there."""
        if not self.rtl or not self.tests:
            return
        at = [(t.sheet.ws.title.casefold(), t.first, t.last) for t in self.tests]
        for ws in self.wb.worksheets:
            for c in list(ws._cells.values()):
                if c.data_type == "f" and isinstance(c.value, str) and re.search('"(?:ok|check)"', c.value) and any(
                        (a[0].casefold(), 5) == (s, a[2]) and a[1] <= z and a[3] >= y for a in _areas(c.value, ws.title) for s, y, z in at):
                    c.value = re.sub(r'(?i)(<>|=)(\s*)"(ok|check)"|(COUNTIF\([^()]*,\s*)"(ok|check)"(?=\s*\))|"(ok|check)"(?=\s*(?:=|<>))',
                                     lambda m: (m[1] or "") + (m[2] or "") + (m[4] or "") + f'"{self._t((m[3] or m[5] or m[6]).lower())}"', c.value)

    def _hollow(self):
        """Formulas that read a total which was left empty: they would count nought."""
        open_ = {(ws.title.casefold(), r, c): n for ws, r, c, n in self.empty if ws.cell(r, c).value is None}
        for sheet, at, text in _formulas(self.wb) if open_ else ():
            for a in _areas(text, sheet):
                if a[1:3] == a[3:] and (n := open_.get((a[0].casefold(), *a[1:3]))):
                    self.faults.append(f'{sheet}!{at} reads the total of "{n}", which is left empty: name the columns that the total adds, total=("Total", "{n}", ...), or work the figure out')

    def _aligned(self):
        """The same periods in one column on every sheet, and the formulas that named the cells of a table before it made room for the unit."""
        at = {}
        for s in self.sheets:
            for t in s.tables:
                c = next((k for k, h in enumerate(t.header) if (h == self.when[0] if self.when else _YEAR.search(h))), None)
                run = c and [*itertools.takewhile(lambda h: h in self.when if self.when else _YEAR.search(h), t.header[c:])]
                if run and (len(run) > 2 or run == self.when) and len(set(run)) == len(run):
                    at.setdefault(tuple(run), {}).setdefault(letter(c + 1), []).append(s.ws.title)
        for run, cols in at.items():
            if len(cols) > 1:
                self.faults.append(f"{run[0]} stands in " + " and ".join(f"column {c} on {_list(list(dict.fromkeys(tabs)), 3)}" for c, tabs in sorted(cols.items()))
                                   + (": one column for a period on every sheet. Keep one column before the periods, and name cells with [Name] and t.at(...)" if self.when else
                                      ". Are they lines of one model? Then b.periods([...], units=True) gives each period one column on every sheet"))
        moved = [t for s in self.sheets for t in s.tables if t.moved]
        for sheet, where, text in _formulas(self.wb) if moved else ():
            for a in _areas(re.sub(r"\$[A-Z]{1,3}\$\d+", "0", text), sheet):         # t.at() writes $C$5, a hand mostly C5
                for t in moved:
                    if a[0].casefold() == t.sheet.ws.title.casefold() and a[1] <= t.last + 1 and a[3] >= t.first and a[4] >= 2 and not (
                            sheet == t.sheet.ws.title and where and t.first <= int(re.sub(r"\D", "", where)) <= t.last + 1):
                        self.faults.append(f"{sheet}!{where} names cells of {a[0]} by hand, " + ("and column B is empty there" if a[2] == a[4] == 2 else "is the column still right?")
                                           + f" {t.header[2]} stands in column C, as on the other sheets: use t.at(...)")

    def _still(self):
        """A grid whose formula reads something that hangs on an axis itself: that part stays at the value of today, and only the middle is right."""
        for s, title, formula, *axes in self.grids:
            reads = [a for a in _areas(formula, s.ws.title)]
            for name, cell in axes:
                goal = next(_areas(cell, s.ws.title))
                if any(a[0].casefold() == goal[0].casefold() and a[1] <= goal[1] <= a[3] and a[2] <= goal[2] <= a[4] for a in reads):
                    continue                                                   # it is turned from today's value to that of the axis
                for sh, r1, c1, r2, c2 in reads:
                    if (at := _hangs(self.wb, (sh, r1, c1, r2, c2), goal)):
                        self.faults.append(f'{s.ws.title}: the grid "{title}" reads {at}, which hangs on {name} too, so that part stays at the value of today: work it out in the formula with [{name}]')
                        break

    def _red(self):
        """The word of a check that fails is red: in the tables, and in every cell that only shows a check from elsewhere."""
        said = {(t.sheet.ws.title.casefold(), r, 5): (self._t("check"),) for t in self.tests for r in range(t.first, t.last + 1)}
        done, new = set(said), {}
        for s in self.sheets:
            for t in s.tables:
                for row in s.ws.iter_rows(min_row=t.first, max_row=t.last, min_col=2, max_col=len(t.header)):
                    for c in row:
                        if (at := (s.ws.title.casefold(), c.row, c.column)) not in said and isinstance(c.value, str):
                            words = tuple(w for w in t.bad if c.value == w or _live(c.value) and f'"{w}"' in c.value) or (_live(c.value) and _fails(self.wb, s.ws.title, c.value))
                            if words:
                                said[at] = new[c] = words
        for ws in self.wb.worksheets if said else ():
            for c in list(ws._cells.values()):
                to, steps = c, 20
                while steps and to is not None and to.data_type == "f" and isinstance(to.value, str) and re.fullmatch(_PLAIN, to.value):
                    sh, r, k, *_ = next(_areas(to.value, to.parent.title))
                    if words := said.get((sh.casefold(), r, k)):
                        new[c] = words
                        break
                    to, steps = self.wb[sh]._cells.get((r, k)) if sh in self.wb.sheetnames else None, steps - 1
        runs = []                                                              # one rule for cells that stand under each other
        for c, words in sorted(new.items(), key=lambda t: (t[0].parent.title, t[0].column, t[0].row)):
            if (c.parent.title.casefold(), c.row, c.column) in done or (c.parent.title, c.coordinate) in self.reds:
                continue
            self.reds.add((c.parent.title, c.coordinate))
            if runs and runs[-1][2] == words and (z := runs[-1][1]).parent is c.parent and (z.column, z.row + 1) == (c.column, c.row):
                runs[-1][1] = c
            else:
                runs.append([c, c, words])
        for a, z, words in runs:
            for w in words:
                a.parent.conditional_formatting.add(f"{a.coordinate}:{z.coordinate}", _rule(w, "B3261E"))

    def _match(self):
        """Figures that the cell or line named in their source does not hold. In a table only a row with one typed figure can be told, and only
        when that figure stands near the cell that was named: a rank beside a name is not what the source is for. A source that names as many cells
        as its row has typed figures, or its column when its row has none, stands for all of them in order."""
        asked = [(c, f'{c.parent.title}: "{n}"', c.value, s, True) for c, n, s, *_ in self.typed + self.figured if getattr(s, "on", None)]
        for cell, s, _ in self.cites:
            if not any(cell.parent is c.parent and cell.row == c.row for c, *_ in asked):
                row = [x for x in cell.parent[cell.row] if type(x.value) in (int, float)]
                if len(row) == 1:
                    label = next((x.value for x in cell.parent[cell.row] if isinstance(x.value, str) and x is not cell), row[0].coordinate)
                    asked.append((row[0], f'{cell.parent.title}: "{label}"', row[0].value, s, False))
                elif n := _cells_named(s.on["Cell"]):
                    line = row or [x for (x,) in cell.parent.iter_rows(min_col=cell.column, max_col=cell.column) if type(x.value) in (int, float)]
                    if len(line) == n:
                        near = cell.parent[cell.row] if row else [x for (x,) in cell.parent.iter_rows(min_col=cell.column, max_col=cell.column, max_row=line[0].row)]
                        label = next((x.value for x in near if isinstance(x.value, str) and x is not cell), line[0].coordinate)
                        asked.append((line[0], f'{cell.parent.title}: "{label}"', tuple(x.value for x in line), s, False))
        for _, name, v, s, _ in asked:
            if said := unlike_its_words(name.partition(": ")[2].strip('"'), v, s.on["Words"]):
                self.faults.append(f"{name} is {_told(v)}, and the words quoted for it say {said}. Which is right? If it is worked out from them, write the formula")
        files = {}
        for _, name, v, s, sure in asked:
            if s.on["File"] and s.on["File"].suffix.lower() in (".xlsx", ".xlsm", ".csv") and s.on["File"].is_file() and s.on["Cell"] not in (None, "") \
                    and (type(v) in (int, float, tuple) or isinstance(v, dt.date)):
                files.setdefault(s.on["File"], []).append((name, v, s.on["Cell"], s.on["Page"], sure))
        for file, items in files.items():
            theirs = None
            try:
                theirs = _Theirs(file)
                self.faults += theirs.compare(items)
            except Exception:                                                  # a file that can't be read here can't be compared
                continue
            finally:
                if theirs and not theirs.csv:
                    theirs.wb.close()                                          # Windows lets nobody save a file that is still open here

    def _ask(self):
        """Inputs with neither a source nor a reason, and those that nothing in the workbook reads."""
        for ws in dict.fromkeys(c.parent for c, *_ in self.typed):
            mine = [t for t in self.typed if t[0].parent is ws]
            bare = [n for _, n, s, _ in mine if getattr(s, "bare", False)]
            none = [n for c, n, s, _ in mine if not str(s or "").strip() and isinstance(c.value, (int, float, dt.date)) and not isinstance(c.value, bool)]
            if none:
                self.faults.append(f"{ws.title}: no source for {_list(none)}: give b.source(...), or b.assumption(why) for a figure you chose")
            if bare:
                self.faults.append(f"{ws.title}: an assumption without its reason: {_list(bare)}")
        left, blind = _unread(self.wb, [(c, n) for c, n, _, info in self.typed if not info])
        for ws in dict.fromkeys(c.parent for c, _ in left):
            names = _list([n for c, n in left if c.parent is ws])
            self.faults.append(f"{ws.title}: is {names} used? {blind} can't be followed here" if blind else
                               f"{ws.title}: no formula reads {names}: use it, take it out, or name it in info=[...] when it is only there to be read")

    # ------------------------------------------------------------------------------------------------ the periods
    def periods(self, names, units=False):
        """The periods of every tab, each in one column from now on. units: a column for the unit stands before them."""
        if self.when:
            raise ValueError("the periods are set once for the whole workbook")
        self.when, self.units = [str(n) for n in names], units
        if len(set(self.when)) < len(self.when):
            raise ValueError(f"a period stands twice in {self.when}")

    def column(self, period):
        """The column of a period, such as "C", for a tab written by hand."""
        return letter(2 + self.units + self.when.index(str(period)))

    def _like(self, v):
        """The format of the cell that a plain link shows."""
        got = re.fullmatch(_PLAIN, str(v))
        at = got and next(_areas(v, ""))
        fmt = at and at[0] in self.wb.sheetnames and self.wb[at[0]].cell(at[1], at[2]).number_format
        return fmt if fmt and fmt != "General" else ""

    def save(self, path):
        for cell, text in self.later:                                          # lines of tabs that were not there yet
            cell.value = re.sub(r"\[([^\[\]]+)\]", lambda m: self._line(m[1], cell.column) or _raise(KeyError(f"{cell.parent.title}!{cell.coordinate}: there is no line {m[1]!r}")), text)
        self.later = []
        self._opened()
        path = Path(path)
        if self.file and self.file.suffix.lower() == ".xlsm":                  # with their macros it opens under no other ending
            path = path.with_suffix(".xlsm")
        path = _free(path, self.file)
        if self.rolls:                                                         # balances that no checks() has taken up
            old, ok, bad = self.tests[0] if self.tests else None, self._t("ok"), self._t("check")
            page = old.sheet if old else self.home or self.small and self.rolled or self.sheet(self._t("Checks"), self._t("Checks"))
            more = page.checks([], title=self._t("Checks") if page is self.rolled and not old else "")
            if old:
                m = page.ws.cell(old.first, 5)
                m.value = f'=IF(AND(COUNTIF(E{old.first + 1}:E{old.last},"{ok}")=ROWS(E{old.first + 1}:E{old.last}),{more.split("!")[-1]}="{ok}"),"{ok}","{bad}")'
        self._placed()
        self._asks()
        self._match()
        self._ask()
        self._still()
        self._aligned()
        self._hollow()
        self._red()
        (self._told if self.small and not self.home else self._sources)(Path(path).resolve().parent)
        for s in self.sheets:
            s._finish()
        pages = sum(s.pages for s in self.sheets)
        for ws in self.wb.worksheets:
            if ws not in [s.ws for s in self.sheets] and ws not in self.theirs:
                pages += _by_hand(ws, self.rtl, self) or 0
        for ws in self.wb.worksheets:
            if ws not in self.theirs:
                _prefixed(ws)
        _unsigned(self.wb)
        self.wb.properties.identifier = MADE
        if self.theirs:                                                        # it opens on the answer; two selected sheets would be changed together
            self.wb.active, self.wb.properties.lastModifiedBy = 0, None
            for ws in self.wb._sheets:
                for v in getattr(ws, "views", None) and ws.views.sheetView or ws.sheetViews.sheetView:
                    v.tabSelected = ws is self.wb._sheets[0]
        self.wb.save(str(path))
        own = len(self.wb._sheets) - len(self.theirs)
        print(f"{path}: {own} sheets, about {pages} printed pages" + (f", and behind them the {len(self.theirs)} of {self.file.name}" if self.theirs else ""))
        if self.theirs and (gone := _gone(self.file, path)):
            self.faults.append(f"The {_list(gone)} on the sheets of {self.file.name} can't be kept here: make a workbook of its own instead (Book without file=), with each figure's cell as its source")
        small = [s.ws.title for s in self.sheets[1:] if s.full < 0.4 and not s.ws._charts]
        if len(small) > 2:
            print(f"{_list(small)} fill less than half a page each: on one sheet they are easier to read, as tables under each other, each with its title=" + ("" if self.small else ". Book(small=True) puts the sources beside their inputs and the checks under the working"))
        for f in dict.fromkeys(self.added + self.faults):
            print(f)
        broad = [s.ws.title for s in self.sheets if s.ws.print_title_cols]
        if not self.faults:
            print(f"What was typed fits its column and each sheet prints one page wide{', but for ' + _list(broad) + ', by period over several' if broad else ''}. What the formulas give is not measured: recalculate it and look at the pages for ### and cut words.")
        return self.faults


    def _opened(self):
        """[Sales] and [Model!Sales] in a table: lines over the periods, of this sheet or another one, in the period that the column is headed with.
        What names no line is said; a column of an Excel table and another workbook in brackets are left as they are."""
        for s, cell, head in self.open:
            if not _live(cell.value):
                continue
            col = column_index_from_string(self.column(head)) if head in self.when else 0

            def one(m):
                name = m[1]
                if not name or re.search(r"^\d+$|\.xl\w+$|^[@#]", name):
                    return m[0]
                tab, _, line = name.rpartition("!")
                on = next((o for o in self.sheets if o.ws.title.casefold() == tab.strip("'").casefold()), None) if tab else s
                there = on and (line in on.named or re.sub(r"\s+-1$", "", line) in on.named)
                if there and col and not (why := "the first period has none before it" if line not in on.named and col < 3 + self.units else ""):
                    return on._cell(line, col, True)
                why = f'"{head}" is no period, so name the cell: [..] stands for a column of this table, and for a line only under a period' if there and not col else why if there else (
                    f"there is no line {line!r} on {on.ws.title}" if on else f"there is no sheet {tab!r}")
                self.faults.append(f"{cell.parent.title}!{cell.coordinate}: {m[0]} is not found, {why}")
                return m[0]
            cell.value = re.sub(r"\"(?:[^\"]|\"\")*\"|'(?:[^']|'')*'(?=!)|[\w.]+\[(?:[^\[\]]|\[[^\[\]]*\])*\]|\[([^\[\]]*)\]", one, cell.value)
        self.open = []

    def _line(self, name, col):
        """The cell of [Debt!Loan, closing] or [Debt!Loan, closing -1] in this column, or None when no such line is there yet."""
        tab, _, line = name.rpartition("!")
        s = next((s for s in self.sheets if s.ws.title == tab.strip("'")), None)
        return s and s._cell(line, col, True)


class Table:
    over, moved, span, bad, blank = False, False, 0, (), ()      # rows over the periods; with a column more for the unit; the last column that its last one runs to; words that are red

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

    def _cell(self, row, col):
        return _ref(self.sheet.ws, f"${letter(col + 1)}${self.first + row}")

    def at(self, column, row=None):
        """The column, or one cell of it, as a formula on any sheet writes it. row: the first cell's text, or its number from 0."""
        if str(column) not in self.header:                                    # "Value" finds the column that an Arabic book calls القيمة
            column = self.sheet.book._t(str(column))
        if str(column) not in self.header:
            raise KeyError(f"no column {column!r}; there are {self.header}")
        c = letter(self.header.index(str(column)) + 1)
        return _ref(self.sheet.ws, f"${c}${self.first}:${c}${self.last}" if row is None else f"${c}${self._row(row)}")


class Sheet:
    def __init__(self, book, ws, title="", under=""):
        self.book, self.ws, self.row, self.tables, self.wide, self.named, self.firm, self.long = book, ws, 1, [], {}, {}, (), []
        self.slim, self.pages, self.full = {}, 1, 0
        if title:
            self.begin(title, under)

    def begin(self, title, under=""):
        """The message in large letters and, under it, what it is, the unit and the date."""
        self._say(title, 14, True)
        if under:
            self._say(under)
        self.row += 1

    # ------------------------------------------------------------------------------------------- rows over the periods
    def _cell(self, name, col, outside=False, own=None):
        """The cell of the line `name` in this column, or in the one before for "name -1"; None for a line that is not there."""
        back = re.fullmatch(r"(.*\S)\s+-1", name)
        rows = (own or {}).get(name) or self.named.get(name)
        if not rows and back:
            rows, col = (own or {}).get(back[1]) or self.named.get(back[1]), col - 1
            if rows and col < 2 + self.book.units:
                raise ValueError(f"[{name}]: the first period has none before it. Give [the first value, \"=the formula from then on\"]")
        if rows and len(rows) > 1:
            raise ValueError(f"{len(rows)} lines are called {name!r} on {self.ws.title}: give them names of their own")
        return rows and (_ref(self.ws, f"{letter(col)}{rows[0]}") if outside else f"{letter(col)}{rows[0]}")

    def lines(self, items, title="", mark=()):
        """Rows over the periods of the book: (name, a figure or formula for each period, or one formula for all of them, format, unit). A list of
        two, [first, "=formula"], is the first period and all later ones. "[Name]" is a line in the same period, "[Name -1]" in the one before."""
        when, lead = self.book.when, 1 + self.book.units
        if not when:
            raise ValueError("b.periods([...]) comes first: it gives each period its column")
        top, rows = self.row + bool(title) + 1, []
        own = {}
        for i, it in enumerate(items):
            own.setdefault(str(it[0]), []).append(top + i)
        for it in items:
            v = [it[1]] * len(when) if isinstance(it[1], str) else list(it[1])
            if len(v) == 2 and isinstance(v[1], str) and v[1].startswith("="):
                v = v[:1] + v[1:] * (len(when) - 1)
            if len(it) > 3 and it[3] and not self.book.units:
                self.book.faults.append(f'{self.ws.title}: the unit of "{it[0]}" is not shown: set b.periods([...], units=True), and every sheet keeps a column for it')
            if len(v) != len(when):
                raise ValueError(f"{it[0]}: {len(v)} figures for {len(when)} periods, {when[0]} to {when[-1]}")
            for k, x in enumerate(v):
                if isinstance(x, str) and x.startswith("="):
                    v[k] = re.sub(r"\[([^\[\]]+)\]", lambda m: self._named(m[1], lead + k + 1, own, it[0]), x)
            rows.append([_label(it[0])] + ([it[3] if len(it) > 3 else ""] if self.book.units else []) + v)
        t = self.table([self.book._t("Line")] + [self.book._t("Unit") if any(len(it) > 3 and it[3] for it in items) else ""] * self.book.units + when, rows, title=title, mark=mark, formats=dict.fromkeys(when, "#,##0"))
        t.over = True
        for i, (it, row) in enumerate(zip(items, rows)):
            nums = [v for v in row[lead:] if isinstance(v, (int, float))]
            fmt = _excel(it[2]) if len(it) > 2 and it[2] else self.book._like(row[lead]) or _format(row[lead:], "number")
            if not (len(it) > 2 and it[2]) and any(isinstance(v, float) and v for v in nums) and max(map(abs, nums)) < 1:
                self.book.faults.append(f'{self.ws.title}: "{it[0]}" holds figures under 1: when they are shares, give the format "0.0%" after them')
            places = max((_whole(v, fmt) for v in nums), key=len, default=fmt)
            for k, v in enumerate(row[lead:], lead + 1):
                c = self.ws.cell(t.first + i, k)
                c.number_format = places
                self.wide[k - 1] = max(self.wide[k - 1], len(_shown(v, places)) + 2.5)
                if isinstance(v, str) and "[" in v and v.startswith("="):
                    self.book.later.append((c, v))
                elif not isinstance(v, str):
                    c.font = self._font(bold=c.font.b, color="0000FF")
        for name, at in own.items():
            self.named.setdefault(name, []).extend(at)
        return t

    def _named(self, name, col, own, line):
        got = self._cell(name, col, own=own)
        if not got and "!" in name:
            return self.book._line(name, col) or f"[{name}]"             # a tab that comes later: save() fills it in
        if not got and name not in self.book.when and not re.search(r"^\d+$|\.xl\w+$", name):
            raise KeyError(f"{line}: there is no line {name!r} on {self.ws.title}; there are {[*own, *self.named][:20]}")
        return got or f"[{name}]"

    def roll(self, name, opening, moves, title="", format=""):
        """A balance over the periods: what it opens with, its moves, what it closes with. Each period opens with what the one before closed with,
        and a check compares the last closing with the first opening and every move. "[Opening]" in a move is this balance's own."""
        first, last = (f"{name}{'،' if self.book.rtl else ','} {self.book._t(w)}" for w in ("opening", "closing"))
        moves = [(m[0], *[[self._own(x, first, last) for x in v] if isinstance(v, (list, tuple)) else self._own(v, first, last) for v in m[1:2]], *m[2:]) for m in moves]
        if not moves:
            raise ValueError(f"{name}: a balance without moves is one figure")
        n, lead = len(self.book.when), 1 + self.book.units
        top = self.row + bool(title) + 1
        fmt = format or self.book._like(opening) or _format([v for v in [opening, *(x for m in moves for x in (m[1] if isinstance(m[1], list) else []))] if isinstance(v, (int, float))] or [0.5], "number")
        rows = [(first, [opening] + [f"=[{last} -1]"] * (n - 1)), *moves, (last, [f"={letter(k)}{top}+SUM({letter(k)}{top + 1}:{letter(k)}{top + len(moves)})" for k in range(lead + 1, lead + n + 1)])]
        t = self.lines([(r[0], r[1], r[2] if len(r) > 2 and r[2] else fmt, *r[3:]) for r in rows], title=title, mark=[last])
        a, z = letter(lead + 1), letter(lead + n)
        self.book.rolled = self
        self.book.rolls.append((f"{name}: {self.book._t('closing is the first opening and every move')}", "=" + _ref(self.ws, f"{z}{t.last}"),
                                f"={_ref(self.ws, f'{a}{t.first}')}+SUM({_ref(self.ws, f'{a}{t.first + 1}:{z}{t.last - 1}')})"))
        return t

    @staticmethod
    def _own(v, first, last):
        return re.sub(r"\[(Opening|Closing)( -1)?\]", lambda m: f"[{first if m[1] == 'Opening' else last}{m[2] or ''}]", v) if isinstance(v, str) else v

    # ------------------------------------------------------------------------------------------------- the parts
    def _font(self, size=11, bold=False, color="222222"):
        return Font(name=self.book.font, size=size, bold=bold, color=color)

    def _side(self, right=False, **more):
        return Alignment(horizontal="right" if right or self.book.rtl else "left", vertical="top", readingOrder=2 if self.book.rtl else 0, **more)

    def _say(self, text, size=11, bold=False):
        c = self.ws.cell(self.row, 1)
        _words(c, text)
        c.font, c.alignment = self._font(size, bold), self._side()
        self.long.append(c)
        self.row += 1

    def note(self, *lines, head=""):
        """A few lines of text under or between tables: what was assumed, what is missing."""
        if head:
            self._say(head, bold=True)
        for x in lines:
            self._say(x)
        self.row += 1

    def inputs(self, items, title="", info=()):
        """Figures that may be changed, in blue: (name, value, format, source: b.source(...), b.assumption(why) or plain words). info: the names of
        those that are only there to be read. Returns {name: its cell for a formula}."""
        info = [info] if isinstance(info, str) else list(info)
        if set(info) - {it[0] for it in items}:
            raise KeyError(f"info names {sorted(set(info) - {it[0] for it in items})}, the inputs are {[it[0] for it in items]}")
        n = len(self.book.faults)
        self.table([self.book._t(h) for h in ("Input", "Value", "Source")], [[_label(it[0]), it[1], (it[3] if len(it) > 3 else "") or ""] for it in items], title=title)
        for i, it in enumerate(items):
            if it[0] in info:                                                  # said beside the figure, for whoever wonders what it moves
                c = self.ws.cell(self.tables[-1].first + i, 3)
                _words(c, f"{c.value or ''} ({self.book._t('for information')})".strip())
                self.wide[2] = max(self.wide[2], len(c.value) + 2.5)
        if all(len(it) > 2 and it[2] for it in items if isinstance(it[1], float)):
            del self.book.faults[n:]                                           # each has its own format, so no column of bare shares
        t, out = self.tables[-1], {}
        for i, it in enumerate(items):
            c = self.ws.cell(t.first + i, 2)
            c.font = self._font(color="222222" if str(it[1]).startswith("=") else "0000FF")          # worked out, not typed
            c.number_format = _whole(it[1], _excel(it[2]) if len(it) > 2 and it[2] else c.number_format)
            out[it[0]] = t.at("Value", i)
            if not str(it[1]).startswith("="):
                self.book.typed.append((c, str(it[0]), it[3] if len(it) > 3 else "", it[0] in info))
            self.book.cites = [(x, s, (str(it[0]), "=" + out[it[0]], c.number_format) if x.row == c.row and x.parent is self.ws else of) for x, s, of in self.book.cites]
        return out

    def checks(self, items, title=""):
        """(what is checked, one side, the other side): both are formulas or figures. Each line says ok or check, and so does the
        first one for all of them. The checks of the balances written with roll() so far come with them. Returns that cell, for the front sheet."""
        items, own = [*items, *self.book.rolls], len(items)
        self.book.rolls = []
        for it in items[:own]:
            if (why := _dead(self.book.wb, it[1], it[2] if len(it) > 2 else 0)):
                self.book.faults.append(f'{self.ws.title}: "{it[0]}" can\'t fail, {why}: compare it with a figure that comes from elsewhere')
        head, ok, bad = [self.book._t(h) for h in ("Check", "Found", "Should be", "Difference", "Result")], self.book._t("ok"), self.book._t("check")
        rows = [[self.book._t("All checks"), None, None, None, None]] + [[_label(it[0]), it[1], it[2] if len(it) > 2 else 0, f"=[{head[1]}]-[{head[2]}]", None] for it in items]
        t = self.table(head, rows, title=title, mark=rows[0][0], formats=dict.fromkeys(head[1:4], '#,##0.00;-#,##0.00;"-"'))
        for r, it in zip(range(t.first + 1, t.last + 1), items):
            room, fmt = _room(self.book.wb, it[1], it[2] if len(it) > 2 else 0)
            self.ws.cell(r, 5).value = f'=IF(ISNUMBER(D{r}),IF(ABS(D{r})<{room},"{ok}","{bad}"),"{bad}")'
            for c in (2, 3, 4) if fmt else ():
                self.ws.cell(r, c).number_format = fmt
        self.ws.cell(t.first, 5).value = f'=IF(COUNTIF(E{t.first + 1}:E{t.last},"{ok}")=ROWS(E{t.first + 1}:E{t.last}),"{ok}","{bad}")'
        for word, color in ((ok, "2E7D4F"), (bad, "B3261E")):
            self.ws.conditional_formatting.add(f"E{t.first}:E{t.last}", _rule(word, color))
        self.book.tests.append(t)
        return t.at("Result", 0)

    def grid(self, title, formula, down, across, format="", result=None, steps=2):
        """Outcomes over two inputs that follow them: down and across are (name, the cell of the input, the step: a figure or a cell). The middle is today's value, the others
        a step more or less; "[name]" in the formula is the value of that axis. result: the cell of the result, which the middle is checked against.
        Every cell is an ordinary formula that works the result out anew. Returns the cell in the middle."""
        (n1, c1, s1), (n2, c2, s2), size, t_ = down, across, 2 * steps + 1, self.book._t
        for n in (n1, n2):
            if f"[{n}]" not in formula:
                raise ValueError(f"{title}: the formula has no [{n}], so the grid would show one value along it")
        if odd := set(re.findall(r"\[([^\[\]]+)\]", formula)) - {n1, n2}:
            raise KeyError(f"{title}: [{odd.pop()}] is no axis of this grid; its axes are {[n1, n2]}")
        c1, c2 = c1.lstrip("="), c2.lstrip("=")
        s1, s2 = (f"={x.strip().lstrip('=')}" if isinstance(x, str) else x for x in (s1, s2))
        top = self.row + bool(title)
        k1, k2 = top + size + 1, top + size + 2                                # the steps stand under the grid, to be changed
        rows = [[None] * (size + 1) for _ in range(size)] + [[_label(f"{n1}, {t_('step')}"), s1], [_label(f"{n2}, {t_('step')}"), s2]]
        for i in range(size):
            for k in range(size):
                rows[i][k + 1] = re.sub(r"\[([^\[\]]+)\]", lambda m: f"$A{top + 1 + i}" if m[1] == n1 else f"{letter(k + 2)}${top}", formula)
        t = self.table([f"{n1} {t_('down')}, {n2} {t_('across')}", *(" " * (k + 1) for k in range(size))], rows, title=title)
        shape = _excel(format) if format else result and self.book._like("=" + result.lstrip("=")) or _format([], "number")
        for cells, cell, fmt, step in (([self.ws.cell(top + 1 + i, 1) for i in range(size)], c1, self.book._like("=" + c1) or "General", f"$B${k1}"),
                                       ([self.ws.cell(top, k + 2) for k in range(size)], c2, self.book._like("=" + c2) or "General", f"$B${k2}")):
            for i, c in enumerate(cells):
                near = cells[i + (1 if i < steps else -1)].coordinate
                c.value = f"={cell}" if i == steps else f"={near}{'-' if i < steps else '+'}{step}"
                c.number_format, c.font = fmt, self._font(bold=True, color=self.book.main)
                c.alignment = Alignment(horizontal="right", vertical="top" if c.column == 1 else "center")
        for r, cell in ((k1, c1), (k2, c2)):
            v, c = (s1, s2)[r == k2], self.ws.cell(r, 2)
            c.number_format = _whole(v, self.book._like("=" + cell) or "General")
        for i in range(size):
            for k in range(size):
                self.ws.cell(top + 1 + i, k + 2).number_format = shape
        self.ws.cell(top + 1 + steps, steps + 2).font = self._font(bold=True)
        self.wide[0] = min(self.wide[0], max(24, *(len(str(x)) + 2.5 for x in (rows[-2][0], rows[-1][0]))))       # the corner can take two lines
        middle = t._cell(steps, steps + 1)
        self.book.grids.append((self, title, formula, (n1, c1), (n2, c2)))
        if result:
            self.book.rolled = self
            self.book.rolls.append((f"{title}: {t_('the middle is the result of today')}", "=" + middle, "=" + result.lstrip("=")))
        return middle

    def table(self, header, rows, title="", total="", formats=None, mark=(), typed=True, bad=()):
        """header: the column names. rows: values and formulas. total: the name of a last row of sums, such as "Total": amounts are added, and dates,
        words, shares, multiples, years, running numbers and prices are not, which save() says. ("Total", "Litres", "Sales") adds these columns and no other. typed: its figures are typed in, so they are blue; False for page numbers and what a program worked out. bad: the word, or
        words, that a check of your own gives when it fails: it shows in red. A check of two figures, "fails" and "check" are known without it."""
        ws, header, rows = self.ws, [str(h) for h in header], [list(r) for r in rows]
        total, *asked = total if isinstance(total, (tuple, list)) and total else [total]
        if odd := [n for n in asked if str(n) not in header]:
            raise KeyError(f"total names {odd}, the columns are {header}")
        moved = self._apart(header, rows, title)
        if moved:                                                              # an empty column where the other sheets have the unit
            header, rows = [header[0], "", *header[1:]], [[*r[:1], None, *r[1:]] for r in rows]
        rows = [[WORDS.get(v, v) if isinstance(v, str) and not isinstance(v, Source) else v for v in r] + [None] * (len(header) - len(r)) for r in rows]
        rows = [[_label(r[0], header, self.book.wb), *r[1:]] for r in rows]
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
        shapes = [formats.get(name) or _format([r[c] for r in rows], kinds[c]) for c, name in enumerate(header)]
        for c, name in enumerate(header):
            if total and not asked and c and kinds[c] == "words" and (odd := [r[c] for r in rows if isinstance(r[c], str) and r[c]]) and sum(type(r[c]) in (int, float) for r in rows) >= len(odd):
                self.book.faults.append(f'{ws.title}: "{name}" has words among its figures ({_list([repr(str(w)) for w in odd], 3)}), so it gets no total: take them out of the column, or write the total yourself')
            x = ws.cell(top, c + 1)
            if isinstance(_label(name, header, self.book.wb), Source):
                _words(x, name)
            else:
                x.value = name
            x.font, x.fill = self._font(bold=True, color=self.book.main), PatternFill("solid", fgColor=self.book.tint)
            x.alignment = Alignment(horizontal=self._way(kinds[c]), vertical="center", wrap_text=True, indent=self._in(kinds, c))
            x.border = Border(bottom=strong)
        body = rows + ([[_label(total)] + [None] * (len(header) - 1)] if total else [])
        sums = {header.index(str(n)) for n in asked}
        for i, r in enumerate(body):
            at, last = first + i, bool(total) and i == len(body) - 1
            if last and rows and not asked:
                sums = {c for c in range(1, len(header)) if kinds[c] == "number" and not is_date_format(shapes[c]) and all(_gives(self.book.wb, ws.title, ws.cell(k, c + 1).value)[0] in ("number", "") for k in range(first, at))}
                sums = self._adds(header, rows, sums, shapes, formats, first, str(total))
            for c, v in enumerate(r):
                fmt = shapes[c]
                if last and c in sums and rows:
                    v = f"=SUM({letter(c + 1)}{first}:{letter(c + 1)}{at - 1})"
                if _live(v):
                    v = re.sub(r"\[([^\[\]]+)\]", lambda m: f"{letter(header.index(m[1]) + 1)}{at}" if m[1] in header else m[0], v)
                x = ws.cell(at, c + 1)
                if isinstance(v, Source):
                    _words(x, v)
                else:
                    x.value = v
                if _live(v) and "[" in v:
                    self.book.open.append((self, x, header[c]))
                if getattr(v, "on", None):
                    self.book.cites.append((x, v, None))
                blue = typed and c and type(v) in (int, float)
                x.font = self._font(bold=last or str(r[0]) in mark, color="0000FF" if blue else self.book.main if str(r[0]) in mark else "222222")
                x.alignment = Alignment(horizontal=self._way(kinds[c]), vertical="top", wrap_text=kinds[c] == "words", indent=self._in(kinds, c),
                                        readingOrder=2 if self.book.rtl else 0)
                x.border = Border(top=strong if last else None, bottom=None if last else line)
                if fmt and not isinstance(v, str) or _live(v):
                    x.number_format = "d mmm yyyy" if _live(v) and header[c] not in formats and _gives(self.book.wb, ws.title, v)[0] == "date" else fmt or "General"
        for c, name in enumerate(header):
            fmt = shapes[c]
            cells = [_shown(r[c], fmt) for r in rows]
            need = max([len(x) + 2.5 for x in cells] + [_over(name), 11 if kinds[c] == "number" and total else 0])
            self.wide[c] = max(self.wide.get(c, 0), min(200, need) + self._in(kinds, c))
            shares = [r[c] for r in rows if isinstance(r[c], float)]
            if name not in formats and shares and max(map(abs, shares)) < 1 and len(shares) == sum(r[c] not in (None, "", 0) for r in rows):
                self.book.faults.append(f'{ws.title}: "{name}" holds figures under 1 such as {shares[0]:g}: when they are shares, give formats={{"{name}": "0.0%"}}')
        t = Table(self, header, first, first + len(rows) - 1, total)
        t.moved, t.blank = moved, [c for c in range(1, len(header)) if rows and all(r[c] is None for r in rows)]
        t.bad = [bad] if isinstance(bad, str) else [str(w) for w in bad]
        said = " ".join(str(v) for r in rows for v in r)
        if gone := [w for w in t.bad if w not in said]:
            raise ValueError(f"bad names {gone}, and no cell of this table gives that word")
        self.tables.append(t)
        self.row = first + len(body) + 1
        return t

    def _adds(self, header, rows, cols, shapes, given, first, total):
        """The columns among `cols` whose figures can be added up, as far as the table itself tells. What it leaves out or can't tell is said by save()."""
        when, out, ask = self.book.when, {c: "shares" if "%" in shapes[c] else "multiples" for c in sorted(cols) if "%" in shapes[c] or '"x"' in shapes[c]}, []
        period = lambda c: header[c] in when or bool(re.fullmatch(r"\D{0,4}(?:19|20)\d\d\D{0,3}", header[c]))
        text = lambda i, c: re.sub(r"\[([^\[\]]+)\]", lambda m: f"{letter(header.index(m[1]) + 1)}{first + i}" if m[1] in header else m[0], v).replace("$", "").lstrip("=+ ") if _live(v := rows[i][c]) else ""
        counts, left = {}, lambda: [c for c in sorted(cols) if c not in out]

        def run(c):
            """The whole figures of a column, also when each is the one above and 1 more, or ()."""
            got = []
            for i, r in enumerate(rows):
                v = got[-1] + 1 if got and text(i, c) == f"{letter(c + 1)}{first + i - 1}+1" else r[c]
                if type(v) not in (int, float) or v != int(v):
                    return ()
                got.append(v)
            return got
        for c in left():
            v, fmt = run(c), given.get(header[c], "")
            if all(re.match(r"(?i)ROWS?\(", text(i, c)) for i in range(len(rows))):
                counts[c] = "a running number"
            elif all(re.match(r"(?i)(?:YEAR|MONTH|DAY|WEEKDAY|WEEKNUM)\(", t) and len(_parts(t, "+-*/")) == 1 for i in range(len(rows)) for t in [text(i, c)]):
                counts[c] = "parts of a date"
            elif not v or period(c) or "," in fmt:                              # with a thousands separator it is an amount
                continue
            elif all(1900 <= x <= 2100 for x in v) and any(x % 50 for x in v):
                counts[c] = "years"
            elif len(v) > 1 and all(b == a + 1 for a, b in zip(v, v[1:])) and (len(v) > 2 or v[0] in (0, 1)) or len(v) > 2 and all(1 <= a <= 12 and b == a % 12 + 1 for a, b in zip(v, v[1:])):
                counts[c] = "a running number"
        if set(counts) >= set(left()):                                         # nothing else to add: the total can only be meant for them
            ask += [(c, f"whose figures look like {why}") for c, why in counts.items()]
        else:
            out.update(counts)
        names = lambda a, b: all(any(x == y or len(x) > 3 and len(os.path.commonprefix([x, y])) > 3 for x in _said_in(header[a])) for y in _said_in(header[b]))
        sets = {}                                                              # which columns a column multiplies
        for c in range(1, len(header)):
            over, whole, flat = set(), set(), False
            for i in range(len(rows)):
                terms = _parts(text(i, c), "+-")
                for t in terms[::2]:
                    bits, by, under = _parts(t, "*/"), set(), set()
                    for k in range(0, len(bits), 2):
                        m = re.fullmatch(r"\(*([A-Z]{1,3})(\d+)\)*", bits[k])
                        if m and int(m[2]) == first + i and (n := column_index_from_string(m[1]) - 1) in left() and n != c:
                            (under if k and bits[k - 1] == "/" else by).add(n)
                    if len(by) > 1:
                        sets.setdefault((c, frozenset(by)))
                    if under and by:
                        over, whole, flat = over | under, whole | by, flat or any(re.fullmatch(r"[\d.]+", x) for x in terms[::2])
            if over and c in left():
                if flat or any(names(c, d) and not names(d, c) for d in over) or all(map(period, over | whole)):
                    out[c] = f'"{header[min(whole)]}" divided by "{header[min(over)]}"'
                else:
                    ask.append((c, f'which is "{header[min(whole)]}" divided by "{header[min(over)]}"'))
        typed = [c for c in left() if all(type(r[c]) in (int, float) for r in rows)] if len(rows) > 1 else []
        for a, b in itertools.combinations(typed[:14], 2):                     # typed too: a column that is two others multiplied, in every row
            for c in typed[:14]:
                if c not in (a, b) and all(abs(r[a] * r[b] - r[c]) <= 0.006 and (len(rows) > 2 or abs(r[c]) > 20) for r in rows) and any(r[a] not in (0, 1) and r[b] not in (0, 1) for r in rows):
                    sets.setdefault((c, frozenset((a, b))))
        for c, by in sets:
            rates = {a for a in by if any(names(a, b) and not names(b, a) for b in by - {a})} or {a for a in by if not period(a)}       # under a year stands an amount
            for a in rates if len(by - rates) == 1 else by:                    # which of them is the price can't be told from the figures
                out.setdefault(a, f'"{header[c]}" multiplies it')
        if set(out) >= cols and (keep := {c for c in cols if "%" not in shapes[c] and '"x"' not in shapes[c]}):
            return keep
        keep, tell = cols - set(out), f'{self.ws.title}: the row "{total}" '
        way = f"total=({', '.join(repr(x).replace(chr(39), chr(34)) for x in (total, *(header[c] for c in sorted(keep or out))))})"
        if out:
            self.book.added.append(tell + "leaves out " + _list([f'"{header[c]}" ({why})' for c, why in sorted(out.items())]) + f": they can't be added up. To choose the columns yourself, name them: {way}")
            self.book.empty += [(self.ws, first + len(rows), c + 1, header[c]) for c in out]
        for c, why in ask:
            if c in keep:
                self.book.added.append(tell + f'adds up "{header[c]}", {why}. If that is no amount, name the columns to add: {way}')
        return keep

    def _apart(self, header, rows, title):
        """Whether the periods of this table have to stand one column later, as on the sheets with units. Not when its formulas name its own cells."""
        when, top = self.book.when, self.row + bool(title)
        if not self.book.units or len(when) < 2 or header[1:3] != when[:2]:
            return False
        return not any(a[0].casefold() == self.ws.title.casefold() and a[3] >= top and a[4] >= 2 for r in rows for v in r if _live(v)
                       for a in _areas(re.sub(r"\[[^\[\]]+\]", "0", v), self.ws.title))

    def _way(self, kind):
        return "right" if kind == "number" or self.book.rtl else "center" if kind == "mark" else "left"

    def _in(self, kinds, c):
        """Air between a figure and the words after it."""
        return 1 if c and kinds[c] != "number" and kinds[c - 1] == "number" else 0

    # -------------------------------------------------------------------------------------------------- the page
    def sources(self):
        """The sources of all figures stand here, under what is on this sheet, and not on a sheet of their own. The checks of the balances too, when
        there is no checks()."""
        self.book.home = self

    def _needs(self, t, c):
        """How wide a column of this table has to be for what came into it, also after it was written, and for what its formulas give as far as that
        is known: words, and the size of an amount."""
        most = 0
        for (x,) in self.ws.iter_rows(min_row=t.first, max_row=t.last + bool(t.total), min_col=c + 1, max_col=c + 1):
            if isinstance(x.value, str) and x.data_type != "f" and c == len(t.header) - 1 and not x.alignment.wrap_text and x.alignment.horizontal == ("right" if self.book.rtl else "left"):
                continue                                                       # words that may run over the empty cells beside the table
            if x.data_type != "f":
                need = len(_shown(_said(x.value), x.number_format)) + 2.5
            elif not isinstance(x.value, str) or "%" in x.number_format:
                continue
            else:
                kind, words = _gives(self.book.wb, self.ws.title, x.value)
                size = _size(self.book.wb, self.ws.title, x, self.book.sizes) if kind == "number" and "#,##0" in x.number_format else 0
                need = len(words) + 2.5 if words else len(_shown(size, x.number_format)) + 3 if size >= 1e7 else 0
            most = max(most, min(200, need))
        return most

    def _measure(self):
        for t in self.tables:
            for c in t.blank:                                                  # left empty by the script and filled when the working was there
                cells = [self.ws.cell(r, c + 1) for r in range(t.first - 1, t.last + 1 + bool(t.total))]
                if any(x.value is not None for x in cells[1:]) and all(x.value is None or type(x.value) in (int, float) or _live(x.value) and _gives(self.book.wb, self.ws.title, x.value)[0] == "number" for x in cells[1:]):
                    self.wide[c] = max(self.wide[c], 12)
                    for x in cells:
                        x.alignment = Alignment(horizontal="right", vertical=x.alignment.vertical, wrap_text=x is cells[0], readingOrder=x.alignment.readingOrder)
                    for x in (self.ws.cell(r, c + 2) for r in range(t.first - 1, t.last + 1)) if c + 1 < len(t.header) and c + 1 not in t.blank else ():
                        if x.alignment.horizontal == "left" and not x.alignment.indent:
                            x.alignment = Alignment(horizontal="left", vertical=x.alignment.vertical, wrap_text=x.alignment.wrap_text, indent=1)
            for c in range(len(t.header)):
                self.wide[c] = max(self.wide.get(c, 0), self._needs(t, c))
        self._join()

    def _join(self):
        """A last column of words runs over the columns that only the other tables of the sheet have, so that it widens none of theirs."""
        for t in self.tables:
            c, end = len(t.header) - 1, max(len(u.header) for u in self.tables) - 1
            cells = [x for (x,) in self.ws.iter_rows(min_row=t.first, max_row=t.last, min_col=c + 1, max_col=c + 1) if x.value is not None]
            if not c or end <= c or not cells or not all(x.data_type == "s" and x.alignment.wrap_text for x in cells):
                continue
            mine, others = self._needs(t, c), [u for u in self.tables if len(u.header) > c + 1]
            theirs = max(max(self._needs(u, c), _over(u.header[c]), 9.5 if any(x.data_type in "nf" and x.value is not None for (x,) in self.ws.iter_rows(
                min_row=u.first, max_row=u.last, min_col=c + 1, max_col=c + 1)) else 0) for u in others) + 1
            theirs = max([theirs, *(self._needs(u, c) for u in self.tables if len(u.header) == c + 1 and u is not t and not u.span)])
            if theirs >= self.wide[c]:
                continue
            wide = {**self.wide, c: theirs}
            to = next((k for k in range(c + 1, end + 1) if sum(wide.get(j, 9) for j in range(c, k + 1)) >= min(mine, 90)), end)
            if sum(wide.get(j, 9) for j in range(c, to + 1)) < min(mine, 30):
                continue
            t.span, self.slim[c] = to, max(theirs, self.slim.get(c, 0))
        for c, w in self.slim.items():
            self.wide[c] = w

    def _finish(self):
        self._measure()
        ws, wide = self.ws, dict(self.wide)
        give = {c: math.sqrt(w) for c, w in wide.items() if w > LONG and c not in self.firm}           # columns of sentences share what the others leave
        room = PAGE - sum(w for c, w in wide.items() if c not in give)
        room += sum(max(0, wide[c] - WIDEST) for c in self.firm)
        wide.update({c: min(wide[c], WIDEST) for c in self.firm})              # an address or the name of a file can't be broken
        for c in sorted(give, key=give.get):
            wide[c] = min(wide[c], WIDEST, max(LONG, room * give[c] / sum(v for k, v in give.items() if v >= give[c])))
            room -= wide[c]
        over = any(t.over for t in self.tables)
        if sum(wide.values()) > 1.35 * PAGE and not over:
            heads = {c: next((t.header[c] for t in self.tables if len(t.header) > c and t.header[c].strip()), letter(c + 1)) for c in wide}
            most = [f"{heads[c]} ({wide[c]:.0f})" for c in sorted(wide, key=wide.get, reverse=True)[:3]]
            self.book.faults.append(f"{ws.title} is {sum(wide.values()):.0f} characters wide and a page shows {1.35 * PAGE:.0f} that can be read; its widest columns are {_list(most)}: "
                                    "leave out what the reader does not need, put a column of words last, or split the table")
        loose = self._clicks(wide)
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
            has = wide
            if t.span:
                c = len(t.header) - 1
                has = {**wide, c: sum(wide.get(k, 9) for k in range(c, t.span + 1))}
                for r in range(t.first - 1, t.last + 1 + bool(t.total)):
                    if r not in loose and not isinstance(ws.cell(r, t.span + 1), MergedCell):
                        ws.merge_cells(start_row=r, end_row=r, start_column=c + 1, end_column=t.span + 1)
            for r in range(t.first - 1, t.last + 1 + bool(t.total)):
                n = max(_rows(_gives(self.book.wb, ws.title, ws.cell(r, c + 1).value)[1], has.get(c, 10) - 1 - (ws.cell(r, c + 1).alignment.indent or 0)) if ws.cell(r, c + 1).data_type == "f" else _rows(_shown(_said(ws.cell(r, c + 1).value), ws.cell(r, c + 1).number_format), has.get(c, 10) - 1 - (ws.cell(r, c + 1).alignment.indent or 0))
                        if ws.cell(r, c + 1).alignment.wrap_text and not ws.cell(r, c + 1).hyperlink else 1 for c in range(len(t.header)))
                ws.row_dimensions[r].height = 15 * n + 3
        ws.sheet_view.showGridLines = False
        ws.sheet_view.rightToLeft = self.book.rtl
        if len(self.tables) == 1:
            t = self.tables[0]
            ws.freeze_panes = ws.cell(t.first, 2 if len(t.header) > 6 else 1)
            ws.print_title_rows = f"{t.first - 1}:{t.first - 1}"
            if t.last - t.first >= 12:
                ws.auto_filter.ref = f"A{t.first - 1}:{letter(len(t.header))}{t.last}"
        elif self.tables and self.tables[0].over:
            ws.freeze_panes = ws.cell(self.tables[0].first, 2 + self.book.units)
        self._paper(sum(wide.values()))
        if over and sum(wide.values()) > 1.35 * PAGE:                          # many periods run over several pages, each with the names of the lines
            ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = math.ceil(sum(wide.values()) / PAGE), 0
            ws.print_title_cols = f"A:{letter(1 + self.book.units)}"
            self.pages = ws.page_setup.fitToWidth

    def _clicks(self, wide):
        """LibreOffice, which draws the pages that the person sees in a chat, writes words with a link on one line and cuts what is over. So such words get
        the width that they need, or run over the empty cells beside the table; where the page has no room for that, the link stands beside them. Gives the rows whose words run over."""
        ws, loose, linked = self.ws, set(), [(t, x) for t in self.tables for row in self.ws.iter_rows(min_row=t.first, max_row=t.last, max_col=len(t.header)) for x in row
                               if x.data_type == "s" and x.value and (x.hyperlink or (x.parent.title, x.coordinate) in self.book.aside)]
        for c in {x.column - 1 for _, x in linked}:
            if all(len(t.header) <= c + 1 and not t.span for t in self.tables):
                needs = [n for t, x in linked if x.column == c + 1 and (n := _drawn(x) + 1.5 + (x.alignment.indent or 0)) > wide[c]]
                wide[c] = max([wide[c], *(n for n in needs if sum(wide.values()) - wide[c] + n <= PAGE)])
        for t, x in linked:
            c, need = x.column - 1, _drawn(x) + 1 + (x.alignment.indent or 0)
            last = c == len(t.header) - 1
            if need <= (sum(wide.get(k, 9) for k in range(c, t.span + 1)) if last and t.span else wide[c]):
                continue
            all_ = sum(wide.values())
            if last and x.hyperlink and not any(y.value not in (None, "") for y in ws[x.row] if y.column > x.column) and (
                    sum(w for k, w in wide.items() if k < c) + need <= max(all_, PAGE if all_ > 95 else 95)):
                a = copy(x.alignment)
                a.wrap_text = False
                x.alignment = a
                loose.add(x.row)
                continue
            spot = _aside(x, max(t.span, len(t.header) - 1) + 2, self.book.aside, self.book._t("open"), self.book.main)
            wide.setdefault(spot.column - 1, 8)
        return loose

    def _paper(self, wide):
        """How the sheet lies on paper: the fewest pages at a size that can still be read, a title with its table, and a table that fits on a page not
        cut. Gives the number of pages."""
        ws, end = self.ws, max([self.row - 1, *(t.last + bool(t.total) for t in self.tables)])
        self.pages = _print(ws, wide, end + 1)
        self.full = sum(ws.row_dimensions[r].height or 15 for r in range(1, end + 1)) * max(1, wide / (PAGE if wide > 95 else 95)) / (490 if wide > 95 else 740)
        ws.row_breaks = RowBreak()
        if ws.page_setup.fitToHeight or len(self.tables) < 2 or wide > 1.35 * PAGE:
            return
        ways = []
        for flat in {wide > 95, False}:                                        # a little over the width of an upright page it can stand too
            full = min(1, 0.9 * (PAGE if flat else 95) / wide)                  # 0.9: LibreOffice draws columns wider than Excel
            for size in (s for k in (1, 0.95, 0.9, 0.85, 0.8) if (s := full * k) >= 0.72 or flat == (wide > 95)):
                breaks, pages = self._breaks((490 if flat else 740) / size, end)
                ways.append((pages, flat != (wide > 95), -size, breaks))
        self.pages, turned, size, breaks = min(ways, key=lambda w: w[:3])
        for r in breaks:
            ws.row_breaks.append(Break(id=r))
        ws.page_setup.orientation = "landscape" if (wide > 95) != turned else "portrait"
        ws.sheet_properties.pageSetUpPr.fitToPage = False                      # Excel follows a break only where the size is given
        ws.page_setup.scale = int(-100 * size)

    def _breaks(self, room, end):
        """([the last row of each page that is ended by hand], the number of pages) with this much room on a page."""
        ws = self.ws
        high = lambda a, z: sum(ws.row_dimensions[r].height or 15 for r in range(a, z + 1))
        full = lambda r, after: r > after and any(c.value is not None for c in ws[r])

        def start(t, after):
            """The first row that belongs to this table: its heading, its title and, over an empty row, the message of its part."""
            r = t.first - 1
            while full(r - 1, after):
                r -= 1
            top = r - 2
            while full(top, after) and full(top - 1, after):
                top -= 1
            return top if full(top, after) and ws.cell(top, 1).font.size == 14 else r
        tables, at, y, pages, out = sorted(self.tables, key=lambda t: t.first), 1, 0, 1, []
        for k, t in enumerate(tables):
            first, last = start(t, tables[k - 1].last + bool(tables[k - 1].total)) if k else 1, t.last + bool(t.total)
            y += high(at, first - 1)
            if first > 1 and y and (y + high(first, last) > room >= high(first, last) or y + high(first, min(last, t.first + 2)) > room):
                out.append(first - 1)
                y, pages = 0, pages + 1
            for r in range(first, last + 1):
                if y + high(r, r) > room:
                    y, pages = 0, pages + 1
                y += high(r, r)
            at = last + 1
        return out, pages + (y + high(at, end) > room)


def _print(ws, wide, rows):
    """A4, one page wide, the name of the sheet and the page number at the foot. Gives the number of pages."""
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
    return 1 if ws.page_setup.fitToHeight else math.ceil(high / (490 if flat else 740))


# ------------------------------------------------------------------------------------------ sheets written by hand
def finish(made):
    """Your own new workbook written with plain openpyxl, or one new sheet that you added to a file the person gave, made ready to
    send just before wb.save(): widths, headers over figures, printing. Never for a sheet of theirs: it keeps its own look."""
    wb = made if hasattr(made, "worksheets") else made.parent
    if wb is made and wb.loaded_theme is not None:                             # load_workbook: which sheets are new isn't known here
        print("finish(): this workbook was opened from a file, so no sheet was touched. Call finish(ws) for each sheet that you added to it.")
        return
    if wb.loaded_theme is None:
        _unsigned(wb)
    for ws in getattr(made, "worksheets", None) or [made]:
        _by_hand(ws)
        _prefixed(ws)


def _unsigned(wb):
    """The library's name is not the author in File > Info. A name the person's own file has stays."""
    if wb.properties.creator == "openpyxl":
        wb.properties.creator = ""


def _by_hand(ws, rtl=False, book=None):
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
    says = re.compile(r'^=\s*(?:_xlfn\.)?IF(?:S|ERROR)?\(.*"[^"]*[^\W\d_][^"]*"\s*\)+$')                  # =IF(A1>0,"ok","check") gives a word, a SUMIF for "Milk" doesn't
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
    wide, deep = {}, ws.max_row                                                # asked for once: openpyxl looks through every cell for it
    for row in rows:
        full = [c for c in row if c.value not in (None, "")]
        for c in full:
            size = len(_shown(c.value, c.number_format)) * (1.1 if c.font.b else 1.0) + 2.5
            below = [x for r in range(c.row + 1, min(c.row + 9, deep + 1)) if (x := ws.cell(r, c.column)).value not in (None, "")][:3]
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
    held = book.aside if book else {}
    for row in rows:                                                           # LibreOffice draws words with a link on one line, see _clicks()
        for c in row:
            if c.data_type != "s" or not c.value or not (c.hyperlink or (ws.title, c.coordinate) in held):
                continue
            area = next((m for m in ws.merged_cells.ranges if c.coordinate in m), None)
            end = area.max_col if area else c.column
            if (c.alignment.wrap_text or area or end < last and ws.cell(c.row, end + 1).value not in (None, "")) and \
                    _drawn(c) + 1 + (c.alignment.indent or 0) > sum(ws.column_dimensions[letter(k)].width for k in range(c.column, end + 1)):
                spot = _aside(c, end + 1, held, AR["open"] if ws.sheet_view.rightToLeft else "open", book.main if book else "1F6F68")
                total += ws.column_dimensions[letter(spot.column)].width if spot.column > last else 0
    for row in rows:                                                           # beside words on two lines a figure stands at the first
        if any(c.alignment.wrap_text and c.alignment.vertical == "top" for c in row):
            for c in row:
                if c.value not in (None, "") and c.alignment.vertical != "top":
                    a = copy(c.alignment)
                    a.vertical = "top"
                    c.alignment = a
    pages = _print(ws, room if notes else total, ws.max_row + 1)
    if not ws.page_setup.fitToHeight and not ws.print_title_rows:              # the header stands on every printed page
        head = _head(rows, words, figure)
        ws.print_title_rows = f"{head}:{head}"
    return pages


def _head(rows, words, figure):
    """The row to print on top of every page after it. A sheet has one such row, so with several tables under each other it is the heading from which on
    all tables have the same: never the heading of one table over the figures of another."""
    full = {row[0].row: [c for c in row if c.value not in (None, "")] for row in rows}
    year = lambda c: isinstance(c.value, dt.date) or type(c.value) is int and 1900 <= c.value <= 2100 and "," not in (c.number_format or "")
    heads = []
    for r, cells in full.items():
        over, bold = full.get(r - 1, ()), all(c.font.b for c in cells)
        years = [c.value for c in cells[1:] if type(c.value) is int]
        if len(cells) < 2 or not all(words(c) or year(c) for c in cells) or not bold and any(b != a + 1 for a, b in zip(years, years[1:])) or not bold and len(years) == 1:
            continue
        if len(over) > 1 and not (bold and not all(c.font.b for c in over)):   # in the middle of a table
            continue
        below = {c.column for k in (r + 1, r + 2, r + 3) for c in full.get(k, ()) if figure(c)}
        if below <= {c.column for c in cells} and (bold or below - {cells[0].column}):       # "Costs, EGP million" over four columns is the title of a part
            heads.append((r, [(c.column, str(c.value).strip().casefold()) for c in cells]))
    if len(heads) < 2:
        most = max(map(len, full.values()))
        return next(r for r, cells in full.items() if len(cells) >= most - 1)
    k = len(heads) - 1
    while k and heads[k - 1][1] == heads[k][1]:
        k -= 1
    return heads[k][0]


# ------------------------------------------------------------------------------------------------ functions newer than the file format
# The file holds a function that came after Excel 2007 with a prefix that Excel's own window hides, and one without it is an unknown name. NETWORKDAYS.INTL,
# WORKDAY.INTL, ISO.CEILING and ECMA.CEILING have none.
NEWER = frozenset("""ACOT ACOTH AGGREGATE ARABIC ARRAYTOTEXT BASE BETA.DIST BETA.INV BINOM.DIST BINOM.DIST.RANGE BINOM.INV BITAND BITLSHIFT BITOR BITRSHIFT BITXOR BYCOL BYROW
    CEILING.MATH CEILING.PRECISE CHISQ.DIST CHISQ.DIST.RT CHISQ.INV CHISQ.INV.RT CHISQ.TEST CHOOSECOLS CHOOSEROWS COMBINA CONCAT CONFIDENCE.NORM CONFIDENCE.T COT COTH
    COVARIANCE.P COVARIANCE.S CSC CSCH DAYS DECIMAL DROP ENCODEURL ERF.PRECISE ERFC.PRECISE EXPAND EXPON.DIST F.DIST F.DIST.RT F.INV F.INV.RT F.TEST FIELDVALUE FILTER FILTERXML
    FLOOR.MATH FLOOR.PRECISE FORECAST.ETS FORECAST.ETS.CONFINT FORECAST.ETS.SEASONALITY FORECAST.ETS.STAT FORECAST.LINEAR FORMULATEXT GAMMA GAMMA.DIST GAMMA.INV GAMMALN.PRECISE
    GAUSS GROUPBY HSTACK HYPGEOM.DIST IFNA IFS IMAGE IMCOSH IMCOT IMCSC IMCSCH IMSEC IMSECH IMSINH IMTAN ISFORMULA ISOMITTED ISOWEEKNUM LAMBDA LET LOGNORM.DIST LOGNORM.INV
    MAKEARRAY MAP MAXIFS MINIFS MODE.MULT MODE.SNGL MUNIT NEGBINOM.DIST NORM.DIST NORM.INV NORM.S.DIST NORM.S.INV NUMBERVALUE PDURATION PERCENTILE.EXC PERCENTILE.INC PERCENTOF
    PERCENTRANK.EXC PERCENTRANK.INC PERMUTATIONA PHI PIVOTBY POISSON.DIST QUARTILE.EXC QUARTILE.INC RANDARRAY RANK.AVG RANK.EQ REDUCE REGEXEXTRACT REGEXREPLACE REGEXTEST RRI SCAN
    SEC SECH SEQUENCE SHEET SHEETS SKEW.P SORT SORTBY STDEV.P STDEV.S SWITCH T.DIST T.DIST.2T T.DIST.RT T.INV T.INV.2T T.TEST TAKE TEXTAFTER TEXTBEFORE TEXTJOIN TEXTSPLIT TOCOL
    TOROW TRIMRANGE UNICHAR UNICODE UNIQUE VALUETOTEXT VAR.P VAR.S VSTACK WEBSERVICE WEIBULL.DIST WRAPCOLS WRAPROWS XLOOKUP XMATCH XOR Z.TEST""".split())
_CALLS = re.compile(r"""("(?:[^"]|"")*"|'(?:[^']|'')*'|\[[^\[\]]*\])|(?<![\w.!])([^\W\d_][\w.]*)(?=\()""")


def _stored(text, own=()):
    """A formula as the file has to hold it: =XLOOKUP( as =_xlfn.XLOOKUP(. Words in quotes stay, a prefix that is there, and a name of the person's own."""
    text = _CALLS.sub(lambda m: m[0] if m[1] or m[2].upper() not in NEWER or m[2].casefold() in own else
                      ("_xlfn._xlws." if m[2].upper() in ("FILTER", "SORT") else "_xlfn.") + m[2].upper(), text)
    for m in reversed([*re.finditer(r"_xlfn\.(LET|LAMBDA)\(", re.sub(r'"[^"]*"', lambda q: "_" * len(q[0]), text), re.I)]):      # the names that a formula gives itself
        deep, end = 1, m.end()
        blank = re.sub(r"\"[^\"]*\"|'[^']*'", lambda q: "_" * len(q[0]), text)
        while deep and end < len(text):
            deep, end = deep + (blank[end] == "(") - (blank[end] == ")"), end + 1
        inner = text[m.end():end - 1]
        args = _parts(inner, ",")[::2]
        for n in args[:-1:2] if m[1].upper() == "LET" else args[:-1]:
            if re.fullmatch(r"(?!_xlpm\.)[^\W\d][\w.]*", n):
                inner = re.sub(rf"""("(?:[^"]|"")*"|'(?:[^']|'')*'|\[[^\[\]]*\])|(?<![\w.!$])({re.escape(n)})(?![\w.!])""", lambda q: q[1] or "_xlpm." + q[2], inner, flags=re.I)
        text = text[:m.end()] + inner + text[end - 1:]
    return text


def _prefixed(ws):
    """Every formula of a sheet as the file has to hold it: in cells, over several cells, in the conditions of a format and in lists of choices."""
    own = {n.casefold() for where in (ws.parent, ws) for n in where.defined_names}
    for c in ws._cells.values():
        if c.data_type != "f":
            continue
        if isinstance(c.value, str):
            if (new := _stored(c.value, own)) != c.value:
                c.value = new
        elif getattr(c.value, "text", None):
            c.value.text = _stored(c.value.text, own)
    for area in ws.conditional_formatting:
        for rule in area.rules:
            rule.formula = [_stored(f, own) for f in rule.formula]
    for d in ws.data_validations.dataValidation:
        d.formula1, d.formula2 = (_stored(f, own) if isinstance(f, str) else f for f in (d.formula1, d.formula2))


# ------------------------------------------------------------------------------------------------------- small parts
MADE = "meshpool sheet.py"      # in the properties of a workbook that save() wrote


def _gone(file, made):
    """What stood in their workbook and is not in the copy that openpyxl wrote: it drops these without a word."""
    kinds = {"shapes or text boxes": (r"xl/drawings/drawing", rb"<(?:\w+:)?(?:sp|cxnSp|grpSp)[ >]"), "charts": (r"xl/charts/chart\d", b""), "pictures": (r"xl/media/", b""),
             "pivot tables": (r"xl/pivotTables/pivot", b""), "form controls": (r"xl/ctrlProps/", b""), "slicers": (r"xl/(?:slicers|timelines)/", b""),
             "threaded comments": (r"xl/threadedComments/", b""), "sparklines": (r"xl/worksheets/sheet", rb"<x14:sparkline[ >]"),
             "conditional formats of newer Excel": (r"xl/worksheets/sheet", rb"<x14:cfRule[ >]"), "lists of newer Excel": (r"xl/worksheets/sheet", rb"<x14:dataValidation[ >]")}
    out = []
    with zipfile.ZipFile(file) as a, zipfile.ZipFile(made) as z:
        for what, (names, inside) in kinds.items():
            has = [sum(len(re.findall(inside, x.read(n))) if inside else 1 for n in x.namelist() if re.match(names, n, re.I)) for x in (a, z)]
            if has[1] < has[0]:
                out.append(what)
    return out


def _free(path, theirs=None):
    """The path, or "name (2).xlsx" when a workbook stands there that save() did not write or that was changed since: Excel puts the name of a person in when it
    saves, and edit_office_file says so beside the mark of save()."""
    p, n, changed = path, 2, False
    while p.exists():
        try:
            with zipfile.ZipFile(p) as z:
                about = z.read("docProps/core.xml").decode("utf-8", "replace")
        except (OSError, KeyError, zipfile.BadZipFile):
            about = ""
        if (not theirs or p.resolve() != theirs.resolve()) and MADE in about and not re.search(r"lastModifiedBy>\s*[^<\s]", about):
            if f"{MADE}, changed since" not in about:
                break
            changed = changed or p == path
        p, n = path.with_name(f"{path.stem} ({n}){path.suffix}"), n + 1
    if changed:
        print(f"{path.name} was changed after this script wrote it (edit_office_file), so it stays as it is. This workbook is {p.name}, without that change: put the change into the script too.")
    elif p != path:
        print(f"{path.name} is there already and not from this script, so it stays as it is. This workbook is {p.name}.")
    return p


class _Theirs:
    """A file of the person, read to compare typed figures with the cells that their sources name. Rows count as in the file, empty ones too."""

    def __init__(self, file):
        self.file, self.csv = file, file.suffix.lower() == ".csv"
        if self.csv:
            raw = file.read_bytes()
            text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else next(t for c in ("utf-8-sig", "latin-1") if (t := _decoded(raw, c)) is not None)
            head = text.lstrip().split("\n", 1)[0]
            read, last, self.lines, self.own = csv.reader(io.StringIO(text, newline=""), delimiter=max(",;\t|", key=head.count)), 0, {}, {}
            for r, row in enumerate(read, 1):                                  # by row as Excel counts, and by line as an editor does
                self.lines[r] = row
                self.own.update(dict.fromkeys(range(last + 1, read.line_num + 1), row))
                last = read.line_num
            self.names = [""]
        else:
            self.wb = load_workbook(file, read_only=True, data_only=True)
            self.names = [ws.title for ws in self.wb.worksheets]

    def rows(self, sheet, wb=None, last=None):
        if self.csv:
            yield from self.lines.items()
            return
        ws = (wb or self.wb)[sheet]
        ws.reset_dimensions()
        yield from enumerate(ws.iter_rows(min_row=1, max_row=last, values_only=True), 1)

    def place(self, cell, page):
        """([sheets], row, column, last row, last column); no columns for a line; a word for a sheet that isn't there; None for a place in words."""
        sheet, _, at = str(cell).strip().rpartition("!")
        sheet = re.sub(r"^\[.*\]", "", sheet.strip().strip("'").replace("''", "'")) or (str(page) if isinstance(page, str) and not str(page).strip().isdigit() else "")
        named = [n for n in self.names if n.casefold().strip() == sheet.casefold().strip()]
        if sheet and not named and "!" in str(cell) and not self.csv:
            return sheet if re.fullmatch(r"\$?[A-Z]{1,3}\$?\d+(:.*)?", at.strip(), re.I) else None
        if m := re.fullmatch(r"\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?", at.strip(), re.I):
            r, c = sorted((int(m[2]), int(m[4] or m[2]))), sorted(column_index_from_string(x.upper()) for x in (m[1], m[3] or m[1]))
            return named or self.names, r[0], c[0], r[1], c[1]
        if m := re.fullmatch(r"(?:(?:rows?|lines?|صف|الصف|سطر|السطر)\s*)?(\d+)", at.strip(), re.I):
            return named or self.names, int(m[1]), 0, int(m[1]), 0
        return None

    def compare(self, items):
        """What to say of each (name, figure, cell, page, whether the source is surely for this figure) that its cell doesn't hold. Several figures are
        those of as many cells, in order."""
        out, asked, need = {}, [], {}
        for k, (name, v, cell, page, sure) in enumerate(items):
            at = self.place(cell, page)
            if isinstance(at, str):
                out[k] = f"{name} names {cell} in {self.file.name}, which has no sheet {at!r}: its sheets are {_list(self.names)}"
            elif at:
                asked.append((k, at))
                for n in at[0]:
                    need.setdefault(n, set()).update(range(at[1], min(at[3], at[1] + 5000) + 1))
        seen = {(n, r): row for n, rs in need.items() for r, row in self.rows(n, last=max(rs)) if r in rs}
        self.bare(need, seen)
        lost, off, right = {}, {}, set()
        for k, (tabs, r1, c1, r2, c2) in asked:
            v = items[k][1]
            got = []
            if isinstance(v, tuple):
                cells = [row[c - 1] if c <= len(row) else None for r in range(r1, r2 + 1) for row in [seen.get((tabs[0], r), ())] for c in range(c1, c2 + 1)]
                told = [True if y == 0 and isinstance(x, str) and not _amounts(x) else _holds(y, x) for y, x in zip(v, cells)]        # a dash stands for nought
                nums = [x for x in cells if type(x) in (int, float)]
                if all(told):
                    right.add((items[k][0], v))
                elif len(tabs) == 1 and None not in told and not (nums and any(_holds(y, sum(nums)) for y in v)):       # their sum among other figures
                    off[k] = tabs[0], r1, c1, r2, cells, told
                continue
            for n in tabs:
                if not c1:                                                     # a whole line
                    row = [*seen.get((n, r1), ()), *(self.own.get(r1, ()) if self.csv else ())]
                    got += [(_holds(v, x), "") for x in row] and [(True if any(_holds(v, x) for x in row) else None if any(x is _LATER for x in row) else False, f"has {_told(v)} nowhere")]
                    continue
                cells = [row[c - 1] if c <= len(row) else None for r in range(r1, r2 + 1) for row in [seen.get((n, r), ())] for c in range(c1, c2 + 1)]
                if len(cells) > 1:                                             # one of them, their sum, or worked out of them
                    nums = [x for x in cells if type(x) in (int, float)]
                    got.append((True if any(_holds(v, x) for x in cells) or nums and _holds(v, sum(nums)) else None, ""))
                else:
                    x = cells[0] if cells else None
                    got.append((_holds(v, x), "is empty" if x is None else f"holds {_told(x)}"))
            if not got or any(g[0] for g in got) or all(g[0] is None for g in got) or any(g[0] is None for g in got) and len(got) > 1:
                continue
            lost[k] = (tabs, r1, c1, got[0][0] == 0 and got[0][0] is not False, got[0][1])
        homes = self.homes({k: items[k][1] for k in lost}, {n for t in lost.values() for n in t[0]})
        for k, (tabs, r1, c1, words, holds) in lost.items():
            name, v, cell, page, sure = items[k]
            home = homes[k][0] if len(homes[k]) == 1 else None
            near = home and (home[1] == r1 or abs(home[1] - r1) == 1 and (home[2] == c1 or not c1))
            if words and not near or not sure and not (home and (home[1] == r1 or home[2] == c1)):
                continue
            there = home and (f"{home[0]}!" if home[0] else "") + f"{letter(home[2])}{home[1]}"
            out[k] = (f"{name} is {_told(v)}, but {cell} in {self.file.name} {holds}" + (f"; {_told(v)} stands in {there}" if there else
                      ": take the cell by its own row number in the file, or, when the figure was worked out of that cell, type it as a formula such as =1250*12"))
        off = {k: o for k, o in off.items() if items[k][:2] not in right}      # a second source beside the one they were read in
        homes = self.lines_of({k: (o[0], items[k][1]) for k, o in off.items()})
        for k, (tab, r1, c1, r2, cells, told) in off.items():
            name, v, cell, *_ = items[k]
            one, n = homes[k][0] if len(homes[k]) == 1 else None, len(v)
            words = any(t is not False and t == 0 for t in told)               # headings: only what stands in line with them can be meant
            aside = one and sorted((abs(one[0] - r1), abs(one[1] - c1)))
            if one and (aside == [0, 1] if len(set(v)) == 1 else n > 2 and not words or not aside[0]):         # one figure all along may stand in any other line
                r, c, down = one
                to = f"{letter(c)}{r}:{letter(c + (n - 1) * (not down))}{r + (n - 1) * down}"
                out[k] = f"{name} is {_told(v)}, but {cell} in {self.file.name} holds {_told(cells)}; they stand in {f'{tab}!' if tab else ''}{to}"
            elif len(homes[k]) > 1 and len(set(v)) > 2 and not words:
                out[k] = f"{name} is {_told(v)}, but {cell} in {self.file.name} holds {_told(cells)}: take the cells by their own row number in the file"
            elif not homes[k] and n > 2 and any(2 * sum(bool(y and x is not None and _holds(y, x, (s,))) for y, x in zip(v, cells)) > n for s in SCALES):
                odd = [(y, x, letter(c1 + i * (r1 == r2)) + str(r1 + i * (r1 != r2))) for i, (y, x, t) in enumerate(zip(v, cells, told)) if not t]
                out[k] = f"{name}: " + ", ".join(f"{_told(y)} is typed and {at} in {self.file.name} {'is empty' if x is None else f'holds {_told(x)}'}" for y, x, at in odd)
        return [out[k] for k in sorted(out)]

    def lines_of(self, off):
        """{number: [(row, column, whether it runs down)]}: where all its figures stand on that sheet side by side, in order and in one scale."""
        out = {k: [] for k in off}
        for tab in {t for t, _ in off.values()}:
            grid, lead = [row for _, row in self.rows(tab)], {}
            for k, (t, v) in off.items():
                if t == tab and any(v):
                    a = max(range(len(v)), key=lambda i: (bool(v[i]), len(f"{abs(v[i]):.9f}".replace(".", "").strip("0"))))       # the one with the most figures is looked for first
                    for d in _leads(v[a]):
                        lead.setdefault(d, []).append((k, a))
            for r, row in enumerate(grid):
                for c, x in enumerate(row):
                    for d in {_lead(y) for y in _amounts(x) if y and not isinstance(y, dt.date)} if x is not None else ():
                        for k, a in lead.get(d, ()):
                            v = off[k][1]
                            for down in (0, 1):
                                r0, c0 = r - a * down, c - a * (not down)
                                if min(r0, c0) < 0 or not _holds(v[a], x):
                                    continue
                                those = [grid[i][j] if i < len(grid) and j < len(grid[i]) else None for n in range(len(v)) for i, j in [(r0 + n * down, c0 + n * (not down))]]
                                if any(all(_amounts(z) and _holds(y, z, (s,)) for y, z in zip(v, those)) for s in SCALES):
                                    out[k].append((r0 + 1, c0 + 1, down))
        return {k: list(dict.fromkeys(h)) for k, h in out.items()}

    def bare(self, need, seen):
        """Empty cells that are not: one joined with its neighbours shows what the first of them holds, and a formula may never have been calculated."""
        if self.csv:
            return
        plain, own = load_workbook(self.file, read_only=True), {}
        for n, rs in need.items():
            with self.wb._archive.open(self.wb[n]._worksheet_path) as f:
                own[n] = [tuple(map(int, _box(a.decode()))) for a in re.findall(rb'<(?:\w+:)?mergeCell [^>]*ref="([^"]+)"', f.read())]
            first = {r1 for r1, c1, r2, c2 in own[n] if any(r1 <= r <= r2 for r in rs)}
            tops = {r: row for r, row in self.rows(n, last=max(first)) if r in first} if first else {}
            for r, row in self.rows(n, plain, max(rs)):                        # what stands in the cells themselves
                if r not in rs:
                    continue
                row_, wide = list(seen.get((n, r), ())), len(row)
                row_ += [None] * (wide - len(row_))
                row_ = [_LATER if x is None and y is not None else x for x, y in zip(row_, row)]
                for r1, c1, r2, c2 in own[n]:
                    if r1 <= r <= r2 and (r1, c1) != (r2, c2):
                        v = tops[r1][c1 - 1] if r1 in tops and c1 <= len(tops[r1]) else None
                        row_ += [None] * (c2 - len(row_))
                        row_[c1 - 1:c2] = [v] * (c2 - c1 + 1)
                seen[n, r] = row_
        plain.close()

    def homes(self, lost, tabs):
        """{number: [the cells that hold its figure]}: as it was typed, or else in another scale."""
        same, scaled, out = {}, {}, {}
        for k, v in lost.items():
            out[k] = ([], [])
            for s in SCALES if type(v) in (int, float) and v else (1,):
                (same if s == 1 else scaled).setdefault(_key(v, s), []).append(k)
        for n in tabs if lost else ():
            for r, row in self.rows(n):
                for c, x in enumerate(row, 1):
                    for y in {_key(z, 1) for z in _amounts(x)} if x is not None and x is not _LATER else ():
                        for k in same.get(y, ()):
                            out[k][0].append((n, r, c))
                        for k in scaled.get(y, ()):
                            out[k][1].append((n, r, c))
        return {k: list(dict.fromkeys(a or b)) for k, (a, b) in out.items()}


SCALES = (1, 100, 0.01, 1e3, 1e-3, 1e6, 1e-6, 1e9, 1e-9)       # thousands, millions, a percentage: the same amount
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_LATER = object()                                             # a formula whose result the file doesn't hold


def _decoded(raw, code):
    try:
        return raw.decode(code)
    except UnicodeDecodeError:
        return None


def _cells_named(cell):
    """How many cells "Costs!B4:F4" names, 0 for one cell, for several rows and columns, and for a place in words."""
    m = re.fullmatch(r"\$?([A-Z]{1,3})\$?(\d+):\$?([A-Z]{1,3})\$?(\d+)", str(cell or "").rpartition("!")[2].strip(), re.I)
    if not m:
        return 0
    down, wide = abs(int(m[4]) - int(m[2])) + 1, abs(column_index_from_string(m[3].upper()) - column_index_from_string(m[1].upper())) + 1
    return down * wide if min(down, wide) == 1 < max(down, wide) else 0


def _lead(v):
    """The first two figures of an amount, the same in thousands, in millions and as a percentage."""
    return f"{abs(v):.1e}"[:3]


def _leads(v):
    """Those that an amount may have that was rounded to v."""
    text = f"{abs(v):.9f}".rstrip("0")
    whole, places = text.split(".")
    half = 0.5 / 10 ** len(places) if places else 0.5 * 10 ** (len(whole) - len(whole.rstrip("0")))
    return {_lead(abs(v) + half * i / 50) for i in range(-50, 51)} | {_lead(v)}


def _box(area):
    a, _, z = area.partition(":")
    (c1, r1), (c2, r2) = (re.fullmatch(r"\$?([A-Z]+)\$?(\d+)", x).groups() for x in (a, z or a))
    return r1, column_index_from_string(c1), r2, column_index_from_string(c2)


def _key(v, scale):
    return v.isoformat()[:10] if isinstance(v, dt.date) else f"{abs(v) * scale:.9g}"


def _amounts(x):
    """The figures a cell holds, when it holds nothing else: a number, a day, or a number written as text with a point or a comma."""
    if isinstance(x, bool) or x is None:
        return []
    if not isinstance(x, str):
        return [x] if isinstance(x, (int, float, dt.date)) else []
    return _inside(x) if re.fullmatch(r"[-+(\u2212\s]*\d[\d.,\s\u00a0\u202f'\u066b\u066c]*[%)\s]*", x) else []


def _inside(text):
    """Every figure in a text, read with a point and with a comma for the decimals."""
    out = []
    for m in re.findall(r"\d(?:[\d.,'\u00a0\u202f\u066b\u066c ]*\d)?", text):
        m = re.sub(r"['\s\u00a0\u202f\u066c]", "", m).replace("\u066b", ".")
        for a, b in ((",", "."), (".", ",")):
            try:
                out.append(float(m.replace(a, "").replace(b, ".")))
            except ValueError:
                continue
    return out


def _same(v, x, scales=SCALES):
    """Whether two figures are one amount: rounded as v was typed, in thousands or millions, as a percentage, with the other sign."""
    if isinstance(v, dt.date) or isinstance(x, dt.date):
        return v.isoformat()[:10] == x.isoformat()[:10] if isinstance(v, dt.date) and isinstance(x, dt.date) else None
    v, x = abs(v), abs(x)
    places = len(f"{v:.9f}".rstrip("0").split(".")[1])
    first = len(f"{v:.9f}".replace(".", "").strip("0"))                       # its figures without the zeros around them
    for s in scales if v and x else (1,):
        if math.isclose(x * s, v, rel_tol=1e-9) or abs(x * s - v) <= 0.5 / 10 ** places * (1 + 1e-9) or first > 1 and not places and float(f"{x * s:.{first}g}") == v:
            return True
    return False


def _holds(v, x, scales=SCALES):
    """True or False for a cell with a figure or with nothing, 0 for one with words that name no such figure, None when it can't be told."""
    if x is _LATER or isinstance(x, bool):
        return None
    if x is None or x == "":
        return v == 0
    if isinstance(x, str):
        if isinstance(v, dt.date):
            return None
        if any(_same(v, y, scales) for y in _inside(x)):
            return True
        return False if _amounts(x) else 0
    if isinstance(x, dt.date) and not isinstance(v, dt.date):
        return True if v in (x.year, x.month, x.day) else None
    return _same(v, x, scales)


_AMOUNT = re.compile(r"(?<![\w.,])(?:(?P<cur>[A-Z]{3}|[$€£])\s?)?(?P<n>\d(?:[\d.,\u066b\u066c]*\d)?)(?:\s?(?P<unit>%|(?:million|billion|thousand|mio|mrd|bn|mn|m|k|مليون|مليار|[أا]لف)\b))?(?![\w])", re.I)


def unlike_its_words(name, value, words):
    """The amount that the words quoted for a figure give it, when that is another one: net debt 7.9 beside "Net debt was EUR 7.4 million". Said only when
    the words name the line, one amount stands in them, after the name, and the figure is nowhere in them; "" when that can't be told."""
    fold = lambda t: " ".join(re.sub(r"\([^)]*\)|[^\w%.,$€£]+", " ", str(t or "")).split())
    name, text = fold(name), fold(words)
    at = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I) if re.search(r"[^\W\d]{3}", name) else None
    if at is None or isinstance(value, bool) or not isinstance(value, (int, float)) or any(_same(value, x) for x in _inside(str(words))):
        return ""
    sums = [m for m in _AMOUNT.finditer(text) if m["cur"] and (m["cur"].isupper() or not m["cur"].isalpha()) or m["unit"] or re.fullmatch(r"\d{1,3}(?:,\d{3})+", m["n"])]
    return sums[0][0] if len(sums) == 1 and 0 <= sums[0].start() - at.end() <= 60 else ""


def _told(v):
    if isinstance(v, (tuple, list)):
        return ", ".join("nothing" if x is None else _told(x) for x in v[:3]) + (" …" if len(v) > 3 else "")
    if isinstance(v, dt.date):
        return f"{v.day} {v:%b %Y}"
    return f"{v:,.6f}".rstrip("0").rstrip(".") if isinstance(v, (int, float)) else f'"{v if len(str(v)) <= 40 else str(v)[:39] + "…"}"'


def _raise(e):
    raise e


def _list(names, most=8):
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def _remark(cell, text):
    """More words in the comment of a cell."""
    text = f"{cell.comment.text}\n{text}" if cell.comment else str(text)
    cell.comment = Comment(text, "meshpool", width=340, height=20 * _rows(text, 48) + 12)


def _link(cell, book, target=None, location=None):
    """A click on the cell leads there. What stands in it stays, and a figure keeps its colour."""
    cell.hyperlink = Hyperlink(ref=cell.coordinate, target=target, location=location)
    if cell.data_type != "s":
        return
    f = copy(cell.font)
    f.u, f.color = "single", book.main
    cell.font = f


def _drawn(cell):
    """How wide the words of a cell are on one line, in characters of a column's width. A link is one line that doesn't wrap, so this errs on the wide side."""
    size = lambda x: 0.6 if x in "fijlrtI .,:;'!|()[]-/" else 1.7 if x in "mwMW@%&" else 2.0 if ord(x) > 0x2E7F else 1.25 if x.isupper() else 1.05
    return sum(map(size, str(cell.value))) * (1.06 if cell.font.b else 1)


def _aside(cell, col, aside, word, color):
    """The link of words that take several lines moves to a short word in the first free cell of the row from this column on. Gives that cell. aside:
    where this was done before, so that a second save() finds it."""
    ws, key = cell.parent, (cell.parent.title, cell.coordinate)
    spot = aside.get(key)
    while spot is None:
        if (x := ws.cell(cell.row, col)).value in (None, "") and not isinstance(x, MergedCell):
            spot = aside[key] = x
        col += 1
    link = cell.hyperlink
    if link:
        spot.value, spot.hyperlink = word, Hyperlink(ref=spot.coordinate, target=link.target, location=link.location)
        spot.font = Font(name=cell.font.name, size=cell.font.size, u="single", color=color)
        spot.alignment = Alignment(horizontal="right" if ws.sheet_view.rightToLeft else "left", vertical="top", indent=1)
        cell.hyperlink, f = None, copy(cell.font)
        f.u, f.color = None, "222222"
        cell.font = f
    return spot


def _beside(file, folder):
    """The way from the workbook to the file, so that both can move together; from another drive, the whole of it."""
    try:
        way = Path(os.path.relpath(file, folder)).as_posix()
        return "".join(c if ord(c) > 127 else escaped(c, safe="/!$&'()+,;=@~") for c in way)          # Arabic letters stay letters, a space is %20
    except ValueError:
        return file.as_uri()


_CELLS = re.compile(r"""(?:(?:'((?:[^']|'')+)'|([^\W\d][\w.]*(?::[\w.]+)?))!)?\$?(?:([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?|([A-Z]{1,3}):\$?([A-Z]{1,3})|(\d+):\$?(\d+))(?![\w(.])""", re.I)


_PLAIN = re.compile(r"=\+?(?:(?:'(?:[^']|'')+'|[\w.]+)!)?\$?[A-Z]{1,3}\$?\d+", re.I)          # a link to one cell


def _areas(text, sheet):
    """(sheet, first row, first column, last row, last column) of all that a formula names by its place."""
    for m in _CELLS.finditer(re.sub(r'"[^"]*"', '""', text)):
        if m.start() and re.match(r"[\w.]", m.string[m.start() - 1]):
            continue
        sh = (m[1] or m[2] or sheet).replace("''", "'")
        if m[3]:
            c, r = sorted((column_index_from_string(m[3].upper()), column_index_from_string((m[5] or m[3]).upper()))), sorted((int(m[4]), int(m[6] or m[4])))
        elif m[7]:
            c, r = sorted(column_index_from_string(x.upper()) for x in (m[7], m[8])), (1, 1 << 20)
        else:
            c, r = (1, 1 << 14), sorted((int(m[9]), int(m[10])))
        yield sh, r[0], c[0], r[1], c[1]


def _formulas(wb):
    """(sheet, where, text) of all that reads cells: formulas, conditions of a format, lists of choices, charts."""
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if _live(v) and c.data_type == "f":
                    yield ws.title, c.coordinate, v
                elif v is not None and not isinstance(v, (str, int, float)) and (t := getattr(v, "text", None) or " ".join(filter(None, (getattr(v, "r1", ""), getattr(v, "r2", ""))))):
                    yield ws.title, c.coordinate, t
        for area in ws.conditional_formatting:
            yield from ((ws.title, "", f) for rule in area.rules for f in rule.formula)
        yield from ((ws.title, "", str(f)) for d in ws.data_validations.dataValidation for f in (d.formula1, d.formula2) if f)
        yield from ((ws.title, "", f) for ch in ws._charts for s in ch.series for part in (s.val, s.cat, getattr(s, "xVal", None), getattr(s, "yVal", None)) if part is not None
                    for r in (part.numRef, getattr(part, "strRef", None)) if r is not None and (f := r.f))


def _unread(wb, cells):
    """([(cell, name) that nothing reads], the cell whose formula finds its cells by itself, or "")."""
    left, blind = {(c.parent.title.casefold(), c.row, c.column): (c, n) for c, n in cells}, ""
    names = {n.casefold(): d.attr_text or "" for where in (wb, *wb.worksheets) for n, d in where.defined_names.items()}
    names.update({n.casefold(): _ref(ws, t) for ws in wb.worksheets for n, t in ws.tables.items()})
    tabs = {k[0] for k in left}
    for sheet, at, text in _formulas(wb) if left else ():
        low = text.casefold()
        if at and not blind and re.search(r"\b(?:indirect|offset)\(", low):
            blind = f"{sheet}!{at}"
        more = [names[w] for w in set(re.findall(r"[^\W\d][\w.]*", low)) & names.keys()] if names else []
        for sh, r1, c1, r2, c2 in (a for t in (text, *more) if t in more or sheet.casefold() in tabs or "!" in t for a in _areas(t, sheet)):
            for k in [k for k in left if (k[0] == sh.casefold() or ":" in sh) and r1 <= k[1] <= r2 and c1 <= k[2] <= c2]:
                del left[k]
        if not left:
            break
    return list(left.values()), blind


def _dead(wb, a, b):
    """Why a check of these two sides says ok whatever happens, or ""."""
    if all(not isinstance(v, str) or re.fullmatch(r"=[\d\s.,+\-*/^()%]*", v) for v in (a, b)):
        return "both sides are typed"

    def end(v, sheet="", steps=20):                                            # through plain links to the cell that they show
        if not re.fullmatch(_PLAIN, str(v).strip()):
            return re.sub(r"[\s$']", "", str(v)).casefold()
        sh, r, c, *_ = next(_areas(v, sheet))
        under = wb[sh].cell(r, c).value if sh in wb.sheetnames else None
        return end(under, sh, steps - 1) if steps and isinstance(under, str) and re.fullmatch(_PLAIN, under) else (sh.casefold(), r, c)
    return "both sides are the same figure" if end(a) == end(b) else ""


def _parts(text, marks):
    """The text cut at these marks, but not inside brackets, quotes or the name of a sheet: [part, mark, part ...]."""
    out, deep, inside, start = [], 0, "", 0
    for i, ch in enumerate(text):
        if inside:
            inside = "" if ch == inside else inside
        elif ch in "\"'":
            inside = ch
        elif ch in "({":
            deep += 1
        elif ch in ")}":
            deep -= 1
        elif ch in marks and not deep:
            out += [text[start:i].strip(), ch]
            start = i + 1
    return [*out, text[start:].strip()]


def _rule(word, color):
    return CellIsRule(operator="equal", formula=['"' + word.replace('"', '""') + '"'], font=Font(color=color, bold=True))


def _fails(wb, sheet, v):
    """(the word that this formula gives when two figures that should be one are not,), or () when it is no such check: IF(ABS(a-b)<1,"passes","fails"),
    also behind another IF. The words this file and its guide use for a failed check are known in any formula of two words."""
    if not (m := re.fullmatch(r"(?s)=?\s*IF\((.*)\)\s*", v, re.I)) or len(args := _parts(m[1], ",")[::2]) != 3 or m[1].count("(") != m[1].count(")"):
        return ()
    ask, *two = args
    words = [w[1].replace('""', '"') if (w := re.fullmatch(r'"((?:[^"]|"")*)"', a)) else None for a in two]
    if None in words:                                                          # IF(ISNUMBER(..),IF(..),"no"): the inner one says which word is bad
        k = words.index(None)
        got = _fails(wb, sheet, two[k])
        return got if got and words[1 - k] in (None, *got) else ()
    if own := [w for w in words if w.casefold() in ("fails", "check", AR["check"])]:
        return tuple(own[:1]) if len(set(words)) == 2 else ()
    bits = _parts(ask, "<>=")
    sides, op = [b for b in bits[::2] if b], "".join(bits[1::2])
    if len(sides) != 2 or not all(words) or words[0] == words[1]:
        return ()

    def apart(t, steps=5):                                                     # the difference of two figures, there or in the cell it names
        t = t.strip().lstrip("=")
        if m := re.fullmatch(r"(?is)(?:ABS|ROUND)\((.*)\)", t):
            return apart(_parts(m[1], ",")[0], steps)
        if re.fullmatch(_PLAIN, "=" + t):
            sh, r, c, *_ = next(_areas(t, sheet))
            x = wb[sh]._cells.get((r, c)) if sh in wb.sheetnames else None
            return bool(steps and x is not None and _live(x.value) and apart(x.value, steps - 1))
        cut = _parts(t, "+-")
        return len(cut) > 2 and len(_parts(t, "*/^&")) == 1 and all(p and not re.fullmatch(r"[\d.,%]+", p) for p in cut[::2])
    left = apart(sides[0])
    room = sides[1] if left else sides[0]
    if not left and not apart(sides[1]) or not re.fullmatch(r"[\d.]+", room):
        return ()
    if op in ("=", "<>"):
        return (words[op == "="],) if float(room) == 0 else ()
    if op not in ("<", "<=", ">", ">=") or "ABS(" not in (sides[0] if left else sides[1]).upper():
        return ()
    return (words[(op[0] == "<") == left],)


def _gives(wb, sheet, v, steps=20):
    """(what a cell with this in it shows: "words", "date", "number" or "" for nothing, the longest of the words that a formula has to choose from).
    Read from the form of the formula; what can't be told counts as a number."""
    if not _live(v):
        return ("words" if isinstance(v, str) else "date" if isinstance(v, dt.date) else "number") if v not in (None, "") else "", ""

    def one(t):
        t = t.strip().lstrip("+")
        if m := re.fullmatch(r'"((?:[^"]|"")*)"', t):
            return ("words" if m[1] else ""), m[1]
        if "&" in _parts(t, "&"):
            return "words", ""
        if re.fullmatch(_PLAIN, "=" + t):
            sh, r, c, *_ = next(_areas(t, sheet))
            x = wb[sh]._cells.get((r, c)) if sh in wb.sheetnames else None
            if x is None or not steps:
                return "number", ""
            if x.data_type == "s":
                return "words", ""
            got = _gives(wb, sh, x.value, steps - 1)
            return ("date", "") if got[0] == "number" and is_date_format(x.number_format) else (got[0], "")
        if (m := re.fullmatch(r"(?s)([A-Z][A-Z.]*)\((.*)\)", t, re.I)) and len(_parts(t[len(m[1]):], "+-*/^=<>")) == 1 and m[2].count("(") == m[2].count(")"):
            name, args = m[1].upper(), _parts(m[2], ",")[::2]
            pick = {"IF": args[1:], "IFERROR": args, "IFNA": args, "CHOOSE": args[1:], "IFS": args[1::2], "SWITCH": args[2::2] + args[-1:] * (len(args) % 2 == 0), "MAX": args, "MIN": args}.get(name)
            if pick:
                got = [one(a) for a in pick]
                return next((k for k in ("words", "date", "number") if any(g[0] == k for g in got)), ""), max((g[1] for g in got), key=len)
            return "date" if name in ("DATE", "EDATE", "EOMONTH", "TODAY", "NOW", "WORKDAY") else "words" if name in ("TEXT", "CONCATENATE", "CONCAT", "TEXTJOIN", "LEFT", "RIGHT", "MID") else "number", ""
        cut = _parts(t, "+-")
        if len(cut) > 1 and len(_parts(t, "*/^=<>")) == 1:                     # a day and 30 more is a day, one day less another is a number
            days = sum((1 if k == 0 or cut[k - 1] == "+" else -1) for k in range(0, len(cut), 2) if one(cut[k])[0] == "date")
            return "date" if days == 1 else "number", ""
        return "number", ""
    return one(re.sub(r"_xlfn\.(?:_xlws\.)?", "", v[1:]))


def _hangs(wb, area, goal):
    """The first cell of this area behind which the goal stands, or ""."""
    def cells(a):
        if a[0] in wb.sheetnames:
            ws = wb[a[0]]
            for r in range(a[1], min(a[3], ws.max_row) + 1):
                for c in range(a[2], min(a[4], ws.max_column) + 1):
                    if (x := ws._cells.get((r, c))) is not None and x.data_type == "f" and isinstance(x.value, str):
                        yield x
    for first in cells(area):
        todo, seen = [first], set()
        while todo:
            x = todo.pop()
            if (key := (x.parent.title, x.row, x.column)) in seen:
                continue
            seen.add(key)
            for a in _areas(x.value, x.parent.title):
                if a[0].casefold() == goal[0].casefold() and a[1] <= goal[1] <= a[3] and a[2] <= goal[2] <= a[4]:
                    return f"{first.parent.title}!{first.coordinate}"
                todo += cells(a)
    return ""


def _size(wb, sheet, x, known, steps=200):
    """About how large an amount is: the largest one that its formula reads, there or further back. Sizes that are known already stand in `known`."""
    key = (sheet, x.row, x.column)
    if key in known or not steps:
        return known.get(key, 0)
    known[key] = 0                                                             # a circle ends here
    v = x.value
    if x.data_type == "f" and isinstance(v, str):
        for sh, r1, c1, r2, c2 in _areas(v, sheet):
            if sh in wb.sheetnames and (r2 - r1 + 1) * (c2 - c1 + 1) <= 2000 and len(known) < 200_000:
                cells = wb[sh]._cells
                known[key] = max([known[key], *(_size(wb, sh, y, known, steps - 1) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1) if (y := cells.get((r, c))) is not None)])
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        known[key] = abs(v)
    return known[key]


def _room(wb, a, b):
    """(how far the two sides of a check may lie apart, the format that shows it or ""): a cent for amounts, a twentieth of a point for rates, five of
    the last place for figures with three places or more. It goes by the side that is known less exactly; a side of which nothing is known has no say."""
    typed = [len(f"{v:.6f}".rstrip("0").split(".")[1]) for v in (a, b) if type(v) is float]
    seen = []
    for v in (a, b):
        if _live(v) and set(re.findall(r"\d+", _CELLS.sub("", v))) <= {"0", "1"}:              # times 1,000 it is something else than what it reads
            fmts = {x.number_format for sh, r1, c1, r2, c2 in _areas(v, "") if sh in wb.sheetnames and (r2 - r1 + 1) * (c2 - c1 + 1) <= 2000
                    for r in range(r1, r2 + 1) for c in range(c1, c2 + 1) if (x := wb[sh]._cells.get((r, c))) is not None and x.value is not None} - {"General"}
            if fmts:
                seen.append((all("%" in f for f in fmts), min(max((len(m) for m in re.findall(r"0\.(0+)", f)), default=0) + 2 * ("%" in f) for f in fmts)))
    if any(rate for rate, _ in seen) and all(rate or n >= 3 for rate, n in seen):
        return "0.0005", "0.00%"
    n = min([n for _, n in seen] + typed, default=0)
    return ("0.01", "") if n < 3 else (f"{5 / 10 ** min(n, 6):.6f}".rstrip("0"), f"#,##0.{'0' * min(n, 6)}")


def _said_in(name):
    """The words and numbers of a heading."""
    return re.findall(r"[^\W_]+", name.casefold())


def _over(name):
    """How wide a heading needs its column: it can break between its words."""
    return max(max((len(w) for w in name.split()), default=0) * 1.1 + 2, min(len(name) * 1.1 + 2, 16))


def _bold(font):
    f = copy(font)
    f.b = True
    return f


def _kind(cells):
    full = [v for v in cells if v not in (None, "")]
    if full and all(isinstance(v, (int, float, dt.date)) or isinstance(v, str) and (_live(v) or re.fullmatch(r"[-\u2212+(]?[\d.,\s]+(?:%|x)?\)?", v)) for v in full):
        return "number"
    return "words"


def _format(cells, kind):
    nums = [v for v in cells if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if any(isinstance(v, dt.date) for v in cells):
        return "d mmm yyyy"
    if kind != "number":
        return ""
    if nums and all(isinstance(v, int) and 1900 <= v <= 2100 for v in nums):
        return "0"
    return '#,##0.0;-#,##0.0;"-"' if any(isinstance(v, float) and v != int(v) for v in nums) or not nums and cells else '#,##0;-#,##0;"-"'


def _shown(v, fmt):
    if v is None:
        return ""
    if isinstance(v, dt.date):
        return "30 Sep 2027"
    if not isinstance(v, (int, float)):                                        # words, or a formula, one over several cells too
        return v if isinstance(v, str) and not _live(v) else "0,000,000"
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
