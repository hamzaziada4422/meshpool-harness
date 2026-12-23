"""One edit to a workbook, done the way a person at the keyboard would: what is typed is stored as what it is (a date,
a percent, an amount), a new row joins its list and the total under it, a merged cell is one cell, bold words inside a
cell stay bold, and a table's header keeps its column's name. The rows themselves are moved by xl_refs."""
from __future__ import annotations

import datetime as _dt
import re

from meshpool_harness import xl_refs as R
from meshpool_harness import xl_totals as T

# ------------------------------------------------------------------------------------------------ typed values
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬٪", "01234567890123456789.,%")
_CODES = "USD|EUR|GBP|EGP|SAR|AED|KWD|QAR|BHD|OMR|JOD|MAD|INR|JPY|CHF|CAD|AUD|CNY|TRY|ZAR|SEK|NOK|DKK|SGD|HKD|NZD"
_CUR = rf"US\$|E£|[$€£¥₹₪₺]|(?:{_CODES})|ج\.م\.?|ر\.س\.?|د\.إ\.?"
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+"
_AMOUNT = re.compile(rf"(?P<open>\()?\s*(?P<s1>[-−+])?\s*(?P<cur>{_CUR})?\s*(?P<s2>[-−])?\s*(?P<num>{_NUM})\s*"
                     rf"(?P<tail>%|{_CUR})?\s*(?P<close>\))?")
_EURO = re.compile(rf"\s*(?P<s>[-−])?\s*(?P<c1>€)?\s*(?P<n>\d{{1,3}}(?:\.\d{{3}})+,\d{{1,2}})\s*(?P<c2>€)?\s*")
_ISO = re.compile(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?Z?)?")
_DMY = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})")
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_NAMED = (re.compile(rf"(?P<d>\d{{1,2}})(?:st|nd|rd|th)?[ -]{_MON},?[ -](?P<y>\d{{4}})", re.I),
          re.compile(rf"{_MON} (?P<d>\d{{1,2}})(?:st|nd|rd|th)?,? (?P<y>\d{{4}})", re.I))
_CODE_HEAD = re.compile(r"(?i)\b(code|sku|zip|postal|postcode|phone|mobile|tel|fax|isbn|ean|barcode|iban|serial|id)\b|account (no|number)|"
                        r"رمز|كود|هاتف|جوال|موبايل|باركود")


def _is_code(v) -> bool:
    """Digits kept as text: 00123, a barcode."""
    return isinstance(v, str) and bool(re.fullmatch(r"\d+", v.strip()))


def _is_date_format(fmt) -> bool:
    from openpyxl.styles.numbers import is_date_format
    return bool(fmt) and is_date_format(str(fmt))


def _bare(fmt: str) -> str:
    """A number format without its quoted words, colours and locale marks."""
    return re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", str(fmt or ""))


def _day(y, m, d):
    try:
        return _dt.datetime(int(y), int(m), int(d))
    except ValueError:
        return None


def _as_date(t: str, fmt: str, dated: bool):
    """(date, the format to show it with when the cell has none), or None. dated: the cell, or the one above it, holds
    a date; only then is a date in words or one that could be read two ways (05/03/2026) taken as one."""
    m = _ISO.fullmatch(t)
    if m:
        d = _day(*m.groups()[:3])
        if d is None:
            return None
        if m.group(4) and int(m.group(4)) < 24 and int(m.group(5)) < 60:
            return d.replace(hour=int(m.group(4)), minute=int(m.group(5)), second=min(59, int(m.group(6) or 0))), "yyyy-mm-dd hh:mm"
        return d, "yyyy-mm-dd"
    m = _DMY.fullmatch(t)
    if m:
        a, b, y = (int(x) for x in m.groups())
        if a <= 12 and b <= 12 and a != b and not dated:
            return None
        bare = _bare(fmt).lower()
        month_first = "d" in bare and "m" in bare and bare.index("m") < bare.index("d") and not bare.startswith("y")
        if b > 12 or (a <= 12 and month_first):
            return (_day(y, a, b), "mm/dd/yyyy") if _day(y, a, b) else None
        return (_day(y, b, a), "dd/mm/yyyy") if _day(y, b, a) else None
    if not dated:
        return None
    for rx in _NAMED:
        m = rx.fullmatch(t)
        if m:
            mon = next(g for g in m.groups() if g and g[:3].lower() in _MONTHS)
            d = _day(m.group("y"), _MONTHS[mon[:3].lower()], m.group("d"))
            return (d, "d mmm yyyy") if d else None
    m = re.fullmatch(rf"{_MON}[ -](\d{{4}})", t, re.I) or re.fullmatch(r"(\d{4})-(\d{2})", t)
    if m and "d" not in _bare(fmt).lower():
        y, mon = (m.group(2), _MONTHS[m.group(1)[:3].lower()]) if not m.group(1).isdigit() else m.groups()
        d = _day(y, mon, 1)
        return (d, "mmm yyyy") if d else None
    return None


def _as_number(t: str, fmt: str, sure: bool):
    """(number, the format to show it with when the cell has none), or None when t is words, a code or a phone number."""
    m = _EURO.fullmatch(t)
    if m:
        v = float(m.group("n").replace(".", "").replace(",", "."))
        return (-v if m.group("s") else v), ('"€"#,##0.00' if m.group("c1") or m.group("c2") else "#,##0.00")
    m = _AMOUNT.fullmatch(t)
    if not m or bool(m.group("open")) != bool(m.group("close")):
        return None
    num, cur, tail = m.group("num"), m.group("cur"), m.group("tail")
    whole = num.replace(",", "").split(".")[0]
    pct = tail == "%"
    if cur and tail or m.group("s1") == "+" and not (pct or sure):
        return None
    if (len(whole) > 1 and whole[0] == "0") or len(num.replace(",", "").replace(".", "")) > 15:
        return None                                       # 00123, a card number: Excel would lose digits
    if m.group("open") and not (cur or tail or "," in num or "." in num or sure):
        return None                                       # (1) is a note's mark, not minus one
    v = float(num.replace(",", ""))
    neg = m.group("open") or m.group("s1") in ("-", "−") or m.group("s2")
    v = -v if neg else v
    dec = len(num.partition(".")[2])
    places = "." + "0" * dec if dec else ""
    if pct:
        if "%" in str(fmt) and "%" not in _bare(fmt):     # 0"%": the sign is only a word there
            return _whole(v), f'0{places}"%"'
        return round(v / 100, dec + 4), f"0{places}%"
    c = cur or (tail or "")
    if c:
        shown = c if c == "$" else f'"{c}"' if not c.isalpha() else f'"{c} "' if cur else f'" {c}"'
        return _whole(v), (f"{shown}#,##0{places}" if cur else f"#,##0{places}{shown}")
    return _whole(v), ("#,##0" + places if "," in num else "0" + places if num.endswith("0") and dec else "General")


def _whole(v: float):
    return int(v) if v == int(v) and abs(v) < 1e15 else v


def typed(value, cell, like=None, keep_years: bool = False):
    """(what to store, the number format to give the cell or None). A model passes what it read or was told as text
    ("2026-03-05", "75%", "$1,240.50", "450"); stored as text, a total over it ignored it. The cell's own format and
    value, or those of `like` (the cell above, for an empty one), say what it is; codes such as 00123 stay text, and
    so does anything after an apostrophe, as in Excel."""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    if not isinstance(value, str) or value.startswith("="):
        return value, None
    value = ILLEGAL_CHARACTERS_RE.sub("", value)
    t = re.sub(r"[\u200e\u200f\u061c\u00a0\u202f]", " ", value).strip().translate(_DIGITS)
    if not t or len(t) > 40 or not any(c.isdigit() for c in t):
        return value, None
    if t[0] == "'":
        return (value.strip()[1:], None) if _as_number(t[1:], "", True) or _is_code(t[1:]) or _as_date(t[1:], "", True) else (value, None)
    old, fmt = cell.value, cell.number_format or "General"
    if fmt == "@" or _is_code(old):
        return value, None
    if old is None and like is not None and like.value is not None:
        if fmt == "General" and not isinstance(like.value, str):
            fmt = like.number_format or "General"
        if like.number_format == "@" or _is_code(like.value):
            return value, None
        old = like.value
    own = cell.number_format if cell.number_format != "General" else (fmt if fmt != "General" else None)
    dated = _is_date_format(fmt) or isinstance(old, (_dt.datetime, _dt.date))
    got = _as_date(t, fmt, dated)
    if got:
        return got[0], (own if own and _is_date_format(own) else got[1])
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", t)
    if m and (isinstance(old, (_dt.time, _dt.timedelta)) or "h" in _bare(fmt).lower()) and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        return _dt.time(int(m.group(1)), int(m.group(2)), min(59, int(m.group(3) or 0))), own or "hh:mm"
    number = isinstance(old, (int, float)) and not isinstance(old, bool)
    if keep_years and not number and fmt == "General" and re.fullmatch(r"(19|20)\d\d", t):
        return value, None                                # a year over a column is a label
    got = _as_number(t, fmt, number or not (fmt == "General" or dated))
    if got is None or (dated and got[1] == "General" and not number):
        return value, None
    if _is_code(t) and not number and fmt == "General" and _CODE_HEAD.search(_heading(cell)):
        return value, None                                # a ZIP code or a phone number under its heading
    if own and not _is_date_format(own):
        return got[0], own
    return got[0], (got[1] if got[1] != "General" else None)


def _heading(cell) -> str:
    """The words above a cell, up its column."""
    ws = cell.parent
    for r in range(cell.row - 1, max(0, cell.row - 300), -1):
        c = ws._cells.get((r, cell.column))
        v = getattr(c, "value", None)
        if isinstance(v, str) and re.search(r"[^\W\d]", v) and not v.startswith("="):
            return v
    return ""


def above(ws, cell):
    return ws._cells.get((cell.row - 1, cell.column)) if cell.row > 1 else None


def put(ws, cell, value, keep_years: bool = False) -> None:
    v, fmt = typed(value, cell, above(ws, cell), keep_years)
    cell.value = v
    if fmt:
        cell.number_format = fmt
    make_room(ws, cell)


# ------------------------------------------------------------------------------------------------ merged cells
def merged_at(ws, row: int, col: int):
    return next((m for m in ws.merged_cells.ranges if m.min_row <= row <= m.max_row and m.min_col <= col <= m.max_col), None)


def one_cell(ws, ref: str):
    """(the cell that holds what is shown at ref, "" or a note): a merged cell keeps its content in its first cell."""
    from openpyxl.cell.cell import MergedCell
    ref = str(ref).replace("$", "").upper()
    c = ws[ref]
    if not isinstance(c, MergedCell):
        return c, ""
    m = merged_at(ws, c.row, c.column)
    if m is None:                                         # left over from a merge that is gone: a cell again
        from openpyxl.cell.cell import Cell
        c = ws._cells[(c.row, c.column)] = Cell(ws, row=c.row, column=c.column)
        return c, ""
    head = ws.cell(m.min_row, m.min_col)
    return head, f" ({ref} is part of the merged cell {m.coord}, so it went into {head.coordinate})"


# ------------------------------------------------------------------------------------------------ bold words in a cell
def open_book(path, **kw):
    """(workbook, keep): cells with words in several styles are read as plain text, so the edit sees ordinary values;
    keep() puts the styled words back into those the edit did not change. Without it any edit made them all plain."""
    from openpyxl import load_workbook
    from openpyxl.cell.rich_text import CellRichText
    kw.setdefault("keep_vba", str(path).lower().endswith(".xlsm"))                   # its macros stay
    wb = load_workbook(str(path), rich_text=True, **kw)
    held = []
    for ws in wb.worksheets:
        for c in ws._cells.values():
            if isinstance(getattr(c, "value", None), CellRichText):
                rich = c.value
                c.value = str(rich)
                c.data_type = "s"
                held.append((c, c.value, rich))

    def keep():
        for c, text, rich in held:
            if c.value == text:
                c.value = rich
    return wb, keep


# ------------------------------------------------------------------------------------------------ table headers
def table_heads(wb) -> dict:
    """{(sheet object, table, column number): its header cell's value}."""
    from openpyxl.utils.cell import range_boundaries
    out = {}
    for ws in wb.worksheets:
        for tab in ws.tables.values():
            if tab.headerRowCount == 0:
                continue
            c0, r0, c1, _ = range_boundaries(tab.ref)
            for i, c in enumerate(range(c0, c1 + 1)):
                out[(id(ws), tab.displayName, i)] = getattr(ws._cells.get((r0, c)), "value", None)
    return out


def rename_columns(wb, before: dict) -> list[str]:
    """After an edit: a table column is named what its header cell says (Excel repairs a file where they differ), and
    formulas that used the old name use the new one."""
    from openpyxl.utils.cell import range_boundaries
    said = []
    for ws in wb.worksheets:
        for tab in ws.tables.values():
            cols = tab.tableColumns or []
            if tab.headerRowCount == 0 or not cols:
                continue
            c0, r0, _, _ = range_boundaries(tab.ref)
            for i, col in enumerate(cols):
                cell = ws.cell(r0, c0 + i)
                if (id(ws), tab.displayName, i) not in before or before[(id(ws), tab.displayName, i)] == cell.value:
                    continue
                taken = {str(c.name).casefold() for c in cols if c is not col}
                name = str(cell.value).strip() if cell.value not in (None, "") and not R._is_formula(cell.value) else ""
                base, k = name or f"Column{i + 1}", 2
                name = base
                while name.casefold() in taken:
                    name, k = f"{base}{k}", k + 1
                if cell.value != name:                    # Excel needs words there, each column its own
                    said.append(f"{ws.title}!{cell.coordinate} is a table header, so it now reads {name!r}")
                    cell.value, cell.number_format = name, "@"
                old, col.name = col.name, name
                _rename_in_formulas(wb, ws, tab, str(old), name)
    return said


def _rename_in_formulas(wb, home, tab, old: str, new: str) -> None:
    def esc(s):
        return re.sub(r"(['\[\]#])", r"'\1", s)
    a, b = re.escape(esc(old)), esc(new)
    inner = re.compile(rf"(\[@?){a}(?=\])|(?<=@){a}(?=\])", re.I)
    named = re.compile(rf"(?<![\w.]){re.escape(tab.displayName)}\[(?:[^\[\]]|\[[^\[\]]*\])*\]", re.I)
    here = re.compile(r"(?<![\w.\]])\[@(?:[^\[\]]|\[[^\[\]]*\])*\]")

    def fix(m):
        return inner.sub(lambda k: (k.group(1) or "") + b, m.group(0))

    def fn(text, host, _cell, _sqref):
        if "[" not in text:
            return text
        text = named.sub(fix, text)
        return here.sub(fix, text) if host == home.title else text
    R.each_formula(wb, fn)


_COLUMN = re.compile(r"(?<![\w.\]'])(?P<t>[^\W\d][\w.]*)?\[(?P<in>(?:[^\[\]]|\[[^\[\]]*\])+)\](?![\w'\[.])")


def full_names(wb) -> None:
    """Table references as Excel keeps them in a file: "[@Qty]" is only how it shows SalesT[[#This Row],[Qty]]; written
    as shown, other programs and Excel itself cannot read the formula."""
    from openpyxl.utils.cell import range_boundaries
    boxes = {ws.title: [(range_boundaries(t.ref), t.displayName) for t in ws.tables.values()] for ws in wb.worksheets}
    names = {n.casefold() for b in boxes.values() for _, n in b}
    if not names:
        return

    def spell(text, home):
        def sub(m):
            t, inner = m.group("t") or home, m.group("in").strip()
            if not t or (m.group("t") and t.casefold() not in names) or (inner.isdigit() and not m.group("t")):
                return m.group(0)
            row = re.fullmatch(r"\[#This Row\]\s*,\s*([^\[\]]+)", inner, re.I)
            if inner.startswith("@") or row:
                col = row.group(1).strip() if row else inner[1:].strip()
                return f"{t}[[#This Row],{col if col.startswith('[') else f'[{col}]'}]" if col else f"{t}[#This Row]"
            return f"{t}[{m.group('in')}]"
        parts = re.split(r'("(?:[^"]|"")*")', text)
        return "".join(x if i % 2 else _COLUMN.sub(sub, x) for i, x in enumerate(parts))

    def fn(text, host, cell, _sqref):
        if cell is None or "[" not in text:
            return text
        return spell(text, next((n for (c0, r0, c1, r1), n in boxes[host]
                                 if c0 <= cell.column <= c1 and r0 <= cell.row <= r1), None))
    R.each_formula(wb, fn)
    for ws in wb.worksheets:
        for tab in ws.tables.values():
            for col in tab.tableColumns or []:
                f = col.calculatedColumnFormula
                if f is not None and "[" in str(f.attr_text or ""):
                    f.attr_text = spell(f.attr_text, tab.displayName)


# ------------------------------------------------------------------------------------------------ a new row
_TOTAL = re.compile(
    r"(?i)(?:(?:grand|sub|overall|net|gross|final|running|monthly|annual|yearly)?[\s-]*totals?|sum|average|mean|totaux|summe|gesamt|suma|totale)"
    r"(?:\s+(?:amount|due|cost|costs|expenses?|income|sales|revenue|spend|spent|hours|paid|price|value|owed|payable|budget|"
    r"incl\.?.*|excl\.?.*|\(.*\)|for .*|per .*))?\s*:?"
    r"|(?:ال)?(?:إجمالي|اجمالي|مجموع|متوسط)(?:\s.*)?:?")
_AFTER_TOTAL = re.compile(r"(?i)\b(vat|tax|gst|discount|shipping|delivery|deposit|paid|balance|due|net)\b|ضريبة|الضريبة|خصم|الخصم|المدفوع|المتبقي")
_NOTE = re.compile(r"(?i)\s*(\*|notes?\b|source|sources?:|ملاحظ|المصدر)")


def _values_by_row(ws) -> dict:
    out: dict = {}
    for (r, c), cell in ws._cells.items():
        v = getattr(cell, "value", None)
        if v is not None and v != "":
            out.setdefault(r, {})[c] = v
    return out


def _own_column(v, ws, row: int, col: int, ranges: bool):
    """The rows above that a formula reads in its own column: over a range (a total) or one by one (a balance)."""
    from openpyxl.utils import get_column_letter
    L = get_column_letter(col)
    return [r1 for sheet, c1, r1, c2, r2, _ in R.refs(getattr(v, "text", v) or "")
            if (sheet is None or sheet.casefold() == ws.title.casefold()) and c1 == L and r1 < row
            and ((r2 is not None and c2 == L and r2 < row) if ranges else r2 is None)]


def _is_total(ws, row: int, cells: dict) -> bool:
    label = next((v for _, v in sorted(cells.items()) if isinstance(v, str) and not v.startswith("=")), "")
    if _TOTAL.fullmatch(label.strip()):
        return True
    return any(R._is_formula(getattr(v, "text", v)) and (
        _own_column(v, ws, row, c, True) or _over_lines(v, ws, row, c)) for c, v in cells.items())


def _over_lines(v, ws, row: int, col: int) -> bool:
    """A total written above its lines, "=SUM(B3:B9)" in B1, or one that adds the lines over it one by one."""
    from openpyxl.utils import get_column_letter
    L, one = get_column_letter(col), set()
    for sheet, c1, r1, c2, r2, _ in R.refs(getattr(v, "text", v) or ""):
        if (sheet is None or sheet.casefold() == ws.title.casefold()) and c1 == L:
            if r2 is not None and c2 == L and r2 > r1 > row:
                return True
            one |= {r1} if r2 is None else set()
    return len(one) > 1 and "-" not in str(getattr(v, "text", v)) and (
        one == set(range(min(one), row)) or one == set(range(row + 1, max(one) + 1)))


def _under_total(ws, row: int, cells: dict) -> bool:
    """A line that belongs with the total above it: tax on it, a balance, a note."""
    if len(cells) == 1:
        return True
    texts = [v for v in cells.values() if isinstance(v, str) and not v.startswith("=")]
    forms = [(c, v) for c, v in cells.items() if R._is_formula(getattr(v, "text", v))]
    return bool(texts and _AFTER_TOTAL.search(texts[0])) or bool(
        forms and len(forms) + len(texts) == len(cells) and len(texts) < 2 and any(_own_column(v, ws, row, c, False) for c, v in forms))


class _List:
    """The list a new row belongs to: columns c0..c1, its header row, its first and last filled rows, and tail, the
    first row of the totals right under it (0 when there are none). top and end: the rows it fills with its title and
    totals."""

    def __init__(self, c0, c1, head, first, last, tail, block=1, top=0, end=0):
        self.c0, self.c1, self.head, self.first, self.last, self.tail, self.block = c0, c1, head, first, last, tail, block
        self.top, self.end = top or head or first, end or last


def _find_list(ws, filled: dict, given: int, lead_blank: bool, at: int = 0):
    """The last list on the sheet that is wide enough for `given` values; None when there is none. `at`: the list that a
    row put in above row `at` belongs to, None when it stands in none (over a list's header)."""
    if not filled:
        return None
    used = sorted({c for row in filled.values() for c in row})
    c0 = used[0]
    if lead_blank and c0 > 1:                             # the values start with a blank for the empty column before it
        c0 = 1
    c1 = max(c0 + given - 1, c0)
    while c1 + 1 in used:
        c1 += 1
    rows = {r: {c: v for c, v in cells.items() if c0 <= c <= c1} for r, cells in filled.items()}
    rows = {r: c for r, c in rows.items() if c}
    blocks, run = [], []
    for r in sorted(rows):
        if run and r != run[-1] + 1:
            blocks.append(run)
            run = []
        run.append(r)
    blocks.append(run)
    wide = len(used) > 1 and c1 > c0
    found, on = [], None
    if ws.auto_filter.ref:
        m = re.search(r"\d+", ws.auto_filter.ref)
        on = int(m.group()) if m else None
    for run in blocks:
        top, end = run[0], run[-1]
        while run and wide and len(rows[run[0]]) == 1 and (on is None or run[0] < on) and any(len(rows[r]) > 1 for r in run):
            run = run[1:]                                 # a title right over the header
        while len(run) > 2 and (on is None or run[0] < on) and _is_total(ws, run[0], rows[run[0]]) and not all(
                _is_total(ws, r, rows[r]) for r in run):
            run = run[1:]                                 # a total that stands over its list
        if on in run:
            run = run[run.index(on):]
        tail = next((r for i, r in enumerate(run) if i and _is_total(ws, r, rows[r])
                     and all(_is_total(ws, k, rows[k]) or _under_total(ws, k, rows[k]) for k in run[i:])), 0)
        body = [r for r in run if not tail or r < tail]
        if body and _is_total(ws, body[0], rows[body[0]]) and not any(not _is_total(ws, r, rows[r]) for r in body):
            continue                                      # only totals: the foot of a form
        while len(body) > 2 and wide and len(rows[body[-1]]) == 1 and _NOTE.match(str(next(iter(rows[body[-1]].values())))):
            tail = tail or body[-1]
            body = body[:-1]
        if not body or (wide and max(len(rows[r]) for r in body) < 2):
            continue
        words = all(isinstance(v, str) and not v.startswith("=") for v in rows[body[0]].values())
        head = body[0] if words and (len(body) > 1 or len(rows[body[0]]) > 1 or _bold(ws, body[0], c0)) else 0
        first = body[1] if head and len(body) > 1 else (head + 1 if head else body[0])
        found.append(_List(c0, c1, head, first, body[-1], tail, max(len(rows[r]) for r in body), top, end))
        if on is not None and on in run and not at:
            return found[-1]
    if at:
        k = next((i for i in reversed(range(len(found))) if at >= found[i].first and (at > found[i].top or not found[i].head)), -1)
        if k < 0 or k + 1 < len(found) and at >= found[k + 1].top:
            return None
        return found[k]
    fits = [f for f in found if f.block >= given and (f.head or f.last > f.first)]
    if not fits and given > 1:                            # a lone column of figures is no list of lines this wide
        found = [f for f in found if f.block > 1]
    return (fits or found or [None])[-1]


def _bold(ws, r, c) -> bool:
    cell = ws._cells.get((r, c))
    return bool(cell is not None and cell.has_style and cell.font and cell.font.b)


def _table_for(ws, given: int, at: int = 0):
    from openpyxl.utils.cell import range_boundaries
    fits = [(range_boundaries(t.ref), t) for t in ws.tables.values()]
    if at:
        fits = [(b, t) for b, t in fits if b[1] < at <= b[3] + 1]
    fits = [(b, t) for b, t in fits if b[2] - b[0] + 1 >= given]
    if not fits:
        return None
    exact = [x for x in fits if x[0][2] - x[0][0] + 1 == given]
    return max(exact or fits, key=lambda x: x[0][3])


def add_row(wb, ws, values: list, row: int = 0, missed: list | None = None) -> str:
    """Add one line to the list on the sheet, where a person would: under its last line and above its total, with the
    look of the lines above it and its formulas filled down, counted by every total, name, chart and filter over the
    list. `row`: a row at the end of the list that is meant, when the sheet has several. `missed` gets the totals that still do not count
    the line. Returns what was done, in words."""
    from openpyxl.utils import get_column_letter
    from openpyxl.utils.cell import range_boundaries
    values = list(values)
    while values and values[-1] in (None, ""):
        values.pop()
    given = sum(1 for v in values if v not in (None, ""))
    if not given:
        return ""
    filled, old_end = _values_by_row(ws), ws.max_row + 1
    lone = values[0] if len(values) == 1 and isinstance(values[0], str) else ""
    if lone and max((len(c) for c in filled.values()), default=0) > 1 and (_NOTE.match(lone) or len(lone) > 80):
        at = max(filled) + 1                              # a note, under everything
        put(ws, ws.cell(at, min(c for row in filled.values() for c in row)), lone)
        return f"note added to {ws.title} in row {at}"
    hit, tab = _table_for(ws, len(values), row), None
    if hit:
        (c0, r0, c1, r1), tab = hit
        head = r0 if tab.headerRowCount != 0 else 0
        end = r1 - int(tab.totalsRowCount or 0)
        first = r0 + 1 if head else r0
        last = max((r for r in range(first, end + 1) if any(c in filled.get(r, {}) for c in range(c0, c1 + 1))), default=first - 1)
        area = _List(c0, c1, head, first, last, end + 1 if tab.totalsRowCount else 0)
    else:
        area = _find_list(ws, filled, len(values), values[0] in (None, ""), row) or (
            _find_list(ws, filled, len(values), values[0] in (None, "")) if row else None)
    if area is None:
        at = max(filled, default=0) + 1
        for j, v in enumerate(values):
            if v is not None:
                put(ws, ws.cell(at, 1 + j), v)
        return f"row {at} added to {ws.title}"
    own_total = _TOTAL.fullmatch(str(next((v for v in values if isinstance(v, str)), "")).strip()) or any(
        R._is_formula(v) and any(r2 and r2 > r1 >= area.first and c1 == c2 == get_column_letter(area.c0 + j)
                                 for _, c1, r1, c2, r2, _ in R.refs(v)) for j, v in enumerate(values))
    at = area.last + 1
    if own_total and not tab:                             # the new line is itself a total: it goes under the rest
        while at in filled and any(area.c0 <= c <= area.c1 for c in filled[at]):
            at += 1
    span = range(area.c0, area.c1 + 1)
    busy = any(c in filled.get(at, {}) for c in span)
    ruled = any(getattr(ws._cells.get((at, c)), "has_style", False) for c in span)
    pressed = any(c in filled.get(at + 1, {}) for c in span) and not ruled        # one blank line before what follows
    in_table = bool(tab) and at <= end
    body = range(area.first, area.last + 1)
    src = _model_row(ws, area) if len(body) else None
    said = []
    if (busy or pressed or any(merged_at(ws, at, c) for c in span)) and not in_table:
        said += R.shift_rows(wb, ws, at, 1)[1]
        _clear_row(ws, at)
        ruled = False
    for c in span:                                        # the look of the lines above
        s = ws._cells.get((src, c)) if src else None
        if s is None or not s.has_style:
            continue
        cell = ws.cell(at, c)
        if not (ruled and cell.has_style):
            R.copy_style(s, cell)
        elif cell.number_format == "General":
            cell.number_format = s.number_format
    if src and src in ws.row_dimensions and ws.row_dimensions[src].height and ws.row_dimensions[at].height is None:
        ws.row_dimensions[at].height = ws.row_dimensions[src].height
    _write(ws, area, at, values, None if own_total and not tab else src, old_end)
    if own_total and not tab:
        from copy import copy
        for c in span:
            cell = ws._cells.get((at, c))
            if cell is not None:
                font = copy(cell.font)
                font.b = True
                cell.font = font
        return "; ".join([f"row {at} added to {ws.title}"] + said)
    grown = 0
    if len(body):
        starts = {area.head or area.first, area.first} | {r + 1 for r in body if _is_total(ws, r, _row_values(ws, r, span))}
        grown = R.grow_ranges(wb, ws, area.last, starts, (area.c0, area.c1), set(body) | {at})
        lines = _group(ws, area.first, area.last, at, span)
        grown += T.count_in(wb, ws, (area.c0, area.c1), lines, [at], lambda r: _is_total(ws, r, _row_values(ws, r, span)))
    if tab and not in_table:
        b = range_boundaries(tab.ref)
        R.set_table_rows(tab, b[1], max(b[3], at + int(tab.totalsRowCount or 0)))
    text = f"row {at} added to {ws.title}" + (" above its total" if area.tail and not tab else "")
    if grown:
        text += f"; {grown} range{'' if grown == 1 else 's'} over the list now include{'s' if grown == 1 else ''} it"
    short = T.left_out(wb, ws, (area.c0, area.c1), lines, [at], lambda r: _is_total(ws, r, _row_values(ws, r, span))) if len(body) else []
    if short:
        text += "; " + T.words(short)
        if missed is not None:
            missed += short
    return "; ".join([text] + said)


def _group(ws, first: int, last: int, at: int, span) -> set:
    """The lines of the list that a row at `at` stands among: from the total before it to the total after it."""
    totals = [r for r in range(first, last + 1) if r != at and _is_total(ws, r, _row_values(ws, r, span))]
    low, high = max((r for r in totals if r < at), default=first - 1), min((r for r in totals if r > at), default=last + 1)
    return {r for r in range(low + 1, high) if r != at}


def _row_values(ws, r: int, span) -> dict:
    return {c: ws._cells[(r, c)].value for c in span if (r, c) in ws._cells and getattr(ws._cells[(r, c)], "value", None) is not None}


def _clear_row(ws, r: int) -> None:
    for k in [k for k in ws._cells if k[0] == r]:
        del ws._cells[k]


def _model_row(ws, area) -> int:
    """The line whose look the new one takes: the last, or the one before it in a list striped in two colours."""
    def fill(r):
        c = ws._cells.get((r, area.c0))
        return (c.fill.fill_type, str(getattr(c.fill.fgColor, "rgb", "")), str(getattr(c.fill.fgColor, "theme", ""))) if c is not None else None
    n = area.last
    if n - area.first >= 2 and fill(n) == fill(n - 2) != fill(n - 1):
        return n - 1
    return n


def _write(ws, area, at: int, values: list, src, old_end: int) -> None:
    from openpyxl.formula.translate import Translator
    for j in range(max(len(values), area.c1 - area.c0 + 1)):
        c = area.c0 + j
        v = values[j] if j < len(values) else None
        up = ws._cells.get((src, c)) if src else None
        up_v = getattr(up, "value", None)
        if v in (None, "") and R._is_formula(up_v):       # a worked-out column goes on, as in Excel
            before = getattr(ws._cells.get((src - 1, c)), "value", None)
            if src - 1 < area.first or R._is_formula(before):
                ws.cell(at, c).value = Translator(up_v, up.coordinate).translate_formula(ws.cell(at, c).coordinate)
            continue
        if v is None:
            continue
        cell, _ = one_cell(ws, ws.cell(at, c).coordinate)
        if R._is_formula(v):
            if R._is_formula(up_v) and v.replace(" ", "") == up_v.replace(" ", ""):           # the line above, copied as it was
                v = Translator(up_v, up.coordinate).translate_formula(cell.coordinate)
            elif old_end != at and not any(r1 == at for s, _, r1, _, _, _ in R.refs(v) if s is None):
                v = re.sub(rf"(?<![\w.!'\"$])(\$?[A-Za-z]{{1,3}}){old_end}(?![\w(.!])", rf"\g<1>{at}", v)   # the row it was thought to land in
            cell.value = v
            continue
        new, fmt = typed(v, cell, up)
        cell.value = new
        if fmt:
            cell.number_format = fmt
        make_room(ws, cell)


# ------------------------------------------------------------------------------------------------ column widths
def make_room(ws, cell) -> None:
    """A date or a formatted figure that its column is too narrow for shows as ####: Excel widens the column as it is
    typed, and so does this."""
    from openpyxl.utils import get_column_letter
    from engines.sheets.look import shown_len
    v = cell.value
    if isinstance(v, (str, bool)) or v is None or cell.number_format == "General" or merged_at(ws, cell.row, cell.column):
        return
    need, col = shown_len(v, cell.number_format) + 1.5, get_column_letter(cell.column)
    dim = next((d for k, d in ws.column_dimensions.items() if d.min and d.max and d.min <= cell.column <= d.max), None)
    if dim is None:
        if need > (ws.sheet_format.defaultColWidth or 8.43):
            ws.column_dimensions[col].width = need
    elif not dim.hidden and need > (dim.width or 0):
        if dim.min != dim.max:                            # one width kept for several columns: this one gets its own
            _split_width(ws, dim)
        ws.column_dimensions[col].width = need


def _split_width(ws, dim) -> None:
    from copy import copy
    from openpyxl.utils import get_column_letter
    a, b, width, hidden = dim.min, dim.max, dim.width, dim.hidden
    for c in range(a, min(b, a + 200) + 1):
        L = get_column_letter(c)
        new = dim if c == a else ws.column_dimensions[L]
        new.min = new.max = c
        new.width, new.hidden = width, hidden
        if c != a:
            new._style = copy(dim._style)


def widths_now(ws) -> dict:
    """{column letter: width} that fits what the sheet holds."""
    from engines.sheets.look import fit_widths
    return fit_widths(ws)


def refit(ws, before: dict | None) -> None:
    """Give a sheet meshpool made widths that fit its words. before: widths_now() from before the write; a column whose
    width is not that one was set on purpose and stays. None: a new sheet, every column is fitted."""
    if before is None:                                    # and it prints on pages as wide as it is, not cut in two
        from openpyxl.worksheet.properties import PageSetupProperties
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    for col, w in widths_now(ws).items():
        dim = ws.column_dimensions[col] if col in ws.column_dimensions else None
        if before is None or (dim is not None and before.get(col) is not None and abs((dim.width or 0) - before[col]) < .01) or (
                before and dim is None and col not in before):
            ws.column_dimensions[col].width = w
