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

import datetime as _dt
import math
import re
import statistics
import sys
import threading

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


_AGG = frozenset({"SUM", "AVERAGE", "MEDIAN", "MIN", "MAX", "PRODUCT"})


class _Rng(list):
    """A range's values, as a flat list (a function takes them all); shape is (rows, columns) for a range read from
    the sheet, (len, 1) otherwise."""
    shape: tuple = ()

    def dims(self) -> tuple:
        return self.shape or (len(self), 1)


def _num(v):
    if isinstance(v, XlError):
        raise v
    if v is None or v == "":
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, (_dt.datetime, _dt.date)):                  # a date cell is its Excel serial number
        d = v if isinstance(v, _dt.datetime) else _dt.datetime(v.year, v.month, v.day)
        return (d - _dt.datetime(1899, 12, 30)).total_seconds() / 86400
    if isinstance(v, str):
        try:
            return float(v.replace(",", ""))
        except ValueError:
            raise XlError("#VALUE!") from None
    raise XlError("#VALUE!")


def _flat(args):
    for a in args:
        if isinstance(a, _Rng):
            for v in a:
                yield v, True
        else:
            yield a, False


def _nums(args, strict_scalars=True):
    out = []
    for v, from_range in _flat(args):
        if isinstance(v, XlError):
            raise v
        if from_range:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append(float(v))
        elif v is not None:
            out.append(_num(v))
    return out


def _txt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v == int(v) and abs(v) < 1e15:
        return str(int(v))
    return str(v)


def _round(x, n, mode):
    f = 10 ** int(n)
    x = x * f
    if mode == "up":
        y = math.copysign(math.ceil(abs(x) - 1e-12), x)
    elif mode == "down":
        y = math.copysign(math.floor(abs(x) + 1e-12), x)
    else:
        y = math.copysign(math.floor(abs(x) + 0.5 + 1e-12), x)
    return y / f


def _each(fn, *xs):
    """fn applied element by element when any of xs is a range (array arithmetic, as in SUMPRODUCT(EXP(B1:F1)*C1:G1)),
    else once. Ranges must be the same length; a one-cell range or a scalar is repeated."""
    arrs = [x for x in xs if isinstance(x, _Rng) and len(x) != 1]
    if not arrs:
        return fn(*[x[0] if isinstance(x, _Rng) else x for x in xs])
    n = len(arrs[0])
    if any(len(x) != n for x in arrs):
        raise XlError("#VALUE!")
    out = _Rng()
    for i in range(n):
        try:
            out.append(fn(*[(x[i] if len(x) != 1 else x[0]) if isinstance(x, _Rng) else x for x in xs]))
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


def _cmp(op, a, b):
    if isinstance(a, XlError):
        raise a
    if isinstance(b, XlError):
        raise b
    if a is None and isinstance(b, str) or b is None and isinstance(a, str):
        a, b = a or "", b or ""                                    # an empty cell is "" beside a text and 0 beside a number
    if isinstance(a, str) and isinstance(b, str):
        a, b = a.lower(), b.lower()
    elif isinstance(a, str) != isinstance(b, str):
        a, b = (1, 0) if isinstance(a, str) else (0, 1)
    elif a is None or b is None:
        a, b = (a or 0), (b or 0)
    return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


def _arith(op, a, b):
    x, y = _num(a), _num(b)
    if op == "+":
        return x + y
    if op == "-":
        return x - y
    if op == "*":
        return x * y
    if op == "/":
        if y == 0:
            raise XlError("#DIV/0!")
        return x / y
    try:
        r = x ** y
    except (OverflowError, ZeroDivisionError):
        raise XlError("#NUM!") from None
    if isinstance(r, complex):
        raise XlError("#NUM!")
    return r


def _text_fmt(v, fmt: str) -> str:
    """TEXT(value, format) for the plain number formats models use: 0, 0.0, #,##0.00, 0.0%, 0.0x; else as is."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return _txt(v)
    m = re.fullmatch(r"([^0#]*)([#,]*0*)(?:\.(0+))?(%?)(.*)", fmt.replace('"', ""))
    if not m or not (m.group(2) or m.group(3)):
        return _txt(v)
    x = float(v) * (100 if m.group(4) else 1)
    nd = len(m.group(3) or "")
    body = f"{x:,.{nd}f}" if "," in m.group(2) else f"{x:.{nd}f}"
    return f"{m.group(1)}{body}{m.group(4)}{m.group(5)}"


def _crit(c):
    """COUNTIF/SUMIF criteria ("ERROR", ">0", "<>OK", 5) as a test on one value."""
    if isinstance(c, str):
        m = re.match(r"^(<=|>=|<>|<|>|=)?(.*)$", c, re.S)
        op, rest = m.group(1) or "=", m.group(2)
        try:
            val = float(rest.replace(",", ""))
        except ValueError:
            val = rest
    else:
        op, val = "=", c

    def test(v):
        if isinstance(v, XlError):
            return isinstance(val, str) and op == "=" and v.code.lower() == val.lower()
        if isinstance(val, str):
            if op in ("=", "<>"):
                hit = _txt(v).lower() == val.lower()
                return hit if op == "=" else not hit
            return False
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return op == "<>"
        return _cmp(op, float(v), val)
    return test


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

    # ---- cells
    def cell(self, sheet: str, addr: str):
        if sheet not in self.wf.sheetnames:
            raise XlError("#REF!")
        key = (sheet, addr)
        if key in self.memo:
            if isinstance(self.memo[key], Unsupported):            # found before: everything that reads it would look again, all the way down
                raise self.memo[key].with_traceback(None)
            return self.memo[key]
        raw = self.over[key] if key in self.over else self.wf[sheet][addr].value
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
                except XlError as e:
                    val = e
                except Unsupported as e:
                    self.memo[key] = e
                    raise
                finally:
                    self.stack.discard(key)
                    self.at.pop()
        else:
            val = raw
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

    def _expr(self):                                   # comparison
        a = self._concat()
        while self._peek()[1] in ("=", "<>", "<", ">", "<=", ">="):
            op = self._eat()[1]
            b = self._concat()
            a = _each(lambda x, y, o=op: _cmp(o, x, y), a, b)
        return a

    def _concat(self):
        a = self._add()
        while self._peek()[1] == "&":
            self._eat()
            b = self._add()
            a = _txt(self._scalar(a)) + _txt(self._scalar(b))
        return a

    def _add(self):
        a = self._mul()
        while self._peek()[1] in ("+", "-"):
            op = self._eat()[1]
            b = self._mul()
            a = _each(lambda x, y, o=op: _arith(o, x, y), a, b)
        return a

    def _mul(self):
        a = self._pow()
        while self._peek()[1] in ("*", "/"):
            op = self._eat()[1]
            b = self._pow()
            a = _each(lambda x, y, o=op: _arith(o, x, y), a, b)
        return a

    def _pow(self):
        a = self._unary()
        while self._peek()[1] == "^":
            self._eat()
            b = self._unary()
            a = _each(lambda x, y: _arith("^", x, y), a, b)
        return a

    def _unary(self):
        if self._peek()[1] in ("-", "+"):
            op = self._eat()[1]
            return _each(lambda x, o=op: -_num(x) if o == "-" else _num(x), self._unary())
        return self._postfix()

    def _postfix(self):
        a = self._atom()
        while self._peek()[1] == "%":
            self._eat()
            a = _each(lambda x: _num(x) / 100, a)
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
            return self._call(self._eat()[1].upper())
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
                out = _Rng(vals)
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
        if name == "OFFSET":
            return self._offset()
        if name == "INDIRECT":
            return self._indirect()
        args = []
        if self._peek()[1] != ")":
            while True:
                one_ref = (name in _AGG and self._peek()[0] == "ref" and ":" not in self._peek()[1]
                           and self.toks[self.i + 1][1] in (",", ")"))
                a = self._expr()
                args.append(_Rng([a]) if one_ref and not isinstance(a, _Rng) else a)   # a text cell given by reference is skipped, as in Excel
                if self._peek()[1] == ",":
                    self._eat()
                    continue
                break
        self._eat(")")
        return self._func(name, args)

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

    def _offset(self):
        k, v = self._peek()
        dest = self.names.get(v.upper()) if k == "ident" else v if k == "ref" else None
        if not dest:
            raise Unsupported("OFFSET")
        self._eat()
        sh, rng = _split_ref(dest, self.sheet)
        nums = []
        while self._peek()[1] == ",":
            self._eat()
            nums.append(None if self._peek()[1] in (",", ")") else int(_num(self._scalar(self._expr()))))
        self._eat(")")
        a, _, b = rng.partition(":")
        m, n = (re.fullmatch(r"([A-Za-z]+)(\d+)", x) for x in (a, b or a))
        if not m or not n or len(nums) < 2:
            raise Unsupported("OFFSET")
        nums += [None] * (4 - len(nums))
        r0, c0 = int(m[2]) + (nums[0] or 0), _col(m[1]) + (nums[1] or 0)
        h, w = (int(n[2]) - int(m[2]) + 1 if nums[2] is None else nums[2]), (_col(n[1]) - _col(m[1]) + 1 if nums[3] is None else nums[3])
        if not h or not w or min(r0, c0, r0 + h + (h < 0), c0 + w + (w < 0)) < 1:
            raise XlError("#REF!")
        (r0, r1), (c0, c1) = sorted((r0, r0 + h - (1 if h > 0 else -1))), sorted((c0, c0 + w - (1 if w > 0 else -1)))
        from openpyxl.utils import get_column_letter as L
        return self._ref_values(sh, f"{L(c0)}{r0}" if (r0, c0) == (r1, c1) else f"{L(c0)}{r0}:{L(c1)}{r1}")

    def _indirect(self):
        text = _txt(self._scalar(self._expr())).strip()
        if self._peek()[1] == ",":                                 # the other way to write an address
            raise Unsupported("INDIRECT")
        self._eat(")")
        dest = self.names.get(text.upper()) or text
        sh, rng = _split_ref(dest, self.sheet)
        sh = next((t for t in self.wf.sheetnames if t.casefold() == sh.casefold()), sh)
        if not re.fullmatch(r"[A-Za-z]{1,3}\d+(?::[A-Za-z]{1,3}\d+)?", rng):
            raise Unsupported("INDIRECT") if "[" in dest or ":" in rng else XlError("#REF!")
        return self._ref_values(sh, rng)

    def _iserror(self, name):
        keep = self.i
        try:
            v = self._expr()
        except XlError as e:
            self.i = keep
            self._skip_arg()
            self._eat(")")
            return name != "ISNA" or e.code == "#N/A"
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
            c = cond if isinstance(cond, bool) else bool(_num(cond))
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
            if name == "IFNA" and res != "#N/A":
                pass
        except XlError:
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
        if name == "SUM":
            return sum(_nums(a))
        if name in ("AVERAGE", "MEDIAN", "MIN", "MAX"):
            v = _nums(a)
            if not v:
                if name in ("MIN", "MAX"):
                    return 0.0
                raise XlError("#DIV/0!" if name == "AVERAGE" else "#NUM!")
            return {"AVERAGE": lambda: sum(v) / len(v), "MEDIAN": lambda: statistics.median(v), "MIN": lambda: min(v),
                    "MAX": lambda: max(v)}[name]()
        if name == "COUNT":
            return float(sum(1 for v, r in _flat(a) if isinstance(v, (int, float)) and not isinstance(v, bool)))
        if name == "COUNTA":
            return float(sum(1 for v, r in _flat(a) if v is not None and v != ""))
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
            return _num(s(a[0])) ** _num(s(a[1]))
        if name == "MOD":
            d = _num(s(a[1]))
            if d == 0:
                raise XlError("#DIV/0!")
            return _num(s(a[0])) % d
        if name in ("AND", "OR"):
            vals = [bool(_num(v)) for v, _ in _flat(a) if v is not None and v != ""]
            return all(vals) if name == "AND" else any(vals)
        if name == "NOT":
            return not bool(_num(s(a[0])))
        if name == "LEN":
            return float(len(_txt(s(a[0]))))
        if name in ("UPPER", "LOWER", "TRIM"):
            t = _txt(s(a[0]))
            return t.upper() if name == "UPPER" else t.lower() if name == "LOWER" else " ".join(t.split())
        if name in ("CONCATENATE", "CONCAT"):
            return "".join(_txt(v) for v, _ in _flat(a))
        if name == "SUMPRODUCT":
            for x in a:
                for v in (x if isinstance(x, _Rng) else [x]):
                    if isinstance(v, XlError):
                        raise v
            cols = [[(1.0 if v else 0.0) if isinstance(v, bool) and len(a) == 1 else
                     _num(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0
                     for v in (x if isinstance(x, _Rng) else [x])] for x in a]
            if len({len(c) for c in cols}) != 1:
                raise XlError("#VALUE!")
            return sum(math.prod(t) for t in zip(*cols))
        if name in ("EXP", "LN", "LOG10", "LOG"):
            def f(x, b=None):
                x = _num(x)
                if name == "EXP":
                    try:
                        return math.exp(x)
                    except OverflowError:
                        raise XlError("#NUM!") from None
                if x <= 0:
                    raise XlError("#NUM!")
                return math.log(x) if name == "LN" else math.log10(x) if name == "LOG10" or b is None else \
                    math.log(x, _num(b))
            return _each(f, *a[:2]) if n > 1 else _each(f, a[0])
        if name == "N":
            v = s(a[0])
            return float(v) if isinstance(v, (int, float)) else 0.0
        if name in ("ISODD", "ISEVEN"):
            return (int(abs(_num(s(a[0])))) % 2 == 1) == (name == "ISODD")
        if name in ("ISNUMBER", "ISTEXT", "ISBLANK"):
            v = a[0][0] if isinstance(a[0], _Rng) and len(a[0]) == 1 else a[0]
            if name == "ISNUMBER":
                return isinstance(v, (int, float)) and not isinstance(v, bool)
            if name == "ISTEXT":
                return isinstance(v, str)
            return v is None or v == ""
        if name in ("COUNTIF", "SUMIF", "AVERAGEIF"):
            rng = a[0] if isinstance(a[0], _Rng) else _Rng([a[0]])
            test = _crit(s(a[1]))
            if name == "COUNTIF":
                return float(sum(1 for v in rng if test(v)))
            vals = a[2] if n > 2 and isinstance(a[2], _Rng) else rng
            got = [float(w) for v, w in zip(rng, vals) if test(v) and isinstance(w, (int, float)) and not isinstance(w, bool)]
            if name == "SUMIF":
                return sum(got)
            if not got:
                raise XlError("#DIV/0!")
            return sum(got) / len(got)
        if name in ("COUNTIFS", "SUMIFS", "AVERAGEIFS"):
            rest = a if name == "COUNTIFS" else a[1:]
            pairs = [(rest[k] if isinstance(rest[k], _Rng) else _Rng([rest[k]]), _crit(s(rest[k + 1]))) for k in range(0, len(rest) - 1, 2)]
            size = len(pairs[0][0]) if pairs else 0
            if not pairs or len(rest) % 2 or any(len(p) != size for p, _ in pairs):
                raise XlError("#VALUE!")
            hits = [k for k in range(size) if all(test(p[k]) for p, test in pairs)]
            if name == "COUNTIFS":
                return float(len(hits))
            vals = a[0] if isinstance(a[0], _Rng) else _Rng([a[0]])
            if len(vals) != size:
                raise XlError("#VALUE!")
            got = [float(vals[k]) for k in hits if isinstance(vals[k], (int, float)) and not isinstance(vals[k], bool)]
            if name == "SUMIFS":
                return sum(got)
            if not got:
                raise XlError("#DIV/0!")
            return sum(got) / len(got)
        if name == "CHOOSE":
            k = int(_num(s(a[0])))
            if k < 1 or k >= n:
                raise XlError("#VALUE!")
            return a[k]
        if name in ("ROWS", "COLUMNS"):
            r, c = a[0].dims() if isinstance(a[0], _Rng) else (1, 1)
            return float(r if name == "ROWS" else c)
        if name == "INDEX":
            rng = a[0] if isinstance(a[0], _Rng) else _Rng([a[0]])
            rows, cols = rng.dims()
            i = int(_num(s(a[1]))) if n > 1 else 1
            j = int(_num(s(a[2]))) if n > 2 else 1
            if n == 2 and rows == 1:                               # INDEX(row range, k): the k-th column
                i, j = 1, i
            if not (0 <= i <= rows and 0 <= j <= cols):
                raise XlError("#REF!")
            if not i or not j:                                      # 0: the whole column, the whole row, or all of it
                part = _Rng(rng[(r - 1) * cols + c - 1] for r in ([i] if i else range(1, rows + 1)) for c in ([j] if j else range(1, cols + 1)))
                part.shape = (1 if i else rows, 1 if j else cols)
                return part
            v = rng[(i - 1) * cols + (j - 1)]
            if isinstance(v, XlError):
                raise v
            return v
        if name == "MATCH":
            look, rng = s(a[0]), a[1] if isinstance(a[1], _Rng) else _Rng([a[1]])
            how = int(_num(s(a[2]))) if n > 2 else 1
            if how == 0:
                for k, v in enumerate(rng):
                    if not isinstance(v, XlError) and _cmp("=", v, look):
                        return float(k + 1)
                raise XlError("#N/A")
            best = None
            for k, v in enumerate(rng):
                if isinstance(v, (int, float)) and not isinstance(v, bool) and isinstance(look, (int, float)):
                    if (how == 1 and v <= look) or (how == -1 and v >= look):
                        best = k + 1
            if best is None:
                raise XlError("#N/A")
            return float(best)
        if name == "TEXT":
            return _text_fmt(s(a[0]), _txt(s(a[1])))
        if name == "SIGN":
            x = _num(s(a[0]))
            return float((x > 0) - (x < 0))
        if name in ("TRUE", "FALSE"):
            return name == "TRUE"
        if name == "PRODUCT":
            return math.prod(_nums(a))
        if name == "INT":
            return _each(lambda x: float(math.floor(_num(x))), a[0])
        if name == "NA":
            raise XlError("#N/A")
        fn = _MORE.get(name.removeprefix("_XLFN."))
        if fn is None:
            raise Unsupported(name)
        try:
            return fn(*[x if isinstance(x, _Rng) else s(x) for x in a])
        except (ZeroDivisionError, OverflowError, ValueError):
            raise XlError("#NUM!") from None


# ---- the time value of money, dates and look-ups that a finance workbook uses
def _day(v) -> _dt.datetime:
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


def _irr(flows, guess=None) -> float:
    v = _nums([flows])
    if not (any(x > 0 for x in v) and any(x < 0 for x in v)):
        raise XlError("#NUM!")
    return _root(lambda r: sum(x / (1 + r) ** t for t, x in enumerate(v)))


def _xnpv(rate, flows, dates) -> float:
    d = [_num(x) for x in dates]
    return sum(_num(x) / (1 + _num(rate)) ** ((t - d[0]) / 365) for x, t in zip(flows, d))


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


def _rate(n, pmt, pv, fv=0.0, due=0.0, guess=None) -> float:
    """The yield of level payments, searched the way LibreOffice searches it: in steps from the guess, then from 2, 3 ... 10 times and a half, a third ... of
    10%. No answer where every search ends below -100%, which is where a coupon of 475% ends."""
    n, pmt, pv, fv = _num(n), _num(pmt), _num(pv), _num(fv)
    if n <= 0 or n != int(n):
        raise Unsupported("RATE")
    if _num(due):
        pv, fv = pv + pmt, fv - pmt
    first = 0.1 if guess is None else _num(guess)
    for x in [first] + ([v for k in range(2, 11) for v in (first * k, first / k)] if guess is None else []):
        try:
            for _ in range(150):
                less = (1 + x) ** (n - 1)
                more = less * (1 + x)
                run = (more - 1) / x if x else n
                term = fv + pv * more + pmt * run
                slope = pv * n * less + pmt * (n * less / x - run / x if x else n * (n - 1) / 2)
                if abs(term) < 1e-14:
                    break
                new = x - term / slope if slope else x + 1.1e-7
                done, x = abs(new - x) < 1e-7, new
                if done:
                    break
            else:
                continue
        except (ZeroDivisionError, OverflowError):
            continue
        if x > -1:
            return x
    raise XlError("#N/A")


def _ipmt(rate, per, n, pv, fv=0.0, due=0.0) -> float:
    return _fv(rate, _num(per) - 1, _pmt(rate, n, pv, fv), pv) * _num(rate)


def _look(rng, key, exact) -> int:
    best = -1
    for k, v in enumerate(rng):
        if isinstance(v, XlError) or v is None:
            continue
        if _cmp("=", v, key):
            return k
        if not exact and isinstance(v, str) == isinstance(key, str) and _cmp("<=", v, key):
            best = k
    if best < 0:
        raise XlError("#N/A")
    return best


def _vlookup(key, rng, col, near=True, down=True):
    rows, cols = rng.dims()
    first = [rng[k * cols] for k in range(rows)] if down else list(rng[:cols])
    k, j = _look(first, key, not _num(near)), int(_num(col)) - 1
    v = rng[k * cols + j] if down else rng[j * cols + k]
    if isinstance(v, XlError):
        raise v
    return v


def _xlookup(key, look, back, none=None, *_):
    try:
        v = back[_look(look, key, True)]
    except XlError:
        if none is None:
            raise
        return none
    if isinstance(v, XlError):
        raise v
    return v


def _switch(v, *rest):
    for k in range(0, len(rest) - 1, 2):
        if _cmp("=", v, rest[k]):
            return rest[k + 1]
    if len(rest) % 2:
        return rest[-1]
    raise XlError("#N/A")


def _ifs(*a):
    for k in range(0, len(a) - 1, 2):
        if _num(a[k]):
            return a[k + 1]
    raise XlError("#N/A")


def _pick(best, vals, *rest):
    tests = [(rest[k], _crit(rest[k + 1])) for k in range(0, len(rest) - 1, 2)]
    got = [float(v) for i, v in enumerate(vals) if isinstance(v, (int, float)) and not isinstance(v, bool)
           and all(t(r[i]) for r, t in tests)]
    return best(got) if got else 0.0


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


_NORMAL = statistics.NormalDist()
_MORE = {
    "NPV": _npv, "IRR": _irr, "XNPV": _xnpv, "PMT": _pmt, "FV": _fv, "PV": _pv, "RATE": _rate, "IPMT": _ipmt,
    "XIRR": lambda flows, dates, guess=None: _root(lambda r: _xnpv(r, flows, dates)),
    "PPMT": lambda r, k, n, pv, fv=0.0, due=0.0: _pmt(r, n, pv, fv) - _ipmt(r, k, n, pv, fv),
    "SLN": lambda c, s, n: (_num(c) - _num(s)) / _num(n),
    "DATE": lambda y, m, d: _serial(_dt.datetime(int(_num(y)) + (int(_num(m)) - 1) // 12, (int(_num(m)) - 1) % 12 + 1, 1)) + _num(d) - 1,
    "YEAR": lambda v: float(_day(v).year), "MONTH": lambda v: float(_day(v).month), "DAY": lambda v: float(_day(v).day),
    "EDATE": _month, "EOMONTH": lambda v, k: _month(v, k, True), "DAYS": lambda b, a: _num(b) - _num(a),
    "DAYS360": lambda a, b: float((_day(b).year - _day(a).year) * 360 + (_day(b).month - _day(a).month) * 30
                                  + min(_day(b).day, 30) - min(_day(a).day, 30)),
    "VLOOKUP": _vlookup, "HLOOKUP": lambda k, r, i, near=True: _vlookup(k, r, i, near, False), "XLOOKUP": _xlookup,
    "SWITCH": _switch, "IFS": _ifs, "MAXIFS": lambda v, *a: _pick(max, v, *a), "MINIFS": lambda v, *a: _pick(min, v, *a),
    "LARGE": lambda r, k: sorted(_nums([r]), reverse=True)[int(_num(k)) - 1],
    "SMALL": lambda r, k: sorted(_nums([r]))[int(_num(k)) - 1],
    "PERCENTILE": _pct, "PERCENTILE.INC": _pct, "QUARTILE": lambda r, q: _pct(r, _num(q) / 4),
    "QUARTILE.INC": lambda r, q: _pct(r, _num(q) / 4),
    "STDEV": lambda *a: statistics.stdev(_nums(a)), "STDEV.S": lambda *a: statistics.stdev(_nums(a)),
    "SUMSQ": lambda *a: sum(x * x for x in _nums(a)), "GEOMEAN": lambda *a: statistics.geometric_mean(_nums(a)),
    "TRUNC": lambda x, n=0.0: _round(_num(x), _num(n), "down"), "XOR": lambda *a: sum(1 for x, _ in _flat(a) if x) % 2 == 1,
    "NORMSDIST": lambda x: _NORMAL.cdf(_num(x)), "NORM.S.DIST": lambda x, c=True: _NORMAL.cdf(_num(x)) if c else _NORMAL.pdf(_num(x)),
    "LEFT": lambda t, n=1.0: _txt(t)[:int(_num(n))], "RIGHT": lambda t, n=1.0: _txt(t)[-int(_num(n)):] if _num(n) else "",
    "MID": lambda t, a, n: _txt(t)[int(_num(a)) - 1:int(_num(a)) - 1 + int(_num(n))],
    "VALUE": _num, "PI": lambda: math.pi,
}


def compute(path, need: dict, whole: bool = False) -> dict:
    """{(sheet, cell): value} for the cells of `need` ({(sheet, cell): formula}) this calculator can work out. whole:
    need holds every formula without a stored value, so the workbook is opened once, for its values. Runs on a
    thread with a deep stack: a solver laid out over forty rows (a reverse DCF's bisection) nests that many cells, each
    a few dozen Python frames, past the default recursion limit."""
    return deep(lambda: _compute(path, need, whole))


_DEEP = threading.Lock()                  # held while one of the two settings all threads share is changed
_DEPTHS: list = []                        # the depth limit of each deep() now running
_DEPTH_BEFORE = [0]


def _depth(change, limit: int) -> None:
    """Adds (append) or takes away (remove) the limit of one deep(). The lowest one holds: a stack never gets a depth it
    cannot carry, and nobody waits for another."""
    with _DEEP:
        if not _DEPTHS:
            _DEPTH_BEFORE[0] = sys.getrecursionlimit()
        change(limit)
        sys.setrecursionlimit(min(_DEPTHS, default=_DEPTH_BEFORE[0]))


def deep(fn):
    """fn() on a thread with a 255 MB stack and a high recursion limit; its result, or its error raised here. A
    smaller stack, with a lower limit to match, where the system refuses one of that size."""
    box: dict = {}

    def go(limit):
        _depth(_DEPTHS.append, limit)
        try:
            box["out"] = fn()
        except BaseException as e:  # noqa: BLE001 - handed back to the caller's thread
            box["err"] = e
        finally:
            _depth(_DEPTHS.remove, limit)

    with _DEEP:
        size = threading.stack_size()
        try:
            for mb, limit in ((255, max(60_000, sys.getrecursionlimit())), (64, 30_000), (16, 12_000)):   # Windows takes none of 256 MB or more
                try:
                    threading.stack_size(mb * 1024 * 1024)
                    t = threading.Thread(target=go, args=(limit,), name="xl_eval", daemon=True)
                    t.start()
                    break
                except (ValueError, RuntimeError):         # the size, or the memory for it, was refused
                    if mb == 16:
                        raise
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
