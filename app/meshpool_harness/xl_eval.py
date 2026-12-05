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

import math
import re
import statistics
from pathlib import Path

MAX_CELLS = 200_000
_TOKEN = re.compile(r"""
    \s*(?:
      (?P<num>\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)
     |(?P<str>"(?:[^"]|"")*")
     |(?P<ref>(?:(?:'(?:[^']|'')+'|[A-Za-z_][\w.]*)!)?\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?(?![\w(]))
     |(?P<bool>TRUE|FALSE)(?![\w(])
     |(?P<name>[A-Za-z_][\w.]*)(?=\()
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
    """A range's values, as a flat list (a function takes them all)."""


def _num(v):
    if isinstance(v, XlError):
        raise v
    if v is None or v == "":
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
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


class Calc:
    def __init__(self, wb_f, wb_v):
        self.wf, self.wv = wb_f, wb_v
        self.memo: dict = {}
        self.stack: set = set()

    # ---- cells
    def cell(self, sheet: str, addr: str):
        if sheet not in self.wf.sheetnames:
            raise XlError("#REF!")
        key = (sheet, addr)
        if key in self.memo:
            return self.memo[key]
        raw = self.wf[sheet][addr].value
        raw = getattr(raw, "text", raw)
        if isinstance(raw, str) and raw.startswith("="):
            cached = self.wv[sheet][addr].value
            if cached is not None:
                val = cached
            else:
                if key in self.stack:
                    raise Unsupported("circular")
                self.stack.add(key)
                try:
                    val = self.run(raw[1:], sheet)
                except XlError as e:
                    val = e
                finally:
                    self.stack.discard(key)
        else:
            val = raw
        self.memo[key] = val
        return val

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
            a, b = self._scalar(a), self._scalar(b)
            if isinstance(a, str) and isinstance(b, str):
                a, b = a.lower(), b.lower()
            elif isinstance(a, str) != isinstance(b, str):
                a, b = (1, 0) if isinstance(a, str) else (0, 1)
            elif a is None or b is None:
                a, b = (a or 0), (b or 0)
            a = {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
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
            a = _num(self._scalar(a)) + (_num(self._scalar(b)) if op == "+" else -_num(self._scalar(b)))
        return a

    def _mul(self):
        a = self._pow()
        while self._peek()[1] in ("*", "/"):
            op = self._eat()[1]
            b = self._pow()
            x, y = _num(self._scalar(a)), _num(self._scalar(b))
            if op == "/":
                if y == 0:
                    raise XlError("#DIV/0!")
                a = x / y
            else:
                a = x * y
        return a

    def _pow(self):
        a = self._unary()
        while self._peek()[1] == "^":
            self._eat()
            b = self._unary()
            try:
                a = _num(self._scalar(a)) ** _num(self._scalar(b))
            except (OverflowError, ZeroDivisionError):
                raise XlError("#NUM!") from None
            if isinstance(a, complex):
                raise XlError("#NUM!")
        return a

    def _unary(self):
        if self._peek()[1] in ("-", "+"):
            op = self._eat()[1]
            v = _num(self._scalar(self._unary()))
            return -v if op == "-" else v
        return self._postfix()

    def _postfix(self):
        a = self._atom()
        while self._peek()[1] == "%":
            self._eat()
            a = _num(self._scalar(a)) / 100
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
        if kind == "ref":
            self._eat()
            sh, rng = _split_ref(val, self.sheet)
            grid = _cells(rng)
            here = (self.toks, self.i, self.sheet)
            try:
                vals = [self.cell(sh, a) for row in grid for a in row]
            finally:
                self.toks, self.i, self.sheet = here
            if ":" in rng:
                return _Rng(vals)
            v = vals[0]
            if isinstance(v, XlError):
                raise v
            return v
        if kind == "name":
            return self._call(self._eat()[1].upper())
        if val == "(":
            self._eat()
            v = self._expr()
            self._eat(")")
            return v
        raise Unsupported(val)

    def _call(self, name: str):
        self._eat("(")
        if name in ("IF", "IFERROR", "IFNA"):                      # lazy: only the branch that is taken
            return self._lazy(name)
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
            return abs(_num(s(a[0])))
        if name in ("ROUND", "ROUNDUP", "ROUNDDOWN"):
            return _round(_num(s(a[0])), _num(s(a[1])) if n > 1 else 0, {"ROUND": "", "ROUNDUP": "up", "ROUNDDOWN": "down"}[name])
        if name == "SQRT":
            x = _num(s(a[0]))
            if x < 0:
                raise XlError("#NUM!")
            return math.sqrt(x)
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
            cols = [[_num(v) if isinstance(v, (int, float)) else 0.0 for v in (x if isinstance(x, _Rng) else [x])] for x in a]
            if len({len(c) for c in cols}) != 1:
                raise XlError("#VALUE!")
            return sum(math.prod(t) for t in zip(*cols))
        if name == "PRODUCT":
            return math.prod(_nums(a))
        if name == "INT":
            return float(math.floor(_num(s(a[0]))))
        if name == "NA":
            raise XlError("#N/A")
        raise Unsupported(name)


def compute(path, need: dict) -> dict:
    """{(sheet, cell): value} for the cells of `need` ({(sheet, cell): formula}) this calculator can work out."""
    import openpyxl
    wf = openpyxl.load_workbook(path)
    wv = openpyxl.load_workbook(path, data_only=True)
    out = {}
    try:
        calc = Calc(wf, wv)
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
