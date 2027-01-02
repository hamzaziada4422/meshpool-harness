"""Whether what was proved about a workbook still holds after it was saved again, without working it through a second time: the cells of the finding, what they
are worked out from, who reads them, and their row and column are as they were. Anything that can't be followed counts as changed."""
from __future__ import annotations

import io

from openpyxl import load_workbook
from openpyxl.formula.tokenizer import Token, Tokenizer, TokenizerError
from openpyxl.utils import range_boundaries

CELLS, CHANGES = 20_000, 5_000            # how many cells are followed for one finding, and with how many changes it is still worth it
NOTE = 3                                  # a text of more words than this can say why a cell is as it is


class Moved(Exception):
    """It can't be said that this still holds."""


def _area(text: str, sheet: str) -> tuple:
    """(sheet, first column, first row, last column, last row) of "Plan!B2:C4", "B:B" or "B2"."""
    name, _, at = text.rpartition("!")
    try:
        c1, r1, c2, r2 = range_boundaries(at.replace("$", ""))
    except (ValueError, TypeError):
        raise Moved from None             # a name, a column of a table, another file
    if "[" in name:
        raise Moved
    return name.strip("'").replace("''", "'") or sheet, c1 or 1, r1 or 1, c2 or 1 << 14, r2 or 1 << 20


def _within(k: tuple, a: tuple) -> bool:
    return k[0] == a[0] and a[1] <= k[2] <= a[3] and a[2] <= k[1] <= a[4]


def _reads(value, sheet: str) -> list:
    if not isinstance(value, str) or not value.startswith("="):
        return []
    try:
        items = Tokenizer(value).items
    except (TokenizerError, IndexError):
        raise Moved from None
    if any(t.type == Token.FUNC and t.value.upper().startswith(("OFFSET(", "INDIRECT(")) for t in items):
        raise Moved
    return [_area(t.value, sheet) for t in items if t.type == Token.OPERAND and t.subtype == Token.RANGE]


class Book:
    def __init__(self, source):
        wb = load_workbook(io.BytesIO(source) if isinstance(source, bytes) else str(source))
        self.cells, self.notes = {}, {}   # {(sheet, row, column): (what is typed in it, how it is shown)}; {sheet: its comments and what is hidden on it}
        for ws in wb.worksheets:
            said = {("note", c.coordinate, c.comment.text) for row in ws.iter_rows() for c in row if getattr(c, "comment", None)}
            gone = {(k, d.hidden) for dims in (ws.row_dimensions, ws.column_dimensions) for k, d in dims.items() if d.hidden}
            self.notes[ws.title] = said | gone | {("sheet", ws.sheet_state)}
            self.cells.update({(ws.title, c.row, c.column): (getattr(c.value, "text", c.value), c.number_format) for row in ws.iter_rows() for c in row if c.value is not None})
        self.names = {n: d.attr_text for n, d in wb.defined_names.items()}


def _text(value) -> bool:
    return isinstance(value, str) and not value.startswith("=")


def standing(was: bytes, now, findings: list) -> tuple[list, bool]:
    """(which of the findings still hold, by their place in the list, and whether anything in the workbook changed). findings: (its cells, "Plan!E5", and
    whether a formula is its repair: then it is about how the cells are built, and another number typed somewhere takes nothing from it)."""
    a, b = Book(was), Book(now)
    changed = {k for k in a.cells.keys() | b.cells.keys() if a.cells.get(k) != b.cells.get(k)}
    noted = {s for s in a.notes.keys() | b.notes.keys() if a.notes.get(s) != b.notes.get(s)}
    if not changed and not noted and a.names == b.names:
        return list(range(len(findings))), False
    if a.names != b.names or len(changed) > CHANGES:
        return [], True
    noted |= {k[0] for k in changed for x in (a, b) if _text(v := x.cells.get(k, ("",))[0]) and len(v.split()) > NOTE}
    readers: list = []
    try:
        for k in changed:
            readers += [area for x in (a, b) for area in _reads(x.cells.get(k, (None,))[0], k[0])]
    except Moved:
        return [], True
    number = lambda book, k: isinstance(v := book.cells.get(k, (None,))[0], (int, float)) and not isinstance(v, bool)  # noqa: E731
    built = {k for k in changed if not (number(a, k) and number(b, k) and a.cells[k][1] == b.cells[k][1])}
    return [i for i, (cells, formula) in enumerate(findings) if _holds(cells, b, built if formula else changed, noted, readers)], True


def _holds(cells: list, book: Book, changed: set, noted: set, readers: list) -> bool:
    try:
        own = [_area(c, "") for c in cells]
        if not own or any(a[0] in noted or a[0] not in book.notes for a in own):
            return False
        first = [r for k in book.cells if any(_within(k, a) for a in own) for r in _reads(book.cells[k][0], k[0])]
        if any(k[0] == a[0] and (a[1] <= k[2] <= a[3] or a[2] <= k[1] <= a[4]) for k in changed for a in own + first):
            return False                  # the cell itself, one beside it that it was held against, or the heading of what it reads
        if any(r[0] == a[0] and r[1] <= a[3] and a[1] <= r[3] and r[2] <= a[4] and a[2] <= r[4] for r in readers for a in own):
            return False                  # a formula that changed reads it, or did
        seen, todo = set(), list(own)
        while todo:
            area = todo.pop()
            if area in seen:
                continue
            seen.add(area)
            if any(_within(k, area) for k in changed):
                return False
            size = (area[3] - area[1] + 1) * (area[4] - area[2] + 1)
            at = [k for k in book.cells if _within(k, area)] if size > CELLS else [(area[0], r, c) for r in range(area[2], area[4] + 1) for c in range(area[1], area[3] + 1)]
            if len(seen) + len(at) > CELLS:
                return False
            for k in at:
                todo += _reads(book.cells.get(k, (None,))[0], k[0])
        return True
    except Moved:
        return False
