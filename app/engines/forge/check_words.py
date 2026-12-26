"""What the rows of a checks sheet and its master flag say when they answer in words ("yes" and "no", "oui" and "non").

Which word means that a check holds is seen, not read: a row that allows a difference for rounding is given a huge one, and the master is worked out
again with one row made to fail. The formulas are run by the app's own calculator (meshpool_harness/xl_eval.py); one it does not know tells nothing.

    read(wb, vals, master, covered, judged) -> Said"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from openpyxl.utils.cell import coordinate_from_string

from engines.forge.plain_budget import _answers, _tokens, verdict

HUGE = 1e9


@dataclass
class Said:
    rows: dict = field(default_factory=dict)      # {(sheet, cell): does the check hold}, empty when it can't be told
    master: bool | None = None                    # does the master say that all is well
    seen: set = field(default_factory=set)        # the rows that answer in words
    note: str = ""                                # what the master does, when it can't be told what the words mean


def _words(wb, vals, loc) -> tuple[str, str] | None:
    """The two answers of a check cell, the one for a test that is met first; None for a cell that says something else."""
    try:
        f, now = wb[loc[0]][loc[1]].value, vals[loc[0]][loc[1]].value
    except (KeyError, ValueError):
        return None
    if not (isinstance(f, str) and f.upper().startswith("=IF(") and isinstance(now, str)) or verdict(now, f) is not None:
        return None
    said = [t.casefold() for t, whole in _answers(_tokens(f)) if whole]
    return (said[0], said[1]) if len(said) == 2 and said[0] != said[1] and now.strip().casefold() in said else None


def _beside(wb, vals, loc, words) -> list:
    """The rows above and below a check that answer with the same two words."""
    col, row = coordinate_from_string(loc[1])
    out = []
    for step in (1, -1):
        r = row + step
        while r > 0 and set(_words(wb, vals, (loc[0], f"{col}{r}")) or ()) == set(words):
            out.append((loc[0], f"{col}{r}"))
            r += step
    return out


class _Run:
    def __init__(self, wb, vals):
        from meshpool_harness.xl_eval import Calc
        self.wb, self.last, self.whole = wb, Calc(wb, vals), Calc(wb, vals, fresh=True)

    def say(self, loc, changes: dict, whole: bool = False):
        """The answer of one formula with some cells changed. whole: everything between them and the formula is worked out again."""
        from meshpool_harness.xl_eval import Unsupported, XlError
        calc = self.whole if whole else self.last
        calc.reset()
        for (sheet, cell), v in changes.items():
            calc.set(sheet, cell, v)
        try:
            got = calc.run(self.wb[loc[0]][loc[1]].value[1:], loc[0])
        except (Unsupported, XlError, RecursionError, TypeError, ValueError, KeyError, IndexError, OverflowError):
            return None
        return got.strip().casefold() if isinstance(got, str) else got


def _by_a_difference(run: _Run, vals, loc, words) -> str:
    """The word of a check that allows a small difference when the difference is none: with a huge one either way it says the other."""
    from engines.forge.validate_xlsx import _master_cells
    if not any(t.value.upper() == "ABS(" for t in _tokens(run.wb[loc[0]][loc[1]].value)):
        return ""
    for y in _master_cells(run.wb, loc, depth=9):
        if isinstance(vals[y[0]][y[1]].value, (int, float)):
            far = {run.say(loc, {y: HUGE}), run.say(loc, {y: -HUGE})}
            if len(far) == 1 and (bad := far.pop()) in words:
                return next(w for w in words if w != bad)
    return ""


def read(wb, vals, master, covered: set, judged: set) -> Said:
    found = {loc: w for loc in covered if (w := _words(wb, vals, loc))}
    mine = dict(found)
    for loc, w in list(found.items()):
        found.update({x: _words(wb, vals, x) for x in _beside(wb, vals, loc, w) if x not in judged and x != master})
    if not found:                                                   # a master that reads none of them: every check of its sheet
        found = {(s, c.coordinate): w for s in {loc[0] for loc in covered} | {master[0]} if s in wb.sheetnames for row in wb[s].iter_rows() for c in row
                 if (s, c.coordinate) not in judged and (s, c.coordinate) != master and (w := _words(wb, vals, (s, c.coordinate)))}
    words = {w for pair in found.values() for w in pair}
    if len(words) != 2:
        return Said(seen=set(found))
    run = _Run(wb, vals)
    now = lambda loc: vals[loc[0]][loc[1]].value  # noqa: E731
    other = {w: next(x for x in words if x != w) for w in words}
    formula = isinstance(wb[master[0]][master[1]].value, str) and wb[master[0]][master[1]].value.startswith("=")
    every = lambda w, but=(): run.say(master, {loc: other[w] if loc in but else w for loc in (mine or found)}, whole=True) if formula else None  # noqa: E731
    good = {w for loc, pair in found.items() if (w := _by_a_difference(run, vals, loc, pair))}
    note = ""
    if not good and len(mine) > 1:                                  # one row that fails is enough for a master: its good answer needs them all
        alone = [w for w in words if (all_ := every(w)) is not None and all(every(w, (loc,)) not in (all_, None) for loc in mine)]
        met = {pair[0] for pair in found.values()}
        if len(alone) == 1 and met == set(alone):
            good = set(alone)
        elif len(alone) == 1:
            note = (f"{master[0]}!{master[1]} says '{every(alone[0])}' only when every check says '{alone[0]}'; one that says '{other[alone[0]]}' is enough for "
                    f"'{every(other[alone[0]])}'. If '{other[alone[0]]}' means that a check holds, let the master look for the first one that does not.")
    if len(good) != 1:
        return Said(seen=set(found), note=note)
    ok = good.pop()
    holds, is_ = every(ok), now(master)
    is_ = is_.strip().casefold() if isinstance(is_, str) else is_
    return Said({loc: re.sub(r"\s+", " ", now(loc).strip().casefold()) == ok for loc in found}, None if holds is None else is_ == holds, set(found))
