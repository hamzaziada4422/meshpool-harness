"""A workbook read as a graph: cells, their formulas as trees, what each formula reads, and what a figure is called (its measure, period and
case) from the labels of its row and column. logic.py and shake.py reason on this; nothing here says what is right or wrong.

A table can lie either way: years or cases across the top with a measure in each row, or down the side with a measure in each column. Both
are read into the same shape, a Table of Lines, so no check has to know which way a sheet was laid out."""
from __future__ import annotations

import datetime as _dt
import math
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from urllib.parse import unquote

from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

from engines.sheets import words as W
from meshpool_harness.xl_cells import is_error
from meshpool_harness.xl_eval import Unsupported, _names

MAX_CELLS = 1_500_000                     # cells in the file, the empty ones that only have a format with them, as they take as long to read; above it nothing is tested, and shake.check says so. At a million: 45 seconds and 1.8 GB (30 Dec 2026)
MAX_RANGE = 200_000


# ------------------------------------------------------------------------------------------------ formulas as trees
# ("n", 1.5)  ("s", "OK")  ("b", True)  ("r", sheet, r1, c1, r2, c2, "rRcC" absolute marks, is a range)  ("o", op, a, b)  ("u", op, a)
# ("f", "SUM", [args])  ("x",) an argument left out  ("e", "#REF!") an error  ("k", "rate", 0.25) a name that holds a figure and no cell
# ("v", "x") a step that LET or LAMBDA names, or a figure of another file. Several areas are ("f", "UNION", [areas]); a list {1,2;3,4} is
# ("f", "{}", [figures], (rows, columns))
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


ROWS, COLUMNS = 1_048_576, 16_384          # of a sheet


@lru_cache(maxsize=1 << 16)                 # the same corners stand in the formulas of every sheet
def _corner(a: str) -> tuple:
    ac = a.startswith("$")
    a = a[1:] if ac else a
    i = 0
    while i < len(a) and a[i].isalpha():
        i += 1
    col, row = a[:i], a[i:]
    ar = row.startswith("$")
    row = row.lstrip("$")
    return _col(col), int(row) if row else 0, ac or not col, ar or not row


def ref(text: str, here: str) -> tuple:
    """A reference as a node: B2, $B$2:D9, 'Q1''s P&L'!B2, the whole columns B:D and the whole rows 7:9."""
    sh, bang, rng = text.rpartition("!")
    sh = _bare_sheet(sh) if bang else here
    a, _, b = rng.partition(":")
    c1, r1, ac1, ar1 = _corner(a)
    c2, r2, ac2, ar2 = _corner(b) if b else (c1, r1, ac1, ar1)
    if not (r1 and r2 and c1 and c2):
        if not b or bool(r1) != bool(r2) or bool(c1) != bool(c2) or not (r1 or c1):
            raise ValueError(text)
        r1, r2, c1, c2 = r1 or 1, r2 or ROWS, c1 or 1, c2 or COLUMNS
    if max(r1, r2) > ROWS or max(c1, c2) > COLUMNS:
        raise ValueError(text)
    return ("r", sh, min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2), (ar1, ac1, ar2, ac2), bool(b))


def _bare_sheet(sh: str) -> str:
    return sh[1:-1].replace("''", "'") if sh.startswith("'") else sh


def quoted(sheet: str) -> str:
    """A sheet's name as a formula writes it: 'Q1''s P&L'."""
    return sheet if _PLAIN.fullmatch(sheet) and not _LIKE_A_CELL.fullmatch(sheet) else "'" + sheet.replace("'", "''") + "'"


_PLAIN, _LIKE_A_CELL = re.compile(r"[^\W\d][\w.]*"), re.compile(r"[A-Za-z]{1,3}\d+|[Rr]\d*[Cc]\d*|TRUE|FALSE", re.I)
_SHEET = r"(?:'(?:[^']|'')+'|\[[^\[\]]+\](?:[^\W\d][\w.]*)?|[^\W\d][\w.]*(?::[^\W\d][\w.]*)?)!"
_AT = r"\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?|\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}|\$?\d+:\$?\d+"
_WORD = r"(?:[^\W\d]|\\)[\w.?\\]*"
_TOKEN = re.compile(rf"""
    \s*(?:
      (?P<ref>(?:{_SHEET})?(?:{_AT})(?![\w.(\[]))
     |(?P<str>"(?:[^"]|"")*")
     |(?P<num>\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)
     |(?P<bool>(?:TRUE|FALSE)(?![\w.(]))
     |(?P<name>[A-Za-z_][\w.]*(?=\s*\())
     |(?P<err>(?:{_SHEET})?\#(?:REF!(?:{_AT})?|DIV/0!|VALUE!|NAME\?|N/A|NUM!|NULL!|SPILL!|CALC!|FIELD!|BLOCKED!|CONNECT!|BUSY!|UNKNOWN!|GETTING_DATA))
     |(?P<table>(?:{_SHEET})?(?:{_WORD})?\[(?:[^\[\]']|'.|\[(?:[^\[\]']|'.)*\])*\](?!!|[^\W\d]))
     |(?P<ident>(?:{_SHEET})?{_WORD})
     |(?P<op><>|<=|>=|[-+*/^&=<>%(),:;{{}}@\#])
    )""", re.X | re.I)
_OPERAND = frozenset(("ref", "ident", "table", "err"))


def _tokens(s: str) -> list:
    out, i, s, match = [], 0, s.rstrip(), _TOKEN.match
    end = len(s)
    while i < end:
        m = match(s, i)
        if not m or m.end() == i:
            raise Unsupported(s[i:i + 12])
        i, kind = m.end(), m.lastgroup
        out.append((kind, m[kind]))
    return out


class Names(dict):
    """What a formula can call by a name: {NAME: its definition} for the whole workbook, the names of single sheets, the tables, the sheets
    in their order and the other files."""

    def __init__(self, wb):
        super().__init__()
        self.local, self.tables, self.links, self.trees = {}, {}, [], {}
        self.sheets = {ws.title.casefold(): ws.title for ws in wb.worksheets}
        for k, d in _defined(wb):
            self[k.upper()] = str(d.attr_text or "").removeprefix("=")
        for ws in wb.worksheets:
            for k, d in _defined(ws):
                self.local[ws.title, k.upper()] = str(d.attr_text or "").removeprefix("=")
            for t in getattr(ws, "tables", {}).values():
                self.tables[str(t.displayName or t.name).upper()] = (ws, t)
        for x in getattr(wb, "_external_links", ()):
            self.links.append(unquote(str(getattr(getattr(x, "file_link", None), "Target", "") or "")).replace("\\", "/").rpartition("/")[2])

    def definition(self, name: str, sheet: str) -> str | None:
        return self.local.get((sheet, name.upper()), self.get(name.upper()))

    def said(self) -> tuple:
        """Everything here that the reading of a formula rests on: where two workbooks say the same, the same formula in the same cell reads the same."""
        def heads(ws, t) -> tuple:
            try:
                _, _, r, c1, _, c2 = ref(str(t.ref), "")[:6]
            except ValueError:
                return ()
            return tuple(str(ws._cells[r, c].value) for c in range(c1, c2 + 1) if (r, c) in ws._cells)
        tables = tuple((k, ws.title, str(t.ref), t.headerRowCount, t.totalsRowCount, tuple(c.name for c in getattr(t, "tableColumns", ())), heads(ws, t)) for k, (ws, t) in self.tables.items())
        return tuple(self.sheets.values()), tuple(self.items()), tuple(self.local.items()), tuple(map(str, self.links)), tables

    def cells(self) -> set:
        """The cells that have a name of their own."""
        out = set()
        for sheet, text in [*(("", t) for t in self.values()), *((s, t) for (s, _), t in self.local.items())]:
            try:
                n = _Parser(text, sheet, self).whole()
            except _NO_FORMULA:
                continue
            if n[0] == "r" and n[2:4] == n[4:6]:
                out.add(n[1:4])
        return out

    def file(self, sheet: str) -> str:
        """The other file a reference names: '[Budget.xlsx]Sheet1' or, as Excel keeps it, '[1]Sheet1'."""
        f = sheet[sheet.index("[") + 1:].partition("]")[0]
        known = f.isdigit() and 0 < int(f) <= len(self.links) and self.links[int(f) - 1]
        return known or (f"link {f}" if f.isdigit() else f)


def _defined(owner) -> list:
    d = getattr(owner, "defined_names", None) or {}
    return list(d.items()) if hasattr(d, "items") else [(x.name, x) for x in d.definedName]       # older openpyxl: a list


def _table_parts(inside: str) -> tuple:
    """([Qty]:[Price] and #This Row of a table reference) -> ({"#this row"}, ["Qty", "Price"])."""
    s, what, cols = inside.strip(), set(), []
    if s.startswith("@"):
        what.add("#this row")
        s = s[1:].strip()
    for part in re.findall(r"\[((?:[^\[\]']|'.)*)\]", s) if s.startswith("[") else [s] if s else []:
        if part.strip().startswith("#"):
            what.add(part.strip().lower())
        elif part.startswith("@"):
            what.add("#this row")
            cols += [part[1:]] if part[1:] else []
        else:
            cols.append(part)
    return what, [re.sub(r"'(.)", r"\1", c) for c in cols]


_ANY_HEAD = frozenset(("value", "amount", "figure", "input", "valeur", "montant", "القيمة", "قيمة", "المبلغ"))      # headings that say nothing of what a figure is


def _heading(v) -> str:
    return " ".join(str("" if v is None else v).replace("_x000a_", " ").split()).casefold()


class _Parser:
    """`names`: a Names, or {NAME: reference}. `at`: (row, column) of the formula, for the row of a table and for names that move with the cell.
    `notes` holds, after whole(), how the names in the formula read ("is") and what can't be followed from here ("left")."""

    def __init__(self, text: str, here: str, names: dict, at: tuple | None = None, deep: int = 0, scope: str | None = None):
        self.t, self.i, self.here, self.names, self.at, self.deep = _tokens(text), 0, here, names, at, deep
        self.scope = here if scope is None else scope              # the sheet whose own names count; a name of the whole workbook knows none
        self.notes, self.own, self.moves = [], set(), False

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def eat(self, want=None):
        t = self.peek()
        if want is not None and t != ("op", want):
            raise Unsupported(want)
        self.i += 1
        return t

    def left(self, text: str) -> None:
        self.notes.append(("left", text))

    def whole(self):
        a = self.level(0)
        while self.deep and self.peek() == ("op", ","):          # a name over several areas
            self.eat()
            a = _union(a, self.level(0))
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
        """An operand with what joins references: A1:B2, the space between two of them, the # of a spilled array."""
        a = self.one()
        while self.i < len(self.t):
            kind, val = self.t[self.i]
            if kind == "op" and val == ":":
                self.eat()
                bare = self.peek()[0] == "ref" and "!" not in str(self.peek()[1])
                b = self.one()
                if bare and a[0] == b[0] == "r":               # Model!B2 : D2 with spaces: the second corner is on the sheet of the first
                    b = (*b[:1], a[1], *b[2:])
                a = ("r", *a[1:2], min(a[2], b[2]), min(a[3], b[3]), max(a[4], b[4]), max(a[5], b[5]), (*a[6][:2], *b[6][2:]), True) if a[0] == b[0] == "r" and a[1] == b[1] else ("f", ":", [a, b])
            elif kind == "op" and val == "#":
                self.eat()
                a = ("f", "ANCHORARRAY", [a])
            elif kind in _OPERAND and a[0] in "rfe":
                a = _cross(a, self.one())
                if a == ("e", "#NULL!"):
                    self.left("two ranges with a space between them that share no cell")
            else:
                break
        return a

    def one(self):
        kind, val = self.eat()
        if kind == "num":
            return ("n", float(val))
        if kind == "str":
            return ("s", val[1:-1].replace('""', '"'))
        if kind == "bool":
            return ("b", val.upper() == "TRUE")
        if kind == "ref":
            return self.place(val)
        if kind == "ident":
            sh, bang, name = val.rpartition("!")
            return self.name(name, _bare_sheet(sh) if bang else None)
        if kind == "table":
            return self.table(val)
        if kind == "err":
            code = val[val.index("#"):]
            code = "#REF!" if code.upper().startswith("#REF!") else code.upper()
            if code == "#REF!":
                self.left("a reference whose cell was deleted (#REF!)")
            return ("e", code)
        if kind == "name":
            return self.call(val)
        if val == "(":
            a = self.level(0)
            while self.peek() == ("op", ","):
                self.eat()
                a = _union(a, self.level(0))
            self.eat(")")
            return a
        if val == "{":
            return self.constants()
        if val == "@":
            return self.single(self.atom())
        raise Unsupported(str(val))

    def constants(self):
        rows = [[]]
        while True:
            rows[-1].append(self.unary())
            sep = self.eat()[1]
            if sep == ";":
                rows.append([])
            elif sep == "}":
                break
            elif sep != ",":
                raise Unsupported(str(sep))
        if len({len(r) for r in rows}) != 1:
            raise Unsupported("{}")
        return ("f", "{}", [v for r in rows for v in r], (len(rows), len(rows[0])))

    def single(self, a):
        return a if a[0] != "r" or not a[7] else ("f", "SINGLE", [a])

    def call(self, val: str):
        f = val.upper().removeprefix("_XLFN.").removeprefix("_XLWS.")
        args, own = [], set(self.own)
        self.eat("(")
        if self.peek() != ("op", ")"):
            while True:
                if self.peek() in _LEFT_OUT:
                    args.append(("x",))
                elif f in ("LET", "LAMBDA") and self.peek()[0] == "ident" and self.t[self.i + 1:self.i + 2] == [("op", ",")] and (f == "LAMBDA" or not len(args) % 2):
                    word = self.eat()[1]                       # the formula's own name for a step
                    self.own.add(word.upper())
                    args.append(("v", word))
                else:
                    args.append(self.level(0))
                if self.peek() != ("op", ","):
                    break
                self.eat()
        self.eat(")")
        self.own = own
        if f == "SINGLE" and len(args) == 1:
            return self.single(args[0])
        if f == "INDIRECT" and len(args) == 1 and args[0][0] == "s":
            n = self.written(args[0][1])
            if n is not None:
                return n
        if f in ("INDIRECT", "OFFSET"):
            self.left(f"{f} picks its cells by figures or words, so they can change with the workbook")
        if f in _FLAT and any(a[0] == "f" and a[1] == "UNION" for a in args):
            args = [b for a in args for b in (a[2] if a[0] == "f" and a[1] == "UNION" else [a])]
        return ("f", f, args)

    def written(self, text: str):
        """The reference in INDIRECT("Inputs!B2"); it never moves with a copy."""
        try:
            n = _Parser(text, self.here, self.names, self.at).whole()
        except _NO_FORMULA:
            return None
        return (*n[:6], (True,) * 4, n[7]) if n[0] == "r" else None

    # ---- what an operand stands for
    def place(self, val: str):
        try:
            n = ref(val, self.here)
        except ValueError:                                     # ABCD1 and XFE1 are no cells: they can be names
            sh, bang, name = val.rpartition("!")
            return self.name(name, _bare_sheet(sh) if bang else None)
        if "!" in val and isinstance(self.names, Names):
            sheet = self.names.sheets.get(n[1].casefold())
            if sheet is not None:
                n = (n[0], sheet, *n[2:])
            elif "[" in n[1]:
                self.left(f"{val.rpartition('!')[2]} on the sheet '{n[1].rpartition(']')[2]}' of another file, {self.names.file(n[1])}")
            elif ":" in n[1]:
                return self.through(n)
            else:
                self.left(f"{val}: this workbook has no sheet '{n[1]}'")
        return self.moved(n) if self.deep else n

    def moved(self, n):
        """An address without $ in the definition of a name counts from A1: it moves with the cell that uses the name."""
        if all(n[6]):
            return n
        self.moves = True
        if self.at is None:
            return n
        (r, c), (ar1, ac1, ar2, ac2) = self.at, n[6]
        r1, r2 = (v if fix else (v + r - 2) % ROWS + 1 for v, fix in ((n[2], ar1), (n[4], ar2)))
        c1, c2 = (v if fix else (v + c - 2) % COLUMNS + 1 for v, fix in ((n[3], ac1), (n[5], ac2)))
        return ("r", n[1], min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2), n[6], n[7])

    def through(self, n):
        """Jan:Dec!B5, the same place on every sheet from one to the other."""
        order = list(self.names.sheets)
        a, b = (s.casefold() for s in n[1].split(":", 1))
        if a not in order or b not in order:
            raise Unsupported(n[1])
        i, j = sorted((order.index(a), order.index(b)))
        return _many([("r", self.names.sheets[s], *n[2:]) for s in order[i:j + 1]])

    def name(self, word: str, sheet: str | None = None):
        names, key = self.names, word.upper()
        if key in self.own or key.startswith("_XLPM."):
            return ("v", word)
        if not isinstance(names, Names):
            if not names.get(key):
                raise Unsupported(word)
            return ref(names[key], self.here)
        if sheet is not None and "[" in sheet:
            self.left(f"the name '{word}' of another file, {names.file(sheet)}")
            return ("v", word)
        home = names.sheets.get(sheet.casefold(), sheet) if sheet is not None else self.scope
        text = names.definition(key, home)
        if text is None:
            if key in names.tables:
                return self.table(word)
            on = next((s for s, k in names.local if k == key), None)
            self.left(f"'{word}' is no name of this workbook" if on is None else f"the name '{word}' is known on the sheet '{on}' alone")
            return ("e", "#NAME?")
        scope = home if (home, key) in names.local else ""
        got = names.trees.get((text, self.here, scope))
        if got is None:
            if self.deep > 20:
                raise Unsupported(word)
            p = _Parser(text, self.here, names, self.at, self.deep + 1, scope)
            got = p.whole(), p.notes
            if p.moves:
                self.moves = True
            else:
                names.trees[text, self.here, scope] = got
        tree, notes = got
        if tree == ("e", "#REF!"):
            self.left(f"the name '{word}' points nowhere (#REF!)")
            return tree
        self.notes += [("is", f"{word} is {text}"), *notes]
        if tree[0] == "u" and tree[2][0] == "n":
            tree = ("n", tree[2][1] / 100)
        return ("k", word, tree[1]) if tree[0] in "nsb" else tree

    def table(self, val: str):
        """tab[Amount], tab[[#This Row],[Qty]], tab[[Qty]:[Price]], [@Qty] inside the table: by the place of the table and its headings."""
        names = self.names
        if not isinstance(names, Names):
            raise Unsupported(val)
        name, _, inside = val.partition("[")
        if "!" in name:
            self.left(f"{val}: a table of another file")
            return ("v", val)
        what, cols = _table_parts(inside[:-1])
        if name:
            ws, t = names.tables.get(name.upper(), (None, None))
        else:
            ws, t = next(((w, t) for w, t in names.tables.values() if self.at and w.title == self.here and _inside(self.at, ref(t.ref, ""))), (None, None))
        if t is None:
            self.left(f"{val}: this workbook has no table '{name}'" if name else f"{val}: the formula stands in no table")
            return ("e", "#REF!")
        _, _, top, c1, bottom, c2 = ref(t.ref, "")[:6]
        head, foot = 1 if t.headerRowCount is None else t.headerRowCount, t.totalsRowCount or 0
        if cols:
            known = [_heading(ws._cells[top, c].value) if head and (top, c) in ws._cells else "" for c in range(c1, c2 + 1)]
            for k, c in enumerate(getattr(t, "tableColumns", ())[:len(known)]):
                known[k] = known[k] or _heading(c.name)
            gone = [c for c in cols if _heading(c) not in known]
            if gone:
                self.left(f"{val}: the table '{t.displayName}' has no column '{gone[0]}'")
                return ("e", "#REF!")
            at = [c1 + known.index(_heading(c)) for c in cols]
            c1, c2 = min(at), max(at)
        first, last = top + head, bottom - foot
        if "#this row" in what:
            if self.at is None or not first <= self.at[0] <= last:
                self.left(f"{val}: the formula stands in no row of the table '{t.displayName}'")
                return ("e", "#VALUE!")
            self.moves = True
            return ("r", ws.title, self.at[0], c1, self.at[0], c2, (False, True, False, True), c1 != c2)
        if what - {"#data"}:
            spans = {"#all": (top, bottom), "#headers": (top, top + head - 1), "#totals": (bottom - foot + 1, bottom), "#data": (first, last)}
            if not what <= set(spans):
                raise Unsupported(val)
            first, last = min(spans[w][0] for w in what), max(spans[w][1] for w in what)
        if first > last:
            self.left(f"{val}: the table '{t.displayName}' has no such row")
            return ("e", "#REF!")
        self.notes.append(("is", f"{val} is {quoted(ws.title)}!{letters(c1)}{first}:{letters(c2)}{last}"))
        return ("r", ws.title, first, c1, last, c2, (True,) * 4, (first, c1) != (last, c2) or not cols or what <= {"#data"})


def _many(ns: list):
    return ns[0] if len(ns) == 1 else ("f", "UNION", ns)


def _union(a, b):
    return ("f", "UNION", [m for n in (a, b) for m in (n[2] if n[0] == "f" and n[1] == "UNION" else [n])])


def _cross(a, b):
    """What two references share."""
    if a[0] != "r" or b[0] != "r" or a[1] != b[1]:
        return ("f", "SHARED", [a, b])
    r1, c1, r2, c2 = max(a[2], b[2]), max(a[3], b[3]), min(a[4], b[4]), min(a[5], b[5])
    if r1 > r2 or c1 > c2:
        return ("e", "#NULL!")
    return ("r", a[1], r1, c1, r2, c2, tuple(x and y for x, y in zip(a[6], b[6])), (r1, c1) != (r2, c2))


def _inside(at: tuple, n: tuple) -> bool:
    return n[2] <= at[0] <= n[4] and n[3] <= at[1] <= n[5]


def _fixed(n):
    """A tree whose addresses don't move: every cell of an array formula reads the same cells."""
    if n[0] == "r":
        return (*n[:6], (True,) * 4, n[7])
    if n[0] == "o":
        return ("o", n[1], _fixed(n[2]), _fixed(n[3]))
    if n[0] == "u":
        return ("u", n[1], _fixed(n[2]))
    return ("f", n[1], [_fixed(a) for a in n[2]], *n[3:]) if n[0] == "f" else n


_NO_FORMULA = (Unsupported, RecursionError, ValueError, IndexError)
_LEFT_OUT = (("op", ","), ("op", ")"))
_FLAT = frozenset("SUM AVERAGE AVERAGEA MIN MINA MAX MAXA COUNT COUNTA PRODUCT MEDIAN SUMSQ GEOMEAN HARMEAN AND OR XOR STDEV STDEV.S STDEV.P STDEVP VAR VAR.S VAR.P VARP NPV SUBTOTAL AGGREGATE CONCAT".split())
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
    __slots__ = ("sheet", "r", "c", "raw", "f", "tree", "v", "fmt", "refs", "_name", "_named", "_unit", "_money")      # the last four: what Book worked out about it

    def __init__(self, sheet, r, c, raw, v, fmt):
        self.sheet, self.r, self.c, self.raw, self.v, self.fmt = sheet, r, c, raw, v, fmt
        self.f = raw if isinstance(raw, str) and raw.startswith("=") and len(raw) > 1 else None
        self.tree, self.refs = None, ()
        self._name = self._named = self._unit = self._money = None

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
        v = self.v
        kind = type(v)                     # asked millions of times in a large workbook, so the plain cases come first
        return True if kind is int else math.isfinite(v) if kind is float else False if v is None or kind is str or kind is bool else isinstance(v, (int, float)) and math.isfinite(v)

    @property
    def typed(self) -> bool:
        return self.f is None and self.num

    @property
    def given(self) -> bool:
        """A figure that hangs on no cell: a typed one, or one worked out of typed figures alone (=1200*12)."""
        return self.num and (self.f is None or self.tree is not None and all(n[0] in "nou" or n[:2] == ("f", "SUM") for n in walk(self.tree)))

    @property
    def link(self):
        """The one cell a formula only points at (=Inputs!C5), else None."""
        t = self.tree
        return t if t is not None and t[0] == "r" and not t[7] else None


@dataclass
class Area:
    """An array formula or a data table and the cells it fills."""
    r1: int
    c1: int
    r2: int
    c2: int
    f: str
    many: bool                             # more than one cell
    tree: tuple | None = None              # of a data table: it has no formula to read


def _data_table(sheet: str, r1: int, c1: int, r2: int, c2: int, f) -> tuple:
    """What a data table reads: the cells it puts its headings into, the headings, and the formulas it works out again."""
    fix = (True,) * 4
    n = [("r", sheet, *ref(str(a), "")[2:6], fix, False) for a in (f.r1, f.r2) if a]
    n += [("r", sheet, r1 - 1, c1, r1 - 1, c2, fix, True)] if r1 > 1 else []
    n += [("r", sheet, r1, c1 - 1, r2, c1 - 1, fix, True)] if c1 > 1 else []
    n += [("r", sheet, r1 - 1, c1 - 1, r1 - 1, c1 - 1, fix, False)] if str(f.dt2D).lower() in ("1", "true") and r1 > 1 and c1 > 1 else []
    return "f", "TABLE", n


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


class _Blocks:
    """The ranges that formulas read on one sheet, so that those around a cell are found without looking at them all. Each range is laid out in
    blocks of 1, 2, 4, 8 ... rows by 1, 2, 4, 8 ... columns; a cell stands in one block of each size."""

    def __init__(self, ranges: dict):
        self.readers = list(ranges.values())                       # by the number of the range, in the order they were first read
        self.held: dict = defaultdict(list)                        # block -> the numbers of the ranges that hold all of it
        for k, (r1, c1, r2, c2) in enumerate(ranges):
            wide = _halves(c1, c2)
            for i, r in _halves(r1, r2):
                for j, c in wide:
                    self.held[i, j, r, c].append(k)
        self.sizes = sorted({at[:2] for at in self.held})

    def around(self, r: int, c: int) -> list:
        """The blocks a cell stands in, of those that some range holds."""
        return [at for i, j in self.sizes if (at := (i, j, r >> i, c >> j)) in self.held]


def _halves(a: int, b: int) -> list:
    """The lines a to b as few blocks of a power of two: [(the power, the number of the block)]."""
    out, k, b = [], 0, b + 1
    while a < b:
        if a & 1:
            out.append((k, a))
            a += 1
        if b & 1:
            b -= 1
            out.append((k, b))
        a, b, k = a >> 1, b >> 1, k + 1
    return out


_ONCE: ContextVar = ContextVar("graph_once", default=None)


@contextmanager
def once():
    """While one file is checked, several readers each open it and make a Book of it: the check of the workbook rules, the logic, the questions on
    sources. In here a formula is taken apart once for all of them, and assumed() is worked out once (31 Dec 2026: 142,000 formulas were read five
    times over in one check). Nothing is kept afterwards."""
    if _ONCE.get() is not None:
        yield
        return
    here = _ONCE.set({})
    try:
        yield
    finally:
        _ONCE.reset(here)


def kept(key, make):
    """make(), worked out once for a key while once() lasts."""
    known = _ONCE.get()
    if known is None:
        return make()
    if key not in known:
        known[key] = make()
    return known[key]


_A_CELL = re.compile(rb"<(?:\w+:)?c[ >/]")


_EMPTY_CELL = re.compile(rb"<(?:\w+:)?c(?: [^<>]*)?(?:/>|>\s*</(?:\w+:)?c>)")


def _count(z, part) -> tuple[int, int]:
    """(the cells of a sheet, those of them that are empty and only have a format). In pieces: the whole of a large sheet at once holds up every other thread, and a signal to end the process with them."""
    n, empty, end = 0, 0, b""
    with z.open(part) as src:
        while piece := src.read(1 << 20):
            text = end + piece
            last = max(text.rfind(b"<c ", -100_000), text.rfind(b":c ", -100_000))
            cut = text.rfind(b"<", 0, last + 1) if last >= 0 else text.rfind(b"<")      # a cell that goes on in the next piece is counted there
            end = text[cut:] if cut >= 0 else b""
            n += len(_A_CELL.findall(text, 0, max(cut, 0)))
            empty += len(_EMPTY_CELL.findall(text, 0, max(cut, 0)))
    return n + len(_A_CELL.findall(end)), empty + len(_EMPTY_CELL.findall(end))


def cells_in(path) -> int:
    """All cells a workbook holds, also the empty ones that only have a format (formatted_in). 0 for one that is far from MAX_CELLS."""
    return _cells_of(path)[0]


def formatted_in(path) -> tuple[int, int] | None:
    """(all cells, the empty ones that only have a format) of a workbook that is over MAX_CELLS only because of the empty ones."""
    n, empty = _cells_of(path)
    return (n, empty) if n > MAX_CELLS >= n - empty else None


def _cells_of(path) -> tuple[int, int]:
    """Counted in the file itself: opening one of millions takes a minute and gigabytes."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as z:
            parts = [i for i in z.infolist() if i.filename.startswith("xl/worksheets/") and i.filename.endswith(".xml")]
            if sum(i.file_size for i in parts) < 12 * MAX_CELLS:       # <c r="A1"/> is the shortest there is
                return 0, 0
            return kept(("cells", str(path), sum(i.CRC for i in parts)), lambda: tuple(map(sum, zip(*(_count(z, i) for i in parts)))))
    except (OSError, zipfile.BadZipFile):
        return 0, 0                                                 # said by whoever opens it


def too_many_cells(path) -> bool:
    return cells_in(path) > MAX_CELLS


class Book:
    file: str | None = None                # the workbook as saved, for what openpyxl doesn't tell (stored values, hidden rows)

    def __init__(self, wb_f, wb_v=None, limit: int | None = None):
        """`limit`: the cells it takes at most, MAX_CELLS when it is left out."""
        self.wb, self.names = wb_f, Names(wb_f)
        self.cells: dict = {}
        self.by_sheet: dict = {}
        self.unread = 0                    # formulas the parser does not cover
        self.too_big = sum(len(getattr(ws, "_cells", ())) for ws in wb_f.worksheets) > (limit or MAX_CELLS)
        self.areas: dict = {}              # cell -> the array formula or data table it is a part of
        self._wide: dict = {}
        self.sheets = [ws.title for ws in wb_f.worksheets if hasattr(ws, "_cells")]
        if self.too_big:
            self.tables, self.formulas = [], []
            return
        shown: dict = {}                   # number of a format in the file -> its text
        for k, ws in enumerate(wb_f.worksheets):
            if not hasattr(ws, "_cells"):
                continue
            wv, title = None, ws.title
            if wb_v is not None:           # LibreOffice cuts long sheet names: by position then
                wv = wb_v[ws.title] if ws.title in wb_v.sheetnames else wb_v.worksheets[k] if k < len(wb_v.worksheets) else None
            vals = getattr(wv, "_cells", {}) if wv is not None else {}
            rows: dict = defaultdict(dict)
            areas = []
            for (r, c), x in ws._cells.items():
                raw = getattr(x.value, "text", x.value)
                if isinstance(x.value, (ArrayFormula, DataTableFormula)):
                    areas.append((r, c, x.value))
                    if not isinstance(raw, str):
                        continue
                if raw is None or raw == "":
                    continue
                f = isinstance(raw, str) and raw.startswith("=")
                v = raw if not f else (vals[r, c].value if (r, c) in vals else None)
                n = getattr(getattr(x, "_style", None), "numFmtId", None)
                fmt = shown.get(n)
                if fmt is None:
                    fmt = x.number_format
                    if n is not None:
                        shown[n] = fmt
                rows[r][c] = self.cells[title, r, c] = Cell(title, r, c, raw, v, fmt)
            for r, c, f in areas:
                self._area(ws, rows, vals, r, c, f)
            for m in ws.merged_cells.ranges:                   # a heading over several columns names each of them
                top = rows.get(m.min_row, {}).get(m.min_col)
                if top is not None and m.min_row == m.max_row and m.max_col - m.min_col < 60 and isinstance(top.v, str):
                    for c in range(m.min_col + 1, m.max_col + 1):
                        rows[m.min_row].setdefault(c, top)
            self.by_sheet[ws.title] = dict(sorted(rows.items()))
        self.formulas = []
        read = kept(self.names.said(), dict)                    # cell -> (its formula, the tree, what it names)
        for x in self.cells.values():
            if x.f:
                self.formulas.append(x)
                got = read.get(x.key) if x.key not in self.areas else None
                try:
                    if got is None or got[0] != x.f:
                        tree = self.read(x)[0]
                        got = x.f, tree, tuple(n for n in walk(tree) if n[0] == "r")
                        if x.key not in self.areas:
                            read[x.key] = got
                    x.tree, x.refs = got[1], tuple(map(self._clip, got[2]))
                except _NO_FORMULA:
                    x.tree = None
                    self.unread += 1
                    x.refs = self._loose(x)[0]
        self._keys: dict = {}
        self._labels, self._lines, self._titles, self._keys = {}, {}, {}, {}
        self._notes = {s: self._note(s) for s in self.sheets}
        self._down, self._held, self._rows_of, self._room = {}, {}, {}, 3_000_000      # ranges looked at before; no more than so many cells of them are kept
        self._read_by()
        self._find_heads()
        self.tables = self._tables()
        self.place: dict = defaultdict(list)                   # cell -> the lines it stands in
        for t in self.tables:
            for ln in t.lines:
                for i, x in ln.cells.items():
                    self.place[x.key].append((t, ln, i))

    # ---- what reads what
    def read(self, x) -> tuple:
        """(the tree of a formula, the notes of its reader); _NO_FORMULA when it can't be read."""
        area = self.areas.get(x.key)
        if area is not None and area.tree is not None:
            return area.tree, []
        p = _Parser(x.f[1:], x.sheet, self.names, (area.r1, area.c1) if area is not None else (x.r, x.c))
        tree = p.whole()
        return _fixed(tree) if area is not None and area.many else tree, p.notes

    def notes(self, x) -> list:
        """[("is", how a name or a table in a formula reads) or ("left", what can't be followed from here)]."""
        if x.f is None:
            return []
        try:
            notes = self.read(x)[1]
        except _NO_FORMULA:
            notes = self._loose(x)[1]
        return list(dict.fromkeys(notes))

    def _area(self, ws, rows, vals, r, c, f) -> None:
        """An array formula or a data table over several cells: the file keeps the formula in the first and plain figures in the rest, and none of
        them is typed."""
        try:
            _, _, r1, c1, r2, c2 = ref(str(f.ref or f"{letters(c)}{r}"), "")[:6]
        except ValueError:
            return
        if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE:
            r2, c2 = r, c
        if isinstance(f, DataTableFormula):
            area = Area(r1, c1, r2, c2, "=TABLE(" + ",".join(str(a) for a in (f.r1, f.r2) if a) + ")", True, _data_table(ws.title, r1, c1, r2, c2, f))
        else:
            area = Area(r1, c1, r2, c2, str(f.text), (r1, c1) != (r2, c2))
            if not area.f.startswith("="):
                return
        for q in range(r1, r2 + 1):
            for k in range(c1, c2 + 1):
                x = ws._cells.get((q, k))
                if x is not None and (q, k) != (r, c) and isinstance(getattr(x.value, "text", x.value), str) and x.data_type == "f":
                    continue                                   # a formula of its own stands there
                v = vals[q, k].value if (q, k) in vals else None
                if v is None and x is not None and x.data_type != "f":
                    v = x.value
                rows[q][k] = y = self.cells[ws.title, q, k] = Cell(ws.title, q, k, area.f, v, x.number_format if x is not None else "General")
                self.areas[y.key] = area
            if q in rows:
                rows[q] = dict(sorted(rows[q].items()))

    def _clip(self, n):
        """Whole columns and rows, no further than the sheet is filled."""
        rows = self.by_sheet.get(n[1])
        if rows is None or n[4] < ROWS and n[5] < COLUMNS:
            return n
        if n[1] not in self._wide:
            self._wide[n[1]] = max(rows, default=1), max((c for row in rows.values() for c in row), default=1)
        down, across = self._wide[n[1]]
        return n[:4] + (max(n[2], down) if n[4] == ROWS else n[4], max(n[3], across) if n[5] == COLUMNS else n[5]) + n[6:]

    def _loose(self, x) -> tuple:
        """(the references, the notes) of a formula the parser does not cover: each operand by itself, and what can't be read is said."""
        from openpyxl.formula.tokenizer import Token, Tokenizer, TokenizerError
        out, notes = [], [("left", "its formula can't be read here as a whole")]
        try:
            items = Tokenizer(x.f).items
        except (TokenizerError, IndexError):
            return (), notes
        for t in items:
            if t.type == Token.OPERAND and t.subtype == Token.RANGE:
                p = None
                try:
                    p = _Parser(t.value, x.sheet, self.names, (x.r, x.c))
                    out += [self._clip(n) for n in walk(p.whole()) if n[0] == "r"]
                    notes += p.notes
                except _NO_FORMULA:
                    notes.append(("left", f"{t.value} can't be read here"))
        return tuple(out), notes

    def _read_by(self) -> None:
        self.one: dict = defaultdict(list)                     # cell -> the formulas that name it by itself
        self.many: dict = defaultdict(lambda: defaultdict(list))   # sheet -> range -> the formulas that read it
        for x in self.formulas:
            for n in x.refs:
                if (n[4] - n[2] + 1) * (n[5] - n[3] + 1) == 1:
                    self.one[n[1], n[2], n[3]].append(x)
                else:
                    self.many[n[1]][n[2:6]].append(x)

    @cached_property
    def _by_size(self) -> tuple:
        """(the typed figures from the smallest up, their cells)."""
        xs = sorted((x for x in self.cells.values() if x.f is None and x.num), key=lambda x: x.v)
        return [x.v for x in xs], xs

    def is_aim(self, v, kind: str) -> bool:
        """Whether this figure is typed somewhere as the same kind of measure: a cover of 1.3x that the debt was sized to. Only the cells of that
        size are looked at, for naming every typed cell of a large workbook takes seconds."""
        at, xs = self._by_size
        near = abs(v) * 1.1e-9
        return any(math.isclose(y.v, v, rel_tol=1e-9) and self.kind(y) == kind for y in xs[bisect_left(at, v - near):bisect_right(at, v + near)])

    @cached_property
    def _blocks(self) -> dict:
        """{sheet: _Blocks} of the ranges that formulas read."""
        return {sh: _Blocks(ranges) for sh, ranges in self.many.items()}

    def readers(self, key) -> list:
        out = list(self.one.get(key, ()))
        blocks = self._blocks.get(key[0])
        if blocks is not None:
            for k in sorted(k for at in blocks.around(key[1], key[2]) for k in blocks.held[at]):
                out += blocks.readers[k]
        return out

    def is_read(self, key) -> bool:
        blocks = self._blocks.get(key[0])
        return key in self.one or blocks is not None and bool(blocks.around(key[1], key[2]))

    @cached_property
    def _nth(self) -> dict:
        return {x.key: k for k, x in enumerate(self.formulas)}

    def users(self, key) -> list:
        """The formulas that read a cell, each once and in the order of the workbook."""
        got = {y.key: y for y in self.readers(key)}
        return sorted(got.values(), key=lambda y: self._nth[y.key]) if len(got) > 1 else list(got.values())

    def after(self, keys) -> list:
        """The formulas that depend on these cells, however far, in no order. Every range is passed once, whoever leads to it."""
        seen, todo, out, passed = set(keys), list(keys), [], set()
        while todo:
            key = todo.pop()
            found, blocks = [self.one.get(key, ())], self._blocks.get(key[0])
            for at in blocks.around(key[1], key[2]) if blocks is not None else ():
                if (key[0], at) not in passed:
                    passed.add((key[0], at))
                    for k in blocks.held[at]:
                        if (key[0], k) not in passed:
                            passed.add((key[0], k))
                            found.append(blocks.readers[k])
            for y in (y for ys in found for y in ys):
                if y.key not in seen:
                    seen.add(y.key)
                    out.append(y)
                    todo.append(y.key)
        return out

    def unsettled(self) -> dict:
        """{key: formula} of the formulas that can't be worked out one after the other: those in a circle and those behind one."""
        left = {x.key: x for x in self.formulas}
        need, by_block, by_range = dict.fromkeys(left, 0), defaultdict(int), defaultdict(int)
        around = {}
        for key in left:
            for y in {y.key for y in self.one.get(key, ())}:
                need[y] += 1
            blocks = self._blocks.get(key[0])
            around[key] = [(key[0], at) for at in blocks.around(key[1], key[2])] if blocks is not None else ()
            for at in around[key]:
                by_block[at] += 1
        for sh, at in by_block:                                    # a range waits for its blocks, and a formula for its ranges
            for k in self._blocks[sh].held[at]:
                by_range[sh, k] += 1
        for sh, k in by_range:
            for y in {y.key for y in self._blocks[sh].readers[k]}:
                need[y] += 1
        ready = [key for key, n in need.items() if not n]

        def done(keys) -> None:
            for y in keys:
                need[y] -= 1
                if not need[y]:
                    ready.append(y)

        while ready:
            key = ready.pop()
            del left[key]
            done({y.key for y in self.one.get(key, ())})
            for sh, at in around[key]:
                by_block[sh, at] -= 1
                for k in self._blocks[sh].held[at] if not by_block[sh, at] else ():
                    by_range[sh, k] -= 1
                    if not by_range[sh, k]:
                        done({y.key for y in self._blocks[sh].readers[k]})
        return left

    def inside(self, n) -> list:
        """The cells that hold something in a reference."""
        _, sh, r1, c1, r2, c2 = n[:6]
        if r1 == r2 and c1 == c2:
            x = self.cells.get((sh, r1, c1))
            return [x] if x else []
        if c1 == c2:                                               # a column of a list, or a total that runs down it: a slice
            at, column = self._column(sh, c1)
            return column[bisect_left(at, r1):bisect_right(at, r2)]
        got = self._held.get(n[1:6])
        if got is None:
            got = self._look_inside(sh, r1, c1, r2, c2)
            if self._room > 0:                                     # many formulas look something up in the same table
                self._held[n[1:6]] = got
                self._room -= len(got) + 20
        return list(got)

    def _look_inside(self, sh, r1, c1, r2, c2) -> list:
        rows = self.by_sheet.get(sh, {})
        at = self._rows_of.get(sh)
        if at is None:
            at = self._rows_of[sh] = sorted(rows)
        out = []
        for r in at[bisect_left(at, r1):bisect_right(at, r2)]:
            row = rows[r]
            if c2 - c1 < 2 * len(row):
                out += [x for c in range(c1, c2 + 1) if (x := row.get(c)) is not None and x.r == r and x.c == c]
            else:
                out += [x for c, x in sorted(row.items()) if c1 <= c <= c2 and x.r == r and x.c == c]
        return out

    def _column(self, sh, c) -> tuple:
        """(the rows, the cells) of a column from the top, without the headings that are only merged over it."""
        columns = self._down.get(sh)
        if columns is None:
            columns = self._down[sh] = defaultdict(lambda: ([], []))
            for r, row in self.by_sheet.get(sh, {}).items():
                for k, x in row.items():
                    if x.r == r and x.c == k:
                        columns[k][0].append(r)
                        columns[k][1].append(x)
        return columns.get(c, ((), []))

    def down(self, sh, c) -> list:
        """The cells of a column, from the top."""
        return list(self._column(sh, c)[1])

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
        return x.v.strip() if x is not None and isinstance(x.v, str) and (x.f is None or len(x.v) < 60) and not is_error(x.v) else ""       # "#VALUE!" names nothing

    def _find_heads(self) -> None:
        """The heading rows of each sheet: {row: {column: Head}}, and the heading columns of tables that lie on their side."""
        self.head_rows, self.head_cols, self.maybe_years = {}, {}, {}
        for sh in self.sheets:
            rows = self.by_sheet[sh]
            order = list(rows)
            self._years_by_formula(rows)
            got: dict = {}
            maybe = self.maybe_years[sh] = {}
            for k, r in enumerate(order):
                h = self._head_row(sh, rows, order, k, got)
                if years := self._years_again(rows, r, got, h):
                    h = self._line_of_years(rows, r, got, h)
                    if h or r - 1 not in got or not self._spans(got[r - 1]):
                        maybe[r] = years
                if h:
                    got[r] = h
            self.head_rows[sh] = got
            self.head_cols[sh] = self._head_col(sh, rows, got)

    def _years_again(self, rows, r, got, h) -> dict:
        """{column: year} of a row of plain figures that look like years, under a heading that has years already: "Balance sheet | 2024 | 2023" heads a
        table of its own, "Employees | 2024 | 2023" is a line, and the cells don't tell which. Empty where it is told: the row has the name of the
        heading before, a unit or no name, and was read as a heading."""
        cells = {c: x for c, x in rows[r].items() if x.v is not None and x.v != ""}
        years = {c: p[1] for c, x in cells.items() if x.num and (p := W.period(x.v)) and p[0] == "Y" and "," not in str(x.fmt)}
        before = self._years_over(got, r, years)
        if len(years) < 2 or any(x.num and c not in years for c, x in cells.items()):
            return {}
        o = [years[c] for c in sorted(years)]
        steps = [b - a for a, b in zip(o, o[1:])]
        if not (all(0 < d <= 10 for d in steps) or all(-10 <= d < 0 for d in steps)):
            return {}
        if before is None:                                     # "Actual | Restated | As reported" over the years of the first table
            return years if h is None and r - 1 in got else {}
        if h and (self._same_head(rows, r, before) or all(c in got[before] and got[before][c].period == ("Y", y) for c, y in years.items())):
            return {}
        return years

    @staticmethod
    def _spans(heads, cols=None) -> bool:
        """Whether a heading row tells its columns apart by period: "31 December | 31 December" over the years doesn't."""
        ps = [h.period for c, h in heads.items() if h.period is not None and (cols is None or c in cols)]
        return len(ps) > 1 and len(set(ps)) > 1

    def _years_over(self, got, r, years) -> int | None:
        """The last heading above a row that has periods in two of its columns."""
        return next((q for q in reversed(list(got)) if q < r and self._spans(got[q], years)), None)

    def _same_head(self, rows, r, q) -> bool:
        first = rows[r][min(rows[r])]
        name, over = self._text(first) if not W.period(first.v) else "", rows[q].get(min(rows[r]))
        if all(x.f is not None for x in rows[r].values() if x.num):        # =B3-1 over each column is no count
            return True
        return not name or bool(W.unit(name)) or over is not None and self._text(over) == name

    def _line_of_years(self, rows, r, got, h):
        """No heading where figures or other years stand right above it."""
        if all(x.f is not None for x in rows[r].values() if x.num):
            return h
        over = rows.get(r - 1, {})
        return None if r - 1 in got and self._spans(got[r - 1]) or any(x.num and not W.period(x.v) for c, x in over.items() if c in rows[r] and c > min(rows[r])) else h

    def _years_by_formula(self, rows) -> None:
        """A file read without its results has none for "=B3+1" in a heading either: what such a row comes to where all of it are years."""
        def value(x, deep=0):
            if x is None or x.v is not None or deep > 60:
                return x.v if x is not None and x.num else None
            n = x.tree
            sign, add = 1, 0
            if n is not None and n[0] == "o" and n[1] in "+-" and n[3][0] == "n":
                sign, add, n = 1 if n[1] == "+" else -1, n[3][1], n[2]
            if n is None or n[0] != "r" or n[2:4] != n[4:6]:
                return None
            v = value(self.cells.get(n[1:4]), deep + 1)
            return None if v is None else v + sign * add
        for row in rows.values():
            todo = [x for x in row.values() if x.f is not None and x.v is None]
            if todo and len(todo) < 60 and all(x.tree is not None and x.tree[0] in "ro" for x in todo):
                got = [value(x) for x in todo]
                if all(v is not None and (p := W.period(v)) and p[0] == "Y" for v in got):
                    for x, v in zip(todo, got):
                        x.v = v

    def _head(self, i, x) -> Head:
        text = self._text(x) if isinstance(x.v, str) else x.v.strftime("%b %Y") if isinstance(x.v, (_dt.date, _dt.datetime)) else f"{x.v:g}" if x.num else ""
        return Head(i, text, W.period(x.v), W.case(text) if isinstance(x.v, str) else "", x)

    def _head_row(self, sh, rows, order, k, got) -> dict | None:
        cells = {c: x for c, x in rows[order[k]].items() if x.v is not None and x.v != ""}
        if len(cells) < 2 or any(is_error(x.v) for x in cells.values()):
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
            if (min(steps) > 0 and (not years or (max(steps) <= 10 and (len(runs) >= 3 or not named)))) or (not years and (len(steps) == 1 or runs[0][1][0] == "D" and steps <= {-365, -366})):
                return _in_years(_between({c: self._head(c, x) for c, x in cells.items()}))
            if years and max(steps) < 0 and not named and W.counts(o, [cells[c].fmt for c, _ in runs]):       # 2025 | 2024 | 2023, and no line of a table
                over, q = rows.get(order[k] - 1, {}), order[k] - 1      # under a heading or under figures it is a line: "Audited | Audited | Audited" heads nothing
                words = [got[q][c].text for c, _ in runs if c in got[q]] if q in got else []
                near = any(x.num and not W.period(x.v) for c, x in over.items() if c in cells and c > min(cells)) or words and (self._spans(got[q]) or not any(h.period for h in got[q].values()) and len(set(words)) == len(words))
                before = self._years_over(got, order[k], dict(runs)) or next((q for q in reversed(list(got)) if sum(c in got[q] and bool(got[q][c].text) for c, _ in runs) > 1 and not set(words) & {h.text for h in got[q].values()}), None)
                again = before is not None and all(c in got[before] and got[before][c].period == p for c, p in runs)       # the same years over the next table: both readings say the same
                if again or not near and (before is None or self._same_head(rows, order[k], before)):
                    return _in_years(_between({c: self._head(c, x) for c, x in cells.items()}))
        days = [p[1] for _, p in runs if p[0] == "D"]                              # 28 Jan 2026 | ... | 28 Dec 2026 | 2026: months with their year behind them
        if len(days) >= 3 and not nums and len(cells) - len(runs) <= 1 and all(a < b for a, b in zip(days, days[1:])) and \
                {p[1] for _, p in runs if p[0] == "Y"} == {_dt.date.fromordinal(d).year for d in days} and {p[0] for _, p in runs} == {"D", "Y"}:
            return {c: self._head(c, x) for c, x in cells.items()}
        if not got and not runs and len(nums) >= 3 and self._counted(cells, nums):   # Period | 0 | 1 | 2 | 3
            out = {c: self._head(c, x) for c, x in cells.items()}
            for c in nums:
                out[c].period = ("N", int(cells[c].v))
            return out
        if len(runs) == 1 and k and order[k - 1] in got and order[k] - order[k - 1] == 1 and isinstance(cells[runs[0][0]].v, (_dt.date, _dt.datetime)) and runs[0][0] > min(cells):
            return None                                            # "Opening date | 1 April 2025" right under the headings of a list of inputs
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
                    if len(run) >= 3 and all(any(y.num for cc, y in rows[q].items() if cc > c) for q, _ in run[:3]) and not self._names_before(rows, [q for q, _ in run], c):
                        out[run[0][0], c] = _in_years({q: self._head(q, rows[q][c]) for q, _ in run})
                    run = []
                if p is not None and r not in heads:
                    run.append((r, p))
        return out

    def _names_before(self, rows, at, c) -> bool:
        """Whether every row of a list has a name of its own before a column: the year end of each company is no run of months."""
        for k in range(c - 1, 0, -1):
            names = [self._text(y) if (y := rows[r].get(k)) is not None else "" for r in at]
            if all(t and not W.period(t) and not W.unit(t) for t in names) and len(set(names)) == len(names):
                return True
        return False

    def header(self, sh: str, r: int, c: int) -> Head | None:
        """The heading above a cell."""
        at = self._heads_over.get((sh, c), ())
        k = bisect_left(at, r)
        if k and self.head_rows[sh][at[k - 1]][c].period and any(at[k - 1] < q < r and c in ys and q not in self.head_rows[sh] and self.head_rows[sh][at[k - 1]][c].period != ("Y", ys[c]) for q, ys in self.maybe_years[sh].items()):
            return None                                            # another row of years may stand between: no year is better than a wrong one
        return self.head_rows[sh][at[k - 1]][c] if k else None

    @cached_property
    def _heads_over(self) -> dict:
        """{(sheet, column): its heading rows, from the top}"""
        out = defaultdict(list)
        for sh, heads in self.head_rows.items():
            for r, hs in heads.items():
                for c in hs:
                    out[sh, c].append(r)
        return dict(out)

    def label(self, x: Cell) -> str:
        """The name of a cell's row: the nearest words to its left that are not a unit or a number stored as text."""
        return self.row_name(x.sheet, x.r, x.c)[0]

    def name(self, x: Cell) -> str:
        """The name of the line a cell stands in, whichever way its table lies."""
        if x._name is None:
            x._name = next((ln.label for t, ln, _ in self.place.get(x.key, ()) if t.down), None) or self.label(x)
        return x._name

    def row_name(self, sh, r, c) -> tuple:
        """(name, unit cell, other words) of the row left of a column."""
        words, first = self._line(sh, r)
        k = bisect_left(words, (c,))
        after = k + (k < len(words) and words[k][0] == c)
        key = (sh, r, k, after, first < c)                         # the cells between the same words have one name
        if key in self._labels:
            return self._labels[key]
        left, right = [t for _, t in reversed(words[:k])], [t for _, t in words[after:]]
        unit_ = next((t for t in (*left, *right) if W.unit(t)), "")
        near = left if first < c else [*left, *right]               # a sheet written from right to left
        names = sorted((t for t in near if not W.unit(t)), key=W.written_number)                # "-65" names a row only where no words do
        name, rest = names[0] if names else "", names[1:] if first < c else []
        own = [(q, W.written_number(t)) for q, t in words[:k] if not W.unit(t)]
        if rest and (own := self._row_key(sh, r, [q for q, n in own if not n]) or self._row_key(sh, r, [q for q, _ in own])):
            rest = [name] + [t for t in rest if t != own]
            name = own
        self._labels[key] = (name, unit_, " ".join(rest))
        return self._labels[key]

    def _row_key(self, sh, r, cols) -> str:
        """The name of a row in a list of several columns of words under headings (Name | Ticker | Sector): the first column in which no two rows are alike."""
        heads = next((q for q in sorted(self.head_rows.get(sh, {}), reverse=True) if q < r), None)
        if heads is None or not all(self._text(h.cell) if (h := self.head_rows[sh][heads].get(c)) is not None else "" for c in cols):
            return ""
        for c in cols:
            if (sh, heads, c) not in self._keys:
                rows, seen, q = self.by_sheet[sh], [], heads + 1
                while (y := rows.get(q, {}).get(c)) is not None and (t := self._text(y)):
                    seen.append(t)
                    q += 1
                self._keys[sh, heads, c] = (q, len(seen) >= 3 and len(set(seen)) == len(seen))
            end, own = self._keys[sh, heads, c]
            if own and r < end:
                return self._text(self.by_sheet[sh][r][c])
        return ""

    def _line(self, sh, r) -> tuple:
        """([(column, words)] of a row from left to right, its first column that holds anything)."""
        got = self._lines.get((sh, r))
        if got is None:
            row = [(c, y) for c, y in self.by_sheet.get(sh, {}).get(r, {}).items() if y.c == c and not (y.f and is_check(y))]      # the "Yes" a formula answers names nothing
            got = self._lines[sh, r] = sorted((c, t) for c, y in row if (t := self._text(y))), min((c for c, _ in row), default=10 ** 9)
        return got

    def beside(self, x: Cell) -> str:
        """The words to the right of a figure: its type, source or note."""
        words = self._line(x.sheet, x.r)[0]
        return " | ".join(t for _, t in words[bisect_right(words, x.c, key=lambda w: w[0]):])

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
        got = self._titles.get(sh)
        if got is None:                                            # {row: [(column, words)]} of the rows that can be such a heading
            heads = self.head_rows.get(sh, {})
            said = {q: [(c_, self._text(x)) for c_, x in row.items() if self._text(x)] for q, row in self.by_sheet.get(sh, {}).items()
                    if 0 < len(row) <= 2 and q not in heads and not any(x.num for x in row.values())}
            got = {q: ts for q, ts in said.items() if ts}
            got = self._titles[sh] = got, sorted(got)
        titles, at = got
        for k in range(bisect_left(at, r) - 1, -1, -1):
            if at[k] <= max(0, r - 40):
                break
            for c_, t in titles[at[k]]:
                if c_ <= c:
                    return t
        return ""

    # ---- tables
    def _tables(self) -> list:
        out = []
        for sh in self.sheets:
            rows, heads = self.by_sheet[sh], self.head_rows[sh]
            beside = defaultdict(list)                             # {row: the columns of periods that run down through it}: what stands right of one is its own table's
            for (_, c), hs in self.head_cols[sh].items():
                for q in hs:
                    beside[q].append(c)
            hr, order = sorted(heads), list(rows)
            for k, r in enumerate(hr):
                nxt = next((q for q in hr[k + 1:] if set(heads[q]) & set(heads[r])), None)
                hs = heads[r]
                first = min(c for c, h in hs.items())
                heads_ = {c: h for c, h in hs.items() if c > first or h.period}
                if hs[first].period and not any(h.period is None for h in hs.values()) and first == min(rows[r]):
                    heads_ = dict(hs)
                lines = []
                for q in order[bisect_right(order, r):bisect_left(order, nxt) if nxt else None]:
                    if q in heads:
                        continue
                    row, own = rows[q], beside.get(q, ())
                    cells = {c: row[c] for c in heads_ if c in row and row[c].num and not any(k <= c < k + 200 for k in own)}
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
        if x._named is None:
            x._named = self._name_of(x)
        return x._named

    def _name_of(self, x: Cell) -> tuple:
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

    def said(self, x: Cell) -> tuple:
        """(name, period or case) as a person would say them. A row of a case table is called by what the table holds ("EBITDA margin, Base", 2026), and
        a single result that stands below a grid of years has no year of its own."""
        lab, _, head = self.named(x)
        if head is None or not (head.period or head.case):
            keyed = head is not None and head.text and lab and head.text not in lab and _heading(head.text) not in _ANY_HEAD and self._row_key(x.sheet, x.r, [c for c, t in self._line(x.sheet, x.r)[0] if c < x.c and not W.unit(t)]) == lab
            return f"{lab}, {head.text}" if keyed else lab, ""
        if head.case and W.period(lab):
            what = self._words_over(x.sheet, x.r)
            return f"{what}, {head.text}" if what else head.text, lab
        return lab, "" if self.alone(x, head) or head.text in lab else head.text

    def alone(self, x: Cell, head) -> bool:
        """A single result below a grid of years stands under the first of them by chance."""
        return bool(head.period) and any(not t.down and t.of == "period" and len(ln.cells) == 1 and len(t.heads) > 2 for t, ln, _ in self.place.get(x.key, ()))

    def _words_over(self, sh, r) -> str:
        """The words over a block of cases: "EBITDA margin" above Base, Upside and Downside, on a row of its own or before the years."""
        for q in range(r - 1, max(0, r - 12), -1):
            row = self.by_sheet[sh].get(q, {})
            words = [t for _, x in sorted(row.items()) if (t := self._text(x)) and not W.period(t)]
            if words and not W.case(words[0]) and not any(x.num and not W.period(x.v) for x in row.values()):
                return words[0]
            if not words:
                break
        return ""

    def called(self, x: Cell) -> str:
        """'EBITDA (2028)' for a message; the cell when it has no name."""
        lab, h = self.said(x)
        lab = lab[:48].rstrip()
        return f"'{lab}' ({h[:24]})" if lab and h else f"'{lab}'" if lab else x.where

    def kind(self, x: Cell) -> str:
        return self.named(x)[1]

    def unit(self, x: Cell) -> tuple:
        """(what it is: money, pct, x, days, count, bps or '', the currency and scale it states or None)."""
        if x._unit is None:
            x._unit = self._unit_of(x)
        return x._unit

    def _unit_of(self, x: Cell) -> tuple:
        name, unit_, _ = self.row_name(x.sheet, x.r, x.c)
        if unit_ and x.f is not None and any(self._text(y) == unit_ and any(z.sheet == x.sheet and z.r == x.r for z in self.one.get(y.key, ())) for y in self.by_sheet[x.sheet][x.r].values()):
            unit_ = ""                                             # =IF(D5="GBP thousand",C5*1000,C5): the unit is that of the figure as given, and the row works with it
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
        if x._money is None:
            x._money = self._money_of(x) or ()
        return x._money or None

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
        at = self._heads_over.get((x.sheet, x.c), ())
        k = bisect_left(at, x.r)
        if not k:
            return ""
        top = x.sheet, at[k - 1]
        if top not in self._corners:
            row = self.by_sheet[top[0]][top[1]]
            first = min((c for c, h in self.head_rows[top[0]][top[1]].items() if h.period), default=0)
            self._corners[top] = next((self._text(y) for c, y in sorted(row.items()) if c < first and self._text(y)), "")
        return self._corners[top]

    @cached_property
    def _corners(self) -> dict:
        return {}

    # ---- the typed figures
    def assumed(self) -> frozenset:
        """The typed figures that belong where they stand, whatever the sheet is called: a formula reads them and they are no gap in a row or
        column of formulas (a balance that a row starts from, a column of data, a list of assumptions), or they are the nothing of a period."""
        if not hasattr(self, "_assumed"):
            self._assumed = self.headings() | frozenset(x.key for x in self.cells.values() if x.typed and not self._gap(x) and (x.v == 0 or self.is_read(x.key) and not self._result(x)))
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
        if (x.sheet, x.c) not in self._columns:
            col = [y for y in (row.get(x.c) for row in self.by_sheet[x.sheet].values()) if y is not None and y.num]
            self._columns[x.sheet, x.c] = sum(y.typed for y in col) >= 0.4 * len(col) and len(col) >= 3
        return head is not None and W.actual(head.text) or self._columns[x.sheet, x.c]

    @cached_property
    def _columns(self) -> dict:
        return {}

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


def _neat(text: str, n: int = 60) -> str:
    """A formula as a finding quotes it: whole when it is short, else its first parts and "...", never cut inside a sheet name."""
    if len(text) <= n + 10:
        return text
    end, quote = 0, ""
    for k, ch in enumerate(text):
        if k >= n and end:
            break
        quote = ("" if ch == quote else quote) if quote else ch if ch in "'\"" else ""
        if not quote and ch in "+-*/,;(<>=&" and k:
            end = k + (ch == "(")
    return f"{text[:end].rstrip()}..." if end else text


def _far(x: Cell) -> str:
    """A formula by the distance of the cells it reads: the same for a formula and its copy."""
    out = []
    for n in walk(x.tree):
        out.append(f"{n[1] if n[1] != x.sheet else ''}{[v if fix else v - o for v, o, fix in zip(n[2:6], (x.r, x.c, x.r, x.c), n[6])]}" if n[0] == "r" else
                   f"{n[1]}" if n[0] in "nsbouekv" else f"{n[1]}{len(n[2])}" if n[0] == "f" else "x")
    return " ".join(out)


def _build(x: Cell) -> str:
    """What a formula does, whichever cells it reads: a script writes 'Our case'!B10 into every column of a table where a copy would say $B$10."""
    return " ".join(n[1] or "." if n[0] == "r" else f"{n[1]}{len(n[2])}" if n[0] == "f" else f"{n[1]}" if n[0] in "nsbouekv" else "x" for n in walk(x.tree))


def _content(wb) -> tuple:
    """What a Book is made of, as a key: two readings of one file have the same."""
    held = [(ws.title, str(ws.merged_cells), hash(tuple((k, x.data_type, str(x.value if not isinstance(x.value, (ArrayFormula, DataTableFormula)) else vars(x.value)), x.number_format)
                                                        for k, x in ws._cells.items()))) for ws in wb.worksheets if hasattr(ws, "_cells")]
    return ("content", *held, Names(wb).said())


def assumed(wb, heads: bool = False) -> frozenset:
    """{(sheet, row, column)} of the typed figures of a workbook that belong where they stand (Book.assumed), or with `heads` of those that head
    a row or column (Book.headings); none when it can't be read."""
    if not hasattr(wb, "_mh_assumed"):
        try:
            def work() -> tuple:
                b = Book(wb)
                return (frozenset(), frozenset()) if b.too_big else (b.assumed(), b.headings())
            wb._mh_assumed = kept(_content(wb), work) if _ONCE.get() is not None else work()
        except Exception as e:  # noqa: BLE001 - the rules that ask then judge as they did before
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "sheets.graph.assumed")
            wb._mh_assumed = frozenset(), frozenset()
    return wb._mh_assumed[heads]


def _between(heads: dict) -> dict:
    """A heading nobody can read between two months that leave room for exactly it is the month between them: "Jun | Tem | Aug"."""
    known = [c for c, h in sorted(heads.items()) if h.period]
    for a, z in zip(known, known[1:]):
        gap, (unit, p), (_, q) = [heads[c] for c in range(a + 1, z) if c in heads], heads[a].period, heads[z].period
        if gap and len(gap) == z - a - 1 == q - p - 1 and unit != "D" and not any(W.kind(h.text) or W.total(h.text) or h.case for h in gap):
            for n, h in enumerate(gap, 1):
                h.period = (unit, p + n)
    return heads


def _in_years(heads: dict) -> dict:
    """Dates as the months or years they close: 31 March 2027, 31 March 2028 are the years 2027 and 2028."""
    at = [h for _, h in sorted(heads.items()) if h.period]
    if at[0].period[0] == "D":
        days = [_dt.date.fromordinal(h.period[1]) for h in at]
        months = [d.year * 12 + d.month for d in days]
        if any(b <= a for a, b in zip(months, months[1:])):        # weeks: "8 Feb 2026", for two of them are in February
            for h, d in zip(at, days):
                h.text = f"{d.day} {d:%b %Y}" if h.cell is not None and isinstance(h.cell.v, (_dt.date, _dt.datetime)) else h.text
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
