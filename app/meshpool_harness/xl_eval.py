"""A small, safe formula calculator for the workbook preview.

A workbook saved by a script (openpyxl) has formulas with no stored results. The preview should show numbers, and
LibreOffice may be missing or slow, so the everyday formulas are calculated here in plain Python: + - * / ^ & % and
comparisons, cell and range references (also on other sheets), and the usual functions (SUM, AVERAGE, MIN, MAX,
MEDIAN, COUNT, IF, IFERROR, ROUND, ABS, AND, OR, ...). Nothing is run or imported from the file: a formula is only
parsed and walked.

``compute(path, need)`` takes {(sheet, "B2"): formula} and returns {(sheet, "B2"): value} for the cells it can work
out. A cell it cannot (an unsupported function, a bad reference) is left out, so the caller can ask LibreOffice or show
the cell blank. An Excel error such as a division by zero is a value (the text "#DIV/0!"), as in Excel."""
from __future__ import annotations

import calendar
import datetime as _dt
import math
import re
import statistics

MAX_CELLS = 200_000
_TOKEN = re.compile(r"""
    \s*(?:
      (?P<num>\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)
     |(?P<str>"(?:[^"]|"")*")
     |(?P<ref>(?:(?:'(?:[^']|'')+'|[^\W\d][\w.]*)!)?\$?(?:[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?|[A-Za-z]{1,3}:\$?[A-Za-z]{1,3})(?![\w(]))
     |(?P<bool>TRUE|FALSE)(?![\w(])
     |(?P<name>[A-Za-z_][\w.]*)(?=\()
     |(?P<ident>[A-Za-z_\\][\w.]*)
     |(?P<op><>|<=|>=|[-+*/^&=<>%(),:])
    )""", re.X | re.I)


class Unsupported(Exception):
    """A formula this calculator does not cover: the cell is left for LibreOffice or shown blank."""


class XlError(Exception):
    """An Excel error value (#DIV/0! and the like): the cell's value is that text."""
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _tokens(s: str) -> list:
    out, i = [], 0
    s = s.rstrip()
    while i < len(s):
        m = _TOKEN.match(s, i)
        if not m or m.end() == i:
            raise Unsupported(s[i:i + 12])
        i = m.end()
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
    return out


def _col(letters: str) -> int:
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n


def _split_ref(ref: str, here: str) -> tuple[str, str]:
    if "!" in ref:
        sh, _, rest = ref.rpartition("!")
        if sh.startswith("'"):
            sh = sh[1:-1].replace("''", "'")
        return sh, rest.replace("$", "")
    return here, ref.replace("$", "")


def _cells(rng: str):
    a, _, b = rng.partition(":")
    m1 = re.fullmatch(r"([A-Za-z]+)(\d+)", a)
    m2 = re.fullmatch(r"([A-Za-z]+)(\d+)", b or a)
    if not m1 or not m2:
        raise Unsupported(rng)
    c1, r1, c2, r2 = _col(m1[1]), int(m1[2]), _col(m2[1]), int(m2[2])
    c1, c2, r1, r2 = min(c1, c2), max(c1, c2), min(r1, r2), max(r1, r2)
    if (c2 - c1 + 1) * (r2 - r1 + 1) > MAX_CELLS:
        raise Unsupported("range")
    from openpyxl.utils import get_column_letter as L
    return [[f"{L(c)}{r}" for c in range(c1, c2 + 1)] for r in range(r1, r2 + 1)]


# functions that skip a text or a gap they are given by reference, also from one cell
_SKIPS = frozenset({"SUM", "AVERAGE", "MEDIAN", "MIN", "MAX", "PRODUCT", "COUNT", "COUNTA", "AND", "OR", "XOR", "STDEV", "STDEV.S", "SUMSQ", "GEOMEAN", "NPV"})
_AGG = _SKIPS | {"COUNTIF", "SUMIF", "AVERAGEIF", "COUNTIFS", "SUMIFS", "AVERAGEIFS", "MAXIFS", "MINIFS"}
# functions that may be handed an error without being one
_TAKES_ERRORS = frozenset({"CHOOSE", "IFS", "SWITCH", "ISNUMBER", "ISTEXT", "ISBLANK", "COUNT", "COUNTA", "ROWS", "COLUMNS", "GEOMEAN",
                           "COUNTIF", "SUMIF", "AVERAGEIF", "COUNTIFS", "SUMIFS", "AVERAGEIFS", "MAXIFS", "MINIFS"})


class _Rng(list):
    """A range's values, as a flat list (a function takes them all); shape is (rows, columns) for a range read from
    the sheet, (len, 1) otherwise."""
    shape: tuple = ()
    open = False                                                   # a whole column, of which only the filled part is here

    def dims(self) -> tuple:
        return self.shape or (len(self), 1)


_WHEN = (_dt.datetime, _dt.date, _dt.time, _dt.timedelta)


def _serial_of(v) -> float:
    if isinstance(v, _dt.time):
        return (v.hour * 3600 + v.minute * 60 + v.second + v.microsecond / 1e6) / 86400
    if isinstance(v, _dt.timedelta):
        return v.total_seconds() / 86400
    d = v if isinstance(v, _dt.datetime) else _dt.datetime(v.year, v.month, v.day)
    return (d - _dt.datetime(1899, 12, 30)).total_seconds() / 86400


def _written(t: str) -> float | None:
    """The number a text holds, as Excel reads it in 1+"1,200" or a criterion: None for words. A date or a sum of money in a text is read in its
    own way by each program and country, so nothing is said about it."""
    t = t.strip()
    body = t[:-1].rstrip() if t.endswith("%") else t
    whole, _, rest = body.partition(".")
    groups = whole.split(",")
    if all(len(g) == 3 for g in groups[1:]) and "," not in rest and body.isascii() and any(c.isdigit() for c in body) and not set(body) - set("0123456789.,eE+-"):
        try:
            return float(body.replace(",", "")) / (100 if t.endswith("%") else 1)
        except ValueError:
            pass
    words = "".join(c if c.isalpha() else " " for c in t).split()
    if any(c.isdigit() for c in t) and (not set(t) - set("0123456789.,-/:() $\u20ac\u00a3") and set(t) & set("-/:($\u20ac\u00a3")
                                       or words and all(w[:3].title() in calendar.month_abbr for w in words)):
        raise Unsupported("a date or money in a text")
    return None


def _num(v):
    if isinstance(v, _Rng):
        if len(v) != 1:
            raise Unsupported("array")
        v = v[0]
    if isinstance(v, XlError):
        raise v
    if v is None:
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, _WHEN):                  # a date cell is its Excel serial number
        return _serial_of(v)
    if isinstance(v, str):
        got = _written(v)
        if got is not None:
            return got
    raise XlError("#VALUE!")


def _yes(v) -> bool:
    """A condition: true, false or a figure."""
    if isinstance(v, str) and v.strip().upper() in ("TRUE", "FALSE"):
        raise Unsupported("a text as a condition")
    return bool(_num(v))


def _flat(args):
    for a in args:
        if isinstance(a, _Rng):
            for v in a:
                yield v, True
        else:
            yield a, False


def _nums(args):
    out = []
    for v, from_range in _flat(args):
        if isinstance(v, XlError):
            raise v
        if isinstance(v, bool) and from_range or isinstance(v, str) and not from_range and _written(v) is not None:
            raise Unsupported("true, false or a text among figures")       # Excel and LibreOffice count them differently
        if not from_range:
            if v is not None:
                out.append(_num(v))
        elif isinstance(v, (int, float)):
            out.append(float(v))
        elif isinstance(v, _WHEN):
            out.append(_serial_of(v))
    return out


def _general(v: float) -> str:
    """A figure as text, 15 digits as Excel and LibreOffice write it."""
    if v == 0:
        return "0"
    if not 1e-9 <= abs(v) < 1e15:
        raise Unsupported("a figure with an exponent as text")
    if f"{v:.12g}" != f"{v:.15g}":
        raise Unsupported("the last digits of a figure as text")   # two ways of working it out end in another 15th digit
    t = f"{v:.{max(0, 14 - math.floor(math.log10(abs(v))))}f}"
    return t.rstrip("0").rstrip(".") if "." in t else t


def _txt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, XlError):
        raise v
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, _WHEN):
        v = _serial_of(v)
    return _general(v) if isinstance(v, (int, float)) else str(v)


def _joined(v) -> str:
    """The text of a value inside a formula: ="Total "&B5. TRUE is 1 in one program and TRUE in the other."""
    if isinstance(v, bool):
        raise Unsupported("true or false as text")
    return _txt(v)


def _round(x, n, mode):
    f = 10 ** int(n)
    x = x * f
    near = 3.5e-15 * abs(x)                            # 33.032 * 10000 is 330319.99999999994
    if mode == "up":
        y = math.copysign(math.ceil(abs(x) - near), x)
    elif mode == "down":
        y = math.copysign(math.floor(abs(x) + near), x)
    else:
        y = math.copysign(math.floor(abs(x) + 0.5 + near), x)
    return y / f


def _each(fn, *xs):
    """fn applied element by element when any of xs is a range (array arithmetic, as in SUMPRODUCT(EXP(B1:F1)*C1:G1)),
    else once. A row or a column goes with every row or column of the other, a one-cell range or a scalar with all of it; shapes that do not
    fit are cut in one program and an error in the other."""
    arrs = [x for x in xs if isinstance(x, _Rng) and len(x) != 1]
    if not arrs:
        return fn(*[x[0] if isinstance(x, _Rng) else x for x in xs])
    dims = [x.dims() for x in arrs]
    rows, cols = max(d[0] for d in dims), max(d[1] for d in dims)
    if any(x.open for x in arrs) or any(d[0] not in (1, rows) or d[1] not in (1, cols) for d in dims):
        raise Unsupported("array")

    def at(x, i, j):
        if not isinstance(x, _Rng) or len(x) == 1:
            return x[0] if isinstance(x, _Rng) else x
        n, m = x.dims()
        return x[(i if n > 1 else 0) * m + (j if m > 1 else 0)]
    out = _Rng()
    out.shape = (rows, cols)
    for i in range(rows):
        for j in range(cols):
            try:
                out.append(fn(*[at(x, i, j) for x in xs]))
            except XlError as e:
                out.append(e)
    return out


def _names(wb) -> dict:
    """Workbook-level defined names that point at one cell or a range: {NAME: "'Sheet'!$B$3"}."""
    out = {}
    try:
        items = list(wb.defined_names.items())
    except AttributeError:                                         # older openpyxl: a list of DefinedName
        items = [(d.name, d) for d in wb.defined_names.definedName]
    for k, dn in items:
        dest = str(getattr(dn, "attr_text", "") or "")
        if "!" in dest and not any(ch in dest for ch in "(,"):
            out[k.upper()] = dest
    for ws in wb.worksheets:                                       # names scoped to one sheet
        for k, dn in getattr(ws, "defined_names", {}).items():
            dest = str(getattr(dn, "attr_text", "") or "")
            if "!" in dest and not any(ch in dest for ch in "(,"):
                out.setdefault(k.upper(), dest)
    return out


def _order(a: str, b: str) -> tuple:
    """Two texts to compare by size: letters, digits and spaces stand in the same order everywhere, other signs do not."""
    a, b = a.lower(), b.lower()
    if a != b and not all(t.replace(" ", "").isalnum() and t.isascii() and " " not in t or not t for t in (a, b)):
        raise Unsupported("the order of texts")
    return a, b


def _near(a: float, b: float) -> bool:
    """The same figure for = and <: 0.1+0.2 is 0.3 in a spreadsheet."""
    return a == b or abs(a - b) <= 3.5e-15 * max(abs(a), abs(b))


def _cmp(op, a, b):
    if isinstance(a, XlError):
        raise a
    if isinstance(b, XlError):
        raise b
    if isinstance(a, bool) != isinstance(b, bool) and a is not None and b is not None:
        raise Unsupported("true or false against a figure or a text")
    a, b = ("" if x is None and isinstance(y, str) else _serial_of(x) if isinstance(x, _WHEN) else x for x, y in ((a, b), (b, a)))
    if isinstance(a, str) and isinstance(b, str):
        a, b = (a.lower(), b.lower()) if op in ("=", "<>") else _order(a, b)
    elif isinstance(a, str) != isinstance(b, str):
        a, b = (1, 0) if isinstance(a, str) else (0, 1)
    else:
        a, b = (a or 0), (b or 0)
        b = a if _near(a, b) else b
    return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


def _plus(x: float, y: float) -> float:
    """A sum that comes out at nothing but the rounding of its parts is 0."""
    z = x + y
    return 0.0 if z and abs(z) <= 3.5e-15 * abs(x) else z


def _arith(op, a, b):
    x, y = _num(a), _num(b)
    if op == "+":
        return _plus(x, y)
    if op == "-":
        return _plus(x, -y)
    if op == "*":
        return x * y
    if op == "/":
        if y == 0:
            raise XlError("#DIV/0!")
        return x / y
    if x == 0 and y == 0:
        raise Unsupported("0^0")                                   # 1 in one program, an error in the other
    try:
        r = x ** y
    except (OverflowError, ZeroDivisionError):
        raise XlError("#NUM!") from None
    if isinstance(r, complex):
        raise Unsupported("a root of a negative figure")           # an error in Excel, a figure in LibreOffice when the root is odd
    return r


def _text_fmt(v, fmt: str) -> str:
    """TEXT(value, format) for the plain number formats models use: 0, 0.0, 000, #,##0.00, 0.0%, 0.0x, $0, #,##0;(#,##0). Dates and the rest are not
    known here."""
    if isinstance(v, bool):
        raise Unsupported("true or false as text")
    if isinstance(v, str):
        got = _written(v)
        if got is None:
            return v
        v = got
    x = _num(v)
    parts = fmt.split(";")
    if fmt.lower() == "general" or fmt == "@":
        return _general(x)
    part = parts[1] if len(parts) == 2 and x < 0 else parts[0]
    m = re.fullmatch(r'((?:"[^"]*"|[()$\u20ac\u00a3+ -])*)(#,##)?(0+)(?:\.(0+))?(%?)((?:"[^"]*"|[()x\u20ac\u00a3 ])*)', part)
    if not m or len(parts) > 2:
        raise Unsupported("format")
    nd = len(m.group(4) or "")
    if abs(x) * 10 ** nd >= 1e13:
        raise Unsupported("the last digits of a figure as text")
    x = _round(x * (100 if m.group(5) else 1), nd, "")
    whole, _, rest = f"{abs(x):.{nd}f}".partition(".")
    whole = whole.zfill(len(m.group(3)))
    if m.group(2):
        whole = f"{int(whole):,}" if len(m.group(3)) == 1 else whole
        if len(m.group(3)) > 1:
            raise Unsupported("format")
    sign = "-" if x < 0 and part is parts[0] else ""
    if x == 0 and v and _num(v) < 0:
        raise Unsupported("a figure that rounds to -0")
    return f"{sign}{m.group(1)}{whole}{'.' + rest if nd else ''}{m.group(5)}{m.group(6)}".replace('"', "")


def _wild(pattern: str):
    """A criterion or a look-up text with * and ? as a test of a whole text; ~ before one of them, or before another ~, takes it as it is."""
    out, k = [], 0
    while k < len(pattern):
        c = pattern[k]
        if c == "~":
            if pattern[k + 1:k + 2] not in ("*", "?", "~"):
                raise Unsupported("a ~ before no sign")
            k += 1
            c = re.escape(pattern[k])
        else:
            c = {"*": ".*", "?": "."}.get(c) or re.escape(c)
        out.append(c)
        k += 1
    return re.compile("".join(out), re.I | re.S).fullmatch


def _crit(c):
    """COUNTIF/SUMIF criteria ("ERROR", ">0", "<>OK", "BBB*", 5) as a test on one value."""
    if isinstance(c, _Rng) or isinstance(c, bool):
        raise Unsupported("criterion")
    if isinstance(c, XlError):
        raise c
    given = isinstance(c, str)
    op, val = "=", 0.0 if c is None else c if isinstance(c, str) else _num(c)
    if isinstance(val, str):
        op = next((o for o in ("<=", ">=", "<>", "<", ">", "=") if val.startswith(o)), "")
        val = val[len(op):]
        if op in ("=", "<>") and not val:                          # "=": really empty; "<>": anything in it
            return lambda v: (v is None) == (op == "=")
        if not op and not val:
            return lambda v: v is None or v == ""
        op = op or "="
        number = _written(val)
        val = val if number is None else number
        if isinstance(val, str) and val.upper() in ("TRUE", "FALSE"):
            raise Unsupported("criterion")
    hit = _wild(val) if isinstance(val, str) and op in ("=", "<>") and set(val) & set("*?~") else None

    def test(v):
        if isinstance(v, bool):
            if hit or not isinstance(val, str):
                raise Unsupported("true or false against a figure")
            return op == "<>"
        if isinstance(v, _WHEN):
            v = _serial_of(v)
        if isinstance(v, XlError):
            same = isinstance(val, str) and v.code.lower() == val.lower()
            return same if op == "=" else op == "<>" and not same
        if isinstance(val, str):
            if hit and isinstance(v, (int, float)) and hit(_general(v)):
                raise Unsupported("a figure among texts")          # LibreOffice reads 5 as a text here, Excel does not
            if hit:
                return (isinstance(v, str) and hit(v) is not None) == (op == "=")
            if op in ("=", "<>"):
                return (isinstance(v, str) and v.lower() == val.lower()) == (op == "=")
            return isinstance(v, str) and _cmp(op, v, val)
        if isinstance(v, str) and op in ("=", "<>") and any(ch.isdigit() for ch in v):            # a text that holds the figure counts as it
            try:
                number = _written(v)
            except Unsupported:
                number = None
            if number is not None and _near(number, val) and not given:
                raise Unsupported("a text that holds a figure")
            return (number is not None and _near(number, val)) == (op == "=")
        if not isinstance(v, (int, float)):
            return op == "<>"
        return _cmp(op, float(v), val)
    return test


def _matching(pairs: list) -> tuple:
    """(the rows where every criterion holds, how many rows, the shape); pairs: criteria range, criterion, ..."""
    if not pairs or len(pairs) % 2:
        raise XlError("#VALUE!")
    ranges, tests = [x if isinstance(x, _Rng) else _Rng([x]) for x in pairs[::2]], [_crit(x) for x in pairs[1::2]]
    _pad(ranges)
    if len({x.dims() for x in ranges}) != 1:
        raise XlError("#VALUE!")
    return [k for k in range(len(ranges[0])) if all(t(x[k]) for x, t in zip(ranges, tests))], ranges[0], all(t(None) for t in tests) and ranges[0].open


def _pad(ranges: list) -> None:
    """Whole columns of different sheets hold as many cells as the longest of them; below that all are empty."""
    if all(x.open for x in ranges) and len({x.dims()[1] for x in ranges}) == 1:
        rows, cols = max(x.dims()[0] for x in ranges), ranges[0].dims()[1]
        for k, x in enumerate(ranges):
            ranges[k] = y = _Rng([*x, *[None] * (rows * cols - len(x))])
            y.shape, y.open = (rows, cols), True


def _chosen(vals, pairs: list, one: bool) -> list:
    """The figures of vals in the rows that meet the criteria. one: SUMIF, where a range of another shape is moved to fit, which is not known here."""
    vals = vals if isinstance(vals, _Rng) else _Rng([vals])
    hits, like, _ = _matching(pairs)
    if vals.open and like.open:
        if vals.dims()[1] != like.dims()[1]:
            raise Unsupported("ranges of different shapes")
        vals = _Rng([*vals, *[None] * max(0, len(like) - len(vals))])
    elif vals.dims() != like.dims():
        if one or like.open or vals.open:
            raise Unsupported("ranges of different shapes")
        raise XlError("#VALUE!")
    return _nums([_Rng(vals[k] for k in hits)])


class Calc:
    """fresh=True ignores the results a workbook stored (for what-if runs: an input changed with set() must reach
    every formula that depends on it)."""
    def __init__(self, wb_f, wb_v, fresh: bool = False):
        self.wf, self.wv, self.fresh = wb_f, wb_v, fresh
        self.over: dict = {}
        self.memo: dict = {}
        self.stack: set = set()
        self.names = _names(wb_f)
        self.at: list = []                                         # the cells being worked out, innermost last (ROW())
        self.wide = 0                                              # inside SUMPRODUCT or an array formula, where ranges are worked through cell by cell

    # ---- cells
    def cell(self, sheet: str, addr: str):
        if sheet not in self.wf.sheetnames:
            raise XlError("#REF!")
        key = (sheet, addr)
        if key in self.memo:
            return self.memo[key]
        raw = self.over[key] if key in self.over else self.wf[sheet][addr].value
        wide, self.wide = self.wide, int(hasattr(raw, "text"))
        raw = getattr(raw, "text", raw)
        if isinstance(raw, str) and raw.startswith("="):
            cached = None if self.fresh else self.wv[sheet][addr].value
            if cached is not None:
                val = cached
            else:
                if key in self.stack:
                    raise Unsupported("circular")
                self.stack.add(key)
                self.at.append(key)
                try:
                    val = self.run(raw[1:], sheet)
                    val = 0.0 if val is None else val                # a link to an empty cell
                except XlError as e:
                    val = e
                finally:
                    self.wide = wide
                    self.stack.discard(key)
                    self.at.pop()
        else:
            val = raw
        self.wide = wide
        self.memo[key] = val
        return val

    def set(self, sheet: str, addr: str, value) -> None:
        """Hold one input at a value for the next reads (a what-if); every worked-out result is forgotten."""
        self.over[(sheet, addr.replace("$", ""))] = value
        self.memo.clear()

    def reset(self) -> None:
        self.over.clear()
        self.memo.clear()

    def name(self, name: str):
        """The value of a one-cell defined name; KeyError when the workbook has no such name."""
        sh, rng = _split_ref(self.names[name.upper()], "")
        return self.cell(sh, rng.split(":")[0])

    def where(self, name: str) -> tuple[str, str]:
        sh, rng = _split_ref(self.names[name.upper()], "")
        return sh, rng.split(":")[0]

    def run(self, formula: str, sheet: str):
        self.toks, self.i, self.sheet = _tokens(formula), 0, sheet
        v = self._expr()
        if self.i != len(self.toks):
            raise Unsupported("trailing")
        return self._scalar(v)

    # ---- parser (state is swapped around nested cell evaluation)
    def _peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def _eat(self, val=None):
        t = self._peek()
        if val is not None and t[1] != val:
            raise Unsupported(f"expected {val}")
        self.i += 1
        return t

    def _sub(self, formula, sheet):
        keep = (self.toks, self.i, self.sheet)
        try:
            return self.run(formula, sheet)
        finally:
            self.toks, self.i, self.sheet = keep

    def _cells_of(self, fn, *xs):
        """Arithmetic on ranges: cell by cell where a formula works that way, elsewhere each program does its own thing with it."""
        out = _each(fn, *xs)
        if isinstance(out, _Rng) and len(out) != 1 and not self.wide:
            raise Unsupported("array")
        return out

    def _expr(self):                                   # comparison
        a = self._concat()
        while self._peek()[1] in ("=", "<>", "<", ">", "<=", ">="):
            op = self._eat()[1]
            b = self._concat()
            a = self._cells_of(lambda x, y, o=op: _cmp(o, x, y), a, b)
        return a

    def _concat(self):
        a = self._add()
        while self._peek()[1] == "&":
            self._eat()
            b = self._add()
            a = self._cells_of(lambda x, y: _joined(x) + _joined(y), a, b)
        return a

    def _add(self):
        a = self._mul()
        while self._peek()[1] in ("+", "-"):
            op = self._eat()[1]
            b = self._mul()
            a = self._cells_of(lambda x, y, o=op: _arith(o, x, y), a, b)
        return a

    def _mul(self):
        a = self._pow()
        while self._peek()[1] in ("*", "/"):
            op = self._eat()[1]
            b = self._pow()
            a = self._cells_of(lambda x, y, o=op: _arith(o, x, y), a, b)
        return a

    def _pow(self):
        a = self._unary()
        while self._peek()[1] == "^":
            self._eat()
            b = self._unary()
            a = self._cells_of(lambda x, y: _arith("^", x, y), a, b)
        return a

    def _unary(self):
        if self._peek()[1] in ("-", "+"):
            op = self._eat()[1]
            return self._cells_of(lambda x, o=op: -_num(x) if o == "-" else _num(x), self._unary())
        return self._postfix()

    def _postfix(self):
        a = self._atom()
        while self._peek()[1] == "%":
            self._eat()
            a = self._cells_of(lambda x: _num(x) / 100, a)
        return a

    @staticmethod
    def _scalar(v):
        if isinstance(v, _Rng):
            if len(v) != 1:
                raise Unsupported("array")
            v = v[0]
        if isinstance(v, XlError):
            raise v
        return v

    def _atom(self):
        kind, val = self._peek()
        if kind is None:
            raise Unsupported("end")
        if kind == "num":
            self._eat()
            return float(val)
        if kind == "str":
            self._eat()
            return val[1:-1].replace('""', '"')
        if kind == "bool":
            self._eat()
            return val.upper() == "TRUE"
        if kind == "ident":                                        # a defined name (dcf_wacc, diluted_shares)
            self._eat()
            dest = self.names.get(val.upper())
            if not dest:
                raise XlError("#NAME?")
            val, kind = dest, "ref"
            sh, rng = _split_ref(val, self.sheet)
            return self._ref_values(sh, rng)
        if kind == "ref":
            self._eat()
            sh, rng = _split_ref(val, self.sheet)
            return self._ref_values(sh, rng)
        if kind == "name":
            return self._call(self._eat()[1].upper().removeprefix("_XLFN."))
        if val == "(":
            self._eat()
            v = self._expr()
            self._eat(")")
            return v
        raise Unsupported(val)

    def _ref_values(self, sh, rng):
        if True:
            grid = _cells(rng)
            here = (self.toks, self.i, self.sheet)
            try:
                vals = [self.cell(sh, a) for row in grid for a in row]
            finally:
                self.toks, self.i, self.sheet = here
            if ":" in rng:
                out = _Rng(_serial_of(v) if isinstance(v, _WHEN) else v for v in vals)
                out.shape = (len(grid), len(grid[0]) if grid else 0)
                return out
            v = vals[0]
            if isinstance(v, XlError):
                raise v
            return v

    def _call(self, name: str):
        self._eat("(")
        if name in ("IF", "IFERROR", "IFNA"):                      # lazy: only the branch that is taken
            return self._lazy(name)
        if name in ("ROW", "COLUMN"):
            return self._rowcol(name)
        if name in ("ISERROR", "ISERR", "ISNA"):
            return self._iserror(name)
        args = []
        self.wide += name == "SUMPRODUCT"
        try:
            self._args(name, args)
        finally:
            self.wide -= name == "SUMPRODUCT"
        out = self._func(name, args)
        if isinstance(out, _Rng) and len(out) != 1 and not self.wide and name not in ("INDEX", "CHOOSE"):
            raise Unsupported("array")
        return out

    def _args(self, name, args):
        if self._peek()[1] != ")":
            while True:
                one_ref = (name in _AGG and self._peek()[0] == "ref" and ":" not in self._peek()[1]
                           and self.toks[self.i + 1][1] in (",", ")"))
                keep = self.i
                try:
                    a = None if self._peek()[1] in (",", ")") else self._expr()
                except XlError as e:
                    if name not in _TAKES_ERRORS:
                        raise
                    self.i, a = keep, e
                    self._skip_arg()
                if name in _SKIPS and isinstance(a, str) and not one_ref and self.toks[keep][0] != "str":
                    raise Unsupported("a text handed on by a function")      # skipped in one program, an error in the other
                args.append(_Rng([a]) if one_ref and not isinstance(a, _Rng) else a)   # a text cell given by reference is skipped, as in Excel
                if self._peek()[1] == ",":
                    self._eat()
                    continue
                break
        self._eat(")")

    def _rowcol(self, name):
        k, v = self._peek()
        if v == ")":
            if not self.at:
                raise Unsupported(name)
            addr = self.at[-1][1]
        elif k in ("ref", "ident"):
            self._eat()
            dest = self.names.get(v.upper()) if k == "ident" else v
            if not dest:
                raise XlError("#NAME?")
            addr = _split_ref(dest, self.sheet)[1].split(":")[0]
        else:
            raise Unsupported(name)
        self._eat(")")
        m = re.fullmatch(r"([A-Za-z]+)(\d+)", addr)
        if not m:
            raise Unsupported(name)
        return float(int(m[2]) if name == "ROW" else _col(m[1]))

    def _iserror(self, name):
        keep = self.i
        try:
            v = self._expr()
        except XlError as e:
            self.i = keep
            self._skip_arg()
            self._eat(")")
            return name == "ISERROR" or (e.code == "#N/A") == (name == "ISNA")
        self._eat(")")
        test = (lambda x: isinstance(x, XlError) and (name != "ISNA" or x.code == "#N/A")) if name != "ISERR" else \
            (lambda x: isinstance(x, XlError) and x.code != "#N/A")
        return _each(test, v) if isinstance(v, _Rng) and len(v) != 1 else test(v[0] if isinstance(v, _Rng) else v)

    def _skip_arg(self):
        depth = 0
        while True:
            k, v = self._peek()
            if k is None:
                raise Unsupported("end")
            if v == "(":
                depth += 1
            elif v == ")":
                if depth == 0:
                    return
                depth -= 1
            elif v == "," and depth == 0:
                return
            self.i += 1

    def _lazy(self, name):
        if name == "IF":
            cond = self._scalar(self._expr())
            c = _yes(cond)
            vals = []
            for k in (0, 1):
                if self._peek()[1] != ",":
                    vals.append(0.0 if k == 0 else False)
                    continue
                self._eat()
                if self._peek()[1] in (",", ")"):
                    vals.append(0.0 if k == 0 else False)
                elif (k == 0) == c:
                    vals.append(self._scalar(self._expr()))
                else:
                    self._skip_arg()
                    vals.append(None)
            self._eat(")")
            return vals[0] if c else vals[1]
        keep = self.i                                             # IFERROR / IFNA(value, fallback)
        try:
            res, bad = self._scalar(self._expr()), False
        except XlError as e:
            if name == "IFNA" and e.code != "#N/A":
                raise
            res, bad = None, True
            self.i = keep
            self._skip_arg()
        if self._peek()[1] != ",":
            raise Unsupported("args")
        self._eat()
        fallback = self._scalar(self._expr()) if bad else None
        if not bad:
            self._skip_arg()
        self._eat(")")
        return fallback if bad else res

    def _func(self, name, a):
        n = len(a)
        s = self._scalar
        try:
            return self._known(name, a, n, s)
        except TypeError:
            raise Unsupported(f"{name} with {n} parts") from None

    def _known(self, name, a, n, s):
        if name == "SUM":
            return math.fsum(_nums(a))
        if name in ("AVERAGE", "MEDIAN", "MIN", "MAX"):
            v = _nums(a)
            if not v:
                if name in ("MIN", "MAX"):
                    return 0.0
                raise XlError("#DIV/0!" if name == "AVERAGE" else "#NUM!")
            return {"AVERAGE": lambda: sum(v) / len(v), "MEDIAN": lambda: statistics.median(v), "MIN": lambda: min(v),
                    "MAX": lambda: max(v)}[name]()
        if name == "COUNT":
            if any(isinstance(v, bool) and r for v, r in _flat(a)):
                raise Unsupported("true or false among figures")
            return float(sum(1 for v, r in _flat(a) if isinstance(v, (int, float, *_WHEN)) or not r and isinstance(v, str) and _written(v) is not None))
        if name == "COUNTA":
            return float(sum(1 for v, r in _flat(a) if v is not None))
        if name == "ABS":
            return _each(lambda x: abs(_num(x)), a[0])
        if name in ("ROUND", "ROUNDUP", "ROUNDDOWN"):
            mode = {"ROUND": "", "ROUNDUP": "up", "ROUNDDOWN": "down"}[name]
            return _each(lambda x, k: _round(_num(x), _num(k), mode), a[0], a[1] if n > 1 else 0.0)
        if name == "SQRT":
            def root(x):
                x = _num(x)
                if x < 0:
                    raise XlError("#NUM!")
                return math.sqrt(x)
            return _each(root, a[0])
        if name == "POWER":
            return _each(lambda x, y: _arith("^", x, y), a[0], a[1])
        if name == "MOD":
            def rest(x, d):
                x, d = _num(x), _num(d)
                if d == 0:
                    raise XlError("#DIV/0!")
                z = x % d
                if z and min(abs(z), abs(d - z)) < 1e-9 * abs(d):
                    raise Unsupported("a remainder of nothing but rounding")
                return z
            return _each(rest, a[0], a[1])
        if name in ("AND", "OR", "XOR"):
            got = []
            for v, from_range in _flat(a):
                if isinstance(v, XlError):
                    raise v
                if isinstance(v, str) and not from_range:
                    raise Unsupported("a text as a condition")
                if v is not None and not isinstance(v, str):
                    got.append(_yes(v))
            if not got:
                raise XlError("#VALUE!")
            return all(got) if name == "AND" else any(got) if name == "OR" else sum(got) % 2 == 1
        if name == "NOT":
            return not _yes(s(a[0]))
        if name == "LEN":
            return _each(lambda t: float(len(_joined(t))), a[0])
        if name in ("UPPER", "LOWER", "TRIM"):
            return _each({"UPPER": lambda t: _joined(t).upper(), "LOWER": lambda t: _joined(t).lower(), "TRIM": lambda t: " ".join(x for x in _joined(t).split(" ") if x)}[name], a[0])
        if name in ("LEFT", "RIGHT", "MID"):
            def part(t, *k):
                t, k = _joined(t), [int(_num(x)) for x in k]
                if any(x < 0 for x in k) or name == "MID" and k[0] < 1:
                    raise XlError("#VALUE!")
                size = (k or [1])[-1]
                return t[k[0] - 1:k[0] - 1 + size] if name == "MID" else t[:size] if name == "LEFT" else t[max(0, len(t) - size):]
            if n < 3 and name == "MID" or n > 3 - (name != "MID"):
                raise Unsupported(name)
            return _each(part, *a)
        if name in ("CONCATENATE", "CONCAT"):
            if name == "CONCATENATE" and any(isinstance(x, _Rng) and len(x) != 1 for x in a):
                raise Unsupported("array")
            return "".join(_joined(v) for v, _ in _flat(a))
        if name == "SUMPRODUCT":
            cols = [x if isinstance(x, _Rng) else _Rng([x]) for x in a]
            _pad(cols)
            if any(isinstance(v, bool) for c in cols for v in c):
                raise Unsupported("true or false among figures")
            if len({c.dims() for c in cols}) != 1:
                raise XlError("#VALUE!")
            for v in (v for c in cols for v in c if isinstance(v, XlError)):
                if n > 1:
                    raise Unsupported("an error beside a text")     # an error in Excel, nothing in LibreOffice
                raise v
            return math.fsum(math.prod(_num(v) if isinstance(v, (int, float, *_WHEN)) else 0.0 for v in t) for t in zip(*cols))
        if name in ("EXP", "LN", "LOG10", "LOG"):
            def f(x, b=None):
                x = _num(x)
                if name == "EXP":
                    try:
                        return math.exp(x)
                    except OverflowError:
                        raise XlError("#NUM!") from None
                b = 10.0 if b is None else _num(b)
                if x <= 0 or b <= 0:
                    raise XlError("#NUM!")
                if b == 1:
                    raise XlError("#DIV/0!")
                return math.log(x) if name == "LN" else math.log10(x) if b == 10 else math.log(x, b)
            return _each(f, *a[:2]) if n > 1 else _each(f, a[0])
        if name == "N":
            v = s(a[0])
            return _num(v) if not isinstance(v, str) else 0.0
        if name in ("ISNUMBER", "ISTEXT", "ISBLANK"):
            def kind(v):
                if name == "ISNUMBER" and isinstance(v, bool):
                    raise Unsupported("is true a figure")
                return isinstance(v, (int, float, *_WHEN)) if name == "ISNUMBER" else isinstance(v, str) if name == "ISTEXT" else v is None
            return _each(kind, a[0])
        if name in ("COUNTIF", "SUMIF", "AVERAGEIF", "COUNTIFS", "SUMIFS", "AVERAGEIFS", "MAXIFS", "MINIFS"):
            if name in ("COUNTIF", "COUNTIFS"):
                if name == "COUNTIF" and n != 2:
                    raise Unsupported(name)
                if n > 2 and any(_crit(c)(None) and isinstance(x, _Rng) and x[-1] is None for x, c in zip(a[::2], a[1::2])):
                    raise Unsupported("empty cells at the end of a range")      # LibreOffice leaves them out when there is a second criterion
                hits, _, endless = _matching(a)
                if endless:
                    raise Unsupported("the empty cells of a whole column")
                return float(len(hits))
            one = name in ("SUMIF", "AVERAGEIF")
            if one and n not in (2, 3):
                raise Unsupported(name)
            got = _chosen(a[2] if n == 3 else a[0], a[:2], True) if one else _chosen(a[0], a[1:], False)
            if name in ("AVERAGEIF", "AVERAGEIFS") and not got:
                raise XlError("#DIV/0!")
            return math.fsum(got) / (len(got) if name.startswith("AVERAGE") else 1) if name[:3] in ("SUM", "AVE") else (max if name == "MAXIFS" else min)(got, default=0.0)
        if name in ("CHOOSE", "IFS", "SWITCH"):
            return self._pick(name, a, n, s)
        if name in ("ROWS", "COLUMNS"):
            r, c = a[0].dims() if isinstance(a[0], _Rng) else (1, 1)
            if name == "ROWS" and isinstance(a[0], _Rng) and a[0].open:
                raise Unsupported("the rows of a whole column")
            return float(r if name == "ROWS" else c)
        if name == "INDEX":
            rng = a[0] if isinstance(a[0], _Rng) else _Rng([a[0]])
            rows, cols = rng.dims()
            i = int(_num(s(a[1]))) if n > 1 else 1
            j = int(_num(s(a[2]))) if n > 2 else 1 if cols == 1 or rows == 1 else None
            if n > 3:
                raise Unsupported(name)
            if n == 2 and rows == 1 and not rng.open:              # INDEX(row range, k): the k-th column
                i, j = 1, i
            if j is None or i < 0 or j < 0 or j > cols or i > rows and not rng.open:
                raise XlError("#REF!")
            if i > rows:
                return None
            if not i or not j:                                     # 0: the whole row or column
                got = _Rng(rng[p * cols + q] for p in range(rows) if i in (0, p + 1) for q in range(cols) if j in (0, q + 1))
                got.shape = (1 if i else rows, 1 if j else cols)
                return got
            return s(rng[(i - 1) * cols + (j - 1)])
        if name == "MATCH":
            rng = a[1] if isinstance(a[1], _Rng) else _Rng([a[1]])
            if min(rng.dims()) != 1:
                raise XlError("#N/A")
            how = _num(s(a[2])) if n > 2 else 1
            return float(_find(rng, s(a[0]), (how > 0) - (how < 0)) + 1)
        if name == "TEXT":
            return _each(lambda v, f: _text_fmt(v, _txt(f)), a[0], a[1])
        if name == "SIGN":
            return _each(lambda x: float((_num(x) > 0) - (_num(x) < 0)), a[0])
        if name in ("TRUE", "FALSE"):
            return name == "TRUE"
        if name == "PRODUCT":
            return math.prod(v) if (v := _nums(a)) else 0.0
        if name == "INT":
            def whole(x):
                x = _num(x)
                if x != round(x) and abs(x - round(x)) < 1e-9 * max(1.0, abs(x)):
                    raise Unsupported("a whole figure but for its rounding")
                return float(math.floor(x))
            return _each(whole, a[0])
        if name == "NA":
            raise XlError("#N/A")
        name = name.removeprefix("_XLFN.")
        fn = _MORE.get(name)
        if fn is None:
            raise Unsupported(name)
        try:
            if name in _BY_CELL:
                return _each(fn, *a)
            return fn(*[x if isinstance(x, _Rng) else s(x) for x in a])
        except (ZeroDivisionError, OverflowError, ValueError):
            raise XlError("#NUM!") from None

    def _pick(self, name, a, n, s):
        """One of several values; an error in one that is not taken does no harm."""
        if name == "CHOOSE":
            k = int(_num(s(a[0])))
            if k < 1 or k >= n:
                raise XlError("#VALUE!")
            got = a[k]
        elif name == "IFS":
            got = next((a[k + 1] for k in range(0, n - 1, 2) if _yes(s(a[k]))), XlError("#N/A"))
        else:
            v = s(a[0])
            if v is None:
                raise Unsupported("an empty cell looked up")
            got = next((a[k + 1] for k in range(1, n - 1, 2) if _cmp("=", v, s(a[k]))), a[-1] if n % 2 == 0 else XlError("#N/A"))
        if isinstance(got, XlError):
            raise got
        return got


# ---- the time value of money, dates and look-ups that a finance workbook uses
def _day(v) -> _dt.datetime:
    if _num(v) < 61:
        raise Unsupported("a day before March 1900")               # where the two programs count one day apart
    return _dt.datetime(1899, 12, 30) + _dt.timedelta(days=_num(v))


def _serial(d) -> float:
    return float((_dt.datetime(d.year, d.month, d.day) - _dt.datetime(1899, 12, 30)).days)


def _month(v, k, end=False) -> float:
    d = _day(v)
    m = d.year * 12 + d.month - 1 + int(_num(k)) + (1 if end else 0)
    if end:
        return _serial(_dt.datetime(m // 12, m % 12 + 1, 1)) - 1
    last = (_dt.datetime((m + 1) // 12, (m + 1) % 12 + 1, 1) - _dt.timedelta(days=1)).day
    return _serial(_dt.datetime(m // 12, m % 12 + 1, min(d.day, last)))


def _root(f) -> float:
    """The rate at which f is zero, the one nearest 10%, as Excel finds from its first guess."""
    grid = [-0.99, -0.9, -0.75, -0.5, -0.3, -0.2, -0.1, -0.05, 0.0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5, 0.75, 1, 1.5, 2.5, 5, 10, 100]
    spans = [(a, b) for a, b in zip(grid, grid[1:]) if f(a) == 0 or f(a) * f(b) < 0]
    if not spans:
        raise XlError("#NUM!")
    lo, hi = min(spans, key=lambda s: abs((s[0] + s[1]) / 2 - 0.1))
    if f(lo) == 0:
        return lo
    for _ in range(90):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(lo) * f(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


def _solved(f, guess) -> float:
    """The rate at which f is zero, when a search from the first guess, as a spreadsheet does it, ends there too: with several rates, or one far
    away, each program says something else."""
    x = 0.1 if guess is None else _num(guess)
    r = _root(f)
    for _ in range(20):
        if x <= -1:
            break
        step = f(x) / ((f(x + 1e-6) - f(x - 1e-6)) / 2e-6 or math.inf)
        x -= step
        if abs(step) < 1e-9:
            if abs(x - r) < 1e-6:
                return r
            break
    raise Unsupported("a rate that is hard to find")


def _irr(flows, guess=None) -> float:
    if isinstance(flows, _Rng) and min(flows.dims()) != 1:
        raise Unsupported("the flows of a table")
    v = _nums([flows])
    if not (any(x > 0 for x in v) and any(x < 0 for x in v)):
        raise XlError("#NUM!")
    return _solved(lambda r: sum(x / (1 + r) ** t for t, x in enumerate(v)), guess)


def _dated(flows, dates) -> list:
    flows, dates = (x if isinstance(x, _Rng) else _Rng([x]) for x in (flows, dates))
    if len(flows) != len(dates):
        raise XlError("#NUM!")
    if any(x is None or isinstance(x, (str, bool)) for x in [*flows, *dates]):
        raise Unsupported("a gap among the flows or dates")
    d = [math.floor(_num(x)) for x in dates]
    if min(d) < d[0]:
        raise XlError("#NUM!")
    return [(_num(x), (t - d[0]) / 365) for x, t in zip(flows, d)]


def _xnpv(rate, flows, dates) -> float:
    rate = _num(rate)
    if rate < 0:
        raise Unsupported("a negative rate")
    return sum(x / (1 + rate) ** t for x, t in _dated(flows, dates))


def _xirr(flows, dates, guess=None) -> float:
    v = _dated(flows, dates)
    if not (any(x > 0 for x, _ in v) and any(x < 0 for x, _ in v)):
        raise XlError("#NUM!")
    return _solved(lambda r: sum(x / (1 + r) ** t for x, t in v), guess)


def _pmt(rate, n, pv, fv=0.0, due=0.0) -> float:
    r, n, pv, fv = _num(rate), _num(n), _num(pv), _num(fv)
    if r == 0:
        return -(pv + fv) / n
    k = (1 + r) ** n
    return -(pv * k + fv) * r / ((k - 1) * (1 + r * _num(due)))


def _fv(rate, n, pmt, pv=0.0, due=0.0) -> float:
    r, n, pmt, pv = _num(rate), _num(n), _num(pmt), _num(pv)
    k = (1 + r) ** n
    return -(pv * k + (pmt * (1 + r * _num(due)) * (k - 1) / r if r else pmt * n))


def _pv(rate, n, pmt, fv=0.0, due=0.0) -> float:
    r, n, pmt, fv = _num(rate), _num(n), _num(pmt), _num(fv)
    k = (1 + r) ** n
    return -(fv + (pmt * (1 + r * _num(due)) * (k - 1) / r if r else pmt * n)) / k


def _ipmt(rate, per, n, pv, fv=0.0, due=0.0) -> float:
    k, r = _num(per), _num(rate)
    if not 1 <= k <= _num(n):
        raise XlError("#NUM!")
    pay = _pmt(rate, n, pv, fv, due)
    if _num(due):
        return 0.0 if k == 1 else (_fv(rate, k - 2, pay, pv, 1.0) - pay) * r
    return _fv(rate, k - 1, pay, pv) * r


def _days360(a, b) -> float:
    a, b = _day(a), _day(b)
    last = lambda d: d.month == 2 and (d + _dt.timedelta(days=1)).month == 3
    if last(a) and last(b):
        raise Unsupported("the end of February twice")
    one = 30 if a.day == 31 or last(a) else a.day
    two = 30 if b.day == 31 and one == 30 else b.day
    return float((b.year - a.year) * 360 + (b.month - a.month) * 30 + two - one)


def _date(y, m, d) -> float:
    y, m, d = (math.floor(_num(x)) for x in (y, m, d))
    if y < 1901:
        raise Unsupported("a year before 1901")
    return _serial(_dt.datetime(y + (m - 1) // 12, (m - 1) % 12 + 1, 1)) + d - 1


def _find(rng, key, how: int = 0, wild: bool = True) -> int:
    """Where key stands in a row or column. how 0: exactly; 1: the last one that is not above it, in a list that rises; -1: the last one that is not
    below it, in a list that falls. In a list out of order the answer depends on how a program searches, so none is given."""
    if key is None:
        raise Unsupported("an empty cell looked up")
    if isinstance(key, _WHEN):
        key = _serial_of(key)
    text = isinstance(key, str)
    if isinstance(key, bool) or any(isinstance(v, bool) for v in rng):
        raise Unsupported("true or false looked up")
    vals = [_serial_of(v) if isinstance(v, _WHEN) else v for v in rng]
    if how == 0:
        number = _written(key) if text and any(c.isdigit() for c in key) else key
        hit = _wild(key) if text and wild and set(key) & set("*?~") else None
        for k, v in enumerate(vals):
            if isinstance(v, XlError) or v is None:
                continue
            if hit and isinstance(v, (int, float)):
                raise Unsupported("a figure among texts")
            if isinstance(v, str) != text:
                other = _written(v) if isinstance(v, str) and any(c.isdigit() for c in v) else v if not isinstance(v, str) else None
                if other is not None and number is not None and not isinstance(number, str) and _near(other, number):
                    raise Unsupported("a figure looked up among texts")
            elif text and (hit(v) if hit else v.lower() == key.lower()):
                return k
            elif not text and _near(v, key):
                if v != key:
                    raise Unsupported("a figure that is the same but for its rounding")
                return k
        raise XlError("#N/A")
    while vals and vals[-1] is None:
        vals.pop()
    if any(v is None or isinstance(v, XlError) or isinstance(v, str) != text for v in vals) or any(
            _cmp("<" if how > 0 else ">", b, a) for a, b in zip(vals, vals[1:])):
        raise Unsupported("a list out of order")
    best = [k for k, v in enumerate(vals) if _cmp("<=" if how > 0 else ">=", v, key)]
    if not best:
        raise XlError("#N/A")
    if how < 0 and vals.count(vals[best[-1]]) > 1:
        raise Unsupported("a figure that stands twice")
    return best[-1]


def _vlookup(key, rng, col, near=True, down=True):
    if not isinstance(rng, _Rng):
        rng = _Rng([rng])
    rows, cols = rng.dims()
    j = int(_num(col)) - 1
    if j < 0:
        raise XlError("#VALUE!")
    if j >= (cols if down else rows):
        raise XlError("#REF!")
    k = _find([rng[i * cols] for i in range(rows)] if down else list(rng[:cols]), key, 1 if _yes(near) else 0)
    v = rng[k * cols + j] if down else rng[j * cols + k]
    if isinstance(v, XlError):
        raise v
    return v


def _xlookup(key, look, back, none=None, how=None, search=None):
    look, back = (x if isinstance(x, _Rng) else _Rng([x]) for x in (look, back))
    if _num(how) or _num(1.0 if search is None else search) != 1 or min(look.dims()) != 1:
        raise Unsupported("this way of looking up")
    ranges = [look, back]
    _pad(ranges)
    look, back = ranges
    if look.dims() != back.dims():
        if len(look) == len(back) or not {*look.dims()} & {*back.dims()} - {1}:
            raise XlError("#VALUE!")
        raise Unsupported("a whole row or column looked up")
    try:
        v = back[_find(look, key, 0, False)]
    except XlError:
        if none is None:
            raise
        return none
    if isinstance(v, XlError):
        raise v
    return v


def _nth(rng, k, big: bool) -> float:
    v, k = sorted(_nums([rng]), reverse=big), _num(k)
    if not 1 <= k <= len(v):
        raise XlError("#NUM!")
    if k != int(k):
        raise Unsupported("a place between two figures")
    return v[int(k) - 1]


def _pct(rng, q):
    v, q = sorted(_nums([rng])), _num(q)
    if not v or not 0 <= q <= 1:
        raise XlError("#NUM!")
    k = (len(v) - 1) * q
    lo = math.floor(k)
    return v[lo] + (v[min(lo + 1, len(v) - 1)] - v[lo]) * (k - lo)


def _npv(rate, *flows):
    r = _num(rate)
    return sum(x / (1 + r) ** t for t, x in enumerate(_nums(flows), 1))


def _geomean(args) -> float:
    if any(isinstance(v, XlError) or v == 0 for v, _ in _flat(args)):
        raise Unsupported("a geometric mean with 0 or an error in it")          # an error in Excel, 0 in LibreOffice
    return statistics.geometric_mean(_nums(args))


_NORMAL = statistics.NormalDist()
_MORE = {
    "NPV": _npv, "IRR": _irr, "XNPV": _xnpv, "PMT": _pmt, "FV": _fv, "PV": _pv, "IPMT": _ipmt,
    "XIRR": _xirr, "PPMT": lambda r, k, n, pv, fv=0.0, due=0.0: _pmt(r, n, pv, fv, due) - _ipmt(r, k, n, pv, fv, due),
    "SLN": lambda c, s, n: (_num(c) - _num(s)) / _num(n),
    "DATE": _date,
    "YEAR": lambda v: float(_day(v).year), "MONTH": lambda v: float(_day(v).month), "DAY": lambda v: float(_day(v).day),
    "EDATE": _month, "EOMONTH": lambda v, k: _month(v, k, True), "DAYS": lambda b, a: _num(b) - _num(a),
    "DAYS360": _days360,
    "VLOOKUP": _vlookup, "HLOOKUP": lambda k, r, i, near=True: _vlookup(k, r, i, near, False), "XLOOKUP": _xlookup,
    "LARGE": lambda r, k: _nth(r, k, True), "SMALL": lambda r, k: _nth(r, k, False),
    "PERCENTILE": _pct, "PERCENTILE.INC": _pct, "QUARTILE": lambda r, q: _pct(r, int(_num(q)) / 4),
    "QUARTILE.INC": lambda r, q: _pct(r, int(_num(q)) / 4),
    "STDEV": lambda *a: statistics.stdev(_nums(a)), "STDEV.S": lambda *a: statistics.stdev(_nums(a)),
    "SUMSQ": lambda *a: sum(x * x for x in _nums(a)), "GEOMEAN": lambda *a: _geomean(a),
    "TRUNC": lambda x, n=0.0: _round(_num(x), _num(n), "down"),
    "NORMSDIST": lambda x: _NORMAL.cdf(_num(x)), "NORM.S.DIST": lambda x, c: _NORMAL.cdf(_num(x)) if c else _NORMAL.pdf(_num(x)),
    "VALUE": _num, "PI": lambda: math.pi,
}
_BY_CELL = frozenset({"DATE", "YEAR", "MONTH", "DAY", "EDATE", "EOMONTH", "DAYS", "TRUNC", "VALUE", "NORMSDIST", "NORM.S.DIST"})


def compute(path, need: dict, whole: bool = False) -> dict:
    """{(sheet, cell): value} for the cells of `need` ({(sheet, cell): formula}) this calculator can work out. whole:
    need holds every formula without a stored value, so the workbook is opened once, for its values. Runs on a
    thread with a deep stack: a solver laid out over forty rows (a reverse DCF's bisection) nests that many cells, each
    a few dozen Python frames, past the default recursion limit."""
    return deep(lambda: _compute(path, need, whole))


def deep(fn):
    """fn() on a thread with a 256 MB stack and a high recursion limit; its result, or its error raised here."""
    import sys
    import threading
    box: dict = {}

    def go():
        old = sys.getrecursionlimit()
        sys.setrecursionlimit(max(old, 60_000))
        try:
            box["out"] = fn()
        except BaseException as e:  # noqa: BLE001 - handed back to the caller's thread
            box["err"] = e
        finally:
            sys.setrecursionlimit(old)

    size = threading.stack_size()
    try:
        threading.stack_size(256 * 1024 * 1024)
        t = threading.Thread(target=go, name="xl_eval", daemon=True)
        t.start()
    finally:
        threading.stack_size(size)
    t.join()
    if "err" in box:
        raise box["err"]
    return box["out"]


def _compute(path, need: dict, whole: bool = False) -> dict:
    import openpyxl
    wv = openpyxl.load_workbook(path, data_only=True)
    wf = wv if whole else openpyxl.load_workbook(path)
    out = {}
    try:
        calc = Calc(wf, wv)
        if whole:
            calc.over.update(need)
        for (sheet, addr), f in need.items():
            try:
                v = calc.cell(sheet, addr)
            except XlError as e:
                v = e
            except (Unsupported, RecursionError, ValueError, TypeError, IndexError, ZeroDivisionError, OverflowError):
                continue
            if isinstance(v, XlError):
                v = v.code
            elif isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                v = "#NUM!"
            if v is not None:
                out[(sheet, addr)] = v
    finally:
        wf.close()
        wv.close()
    return out
