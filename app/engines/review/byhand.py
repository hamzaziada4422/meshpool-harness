"""What the person changed in a workbook by hand counts in the next answer. Somebody rounded a purchase in the form that meshpool had filled in; the
model did not open the file again and told them April's balance as it had been before, from its own earlier answer. They found it themselves.

Code alone decides, without a model: Undo keeps how meshpool left each file (checkpoints.left), so the same cell can be read in both versions. A
figure of the answer that is the old value of a changed cell, and not the one that stands there now, is told with both. It says what the cell holds
and not that the sentence is wrong: that a sentence means the earlier value on purpose shows only when the answer gives the new one too, and then
nothing is said."""
from __future__ import annotations

import math
import re
import tempfile
from datetime import date
from pathlib import Path


GAPS = 3                                                   # times the person changed a file that are looked at, the latest


def versions(pairs: dict) -> list[tuple]:
    """[(as meshpool left it, as it is now, is what stands there now the person's own version)] of the workbooks the person changed.
    pairs: {path: [(bytes meshpool left, bytes the next turn that wrote the file found, None: as it is now), ...]}."""
    from engines.review import claims as C
    from meshpool_harness.agent import sources as SRC

    def tables(path: Path):
        return C._gather(SRC.Sources([(path.name, "", path)], True))
    out = []
    for p, seen in pairs.items():
        p = Path(p)
        if p.suffix.lower() not in (*C.BOOKS, ".csv") or not p.is_file():
            continue
        here = p.read_bytes()
        gaps = [(left, found) for left, found in seen if left != (here if found is None else found)][-GAPS:]
        now = tables(p) if gaps else None
        for left, found in gaps:
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / p.name).write_bytes(left)
                out.append((tables(Path(d) / p.name), now, found is None or found == here))
    return out


def outdated(text: str, seen: list[tuple]) -> list[dict]:
    """[{"figure", "told"}]: the figures of the text that the person's own change has made old, with the cell and what it says now."""
    from engines.review import claims as C
    from engines.sheets import said as S
    said, out = S.mentions(S.U.undated(text)), {}
    for was, now, theirs in seen:
        moved = []                                         # (table as it is now, row, column, the old table, new value)
        for t in was.tables:
            u = next((x for x in now.tables if x.sheet == t.sheet), None)
            for (r, c), v in t.cells.items() if u else ():
                w = u.cells.get((r, c))
                if _number(v) and _number(w) and v != w and t.cells.get((r, 1)) == u.cells.get((r, 1)):     # a row put in between moves the cells and changes no value
                    moved.append((u, r, c, t, w))
        for m in said:
            hits = [x for x in moved if _is(m, x[3], x[1], x[2]) and not _gives(m, x[4], x[3].cells[x[1], x[2]], m)
                    and (not _is(m, x[0], x[1], x[2]) or _gives(m, x[3].cells[x[1], x[2]], x[4], m))]
            if not hits:
                continue
            line, at = _line(text, m)
            how = {id(x): _named(line, at, x[0], x[1], x[2]) for x in hits}
            u, r, c, t, new = best = max(hits, key=lambda x: how[id(x)])
            named = how[id(best)][0]
            if len({round(x[4], 6) for x in hits if how[id(x)] == how[id(best)]}) > 1 or named < 2 and (_digits(m) < 4 or not named and _elsewhere(m, now, hits)):
                continue                                   # a small number that some other thing may have too
            if any(_gives(x, new, t.cells[r, c], m) for x in said):      # the answer has the new value as well: it speaks of the change
                continue
            figure = (text[m.start - 1:m.start] if text[m.start - 1:m.start] in ("-", "\u2212") else "") + m.text.strip().lstrip("-\u2212")
            out.setdefault((u.name, round(new, 6)), {"figure": figure, "told": f"{_place(u, r, c)} now says {_amount(u, r, c, m)}, not {figure}" + (", since your change." if theirs else ".")})
    return list(out.values())


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is(m, t, r: int, c: int) -> bool:
    from engines.review import claims as C
    from engines.sheets import said as S
    f = C._fig(t, r, c)
    if not f["unit"] and m.kind in ("num", "money") and m.scale == 1:      # nothing says thousands, neither here nor there
        return abs(m.value - abs(t.cells[r, c])) <= C._slack(m)
    return C._same(m, S.base(f)[1], bool(f["unit"]), S.U.parts(f["unit"])[0])


def _gives(x, new: float, old: float, m) -> bool:
    """Is this figure the new value, in the size that m gave the old one in? "46 500" is no rounding of 46,464 when 46,500 stands there."""
    if not old or not new or not m.value:
        return False
    size = 10.0 ** round(math.log10(m.value / max(abs(old), abs(new))))
    far = abs(x.value - abs(new) * size)
    return far <= x.half and far < abs(x.value - abs(old) * size)


def _digits(m) -> int:
    return len("".join(x for x in f"{m.n:.10g}" if x.isdigit()).strip("0"))


def _line(text: str, m) -> tuple[str, int]:
    """(the line the figure stands in, where in it)."""
    a = text.rfind("\n", 0, m.start) + 1
    b = text.find("\n", m.end)
    return text[a:b if b >= 0 else len(text)], m.start - a


def _labels(t, r: int, c: int) -> tuple[str, str]:
    """The names of the row and the column of a cell, as they stand in the sheet: the nearest words to the left and above."""
    from engines.review import claims as C
    return (next((C._shown(t, r, x) for x in range(c - 1, 0, -1) if isinstance(t.cells.get((r, x)), str)), ""),
            next((C._shown(t, y, c) for y in range(r - 1, 0, -1) if isinstance(t.cells.get((y, c)), (str, date))), ""))


def _place(t, r: int, c: int) -> str:
    from engines.review import claims as C
    what = ", ".join(x for x in _labels(t, r, c) if x)
    return f"{t.name}, {C._cell(r, c)}" + (f" ({what})" if what else "")


def _amount(t, r: int, c: int, m) -> str:
    """The new value, as exactly as the answer gave the old one."""
    from engines.review import claims as C
    v = t.cells[r, c]
    return f"{round(v, m.places):,.{m.places}f}" if m.kind == "num" or not C._unit(t, r, c) and m.scale == 1 else C._amount(t, r, c)


def _named(line: str, at: int, t, r: int, c: int) -> tuple[int, int]:
    """(how much of the cell the line names: its row, its column; how near the name of the column stands before the figure)."""
    from engines.sheets import said as S
    row, head = _labels(t, r, c)
    words, when, near = S._set(line), S.U.period(head), -len(line)
    col = bool(w := S._set(head)) and w <= words or bool(head) and bool(re.search(rf"(?<!\w){re.escape(head)}(?!\w)", line, re.I)) or bool(when) and any(S.U.same_period(x, when) for x in S.U.periods(line))
    if col and (k := line.lower().rfind(head.lower(), 0, at)) >= 0:
        near = k - at
    return (bool(w := S._set(row)) and w <= words) + col, near


def _elsewhere(m, now, hits: list) -> bool:
    """Does another number of the same workbook have this value today? Then the sentence may mean that one."""
    mine = {(x[0].sheet, x[1], x[2]) for x in hits}
    return any(_number(v) and (t.sheet, r, c) not in mine and _is(m, t, r, c) for t in now.tables for (r, c), v in t.cells.items())
