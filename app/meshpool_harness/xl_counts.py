"""Counts typed in a formula, and places given as text, when rows or columns go in or out.

Excel moves the ranges of VLOOKUP(x, A:D, 3, 0) and leaves the 3, so after a new column inside A:D the formula shows
another column's figure and nothing says so. Here a typed count that clearly counts across the change is raised (or
lowered), so the formula still reads the same row or column, and that is said. What can't be known is named and left:
INDIRECT and ADDRESS, which take a place from text, and a count that comes from another cell. A count that MATCH, COLUMN
or ROW works out follows by itself."""
from __future__ import annotations

import re

from meshpool_harness import xl_refs as R

_CALL = re.compile(r"(?<![\w.])(?:_xlfn\.|_xlws\.)*(VLOOKUP|HLOOKUP|INDEX|CHOOSECOLS|CHOOSEROWS|TAKE|DROP|OFFSET|INDIRECT|ADDRESS|HYPERLINK)\(", re.I)
_TEXT = re.compile(r'"(?:[^"]|"")*"')
_TYPED = re.compile(r"[+-]?\d{1,7}(?:\.0*)?")
_FOLLOWS = re.compile(r"(?i)(?<![\w.])(?:X?MATCH|COLUMNS?|ROWS?)\(")
_NAME = re.compile(r"[^\W\d][\w.]*")
_BLOCKS = {"CHOOSECOLS": "col", "CHOOSEROWS": "row"}


def _args(bare: str, start: int) -> list[tuple[int, int]]:
    """(start, end) of each argument of the call whose first one begins at `start`. bare: the formula, its texts blanked."""
    out, depth, at, i, quote = [], 0, start, start, False
    while i < len(bare):
        ch = bare[i]
        if ch == "'":
            quote = not quote
        elif not quote and ch in "([{":
            depth += 1
        elif not quote and ch in ")]}":
            if not depth:
                return [*out, (at, i)]
            depth -= 1
        elif not quote and not depth and ch == ",":
            out.append((at, i))
            at = i + 1
        i += 1
    return []


class Counts:
    """One change (rows: xl_refs.Map) to the sheet ws. fix() is called with each formula before its references move."""

    def __init__(self, wb, ws, rows):
        self.wb, self.ws, self.rows, self.raised, self.left, self.through = wb, ws, rows, [], [], []
        k = 0 if rows.axis == "row" else 1
        self.live = any(key[k] >= rows.at and getattr(c, "value", None) is not None for key, c in ws._cells.items())
        self.names = {n.casefold(): str(d.attr_text) for w in (*wb.worksheets, wb) for n, d in w.defined_names.items()}
        self.tables = {t.displayName.casefold(): (w, t) for w in wb.worksheets for t in w.tables.values()}

    # ------------------------------------------------------------------ what an argument is
    def _area(self, text: str, host, cell, deep: int = 0):
        """(sheet, first, last, first across, last across) of a range, a name or a table, None when it is none of them."""
        t = text.strip()
        while t.startswith("(") and t.endswith(")"):
            t = t[1:-1].strip()
        m = R._REFS.fullmatch(t)
        if m and not m.group("skip"):
            ref = t[len(m.group("sheet") or ""):]
            try:
                box = R._box(ref)
            except ValueError:
                return None
            c0, c1, r0, r1 = min(box[0], box[2]), max(box[0], box[2]), min(box[1], box[3]), max(box[1], box[3])
            sheet = R._sheet_of(m) or host
            return (sheet, r0, r1, c0, c1) if self.rows.axis == "row" else (sheet, c0, c1, r0, r1)
        if _NAME.fullmatch(t) and t.casefold() in self.names and deep < 3:
            return self._area(self.names[t.casefold()].lstrip("="), None, None, deep + 1)
        m = re.fullmatch(r"([^\W\d][\w.]*)(?:\[(.*)\])?", t, re.S)
        if m and m[1].casefold() in self.tables:
            w, tab = self.tables[m[1].casefold()]
            box = R.structured(tab, m[2] or "", cell.row if cell is not None and R._same(host, w.title) else 0)
            if box:
                return (w.title, box[1], box[3], box[0], box[2]) if self.rows.axis == "row" else (w.title, box[0], box[2], box[1], box[3])
        return None

    def _reads(self, text: str, host) -> bool:
        """Some range in it is cut by the change."""
        return any(R._same(m_sheet or host or "", self.ws.title) and self.rows.cuts(*R._side(ref.rpartition("!")[2], self.rows.axis))
                   for m_sheet, _, _, _, _, ref in R.refs(text))

    def _follows(self, text: str, host, deep: int = 0) -> bool:
        """The count is worked out from the sheet itself, so it is right after the change, too."""
        for m in _FOLLOWS.finditer(text):
            inner = "".join(text[a:b] + "," for a, b in _args(_TEXT.sub(lambda x: "_" * len(x[0]), text), m.end()))
            if "MATCH" not in m[0].upper() or "[" in inner or any(True for _ in R.refs(inner)) or any(
                    n.casefold() in self.names for n in _NAME.findall(inner)) or re.search(r"[A-Za-z]:\$?[A-Za-z]", inner):
                return True
        t = text.strip()
        if deep < 3 and _NAME.fullmatch(t) and t.casefold() in self.names:
            return self._follows(self.names[t.casefold()], None, deep + 1)
        v = self._value(t, host)
        return deep < 3 and R._is_formula(v) and self._follows(v, host, deep + 1)

    def _value(self, text: str, host):
        """What is typed in the one cell the text names."""
        m = R._REFS.fullmatch(text.strip())
        if not m or not m.group("r1") or m.group("r2"):
            return None
        sheet = next((w for w in self.wb.worksheets if R._same(w.title, R._sheet_of(m) or host or "")), None)
        c = sheet._cells.get((int(m.group("r1")), R._number(m.group("c1")))) if sheet is not None else None
        v = getattr(c, "value", None)
        return getattr(v, "text", v)

    def _text_moves(self, text: str, host) -> bool:
        """A place written as text would be somewhere else now."""
        return R._move(text, host, self.ws.title, self.rows) != text

    # ------------------------------------------------------------------ one formula
    def fix(self, text: str, host, cell) -> str:
        if not self.live:
            return text
        if cell is not None and ":" in text and "!" in text and self._through(text):
            self.through.append((host, cell))
        if not _CALL.search(text):
            return text
        bare = _TEXT.sub(lambda m: '"' + "_" * (len(m[0]) - 2) + '"', text)
        new, doubt = {}, False
        for m in _CALL.finditer(bare):
            spans = _args(bare, m.end())
            if spans:
                doubt |= self._call(m[1].upper(), [text[a:b] for a, b in spans], spans, new, host, cell, bare[:m.start()])
        if not new and not doubt:
            return text
        where = cell if cell is not None else next((f"the name {k}" for w in (self.wb, *self.wb.worksheets) for k, d in w.defined_names.items()
                                                    if d.attr_text == text), f"a rule on {host}" if host else "")
        if new and where:
            self.raised.append((host, where, [(text[a:b].strip(), v) for (a, b), v in sorted(new.items())]))
        if doubt and where:
            self.left.append((host, where))
        for (a, b), v in sorted(new.items(), reverse=True):
            text = text[:a] + v + text[b:]
        return text

    def _through(self, text: str) -> bool:
        """It adds up a cell of several sheets (Q1:Q4!B2), this one among them, and that cell moves on this one alone."""
        order = [t.casefold() for t in self.wb.sheetnames]
        for m in R._REFS.finditer(text):
            if m.group("through"):
                pre = m.group("through")[:-1]
                ends = [e.replace("''", "'").casefold() for e in (pre[1:-1] if pre.startswith("'") else pre).split(":")]
                if len(ends) == 2 and set(ends) <= set(order):
                    a, b = sorted(order.index(e) for e in ends)
                    if a <= order.index(self.ws.title.casefold()) <= b and self._text_moves(m.group(0)[len(pre) + 1:], self.ws.title):
                        return True
        return False

    def _call(self, name: str, args: list, spans: list, new: dict, host, cell, before: str) -> bool:
        """Puts the counts to change in `new`; returns whether something in it can't be told."""
        axis = self.rows.axis
        if name == "INDIRECT":
            return not re.search(r"(?i)(?<![\w.])(?:ROWS?|COLUMNS?)\($", before) and self._indirect(args, host)
        if name == "HYPERLINK":
            t = args[0].strip()
            return _TEXT.fullmatch(t) is not None and t.startswith('"#') and self._text_moves(t[2:-1], host)
        if name == "ADDRESS":
            return self._address(args, host)
        if name == "OFFSET":
            return self._offset(args, spans, new, host, cell)
        first, at = 0, []
        if name in ("VLOOKUP", "HLOOKUP"):
            first, at = 1, [2] if axis == {"V": "col", "H": "row"}[name[0]] else []
        elif name in _BLOCKS:
            at = list(range(1, len(args))) if _BLOCKS[name] == axis else []
        elif name in ("TAKE", "DROP"):
            at = [1 if axis == "row" else 2]
        at = [i for i in at if i < len(args)]
        if first >= len(args) or name != "INDEX" and not at:
            return False
        area = self._area(args[first], host, cell)
        if name == "INDEX":
            line = area is not None and (area[1] == area[2] if axis == "row" else area[3] == area[4])       # one row: the count runs along it
            at = ([1] if len(args) > 2 or not line else []) if axis == "row" else [2] if len(args) > 2 else [1] if line else []
            at = [i for i in at if i < len(args)]
        if area is None:                                  # a range that is worked out itself
            return any(args[i].strip() not in ("", "0") and not self._follows(args[i], host) for i in at) and self._reads(args[first], host)
        sheet, lo, hi = area[:3]
        if not R._same(sheet, self.ws.title) or not self.rows.cuts(lo, hi):
            return False
        now, doubt = self.rows.span(lo, hi), False
        for i in at:
            t = args[i].strip()
            if not _TYPED.fullmatch(t):
                doubt |= bool(t) and not self._follows(t, host)
                continue
            k = int(float(t))
            was = lo + k - 1 if k > 0 else hi + k + 1
            if not k or not lo <= was <= hi:
                continue
            to = self.rows.one(was)
            if to is None:
                doubt = True
                continue
            got = to - now[0] + 1 if k > 0 else to - now[1] - 1
            if got != k:
                new[spans[i]] = str(got)
        return doubt

    def _offset(self, args: list, spans: list, new: dict, host, cell) -> bool:
        if len(args) < 3:
            return False
        area, i = self._area(args[0], host, cell), 1 if self.rows.axis == "row" else 2
        if area is None:
            t = args[i].strip()
            return t not in ("", "0") and not self._follows(t, host) and self._reads(args[0], host)
        sheet, lo, hi = area[:3]
        base = self.rows.span(lo, hi)
        if not R._same(sheet, self.ws.title) or base is None:
            return False
        t, size = args[i].strip(), args[i + 2].strip() if len(args) > i + 2 else ""
        if t and not _TYPED.fullmatch(t):
            return not self._follows(t, host) and (self.rows.at > lo if self.rows.n > 0 else self.rows.last >= lo)
        first = lo + (int(float(t)) if t else 0)
        typed = bool(_TYPED.fullmatch(size))
        long = int(float(size)) if typed else 1 if size else hi - lo + 1       # a size that is worked out: only where it begins
        last = first + long - 1 if long > 0 else first + long + 1
        if not long or min(first, last) < 1 or max(first, last) > self.rows.end:
            return False
        to = self.rows.span(first, last)
        if to is None:
            return True
        begin, span = to if long > 0 else to[::-1], to[1] - to[0] + 1
        if begin[0] - base[0] != first - lo:
            new[spans[i]] = str(begin[0] - base[0])
        if typed and span != abs(long):
            new[spans[i + 2]] = str(span if long > 0 else -span)
        return not size and span != base[1] - base[0] + 1

    def _indirect(self, args: list, host) -> bool:
        t = args[0].strip()
        if len(args) > 1 and args[1].strip().upper() in ("0", "FALSE", "FALSE()"):             # R1C1
            return R._same(host or "", self.ws.title) or self.ws.title.casefold() in t.casefold()
        if _TEXT.fullmatch(t):
            return self._text_moves(t[1:-1], host)
        v = self._value(t, host)
        if isinstance(v, str) and not R._is_formula(v):
            return self._text_moves(v, host)
        if self._follows(t, host):
            return False
        pieces = [p[1:-1] for p in _TEXT.findall(t)]
        others = {w.title.casefold() for w in self.wb.worksheets} - {self.ws.title.casefold()}
        if any(p.rstrip("!").strip("'").casefold() in others for p in pieces if p.endswith("!")):
            return False
        ends = [p.rpartition("!")[2] for p in pieces if "!" in p and p.rpartition("!")[2]]     # A1&"!C5": the cell is known, the sheet isn't
        if ends and all(R._REFS.fullmatch(p) for p in ends):
            return any(self._text_moves(p, self.ws.title) for p in ends)
        return True

    def _address(self, args: list, host) -> bool:
        i = 0 if self.rows.axis == "row" else 1
        if len(args) <= i:
            return False
        sheet, t = args[4].strip() if len(args) > 4 else "", args[i].strip()
        if _TEXT.fullmatch(sheet) and not R._same(sheet[1:-1], self.ws.title) or not sheet and not R._same(host or "", self.ws.title):
            return False
        if _TYPED.fullmatch(t):
            return self.rows.one(int(float(t))) != int(float(t))
        return bool(t) and not self._follows(t, host)

    # ------------------------------------------------------------------ what the person hears
    @staticmethod
    def _spot(host, where) -> str:
        return where if isinstance(where, str) else f"{host}!{where.coordinate}"

    def said(self) -> list[str]:
        """Said after the cells have moved, so each is named where it is now."""
        what, out = R.NAMED[self.rows.axis], []

        def some(items):
            return ", ".join(items[:6]) + (f" and {len(items) - 6} more" if len(items) > 6 else "")
        raised = [(h, w, k) for h, w, k in self.raised if self._there(w)]
        if raised:
            out.append(f"a {what} number typed in a formula was changed so that it still reads the same {what}: "
                       + some([f"{self._spot(h, w)} ({', '.join(f'{a} to {b}' for a, b in k)})" for h, w, k in raised]))
        left = [self._spot(h, w) for h, w in self.left if self._there(w)]
        if left:
            out.append(f"{some(left)} find{'s' if len(left) == 1 else ''} {'its' if len(left) == 1 else 'their'} {what} by text or by a number from "
                       f"elsewhere, which does not follow a move. {'It was' if len(left) == 1 else 'They were'} left as {'it is' if len(left) == 1 else 'they are'}: "
                       "check what is read there now")
        through = [self._spot(h, w) for h, w in self.through if self._there(w)]
        if through:
            out.append(f"{some(through)} read{'s' if len(through) == 1 else ''} one place on several sheets, and on {self.ws.title} something else stands "
                       "there now: make the same change on the other sheets, or check it")
        return out

    def _there(self, where) -> bool:
        return isinstance(where, str) or where.parent._cells.get((where.row, where.column)) is where
