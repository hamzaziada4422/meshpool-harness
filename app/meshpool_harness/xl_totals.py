"""Totals that name their lines one by one, "=B2+B3" or "=SUM(B2,B3,B4)", when a line is added to the list.

A total over a range is made longer by xl_refs.grow_ranges. One that names each line has no range to make longer: the
new line was left out of it and nothing said so. `count_in` adds the new line to those that count every line there was,
and `left_out` names each formula that still counts all the others and not the new one."""
from __future__ import annotations

from meshpool_harness import xl_refs as R


def _in_function(before: str) -> bool:
    """`before` ends inside SUM( or SUBTOTAL(9, right where its first reference goes."""
    head, bracket, given = before.rpartition("(")
    name = head.rstrip()
    name = name[len(name.rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")):].upper()
    return bool(bracket) and name in ("SUM", "AVERAGE", "MAX", "MIN", "COUNT", "COUNTA", "SUBTOTAL", "AGGREGATE") and not given.strip(" 0123456789,;")


def _runs(text: str) -> list[list]:
    """The references that are added up one after the other: joined by "+", or all that stands in one SUM( )."""
    out, run, sep = [], [], ""
    found = [m for m in R._REFS.finditer(text) if not m.group("skip") and m.group("r1")]
    for i, m in enumerate(found):
        if not run:
            before = text[:m.start()].rstrip()
            listed = _in_function(before)
            if not listed and before[-1:] not in ("=", "+", "("):
                continue
            run, sep = [m], "," if listed else "+"
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        between = text[m.end():end].strip()
        if i + 1 < len(found) and between in (("+",) if sep == "+" else (",", ";")):
            run.append(found[i + 1])
            continue
        after = text[m.end():].lstrip()[:1]
        if (after == ")" if sep == "," else after in ("", ")", "+", "-", ",", ";")) and not (sep == "+" and any(x.group("r2") for x in run)):
            out.append(run)
        run = []
    return out


def _rows(m, host, title: str):
    """(column, first row, last row) that a reference reads on the sheet `title`, or None."""
    if not R._same(R._sheet_of(m) or host or "", title):
        return None
    c1, c2 = (str(m.group(k) or "").replace("$", "").upper() for k in ("c1", "c2"))
    a, b = int(m.group("r1")), int(m.group("r2") or m.group("r1"))
    return (c1, min(a, b), max(a, b)) if c2 in ("", c1) else None


def _held(ws, col: str, rows) -> set:
    from openpyxl.utils import column_index_from_string as N
    c = N(col)
    return {r for r in rows if getattr(ws._cells.get((r, c)), "value", None) not in (None, "")}


def _is_text(ws, col: str, r: int) -> bool:
    from openpyxl.utils import column_index_from_string as N
    v = getattr(ws._cells.get((r, N(col))), "value", None)
    return isinstance(v, str) and bool(v) and not R._is_formula(v)


def _in_list(ws, host, cell, cols, rows) -> bool:
    return cell is not None and R._same(host, ws.title) and cell.row in rows and cols[0] <= cell.column <= cols[1]


def count_in(wb, ws, cols, lines, new, words=()) -> int:
    """Add the rows `new` to each formula that names every row of `lines` one by one. cols: the list's first and last
    column. words: columns whose new cells will hold words, not written yet. How many formulas changed."""
    lines, new, n = set(lines), sorted(new), [0]

    def fn(text, host, cell, sqref):
        if sqref is not None or _in_list(ws, host, cell, cols, lines | set(new)):
            return text
        for run in reversed(_runs(text)):
            before, after = text[:run[0].start()], text[run[-1].end():].strip()
            if not (after == "" and not before.strip(" =+") or after == ")" and before.count("(") == 1 and _in_function(before)):
                continue                                  # part of a longer sum: it is named (left_out), not guessed at
            at = [_rows(m, host, ws.title) for m in run]
            if None in at or len({c for c, _, _ in at}) != 1:
                continue
            read = {r for _, a, b in at for r in range(a, min(b, a + 100000) + 1)}
            want = _held(ws, at[0][0], lines)
            if not want or not want <= read or read & set(new) or len(want) < 2:
                continue
            glue = text[run[-2].end():run[-1].start()] if len(run) > 1 else "," if _in_function(text[:run[-1].start()]) else "+"
            if "+" in glue and (
                    text[run[-1].end():].replace(" ", "").startswith(")/") or at[0][0] in words or any(_is_text(ws, at[0][0], r) for r in new)):
                continue                                  # "(B2+B3)/2" is a mean; words cannot be added up with "+"
            k = max((i for i, (_, _a, b) in enumerate(at) if b < new[0]), default=len(run) - 1)      # in the order of the list
            put = run[k]
            more = "".join(f"{glue}{put.group('sheet') or ''}{put.group('c1')}{put.group('a1')}{r}" for r in new)
            text = text[:put.end()] + more + text[put.end():]
            n[0] += 1
        return text
    R.each_formula(wb, fn)
    return n[0]


def left_out(wb, ws, cols, lines, new) -> list[str]:
    """The cells whose formula reads every row of `lines` in a column and none of `new`, where the new rows hold a figure."""
    from openpyxl.utils import column_index_from_string as N
    lines, new, out = set(lines), set(new), []

    def fn(text, host, cell, sqref):
        if cell is None or _in_list(ws, host, cell, cols, lines | new):
            return text
        read: dict = {}
        for m in R._REFS.finditer(text):
            got = None if m.group("skip") or not m.group("r1") else _rows(m, host, ws.title)
            if got:
                read.setdefault(got[0], []).append(got[1:])
        for col, spans in read.items():
            def reads(r, spans=spans):
                return any(a <= r <= b for a, b in spans)
            want = _held(ws, col, lines)
            figure = any(isinstance(v, (int, float)) or R._is_formula(v) for v in (
                getattr(ws._cells.get((r, N(col))), "value", None) for r in new))
            if figure and want and all(map(reads, want)) and not any(map(reads, new)) and len(want) > 1:
                out.append(f"{host}!{cell.coordinate} ({text[:60]}) does not count the new row: correct its formula")
                break
        return text
    R.each_formula(wb, fn)
    return out
