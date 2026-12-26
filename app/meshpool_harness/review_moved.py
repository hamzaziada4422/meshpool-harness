"""The changes of a workbook as its reader would say them, for review_edits: "Rent growth, 2027: 3.0% to 2.5%", and what
else moved because of them.

A cell is called what its row and its column are called in the sheet, and its number is written the way the cell shows it.
What moved: formulas nobody touched whose result is another one now. They are results, so they cannot be put back alone;
they go back by themselves when the change they follow does. The ones nothing else reads come first (the end of a model
is what it is for), and a row counts once, at its last period."""
from __future__ import annotations

from meshpool_harness.review_ooxml import local

MOST = 12                      # rows of results named for one file; the rest are counted
ALL = 400
FAR = 400                      # rows looked at above a cell for the heading of its column


def _results(sheet) -> dict:
    """{(row, column): what the formula there came to}, as a number or as text."""
    got = getattr(sheet, "_results", None)
    if got is None:
        got = sheet._results = {}
        for r, row in sheet.book.rows_of(sheet).items():
            c = 0
            for x in row:
                if local(x) != "c":
                    continue
                from meshpool_harness.review_cells import at
                c = at(x.get("r"))[1] if x.get("r") else c + 1
                v = next((k.text for k in x if local(k) == "v"), None)
                if v is None or not any(local(k) == "f" for k in x):
                    continue
                try:
                    got[(r, c)] = float(v) if (x.get("t") or "n") == "n" else v
                except ValueError:
                    got[(r, c)] = v
    return got


def value(sheet, rc):
    """What stands in a cell: a number, words, or None."""
    c = sheet.values.get(rc)
    return None if c is None else _results(sheet).get(rc) if c.kind == "f" else c.val


def shown(sheet, rc) -> str:
    """What the person sees in the cell."""
    c, v = sheet.values.get(rc), value(sheet, rc)
    if c is None or v is None:
        return ""
    if isinstance(v, str):
        return ("TRUE" if v == "1" else "FALSE") if c.kind == "b" else v
    code = sheet.book.styles.code(c.style)
    from openpyxl.styles.numbers import is_date_format
    if is_date_format(code):
        from meshpool_harness.review_cells import Cell
        return sheet.book.show(Cell("n", v, c.style))
    from meshpool_harness.ui.previews import _number
    return _number(v, code)


def both(a, p, b, rc) -> list:
    """The two sides of a change as they are shown; with more digits when the shown ones are the same."""
    x, y = shown(a, p) if p is not None else "", shown(b, rc)
    if x == y and x:
        v, w = value(a, p), value(b, rc)
        if v != w:
            return [f"{z:.10g}" if isinstance(z, (int, float)) else str(z) for z in (v, w)]
    return [x, y]


def _words(v) -> bool:
    return isinstance(v, str) and len(v) <= 120 and any(ch.isalpha() for ch in v)


def _period(sheet, rc) -> str:
    """A year or a date that can head a column."""
    c, v = sheet.values.get(rc), value(sheet, rc)
    if c is None or not isinstance(v, (int, float)):
        return ""
    from openpyxl.styles.numbers import is_date_format
    code = sheet.book.styles.code(c.style)
    return shown(sheet, rc) if is_date_format(code) or v == int(v) and 1900 <= v <= 2100 and "," not in code else ""


def _grid(sheet) -> dict:
    got = getattr(sheet, "_by_row", None)
    if got is None:
        got = sheet._by_row = {}
        for r, c in sorted(sheet.values):
            got.setdefault(r, []).append(c)
    return got


def _heads(sheet, rc) -> str:
    """The heading over a cell: the nearest words or period above it that stand among other headings."""
    rows, (r, c) = _grid(sheet), rc
    for k in range(r - 1, max(0, r - FAR), -1):
        if (k, c) not in sheet.values:
            continue
        v = value(sheet, (k, c))
        mine = v if _words(v) else _period(sheet, (k, c))
        if mine and sum(bool(_words(value(sheet, (k, x))) or _period(sheet, (k, x))) for x in rows[k] if abs(x - c) <= 3) >= 2:
            return " ".join(str(mine).split())
    return ""


def name(sheet, rc) -> str:
    """What the sheet calls a cell: the words that begin its row, and what heads its column when the row is a series."""
    rows, (r, c) = _grid(sheet), rc
    label, last = "", c
    for k in sorted((x for x in rows.get(r, ()) if x < c), reverse=True):
        v = value(sheet, (r, k))
        if label and last - k > 1:
            break                                                 # another block of the sheet, to the left of this one
        if _words(v):
            label = " ".join(v.split())
        last = k
    figures = sum(sheet.values[(r, x)].kind == "f" or isinstance(value(sheet, (r, x)), (int, float)) for x in rows.get(r, ()))
    head = _heads(sheet, rc) if figures > 1 or not label else ""
    return joined(label, head)


def joined(label: str, head: str) -> str:
    comma = "\u060c " if any("\u0600" <= ch <= "\u06ff" for ch in label + head) else ", "
    return comma.join(x for x in (label, head) if x)[:160]


def _moved(x, y) -> bool:
    if isinstance(x, float) and isinstance(y, float):
        return abs(x - y) > 1e-9 * max(1.0, abs(x), abs(y))
    return x is not None and y is not None and x != y


def tell(cmp) -> dict:
    """{"names": {change id: {"name", "shown": [before, after]}}, "moved": [...], "more": n} of a compared workbook."""
    if getattr(cmp, "told", None) is not None:
        return cmp.told
    from meshpool_harness.review_cells import ref_of
    names, seeds = {}, {}
    for (sheet, rc), ch in cmp.of_cell.items():
        seeds.setdefault(ch, set()).add((sheet, *rc))
    for o, s in cmp.pairs:
        for c in cmp.changes:
            if c.where["type"] == "cell" and c.where["sheet"] == s.name:
                (rc, p), = c.cells
                names[c.id] = {"name": name(s if rc in s.values else o, rc if rc in s.values else p), "shown": both(o, p, s, rc)}
    hits, order = {}, {s.name: i for i, s in enumerate(cmp.new.sheets)}
    for o, s in cmp.pairs:
        shift, was, now = cmp.shifts.get(s.name), _results(o), _results(s)
        for rc, v in now.items():
            p = shift.cell(rc) if shift else rc
            if p is not None and (s.name, rc) not in cmp.of_cell and _moved(was.get(p), v):
                hits[(s.name, *rc)] = (o, p, s, rc)
    follows = {c.id: cmp.new.readers(cells) for c, cells in list(seeds.items())[:40]} if hits else {}
    read: set = set()                                             # moved results that another moved result is worked out from
    if 0 < len(hits) <= 3000:
        from meshpool_harness import xl_refs as R
        for (sheet, *_rc), (_o, _p, s, rc) in hits.items():
            for on, c1, r1, c2, r2, _ in R.refs(s.values[rc].val):
                a, b = _col(c1), _col(c2 or c1)
                if (b - a + 1) * ((r2 or r1) - r1 + 1) <= 400 and (on or sheet, r1, a) != (sheet, *rc):
                    read |= {(on or sheet, r, c) for r in range(r1, (r2 or r1) + 1) for c in range(a, b + 1)}
    rows: dict = {}
    for k in sorted(hits, key=lambda k: (order[k[0]], k[1], k[2])):
        rows.setdefault(k[:2], []).append(k)
    listed = sorted(rows.values(), key=lambda ks: any(k in read for k in ks))
    out = []
    for ks in listed[:ALL]:
        o, p, s, rc = hits[ks[-1]]
        x, y = both(o, p, s, rc)
        out.append({"sheet": s.name, "ref": ref_of(rc), "name": name(s, rc), "before": x, "after": y, "more": len(ks) - 1,
                    "because": [i for i, reach in follows.items() if ks[-1] in reach]})
    cmp.told = {"names": names, "moved": out, "more": max(0, len(rows) - ALL)}
    return cmp.told


def since(moved: list, back: set, data: bytes | None) -> list:
    """What still moved once the changes `back` were put back: the results that only they moved are gone, and the others
    read as they stand in the file now (data); "" while they are being worked out."""
    from meshpool_harness.review_cells import Book, at
    out, book = [], None
    for m in moved:
        why = m["because"]
        if why and all(i in back for i in why):
            continue
        if any(i in back for i in why):
            book = book or (Book(data) if data else None)
            sheet = book.sheet(m["sheet"]) if book else None
            if sheet is None or name(sheet, at(m["ref"])) != m["name"]:
                continue                                          # the sheet has other lines by now
            m = {**m, "after": shown(sheet, at(m["ref"]))}
            if m["after"] == m["before"]:
                continue
        out.append(m)
    return out


def _col(c: str) -> int:
    from meshpool_harness.review_cells import col_n
    return col_n(c)
