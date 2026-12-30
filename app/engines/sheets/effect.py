"""What a finding does to the answer: the main results of a workbook as they are, and as they would be with the cell repaired.

The repair is made in the evaluator of shake.py (half a second for 50,000 formulas), not in the file. An effect is a promise about the person's
figures, so a result that can't be worked out here is never given a figure: the finding then says that its effect is not known, and why.

    outputs(book) -> [Cell]                      the main results of any workbook, at most 8
    attach(book, findings, machine)              adds "effect", "effect_why" and "weight" to each finding; several faults are weighed against each other
    together(book, findings) -> [effect] | None  every repair at once; combined() also says why, and which findings are not in it"""
from __future__ import annotations

import math
import time
from collections import defaultdict

from engines.sheets import words as W
from engines.sheets.graph import _RESULTS, Book, Cell, _far, _Parser, is_check, ref, walk
from engines.sheets.logic import show
from meshpool_harness.xl_eval import Unsupported, XlError

MOST = 8
LATE = "the model is too large to work this repair out in the time this test has"
SECONDS = 12.0                                    # for the repairs of one workbook, all findings together
_HEADLINE = frozenset(("npv", "irr", "moic", "per_share", "equity_value", "ev", "net_income", "fcf", "dscr", "discount", "eps"))
_HELPS = frozenset(("growth", "tax_rate", "days", "discount_factor", "fx", "weight", "da", "time", "elasticity", "base_rate", "shares"))


# ------------------------------------------------------------------------------------------------ the main results
def outputs(b: Book, m=None) -> list:
    """The cells a reader opens the workbook for, best first. The structure decides: what nothing else reads, what stands on a sheet that only takes
    from the others, how much of the model is behind it, the last period of a row. A name in any language adds to that and never decides alone."""
    from engines.sheets.shake import Machine
    if b.too_big or not b.formulas:
        return []
    m = m or Machine(b, work=False)
    checks = {s for s in b.sheets if W._has(s, W.CHECK)}
    heads = {h.cell.key for side in (b.head_rows, b.head_cols) for hs in side.values() for g in hs.values() for h in g.values() if h.cell is not None and h.period}
    high, read, front = _heights(b, m), _read(b, m, checks), _front(b, checks)
    top, named = max(high.values(), default=0) or 1, b.names.cells()
    lines: dict = defaultdict(list)
    some = [x for x in b.formulas if x.sheet not in checks and x.key not in heads and high.get(x.key) and (x.num or _failed(x))]
    last = _last(b)
    for x in [x for x in some if not front or x.sheet in front or x.key not in read] or some:
        spot = _line(b, x, last)
        if spot is None:
            continue
        lab, kind, head = b.named(x)
        main = bool(W.total(b.name(x)) or {kind, W.kind(b.name(x))} & (_RESULTS | _HEADLINE))
        words = f"{lab} {head.text}" if head is not None and not head.period else lab
        if W._has(words, W.CHECK) or W.limit(words) and x.link is not None:
            continue
        end, face = x.key not in read, x.sheet in front
        step = not (end or face or main and not front)
        score = 2.5 * face + 2.5 * end + 2.0 * high[x.key] / top + 0.5 * (x.key in named) + 2.0 * (kind in _HEADLINE) + (kind in _RESULTS) + W.total(words)
        score -= 1.5 * (kind in _HELPS) + 2.0 * (not lab) + 3.0 * (b.wb[x.sheet].sheet_state != "visible")
        lines[spot].append(((step, not (head is not None and head.case == "base"), -high[x.key], not end, x.c), (step, -score, b.sheets.index(x.sheet), x.r, x.c), x))
    firsts = [t[1:] for t in sorted((min(xs, key=lambda t: t[0]) for xs in lines.values()), key=lambda t: t[1])]
    out, left, had = [], [], set()
    for at, x in firsts:
        if out and at[0]:
            break                                                     # a step on the way counts only where there is nothing else
        if _listed(b, x):
            left.append(x)
            continue
        src = b.source(x).key                                         # a result and the link that shows it on the summary are one
        if src not in had and x.key not in had:
            had |= {src, x.key}
            out.append(x)
            if len(out) == MOST:
                break
    shown = {x.sheet for x in out}
    for sh in [s for s in b.sheets if s in front and s not in shown]:  # a sheet that is one table of results: its middle row stands for it
        rows = sorted((x for x in left if x.sheet == sh), key=lambda x: x.r)
        if rows and len(out) < MOST:
            out.append(rows[len(rows) // 2])
    return out or left[:MOST]


def _heights(b: Book, m) -> dict:
    """{formula: how many steps of the model are behind it}. A plain link is no step; a link to a typed figure has none."""
    out: dict = {}
    for k in m.at or [x.key for x in b.formulas]:
        x = b.cells[k]
        most = max((out.get(q, 0) for q in m.behind.get(k, ())), default=0)
        out[k] = most if x.link is not None else most + bool(x.refs)
    return out


def _read(b: Book, m, checks: set) -> set:
    """The formulas that another formula works with. A check that looks at a result, and a link that shows it, leave it a result."""
    out, lines = set(), set()
    for k, qs in m.behind.items():
        x = b.cells[k]
        if x.sheet in checks or is_check(x):
            continue
        out.update(qs)
        for q in qs:
            for t, ln, i in b.place.get(q, ()):
                if t.of == "period" and (q[0] != x.sheet or i == (x.r if t.down else x.c)):     # a balance that opens the next period stays a result
                    lines.add(id(ln))
    # a total that skips a line in one year leaves that year unread, and the line is still a step on the way
    return out | {y.key for t in b.tables for ln in t.lines if id(ln) in lines for y in ln.cells.values()}


def _front(b: Book, checks: set) -> set:
    """The sheets that take figures from the others and give none back."""
    takes, gives = set(), set()
    for x in b.formulas:
        for n in x.refs:
            if n[1] != x.sheet and x.sheet not in checks:
                takes.add(x.sheet)
                gives.add(n[1])
    return takes - gives


def _failed(x: Cell) -> bool:
    return isinstance(x.v, str) and x.v.startswith("#")


def _last(b: Book) -> dict:
    """{a line along time: where its last period stands}."""
    out = {}
    for t in b.tables:
        if t.of == "period":
            when = {j: h.period[1] for j, h in t.heads.items() if h.period}
            for ln in t.lines:
                out[id(ln)] = max((j for j, y in ln.cells.items() if y.f and j in when), key=when.get, default=None)
    return out


def _line(b: Book, x: Cell, last: dict):
    """The line a cell stands for, or None when a later period of it does. Columns that name measures (balance, interest, loss) are lines of
    their own; columns that name options or cases are one."""
    for t, ln, i in b.place.get(x.key, ()):
        at, head = (x.sheet, t.down, ln.i), t.heads[i]
        if head.period and t.of == "period":
            return at if last.get(id(ln), i) == i else None
        return at if head.case or W.kind(head.text) in ("", "value") else (*at, W.kind(head.text))
    return x.sheet, False, x.r


def _others(b: Book, x: Cell) -> list:
    """The other cells of the line that a result stands for: its earlier periods, the other cases or options, the rest of its table."""
    if _listed(b, x):
        near = [b.by_sheet[x.sheet].get(r, {}).values() for r in range(max(1, x.r - 20), x.r + 21)]
        return [y for row in near for y in row if y.f and y.key != x.key and y.sheet == x.sheet and _listed(b, y)][:120]
    for t, ln, i in b.place.get(x.key, ()):
        mine = _line(b, x, {})
        return [y for j, y in sorted(ln.cells.items(), reverse=True) if j != i and y.f and (t.heads[j].period if t.heads[i].period else _line(b, y, {}) == mine)][:120]
    return []


def _listed(b: Book, x: Cell) -> bool:
    """A row of a list (a loan of a book, a month of a year) or of a grid: every formula in it works on its own row and stands above or below too."""
    own = [y for c, y in b.by_sheet[x.sheet][x.r].items() if y.c == c and y.r == x.r and y.tree is not None]
    for y in own[:40]:
        if y.link is not None or not any(n[1] == y.sheet and n[2] <= y.r <= n[4] for n in y.refs):
            return False
        mine = _far(y)
        if not any(z is not None and z.tree is not None and _far(z) == mine for z in (b.cells.get((y.sheet, y.r + d, y.c)) for d in (-1, 1))):
            return False
    return bool(own)


# ------------------------------------------------------------------------------------------------ the repair
def _key(b: Book, cell: str) -> tuple | None:
    """(sheet, row, column) of 'Model!D2' or "'Cash flow'!D2"."""
    sheet, _, at = str(cell).rpartition("!")
    if sheet[:1] == sheet[-1:] == "'" and len(sheet) > 1:
        sheet = sheet[1:-1].replace("''", "'")
    try:
        n = ref(at, sheet)
    except (ValueError, IndexError):
        return None
    return (sheet, n[2], n[3]) if sheet in b.by_sheet and at and not n[7] and n[2] < 1_048_576 and n[3] else None


def _new_cell(b: Book, fix: dict) -> tuple:
    """(the cell as it would be, "") or (None, why it can't be read)."""
    key = _key(b, fix.get("cell") or "")
    if key is None:
        return None, "the cell to repair is not in the workbook"
    old, f = b.cells.get(key), fix.get("formula")
    x = Cell(*key, f if f is not None else fix.get("value"), None if f is not None else fix.get("value"), old.fmt if old is not None else "General")
    if f is not None and x.f is None or f is None and x.f is not None or f is None and "value" not in fix:
        return None, "the repair is not a formula or a value"
    if x.f:
        try:
            x.tree = _Parser(x.f[1:], x.sheet, b.names, (x.r, x.c)).whole()
        except (Unsupported, RecursionError, ValueError, IndexError):
            return None, f"the repair of {x.where} can't be worked out here"
        x.refs = tuple(b._clip(n) for n in walk(x.tree) if n[0] == "r")
        gone = next((n[1] for n in x.refs if n[1] not in b.by_sheet), None)
        if gone is not None:
            return None, f"the repair of {x.where} names the sheet '{gone}', which is not in the workbook"
    return x, ""


def _label(b: Book, x: Cell) -> str:
    """'Net 2027', 'EBITDA, 2028', 'Total, Expected loss': the name of the line, and the heading where the line has several figures."""
    lab, _, head = b.named(x)
    one = next((sum(y.num for y in ln.cells.values()) < 2 for _, ln, _ in b.place.get(x.key, ())), sum(bool(y.f) for y in b.by_sheet[x.sheet][x.r].values()) < 2)
    h = head.text if head is not None and not one and head.text not in lab and W.kind(head.text) != "value" and not W.unit(head.text) else ""
    return (f"{lab[:60].rstrip()}, {h[:30].rstrip()}" if lab and h else lab[:60].rstrip()) or x.where


def _figure(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _scene(b: Book, m, why: str) -> dict:
    """What every repair of a workbook is measured on: the main results, each with the rest of its line, and the cells that answer yes or no."""
    why = why or (f"the model could not be worked out here: {m.why}" if m.why else "")
    lines = [] if why else [(x, _others(b, x)) for x in outputs(b, m)]
    if not why and not lines:
        why = "the workbook has no result that could be told from its other figures"
    says = [] if why else [x for x in b.formulas if isinstance(x.v, (str, bool)) and is_check(x)][:200]
    return {"why": why, "lines": lines, "says": says, "wanted": [y.key for y in (*says, *(y for x, ys in lines for y in (x, *ys)))]}


def _moved(b: Book, m, new: dict, scene: dict) -> tuple:
    """(effect, why it is not known or what its figures don't say, weight) of the cells in `new`. A result that stands for a line shows another
    period or case of it when the repair moves that one alone. A result that can't be worked out is named with the reason; when no other result
    moves the effect is not known, for nobody can say then that the repair changes nothing."""
    try:
        got, lost = m.repair(new, scene["wanted"])
    except TimeoutError:
        return None, LATE, 0.0

    def pair(x) -> tuple:
        now, then = m.v.get(x.key), got[x.key]
        a, c = _figure(now), _figure(then)
        same = _text(now) == _text(then) if a is None or c is None else math.isclose(a, c, rel_tol=1e-9, abs_tol=1e-9)
        return now, then, a, c, same
    out, more, dark, weight = [], [], [], 0.0
    for x, ys in scene["lines"]:
        if x.key not in lost and pair(x)[4]:
            other = [(abs(p[3] - p[2]) / (abs(p[2]) or 1.0), k, y) for k, y in enumerate(ys) if y.key in got for p in [pair(y)] if None not in p[2:4] and not p[4]]
            x = max(other)[2] if other else next((y for y in ys if y.key in lost), x)
        if x.key in lost:
            dark.append(f"{_label(b, x)} ({x.where}) can't be worked out with the repair: {lost[x.key]}")
            continue
        now, then, a, c, same = pair(x)
        if a is None or c is None:
            more.append(f"{_label(b, x)} ({x.where}) shows {_text(now)} today and {_text(then)} with the repair")
        else:
            out.append({"cell": x.where, "label": _label(b, x), "now": a, "fixed": a if same else c})
        if not same:                                                   # a result that is nothing or an error on one side has changed as a whole
            weight = max(weight, min(abs(c - a) / abs(a), 1e12) if a and c is not None else 1.0)
    for x in scene["says"]:
        if x.key in got and _text(got[x.key]) != _text(m.v[x.key]):
            more.append(f"{_label(b, x)} ({x.where}) says {_text(m.v[x.key])} today and {_text(got[x.key])} with the repair")
    if dark and not weight:
        return None, dark[0], 0.0
    return out or None, "; ".join((dark[:2] + more)[:3]), weight


def _text(v) -> str:
    return v.code if isinstance(v, XlError) else "nothing" if v is None else str(v).upper() if isinstance(v, bool) else show(v)


def _one(b: Book, m, fix: dict, scene: dict) -> tuple:
    x, no = _new_cell(b, fix)
    return _moved(b, m, {x.key: x}, scene) if x is not None else (None, no, 0.0)


def _safe(work, other):
    """What `work` gives. A repair that stumbles costs its own effect, never the finding."""
    try:
        return work()
    except Exception as e:  # noqa: BLE001 - see above
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "sheets.effect")
        return other(f"working the repair out stopped with an error ({type(e).__name__})")


def attach(b: Book, found: list, m, why: str = "", seconds: float = SECONDS) -> None:
    """Writes "effect", "effect_why" and "weight" into each finding. `why`: a reason that no effect of this workbook can be known."""
    scene, had = _safe(lambda: _scene(b, m, why), lambda no: {"why": no}), {}
    m.end = time.monotonic() + seconds
    for f in sorted(found, key=lambda f: f.get("level", "fault") != "fault"):      # when the time runs out, what is proved has had its turn
        fix = f.setdefault("fix", None)
        if scene["why"] or not fix:
            f.update(effect=None, effect_why=scene["why"] or "it is not known what belongs in the cell, so the effect isn't known either", weight=0.0)
            continue
        at = (str(fix.get("cell")), str(fix.get("formula")), repr(fix.get("value")))
        if at not in had:
            had[at] = _safe(lambda fix=fix: _one(b, m, fix, scene), lambda no: (None, no, 0.0))
        effect, no, weight = had[at]
        f.update(effect=[dict(e) for e in effect] if effect is not None else None, effect_why=no, weight=weight)
    if not scene["why"]:
        _safe(lambda: _among(b, m, found, scene), lambda no: None)


MANY = 40                                         # faults that are weighed against each other


def _among(b: Book, m, found: list, scene: dict) -> None:
    """Several faults in one workbook hide each other: 10 typed for 10% moves nothing while the year after it is typed over, or skipped by its
    total. So each is weighed by how wrong the results would be if it alone were left, and one that is hidden today says what it does then."""
    new, of = {}, defaultdict(list)
    for f in found:
        x = _new_cell(b, f["fix"])[0] if f.get("level", "fault") == "fault" and f.get("fix") and f["effect"] is not None else None
        if x is not None and new.setdefault(x.key, x) is not None:
            of[x.key].append(f)
    if not 2 <= len(new) <= MANY:
        return
    wanted, got = [y.key for x, ys in scene["lines"] for y in (x, *ys)], {}
    try:
        right = m.repair(new, wanted)[0]
        for k in new:
            got[k] = m.repair({q: x for q, x in new.items() if q != k}, wanted)[0]
    except TimeoutError:
        return                                                        # all of them by one measure, or none

    def off(x, left) -> tuple:
        a, c = _figure(left.get(x.key)), _figure(right.get(x.key))
        return (0.0 if a is None or c is None or math.isclose(a, c, rel_tol=1e-9, abs_tol=1e-9) else min(abs(a - c) / abs(c), 1e12) if c else 1.0), x, a, c
    for k, left in got.items():
        most = [one if one[0] else max((off(y, left) for y in ys), key=lambda t: t[0], default=one) for x, ys in scene["lines"] for one in [off(x, left)]]
        weight, x, a, c = max(most, key=lambda t: t[0], default=(0.0, None, None, None))
        for f in of[k]:
            if weight and not f["weight"]:
                more = f"another slip hides it today: once the others are repaired, this one alone still puts {_label(b, x)} ({x.where}) at {show(a)} instead of {show(c)}"
                f["effect_why"] = "; ".join(t for t in (more, f["effect_why"]) if t)
            f["weight"] = weight


def combined(b: Book, found: list, m=None, why: str = "") -> dict:
    """{"effect", "why", "weight", "without"}: every repair made at once. The sum of the single effects is not this: two slips in one chain hide
    or strengthen each other. "without": the findings whose repair isn't known. Of two repairs of one cell the first fault counts. `why` as in attach()."""
    from engines.sheets.shake import Machine
    m = m or Machine(b)
    new, without, scene = {}, [], _scene(b, m, why)
    for f in sorted(found, key=lambda f: f.get("level", "fault") != "fault"):
        x, _ = _new_cell(b, f["fix"]) if f.get("fix") else (None, "")
        if x is None:
            without.append(f)
        else:
            new.setdefault(x.key, x)
    m.end = time.monotonic() + SECONDS
    effect, no, weight = (None, scene["why"] or "none of the repairs is known", 0.0) if scene["why"] or not new else _moved(b, m, new, scene)
    return {"effect": effect, "why": no, "weight": weight, "without": without}


def together(b: Book, found: list, m=None) -> list | None:
    """The effect of all repairs made at once, in the form of a finding's "effect"; None when it isn't known (combined() says why)."""
    return combined(b, found, m)["effect"]


__all__ = ["attach", "combined", "outputs", "together"]
