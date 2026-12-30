"""A workbook read as a graph: cells, their formulas as trees, what each formula reads, and what a figure is called (its measure, period and
case) from the labels of its row and column. logic.py and shake.py reason on this; nothing here says what is right or wrong.

A table can lie either way: years or cases across the top with a measure in each row, or down the side with a measure in each column. Both
are read into the same shape, a Table of Lines, so no check has to know which way a sheet was laid out."""
from __future__ import annotations

import datetime as _dt
import math
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property

from engines.sheets import words as W
from meshpool_harness.xl_eval import Unsupported, _names, _tokens

MAX_CELLS = 400_000                       # a data dump, not a model
MAX_RANGE = 200_000


# ------------------------------------------------------------------------------------------------ formulas as trees
# ("n", 1.5)  ("s", "OK")  ("b", True)  ("r", sheet, r1, c1, r2, c2, "rRcC" absolute marks, is a range)  ("o", op, a, b)  ("u", op, a)
# ("f", "SUM", [args])  ("x",) an argument left out
def _col(s: str) -> int:
    n = 0
    for ch in s.upper():
        n = n * 26 + ord(ch) - 64
    return n


def letters(c: int) -> str:
    s = ""
    while c:
        c, k = divmod(c - 1, 26)
        s = chr(65 + k) + s
    return s


def _corner(a: str) -> tuple:
    ac = a.startswith("$")
    a = a[1:] if ac else a
    i = 0
    while i < len(a) and a[i].isalpha():
        i += 1
    col, row = a[:i], a[i:]
    ar = row.startswith("$")
    row = row.lstrip("$")
    return _col(col), int(row) if row else 0, ac, ar


def ref(text: str, here: str) -> tuple:
    sh, bang, rng = text.rpartition("!")
    sh = (sh[1:-1].replace("''", "'") if sh.startswith("'") else sh) if bang else here
    a, _, b = rng.partition(":")
    c1, r1, ac1, ar1 = _corner(a)
    c2, r2, ac2, ar2 = _corner(b) if b else (c1, r1, ac1, ar1)
    if not r1:
        r1, r2 = 1, 1_048_576
    return ("r", sh, min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2), (ar1, ac1, ar2, ac2), bool(b))


class _Parser:
    def __init__(self, text: str, here: str, names: dict):
        self.t, self.i, self.here, self.names = _tokens(text), 0, here, names

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def eat(self, want=None):
        t = self.peek()
        if want is not None and t[1] != want:
            raise Unsupported(want)
        self.i += 1
        return t

    def whole(self):
        a = self.level(0)
        if self.i != len(self.t):
            raise Unsupported("trailing")
        return a

    def level(self, k: int):
        if k == len(_LEVELS):
            return self.unary()
        a = self.level(k + 1)
        while self.peek()[0] == "op" and self.peek()[1] in _LEVELS[k]:
            op = self.eat()[1]
            a = ("o", op, a, self.level(k + 1))
        return a

    def unary(self):
        if self.peek()[1] in ("-", "+") and self.peek()[0] == "op":
            op = self.eat()[1]
            a = self.unary()
            return a if op == "+" else ("n", -a[1]) if a[0] == "n" else ("u", "-", a)
        a = self.atom()
        while self.peek()[1] == "%" and self.peek()[0] == "op":
            self.eat()
            a = ("u", "%", a)
        return a

    def atom(self):
        kind, val = self.eat()
        if kind == "num":
            return ("n", float(val))
        if kind == "str":
            return ("s", val[1:-1].replace('""', '"'))
        if kind == "bool":
            return ("b", val.upper() == "TRUE")
        if kind == "ref":
            return ref(val, self.here)
        if kind == "ident":
            dest = self.names.get(val.upper())
            if not dest:
                raise Unsupported(val)
            return ref(dest, self.here)
        if kind == "name":
            args = []
            self.eat("(")
            if self.peek()[1] != ")":
                while True:
                    args.append(("x",) if self.peek()[1] in (",", ")") else self.level(0))
                    if self.peek()[1] != ",":
                        break
                    self.eat()
            self.eat(")")
            return ("f", val.upper().removeprefix("_XLFN."), args)
        if val == "(":
            a = self.level(0)
            self.eat(")")
            return a
        raise Unsupported(str(val))


_LEVELS = (("=", "<>", "<", ">", "<=", ">="), ("&",), ("+", "-"), ("*", "/"), ("^",))


def walk(node):
    """Every node of a formula tree."""
    todo = [node]
    while todo:
        n = todo.pop()
        yield n
        if n[0] == "o":
            todo += [n[3], n[2]]
        elif n[0] == "u":
            todo.append(n[2])
        elif n[0] == "f":
            todo += reversed(n[2])


def terms(node, sign: int = 1) -> list:
    """The signed parts of a sum: =B2-(B3+B4) is [(1, B2), (-1, B3), (-1, B4)]. IFERROR and IF around it are looked through."""
    if node[0] == "o" and node[1] in "+-":
        return terms(node[2], sign) + terms(node[3], sign if node[1] == "+" else -sign)
    if node[0] == "u" and node[1] == "-":
        return terms(node[2], -sign)
    if node[0] == "f" and node[1] == "SUM":
        return [t for a in node[2] for t in terms(a, sign)]
    if node[0] == "f" and node[1] == "IFERROR" and node[2]:
        return terms(node[2][0], sign)
    if node[0] == "o" and node[1] == "*" and ("n", -1.0) in (node[2], node[3]):
        return terms(node[3] if node[2] == ("n", -1.0) else node[2], -sign)
    return [(sign, node)]


# ------------------------------------------------------------------------------------------------ cells, lines and tables
class Cell:
    __slots__ = ("sheet", "r", "c", "raw", "f", "tree", "v", "fmt", "refs")

    def __init__(self, sheet, r, c, raw, v, fmt):
        self.sheet, self.r, self.c, self.raw, self.v, self.fmt = sheet, r, c, raw, v, fmt
        self.f = raw if isinstance(raw, str) and raw.startswith("=") and len(raw) > 1 else None
        self.tree, self.refs = None, ()

    @property
    def key(self):
        return self.sheet, self.r, self.c

    @property
    def at(self) -> str:
        return f"{letters(self.c)}{self.r}"

    @property
    def where(self) -> str:
        return f"{self.sheet}!{self.at}"

    @property
    def num(self) -> bool:
        return isinstance(self.v, (int, float)) and not isinstance(self.v, bool) and math.isfinite(self.v)

    @property
    def typed(self) -> bool:
        return self.f is None and self.num

    @property
    def link(self):
        """The one cell a formula only points at (=Inputs!C5), else None."""
        t = self.tree
        return t if t is not None and t[0] == "r" and not t[7] else None


@dataclass
class Head:
    i: int
    text: str
    period: tuple | None
    case: str
    cell: Cell | None = None


@dataclass
class Line:
    i: int                                 # its row (or column, in a table that lies on its side)
    label: str
    kind: str
    cells: dict = field(default_factory=dict)          # {head index: Cell}
    section: str = ""

    def list(self) -> list:
        return [self.cells[i] for i in sorted(self.cells)]


@dataclass
class Table:
    sheet: str
    down: bool                             # True: the headings run down the side
    of: str                                # "period" or "case" or "text"
    heads: dict                            # {index: Head}
    lines: list

    def order(self) -> list:
        return sorted(self.heads)


class Book:
    def __init__(self, wb_f, wb_v=None):
        self.wb, self.names = wb_f, _names(wb_f)
        self.cells: dict = {}
        self.by_sheet: dict = {}
        self.unread = 0                    # formulas the parser does not cover
        self.too_big = sum(len(getattr(ws, "_cells", ())) for ws in wb_f.worksheets) > MAX_CELLS
        self.sheets = [ws.title for ws in wb_f.worksheets if hasattr(ws, "_cells")]
        if self.too_big:
            self.tables, self.formulas = [], []
            return
        for k, ws in enumerate(wb_f.worksheets):
            if not hasattr(ws, "_cells"):
                continue
            wv = None
            if wb_v is not None:           # LibreOffice cuts long sheet names: by position then
                wv = wb_v[ws.title] if ws.title in wb_v.sheetnames else wb_v.worksheets[k] if k < len(wb_v.worksheets) else None
            vals = getattr(wv, "_cells", {}) if wv is not None else {}
            rows: dict = defaultdict(dict)
            for (r, c), x in ws._cells.items():
                raw = getattr(x.value, "text", x.value)
                if raw is None or raw == "":
                    continue
                f = isinstance(raw, str) and raw.startswith("=")
                v = raw if not f else (vals[r, c].value if (r, c) in vals else None)
                rows[r][c] = self.cells[ws.title, r, c] = Cell(ws.title, r, c, raw, v, x.number_format)
            for m in ws.merged_cells.ranges:                   # a heading over several columns names each of them
                top = rows.get(m.min_row, {}).get(m.min_col)
                if top is not None and m.min_row == m.max_row and m.max_col - m.min_col < 60 and isinstance(top.v, str):
                    for c in range(m.min_col + 1, m.max_col + 1):
                        rows[m.min_row].setdefault(c, top)
            self.by_sheet[ws.title] = dict(sorted(rows.items()))
        self.formulas = []
        for x in self.cells.values():
            if x.f:
                self.formulas.append(x)
                try:
                    x.tree = _Parser(x.f[1:], x.sheet, self.names).whole()
                    x.refs = tuple(self._clip(n) for n in walk(x.tree) if n[0] == "r")
                except (Unsupported, RecursionError, ValueError, IndexError):
                    x.tree = None
                    self.unread += 1
                    x.refs = self._loose(x)
        self._labels: dict = {}
        self._notes = {s: self._note(s) for s in self.sheets}
        self._read_by()
        self._find_heads()
        self.tables = self._tables()
        self.place: dict = defaultdict(list)                   # cell -> the lines it stands in
        for t in self.tables:
            for ln in t.lines:
                for i, x in ln.cells.items():
                    self.place[x.key].append((t, ln, i))

    # ---- what reads what
    def _clip(self, n):
        rows = self.by_sheet.get(n[1])
        if rows is None or n[4] < 1_048_576:
            return n
        return n[:4] + (max(rows, default=1),) + n[5:]

    def _loose(self, x) -> tuple:
        """The references of a formula the parser does not cover (a table reference, a LET)."""
        from engines.sheets.qa import formula_refs
        out = []
        try:
            for sh, rng in formula_refs(x.f):
                rng = self.names.get(rng.upper(), rng)
                out.append(self._clip(ref(rng if "!" in rng else f"'{sh or x.sheet}'!{rng}", x.sheet)))
        except Exception:  # noqa: BLE001 - a formula nobody can read: nothing is said of it
            return tuple(out)
        return tuple(out)

    def _read_by(self) -> None:
        self.one: dict = defaultdict(list)                     # cell -> the formulas that name it by itself
        self.many: dict = defaultdict(lambda: defaultdict(list))   # sheet -> range -> the formulas that read it
        for x in self.formulas:
            for n in x.refs:
                if (n[4] - n[2] + 1) * (n[5] - n[3] + 1) == 1:
                    self.one[n[1], n[2], n[3]].append(x)
                else:
                    self.many[n[1]][n[2:6]].append(x)

    def readers(self, key) -> list:
        sh, r, c = key
        out = list(self.one.get(key, ()))
        for (r1, c1, r2, c2), xs in self.many.get(sh, {}).items():
            if r1 <= r <= r2 and c1 <= c <= c2:
                out += xs
        return out

    def inside(self, n) -> list:
        """The cells that hold something in a reference."""
        _, sh, r1, c1, r2, c2 = n[:6]
        if r1 == r2 and c1 == c2:
            x = self.cells.get((sh, r1, c1))
            return [x] if x else []
        rows = self.by_sheet.get(sh, {})
        rs = range(r1, r2 + 1) if r2 - r1 < 4 * len(rows) + 50 else [r for r in rows if r1 <= r <= r2]
        return [x for r in rs if r in rows for c, x in sorted(rows[r].items()) if c1 <= c <= c2 and x.r == r and x.c == c]

    def reads(self, x: Cell) -> list:
        return [y for n in x.refs for y in self.inside(n)]

    def source(self, x: Cell, limit: int = 12) -> Cell:
        """The cell behind a chain of plain links."""
        while limit and x.link is not None:
            y = self.cells.get(x.link[1:4])
            if y is None:
                return x
            x, limit = y, limit - 1
        return x

    # ---- what a cell is called
    def _text(self, x) -> str:
        return x.v.strip() if x is not None and isinstance(x.v, str) and (x.f is None or len(x.v) < 60) else ""

    def _find_heads(self) -> None:
        """The heading rows of each sheet: {row: {column: Head}}, and the heading columns of tables that lie on their side."""
        self.head_rows, self.head_cols = {}, {}
        for sh in self.sheets:
            rows = self.by_sheet[sh]
            order = list(rows)
            got: dict = {}
            for k, r in enumerate(order):
                h = self._head_row(sh, rows, order, k, got)
                if h:
                    got[r] = h
            self.head_rows[sh] = got
            self.head_cols[sh] = self._head_col(sh, rows, got)

    def _head(self, i, x) -> Head:
        text = self._text(x) if isinstance(x.v, str) else x.v.strftime("%b %Y") if isinstance(x.v, (_dt.date, _dt.datetime)) else f"{x.v:g}" if x.num else ""
        return Head(i, text, W.period(x.v), W.case(text) if isinstance(x.v, str) else "", x)

    def _head_row(self, sh, rows, order, k, got) -> dict | None:
        cells = {c: x for c, x in rows[order[k]].items() if x.v is not None and x.v != ""}
        if len(cells) < 2:
            return None
        ps = {c: W.period(x.v) for c, x in cells.items()}
        runs = [(c, p) for c, p in sorted(ps.items()) if p]
        nums = [c for c, x in cells.items() if x.num and not ps[c]]
        if len(runs) >= 2 and not nums and len({p[0] for _, p in runs}) == 1:
            o = [p[1] for _, p in runs]
            steps = {b - a for a, b in zip(o, o[1:])}
            years = runs[0][1][0] == "Y" and all(cells[c].num for c, _ in runs)
            first = cells[min(cells)]
            named = first.c < runs[0][0] and W.kind(self._text(first)) and not self._text(first).lower().startswith(("year", "fy", "ann", "exercice", "سن"))
            if (min(steps) > 0 and (not years or (max(steps) <= 10 and (len(runs) >= 3 or not named)))) or (not years and len(steps) == 1):
                return _in_years({c: self._head(c, x) for c, x in cells.items()})
        if not got and not runs and len(nums) >= 3 and self._counted(cells, nums):   # Period | 0 | 1 | 2 | 3
            out = {c: self._head(c, x) for c, x in cells.items()}
            for c in nums:
                out[c].period = ("N", int(cells[c].v))
            return out
        texts = [c for c, x in cells.items() if isinstance(x.v, str) and (x.f is None or not ps[c])]
        if len(texts) < 2 or nums or len(texts) + len(runs) < len(cells):
            return None
        below = [rows[r] for r in order[k + 1:k + 4] if r - order[k] <= 4]
        if not any(x.num for b in below for c, x in b.items() if c in cells and c > min(cells)):
            return None
        above = rows.get(order[k - 1], {}) if k and order[k] - order[k - 1] == 1 else {}
        if any(x.num and not W.period(x.v) for c, x in above.items() if c in cells) and order[k - 1] not in got:
            ws = self.wb[sh]
            styled = sum(1 for c in texts if ws.cell(order[k], c).font is not None and (ws.cell(order[k], c).font.b or ws.cell(order[k], c).fill.fill_type))
            if styled < len(texts) / 2:
                return None                                    # a row of words inside a table ("Rating | A | BBB")
        return {c: self._head(c, x) for c, x in cells.items()}

    def _counted(self, cells, nums) -> bool:
        first = self._text(cells[min(cells)])
        vs = [cells[c].v for c in sorted(nums)]
        return bool(first) and W.step(first) and vs[0] in (0, 1) and all(b - a == 1 for a, b in zip(vs, vs[1:]))

    def _head_col(self, sh, rows, heads) -> dict:
        """{(first row, column): {row: Head}} for periods or cases that run down a column."""
        out, cols = {}, sorted({c for r in rows.values() for c in r})[:12]
        order = list(rows)
        for c in cols:
            run: list = []
            for r in order + [None]:
                x = rows[r].get(c) if r is not None else None
                p = W.period(x.v) if x is not None and x.c == c and x.r == r else None
                if run and (p is None or p[0] != run[-1][1][0] or p[1] <= run[-1][1][1] or r - run[-1][0] > 2 or r in heads):
                    if len(run) >= 3 and all(any(y.num for cc, y in rows[q].items() if cc > c) for q, _ in run[:3]):
                        out[run[0][0], c] = _in_years({q: self._head(q, rows[q][c]) for q, _ in run})
                    run = []
                if p is not None and r not in heads:
                    run.append((r, p))
        return out

    def header(self, sh: str, r: int, c: int) -> Head | None:
        """The heading above a cell."""
        best = None
        for hr, hs in self.head_rows.get(sh, {}).items():
            if hr >= r:
                break
            if c in hs:
                best = hs[c]
        return best

    def label(self, x: Cell) -> str:
        """The name of a cell's row: the nearest words to its left that are not a unit."""
        return self.row_name(x.sheet, x.r, x.c)[0]

    def name(self, x: Cell) -> str:
        """The name of the line a cell stands in, whichever way its table lies."""
        return next((ln.label for t, ln, _ in self.place.get(x.key, ()) if t.down), None) or self.label(x)

    def row_name(self, sh, r, c) -> tuple:
        """(name, unit cell, other words) of the row left of a column."""
        key = (sh, r, c)
        if key in self._labels:
            return self._labels[key]
        row = self.by_sheet.get(sh, {}).get(r, {})
        left = [(cc, y) for cc, y in row.items() if cc < c and y.c == cc]
        name = unit_ = ""
        rest = []
        for _, y in sorted(left, key=lambda t: t[0], reverse=True):
            t = self._text(y)
            if not t:
                continue
            if W.unit(t):
                unit_ = unit_ or t
            elif not name:
                name = t
            else:
                rest.append(t)
        for _, y in sorted((t for t in row.items() if t[0] > c and t[1].c == t[0])):
            t = self._text(y)
            if t and not unit_ and W.unit(t):
                unit_ = t
            elif t and not left:                               # a sheet written from right to left
                name = t if not name else name
        self._labels[key] = (name, unit_, " ".join(rest))
        return self._labels[key]

    def beside(self, x: Cell) -> str:
        """The words to the right of a figure: its type, source or note."""
        row = self.by_sheet.get(x.sheet, {}).get(x.r, {})
        return " | ".join(self._text(y) for c, y in sorted(row.items()) if c > x.c and y.c == c and self._text(y))

    def _note(self, sh) -> str:
        """The words at the top of a sheet, where its unit is given."""
        out = []
        for r, row in list(self.by_sheet[sh].items())[:5]:
            if r <= 8 and not any(x.num and not W.period(x.v) for x in row.values()):
                out += [self._text(x) for x in row.values() if self._text(x)]
            else:
                break
        return " | ".join(out)

    def section(self, sh, r, c) -> str:
        """The heading over a block of rows: the nearest row above that holds words alone."""
        rows = self.by_sheet.get(sh, {})
        for q in range(r - 1, max(0, r - 40), -1):
            row = rows.get(q)
            if row and not any(x.num for x in row.values()) and q not in self.head_rows.get(sh, {}):
                t = [self._text(x) for cc, x in row.items() if cc <= c and self._text(x)]
                if len(row) <= 2 and t:
                    return t[0]
        return ""

    # ---- tables
    def _tables(self) -> list:
        out = []
        for sh in self.sheets:
            rows, heads = self.by_sheet[sh], self.head_rows[sh]
            sideways = {(q, cc) for (_, c), hs in self.head_cols[sh].items() for q in hs for cc in range(c, c + 200)}
            hr = sorted(heads)
            for k, r in enumerate(hr):
                nxt = next((q for q in hr[k + 1:] if set(heads[q]) & set(heads[r])), None)
                hs = heads[r]
                first = min(c for c, h in hs.items())
                heads_ = {c: h for c, h in hs.items() if c > first or h.period}
                if hs[first].period and not any(h.period is None for h in hs.values()) and first == min(rows[r]):
                    heads_ = dict(hs)
                lines = []
                for q, row in rows.items():
                    if q <= r or (nxt and q >= nxt) or q in heads:
                        continue
                    cells = {c: row[c] for c in heads_ if c in row and row[c].num and (q, c) not in sideways}
                    if cells:
                        lab, _, _ = self.row_name(sh, q, min(cells))
                        lines.append(Line(q, lab, W.kind(lab), cells, self.section(sh, q, min(cells))))
                n_p, cases = sum(1 for h in heads_.values() if h.period), [h.case for h in heads_.values() if h.case]
                of = "period" if n_p >= 2 and not cases else "case" if cases and len(heads_) >= 2 else "period" if n_p >= 2 else "text"
                if lines:
                    out.append(Table(sh, False, of, heads_, lines))
            for (r0, c), hs in self.head_cols[sh].items():
                out += self._side(sh, rows, hs, c, "period")
            for hs, c in self._case_rows(sh, rows, heads):
                out += self._side(sh, rows, hs, c, "case")
        return out

    def _side(self, sh, rows, hs, c, of) -> list:
        lines, r0 = [], min(hs)
        top = {}
        for hr, x in self.head_rows[sh].items():
            if hr < r0:
                top = x
        stop = min((cc for (rr, cc), other in self.head_cols[sh].items() if cc > c and set(other) & set(hs)), default=10 ** 6)
        for cc in sorted({k for q in hs for k in rows[q] if c < k < stop}):
            cells = {q: rows[q][cc] for q in hs if cc in rows[q] and rows[q][cc].num}
            name = top[cc].text if cc in top else ""
            if cells and name:
                lines.append(Line(cc, name, W.kind(name), cells))
        return [Table(sh, True, of, hs, lines)] if lines else []

    def _case_rows(self, sh, rows, heads) -> list:
        """Cases that run down the side: rows named 'Base', 'Rates +200bps' under headings that name measures."""
        out, run, col = [], {}, None
        for r in list(rows) + [None]:
            row = rows[r] if r is not None else {}
            c = min((cc for cc, x in row.items() if self._text(x) and x.c == cc), default=None)
            t = self._text(row[c]) if c is not None else ""
            ok = r is not None and r not in heads and t and any(x.num for cc, x in row.items() if cc > c) and (not run or c == col)
            named = ok and W.case(t)
            if ok and (named or run):
                run[r], col = self._head(r, row[c]), c
                continue
            if len([h for h in run.values() if h.case]) >= 2 and any(h.case == "base" for h in run.values()):
                out.append((dict(run), col))
            run = {}
        return out

    # ---- names and units
    def named(self, x: Cell) -> tuple:
        """(measure in words, its kind, heading) of a cell, whichever way its table lies."""
        for t, ln, i in self.place.get(x.key, ()):
            if t.down:
                return ln.label, ln.kind, t.heads[i]
        lab, head = self.label(x), self.header(x.sheet, x.r, x.c)
        k = W.kind(lab)
        if head is not None and head.period is None and not head.case:
            hk = W.kind(head.text)
            if hk and (not k or hk in W.RATIOS) and hk not in ("value",):
                return (f"{lab}, {head.text}" if lab else head.text), hk, head
        return lab, k, head

    def called(self, x: Cell) -> str:
        """'EBITDA (2028)' for a message; the cell when it has no name."""
        lab, _, head = self.named(x)
        h = head.text if head is not None and (head.period or head.case) and head.text not in lab else ""
        lab = lab[:48].rstrip()
        return f"'{lab}' ({h[:24]})" if lab and h else f"'{lab}'" if lab else x.where

    def kind(self, x: Cell) -> str:
        return self.named(x)[1]

    @cached_property
    def _units(self) -> dict:
        return {}

    @cached_property
    def _monies(self) -> dict:
        return {}

    def unit(self, x: Cell) -> tuple:
        """(what it is: money, pct, x, days, count, bps or '', the currency and scale it states or None)."""
        if x.key not in self._units:
            self._units[x.key] = self._unit_of(x)
        return self._units[x.key]

    def _unit_of(self, x: Cell) -> tuple:
        name, unit_, _ = self.row_name(x.sheet, x.r, x.c)
        lab, k, head = self.named(x)
        own = W.unit(unit_) if unit_ else ""
        if not own and head is not None:
            own = W.unit(head.text) or ""
        cur, over = None, W.money_unit(head.text) if head is not None and not head.period else None
        for t in (unit_, lab if lab != name else "", name):
            cur = W.money_unit(t) if t else None
            if cur:
                break
        if over and (not cur or over[0] and cur[0] and over[0] != cur[0]):
            cur = over                                             # a list with a currency for each line and a column "Amount (USD)": the column says what it holds
        tail = lab[lab.rfind("(") + 1:].rstrip(") ") if "(" in lab else ""
        own = own or (W.unit(tail) if tail else "")
        fmt = str(x.fmt or "")
        if not own:
            own = "pct" if "%" in fmt or " % " in W.norm(lab) else "x" if '"x"' in fmt or fmt.endswith(("x", "\\x")) else "money" if cur else ""
        return own, cur

    def scale(self, x: Cell) -> tuple | None:
        """(currency, scale) of an amount: said at the cell, else at the top of its table or sheet."""
        return (self.money(x) or (None,))[0]

    def money(self, x: Cell) -> tuple | None:
        """((currency, scale), who says so) of an amount: "cell" (its row, its column or its unit), "format" (the currency its number format
        shows) or "sheet" (the head of its table or sheet). A format that hides thousands changes what the words mean: 5,000,000 shown as 5
        under "USD m" is held in dollars."""
        if x.key not in self._monies:
            self._monies[x.key] = self._money_of(x)
        return self._monies[x.key]

    def _money_of(self, x: Cell) -> tuple | None:
        own, cur = self.unit(x)
        if own in ("pct", "x", "days", "count", "bps"):
            return None
        shown, hides = W.format_unit(x.fmt)
        by = "cell"
        if not cur and shown:
            cur, by = shown, "format"
            above = self._over(x)
            if shown[1] == 1.0 and above and above[0] in ("", shown[0]):
                cur = shown[0], above[1]
        elif not cur and self.kind(x) in W.MONEY:
            cur, by = self._over(x), "sheet"
        if not cur:
            return None
        if hides > 1:
            if cur[1] % hides:
                return None
            cur = cur[0], cur[1] / hides
        return cur, by

    def _over(self, x: Cell) -> tuple | None:
        """The unit at the head of a table ("GBP m" in its corner, "Europe, EUR 000" over its rows), else at the top of the sheet."""
        for t in (self.section(*x.key), self._corner_of(x)):
            cur = W.money_unit(t) if t else None
            if cur:
                return cur
        return W.money_unit(self._notes[x.sheet])

    def _corner_of(self, x: Cell) -> str:
        """The words before the first heading of the table a cell stands in."""
        top = max((r for r, hs in self.head_rows.get(x.sheet, {}).items() if r < x.r and x.c in hs), default=None)
        if top is None:
            return ""
        row = self.by_sheet[x.sheet][top]
        first = min((c for c, h in self.head_rows[x.sheet][top].items() if h.period), default=0)
        return next((self._text(y) for c, y in sorted(row.items()) if c < first and self._text(y)), "")

    # ---- the typed figures
    def assumed(self) -> frozenset:
        """The typed figures that belong where they stand, whatever the sheet is called: a formula reads them and they are no gap in a row or
        column of formulas (a balance that a row starts from, a column of data, a list of assumptions), or they are the nothing of a period."""
        if not hasattr(self, "_assumed"):
            self._assumed = self.headings() | frozenset(x.key for x in self.cells.values() if x.typed and not self._gap(x) and (x.v == 0 or self.readers(x.key) and not self._result(x)))
        return self._assumed

    def headings(self) -> frozenset:
        """The typed numbers that head a row or a column: years and periods, a numbered list, and the axis of a table (figures side by side, with
        nothing above them, that the same formula below each one reads)."""
        if hasattr(self, "_headings"):
            return self._headings
        out = {h.cell.key for side in (self.head_rows, self.head_cols) for hs in side.values() for h in (x for g in hs.values() for x in g.values()) if h.period and h.cell.num}
        for down in (False, True):                                     # along a row, then down a column
            lines = defaultdict(dict)
            for x in self.cells.values():
                if x.typed:
                    lines[(x.sheet, x.c if down else x.r)][x.r if down else x.c] = x
            for at in lines.values():
                run: list = []
                for i in [*sorted(at), None]:
                    if run and (i is None or i != run[-1][0] + 1):
                        if len(run) >= 2 and self._heads([x for _, x in run], down):
                            out.update(x.key for _, x in run)
                        run = []
                    if i is not None:
                        run.append((i, at[i]))
        self._headings = frozenset(out)
        return self._headings

    def _heads(self, xs: list, down: bool) -> bool:
        vs = [x.v for x in xs]
        steps = [b - a for a, b in zip(vs, vs[1:])]
        first = all(self.cells.get((x.sheet, x.r - (not down), x.c - down)) is None or not self.cells[x.sheet, x.r - (not down), x.c - down].num for x in xs)
        if all(isinstance(v, int) for v in vs) and set(steps) in ({1}, {-1}) and (all(1950 <= v <= 2100 for v in vs) or down and first and len(vs) >= 3 and xs[0].c == min(self.by_sheet[xs[0].sheet][xs[0].r])):
            return True
        if not first or not (all(s > 0 for s in steps) or all(s < 0 for s in steps)):
            return False
        reads = []
        for x in xs:
            mine = [y for y in self.readers(x.key) if y.sheet == x.sheet and y.tree is not None and (y.r == x.r and y.c > x.c if down else y.c == x.c and y.r > x.r)]
            reads.append({_build(y) for y in mine})
        return bool(set.intersection(*reads)) and all(len(r) <= 12 for r in reads)

    def _gap(self, x: Cell) -> bool:
        """A typed figure where the cells beside it, along a row or a column, are worked out by one formula."""
        row = self.by_sheet[x.sheet][x.r]
        if x.v == 0 and sum(1 for y in row.values() if y.typed and y.v == 0) >= 2:
            return False                                           # paid every second week: nothing in the weeks between
        for dr, dc in ((0, 1), (1, 0)):
            at = [self.cells.get((x.sheet, x.r + k * dr, x.c + k * dc)) for k in (-2, -1, 1, 2)]
            s = [_far(y) if y is not None and y.tree is not None else None for y in at]
            if s[1] and s[1] in (s[0], s[2]) and (dc or not any(x.key in {z.key for z in self.reads(y)} for y, k in zip(at, s) if k)):
                return True                                        # down a statement a subtotal reads the line above it
            if dc and x.v and s[2] and s[2] == s[3] and x.key not in {y.key for y in self.reads(at[2])} and not self._data(x):
                return True
        return False

    def _data(self, x: Cell) -> bool:
        """The column of a figure holds typed figures as a rule: the year before the forecast, a list."""
        head = self.header(x.sheet, x.r, x.c)
        col = [y for y in (row.get(x.c) for row in self.by_sheet[x.sheet].values()) if y is not None and y.num]
        return head is not None and W.actual(head.text) or sum(y.typed for y in col) >= 0.4 * len(col) and len(col) >= 3

    def _result(self, x: Cell) -> bool:
        """A figure named as a total or a result, on its own among formulas."""
        after = self.cells.get((x.sheet, x.r, x.c + 1))
        if not (W.total(self.name(x)) or self.kind(x) in _RESULTS) or after is not None and after.tree is not None and x.key in {y.key for y in self.reads(after)}:
            return False                                           # or the balance that the next period starts from
        near = [self.cells.get((x.sheet, x.r + d, x.c)) for d in (-1, 1)]
        head = self.header(x.sheet, x.r, x.c)
        return any(y is not None and y.f for y in near) and not (head is not None and W.actual(head.text))

    def is_ratio(self, x: Cell) -> bool:
        own, cur = self.unit(x)
        if cur or own in ("money", "count", "days"):
            return False
        return own in ("pct", "x", "bps") or (self.kind(x) in W.RATIOS and x.num and abs(x.v) < 200)

    def is_money(self, x: Cell) -> bool:
        own, cur = self.unit(x)
        if own in ("pct", "x", "days", "count", "bps"):
            return False
        return bool(cur) or own == "money" or self.kind(x) in W.MONEY


def _far(x: Cell) -> str:
    """A formula by the distance of the cells it reads: the same for a formula and its copy."""
    out = []
    for n in walk(x.tree):
        out.append(f"{n[1] if n[1] != x.sheet else ''}{[v if fix else v - o for v, o, fix in zip(n[2:6], (x.r, x.c, x.r, x.c), n[6])]}" if n[0] == "r" else
                   f"{n[1]}" if n[0] in "nsbou" else f"{n[1]}{len(n[2])}" if n[0] == "f" else "x")
    return " ".join(out)


def _build(x: Cell) -> str:
    """What a formula does, whichever cells it reads: a script writes 'Our case'!B10 into every column of a table where a copy would say $B$10."""
    return " ".join(n[1] or "." if n[0] == "r" else f"{n[1]}{len(n[2])}" if n[0] == "f" else f"{n[1]}" if n[0] in "nsbou" else "x" for n in walk(x.tree))


def assumed(wb, heads: bool = False) -> frozenset:
    """{(sheet, row, column)} of the typed figures of a workbook that belong where they stand (Book.assumed), or with `heads` of those that head
    a row or column (Book.headings); none when it can't be read."""
    if not hasattr(wb, "_mh_assumed"):
        try:
            b = Book(wb)
            wb._mh_assumed = (frozenset(), frozenset()) if b.too_big else (b.assumed(), b.headings())
        except Exception as e:  # noqa: BLE001 - the rules that ask then judge as they did before
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "sheets.graph.assumed")
            wb._mh_assumed = frozenset(), frozenset()
    return wb._mh_assumed[heads]


def _in_years(heads: dict) -> dict:
    """Dates as the months or years they close: 31 March 2027, 31 March 2028 are the years 2027 and 2028."""
    at = [h for _, h in sorted(heads.items()) if h.period]
    if at[0].period[0] == "D":
        days = [_dt.date.fromordinal(h.period[1]) for h in at]
        months = [d.year * 12 + d.month for d in days]
        if any(b <= a for a, b in zip(months, months[1:])):
            return heads
        for h, m in zip(at, months):
            h.period = ("M", m)
    if at[0].period[0] == "M" and all(b.period[1] - a.period[1] == 12 for a, b in zip(at, at[1:])) and at[0].period[1] > 1900 * 12:
        for h in at:
            h.period = ("Y", (h.period[1] - 1) // 12)
    return heads


_RESULTS = frozenset(("ebitda", "ebit", "ebt", "gross_profit", "net_income", "ev", "equity_value", "irr", "moic", "npv", "per_share", "fcf", "cfads", "tv", "tv_pv", "dscr", "icr"))


def is_check(x: Cell) -> bool:
    """A cell that answers yes or no: TRUE, 'OK', 'Pass', or a comparison."""
    if x.tree is None:
        return False
    t = x.tree
    if t[0] == "o" and t[1] in _LEVELS[0]:
        return True
    return t[0] == "f" and (t[1] in ("AND", "OR", "NOT") or (t[1] == "IF" and isinstance(x.v, str) and verdict(x.v) is not None)) or isinstance(x.v, bool)


_GOOD = frozenset(W._phrases("ok|okay|pass|passed|true|yes|met|complies|compliant|balanced|balances|tie|ties|holds|oui|conforme|respecte|نعم|سليم|متوازن|مطابق|ملتزم|within limit|in compliance"))
_BAD = frozenset(W._phrases("error|fail|failed|false|no|breach|breached|not met|not ok|check|review|mismatch|unbalanced|out of balance|non|non conforme|erreur|لا|خطا|غير مطابق|غير متوازن|اخلال|مخالف|خرق"))


def _one(wb, n):
    """The one cell a reference names, or None."""
    if n[0] != "r" or n[7] and n[2:4] != n[4:6] or n[1] not in wb.sheetnames or not hasattr(wb[n[1]], "cell"):
        return None
    return wb[n[1]].cell(n[2], n[3])


def ties(wb, formula: str, sheet: str, deeper: bool = True) -> bool:
    """The formula asks whether two figures are the same: =B12=C12, ABS(B12-C12)<0.01, or a cell that holds that difference.
    A limit that is met or missed (=IF(B14>=0,...)) is a result of the model, not a check that must hold."""
    def tree(f, at):
        try:
            return _Parser(str(f)[1:], at, _names(wb)).whole() if isinstance(f, str) and f.startswith("=") else None
        except (Unsupported, RecursionError, ValueError, IndexError):
            return None

    def gap(n) -> bool:                                 # the size of a difference between two figures, not of a rate against 1
        if n[0] == "f" and n[1] in ("ABS", "ROUND") and n[2]:
            parts = [m for _, m in terms(n[2][0])]
            return n[1] == "ROUND" and gap(n[2][0]) or n[1] == "ABS" and not any(m[0] == "n" and m[1] for m in parts)
        at = _one(wb, n)
        t = tree(at.value, at.parent.title) if at is not None else None
        return t is not None and gap(t)

    t = tree(formula, sheet)
    if t is None:
        return False
    for n in walk(t):
        if n[0] == "o" and n[1] == "=" and not {n[2][0], n[3][0]} & {"s", "b"}:
            return True
        if n[0] == "o" and (n[1] in ("<", "<=") and gap(n[2]) or n[1] in (">", ">=") and gap(n[3])):
            return True
    if deeper and t[0] == "f" and t[1] == "IF" and (at := _one(wb, t[2][0])) is not None:      # =IF(C5,"OK","CHECK")
        return ties(wb, at.value, at.parent.title, False)
    return False


def verdict(v) -> bool | None:
    """What a check says: True (it holds), False (it does not), None (neither)."""
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and 0 < len(v) <= 40:
        n = W.norm(v)
        if any(p in n for p in _BAD):
            return False
        if any(p in n for p in _GOOD):
            return True
    return None
