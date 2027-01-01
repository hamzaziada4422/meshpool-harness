"""One more of a kind that is there already: the step add_like of edit_office_file.

    add(wb, step)  -> [sentences]        Refused, before anything is saved, when it can't be done right

The person names one that stands in the workbook (Segment B) and the new one (Segment C). Nothing here knows what a segment, a facility or a scenario is; all
of it is read from the workbook:

1. `_Find` finds the places of the named one by its own label: a row, a block of rows, a column, a sheet of its own. The others of its kind are those that a
   total adds beside it, a switch picks beside it, or that stand beside it more than once. A place that nothing ties to the others is not guessed: Refused.
2. `_Put` puts the new one in on every place (`xl_refs.shift`), makes the ranges longer that ended there, and writes the named one's formulas so that they
   read the new one's own cells. Its typed figures stay empty. One of several cases behind a switch starts as a copy.
3. `_Terms` goes through every formula that reads the named one beside the others: a sum gets a term, CHOOSE, IF and SWITCH get a branch.

Then the workbook is worked out before and after. A main result that moves, an error, or a check that fails refuses the whole step."""
from __future__ import annotations

import copy
import datetime as _dt
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from openpyxl.cell.cell import MergedCell
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

from engines.sheets import words as W
from engines.sheets.graph import _TOKEN, Book, is_check, is_error, ties, verdict
from engines.sheets.graph import quoted as _quoted
from meshpool_harness import xl_refs as R
from meshpool_harness.xl_cells import _r1c1
from meshpool_harness.xl_refs import Ref, Refused, _raw
from meshpool_harness.xl_values import Results, worked_out

FAR = 400                                             # lines looked through for another block of the same build
SUMS = frozenset("SUM AVERAGE AVERAGEA MAX MAXA MIN MINA COUNT COUNTA PRODUCT AND OR MEDIAN SUMSQ GCD LCM STDEV STDEV.S STDEV.P VAR VAR.S VAR.P NPV CONCAT CONCATENATE".split())
RANGED = SUMS | frozenset("SUMPRODUCT INDEX MATCH XMATCH XLOOKUP LOOKUP CHOOSE OFFSET SUMIF SUMIFS COUNTIF COUNTIFS AVERAGEIF AVERAGEIFS SUBTOTAL AGGREGATE LARGE SMALL RANK RANK.EQ".split())
KEYED = {"MATCH": 0, "XMATCH": 0, "VLOOKUP": 0, "HLOOKUP": 0, "XLOOKUP": 0, "LOOKUP": 0, "SWITCH": 0, "CHOOSE": 0}


def norm(v) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(v)).split()).casefold().rstrip(" :")


# ------------------------------------------------------------------------------------------------ a formula as a tree that keeps its text
class Node:
    """add: terms with + and - between them. call: a function and its arguments. par: in brackets. leaf: one operand. op: anything else. str() is the text."""
    __slots__ = ("kind", "name", "parts")

    def __init__(self, kind: str, parts: list, name: str = ""):
        self.kind, self.parts, self.name = kind, parts, name

    def __str__(self) -> str:
        return "".join(map(str, self.parts))

    @property
    def kids(self) -> list:
        return [p for p in self.parts if isinstance(p, Node)]


class _Tree:
    LEVELS = (("=", "<", ">", "<=", ">=", "<>"), ("&",), ("+", "-"), ("*", "/"), ("^",))

    def __init__(self, text: str):
        self.t, self.i, at = [], 0, 0
        while at < len(text) and text[at:].strip():
            m = _TOKEN.match(text, at)
            if not m or m.end() == at:
                raise ValueError(text[at:at + 12])
            self.t.append((m.lastgroup, m[m.lastgroup], m[0]))
            at = m.end()
        self.end = text[at:]

    def op(self) -> str:
        return self.t[self.i][1] if self.i < len(self.t) and self.t[self.i][0] == "op" else ""

    def eat(self, want: str = "") -> str:
        if self.i >= len(self.t) or want and self.op() != want:
            raise ValueError(want)
        self.i += 1
        return self.t[self.i - 1][2]

    def whole(self) -> Node:
        a = self.level(0)
        if self.i != len(self.t):
            raise ValueError("more")
        return a

    def level(self, k: int) -> Node:
        if k == len(self.LEVELS):
            return self.unary()
        parts = [self.level(k + 1)]
        while self.op() in self.LEVELS[k]:
            parts += [self.eat(), self.level(k + 1)]
        return parts[0] if len(parts) == 1 else Node("add" if k == 2 else "op", parts, str(k))

    def unary(self) -> Node:
        if self.op() in ("-", "+", "@"):
            sign = self.eat()
            return Node("un", [sign, self.unary()], sign.strip())
        a = self.atom()
        while self.op() in ("%", "#"):
            a = Node("op", [a, self.eat()], "%")
        while self.op() == ":" or self.i < len(self.t) and self.t[self.i][0] in ("ref", "ident", "table"):      # INDEX(..):B9, and two ranges with a space between
            a = Node("op", [a, self.eat() if self.op() == ":" else "", self.atom()], ":")
        return a

    def atom(self) -> Node:
        if self.i >= len(self.t):
            raise ValueError("end")
        kind, val, _ = self.t[self.i]
        if kind == "name":
            return self.args([self.eat(), self.eat("(")], val.upper().removeprefix("_XLFN.").removeprefix("_XLWS."))
        if kind != "op":
            return Node("leaf", [self.eat()], kind)
        if val == "(":
            return self.args([self.eat()], "")
        if val == "{":
            parts = [self.eat()]
            while self.op() != "}":
                parts.append(self.eat())
            return Node("leaf", ["".join([*parts, self.eat()])], "list")
        raise ValueError(val)

    def args(self, parts: list, name: str) -> Node:
        while True:
            parts.append(Node("leaf", [""], "none") if self.op() in (",", ")") else self.level(0))
            parts.append(self.eat("," if self.op() == "," else ")"))
            if parts[-1].strip() == ")":
                return Node("call" if name else "par", parts, name)


def tree(formula: str) -> Node | None:
    """The tree of "=B2+B3", or None where this reader doesn't know the formula."""
    try:
        t = _Tree(formula.removeprefix("="))
        return Node("top", [t.whole(), t.end])
    except (ValueError, IndexError, RecursionError):
        return None


def _terms(node: Node) -> list:
    """[(sign, the text before it, the term without its sign)] of a sum; a single term is a sum of one."""
    out, sep = [], ""
    for p in node.parts if node.kind == "add" else [node]:
        if isinstance(p, str):
            sep = p
            continue
        sign, body = -1 if sep.strip() == "-" else 1, p
        if not out:
            lead, first = [], p                           # -B2*C2 is a product whose first factor has the sign
            while first.kind == "op" and isinstance(first.parts[0], Node):
                lead.append(first)
                first = first.parts[0]
            if first.kind == "un" and first.name in "+-":
                sign, body = -1 if first.name == "-" else 1, first.parts[1]
                for up in reversed(lead):
                    body = Node(up.kind, [body, *up.parts[1:]], up.name)
        out.append((sign, sep, body))
    return out


# ------------------------------------------------------------------------------------------------ places
@dataclass(eq=False)
class Place:
    """Where the named one stands: lines a..b of a sheet, which are rows (axis "row") or columns, with its label at `lane` and its cells from lo to hi."""
    ws: object
    axis: str
    a: int
    b: int
    lane: int
    lo: int
    hi: int
    cell: object                                      # its label
    part: tuple = ("", "")                            # what stands before and after its name in the label
    sibs: dict = field(default_factory=dict)          # {first line of another one here: its name}
    run: dict = field(default_factory=dict)           # {line: name} of what stands beside it without a gap, whether it is of the kind or not
    sizes: dict = field(default_factory=dict)         # {first line of another one: how many lines it has}
    rows: bool = True                                 # False: nothing but names here, a list of options
    kind: str = ""                                    # "tile": the others are built line by line like it
    lead: int = 0                                     # empty lines that go in before the new one
    at: int = 0                                       # where the new one goes in
    n: int = 0                                        # how many lines go in
    free: bool = False                                # it is written into free cells, nothing moves
    new: int = 0                                      # its first line, once it is in

    @property
    def size(self) -> int:
        return self.b - self.a + 1

    def key(self, line: int, pos: int) -> tuple:
        return (line, pos) if self.axis == "row" else (pos, line)

    def get(self, line: int, pos: int):
        return self.ws._cells.get(self.key(line, pos))

    def ends(self, box: tuple) -> tuple:
        """(first line, last line, first position, last position) of (row, column, row, column)."""
        r1, c1, r2, c2 = box
        return (r1, r2, c1, c2) if self.axis == "row" else (c1, c2, r1, r2)

    def moved(self, m: R.Map) -> None:
        if m.axis != self.axis:
            self.lane = m.one(self.lane)
            self.lo, self.hi = m.span(self.lo, self.hi)
            return
        self.a, self.b = m.one(self.a), m.one(self.b)
        self.at += m.n if self.at >= m.at else 0
        self.new += m.n if self.new and self.new >= m.at else 0
        self.sizes = {m.one(k): v for k, v in self.sizes.items()}
        self.sibs = {m.one(k): v for k, v in self.sibs.items()}

    @property
    def where(self) -> str:
        return f"{self.ws.title}!{self.cell.coordinate}"


class _Lines:
    """A sheet read along one axis: {line: {position: (cell, what it shows)}} of what is filled."""

    def __init__(self, by: dict, axis: str):
        self.axis, self.by = axis, {}
        for (r, c), x in by.items():
            line, pos = (r, c) if axis == "row" else (c, r)
            self.by.setdefault(line, {})[pos] = x

    def text(self, line: int, pos: int) -> str:
        x = self.by.get(line, {}).get(pos)
        return x[1] if x is not None and isinstance(x[1], str) and not is_error(x[1]) else ""


@lru_cache(maxsize=100_000)
def _tokens(text: str) -> tuple:
    """(start, end, kind, text, its parts when it is a reference) of a formula's operands: the same formula is looked at many times."""
    out, at = [], 0
    while at < len(text):
        m = _TOKEN.match(text, at)
        if not m or m.end() == at:
            at += 1
            continue
        at, group, val = m.end(), m.lastgroup, m[m.lastgroup]
        if group in ("str", "ref", "ident", "table"):
            out.append((at - len(val), at, group, val, R._REFS.fullmatch(val) if group == "ref" else None))
    return tuple(out)


def _filled(v) -> bool:
    return isinstance(v, (int, float, _dt.date, _dt.datetime, _dt.time)) or is_error(v)


class _Find:
    """The places of the named one, and which are the others of its kind."""

    def __init__(self, wb, like: str, name: str, sheet: str | None):
        self.wb, self.like, self.name, self.sheet = wb, like, name, sheet
        self.x, self.rx = norm(like), re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, like.split())) + r"(?!\w)", re.I)
        self.values, self.unknown = worked_out(wb)
        self.b = Book(wb, Results(self.values, wb))
        if self.b.too_big:
            raise Refused("the workbook has more cells than can be followed one by one, so it can't be told where everything stands")
        self.cells = {ws.title: {k: (c, self.shown(ws, k)) for k, c in ws._cells.items() if getattr(c, "value", None) not in (None, "")} for ws in wb.worksheets}
        self.lines = {(t, axis): _Lines(by, axis) for t, by in self.cells.items() for axis in ("row", "col")}
        self.was = {id(c): (ws.title, *k) for ws in wb.worksheets for k, c in ws._cells.items()}
        self.before = {id(ws._cells[k[1:]]): v for ws in wb.worksheets for k, v in self.values.items() if k[0] == ws.title and k[1:] in ws._cells}
        self.first = {k: c for ws in wb.worksheets for c in ws._cells.values() for k in [id(c)]}      # holds the cells `before` names
        self.places: list[Place] = []
        self.new_sheets: dict = {}                    # {sheet of the named one: the new one's}
        self.sib_sheets: dict = {}                    # {title, casefolded: the name of the other one}
        self.kin: dict = {}                           # {name, as norm reads it: as it is written} of the others
        self.mentions: list = []                      # labels that name it and were left
        self.asked: dict | None = None                # {(sheet, axis, line): the empty positions that formulas read}
        self.ledgers: list = []                       # sheets that are a list of entries
        self.told: list = []
        self.trees: dict = {}
        self.names = _names(wb)
        self.apart: set = set()                       # results of all of them that stand under the named one
        self.common: set = set()                      # typed cells over the named one that pick among all of them: no part of it

    # ---------------------------------------------------------------- reading
    def shown(self, ws, key):
        raw = _raw(getattr(ws._cells[key], "value", None))
        return self.values.get((ws.title, *key)) if R._is_formula(raw) else raw

    def label(self, cell) -> str:
        x = self.b.cells.get(self.was.get(id(cell)))
        if x is not None and (own := self._single(cell)):
            return own
        if x is None:
            t, r, c = self.was.get(id(cell), ("", 0, 0))
            g = self.lines.get((t, "row"))
            return next((g.text(r, k).strip()[:60] for k in range(c - 1, 0, -1) if g.text(r, k)), "") if g is not None else ""
        return self.b.name(x)[:60]

    def _single(self, cell) -> str:
        """The name of a figure that stands alone beside it, under a table whose headings aren't its own."""
        t, r, c = self.was.get(id(cell), ("", 0, 0))
        g = self.lines.get((t, "row"))
        row = {k: v for k, v in g.by.get(r, {}).items() if k != c - 1} if g is not None else {}
        return g.text(r, c - 1).strip()[:60] if list(row) == [c] else ""

    def say(self, cells) -> str:
        """Inputs!B4 (Growth), Model!B4:D4."""
        ps = _spans([(c, self.label(c)) for c in cells])
        return ", ".join(ps[:12]) + (f" and {len(ps) - 12} more" if len(ps) > 12 else "")

    def tree(self, text: str) -> Node | None:
        if text not in self.trees:
            self.trees[text] = tree(text)
        return self.trees[text]

    def formulas(self):
        """(sheet, cell, formula) of all, an array's too."""
        for ws in self.wb.worksheets:
            for c in list(ws._cells.values()):
                v = _raw(getattr(c, "value", None))
                if R._is_formula(v):
                    yield ws, c, v

    def scan(self, text: str, host: str, row: int = 0) -> list:
        """[(start, end, kind, what it stands for, its box)] of a formula's operands that matter: ref, name, table and text. kind and what it stands for:
        ("x", place) the named one's own cells, ("s", names) others of the kind, ("xs", place) both in one range, ("n", place) the new one, ("o", None)."""
        out = []
        for start, end, group, val, r in _tokens(text):
            if group == "str":
                got = norm(val[1:-1])
                kind = ("x", None) if got == self.x else ("s", {got}) if got in self.kin else ("x", None) if re.match(rf"'?{re.escape(self.x)}'?!", got) else ("o", None)
                out.append((start, end, "str", kind, val))
            elif group == "ref":
                ref = Ref(r, host) if r is not None and not r.group("skip") else None
                if ref is not None:
                    out.append((start, end, "ref", self.stands(ref.sheet, _box(ref)), ref))
            elif group in ("ident", "table"):
                for box in [self.defined(val, host, row)]:
                    if box is not None:
                        out.append((start, end, group, self.stands(*box), val))
        return out

    def defined(self, word: str, host: str, row: int = 0):
        """(sheet, box) of a name or of Table[column], when it is one area."""
        if "[" in word:
            tab = word.partition("[")[0]
            for ws in self.wb.worksheets:
                for t in ws.tables.values():
                    if t.displayName.casefold() == tab.casefold() or not tab and ws.title == host and row and R.range_boundaries(t.ref)[1] <= row <= R.range_boundaries(t.ref)[3]:
                        got = R.structured(t, word[len(tab) + 1:-1], row if ws.title == host else 0)
                        return (ws.title, (got[1], got[0], got[3], got[2])) if got else None
            return None
        text = self.names.get((host.casefold(), word.casefold()), self.names.get(("", word.casefold())))
        m = R._REFS.fullmatch(text) if text else None
        if m is None or m.group("skip"):
            return None
        ref = Ref(m, "")
        return ref.sheet, _box(ref)

    def stands(self, sheet: str, box: tuple) -> tuple:
        t = sheet.casefold()
        for old, new in self.new_sheets.items():
            if old.title.casefold() == t:
                return "x", old
            if new is not None and new.title.casefold() == t:
                return "n", old
        if t in self.sib_sheets:
            return "s", {self.sib_sheets[t]}
        both = None
        for p in self.places:
            if p.ws.title.casefold() != t:
                continue
            if self.common and box[:2] == box[2:] and id(p.ws._cells.get(box[:2])) in self.common:
                return "o", None
            l1, l2, p1, p2 = p.ends(box)
            if p2 < p.lo or p1 > p.hi:
                continue
            if p.a <= l1 and l2 <= p.b:
                return "x", p
            if p.new and p.new <= l1 and l2 < p.new + p.size:
                return "n", p
            if l1 <= p.b and l2 >= p.a:
                both = p
                continue
            got = {p.sibs[s] for s in p.sibs if l1 <= s + p.sizes.get(s, 1) - 1 and l2 >= s}
            if got and not (p.new and l1 <= p.new <= l2):
                return "s", got
        return ("xs", both) if both else ("o", None)

    def reads(self, text, host: str, row: int = 0) -> tuple[bool, set, bool]:
        """(it reads the named one's own cells, the others it reads, it reads a range with both)."""
        got = [k for *_, k, _ in self.scan(str(text), host, row)]
        return any(k == "x" for k, _ in got), set().union(*(v for k, v in got if k == "s")), any(k == "xs" for k, _ in got)

    # ---------------------------------------------------------------- finding
    def look(self) -> None:
        if any(ws.title.casefold() == self.x for ws in self.wb.worksheets):
            self.new_sheets = {ws: None for ws in self.wb.worksheets if ws.title.casefold() == self.x}
        exact, inside, there = [], [], None
        for ws in self.wb.worksheets:
            if ws in self.new_sheets:
                continue
            for _, (c, v) in sorted(self.cells[ws.title].items()):
                if not isinstance(v, str) or isinstance(c, MergedCell):
                    continue
                n = norm(v)
                there = there or (c if n == norm(self.name) else None)
                if n == self.x:
                    exact.append((ws, c))
                elif self.rx.search(v) and len(v) < 120:
                    inside.append((ws, c))
        if norm(self.name) == self.x:
            raise Refused(f"the new one needs a name of its own, and {self.name!r} is the one that is there")
        if there is not None or any(ws.title.casefold() == norm(self.name) for ws in self.wb.worksheets):
            raise Refused(f"there is a {self.name!r} already" + (f", at {there.parent.title}!{there.coordinate}" if there is not None else " (a sheet)"))
        if not exact and not inside and not self.new_sheets:
            near = self._near()
            raise Refused(f"no label in the workbook says {self.like!r}" + (f"; the nearest is {near!r}" if near else "") + ". Name one that is there, as it is written")
        chosen = self._chosen()
        exact, inside = ([(ws, c) for ws, c in got if not self._picked(c, chosen)] for got in (exact, inside))
        if not exact and not inside and not self.new_sheets:
            raise Refused(f"{self.like!r} only stands where it is picked, and no row, column or sheet is called that")
        for ws, c in exact:
            if id(c) in chosen:
                continue
            p = self._place(ws, c)
            if p is not None:
                self._keep(p)
        self._kin(chosen)
        for ws, c in inside:
            self._named_in(ws, c, exact)
        if not self.kin:                                                             # only labels like "Segment B revenue"
            self._kin(chosen)
        for ws in self.wb.worksheets:
            t = ws.title.casefold()
            if ws not in self.new_sheets and self.rx.search(ws.title) and any(self.rx.sub(lambda _: k, ws.title).casefold() in {w.title.casefold() for w in self.wb.worksheets} for k in self.kin.values()):
                self.new_sheets[ws] = None
                self.places = [p for p in self.places if p.ws is not ws]
            elif t in self.kin and self.new_sheets:
                self.sib_sheets[t] = t
        for ws in list(self.new_sheets):
            for k, v in self.kin.items():
                w = next((w for w in self.wb.worksheets if w.title.casefold() == self.rx.sub(lambda _: v, ws.title).casefold()), None)
                if w is not None and w not in self.new_sheets:
                    self.sib_sheets[w.title.casefold()] = k
        for p in self.places:
            self._sibs(p)
        for p in [p for p in self.places if self._is_value(p)]:
            self.places.remove(p)
            self.mentions.append((p.ws, p.cell))
        self._together(exact)
        if not self.places and not self.new_sheets:
            ws, c = (exact or inside)[0]
            raise Refused(f"{ws.title}!{c.coordinate} names {self.like}, but it heads no row, column or block of its own there, so it can't be told what a new one would need")

    def _near(self) -> str:
        import difflib
        words = {norm(v): v for by in self.cells.values() for _, v in by.values() if isinstance(v, str) and len(v) < 60}
        got = difflib.get_close_matches(self.x, words, 1, .6)
        return words[got[0]].strip() if got else ""

    def _chosen(self) -> set:
        """The cells where one is picked: a drop-down that offers it, or what a lookup or a comparison looks for, fixed with two $."""
        out = set()
        for ws in self.wb.worksheets:
            for dv in ws.data_validations.dataValidation:
                if dv.type == "list" and self.x in map(norm, self.options(ws, dv)):
                    out |= {id(ws._cells[k]) for piece in dv.sqref.ranges for k in ws._cells if piece.min_row <= k[0] <= piece.max_row and piece.min_col <= k[1] <= piece.max_col}
        against: dict = {}                                                           # a cell that a formula compares or looks up -> what it is compared with
        for ws, _c, text in self.formulas():
            if "$" not in text and "!" not in text:
                continue
            for key, other in _keys(self.tree(text)):
                a, b = (self._fixed(k, ws.title) for k in (key, other))
                for k, x in ((a, b), (b, a)):
                    if k is not None and (k is a or other is not None):
                        against.setdefault(id(k), (k, set()))[1].add(id(x) if x is not None else "")
        for k, (cell, others) in against.items():
            g = self.lines[cell.parent.title, "row"]
            if k in out or g.by[cell.row].get(cell.column - 1) is None or R._is_formula(_raw(cell.value)):
                continue
            partner = next((against[o] for o in others if o in against), None)
            if partner is not None and (len(partner[1]) > len(others) or id(partner[0]) in out or len(partner[1]) == len(others) == 1 and self._heads_figures(cell)):
                continue                                                             # =IF($B$1=$D$2,D3,C3): D2 is the name over a case, B1 is the switch
            out.add(k)
        return out

    def _picked(self, cell, chosen: set) -> bool:
        """It shows the name since a formula or a switch picked it (the one that sold most, the case in the heading), so nothing there is its own."""
        for _ in range(20):
            raw = _raw(cell.value)
            if id(cell) in chosen or not R._is_formula(raw):
                return id(cell) in chosen
            node = self.tree(raw)
            if node is None or _calls(node):
                return True
            read = [ref for *_, ref in self.scan(raw, cell.parent.title, cell.row) if isinstance(ref, Ref)]
            of = [x[0] for ref in read for by in [next((by for t, by in self.cells.items() if t.casefold() == ref.sheet.casefold()), {})] for x in [by.get(_box(ref)[:2])]
                  if x is not None and isinstance(x[1], str) and self.rx.search(x[1])]
            if len(of) != 1:
                return bool(of)
            cell = of[0]
        return True

    def _fixed(self, node: Node | None, host: str):
        """The one filled cell that a formula names with two $."""
        m = R._REFS.fullmatch(str(node).strip()) if node is not None else None
        if m is None or m.group("skip") or not m.group("r1") or m.group("r2") or not (m.group("c1").startswith("$") and m.group("a1")):
            return None
        ref = Ref(m, host)
        by = next((by for t, by in self.cells.items() if t.casefold() == ref.sheet.casefold()), {})
        return by.get((ref.r[0][1], ref.c[0][1]), (None,))[0]

    def _heads_figures(self, cell) -> bool:
        """A name beside other names, each with a figure under it."""
        by, r, c = self.cells[cell.parent.title], cell.row, cell.column
        return any(isinstance(by.get((r, k), (0, None))[1], str) and _filled(by.get((r + 1, k), (0, None))[1]) for k in (c - 1, c + 1)) and _filled(by.get((r + 1, c), (0, None))[1])

    def options(self, ws, dv) -> list:
        """What a drop-down offers."""
        f = str(dv.formula1 or "")
        if f.startswith('"') and f.endswith('"'):
            return [x.strip() for x in f[1:-1].split(",")]
        m = R._REFS.fullmatch(f.removeprefix("="))
        got = (Ref(m, ws.title).sheet, _box(Ref(m, ws.title))) if m is not None and not m.group("skip") else self.defined(f.removeprefix("="), ws.title)
        if got is None:
            return []
        title = next((t for t in self.cells if t.casefold() == got[0].casefold()), "")
        r1, c1, r2, c2 = got[1]
        return [v for (r, c), (_, v) in sorted(self.cells.get(title, {}).items()) if r1 <= r <= r2 and c1 <= c <= c2]

    # ---------------------------------------------------------------- one place
    def _region(self, g: _Lines, line: int, lane: int) -> tuple[int, int]:
        """(first, last) position of what belongs to a line: up to a gap behind which another table with a name of its own begins."""
        at = g.by.get(line, {})
        lo = hi = lane
        while lo - 1 in at and lo > 1:
            lo -= 1
        for p in sorted(k for k in at if k > lane):
            if p - 1 not in at and p - 1 != lane and g.text(line, p) and not R._is_formula(_raw(at[p][0].value)) and p + 1 in at:
                break
            hi = p
        return lo, hi

    def _heads(self, g: _Lines, ws, line: int, lane: int) -> bool:
        """Nothing but a label stands on the line, or the headings of periods beside it."""
        lo, hi = self._region(g, line, lane)
        rest = [x for p, x in g.by.get(line, {}).items() if lo <= p <= hi and p != lane]
        return all(self._period(ws, c) for c, _ in rest) and (bool(rest) or not self._asked(ws, g.axis, line, lane))

    def _asked(self, ws, axis: str, line: int, lane: int) -> list:
        """The empty cells of a line that formulas read already: its figures are still to come, so its label is no heading."""
        if self.asked is None:
            self.asked = {}
            for home, c, text in self.formulas():
                for m in R._REFS.finditer(text):
                    if not m.group("skip") and m.group("r1") and not m.group("r2"):
                        ref = Ref(m, home.title)
                        r, k = ref.r[0][1], ref.c[0][1]
                        if (r, k) not in self.cells.get(ref.sheet, {}):
                            for a, x, y in (("row", r, k), ("col", k, r)):
                                self.asked.setdefault((ref.sheet, a, x), set()).add(y)
        return sorted(q for q in self.asked.get((ws.title, axis, line), ()) if q > lane)

    def _period(self, ws, cell) -> bool:
        """The heading of a period: a year, a month, a date over its column."""
        if not hasattr(self, "_periods"):
            self._periods = {h.cell.key for side in (self.b.head_rows, self.b.head_cols) for hs in side.values() for hh in hs.values() for h in hh.values() if h.cell is not None and h.period}
        return (ws.title, *R._box(cell.coordinate)[1::-1]) in self._periods

    def _sub(self, g: _Lines, line: int, lane: int, own: str = ""):
        """What a line of a block is called, with the name of its own item left out; None for an empty line."""
        at = g.by.get(line, {})
        for p in range(lane, lane + 3):
            t = g.text(line, p)
            if t:
                t = norm(t)
                return p - lane, (re.sub(rf"(?<!\w){re.escape(own)}(?!\w)", "\0", t) if own else t)
        return (9, "") if any(p >= lane for p in at) else None

    def _axis(self, ws, cell) -> str:
        """Whether the label names a row or a column."""
        span = next((m for m in ws.merged_cells.ranges if (m.min_row, m.min_col) == (cell.row, cell.column)), None)
        if span is not None and (span.max_col > span.min_col) != (span.max_row > span.min_row):
            return "col" if span.max_col > span.min_col else "row"
        rows, cols = self.lines[ws.title, "row"], self.lines[ws.title, "col"]
        lo, hi = self._region(rows, cell.row, cell.column)
        if any(_filled(v) and p > cell.column for p, (_, v) in rows.by[cell.row].items() if lo <= p <= hi):
            return "row"
        below, r = cols.by[cell.column], cell.row + 1
        while r in below:
            if _filled(below[r][1]):
                return "col"
            r += 1
        for r in (cell.row + 1, cell.row + 2):                                      # a heading over lines of its own
            line = rows.by.get(r, {})
            if any(_filled(v) for p, (_, v) in line.items() if p > cell.column) and (rows.text(r, cell.column) or rows.text(r, cell.column + 1)):
                return "row"
        beside = [bool(rows.text(cell.row + d, cell.column)) for d in (-1, 1)], [bool(rows.text(cell.row, cell.column + d)) for d in (-1, 1)]
        return "col" if any(beside[1]) and not any(beside[0]) else "row"

    def _bare(self, p: Place, text: str) -> str:
        """The name in a label that is built like this place's: Segment A in "Segment A growth"."""
        t = norm(text)
        a, z = p.part
        return t[len(a):len(t) - len(z)].strip() if t.startswith(a) and t.endswith(z) and len(t) > len(a) + len(z) else ""

    def _written(self, p: Place, line: int) -> str:
        """The same, as it is written there."""
        t = " ".join(self.lines[p.ws.title, p.axis].text(line, p.lane).split()).rstrip(" :")
        return t[len(p.part[0]):len(t) - len(p.part[1])].strip()

    def _place(self, ws, cell, part: tuple = ("", "")) -> Place | None:
        axis = self._axis(ws, cell)
        g = self.lines[ws.title, axis]
        line, lane = (cell.row, cell.column) if axis == "row" else (cell.column, cell.row)
        if any(p.ws is ws and p.axis == axis and p.a <= line <= p.b and p.lo <= lane <= p.hi for p in self.places):
            return None                                                              # inside a block that is one already
        head = self._heads(g, ws, line, lane)
        p = Place(ws, axis, line, line, lane, lane, lane, cell, part)
        if self._entries(p, g, head):
            p.kind = "ledger"
            return p
        if not self._repeated(p, g) and not self._tiled(p, g, head) and head and not self._merged(p) and not self._under(p, g):
            p.rows = False                                                           # a bare name: an option in a list
        for k in range(p.a, p.b + 1):
            lo, hi = self._region(g, k, next((q for q in range(lane, lane + 3) if q in g.by.get(k, {})), lane)) if k in g.by else (lane, lane)
            p.lo, p.hi = min(p.lo, lo), max(p.hi, hi)
        if not p.kind:
            self._run(p, g, head)
        return p

    def _entries(self, p: Place, g: _Lines, head: bool) -> bool:
        """The line is one of a list of entries: names come more than once and another column tells them apart (Tea, Jan | Coffee, Jan | Tea, Feb). Where the named
        one has the same lines one after the other as another one, it is a table with a block for each instead."""
        if head:
            return False
        first = last = p.a
        while g.text(first - 1, p.lane):
            first -= 1
        while g.text(last + 1, p.lane):
            last += 1
        lines = [k for k in range(first, last + 1) if any(_filled(v) for q, (_, v) in g.by[k].items() if q != p.lane)]
        by: dict = {}
        for k in lines:
            by.setdefault(norm(g.text(k, p.lane)), []).append(k)
        if len(by) < 2 or max(map(len, by.values())) < 2:
            return False
        said = lambda k, q: (lambda v: norm(v) if isinstance(v, str) and not is_error(v) else v if isinstance(v, _dt.date) else None)(g.by[k].get(q, (0, None))[1])      # noqa: E731
        for q in {q for k in lines for q in g.by[k]} - {p.lane}:
            keys = {t: [said(k, q) for k in ks] for t, ks in by.items()}
            if any(None in v or len(set(v)) < len(v) for v in keys.values()):
                continue
            mine = keys.get(self.x, [])
            return not any(t != self.x and v == mine and len(v) > 1 and all(ks == list(range(ks[0], ks[-1] + 1)) for ks in (by[t], by[self.x])) for t, v in keys.items())
        return False

    def _is_value(self, p: Place) -> bool:
        """The name is what a line says ("Main market | US"), no heading of one: nothing comes after it, and what stands before it is the name of its line."""
        if p.size > 1 or p.hi > p.lane:
            return False
        g = self.lines[p.ws.title, p.axis]
        across = self.lines[p.ws.title, "col" if p.axis == "row" else "row"]
        if not p.sibs:
            return p.axis == "col" and bool(across.text(p.lane, p.a - 1)) or p.axis == "row" and bool(g.text(p.a, p.lane - 1))
        own = [norm(g.text(k, p.lane - 1)) for k in [p.a, *p.sibs]]
        return p.axis == "row" and all(own) and len(set(own)) == len(own) and self._counted(p, p.a, p.lane - 1) is None

    def _merged(self, p: Place) -> bool:
        """A label merged over the lines it names."""
        for m in p.ws.merged_cells.ranges:
            if (m.min_row, m.min_col) == (p.cell.row, p.cell.column):
                p.b = m.max_row if p.axis == "row" else m.max_col
        return p.b > p.a

    def _repeated(self, p: Place, g: _Lines) -> bool:
        """Its name stands on every one of its lines: Segment B | Sales, Segment B | Costs."""
        same = lambda k, t: norm(g.text(k, p.lane)) == t                             # noqa: E731
        while same(p.b + 1, self.x):
            p.b += 1
        while same(p.a - 1, self.x):
            p.a -= 1
        if p.b == p.a:
            return False
        what = [self._sub(g, k, p.lane + 1) for k in range(p.a, p.b + 1)]
        for d in (-1, 1):
            k = p.a - 1 if d < 0 else p.b + 1
            while t := norm(g.text(k, p.lane)):
                lines = [k]
                while same(k + d, t):
                    k += d
                    lines.append(k)
                if [self._sub(g, j, p.lane + 1) for j in sorted(lines)] != what:
                    break
                p.sibs[min(lines)], p.sizes[min(lines)] = t, len(lines)
                self.kin.setdefault(t, g.text(k, p.lane).strip())
                k += d
        p.kind = "tile"
        return True

    def _tiled(self, p: Place, g: _Lines, head: bool) -> bool:
        """The lines of a block: those that another one has in the same order between its label and this one's."""
        def others():
            for k in sorted(g.by, key=lambda k: abs(k - p.a)):
                t = self._bare(p, g.text(k, p.lane))
                if t and k != p.a and t != self.x and abs(k - p.a) <= FAR and self._heads(g, p.ws, k, p.lane) == head:
                    yield k, t
        for k, t in others():
            d = abs(k - p.a)
            if d < 2:
                continue
            mine, its = ([self._sub(g, s + j, p.lane, own) for j in range(1, d)] for s, own in ((p.a, self.x), (k, t)))
            if any(x is not None and self.x in (x[1], norm(g.text(s + j, p.lane))) for s in (p.a, k) for j, x in enumerate(its, 1) if s + j != p.a and x is not None):
                continue
            gap = 0
            while its and its[-1] is None and mine[-1] is not None:                  # it stands right on the total, the others have an empty line after them
                its.pop()
                mine.pop()
                gap += 1
            if mine != its or not any(mine):
                continue
            p.b, p.lead, p.kind = p.a + len(mine), gap, "tile"
            for way in (-1, 1):
                s = p.a + way * d
                while (t := self._bare(p, g.text(s, p.lane))) and t != self.x and self._heads(g, p.ws, s, p.lane) == head:
                    if [x for x in (self._sub(g, s + j, p.lane, t) for j in range(1, d - gap))] != mine:
                        break
                    p.sibs[s], p.sizes[s] = t, d
                    self.kin.setdefault(t, self._written(p, s))
                    s += way * d
            return True
        if not head:
            return False
        first = next((x for j in (1, 2) for x in [self._sub(g, p.a + j, p.lane, self.x)] if x), None)
        for k, t in others() if first and first[0] < 9 else ():                      # blocks that are not quite alike
            if next((x for j in (1, 2) for x in [self._sub(g, k + j, p.lane, t)] if x), None) != first:
                continue
            stop = next((j for j in range(k + 1, k + FAR) if j == p.a or g.text(j, p.lane) and self._heads(g, p.ws, j, p.lane)), k)
            known = {x for j in range(k + 1, stop) for x in [self._sub(g, j, p.lane, t)] if x}
            end = p.a
            for j in range(p.a + 1, p.a + len(known) + 6):
                x = self._sub(g, j, p.lane, self.x)
                if x is not None and g.text(j, p.lane) and self._heads(g, p.ws, j, p.lane):
                    break
                end = j if x in known else end
            if end > p.a:
                p.b, p.kind = end, "tile"
                p.sibs[k], self.kin[t] = t, self.kin.get(t) or self._written(p, k)
                p.sizes[k] = max(j for j in range(k, stop) if j == k or self._sub(g, j, p.lane)) - k + 1
                if self._sub(g, p.b + 1, p.lane) is None and p.b + 1 < max(g.by):
                    p.b += 1
                elif k < p.a and self._sub(g, p.a - 1, p.lane) is None:
                    p.lead = 1
                return True
        return False

    def _under(self, p: Place, g: _Lines) -> bool:
        """The only block of its kind: its lines go on to the next empty one."""
        k = p.a + 1
        if self._sub(g, k, p.lane) is None or not any(_filled(v) for q, (_, v) in g.by.get(k, {}).items() if q > p.lane):
            return False
        while self._sub(g, k, p.lane) is not None and not (g.text(k, p.lane) and self._heads(g, p.ws, k, p.lane)):
            k += 1
        p.b, p.lead = k - 1, 0
        if k < max(g.by) and self._sub(g, k, p.lane) is None:
            p.b = k
        return True

    def _run(self, p: Place, g: _Lines, head: bool) -> None:
        """What stands beside a single line without a gap."""
        for d in (-1, 1):
            k = p.a - 1 if d < 0 else p.b + 1
            while (t := norm(g.text(k, p.lane))) and self._heads(g, p.ws, k, p.lane) == head:
                p.run[k] = t
                k += d
        names = list(p.run.values())
        p.kind = "ledger" if names.count(self.x) > 1 and not any(R._is_formula(_raw(c.value)) for k, t in p.run.items() if t == self.x for c, _ in g.by[k].values()) else ""

    def _keep(self, p: Place) -> None:
        if p.kind == "ledger":
            if p.ws not in self.ledgers:
                self.ledgers.append(p.ws)
                self.told.append(f"{p.ws.title} is a list with a line for each entry: no line was added there for {self.name}")
            return
        self.places.append(p)

    # ---------------------------------------------------------------- the others of its kind
    def _kin(self, chosen: set) -> None:
        """Which of the lines beside it are of its kind: those a total adds beside it, a switch picks beside it, a drop-down offers beside it; else those that
        stand beside it on more than one place; else those that are built like it."""
        sure = dict(self.kin)
        for ws in self.wb.worksheets:
            for dv in ws.data_validations.dataValidation:
                got = self.options(ws, dv) if dv.type == "list" else []
                if self.x in map(norm, got):
                    sure.update({norm(v): str(v).strip() for v in got if isinstance(v, str) and norm(v) != self.x and norm(v)})
        aims = set()                                                                 # lines that read it, so they are no others of its kind
        for ws, c, text in self.formulas():
            got = self.scan(text, ws.title, c.row)
            hit = [(k, box, p) for _, _, k, (stands, p), box in got if stands in ("x", "xs") and k != "str"]
            if not hit and not any(stands == "x" for _, _, _, (stands, _), _ in got):
                continue
            aims |= {id(self.lines[ws.title, p.axis].by.get(k, {}).get(p.lane, (None,))[0]) for p in self.places if p.ws is ws for k in [c.row if p.axis == "row" else c.column] if not p.a <= k <= p.b}
            node = self.tree(text)
            read: dict = {}                                                          # a sum over twenty sheets has 380 pairs of 20 operands
            for a, b in _beside(node):
                sure.update(self._named_like(a, b, ws.title, c.row, read))
            for call in _calls(node):
                if call.name in RANGED:
                    for _, _, k, (stands, p), ref in self.scan(str(call), ws.title, c.row):
                        if stands == "xs" and k == "ref" and p.run:
                            l1, l2, *_ = p.ends(_box(ref))
                            lines = range(l1, l2 + 1)
                            if len(lines) <= len(p.run) + 1 and all(j in p.run or j == p.a for j in lines):
                                sure.update({p.run[j]: self.lines[p.ws.title, p.axis].text(j, p.lane).strip() for j in lines if j != p.a})
        out = {t for p in self.places for k, t in p.run.items() if id(self.lines[p.ws.title, p.axis].by[k][p.lane][0]) in aims}
        sure.pop(self.x, None)
        if not sure:
            seen: dict = {}
            for i, p in enumerate(self.places):
                for k, t in p.run.items():
                    seen.setdefault(t, {})[i] = self.lines[p.ws.title, p.axis].text(k, p.lane).strip()
            sure = {t: next(iter(v.values())) for t, v in seen.items() if len(v) > 1 and t not in out and t != self.x}
            for t in [ws.title for ws in self.wb.worksheets] if self.new_sheets else ():
                if norm(t) in seen or any(self._alike(own.title, t) for own in self.new_sheets):
                    sure[norm(t)] = t
        if not sure:
            for p in self.places:
                g = self.lines[p.ws.title, p.axis]
                like = {k: t for k, t in p.run.items() if t not in out and t != self.x and self._built(g, k) == self._built(g, p.a)}
                dated = lambda k: all(W.period(v) for q, (_, v) in g.by[k].items() if q != p.lane and _filled(v))      # noqa: E731, B023 - used at once
                if like and dated(min(like)) and min(like) < p.a and not dated(p.a):
                    like.pop(min(like))                                              # USD | 2026 is the heading over them
                if like and self._adds_up(g, sorted([*like, p.a]), p.lane):
                    like.pop(max(like))
                sure.update({t: g.text(k, p.lane).strip() for k, t in like.items()})
        self.kin = sure

    @staticmethod
    def _adds_up(g: _Lines, lines: list, lane: int) -> bool:
        """The last of these lines is the typed total of the others."""
        *items, last = lines
        got = [(sum(v), t[1]) for q, t in g.by[last].items() if q != lane and _filled(t[1]) and not isinstance(t[1], (str, _dt.date, _dt.time))
               for v in [[x for k in items for x in [g.by[k].get(q, (0, 0))[1]] if isinstance(x, (int, float))]]]
        return len(items) > 1 and bool(got) and any(b for _, b in got) and all(abs(a - b) <= .002 * abs(b) + 1e-9 for a, b in got)

    def _alike(self, own: str, other: str) -> bool:
        """Two sheets that say the same in nearly every cell of words, and work out the same cells."""
        def words(t):
            return {k: norm(v) for k, (c, v) in self.cells[t].items() if isinstance(v, str) and not self.rx.search(v)}, {k for k, (c, _) in self.cells[t].items() if R._is_formula(_raw(c.value))}
        if own == other:
            return False
        (a, f), (b, g) = words(own), words(other)
        return bool(a) and bool(f) and len(set(a.items()) & set(b.items())) >= .8 * max(len(a), len(b)) and len(f & g) >= .8 * max(len(f), len(g))

    @staticmethod
    def _built(g: _Lines, line: int) -> list:
        return sorted((p, "f" if R._is_formula(_raw(c.value)) else "t" if isinstance(v, str) else "n") for p, (c, v) in g.by.get(line, {}).items())

    def _named_like(self, a: Node, b: Node, host: str, row: int, read: dict) -> dict:
        """b stands beside a in a sum or a choice, and a reads the named one: {name: as written} of what b reads in the same place of another one."""
        for n in (a, b):
            if id(n) not in read:
                read[id(n)] = self.scan(str(n), host, row)
        mine, its = read[id(a)], read[id(b)]
        if not any(k[0] == "x" for *_, k, _ in mine) or any(k[0] in ("x", "xs") for *_, k, _ in its):
            return {}
        out = {}
        for (_, _, k1, (s, p), x), (_, _, k2, _, y) in zip(mine, its):
            if s != "x" or k1 != k2:
                continue
            if k1 == "str":
                out[norm(y[1:-1])] = y[1:-1].strip()
                continue
            if k1 != "ref":
                x, y = (self.defined(v, host, row) for v in (x, y))
                if x is None or y is None:
                    continue
                (sx, bx), (sy, by) = x, y
            else:
                sx, bx, sy, by = x.sheet, _box(x), y.sheet, _box(y)
            if not isinstance(p, Place):
                if bx == by:
                    out[norm(sy)] = sy
                    self.sib_sheets[sy.casefold()] = norm(sy)
                continue
            if sx.casefold() != sy.casefold():
                continue
            (l1, _, p1, _), (m1, _, q1, _) = p.ends(bx), p.ends(by)
            t = self.lines[p.ws.title, p.axis].text(m1 - (l1 - p.a), p.lane)
            if p1 == q1 and t and norm(t) != self.x and not self._heads(self.lines[p.ws.title, p.axis], p.ws, m1 - (l1 - p.a), p.lane) != self._heads(self.lines[p.ws.title, p.axis], p.ws, p.a, p.lane):
                out[norm(t)] = t.strip()
        return out

    def _named_in(self, ws, cell, exact: list) -> None:
        """A label that names it among other words, "Segment B growth": a place when the same words stand there with another one's name."""
        if any(p.ws is ws and p.a <= (cell.row if p.axis == "row" else cell.column) <= p.b for p in self.places):
            return
        text = " ".join(str(self.cells[ws.title][cell.row, cell.column][1]).split())
        m = self.rx.search(text)
        before, after = norm(text[:m.start()] + "|").rstrip("|"), norm("|" + text[m.end():]).lstrip("|")
        found = {}
        for axis in ("row", "col"):
            g = self.lines[ws.title, axis]
            line, lane = (cell.row, cell.column) if axis == "row" else (cell.column, cell.row)
            for k in g.by:
                t = norm(g.text(k, lane))
                if k == line or not t.startswith(before) or not t.endswith(after) or len(t) <= len(before) + len(after):
                    continue
                other = t[len(before):len(t) - len(after)].strip()
                if other in self.kin or not self.kin and not exact and (before or after) and self._built(g, k) == self._built(g, line):
                    found.setdefault(axis, {})[k] = other
        if not found:
            if self.kin or exact or self.new_sheets:
                self.mentions.append((ws, cell))
                return
        elif self._axis(ws, cell) not in found:
            self.mentions.append((ws, cell))
            return
        p = self._place(ws, cell, (before, after))
        if p is None:
            return
        p.run = {**p.run, **found.get(p.axis, {})}
        for t in found.get(p.axis, {}).values():
            if t not in self.kin:
                g = self.lines[ws.title, p.axis]
                full = next(" ".join(g.text(k, p.lane).split()) for k, v in found[p.axis].items() if v == t)
                self.kin[t] = full[len(before):len(full) - len(after)].strip()
        self.places.append(p)

    def _sibs(self, p: Place) -> None:
        """The others that stand on this place, and where the lines of the last one end."""
        for k, t in p.run.items():
            t = t if t in self.kin else self._bare(p, t)
            if t in self.kin:
                p.sibs[k], p.sizes[k] = t, 1
        if p.b > p.a:                                                                # merged labels of one width each
            for k in list(p.sibs):
                p.sizes[k] = max(p.sizes[k], next((m.max_row - m.min_row + 1 if p.axis == "row" else m.max_col - m.min_col + 1 for m in p.ws.merged_cells.ranges
                                                   if p.key(k, p.lane) == (m.min_row, m.min_col)), 1))

        g = self.lines[p.ws.title, p.axis]
        for c in self._own(p):                                                       # a rate at the far end of its heading line: the block's own formulas read it
            if R._is_formula(raw := _raw(c.value)):
                for *_, ref in self.scan(raw, p.ws.title, c.row):
                    if isinstance(ref, Ref) and ref.sheet.casefold() == p.ws.title.casefold():
                        l1, l2, _, p2 = p.ends(_box(ref))
                        if p.a <= l1 and l2 <= p.b and p.hi < p2 and (l1, p2) != (1, R.LAST[p.axis]) and p2 in g.by.get(l1, {}):
                            p.hi = p2
        if p.sibs:                                                                   # what stands behind a gap, where none of the others has anything, is no part of it
            mine = {q for k in range(p.a, p.b + 1) for q in g.by.get(k, {})}
            its = {q for s in p.sibs for k in range(s, s + p.sizes[s]) for q in g.by.get(k, {})}
            q = p.lane + 1
            while q <= p.hi:
                if q not in mine and q not in its and not any(x > q for x in its):
                    p.hi = q - 1
                q += 1
            reach = []                                                               # its own figures may still be missing: as far as the others go without a gap
            for s in p.sibs:
                its, q = {q for k in range(s, s + p.sizes[s]) for q in g.by.get(k, {})}, p.lane
                while q + 1 in its:
                    q += 1
                reach.append(q)
            p.hi = max(p.hi, min(reach))
        for k in range(p.a, p.b + 1):
            if g.by.get(k, {}).keys() <= {p.lane}:
                p.hi = max([p.hi, *self._asked(p.ws, p.axis, k, p.lane)])

    # ---------------------------------------------------------------- do they belong together
    def _together(self, exact: list) -> None:
        """Every place has another of the kind on it, or a formula ties it to one that has. Otherwise the label may stand for something else: Refused."""
        spots = [*self.places, *self.new_sheets]
        ties: dict = {i: set() for i in range(len(spots))}
        index = {id(s): i for i, s in enumerate(spots)}
        for ws, c, text in self.formulas():
            hosts = {index[id(s)] for s in spots if (s is ws if s in self.new_sheets else s.ws is ws and s.a <= (c.row if s.axis == "row" else c.column) <= s.b
                                                     and s.lo <= (c.column if s.axis == "row" else c.row) <= s.hi)}
            if not hosts:
                continue
            for *_, (kind, p), _ in self.scan(text, ws.title, c.row):
                if kind in ("x", "xs") and p is not None:
                    for h in hosts:
                        ties[h].add(index[id(p)])
                        ties[index[id(p)]].add(h)
        firm = {i for i, s in enumerate(spots) if (s in self.new_sheets or s.sibs) and (self.sheet is None or R._same((s if s in self.new_sheets else s.ws).title, self.sheet))}
        if not firm and spots:
            at = [i for i, s in enumerate(spots) if self.sheet is None or R._same((s if s in self.new_sheets else s.ws).title, self.sheet)]
            if not at:
                raise Refused(f"{self.like} heads no row, column or block on the sheet {self.sheet!r}")
            firm = {at[0]}
        names = {t for i in firm if isinstance(spots[i], Place) for t in spots[i].sibs.values()}
        firm |= {i for i, s in enumerate(spots) if isinstance(s, Place) and names & set(s.sibs.values())}           # beside the same others as the one on `sheet`
        todo = list(firm)
        while todo:
            for k in ties[todo.pop()] - firm:
                firm.add(k)
                todo.append(k)
        for i, p in enumerate(spots):
            if i in firm:
                continue
            g = self.lines[p.ws.title, p.axis]
            if self.sheet is not None or not any(_filled(v) or R._is_formula(_raw(c.value)) for k in range(p.a, p.b + 1) for q, (c, v) in g.by.get(k, {}).items() if p.lo <= q <= p.hi):
                self.mentions.append((p.ws, p.cell))
                continue
            first = next(s for j, s in enumerate(spots) if j in firm)
            raise Refused(f"{self.like} at {p.where} seems to be something else than {self.like} at {first.where if isinstance(first, Place) else 'its own sheet'}: nothing "
                          "ties the two together and no other of its kind stands beside it. Name the sheet of the one that is meant in `sheet`, or give one of them another name first")
        self.places = [p for i, p in enumerate(self.places) if i in firm]


def _names(wb) -> dict:
    """{(sheet or "", name): what it refers to}, all in lower case but the reference."""
    out = {("", k.casefold()): str(d.attr_text or "") for k, d in wb.defined_names.items()}
    out.update({(ws.title.casefold(), k.casefold()): str(d.attr_text or "") for ws in wb.worksheets for k, d in ws.defined_names.items()})
    return out


def _box(ref: Ref) -> tuple:
    """(first row, first column, last row, last column) of a reference."""
    r, c = [v for _, v in ref.r] or [1, R.LAST["row"]], [v for _, v in ref.c] or [1, R.LAST["col"]]
    return min(r), min(c), max(r), max(c)


def _walk(node: Node):
    yield node
    for k in node.kids:
        yield from _walk(k)


def _calls(node: Node | None) -> list:
    return [n for n in _walk(node) if n.kind == "call"] if node is not None else []


def _keys(node: Node | None) -> list:
    """What a formula looks for or compares with something: [(the operand it picks by, the other side of an = or None)]."""
    out = []
    for n in _walk(node) if node is not None else ():
        if n.kind == "call" and n.name in KEYED and n.kids:
            out.append((n.kids[KEYED[n.name]], None))
        elif _compares(n):
            out.append(tuple(n.kids))
    return out


def _compares(n: Node) -> bool:
    return n.kind == "op" and n.name == "0" and len(n.kids) == 2 and str(n.parts[1]).strip() in ("=", "<>")


def _flags(a: Node, b: Node) -> list:
    """[(what the switch must say for a, the switch)] of (case=2)*D3 beside (case=1)*C3."""
    its = [[str(k).strip() for k in n.kids] for n in _walk(b) if _compares(n)]
    return [(n.kids[i], n.kids[1 - i]) for n in _walk(a) if _compares(n) for i in (1, 0) if n.kids[i].kind == "leaf"
            and any(str(n.kids[1 - i]).strip() == t[1 - i] and str(n.kids[i]).strip() != t[i] for t in its)]


def _beside(node: Node | None):
    """Pairs of what stands beside each other on one level: two terms of a sum with one sign, two arguments of SUM or CHOOSE, two branches of IF or SWITCH."""
    for n in _walk(node) if node is not None else ():
        yield from _pairs(n)


def _pairs(n: Node):
    """The same, of one level alone."""
    if n.kind in ("add", "call"):
        level = []
        if n.kind == "add":
            level = [[b for s, _, b in _terms(n) if s == sign] for sign in (1, -1)]
        elif n.kind == "call" and n.name in SUMS:
            level = [n.kids]
        elif n.kind == "call" and n.name == "CHOOSE":
            level = [n.kids[1:]]
        elif n.kind == "call" and n.name == "SWITCH":
            level = [[*n.kids[2::2], *(n.kids[-1:] if len(n.kids) % 2 == 0 else [])], n.kids[1:-1:2]]
        elif n.kind == "call" and n.name == "IFS":
            level = [n.kids[1::2]]
        elif n.kind == "call" and n.name == "IF":
            level = [_branches(n), [k for c in _conditions(n) for k in c.kids]]
        for group in level:
            yield from ((a, b) for a in group for b in group if a is not b and a.kind == b.kind)


def _branches(n: Node) -> list:
    """The values of IF(a,x,IF(b,y,z)): x, y, z."""
    out = []
    while n.kind == "call" and n.name == "IF" and len(n.kids) > 1:
        out.append(n.kids[1])
        if len(n.kids) < 3:
            return out
        n = n.kids[2]
    return [*out, n]


def _conditions(n: Node) -> list:
    out = []
    while n.kind == "call" and n.name == "IF":
        out.append(n.kids[0])
        if len(n.kids) < 3:
            break
        n = n.kids[2]
    return out


# ------------------------------------------------------------------------------------------------ putting the new one in
class _Put(_Find):
    """Lines go in, ranges go on, cells are written."""

    def ready(self) -> None:
        """What each cell of the named one becomes in the new one, and where it goes in. Decided before anything moves."""
        self.what: dict = {}                          # id of a cell -> ("copy" | "text" | "formula" | "empty" | "id", value)
        self.chain: dict = {}                         # {(place, line in the block, position): (the last one's cell, its first line, that of the one before it)}
        self.alias: dict = {}
        self.new_cells: dict = {}                     # id of a new cell -> the cell it is like
        self.fresh_names, self.merge_later, self.through, self.running, self.cuts = [], [], False, set(), []
        self.onward: dict = {}                        # {name of the one before: the named one's formulas that read it, and so do the new one's}
        self.stepped: list = []                       # switches that OFFSET goes on by
        self.empty, self.words, self.copied, self.typed_in = [], [], [], []
        self.numbers: dict = {}                       # {(sheet, row, column): the numbers a switch cell picks the others and the named one by}
        self.last, self.summed, self.keyed = False, set(), set()       # last: it goes in behind all others of its kind, because their order counts
        self._shared_switch()
        self.case = self._is_case()
        self._closed_sums()
        for p in self.places:
            self._of_all(p)
        for p in [*self.places, *self.new_sheets]:
            self._hollow(p)
        for p in self.places:
            self._chained(p)
            for c in self._own(p):
                self.what[id(c)] = self._what(p, c)
        for ws in self.new_sheets:
            for c in ws._cells.values():
                if getattr(c, "value", None) is not None:
                    self.what[id(c)] = self._what(ws, c)
        self._twin_was = {i: t[0] for p in [*self.places, *self.new_sheets] for c in (self._own(p) if isinstance(p, Place) else p._cells.values()) for i in [id(c)]
                          for t in [self._twin(p, c)] if t is not None}
        self._typed_totals()
        for p in self.places:
            k = p.b + 1
            while k in p.sibs:
                k += p.sizes[k]
            p.at = k if self.last else p.b + 1
            p.lead = p.lead if p.at == k else 0
            p.n = p.lead + p.size
            p.tail = p.at == k
        groups: dict = {}
        for p in self.places:
            groups.setdefault((p.ws.title, p.axis, p.at), []).append(p)
        for ps in groups.values():
            free = all(self._room(p) for p in ps)
            for p in ps:
                p.free = free
            if not free:
                self._cut(ps, ps[0].at)

    def _shared_switch(self) -> None:
        """The cell that picks the case can stand over the first case: where no other one has anything and a formula reads it beside the others, it is everybody's."""
        alone = {}
        for p in self.places if any(p.sibs for p in self.places) else ():
            g = self.lines[p.ws.title, p.axis]
            blocks = {p.a: p.size, **{s: p.sizes[s] for s in p.sibs}}
            for a, n in blocks.items() if p.sibs else ():
                for k in range(a, a + n):
                    for pos, (c, _) in g.by.get(k, {}).items():
                        if p.lo <= pos <= p.hi and isinstance(c.value, (int, float)) and not any(pos in g.by.get(s + k - a, {}) for s in blocks if s != a and k - a < blocks[s]):
                            alone[p.ws.title.casefold(), c.row, c.column] = id(c)
        for ws, c, text in self.formulas() if alone else ():
            if self.stands(ws.title, (c.row, c.column) * 2)[0] != "o":
                continue
            node = self.tree(text)
            picks = [k for n in _calls(node) if n.name in ("CHOOSE", "SWITCH", "INDEX", "OFFSET") for k in (n.kids[:1] if n.name in ("CHOOSE", "SWITCH") else n.kids[1:])]
            if len({str(v) if k == "s" else k for *_, (k, v), _ in self.scan(text, ws.title, c.row) if k != "o"}) > 1:
                picks += [k for ks in _keys(node) for k in ks if k is not None]
            self.common |= {alone[at] for k in picks for n in _walk(k) for at in [self._one_cell(n, ws.title) if n.kind == "leaf" else None] if at in alone}
        self.apart |= self.common

    def _closed_sums(self) -> None:
        """'Tea and Coffee' adds up these two: a sum that is named after every line it holds stays as it is."""
        self.closed: set = set()
        kin = [re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, k.split())) + r"(?!\w)", re.I) for k in self.kin]
        named = [(t, r, c, v) for t, by in self.cells.items() for (r, c), (_, v) in by.items() if isinstance(v, str) and len(v) < 120 and self.rx.search(v) and any(k.search(v) for k in kin)]
        rows, cols = {(t, r) for t, r, _, _ in named}, {(t, c) for t, _, c, _ in named}
        for ws, c, text in self.formulas() if named else ():
            over = []
            for axis, line, pos, on in (("row", c.row, c.column, rows), ("col", c.column, c.row, cols)):
                if (ws.title, line) in on:
                    g = self.lines[ws.title, axis]
                    over.append(next((g.text(line, k) for k in range(pos - 1, 0, -1) if g.text(line, k)), ""))
            if not any(self.rx.search(t) for t in over):
                continue
            x, others, ranged = False, set(), False
            for *_, (k, who), ref in self.scan(text, ws.title, c.row):
                x, ranged = x or k in ("x", "xs"), ranged or k == "xs"
                if k == "s":
                    others |= {norm(w) for w in who}
                elif k == "xs" and isinstance(ref, Ref):
                    l1, l2, *_ = who.ends(_box(ref))
                    others |= {norm(w) for s, w in who.sibs.items() if l1 <= s <= l2}
            says = lambda w, t: re.search(rf"(?<!\w){re.escape(w)}(?!\w)", norm(t))                       # noqa: E731
            if x and others and any(self.rx.search(t) and all(says(w, t) for w in others) for t in over):
                self.closed.add(id(c))
                self.last = self.last or ranged                                      # a line put in between would be in its range

    def _hollow(self, p) -> None:
        """Cells the named one should have a typed figure in and has none yet, as the others do or since formulas read them: the new one waits for it, too."""
        at = set()
        if isinstance(p, Place):
            g = self.lines[p.ws.title, p.axis]
            for k in range(p.a, p.b + 1):
                mine = g.by.get(k, {})
                at |= {p.key(k, q) for s in p.sibs if k - p.a < p.sizes[s] for q, (c, v) in g.by.get(s + k - p.a, {}).items()
                       if p.lo <= q <= p.hi and q not in mine and isinstance(v, (int, float)) and not R._is_formula(_raw(c.value))}
                at |= {p.key(k, q) for q in self._asked(p.ws, p.axis, k, p.lane) if q <= p.hi and mine}
        else:
            for t, by in self.cells.items():
                if t.casefold() in self.sib_sheets:
                    at |= {k for k, (c, v) in by.items() if k not in self.cells[p.title] and isinstance(v, (int, float)) and not R._is_formula(_raw(c.value))}
        ws = p.ws if isinstance(p, Place) else p
        for r, c in sorted(at):
            cell = ws.cell(r, c)
            if not isinstance(cell, MergedCell) and cell.value is None:
                self.what[id(cell)], self.was[id(cell)], self.first[id(cell)] = ("empty", None), (ws.title, r, c), cell

    def _own(self, p: Place) -> list:
        """The filled cells of the named one on a place."""
        g = self.lines[p.ws.title, p.axis]
        return [c for k in range(p.a, p.b + 1) for q, (c, _) in g.by.get(k, {}).items() if p.lo <= q <= p.hi and id(c) not in self.apart]

    def _of_all(self, p: Place) -> None:
        """A result of all of them that only stands on the first one's line, since it has to stand somewhere: no part of the named one."""
        g = self.lines[p.ws.title, p.axis]
        for c in self._own(p) if p.sibs else ():
            line, pos = (c.row, c.column) if p.axis == "row" else (c.column, c.row)
            if pos <= p.lane or not R._is_formula(raw := _raw(c.value)) or any(pos in g.by.get(s + line - p.a, {}) for s in p.sibs if line - p.a < p.sizes[s]):
                continue
            x, s, xs = self.reads(raw, p.ws.title, c.row)
            if xs or x and s:
                self.apart.add(id(c))

    def _room(self, p: Place) -> bool:
        """The lines after it are free, and lines put in there would part what stands beside them."""
        g = self.lines[p.ws.title, p.axis]
        if any(p.lo <= q <= p.hi for k in range(p.at, p.at + p.n + 1) for q in g.by.get(k, {})):
            return False
        after = [k for k in g.by if k >= p.at]
        return not after or any(not p.lo <= q <= p.hi for k in after for q in g.by[k])

    def _is_case(self) -> bool:
        """It is one of several of which a switch picks one, so its figures are never added to the others'."""
        picked = by_name = added = False
        for ws, c, text in self.formulas():
            got = self.scan(text, ws.title, c.row)
            if not any(k in ("x", "xs") for *_, (k, _), _ in got) and "OFFSET" not in text.upper():
                continue
            node, read = self.tree(text), {}
            for n in _walk(node) if node is not None else ():
                pairs = [(a, b) for a, b in _pairs(n) if self._pair(a, b, ws.title, c.row, read)]
                if n.kind == "add" or n.kind == "call" and n.name in ("SUM", "SUBTOTAL", "SUMPRODUCT", "SUMIF", "SUMIFS"):
                    picked = picked or any(_flags(a, b) for a, b in pairs)
                    pairs = [(a, b) for a, b in pairs if not _flags(a, b)]
                    both = [(p, ref) for a in ([n] if n.kind == "call" else ()) for *_, (k, p), ref in self.scan(str(a), ws.title, c.row) if k == "xs" and isinstance(ref, Ref) and p.sibs]
                    if n.kind == "call" and n.name != "SUM" and both and any(self._switch(k, ws.title) for k in _walk(n)):
                        by_name, both = True, []                                     # =SUMPRODUCT((names=$B$1)*figures) picks one
                    added = added or bool(pairs or both)
                    for a, _ in pairs:
                        self._adds(str(a), ws.title, c.row)
                    for p, ref in both:
                        self.summed |= {(id(p), q) for q in range(p.ends(_box(ref))[2], min(p.ends(_box(ref))[3], p.hi) + 1)}
                elif n.kind == "call" and n.name in ("CHOOSE", "IF", "SWITCH", "IFS") and pairs:
                    picked = True
                    self.last = self.last or n.name == "CHOOSE"
                elif n.kind == "call" and n.name in ("INDEX", "HLOOKUP", "VLOOKUP", "XLOOKUP", "LOOKUP", "OFFSET", "MATCH", "XMATCH"):
                    here = [(p, ref) for *_, (k, p), ref in self.scan(str(n), ws.title, c.row) if k == "xs" and isinstance(ref, Ref) and p.sibs]
                    by_name = by_name or bool(here) and any(self._switch(k, ws.title) for k in _walk(n))
                    if n.name in ("INDEX", "OFFSET") and here and any(self._switch(k, ws.title) and k.kind == "leaf" for k in n.kids[1:]):
                        self.last = True
                    if n.name == "OFFSET" and (steps := self._steps(n, ws.title, c.row)) is not None:
                        by_name = self.last = True
                        self.stepped.append(steps)
                    if n.name in ("MATCH", "XMATCH", "HLOOKUP", "VLOOKUP", "XLOOKUP", "LOOKUP"):
                        self.keyed |= {(id(p), p.ends(_box(ref))[2]) for p, ref in here}
        for ws in self.wb.worksheets:
            for dv in ws.data_validations.dataValidation:
                by_name = by_name or dv.type == "list" and self.x in map(norm, self.options(ws, dv)) and not any(p.ws is ws and self._holds(p, dv.sqref) for p in self.places)
        case = (picked or by_name) and not added                                     # a page that shows one segment of a sum picks, too
        self.last = self.last or case
        return case

    def _steps(self, n: Node, host: str, row: int):
        """The switch of =OFFSET($C3,0,$B$1-1), which starts on the first of them or right before it and goes on by the number of the case."""
        m = R._REFS.fullmatch(str(n.kids[0]).strip())
        sw = next((k for a in n.kids[1:3] for k in _walk(a) if self._switch(k, host)), None)
        if m is None or m.group("skip") or sw is None:
            return None
        ref = Ref(m, host)
        for p in self.places:
            l1, l2, p1, p2 = p.ends(_box(ref))
            if p.sibs and p.ws.title.casefold() == ref.sheet.casefold() and l1 == l2 and p.lo <= p1 and p2 <= p.hi and 0 <= min([*p.sibs, *p.run, p.a]) - l1 <= 1:
                at = next(a for a in n.kids[1:3] if sw in list(_walk(a)))
                less = re.fullmatch(re.escape(str(sw).strip()) + r"(?:-(\d+))?", re.sub(r"\s", "", str(at).strip("() ")))
                return sw, host, p, l1, int(less[1] or 0) if less else None
        return None

    def _holds(self, p: Place, sqref) -> bool:
        return any(l1 <= p.b and l2 >= p.a for m in sqref.ranges for l1, l2, *_ in [p.ends((m.min_row, m.min_col, m.max_row, m.max_col))])

    def _switch(self, node: Node, host: str) -> bool:
        """One typed cell, fixed with $ or on another sheet, that stands on no line of the kind."""
        m = R._REFS.fullmatch(str(node).strip()) if node.kind == "leaf" else None
        got = None
        if m is not None and not m.group("skip") and m.group("r1") and not m.group("r2"):
            ref = Ref(m, host)
            got = ref.sheet, _box(ref)
        elif node.kind == "leaf" and node.name == "ident":
            got = self.defined(str(node).strip(), host)
        if got is None or got[1][:2] != got[1][2:] or self.stands(*got)[0] != "o":
            return False
        title = next((t for t in self.cells if t.casefold() == got[0].casefold()), None)
        x = self.cells.get(title, {}).get(got[1][:2])
        return x is not None and not R._is_formula(_raw(x[0].value)) and not any(p.ws.title == title and l1 in (*p.run, *p.sibs) and p.lo <= p1 <= p.hi for p in self.places for l1, _, p1, _ in [p.ends(got[1])])

    def _pair(self, a: Node, b: Node, host: str, row: int, read: dict) -> bool:
        """a reads the named one alone, b another of its kind. read: what the operands of this formula read, as far as it is known."""
        for n in (a, b):
            if id(n) not in read:
                read[id(n)] = self.reads(n, host, row)
        (x, s, xs), (y, t, _) = read[id(a)], read[id(b)]
        return x and not s and not xs and bool(t) and not y

    def _adds(self, text: str, host: str, row: int) -> None:
        for *_, (k, p), ref in self.scan(text, host, row):
            if k == "x" and isinstance(p, Place) and isinstance(ref, Ref):
                l1, l2, p1, p2 = p.ends(_box(ref))
                self.summed |= {(id(p), q) for q in range(p1, min(p2, p.hi) + 1)}

    def _twin(self, p, cell):
        """The cell of another one of the kind that stands in the same place."""
        if not isinstance(p, Place):
            t = next(iter(self.sib_sheets), None)
            by = next((by for s, by in self.cells.items() if s.casefold() == t), {})
            return by.get((cell.row, cell.column))
        line, pos = (cell.row, cell.column) if p.axis == "row" else (cell.column, cell.row)
        g, own = self.lines[p.ws.title, p.axis], self._line_name(p, line, p.a)
        for s in sorted(p.sibs, key=lambda s: abs(s - p.a)):
            n = p.sizes.get(s, 1)
            at = s + line - p.a if n == p.size or not isinstance(own, str) else next((k for k in range(s + 1, s + n) if self._line_name(p, k, s) == own), 0)
            if at and at < s + n:
                return g.by.get(at, {}).get(pos)
        return None

    def _what(self, p, cell) -> tuple:
        v, raw = self.shown(cell.parent, (cell.row, cell.column)), _raw(cell.value)
        twin, place = self._twin(p, cell), isinstance(p, Place)
        line, pos = ((cell.row, cell.column) if p.axis == "row" else (cell.column, cell.row)) if place else (cell.row, cell.column)
        if isinstance(cell.value, DataTableFormula):
            raise Refused(f"{cell.parent.title}!{cell.coordinate} belongs to a what-if data table of {self.like}, and Excel has no way to copy one with other input cells. Add the new one's table by hand")
        if R._is_formula(raw):
            got = self.scan(raw, cell.parent.title, cell.row)
            if any(k != "str" for _, _, k, _, _ in got) or not re.search(r"\d", raw) or v == 0:          # =0 is no figure of its own
                return "formula", raw
            return ("copy", raw) if self.case and not (place and (id(p), pos) in self.summed) else ("empty", v)     # =12*4 is a typed figure
        if isinstance(v, str):
            if self.rx.search(v):
                return "text", self.renamed(v)
            if place and pos < p.lane and twin is not None and (new := self._counted(p, line, pos)) is not None:
                return "id", new
            if twin is not None and isinstance(twin[1], str) and norm(twin[1]) != norm(v) and not self.case and (place and pos > p.lane or self._beside_label(cell)):
                return "empty", v                                                    # words of its own: a lender, a currency, a remark
            if twin is None and place and pos > p.lane and not self.case and not self._unit(p, line, pos, v):
                return "empty", v
            return "copy", cell.value
        if place and (pos < p.lane or (id(p), pos) in self.keyed) and (new := self._counted(p, line, pos)) is not None:
            return "id", new
        if self.case and not (place and (id(p), pos) in self.summed):
            return "copy", cell.value
        if (not place or p.size > 1) and (twin is None or twin[1] == v) and (self._period(cell.parent, cell) or twin is not None and W.period(v) and not self.b.readers(self.was[id(cell)])):
            return "copy", cell.value                                                # the years over the figures
        return "empty", v

    def _beside_label(self, cell) -> bool:
        """A word with the name of its line before it."""
        return isinstance(self.cells[cell.parent.title].get((cell.row, cell.column - 1), (0, None))[1], str)

    def _unit(self, p: Place, line: int, pos: int, v: str) -> bool:
        """The same word stands on other lines of this column, too, or it names a line of the block."""
        g = self.lines[p.ws.title, p.axis]
        return p.size > 1 and pos <= p.lane + 1 or sum(1 for k in g.by if k != line and norm(g.text(k, pos)) == norm(v)) > 0

    def _counted(self, p: Place, line: int, pos: int):
        """The next number of a list that is numbered 1, 2, 3 or S1, S2."""
        from meshpool_harness.xl_periods import next_name
        g = self.lines[p.ws.title, p.axis]
        got = [g.by.get(s + line - p.a, {}).get(pos, (0, None))[1] for s in sorted([*p.sibs, p.a])]
        if len(got) < 2:
            return None
        if all(type(v) is int for v in got) and got == list(range(got[0], got[0] + len(got))):
            self.last = True
            return got[-1] + 1
        if all(isinstance(v, str) for v in got) and all(next_name(a, b) is not None for a, b in zip(got, got[1:])):
            self.last = True
            return next_name(got[-2], got[-1])
        return None

    def _chained(self, p: Place) -> None:
        """Formulas that go on from the one before: a running total, a facility that is paid from what the one before leaves. The new one then comes last and
        goes on from the last one, whichever of them was named."""
        if self.case or not p.sibs:
            return
        g, size = self.lines[p.ws.title, p.axis], lambda s: p.size if s == p.a else p.sizes[s]
        items = sorted([*p.sibs, p.a])
        pairs = [(u, v) for u, v in zip(items, items[1:]) if u + size(u) == v or p.kind == "tile" and v - u - size(u) <= 1]
        if len(pairs) != len(items) - 1:
            return
        if p.size == 1:
            for q in {q for s in items for q in g.by.get(s, {})}:
                cells = [g.by.get(s, {}).get(q) for s in items]
                if all(x is not None and self._to_here(p, x[0], s) for x, s in list(zip(cells, items))[1:]):
                    self.running |= {id(x[0]) for x in cells if x is not None}
        links = []
        for u, v in pairs:                                                           # {(line in the block, position): what it reads of the one before}
            got: dict = {}
            for k in range(v, v + size(v)):
                for q, (c, _) in g.by.get(k, {}).items():
                    if not p.lo <= q <= p.hi or not R._is_formula(raw := _raw(c.value)) or id(c) in self.running:
                        continue
                    for *_, ref in self.scan(raw, p.ws.title, c.row):
                        if isinstance(ref, Ref) and ref.sheet.casefold() == p.ws.title.casefold() and ref.ends(p.axis) and not ref.ends(p.axis)[0][0]:
                            l1, l2, p1, p2 = p.ends(_box(ref))
                            if u <= l1 and l2 < u + size(u):
                                got.setdefault((k - v, q), set()).add((l1 - u, l2 - u, p1, p2))
            links.append(got)
        same = {at for at in links[0] if all(x.get(at) == links[0][at] for x in links)}
        for d, q in sorted(same):
            u, v = pairs[-1]
            c = g.by[v + d][q][0]
            if len(pairs) == 1:
                twin = g.by.get(u + d, {}).get(q)
                if not self._goes_on(_raw(c.value), _raw(twin[0].value) if twin is not None else None, p, v, any(a[0] == d and a[2] == q for a in links[0][d, q])):
                    if v == p.a:
                        self.onward.setdefault(p.sibs[u], []).append(c)
                    continue
            self.chain[id(p), d, q] = (c, v, u)
            self.last = True

    def _to_here(self, p: Place, cell, line: int) -> bool:
        """A range that starts further up and ends on the cell's own line: =SUM(B$2:B4)."""
        raw = _raw(cell.value)
        return R._is_formula(raw) and any(isinstance(ref, Ref) and ref.sheet.casefold() == p.ws.title.casefold() and len(e := ref.ends(p.axis)) == 2 and e[1][1] == line and not e[1][0]
                                          and e[0][1] < line for *_, ref in self.scan(raw, p.ws.title, cell.row))

    def _goes_on(self, raw: str, twin, p: Place, line: int, same: bool) -> bool:
        """Whether, with one other before it only, the named one goes on from it: built like that one, or adding to it."""
        def bare(t):
            return re.sub(r"\s", "", R._REFS.sub("#", t))
        if R._is_formula(twin) and bare(twin) == bare(raw):
            return True
        own = [p.ends(_box(r))[:2] for *_, r in self.scan(raw, p.ws.title) if isinstance(r, Ref) and r.sheet.casefold() == p.ws.title.casefold()]
        return same and any(line <= a and b < line + p.size for a, b in own)

    def _typed_totals(self) -> None:
        """A total that holds the named one in a typed number can't take in the new one: Refused."""
        def total(p, pos):
            g, out = self.lines[p.ws.title, p.axis], []
            for s in [*p.sibs, p.a]:
                v = g.by.get(s, {}).get(pos, (0, None))[1]
                if not isinstance(v, (int, float)) or isinstance(v, bool):
                    return None
                out.append(v)
            return sum(out) if len(out) > 1 and any(out) else None

        def same(a, b):
            digits = len(repr(b).partition(".")[2]) if isinstance(b, float) else 0
            return abs(a - b) <= min(.5 * 10 ** -min(digits, 9), .002 * abs(b)) + 1e-9
        for p in self.places:
            if p.size > 1 or not p.sibs or self.case:
                continue
            g, k = self.lines[p.ws.title, p.axis], max([*p.sibs, p.a]) + 1
            k = k if k in g.by else k + 1
            if any(q.ws is p.ws and q.axis == p.axis and (k in q.sibs or q.a <= k <= q.b) for q in self.places):
                continue
            line = {q: x for q, x in g.by.get(k, {}).items() if q > p.lane and q <= p.hi and not isinstance(x[1], str)}
            typed = {q: x for q, x in line.items() if not R._is_formula(_raw(x[0].value)) and isinstance(x[1], (int, float)) and x[1]}
            hits = [x[0] for q, x in sorted(typed.items()) if (t := total(p, q)) is not None and same(t, x[1])]
            if hits and len(hits) == len(typed):
                self._no_typed(hits[0], "the sum of its lines")
        for ws, c, text in self.formulas():
            x, s, xs = self.reads(text, ws.title, c.row)
            if x or xs or not s or self.case or self._of_another(ws, c):              # =B3*(1+growth) is the other one's own line
                continue
            node = self.tree(text)
            for n in _walk(node) if node is not None else ():
                terms = _terms(n) if n.kind == "add" else []
                typed = [float(str(b)) for _, _, b in terms if b.kind == "leaf" and b.name == "num"]
                read = [b for _, _, b in terms if self.reads(b, ws.title, c.row)[1]]
                if not typed or not read:
                    continue
                near = [self.cells[ws.title].get((c.row + i, c.column + j)) for i, j in ((0, -1), (0, 1), (-1, 0), (1, 0))]
                near = [self.reads(_raw(y[0].value), ws.title, y[0].row) for y in near if y is not None and R._is_formula(_raw(y[0].value))]
                mine = [abs(v) for v in self._parallel(read[0], ws.title, c.row) if isinstance(v, (int, float))]
                if any(a and b for a, b, _ in near) or any(t and same(m, t) for t in typed for m in mine):
                    self._no_typed(c, "the figure of " + self.like)

    def _no_typed(self, cell, what: str) -> None:
        raise Refused(f"{cell.parent.title}!{cell.coordinate}{self._called(cell)} holds {what} as a typed number ({str(_raw(cell.value))[:60]}), so it would leave the new one out. "
                      f"Make it read the cells of {self.like} first")

    def _called(self, cell) -> str:
        t = self.label(cell)
        return f" ({t})" if t else ""

    def _parallel(self, node: Node, host: str, row: int) -> list:
        """What the named one shows where this term reads another one."""
        out = []
        for *_, (k, _), ref in self.scan(str(node), host, row):
            if k != "s" or not isinstance(ref, Ref):
                continue
            for p in self.places:
                l1, _, q, _ = p.ends(_box(ref))
                s = next((s for s in p.sibs if s <= l1 < s + p.sizes[s]), None)
                if p.ws.title.casefold() == ref.sheet.casefold() and s is not None:
                    out.append(self.lines[p.ws.title, p.axis].by.get(p.a + l1 - s, {}).get(q, (0, None))[1])
        return out

    # ---------------------------------------------------------------- names
    def renamed(self, text: str) -> str:
        """The label with the new one's name in it, in capitals where the old one's is."""
        def sub(m):
            t = m[0]
            return self.name.upper() if t.isupper() and not self.like.isupper() and t.casefold() == self.like.casefold() else self.name
        return self.rx.sub(sub, str(text))

    def _named_after(self, name: str) -> str:
        """The name for the new one's cell where the old one's is Segment_B_growth or growth_B; "" when it can't be told."""
        def slug(words, like):
            return "_".join(re.sub(r"\W+", "_", w) for w in words) if "_" in like else "".join(re.sub(r"\W+", "", w) for w in words)
        old, new = self.like.split(), self.name.split()
        rx = re.compile(r"(?<![^\W_])" + "[_.]?".join(re.escape(re.sub(r"\W+", "_", w)) for w in old) + r"(?![^\W_])", re.I)
        got = rx.sub(lambda m: slug(new, m[0] + ("_" if len(old) == 1 else "")), name)
        if got == name and len(old) == len(new) > 1:
            diff = [(a, b) for a, b in zip(old, new) if norm(a) != norm(b)]
            if len(diff) == 1:
                rx = re.compile(rf"(?<![^\W_]){re.escape(diff[0][0])}(?![^\W_])", re.I)
                got = rx.sub(lambda m: re.sub(r"\W+", "_", diff[0][1]), name) if len(rx.findall(name)) == 1 else name
        taken = {k for _, k in self.names}
        return got if got != name and got.casefold() not in taken and re.fullmatch(r"[^\W\d][\w.]*", got) and not re.fullmatch(r"[A-Za-z]{1,3}\d+|[RrCc]\d*", got) else ""

    # ---------------------------------------------------------------- a formula for the new one
    def onto(self, text: str, host: str, row: int = 0, home: Place | None = None, runs: bool = False) -> str:
        """The formula with every cell of the named one replaced by the new one's. home: the place of the cell it is written for."""
        out, at = [], 0
        for start, end, kind, (stands, p), v in self.scan(text, host, row):
            new = None
            if kind == "str":
                new = '"' + self.renamed(v[1:-1]).replace('"', '""').replace('""""', '""') + '"' if self.rx.search(v) else None
            elif kind == "ref" and stands in ("x", "xs") and runs and p is home and len(v.ends(home.axis)) == 2 and not v.ends(home.axis)[1][0]:
                new = v.copy()                                                       # =SUM(B$2:B4) goes on to its own line
                new.ends(home.axis)[-1][1] = home.new
                new = str(new)
            elif kind == "ref":
                new = self._ref_onto(v, stands, p)
            elif stands == "x":
                new = self.alias.get((host.casefold(), v.casefold())) or self.alias.get(("", v.casefold())) if kind == "ident" else self._table_onto(v, p)
            if new is not None:
                out += [text[at:start], new]
                at = end
        return "".join([*out, text[at:]])

    def _ref_onto(self, ref: Ref, stands: str, p):
        if stands == "x" and not isinstance(p, Place):
            return f"{_quoted(self.new_sheets[p].title)}!{str(ref)[len(ref.pre):]}" if ref.pre and self.new_sheets.get(p) is not None else None
        new = ref.copy()
        if stands == "x":
            for e in new.ends(p.axis):
                e[1] += p.new - p.a
            return str(new)
        return None

    def _goes_from(self, text: str, home: Place, last: int, before: int) -> str:
        """The last one's formula, one further: what it reads of itself becomes the new one's, and what it reads of the one before it becomes its own."""
        who, out, at = home.sibs.get(last, self.x), [], 0
        for start, end, kind, (stands, p), ref in self.scan(text, home.ws.title):
            if kind != "ref":
                continue
            new = ref.copy()
            if ref.sheet.casefold() == home.ws.title.casefold() and before <= home.ends(_box(ref))[0] < last:
                d = last - before
                p = home
            elif stands == "x" and who == self.x and isinstance(p, Place):
                d = p.new - p.a
            elif stands == "s" and p == {who}:
                q = next((q for q in self.places if q.ws.title.casefold() == ref.sheet.casefold() for s, t in q.sibs.items() if t == who and s <= q.ends(_box(ref))[0] < s + q.sizes[s]), None)
                if q is None:
                    continue
                d, p = q.new - next(s for s, t in q.sibs.items() if t == who), q
            else:
                continue
            for e in new.ends(p.axis):
                e[1] += d
            out += [text[at:start], str(new)]
            at = end
        return "".join([*out, text[at:]])

    def _table_onto(self, text: str, p) -> str | None:
        """Sales[Cake] as Sales[Pie]; None for [@Qty], which reads the row it stands in."""
        if not isinstance(p, Place) or p.axis != "col":
            if isinstance(p, Place) and not re.search(r"@|#This Row", text, re.I):
                return None
            return None
        return self.rx.sub(lambda _: R._spelled(self.name), text)

    # ---------------------------------------------------------------- the lines go in
    def put(self) -> None:
        groups: dict = {}
        for p in self.places:
            groups.setdefault((p.ws.title, p.axis, p.at), []).append(p)
        while groups:
            key = next(iter(groups))
            ps = groups.pop(key)
            at, n = ps[0].at, max(p.n for p in ps)
            ws, axis = ps[0].ws, ps[0].axis
            if not ps[0].free:
                _, said = R.shift(self.wb, ws, axis, at, n)
                self.told += [s for s in said if "heading over each" not in s]
                m = R.Map(axis, at, n)
                for q in self.places:
                    if q.ws is ws and not any(q is x for x in ps):
                        q.moved(m)
                for p in ps:
                    p.sibs, p.sizes = {m.one(k): v for k, v in p.sibs.items()}, {m.one(k): v for k, v in p.sizes.items()}
                self.names = _names(self.wb)
            for p in ps:
                self._grow(p)
                p.new = at + p.lead
                self._tables(p)
            self.names = _names(self.wb)
        for p in self.places:
            self._merge(p)
            self._look(p)
        for ws in list(self.new_sheets):
            self._new_sheet(ws)
        self._names_too()
        for p in self.places:
            self._write(p)
        for old, new in self.new_sheets.items():
            self._write_sheet(old, new)

    def _cut(self, ps: list, at: int) -> None:
        """A line that goes in passes through a table beside the place: said, since that has an empty line now."""
        p = ps[0]
        g = self.lines[p.ws.title, p.axis]
        inside = {q for x in ps for q in range(x.lo, x.hi + 1)}
        beside = [q for q in g.by.get(at - 1, {}) if q not in inside and q in g.by.get(at, {})]
        if beside:
            self.cuts.append((p, g.by[at][min(beside)][0]))

    def _end(self, p: Place) -> tuple[int, int]:
        """(first line of the last one before the new one, its last line that holds something)."""
        first = max(s for s in [*p.sibs, p.a] if s < p.at)
        size = p.size if first == p.a else p.sizes[first]
        k = first + size - 1
        while k > first and not any(p.lo <= q <= p.hi and getattr(p.ws._cells.get(p.key(k, q)), "value", None) not in (None, "") for q in range(p.lo, p.hi + 1)):
            k -= 1
        return first, k

    def _grow(self, p: Place) -> None:
        """Ranges that ended on the last one of the kind end on the new one: in formulas, names, charts, colour rules, drop-downs, filters and print areas."""
        first, end = self._end(p)
        title, wide = p.ws.title, p.hi - p.lo

        def ends(l1, l2, p1, p2) -> bool:
            if not p.tail or not end <= l2 < p.at or p2 < p.lo or p1 > p.hi:
                return False
            if l1 < first:
                return True
            return not p.sibs and p.size == 1 and l1 == l2 == p.a and p1 == p2 and wide > 0

        def fn(text, host, cell, sqref):
            if cell is not None and sqref is None and id(cell) in self.closed:
                return text

            def sub(m):
                if m.group("skip") or m.group("cols") or not (m.group("r2") or m.group("w1")) or not R._same(R._sheet_of(m) or host or "", title):
                    return m[0]
                ref = Ref(m, host or title)
                along = ref.ends(p.axis)
                if len(along) != 2 or not ends(*p.ends(_box(ref))):
                    return m[0]
                if cell is not None and host and R._same(host, title) and sqref is None and not along[1][0]:
                    line = cell.row if p.axis == "row" else cell.column
                    if line == along[1][1] and id(cell) in self.running:              # a running total stays one
                        return m[0]
                along[1][1] += p.n
                return str(ref)
            return R._REFS.sub(sub, text)
        R.each_formula(self.wb, fn)

        def longer(ref) -> str:
            out = []
            for piece in str(ref).replace("$", "").split():
                box = R._box(piece)
                box = box[1], box[0], box[3], box[2]
                l1, l2, p1, p2 = p.ends(box)
                new = None
                if p1 <= p.hi and p2 >= p.lo and l2 < p.at and l2 < R.LAST[p.axis] and l1 >= 1:
                    if p.tail and l1 < first and l2 >= end or p.at == p.b + 1 and l1 <= p.a and p.b >= l2 >= min(end, p.b) and (l1 < p.a or p.size > 1 or l1 == l2):
                        piece = _span(p, l1, l2 + p.n, p1, p2)
                    elif p.a <= l1 and l2 <= p.b:                                    # a part of its block: the same part of the new one
                        d = p.at + p.lead - p.a
                        new = _span(p, l1 + d, l2 + d, p1, p2)
                out += [piece] + ([new] if new else [])
            return " ".join(dict.fromkeys(out))
        ws = p.ws
        rules = []
        for cf in ws.conditional_formatting:
            for r in cf.rules:
                new = longer(cf.sqref)
                fixed = new != str(cf.sqref) and any(k == "x" and isinstance(ref, Ref) and ref.ends(p.axis) and ref.ends(p.axis)[0][0]
                                                     for f in r.formula or [] for *_, (k, _), ref in self.scan(str(f), ws.title))
                rules.append((str(cf.sqref) if fixed else new, r))
        if [a for a, _ in rules] != [str(cf.sqref) for cf in ws.conditional_formatting for _ in cf.rules]:
            R._set_colours(ws, rules)
        from openpyxl.worksheet.cell_range import MultiCellRange
        for dv in ws.data_validations.dataValidation:
            if longer(dv.sqref) != str(dv.sqref) and not any(id(ws._cells.get((m.min_row, m.min_col))) in self.common for m in dv.sqref.ranges):
                dv.sqref = MultiCellRange(longer(dv.sqref))
        if ws.auto_filter.ref and " " not in longer(ws.auto_filter.ref):
            ws.auto_filter.ref = longer(ws.auto_filter.ref)
        if ws.print_area:
            parts = [x.rpartition("!")[2] for x in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", str(ws.print_area))]
            new = [y for x in parts for y in [longer(x)] if " " not in y]
            if len(new) == len(parts) and new != [x.replace("$", "") for x in parts]:
                ws.print_area = new

    def _tables(self, p: Place) -> None:
        """An Excel table that ended on the last one has the new one in it, too."""
        from openpyxl.worksheet.table import TableColumn
        for tab in p.ws.tables.values():
            c0, r0, c1, r1 = R.range_boundaries(tab.ref)
            l1, l2, p1, p2 = p.ends((r0, c0, r1, c1))
            if not (l1 < p.at and p1 <= p.lane <= p2):
                continue
            if l2 == p.at - 1 and p.axis == "row" and not tab.totalsRowCount:
                R.set_table_rows(tab, r0, r1 + p.n)
            elif l2 == p.at - 1 and p.axis == "col":
                last = max((int(c.id) for c in tab.tableColumns), default=0)
                tab.ref = _span(p, l1, l2 + p.n, p1, p2)
                if tab.autoFilter is not None and tab.autoFilter.ref:
                    tab.autoFilter.ref = tab.ref
                for i in range(p.n):
                    tab.tableColumns.append(TableColumn(id=last + 1 + i, name=self.name if not i else f"{self.name} {i + 1}"))
            if p.axis == "col" and tab.headerRowCount != 0:
                for i in range(p.size):
                    head = p.get(p.a + i, r0)
                    if head is not None and isinstance(head.value, str):
                        tab.tableColumns[p.new + i - c0].name = self.renamed(head.value)

    def _merge(self, p: Place) -> None:
        d, out = p.new - p.a, []
        for m in list(p.ws.merged_cells.ranges):
            l1, l2, p1, p2 = p.ends((m.min_row, m.min_col, m.max_row, m.max_col))
            if p.a <= l1 and l2 <= p.b and p.lo <= p1 and p2 <= p.hi:
                out.append(_span(p, l1 + d, l2 + d, p1, p2))
            elif p.tail and l1 < p.a and l2 == p.new - p.lead - 1 and p1 <= p.hi and p2 >= p.lo:         # a title over all of them
                p.ws.merged_cells.ranges.remove(m)
                out.append(_span(p, l1, l2 + p.n, p1, p2))
        self.merge_later += [(p.ws, x) for x in out]

    def _look(self, p: Place) -> None:
        """Every new line looks like the one it is made from."""
        ws, d = p.ws, p.new - p.a
        for key, c in list(ws._cells.items()):
            line, pos = key if p.axis == "row" else key[::-1]
            if p.a <= line <= p.b and c.has_style and id(c) not in self.apart and (not p.free or p.lo <= pos <= p.hi):
                r, k = p.key(line + d, pos)
                R.copy_style(c, ws.cell(r, k))
        if p.axis == "row":
            for line in range(p.a, p.b + 1):
                if line in ws.row_dimensions and not p.free:
                    ws.row_dimensions[line + d].height, ws.row_dimensions[line + d].outlineLevel = ws.row_dimensions[line].height, ws.row_dimensions[line].outlineLevel
            return
        columns = R._columns(ws)
        put = [(k + d, k + d, R._column_like(ws, dim, k + d, k + d, hidden=False, collapsed=False)) for k in range(p.a, p.b + 1) for a, b, dim in columns if a <= k <= b]
        taken = {k for k, *_ in put}
        if not (p.free and any(a <= k <= b for k in taken for a, b, _ in columns)):
            R._set_columns(ws, [*[x for x in columns if not any(x[0] <= k <= x[1] for k in taken)], *put])

    def _names_too(self) -> None:
        """A name for the named one's cell: the new one's has one, too, where the way they are named shows which; else its formulas read the cell itself."""
        from openpyxl.workbook.defined_name import DefinedName
        for owner, scope in [(self.wb, ""), *((ws, ws.title.casefold()) for ws in self.wb.worksheets if ws not in self.new_sheets.values())]:
            for name, d in list(owner.defined_names.items()):
                text = str(d.attr_text or "")
                m = R._REFS.fullmatch(text)
                if m is None or m.group("skip") or name.startswith("_xlnm"):
                    continue
                ref = Ref(m, "")
                kind, p = self.stands(ref.sheet, _box(ref))
                if kind != "x":
                    continue
                to = self._ref_onto(ref, kind, p)
                new = self._named_after(name)
                if new and to:
                    owner.defined_names[new] = DefinedName(new, attr_text=to)
                    self.alias[scope, name.casefold()] = new
                    self.fresh_names.append(new)
                elif to:
                    self.alias[scope, name.casefold()] = to
        self.names = _names(self.wb)

    # ---------------------------------------------------------------- what is written
    def _write(self, p: Place) -> None:
        d = p.new - p.a
        for key, src in sorted(p.ws._cells.items()):
            line, pos = key if p.axis == "row" else key[::-1]
            if p.a <= line <= p.b and p.lo <= pos <= p.hi and id(src) in self.what:
                self._one(src, p.ws.cell(*p.key(line + d, pos)), p)

    def _one(self, src, dst, p) -> None:
        what, v = self.what[id(src)]
        self.new_cells[id(dst)] = src
        self.first[id(dst)] = dst
        host = src.parent.title
        if what == "formula":
            v = _raw(src.value)                                                      # as it reads now that lines went in
            at = (id(p), *((src.row - p.a, src.column) if p.axis == "row" else (src.column - p.a, src.row))) if isinstance(p, Place) else None
            if at in self.chain:
                cell, last, before = self.chain[at]
                text = self._goes_from(_raw(cell.value), p, last, before)
            else:
                text = self.onto(v, host, src.row, p if isinstance(p, Place) else None, id(src) in self.running)
            if isinstance(src.value, ArrayFormula):
                r1, c1, r2, c2 = (lambda b: (b[1], b[0], b[3], b[2]))(R._box(src.value.ref))
                dr, dc = dst.row - src.row, dst.column - src.column
                dst.value = ArrayFormula(f"{R.name_of('col', c1 + dc)}{r1 + dr}:{R.name_of('col', c2 + dc)}{r2 + dr}", text)
            else:
                dst.value = text
            self._own_number(src, dst, p, v)
        elif what == "empty":
            (self.words if isinstance(v, str) else self.empty).append(dst)
        else:
            dst.value = v
            if what == "copy" and not isinstance(v, str) and self.case:
                self.copied.append(dst)

    def _own_number(self, src, dst, p, text: str) -> None:
        """=C4*1.05 has a figure of the named one's own in it, when the others have another number there."""
        twin = self._twin_now(p, src)
        node = self.tree(text)
        if twin is None or node is None or not R._is_formula(twin):
            return
        def numbers(n):                                                              # noqa: E306
            return [str(x).strip() for x in _walk(n) if x.kind == "leaf" and x.name == "num"] if n is not None else []
        a, b = numbers(node), numbers(self.tree(twin))
        if len(a) == len(b) and a != b:
            self.typed_in.append(dst)

    def _twin_now(self, p, src):
        got = self._twin_was.get(id(src))
        return _raw(got.value) if got is not None else None

    # ---------------------------------------------------------------- a sheet of its own
    def _new_sheet(self, ws) -> None:
        title = self.rx.sub(lambda _: self.name, ws.title)
        if len(title) > 31 or re.search(r"[\[\]:*?/\\]", title) or title.strip("' ") != title:
            raise Refused(f"{self.like} has a sheet of its own, and {title[:40]!r} can't name a sheet: at most 31 characters, and none of [ ] : * ? / \\. Give the new one a shorter name")
        if title.casefold() in {s.casefold() for s in self.wb.sheetnames}:
            raise Refused(f"there is a sheet {title!r} already")
        ws_pivots = getattr(ws, "_pivots", None)
        if ws_pivots:
            raise Refused(f"{ws.title} has a pivot table on it, which can't be copied to a new sheet here. Copy the sheet in Excel first, then the rest can be done")
        new = self.wb.create_sheet(title, self.wb._sheets.index(ws) + 1)
        new._copied_from = ws.title
        self.new_sheets[ws] = new
        R.moves(self.wb).append(("sheet", new.title))
        ends = re.compile(r"(?P<a>'[^']*(?:''[^']*)*'|[^\W\d][\w.]*:[^\W\d][\w.]*)!")

        def through(text, *_):                                                       # SUM(North:South!B5) ends on the new sheet
            def sub(m):
                inner = m["a"][1:-1] if m["a"].startswith("'") else m["a"]
                a, _, z = inner.partition(":")
                if not z or not R._same(z.replace("''", "'"), ws.title):
                    return m[0]
                self.through = True
                both = f"{a}:{new.title}"
                return (both if re.fullmatch(r"[^\W\d][\w.]*:[^\W\d][\w.]*", both) else R.quoted(both.replace("''", "'"))) + "!"
            return ends.sub(sub, text)
        R.each_formula(self.wb, through)

    def _write_sheet(self, ws, new) -> None:
        from openpyxl.comments import Comment
        from openpyxl.worksheet.cell_range import MultiCellRange
        for key, c in sorted(ws._cells.items()):
            dst = new.cell(*key) if not isinstance(c, MergedCell) else None
            if dst is None:
                continue
            if c.has_style:
                R.copy_style(c, dst)
            if id(c) in self.what:
                self._one(c, dst, ws)
                if self.what[id(c)][0] in ("text", "formula") and c.comment is not None and self.case:
                    dst.comment = Comment(c.comment.text, c.comment.author)
        for r, dim in ws.row_dimensions.items():
            new.row_dimensions[r].height, new.row_dimensions[r].outlineLevel, new.row_dimensions[r].hidden = dim.height, dim.outlineLevel, dim.hidden
        R._set_columns(new, [(a, b, R._column_like(new, d, a, b)) for a, b, d in R._columns(ws)])
        for name in ("sheet_format", "sheet_properties", "page_margins", "page_setup", "print_options", "protection", "HeaderFooter", "views"):
            setattr(new, name, copy.deepcopy(getattr(ws, name)))
        for v in new.views.sheetView:
            v.tabSelected = False
        self.merge_later += [(new, m.coord) for m in ws.merged_cells.ranges]
        for cf in ws.conditional_formatting:
            for r in cf.rules:
                rule = copy.deepcopy(r)
                rule.formula = [self.onto(str(f), ws.title) for f in r.formula or []]
                new.conditional_formatting.add(str(cf.sqref), rule)
        for dv in ws.data_validations.dataValidation:
            made = copy.deepcopy(dv)
            made.sqref = MultiCellRange(str(dv.sqref))
            new.add_data_validation(made)
        if ws.auto_filter.ref:
            new.auto_filter = copy.deepcopy(ws.auto_filter)
        if ws.print_area:
            new.print_area = [x.rpartition("!")[2] for x in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", str(ws.print_area))]
        if ws.print_title_rows:
            new.print_title_rows = ws.print_title_rows
        if ws.print_title_cols:
            new.print_title_cols = ws.print_title_cols
        for tab in ws.tables.values():
            made, k = copy.deepcopy(tab), 2
            taken = {t.displayName.casefold() for w in self.wb.worksheets for t in w.tables.values()} | {x for _, x in self.names}
            while f"{tab.displayName}_{k}".casefold() in taken:
                k += 1
            made.displayName = made.name = f"{tab.displayName}_{k}"
            made.id = max([int(t.id) for w in self.wb.worksheets for t in w.tables.values()], default=0) + 1
            new.add_table(made)
            rx = re.compile(R._NAMED.format(re.escape(tab.displayName)), re.I)
            for c in new._cells.values():
                if R._is_formula(getattr(c, "value", None)):
                    c.value = rx.sub(lambda m: m[0].replace(m["t"], made.displayName, 1), c.value)      # noqa: B023 - used at once
        for ch in ws._charts:
            made = copy.deepcopy(ch)
            for part in list(getattr(made, "_charts", None) or [made]):
                for ref in R._chart_refs(part):
                    self._point(ref, self.onto(ref.f, ws.title))
            new.add_chart(made)
        if ws._images:
            self.told.append(f"the picture{'s' if len(ws._images) > 1 else ''} of {ws.title} {'were' if len(ws._images) > 1 else 'was'} not copied to {new.title}")

    @staticmethod
    def _point(ref, text: str) -> None:
        if ref.f != text:
            ref.f = text
            for k in ("numCache", "strCache", "multiLvlStrCache"):
                if getattr(ref, k, None) is not None:
                    setattr(ref, k, None)


def _span(p: Place, l1: int, l2: int, p1: int, p2: int) -> str:
    (r1, c1), (r2, c2) = p.key(l1, p1), p.key(l2, p2)
    a, z = f"{R.name_of('col', c1)}{r1}", f"{R.name_of('col', c2)}{r2}"
    return a if a == z else f"{a}:{z}"


# ------------------------------------------------------------------------------------------------ what reads it
class _Terms(_Put):
    """Every formula that reads the named one beside the others of its kind reads the new one, too."""

    def terms(self) -> None:
        self.read_by, self.against, self.kept, self.short, left = [], [], [], [], []
        for ws, c, text in list(self.formulas()):
            if id(c) in self.new_cells or ws in self.new_sheets or ws in self.new_sheets.values():
                continue
            if id(c) not in self.apart and any(p.ws is ws and p.a <= (c.row if p.axis == "row" else c.column) <= p.b and p.lo <= (c.column if p.axis == "row" else c.row) <= p.hi for p in self.places):
                continue
            x, s, xs = self.reads(text, ws.title, c.row)
            if not x and not xs and not self.rx.search(text):
                continue
            if id(c) in self.closed:
                self.kept.append(c)
                continue
            self.host, self.row, self.at_cell = ws.title, c.row, c
            node = self.tree(text)
            new = text
            if node is not None and (x or self.rx.search(text)):
                new = "=" + str(self._more(node))
            elif node is None and x:
                raise Refused(f"{ws.title}!{c.coordinate}{self._called(c)} reads {self.like} in a formula that can't be followed ({text[:60]}), so nothing was added")
            if new != text:
                if isinstance(c.value, ArrayFormula):
                    c.value.text = new
                else:
                    c.value = new
                self.read_by.append(c)
            elif xs:
                (self.short if self._stops_before(text, ws.title, c.row) else self.read_by).append(c)
            elif x and not self._new_line(ws, c) and not self._of_another(ws, c):
                if s:
                    self._same_sum(node)
                self._only_way(ws, c, text, s)
                (self.against if s or self._reads_more(ws, text, c.row) else left).append(c)
        self.alone = left

    def _stops_before(self, text: str, host: str, row: int) -> bool:
        """Its ranges hold some of the kind and end before the new one: =SUM(B2:B3) of a list that goes on to B5."""
        own = [ref for *_, (k, _), ref in self.scan(text, host, row) if k == "xs"]
        return bool(own) and all(isinstance(ref, Ref) and any(R._same(ref.sheet, p.ws.title) and p.ends(_box(ref))[1] < p.new for p in self.places) for ref in own)

    def _reads_more(self, ws, text: str, row: int) -> bool:
        """It sets the named one against other figures in a sum or a difference: Sales less Costs."""
        node = self.tree(text)
        return any(n.kind == "add" and len(t := [b for *_, b in _terms(n) if b.kind != "leaf" or b.name != "num"]) > 1 and any(self._is(b) == "x" and b.kind == "leaf" for b in t) for n in _walk(node)) if node is not None else False

    def _same_sum(self, node: Node | None) -> None:
        """It adds the named one and others up, and which cell of the new one belongs there can't be told: Refused."""
        for n in _walk(node) if node is not None else ():
            terms = _terms(n) if n.kind == "add" else [(1, "", k) for k in n.kids] if n.kind == "call" and n.name == "SUM" else []
            kinds = [(sign, self._is(b)) for sign, _, b in terms if b.kind == "leaf" and not self._rate(b)]
            if any((sign, "x") in kinds and (sign, "s") in kinds for sign in (1, -1)):
                self._cant(f"adds {self.like} and others up, and their lines are not called the same")

    def _only_way(self, ws, c, text: str, s) -> None:
        """A line that only the named one has (its cash sweep) is worked out and goes on into the model through one cell. Two of them can't both go through
        it, and in which order they come nobody said: Refused."""
        if s or not self.kin or self.rx.search(self.label(c)):
            return
        node = self.tree(text)
        if node is None or node.kids[0].kind not in ("leaf", "un"):
            return
        for *_, (k, p), ref in self.scan(text, ws.title, c.row):
            if k != "x" or not isinstance(p, Place) or not isinstance(ref, Ref) or not p.sibs or p.size == 1:
                continue
            l1, *_ = p.ends(_box(ref))
            own = self._line_name(p, l1, p.a)
            if isinstance(own, str) and not any(self._line_name(p, j, k0) == own for k0 in p.sibs for j in range(k0 + 1, k0 + p.sizes[k0])) and R._is_formula(_raw(getattr(p.ws._cells.get(_box(ref)[:2]), "value", None))):
                name = own.replace("\0", self.like)
                raise Refused(f"only {self.like} has a line {name!r}, and {ws.title}!{c.coordinate}{self._called(c)} reads that one alone, so the same line of {self.name} would lead nowhere. "
                              f"Name one without such a line in `like`, or add {self.name} by hand where both have a place")

    def _new_line(self, ws, c) -> bool:
        return any(p.ws is ws and p.new <= (c.row if p.axis == "row" else c.column) < p.new + p.size for p in self.places)

    def _of_another(self, ws, c) -> bool:
        """It stands in the lines of another one of the kind."""
        return any(p.ws is ws and s <= (c.row if p.axis == "row" else c.column) < s + p.sizes[s] for p in self.places for s in p.sibs)

    def _spots(self, node) -> list:
        """Where in its block, and at which position, each cell stands that a term reads."""
        out = []
        for *_, kind, (stands, p), v in self.scan(str(node), self.host, self.row):
            if stands not in ("x", "s"):
                continue
            if kind == "str":
                out.append("word")
                continue
            sheet, box = (v.sheet, _box(v)) if isinstance(v, Ref) else self.defined(v, self.host, self.row)
            if sheet.casefold() in self.sib_sheets or any(ws.title.casefold() == sheet.casefold() for ws in self.new_sheets):
                out.append(box)
                continue
            for q in self.places:
                l1, l2, p1, p2 = q.ends(box)
                s = next((s for s in [q.a, *q.sibs] if s <= l1 < s + (q.size if s == q.a else q.sizes[s])), None)
                if q.ws.title.casefold() == sheet.casefold() and s is not None:
                    out.append((id(q), self._line_name(q, l1, s), l2 - l1, p1, p2))
                    break
        return out

    def _line_name(self, p: Place, line: int, first: int):
        """What the line is called in its block, since the same line can stand further down in another one; its number where it has no name."""
        if line == first or p.size == 1:
            return line - first
        for q in range(p.lane, p.lane + 3):
            v = getattr(p.get(line, q), "value", None)
            if isinstance(v, str) and not v.startswith("="):
                return re.sub(rf"(?<!\w){re.escape(self.x if first == p.a else p.sibs[first])}(?!\w)", "\0", norm(v))
        return line - first

    def _level(self, a, b) -> bool:
        """Two terms read the same cells, each of its own item."""
        x, y = self._spots(a), self._spots(b)
        return bool(x) and bool(set(x) & set(y))

    def _is(self, node) -> str:
        """"x" when it reads the named one alone, "s" others alone, "xs" both, "" none."""
        x, s, xs = self.reads(node, self.host, self.row)
        return "xs" if xs or x and s else "x" if x else "s" if s else ""

    def _new(self, node) -> str:
        return self.onto(str(node), self.host, self.row).strip()

    def _more(self, node: Node, chain: tuple | None = None) -> Node:
        """The same tree with the new one in it. chain: the branches and conditions of the IF that this one is a branch of."""
        if node.kind == "leaf":
            return Node("leaf", [self._listed(str(node))], node.name) if node.name == "list" else node
        if node.kind == "call" and node.name == "IF" and len(node.kids) > 1:
            chain = chain or (_branches(node), _conditions(node))
            last = node.kids[2] if len(node.kids) > 2 else None
            parts = [self._more(p, chain if p is last else None) if isinstance(p, Node) else p for p in node.parts]
            return self._if(Node(node.kind, parts, node.name), *chain)
        if node.kind == "top" and node.kids[0].kind == "add":
            inner = node.kids[0]
            return Node("top", [self._sum(Node("add", [self._more(p) if isinstance(p, Node) else p for p in inner.parts], inner.name), True), *node.parts[1:]])
        parts = [self._more(p) if isinstance(p, Node) else p for p in node.parts]
        node = Node(node.kind, parts, node.name)
        if node.kind == "add" or node.kind == "top":
            inner = node.kids[0] if node.kind == "top" else node
            if node.kind == "top" and inner.kind in ("add", "leaf", "call"):
                return node
            return Node("top", [self._sum(inner), *node.parts[1:]]) if node.kind == "top" else self._sum(node)
        if node.kind == "call":
            return self._call(node)
        return node

    def _sum(self, node: Node, alone: bool = False) -> Node:
        """=B4+B9 gets +B14. alone: the sum is the whole formula."""
        terms = _terms(node)
        kinds = [self._is(b) for _, _, b in terms]
        parts = list(node.parts) if node.kind == "add" else [node]
        put = []
        for i, ((sign, _, body), kind) in enumerate(zip(terms, kinds)):
            if kind != "x" or len(terms) < 2:
                continue
            beside = [j for j, (s, _, b) in enumerate(terms) if kinds[j] == "s" and s == sign and self._level(body, b)]
            if beside and self._rate(body) and any(not k and str(b).strip() != "1" for k, (*_, b) in zip(kinds, terms)):
                continue                                                             # a discount rate: the risk-free rate, the country risk and beta times the premium
            if not beside and (any(j != i and k == "x" and s == sign and any(kinds[m] == "s" and terms[m][0] == s and self._level(b, terms[m][2]) for m in range(len(terms)))
                                   for j, (k, (s, _, b)) in enumerate(zip(kinds, terms)))):
                beside = []                                                          # what it alone has, beside what they all have: the whole of it goes along
            elif not beside and (self.kin or not self._items(body, terms, alone)):
                continue
            put.append((max([i, *beside]) if self.last else i, sign, body, [f for j in beside for f in _flags(body, terms[j][2])], [terms[j][2] for j in beside]))
        gap = " " if any(isinstance(p, str) and p != p.strip() for p in parts) else ""
        for i, sign, body, flags, others in reversed(put):
            says = {id(k): self._key(k, sw, [k, *(x for o in others for x, w in _flags(o, body) if str(w).strip() == str(sw).strip())]) for k, sw in flags}
            parts[2 * i + 1:2 * i + 1] = [f"{gap}{'-' if sign < 0 else '+'}{gap}", Node("leaf", [self._new(_with(body, says))], "new")]
            self._weighed(body, says)
        return Node("add", parts, "2") if put else node

    def _items(self, body: Node, terms: list, alone: bool) -> bool:
        """With no other of its kind there: it is one of several amounts that a total adds up. 1 + its growth is none, nor is a rate that others are added to."""
        if not alone or any(b.kind != "leaf" or b.name == "num" for *_, b in terms):
            return False
        return not self._rate(body)

    def _rate(self, body: Node) -> bool:
        """One cell of the named one's own that holds a rate, or no number."""
        if body.kind != "leaf":
            return False
        for *_, (k, _), ref in self.scan(str(body), self.host, self.row):
            cell = None
            if k == "x" and isinstance(ref, Ref):
                home = next((w for w in self.wb.worksheets if w.title.casefold() == ref.sheet.casefold()), None)
                cell = home._cells.get(_box(ref)[:2]) if home is not None else None
            v = self.before.get(id(cell), _raw(getattr(cell, "value", None)))
            if v is None:
                continue                                                             # its figure is still to come
            if not isinstance(v, (int, float)) or abs(v) < 1 and v or "%" in str(cell.number_format):
                return True
        return False

    def _still_shared(self) -> dict:
        """{formula: the cell of the divisor, or None when it is typed in the formula} where a total the new one is part of is divided by as many as there were."""
        out, n = {}, len(self.kin) + 1
        sums = {(c.parent.title.casefold(), c.row, c.column) for c in self.read_by}
        for ws, c, text in self.formulas() if n > 1 and sums else ():
            if "/" not in text:
                continue
            node = self.tree(text)
            for m in _walk(node) if node is not None else ():
                if m.kind != "op" or m.name != "3":
                    continue
                for a, op, b in zip(m.parts[::2], m.parts[1::2], m.parts[2::2]):
                    at = self._one_cell(a, ws.title)
                    mine = [k for *_, (k, _), _ in self.scan(str(a), ws.title, c.row)] if at is None and id(c) in {id(x) for x in self.read_by} else []
                    whole = at in sums or "xs" in mine or len(mine) == n + 1                      # a range over them, or =(B2+B3+B4)
                    if op.strip() != "/" or not whole:
                        continue
                    if b.name == "num":
                        if (at is not None or "xs" not in mine) and float(str(b)) == n:             # with a range in it, `xl_shares` says so
                            out[c] = None
                    elif (to := self._one_cell(b, ws.title)) is not None:
                        home = next((w for w in self.wb.worksheets if w.title.casefold() == to[0]), None)
                        cell = home._cells.get(to[1:]) if home is not None else None
                        v = getattr(cell, "value", None)
                        if isinstance(v, (int, float)) and not isinstance(v, bool) and v == n and not self._ours(cell):
                            out[c] = cell
        return out

    def _one_cell(self, node, host: str):
        """(sheet, row, column) when the operand is one cell."""
        m = R._REFS.fullmatch(str(node).strip().strip("()"))
        if m is None or m.group("skip") or not m.group("r1"):
            return None
        ref = Ref(m, host)
        box = _box(ref)
        return (ref.sheet.casefold(), *box[:2]) if box[:2] == box[2:] else None

    def limits(self) -> None:
        """=IF(AND(B1>=1,B1<=3),"OK","Bad case") takes the number of the new one, too. A check that lists the numbers in another way is named."""
        self.checks: list = []
        for ws, c, text in list(self.formulas()) if self.numbers else ():
            if self._ours(c):
                continue
            tree_ = self.tree(text)
            if tree_ is None:
                continue
            new, old = "=" + str(self._limit(tree_, ws.title)), "=" + str(tree_)
            if new != old and not isinstance(c.value, ArrayFormula):
                c.value = new
                self.checks.append((c, True))
            elif id(c) not in {id(x) for x in self.read_by} and not any(k in ("x", "s", "xs") for *_, (k, _), _ in self.scan(text, ws.title, c.row)):
                at = {self.numbers[k] for n in _walk(tree_) for k in [self._one_cell(n, ws.title) if n.kind == "leaf" else None] if k in self.numbers}
                said = {int(float(x)) for n in _walk(tree_) if n.kind == "leaf" and n.name in ("num", "list") for x in re.findall(r"(?<![\w.])\d+(?![\w.])", str(n))}
                capped = any(n.name in ("MIN", "MEDIAN") for n in _calls(tree_))
                if any(n - 1 in said and n not in said and (n - 2 in said or capped) for n in at):
                    self.checks.append((c, False))

    def _limit(self, node: Node, host: str) -> Node:
        if node.kind == "op" and node.name == "0" and len(node.kids) == 2:
            a, b = node.kids
            sign = str(node.parts[1]).strip()
            for i, (sw, num) in enumerate(((a, b), (b, a))):
                n = self.numbers.get(self._one_cell(sw, host) or "")
                if n and num.kind == "leaf" and num.name == "num":
                    sign_ = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}.get(sign, sign) if i else sign
                    if (sign_, float(str(num))) in (("<=", n - 1), (">", n - 1), ("<", n), (">=", n)):
                        k = Node("leaf", [re.sub(r"\d[\d.]*", lambda m: str(int(float(m[0])) + 1), str(num), count=1)], "num")
                        return Node(node.kind, [k, node.parts[1], b] if i else [a, node.parts[1], k], node.name)
        return Node(node.kind, [self._limit(p, host) if isinstance(p, Node) else p for p in node.parts], node.name) if node.kids else node

    def _weighed(self, body: Node, says=()) -> None:
        """B3*1.1 beside B2*1.05: the number is the named one's own, and the new term has it, too."""
        got = [str(n).strip() for n in _walk(body) if n.kind == "leaf" and n.name == "num" and id(n) not in says and float(str(n)) not in (0, 1, 12, 100, 1000, 1e6)]
        if got:
            self.told.append(f"{self.at_cell.parent.title}!{self.at_cell.coordinate}{self._called(self.at_cell)} has the typed number {got[0]} for {self.like}, and now for {self.name}, too: change it if it differs")

    def _listed(self, text: str) -> str:
        """{"Base","High"} gets "Low"."""
        items = re.findall(r'"(?:[^"]|"")*"', text)
        names = [norm(t[1:-1]) for t in items]
        if self.x not in names or len(items) < 2 or not any(n in self.kin for n in names):
            return text
        i = max(k for k, n in enumerate(names) if n == self.x or n in self.kin) if self.last else names.index(self.x)
        if self.last and i != len(items) - 1:
            self._cant("has the names in an order that the new one can't join")
        at = [m.end() for m in re.finditer(r'"(?:[^"]|"")*"', text)][i]
        sep = ";" if ";" in text else ","
        return f'{text[:at]}{sep}"{self.name}"{text[at:]}'

    def _cant(self, why: str):
        c = self.at_cell
        raise Refused(f"{c.parent.title}!{c.coordinate}{self._called(c)} {why} ({str(_raw(c.value))[:80]}), so {self.name} can't be added there. Change that formula first")

    def _args(self, node: Node, at: int, new: list) -> Node:
        """The call with more arguments after the argument at."""
        k = [i for i, p in enumerate(node.parts) if isinstance(p, Node)][at]
        gap = " " if any(isinstance(p, str) and p.startswith(",") and p != "," for p in node.parts) or any(str(a).startswith(" ") for a in node.kids[1:]) else ""
        return Node(node.kind, [*node.parts[:k + 1], *(p for t in new for p in ("," + gap, Node("leaf", [t], "new"))), *node.parts[k + 1:]], node.name)

    def _call(self, node: Node) -> Node:
        kids, kinds = node.kids, [self._is(k) for k in node.kids]
        name = node.name
        if name in SUMS:
            if name == "NPV" and kinds[:1]:
                kinds[0] = ""
            for i in reversed([i for i, k in enumerate(kinds) if k == "x"]):
                beside = [j for j, k in enumerate(kinds) if k == "s" and self._level(kids[i], kids[j])]
                if beside or not self.kin and len(kids) > 1 and name == "SUM" and self._items(kids[i], [(1, "", k) for k in kids], True):
                    self._weighed(kids[i])
                    node = self._args(node, max([i, *beside]) if self.last else i, [self._new(kids[i])])
            return node
        if name == "CHOOSE" and "x" in kinds[1:]:
            i = kinds.index("x", 1)
            if not any(k == "s" for k in kinds[1:]):
                return node
            if max(j for j, k in enumerate(kinds) if j and k in ("x", "s")) != len(kids) - 1:
                self._cant("has something else behind the ones to choose from")
            self._number(kids[0], len(kids))
            return self._args(node, len(kids) - 1, [self._new(kids[i])])
        if name == "SWITCH" and "x" in kinds[2:]:
            pairs = [(j, j + 1) for j in range(1, len(kids) - 1, 2)]
            hit = next(((a, b) for a, b in pairs if kinds[b] == "x"), None)
            beside = [(a, b) for a, b in pairs if kinds[b] == "s"]
            if hit is None and beside and len(kids) % 2 == 0:                        # the named one is what comes else
                a, b = beside[-1]
                return self._args(node, b, [self._key(kids[a], kids[0], [kids[a] for a, _ in pairs]), self._new(kids[-1])])
            if hit is None or not beside and kinds[-1] != "s":
                return node
            return self._args(node, max(b for _, b in [hit, *beside]), [self._key(kids[hit[0]], kids[0], [kids[a] for a, _ in pairs]), self._new(kids[hit[1]])])
        if name == "IFS" and "x" in kinds[1::2] and "s" in kinds[1::2]:
            b = 2 * kinds[1::2].index("x") + 1
            conds = kids[::2]
            last = max(2 * j + 1 for j, k in enumerate(kinds[1::2]) if k in ("x", "s"))
            return self._args(node, last, [self._cond(kids[b - 1], conds), self._new(kids[b])])
        return node

    def _if(self, node: Node, branches: list, conds: list) -> Node:
        """IF(case="High",D3,C3) gets a branch for the new one. A branch further in was seen to already."""
        whole, kids = [self._is(b) for b in branches], node.kids
        if "x" not in whole or not any(k == "s" for k in whole):
            return node
        kinds = [self._is(k) for k in kids]
        if kinds[1] == "x":                                                          # IF(case="High",D3,...)
            new = self._cond(kids[0], conds)
            rest = str(kids[2]) if len(kids) > 2 else ""
            text = f"IF({new},{self._new(kids[1])}{',' + rest if len(kids) > 2 else ''})"
            if len(kids) > 2:
                k = [j for j, p in enumerate(node.parts) if isinstance(p, Node)][2]
                return Node(node.kind, [*node.parts[:k], Node("leaf", [text], "new"), *node.parts[k + 1:]], node.name)
            return self._args(node, 1, [text])
        if len(kids) > 2 and kinds[2] == "x" and kids[2].name not in ("IF", "new"):               # it is what comes else
            text = f"IF({self._cond(kids[0], conds)},{self._new(kids[2])},{kids[2]})"
            k = [j for j, p in enumerate(node.parts) if isinstance(p, Node)][2]
            return Node(node.kind, [*node.parts[:k], Node("leaf", [text], "new"), *node.parts[k + 1:]], node.name)
        return node

    def _cond(self, cond: Node, conds: list) -> str:
        """case="High" as case="Low"."""
        def sides(c):
            return (str(c.kids[0]).strip(), str(c.kids[1]).strip()) if c.kind == "op" and c.name == "0" and len(c.kids) == 2 and str(c.parts[1]).strip() == "=" else None
        if sides(cond) is None:
            self._cant("picks the case by something else than a name or a number")
        for i in (1, 0):
            key, sw = cond.kids[i], cond.kids[1 - i]
            if key.kind == "leaf" and (key.name in ("str", "num") or self._is(key) in ("x", "s")) and self._is(sw) == "":
                all_keys = [c.kids[i] for c in conds if sides(c) is not None and sides(c)[1 - i] == str(sw).strip()]
                new = self._key(key, sw, all_keys)
                return f"{sw}{cond.parts[1]}{new}" if i else f"{new}{cond.parts[1]}{sw}"
        self._cant("picks the case by something else than a name or a number")

    def _key(self, key: Node, switch: Node, keys: list) -> str:
        """What the switch says for the new one, where it says `key` for the named one or another one."""
        text = str(key).strip()
        if key.name == "num":
            said = [float(str(k)) for k in keys if k.name == "num"]
            n = int(max(*said, len(self.kin) + (0 not in said))) + 1                 # 1 and 2 are taken, whether the formula says both or not
            self._number(switch, n)
            return str(n)
        if key.name == "str":
            if norm(text[1:-1]) == self.x or norm(text[1:-1]) in self.kin:
                return '"' + self.name.replace('"', '""') + '"'
            self._cant("picks the case by a name that is not its label")
        got = self.scan(text, self.host, self.row)
        if got and isinstance(got[0][4], Ref):
            ref = got[0][4].copy()
            for p in self.places:
                l1, *_ = p.ends(_box(ref))
                if p.ws.title.casefold() == ref.sheet.casefold() and (l1 in p.sibs or l1 == p.a):
                    for e in ref.ends(p.axis):
                        e[1] += p.new - l1
                    return str(ref)
        self._cant("picks the case by a cell that has no place for the new one")

    def _number(self, switch: Node, n: int) -> None:
        """A switch that is a number gets one more: its drop-down offers it."""
        for at, was in self._cells_of(switch):
            self.numbers[at] = max(n, self.numbers.get(at, 0), was)

    def _cells_of(self, switch: Node) -> list:
        m = R._REFS.fullmatch(str(switch).strip())
        got = None
        if m is not None and not m.group("skip"):
            ref = Ref(m, self.host)
            got = ref.sheet, _box(ref)
        elif switch.kind == "leaf" and switch.name == "ident":
            got = self.defined(str(switch).strip(), self.host)
        return [((got[0].casefold(), *got[1][:2]), 0)] if got is not None and got[1][:2] == got[1][2:] else []

    # ---------------------------------------------------------------- drop-downs and charts
    def lists(self) -> None:
        for ws, _c, text in list(self.formulas()):                                   # INDEX(C3:E3,$B$1): the switch counts the columns
            node = self.tree(text)
            for call in _calls(node):
                if call.name in ("INDEX", "OFFSET"):
                    self.host, self.row = ws.title, 0
                    for *_, (k, p), ref in self.scan(str(call.kids[0]), ws.title):
                        if k == "xs" and isinstance(ref, Ref) and p.sibs:
                            l1, l2, *_ = p.ends(_box(ref))
                            for kid in call.kids[1:]:
                                if kid.kind == "leaf" and self._switch_now(kid, ws.title):
                                    self._number(kid, l2 - l1 + 1)
        for switch, self.host, p, first, less in self.stepped:
            self._number(switch, len(self.kin) + 2 if less is None else p.new - first + less)
        self.limits()
        self.offered: list = []
        for ws in self.wb.worksheets:
            for dv in ws.data_validations.dataValidation:
                at = [(ws.title.casefold(), r, c) for m in dv.sqref.ranges for r in range(m.min_row, min(m.max_row, m.min_row + 50) + 1) for c in range(m.min_col, min(m.max_col, m.min_col + 20) + 1)]
                n = max((self.numbers.get(k, 0) for k in at), default=0)
                f = str(dv.formula1 or "")
                if dv.type == "list" and f.startswith('"') and f.endswith('"'):
                    items = [x.strip() for x in f[1:-1].split(",")]
                    names = [norm(x) for x in items]
                    if self.x in names and norm(self.name) not in names:
                        i = max(k for k, x in enumerate(names) if x == self.x or x in self.kin) if self.last else names.index(self.x)
                        items.insert(i + 1, self.name)
                    elif n and items == [str(k) for k in range(n - len(items), n)]:
                        items.append(str(n))
                    elif not n or str(n) in items:
                        continue
                    else:
                        raise Refused(f"the drop-down of {ws.title}!{dv.sqref} offers {f[1:-1][:60]}, and the new one would be number {n} there. Change that list first")
                    if "," in self.name and self.name in items:
                        raise Refused(f"the drop-down of {ws.title}!{dv.sqref} has its options typed with commas between them, so {self.name!r} can't be one of them. Give it a name without a comma")
                    new = '"' + ",".join(items) + '"'
                    if len(new) > 257:
                        raise Refused(f"the typed list of the drop-down of {ws.title}!{dv.sqref} would be longer than the 255 characters Excel allows. Put the options in cells first")
                    dv.formula1 = new
                    self.offered.append(f"{ws.title}!{dv.sqref}")
                elif dv.type in ("whole", "decimal") and n and dv.operator in (None, "between") and re.fullmatch(r"\d+", str(dv.formula2 or "")) and int(dv.formula2) == n - 1:
                    dv.formula2 = str(n)
                    self.offered.append(f"{ws.title}!{dv.sqref}")
                elif dv.type in ("whole", "decimal") and n and dv.operator in ("lessThanOrEqual",) and f == str(n - 1):
                    dv.formula1 = str(n)
                    self.offered.append(f"{ws.title}!{dv.sqref}")
                elif dv.type == "list":
                    m = R._REFS.fullmatch(f.removeprefix("="))
                    got = (Ref(m, ws.title).sheet, _box(Ref(m, ws.title))) if m is not None and not m.group("skip") else self.defined(f.removeprefix("="), ws.title)
                    if got is None:
                        continue
                    home = next((w for w in self.wb.worksheets if w.title.casefold() == got[0].casefold()), None)
                    r1, c1, r2, c2 = got[1]
                    held = [_raw(home._cells[k].value) for k in sorted(home._cells) if r1 <= k[0] <= r2 and c1 <= k[1] <= c2] if home is not None and r2 - r1 < 500 else []
                    if any(isinstance(v, str) and norm(v) == norm(self.name) for v in held):
                        self.offered.append(f"{ws.title}!{dv.sqref}")
                    elif any(isinstance(v, str) and norm(v) == self.x for v in held) or n and n not in held:
                        raise Refused(f"the drop-down of {ws.title}!{dv.sqref} takes its options from {f.removeprefix('=')}, and there is no place for {self.name if not n else n} there. "
                                      "Make that list longer first")

    def _switch_now(self, node: Node, host: str) -> bool:
        got = self._cells_of(node)
        if not got:
            return False
        (t, r, c), _ = got[0]
        home = next((w for w in self.wb.worksheets if w.title.casefold() == t), None)
        cell = home._cells.get((r, c)) if home is not None else None
        return cell is not None and isinstance(cell.value, (int, float)) and id(cell) not in self.new_cells and self.stands(home.title, (r, c, r, c))[0] == "o"

    def charts(self) -> None:
        self.drawn, only = [], []
        for ws, ch, part in list(R._all_charts(self.wb)):
            if ws in self.new_sheets or ws in self.new_sheets.values():
                continue
            def of(s):                                                               # noqa: E306
                k = [self._is_chart(r) for r in _values_of(s)]
                return "xs" if "xs" in k or "x" in k and "s" in k else "x" if "x" in k else "s" if "s" in k else ""
            kinds = [of(s) for s in part.series]
            if "xs" in kinds:
                self.drawn.append(ws.title)
            if "x" not in kinds:
                continue
            if "s" not in kinds:
                only.append(ws.title)
                continue
            every = [s for c in (getattr(ch, "_charts", None) or [ch]) for s in c.series]
            for s in [s for s, k in zip(list(part.series), kinds) if k == "x"]:
                made = copy.deepcopy(s)
                if getattr(made, "dLbls", None) is not None and "CELLRANGE" in str(_texts_of(made.dLbls)):       # labels typed in cells beside the one it is like
                    made.dLbls = None
                made.idx, made.order = max(x.idx for x in every) + 1, max(x.order if x.order is not None else x.idx for x in every) + 1
                for ref in R._chart_refs(_One(made)):
                    self._point(ref, self.onto(ref.f, ""))
                if made.tx is not None and isinstance(getattr(made.tx, "v", None), str):
                    made.tx.v = self.renamed(made.tx.v)
                _other_colour(made, every)
                i = max(j for j, x in enumerate(part.series) if of(x) in ("x", "s")) if self.last else next(j for j, x in enumerate(part.series) if x is s)
                part.series.insert(i + 1, made)
                every.append(made)
                self.drawn.append(ws.title)
        for t in dict.fromkeys(only):
            self.told.append(f"a chart on {t} shows {self.like} alone, and none was drawn for {self.name}")

    def _is_chart(self, ref) -> str:
        x, s, xs = self.reads("=" + ref.f, "")
        return "xs" if xs or x and s else "x" if x else "s" if s else ""


@dataclass
class _One:
    """One series, in the shape `_chart_refs` reads a chart in."""
    s: object

    @property
    def series(self) -> list:
        return [self.s]


def _with(node: Node, says: dict) -> Node:
    """The same tree with other texts for some of its leaves."""
    if id(node) in says:
        return Node("leaf", [says[id(node)]], "new")
    return Node(node.kind, [_with(p, says) if isinstance(p, Node) else p for p in node.parts], node.name)


def _texts_of(x) -> str:
    from openpyxl.xml.functions import tostring
    return tostring(x.to_tree("x"))


def _values_of(s) -> list:
    return [r for k in ("val", "yVal") for r in [getattr(getattr(s, k, None), "numRef", None)] if r is not None and r.f]


def _other_colour(s, every: list) -> None:
    """A series of its own colour, where the others have one each: the next of the workbook's theme that none of them has."""
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.colors import ColorChoice, SchemeColor
    sp = getattr(s, "spPr", None) or getattr(s, "graphicalProperties", None)
    if not isinstance(sp, GraphicalProperties):
        return
    def of(x):                                                                       # noqa: E306
        p = getattr(x, "spPr", None) or getattr(x, "graphicalProperties", None)
        return {c.schemeClr.val for f in (getattr(p, "solidFill", None), getattr(getattr(p, "ln", None), "solidFill", None)) if f is not None for c in [f] if getattr(c, "schemeClr", None) is not None}
    used = set().union(*(of(x) for x in every))
    free = next((a for a in ("accent3", "accent4", "accent5", "accent6", "accent1", "accent2") if a not in used), "tx2")
    if sp.solidFill is not None:
        sp.solidFill = ColorChoice(schemeClr=SchemeColor(val=free))
    if sp.ln is not None and sp.ln.solidFill is not None:
        sp.ln.solidFill = ColorChoice(schemeClr=SchemeColor(val=free))
    mark = getattr(getattr(s, "marker", None), "spPr", None)
    if mark is not None and mark.solidFill is not None:
        mark.solidFill = ColorChoice(schemeClr=SchemeColor(val=free))


# ------------------------------------------------------------------------------------------------ the whole step
class _Like(_Terms):
    def figures(self, given) -> list:
        """[(the named one's cell, value, source)] of `inputs`, told by the cells as they stand before the step."""
        out, seen = [], set()
        for i in given or []:
            if not isinstance(i, dict) or not str(i.get("cell") or "").strip() or i.get("value") in (None, ""):
                raise Refused("each of `inputs` needs a cell of the one named in `like` and a value")
            if isinstance(i["value"], (list, dict)):
                raise Refused(f"{i['cell']} in `inputs` needs one value, and it has a list. Give each cell a line of its own")
            at = str(i["cell"]).replace("$", "")
            title, _, at = at.rpartition("!")
            title = str(i.get("sheet") or title.strip("'"))
            if not re.fullmatch(r"[A-Za-z]{1,3}[1-9]\d{0,6}", at):
                raise Refused(f"{i['cell']!r} in `inputs` is no cell")
            c0, r0, *_ = R._box(at)
            homes = [ws for ws in self.wb.worksheets if (not title or R._same(ws.title, title)) and (r0, c0) in ws._cells and id(ws._cells[r0, c0]) in self.what]
            if title and not any(R._same(ws.title, title) for ws in self.wb.worksheets):
                raise Refused(f"there is no sheet {title!r}, which `inputs` names")
            if not homes:
                raise Refused(f"{title + '!' if title else ''}{at} in `inputs` is no filled cell of {self.like}. Name the cell where {self.like} has that figure: the new one gets it in the same place")
            if len(homes) > 1:
                raise Refused(f"{at} in `inputs` can be a cell of {homes[0].title} or of {homes[1].title}: name the sheet, too")
            cell = homes[0]._cells[r0, c0]
            if self.what[id(cell)][0] == "formula":
                raise Refused(f"{homes[0].title}!{at}{self._called(cell)} is worked out by a formula, so the new one's is, too, and takes no typed figure. Give the inputs it is worked out from")
            if self.what[id(cell)][0] == "text" or id(cell) in seen:
                raise Refused(f"{homes[0].title}!{at} in `inputs` is {'given twice' if id(cell) in seen else 'the name itself, and that is what `name` is for'}")
            seen.add(id(cell))
            out.append((cell, i["value"], str(i.get("source") or "").strip()))
        return out

    def fill(self, figures: list) -> None:
        from openpyxl.comments import Comment

        from meshpool_harness import xl_edit as XE
        from meshpool_harness import xl_habits as XH
        to = {id(src): dst for p in [0] for i, src in self.new_cells.items() for dst in [self.first[i]]}
        self.given = []
        for src, v, source in figures:
            dst = to[id(src)]
            self.told += XH.sentences(XE.put(dst.parent, dst, v))
            if source:
                dst.comment = Comment(f"Source: {source}", "meshpool")
            self.given.append(dst)
            for got in (self.empty, self.words, self.copied):
                got[:] = [c for c in got if c is not dst]

    def names_of(self, cells: list) -> str:
        """The new one's cells with the name of the line each stands in."""
        def called(c, over: bool):
            src = self.new_cells.get(id(c))
            t = self.over(src or c) if over else self.label(src or c)
            return self.renamed(t) if src is not None else t
        at = {(c.parent.title, c.row, c.column): c for c in cells}
        def tall(c):                                                                 # noqa: E306 - one under the other, each on a line of its own name: the column's name says it
            near = [at.get((c.parent.title, c.row + d, c.column)) for d in (-1, 1)]
            return any(x is not None and called(x, False) != called(c, False) for x in near) and bool(self.over(self.new_cells.get(id(c)) or c)) and not self._single(self.new_cells.get(id(c)) or c)
        ps = _spans([(c, called(c, tall(c))) for c in cells])
        return ", ".join(ps[:14]) + (f" and {len(ps) - 14} more" if len(ps) > 14 else "")

    def over(self, cell) -> str:
        """The heading over a cell, as it stood before the step."""
        t, r, c = self.was.get(id(cell), ("", 0, 0))
        g = self.lines.get((t, "col"))
        return next((g.text(c, k).strip()[:60] for k in range(r - 1, 0, -1) if g.text(c, k)), "") if g is not None else ""

    def results(self) -> list:
        """The cells a reader opens the workbook for, as they stand before the step."""
        from engines.sheets.effect import outputs
        return [c for x in outputs(self.b)[:40] for c in [self.wb[x.sheet]._cells.get((x.r, x.c))] if c is not None]

    def same(self, a, b) -> bool:
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(a - b) <= 1e-7 * max(1, abs(a), abs(b))
        return a == b or a in (None, "") and b in (None, "")

    def check(self, main: list, held: dict, filled: bool) -> None:
        """Works the workbook out again. Nothing that was there may turn into an error, no check may fail, and before figures come no main result may move."""
        values, unknown = worked_out(self.wb)
        now = {id(ws._cells[k[1:]]): v for ws in self.wb.worksheets for k, v in values.items() if k[0] == ws.title and k[1:] in ws._cells}
        self.now, self.off = now, []
        blind = {k for k in unknown} if not isinstance(unknown, dict) else set(unknown)
        for i, was in self.before.items():
            cell = self.first.get(i)
            if cell is None or i not in now:
                continue
            v = now[i]
            if is_error(v) and not is_error(was):
                raise Refused(f"{cell.parent.title}!{cell.coordinate}{self._called(cell)} would show {v}{self._for_want_of(cell)}" + ("" if filled else f" until the figures of {self.name} are there. Give them in `inputs`, "
                              f"each with the cell where {self.like} has that figure"))
            if not filled and not self.same(was, v) and not self._ours(cell):
                self.off.append((cell, was, v))
        if not filled:
            for cell, was, v in self.off:
                if any(cell is m for m in main):
                    full = next((c for c in self.new_lines() if isinstance(now.get(id(c)), (int, float)) and now[id(c)]), None)
                    raise Refused(f"{cell.parent.title}!{cell.coordinate}{self._called(cell)} would go from {_plainly(was)} to {_plainly(v)} before {self.name} has a figure, " + (
                        f"since {self.like} is worked out from figures that are not its own, and a copy of it would count them twice. Give {self.name} a line with a formula of its own" if full is not None else
                        f"since something counts or averages the lines. Give the figures in `inputs`, each with the cell where {self.like} has that figure, or change that formula first"))
        b = Book(self.wb, Results(values, self.wb))
        for i, ok in _verdicts(b, values).items():
            if held.get(i) and not ok:
                cell = self.first[i]
                raise Refused(f"the check {cell.parent.title}!{cell.coordinate}{self._called(cell)} would fail" + (" with the figures given" if filled else ""))
        self.blind = blind

    def _for_want_of(self, cell, deep: int = 0) -> str:
        """The empty cells a formula reads, itself or through the new one's, which is why it can't be worked out."""
        text, out = _raw(cell.value), []
        for *_, ref in self.scan(text, cell.parent.title, cell.row) if R._is_formula(text) else ():
            home = next((w for w in self.wb.worksheets if isinstance(ref, Ref) and w.title.casefold() == ref.sheet.casefold()), None)
            at = _box(ref) if home is not None else (0, 0, 1, 1)
            if at[:2] == at[2:] and getattr(home._cells.get(at[:2]), "value", None) in (None, ""):
                out.append(f"{home.title}!{R.name_of('col', at[1])}{at[0]}")
            elif deep < 4:
                for c in [self.first[i] for i in self.new_cells if is_error(self.now.get(i))]:
                    if c is not cell and c.parent is home and at[0] <= c.row <= at[2] and at[1] <= c.column <= at[3] and (why := self._for_want_of(c, deep + 1)):
                        return f"{why}, where {self.like} has a figure of its own"
        return f", because {', '.join(dict.fromkeys(out))} {'is' if len(set(out)) == 1 else 'are'} empty" if out else ""

    def new_lines(self) -> list:
        """The new one's cells that are worked out."""
        return [self.first[i] for i, src in self.new_cells.items() if self.what[id(src)][0] == "formula"]

    def _ours(self, cell) -> bool:
        return id(cell) in self.new_cells

    def said(self, main: list) -> list:
        lines = []
        for p in self.places:
            a, z = p.new, p.new + p.size - 1
            name = (lambda k: str(k)) if p.axis == "row" else (lambda k: R.name_of("col", k))
            lines.append((p.ws.title, f"{R.NAMED[p.axis]}{'s' if z > a else ''} {name(a)}{f' to {name(z)}' if z > a else ''}"))
        by: dict = {}
        for t, w in lines:
            by.setdefault(t, []).append(w)
        where = [f"{t} ({', '.join(sorted(w, key=_order))})" for t, w in by.items()] + [f"the new sheet {new.title}, made like {old.title}" for old, new in self.new_sheets.items()]
        out = [f"added {self.name}, built like {self.like}: " + "; ".join(where)]
        if self.read_by:
            out.append(f"{self.name} is now part of {self.names_of(self.read_by)}")
        if self.short:
            one = len(self.short) == 1
            out.append(f"{self.names_of(self.short)} read{'s' if one else ''} only a part of that list, and {self.name} is not in it: make the range longer if it belongs there")
        if self.offered:
            out.append("it can be picked in the drop-down of " + ", ".join(dict.fromkeys(self.offered)) + (f", as number {max(self.numbers.values())}" if self.numbers else ""))
        elif self.numbers:
            out.append(f"the switch picks it with {max(self.numbers.values())}")
        if self.drawn:
            out.append("it is in the chart on " + " and ".join(dict.fromkeys(self.drawn)))
        if self.fresh_names:
            out.append("new names: " + ", ".join(self.fresh_names))
        if self.copied:
            out.append(f"its figures are a copy of {self.like} until you change them: {self.names_of(self.copied)}")
        if self.empty:
            out.append(f"these inputs of {self.name} are empty and wait for figures: {self.names_of(self.empty)}")
        if self.words:
            out.append(f"these words of {self.name} are empty, too: {self.names_of(self.words)}")
        if self.given:
            out.append("given: " + ", ".join(f"{s} {_plainly(_raw(c.value))}" for c in self.given for s in [self.names_of([c])]))
        if self.typed_in:
            out.append(f"these formulas have a typed number of {self.like}'s own in them, change it where {self.name} differs: {self.names_of(self.typed_in)}")
        errs = [self.first[i] for i in self.new_cells if is_error(self.now.get(i))]
        if errs:
            out.append(f"{self.names_of(errs)} can't be worked out until the figures are there")
        for t, cells in self.onward.items():
            out.append(f"{self.names_of(cells)} read{'s' if len(cells) == 1 else ''} {self.kin.get(t, t)}, and {self.name} does so in the same place: change that if it should read {self.like} instead")
        shared = self._still_shared()
        n = len(self.kin) + 1
        if plain := [c for c, by in shared.items() if by is None]:
            out.append(f"{self.names_of(plain)} divide{'s' if len(plain) == 1 else ''} a total that {self.name} is part of by a typed {n}: make it {n + 1} if that is how many there are")
        for by in dict.fromkeys(x for x in shared.values() if x is not None):
            its = [c for c, x in shared.items() if x is by]
            out.append(f"{self.names_of(its)} divide{'s' if len(its) == 1 else ''} a total that {self.name} is part of by the typed {n} in {self.names_of([by])}: make that {n + 1} if it is how many there are")
        if self.kept:
            out.append(f"{self.names_of(self.kept)} {'is' if len(self.kept) == 1 else 'are'} named after the lines added up there, so {self.name} is not part of {'it' if len(self.kept) == 1 else 'them'}")
        if more := [c for c, done in self.checks if done]:
            out.append(f"{self.names_of(more)} let{'s' if len(more) == 1 else ''} the switch go up to the new number now")
        if named := [c for c, done in self.checks if not done]:
            out.append(f"{self.names_of(named)} check{'s' if len(named) == 1 else ''} the switch against typed numbers and {'does' if len(named) == 1 else 'do'} not know the new one: add it there")
        for c in self.read_by:
            was, now = self.before.get(id(c)), self.now.get(id(c))
            if isinstance(was, (int, float)) and isinstance(now, (int, float)) and abs(was - 1) < 1e-9 and abs(now - 1) > 1e-9 and not self.case and "SUM" in str(_raw(c.value)).upper():
                out.append(f"the shares in {self.names_of([c])} added up to 100% before and give {_plainly(round(now * 100, 6))}% now, so change one of them")
        if self.against:
            out.append(f"{self.name} is not part of {self.names_of(self.against)}, which take{'s' if len(self.against) == 1 else ''} {self.like} together with other figures: add it there if it belongs in")
        if self.alone and not self.read_by and not self.short and not self.kin:
            out.append(f"nothing reads {self.name} yet, and the workbook still goes by {self.like}")
        if self.alone:
            out.append(f"left as they are, since they read {self.like} alone: {self.names_of(self.alone)}")
        if self.mentions:
            cells = [f"{ws.title}!{c.coordinate}" for ws, c in self.mentions]
            out.append(f"{', '.join(cells[:8])}{f' and {len(cells) - 8} more' if len(cells) > 8 else ''} name{'s' if len(cells) == 1 else ''} {self.like}, too, and nothing was added there")
        for p, c in self.cuts:
            out.append(f"the {R.NAMED[p.axis]} that went in on {p.ws.title} runs through what stands beside {self.like}, too, and is empty there (before {c.coordinate})")
        if self.off_first:
            out.append("these moved already, since they count or average the lines: " + self.names_of([c for c, *_ in self.off_first]))
        dark = [c for c in main if (c.parent.title, c.row, c.column) in self.blind]
        if dark:
            out.append(f"{self.names_of(dark)} can't be worked out here, so compare {'it' if len(dark) == 1 else 'them'} in Excel with what was there before")
        elif main and not self.given:
            out.append("the main results are what they were")
        return [*out, *dict.fromkeys(self.told)]


def _order(w: str) -> tuple:
    k = w.split()[1]
    return (0, int(k)) if k.isdigit() else (len(k), k)


def add(wb, step: dict) -> list[str]:
    """The step add_like on a workbook in memory: what was done, sentence by sentence. Refused when it can't be done right; the file is not saved then."""
    like, name = " ".join(str(step.get("like") or "").split()), " ".join(str(step.get("name") or "").split())
    if not like or not name:
        raise Refused("it needs `like`, the one that is there, and `name`, the new one")
    if len(name) > 200 or name.startswith("="):
        raise Refused("the new one needs a name of a few words")
    run = _Like(wb, like, name, step.get("sheet"))
    run.look()
    run.ready()
    figures = run.figures(step.get("inputs"))
    main, held = run.results(), _verdicts(run.b, run.values)
    run.put()
    run.terms()
    run.lists()
    run.charts()
    for ws, ref in run.merge_later:
        ws.merge_cells(ref)
    try:
        run.check(main, held, False)
    except Refused:
        if not figures:
            raise
        run.off = []
        first = True
    else:
        first = False
    run.off_first = run.off
    run.fill(figures)
    if figures:
        run.check(main, held, True)
        if first:
            run.told.append("averages and counts changed because there is one more line")
    return run.said(main)


def _verdicts(b: Book, values: dict) -> dict:
    """{id of the cell: whether the check holds} of every check that asks whether two figures tie."""
    from engines.sheets import shake
    out = {}

    def flag(x) -> bool:
        """=IF(E1=MAX(B1:E1),1,0), the year of the sale: the cells beside it ask the same and the answer is no, so a yes is no check that holds."""
        for step in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            r, c = x.r + step[0], x.c + step[1]
            while (y := b.cells.get((x.sheet, r, c))) is not None and y.f and _r1c1(x.f, x.r, x.c) == _r1c1(y.f, y.r, y.c):
                w = values.get(y.key)
                if w in (0, False) and not is_error(w):
                    return True
                r, c = r + step[0], c + step[1]
        return False
    for x in b.formulas:
        cell = b.wb[x.sheet]._cells.get((x.r, x.c))
        if cell is None or x.key not in values:
            continue
        v = values[x.key]
        if is_error(v):
            continue
        if shake.is_gap(b, x):
            out[id(cell)] = isinstance(v, (int, float)) and abs(v) < max(.005, 1e-7 * max((abs(y.v) for y in b.reads(x) if y.num), default=0))
        elif is_check(x) or shake._one_zero(x):
            says = verdict(v) if not isinstance(v, (int, float)) or isinstance(v, bool) else bool(v)
            named = W._has(b.name(x), W.CHECK) or W._has(x.sheet, W.CHECK)
            if says is not None and (named or ties(b.wb, x.f, x.sheet)) and (named or isinstance(v, str) or not flag(x)):
                out[id(cell)] = says
    return out


_WORDS_IN_FORMAT = re.compile(r'"([^"]*)"|\\(.)|[0#?.,]+')


def _spans(cells: list) -> list[str]:
    """[(cell, name)] as "Sheet!B4 (name)"; cells side by side or one under the other that have the same name, as a range."""
    left: dict = {}
    for c, name in cells:
        left.setdefault((c.parent.title, name), set()).add((c.row, c.column))
    out = []
    for (title, name), at in left.items():
        todo = set(at)
        for r, c in sorted(at):
            if (r, c) not in todo:
                continue
            right, down = c, r
            while (r, right + 1) in todo:
                right += 1
            while all((down + 1, k) in todo for k in range(c, right + 1)):
                down += 1
            todo -= {(i, k) for i in range(r, down + 1) for k in range(c, right + 1)}
            a, z = f"{R.name_of('col', c)}{r}", f"{R.name_of('col', right)}{down}"
            out.append(f"{title}!{a}" + (f":{z}" if a != z else "") + (f" ({name})" if name else ""))
    return out


def _plainly(v, cell=None) -> str:
    """A figure the way its cell shows it: 39.8%, 2.33x. A rounding that would hide the figure gets more digits."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return str(v)
    fmt = str(getattr(cell, "number_format", "") or "").partition(";")[0]
    bare = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]|[_*].', "", fmt)
    form = re.search(r"[0#?][0#?,]*(?:\.([0#?]+))?", bare)
    if form is None or re.search(r"[a-zA-Z/]", bare):
        return f"{v:.10g}"
    k, tail = (100, "%") if "%" in bare else (1, "".join(m[1] or m[2] or "" for m in _WORDS_IN_FORMAT.finditer(fmt) if m[0][0] in '"\\' and m.start() > fmt.find("0")).rstrip())
    n = len(form[1] or "")
    while n < 10 and abs(round(v * k, n) - v * k) > 5e-4 * abs(v * k):
        n += 1
    return f"{v * k:{',' if ',' in form[0] else ''}.{n}f}{tail}"
