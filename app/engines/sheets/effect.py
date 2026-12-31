"""What a finding does to the answer: the main results of a workbook as they are, and as they would be with the cell repaired.

The repair is made in the evaluator of shake.py (half a second for 50,000 formulas), not in the file. An effect is a promise about the person's
figures, so a result that can't be worked out here is never given a figure: the finding then says that its effect is not known, and why.

    outputs(book) -> [Cell]                      the main results of any workbook, at most 8
    attach(book, findings, machine)              adds "effect", "effect_why" and "weight" to each finding; several faults are weighed against each other
    together(book, findings) -> [effect] | None  every repair at once; combined() also says why, and which findings are not in it
    drivers(book, machine) -> Drivers            what the answer rests on: each input moved a tenth, each choice set to its other options"""
from __future__ import annotations

import datetime as _dt
import math
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field

from engines.sheets import words as W
from engines.sheets.graph import _RESULTS, Book, Cell, _far, _Parser, is_check, letters, ref, walk
from engines.sheets.logic import show
from meshpool_harness.xl_eval import Unsupported, XlError

MOST = 8
LATE = "the model is too large to work this repair out in the time this test has"
SECONDS = 12.0                                    # for the repairs of one workbook, all findings together
SENTENCE = 80            # a heading longer than this is prose that happens to stand above a column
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
    plain = not front - checks or front >= {x.sheet for x in b.formulas} - checks     # no sheet of results apart: what nothing reads is what the file is for
    own: dict = defaultdict(set)                                      # the sheets that read a formula
    for k, qs in m.behind.items():
        for q in qs:
            if k[0] not in checks:
                own[q].add(k[0])
    into: dict = defaultdict(set)                                     # what a figure is turned into: profit into profit per share
    for k, qs in m.behind.items():
        for q in qs:
            into[q].add(k)
    lines: dict = defaultdict(list)
    some = [x for x in b.formulas if x.sheet not in checks and x.key not in heads and high.get(x.key) and (x.num or _failed(x))]
    last = _last(b)
    for x in [x for x in some if not front or x.sheet in front or x.key not in read] or some:
        spot = _line(b, x, last)
        if spot is None:
            continue
        lab, kind, head = _named(b, x)
        main = bool(W.total(b.name(x)) or {kind, W.kind(b.name(x))} & (_RESULTS | _HEADLINE))
        words = f"{lab} {head.text}" if head is not None and not head.period else lab
        if W._has(words, W.CHECK) or W.limit(words) and x.link is not None:
            continue
        face = x.sheet in front
        end = x.key not in read or face and kind in _HEADLINE and own.get(x.key) == {x.sheet}      # the value above, the upside to the price below it
        whole = (plain or face) and _whole(b, x)                       # beside a sheet of results, a check of the IRR on the working sheet does not lead
        step = not (end or face or whole or main and not front)
        score = 2.5 * face + (2.5 if x.key not in read or not plain else 1.0) * end + 2.0 * high[x.key] / top + 0.5 * (x.key in named) + 2.0 * (kind in _HEADLINE) + (kind in _RESULTS) + W.total(words) + 3.0 * whole + 1.5 * (plain and x.key not in read)
        score -= 3.0 * (x.num and kind in W.RATIOS and b.is_aim(x.v, kind))      # debt sized to a DSCR of 1.3x gives 1.3x back
        score -= 2.0 * (kind in _HEADLINE and any(b.kind(b.cells[k]) in ("eps", "per_share") for k in into[x.key] if k[0] == x.sheet and k in b.cells))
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


def _whole(b: Book, x: Cell) -> bool:
    """Whether a cell stands alone and takes in a run of periods: the value of all the years, under their row."""
    for n in x.refs:
        if n[0] != "r" or not n[7] or (n[2] == n[4]) == (n[3] == n[5]):
            continue
        across = n[2] == n[4]
        ends = [b.place.get(k, ()) for k in ((n[1], n[2], n[3]), (n[1], n[4], n[5]))]
        beside = [b.cells.get((x.sheet, x.r, x.c + d) if across else (x.sheet, x.r + d, x.c)) for d in (-1, 1)]
        if all(any(t.of == "period" and t.down != across for t, _, _ in at) for at in ends) and not any(y is not None and y.f for y in beside):
            return True
    return False


def _named(b: Book, x: Cell) -> tuple:
    """(name, kind, heading) of a possible result. What stands before the comma says what a figure is ("Value per share, Gordon growth"), a quotient
    in brackets says how it is made. A heading names a figure for itself only where it is the one of its column: under "Value per share, input low"
    every row of a sensitivity table is one more try. A sentence above a column is no heading."""
    lab, kind, head = b.named(x)
    row = b.label(x)
    if head is not None and not head.period and not head.case and kind != W.kind(row):
        near = [b.cells.get((x.sheet, x.r + d, x.c)) for d in (-1, 1)]
        if len(head.text) > SENTENCE or any(y is not None and y.f and y.num and b.named(y)[1] == kind and not W.total(b.name(y)) for y in near) and not W.total(b.name(x)):
            lab, kind, head = row, W.kind(row), head if len(head.text) <= SENTENCE else None
    said = re.sub(r"\([^()]*/[^()]*\)", " ", lab)
    return lab, W.kind(re.split(r"[,،:(]", said)[0]) or (kind if said == lab else W.kind(said)), head


def _heights(b: Book, m) -> dict:
    """{formula: how many steps of the model are behind it}. A plain link is no step; a link to a typed figure has none."""
    out: dict = {}
    for k in m.at or [x.key for x in b.formulas]:
        x = b.cells[k]
        most = max((out.get(q, 0) for q in m.behind.get(k, ())), default=0)
        out[k] = most if x.link is not None else most + bool(x.refs)
    return out


def _read(b: Book, m, checks: set) -> set:
    """The formulas that another formula works with. A check that looks at a result, a link that shows it and a sentence that tells it leave it a result."""
    out, lines = set(), set()
    for k, qs in m.behind.items():
        x = b.cells[k]
        if x.sheet in checks or is_check(x) or _tells(b, x):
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
        for n in () if _tells(b, x) else x.refs:
            if n[1] != x.sheet and x.sheet not in checks:
                takes.add(x.sheet)
                gives.add(n[1])
    return takes - gives


def _tells(b: Book, x: Cell) -> bool:
    """A formula that gives words and that nothing works with: "Profit is 1,200", "These figures fit the workbook"."""
    return isinstance(x.v, str) and x.link is None and not _failed(x) and not b.is_read(x.key)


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
    if head is not None and head.case and W.period(lab):
        return ", ".join(t[:60].rstrip() for t in b.said(x) if t)      # "EBITDA margin, Base, 2026"
    if head is not None and len(head.text) > SENTENCE:
        lab, head = b.label(x) or lab, None
    one = next((sum(y.num for y in ln.cells.values()) < 2 for _, ln, _ in b.place.get(x.key, ())), sum(bool(y.f) for y in b.by_sheet[x.sheet][x.r].values()) < 2)
    h = head.text if head is not None and not one and head.text not in lab and W.kind(head.text) != "value" and not W.unit(head.text) else ""
    return (f"{lab[:60].rstrip()}, {h[:30].rstrip()}" if lab and h else lab[:60].rstrip()) or _word(b, x) or x.where


def apart(b: Book, named: dict) -> dict:
    """{cell: its name}, those that several cells share told apart by what the sheet says of each: other words of its row ("Adverts, Paid social, Share
    counted"), the heading over it, the line over its block, its sheet, and where none of these does, the cell itself."""
    same, out = defaultdict(list), dict(named)
    for k, name in named.items():
        same[name.casefold()].append(k)
    for ks in same.values():
        if len(ks) < 2:
            continue
        words = {k: {c: t for c, t in b._line(k[0], k[1])[0] if c != k[2] and not W.unit(t)} for k in ks}
        heads = {k: h.text if (h := b.header(*k)) is not None else "" for k in ks}
        ways = [({k: words[k].get(c, "") for k in ks}, False) for c in sorted({c for w in words.values() for c in w})]
        ways += [(heads, True), ({k: _over(b, k) for k in ks}, False), ({k: k[0] for k in ks}, False)]
        told = next((w for w in ways if all(w[0].values()) and len({t.casefold() for t in w[0].values()}) == len(ks)), None)
        for k in ks:
            out[k] = f"{named[k]} ({letters(k[2])}{k[1]})" if told is None else f"{named[k]}, {told[0][k][:60]}" if told[1] else f"{told[0][k][:60]}, {named[k]}"
    return out


def _over(b: Book, k: tuple) -> str:
    """The line over the block a cell stands in: words that have their row to themselves."""
    for r in range(k[1] - 1, max(0, k[1] - 40), -1):
        ys = list({id(y): y for y in b.by_sheet[k[0]].get(r, {}).values() if y.v is not None or y.f}.values())
        if len(ys) == 1 and (t := b._text(ys[0])):
            return t
    return ""


def _word(b: Book, x: Cell) -> str:
    """A row called "Units" or "Hours": the word is a unit elsewhere, and here it is the only name there is."""
    return b.row_name(*x.key)[1]


def _figure(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _scene(b: Book, m, why: str) -> dict:
    """What every repair of a workbook is measured on: the main results, each with the rest of its line, and the cells that answer yes or no."""
    why = why or (f"the model could not be worked out here: {m.why}" if m.why else "")
    lines = [] if why else [(x, _others(b, x)) for x in outputs(b, m)]
    if not why and not lines:
        why = "the workbook has no result that could be told from its other figures"
    says = [] if why else [x for x in b.formulas if isinstance(x.v, (str, bool)) and is_check(x)][:200]
    first = next((x for x, _ in lines if _figure(x.v)), lines[0][0] if lines else None)      # the one excel_map calls the answer (drivers)
    return {"why": why, "lines": lines, "says": says, "answer": first, "wanted": [y.key for y in (*says, *(y for x, ys in lines for y in (x, *ys)))]}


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
        if a is not None and c is not None and abs(c) <= 1e-9 * min(max(abs(a), 1.0), 1e3):
            c = 0.0                                                    # 4.4e-16 is what is left of a difference between two equal sums
        same = _text(now) == _text(then) if a is None or c is None else math.isclose(a, c, rel_tol=1e-9, abs_tol=1e-9)
        return now, then, a, c, same
    out, more, dark, weight = [], [], [], 0.0
    for x, ys in scene["lines"]:
        main = x is scene.get("answer")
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
            out.append({"cell": x.where, "label": _label(b, x), "now": a, "fixed": a if same else c, **({"pct": True} if "%" in str(x.fmt or "") else {}), **({"main": True} if main else {})})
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


def _in_a_circle(b: Book, x, m) -> bool:
    """Whether the new formula of a cell reads that cell again, through any number of others. The branch that a switch leaves alone isn't read."""
    def reads(y) -> list:
        now = m._read_now(y)
        return [z.key for z in (b.reads(y) if now is None else [z for n in now for z in b.inside(n)])]
    todo, seen = reads(x), set()
    while todo and len(seen) < 20_000:
        k = todo.pop()
        if k == x.key:
            return True
        if k not in seen:
            seen.add(k)
            y = b.cells.get(k)
            todo += reads(y) if y is not None and y.tree is not None else []
    return False


def veto(b: Book, found: list, m) -> list:
    """The findings whose repair can stand. One that would read its own cell is no repair, so what led to it is no finding. One that breaks a check of the
    file which holds today is told as a question, without the repair: the file itself says that the figure fits."""
    from engines.sheets.shake import is_gap, verdict

    def holds(x, v) -> bool:
        if is_check(x):
            return verdict(v) is True
        return isinstance(v, (int, float)) and abs(v) <= max(0.011, 1e-6 * max((abs(y.v) for y in b.reads(x) if y.num), default=0))
    checks = {x.key: x for x in b.formulas if x.tree is not None and (is_check(x) and (W._has(b.name(x), W.CHECK) or W._has(x.sheet, W.CHECK)) or is_gap(b, x)) and holds(x, x.v)}
    out = []
    for f in found:
        fix = f.get("fix")
        x = _new_cell(b, fix)[0] if fix and f["rule"] not in ("circular", "circle") else None
        if x is None:
            out.append(f)
            continue
        if x.tree is not None and _in_a_circle(b, x, m):
            continue
        broken = None
        if checks and not m.why:
            then, _ = m.repair({x.key: x}, list(checks))
            broken = next((checks[k] for k, v in then.items() if v != checks[k].v and not holds(checks[k], v)), None)
        if broken is None or broken.key == x.key:
            out.append(f)
        elif f.get("level", "fault") == "fault":
            f.update(level="question", fix=None, message=f"{f['message'].split('. ' + f['should'])[0]}. Worked out the other way, the check in {broken.where} would no longer hold. Say which of the two is meant.", should="Say which of the two is meant")
            out.append(f)
    return out


def attach(b: Book, found: list, m, why: str = "", seconds: float = SECONDS) -> None:
    """Writes "effect", "effect_why" and "weight" into each finding. `why`: a reason that no effect of this workbook can be known."""
    scene, had = _safe(lambda: _scene(b, m, why), lambda no: {"why": no}), {}
    m.end = time.monotonic() + seconds
    for f in sorted(found, key=lambda f: f.get("level", "fault") != "fault"):      # when the time runs out, what is proved has had its turn
        fix = f.setdefault("fix", None)
        if scene["why"] or not fix:
            f.update(effect=None, effect_why=f.get("stake") or scene["why"] or "it is not known what belongs in the cell, so the effect isn't known either", weight=0.0)
            continue
        at = (str(fix.get("cell")), str(fix.get("formula")), repr(fix.get("value")))
        if at not in had:
            had[at] = _safe(lambda fix=fix: _one(b, m, fix, scene), lambda no: (None, no, 0.0))
        effect, no, weight = had[at]
        f.update(effect=[dict(e) for e in effect] if effect is not None else None, effect_why=no, weight=weight)
    if not scene["why"]:
        _safe(lambda: _among(b, m, found, scene), lambda no: None)


def of_a_circle(b: Book, f: dict, m) -> None:
    """The effect of the repair that opens a circle. The evaluator can't work through a circle, so a repaired copy is recalculated by LibreOffice."""
    import tempfile
    from pathlib import Path

    from openpyxl import load_workbook

    from engines.sheets import qa

    def work() -> tuple:
        key = _key(b, f["fix"]["cell"])
        wb = load_workbook(b.file)
        wb[key[0]].cell(key[1], key[2]).value = f["fix"].get("formula", f["fix"].get("value"))
        with tempfile.TemporaryDirectory(prefix="meshpool-circle-") as d:
            q = Path(d) / "repaired.xlsx"
            wb.save(q)
            vals, no = qa.values_or_why(str(q))
        if vals is None:
            return f"the repaired figures could not be recalculated: {no}", 0.0
        said = []
        for x in outputs(b, m)[:3]:
            v = vals[x.sheet].cell(x.r, x.c).value
            if _text(v) != _text(x.v) and not (isinstance(v, str) and v.startswith("#")):
                said.append(f"{_label(b, x)} ({x.where}) shows {show(x.v, x)} today and {show(v, x)} with the repair")
        return "; ".join(said) or "the main results stay as they are today", 1.0 if said else 0.0
    no, weight = _safe(work, lambda why: (why, 0.0))
    f.update(effect=None, effect_why=no, weight=weight)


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
    where = {y.where: _figure(right.get(y.key)) for x, ys in scene["lines"] for y in (x, *ys)}
    for f in found:                                                   # a margin of 90,000%, because another slip is still there, says nothing of this repair
        for e in f["effect"] or ():
            r = where.get(e["cell"])
            if r and e["now"] != e["fixed"] and f.get("level", "fault") == "fault" and not 0.1 <= abs(e["fixed"] / r) <= 10:
                e["blown"] = True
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


# ------------------------------------------------------------------------------------------------ what the answer rests on
LIST = 40                                         # typed figures in one column that are rows of a list, and move together
_CONSTANTS = frozenset((1, 12, 52, 100, 360, 365, 366, 1000, 1_000_000))
_CHOSEN = re.compile(r"(?i)days (?:in|per) (?:a |the )?year|months (?:in|per) (?:a |the )?year|convention|rounding|tolerance|scenario|scénario|\bcase\b|switch|toggle|سيناريو|الحالة المختارة")


@dataclass
class Driver:
    cells: list                                   # one input, or the figures of a line or a list that belong together
    label: str
    now: object                                   # of the first cell that is not nothing
    tried: object
    result: Cell | None = None                    # the main result that it moves; None: none of them
    then: object = None                           # what that result is with it
    share: float = 0.0                            # how much of itself the result moves by, with its sign
    weight: float = 0.0                           # the same for a move of a tenth: inputs are compared by it


WHY = {"out": "once moved, it falls in no period of the model", "error": "the result is then no figure", "divisor": "the model only divides by it, as by a unit or a count"}


@dataclass
class Drivers:
    answer: Cell | None = None
    outputs: list = field(default_factory=list)
    inputs: list = field(default_factory=list)    # [Driver], what moves the answer most first
    choices: list = field(default_factory=list)   # [(Cell, label, [Driver for each other option])]
    still: list = field(default_factory=list)     # [Driver] that move none of the main results
    unknown: list = field(default_factory=list)   # [(label, Cell, why)]
    aside: list = field(default_factory=list)     # [(why, Driver)]: what it does to a result is no measure of it, see WHY
    left: int = 0                                 # inputs the time ran out for
    why: str = ""                                 # why nothing was moved


def drivers(b: Book, m, seconds: float = SECONDS, answer: Cell | None = None) -> Drivers:
    """Every typed input behind the main results moved by a tenth (a count by one, a date by a month, a rate of nothing by a point), and every
    choice (the case that runs) set to its other options. The figures of one line over time, and the rows of a list, move together. `answer`: the one result to look at."""
    out = Drivers(outputs=[answer] if answer is not None else outputs(b, m))
    out.answer = next((x for x in out.outputs if _figure(x.v)), None) or next((x for x in out.outputs if x.num), None)
    if m.why or out.answer is None:
        out.why = f"the model could not be worked out here: {m.why}" if m.why else "the workbook has no result with a figure that could be told from its other figures"
        return out
    main = sorted([out.answer] + [x for x in out.outputs if x is not out.answer], key=lambda x: not x.v)      # a difference that is nothing comes last
    out.answer = main[0]
    wanted = [x.key for x in main]
    behind = m._lead(frozenset(wanted))
    m.end = time.monotonic() + seconds
    picks, rest = _choices(b, m, behind)
    try:
        for x, options in picks:
            tried = [_try(b, m, [x], x.v, v, main, wanted, out) for v in options]
            if any(d is not None and d.result is not None for d in tried):
                out.choices.append((x, _label(b, x), [d for d in tried if d is not None]))
        groups = _bundles(b, m, behind, {x.key for x, _ in picks} | rest)
        out.left = len(groups)
        for xs in groups:
            x = next((x for x in xs if x.v), xs[0])
            now, way = x.v, _way(b, m, xs)
            d = _try(b, m, xs, now, _nudged(x, way), main, wanted, out, way)
            out.left -= 1
            if d is not None and (why := _no_measure(b, m, d)):
                out.aside.append((why, d))
            elif d is not None:
                (out.inputs if d.result is not None else out.still).append(d)
    except TimeoutError:
        pass
    out.answer = next((x for x in main if any(d.result is x for d in out.inputs)), out.answer)      # weights that add up to 1 are nobody's answer
    name_them(b, out)
    out.inputs.sort(key=lambda d: (d.result is not out.answer, not d.now, -d.weight))      # a tenth of nothing is nothing: those come last
    return out


def name_them(b: Book, out: Drivers, more: tuple = ()) -> dict:
    """Gives every input of the list a name that no other one has, and those in `more` with them: {cell: its name}."""
    ds = [*out.inputs, *out.still, *(d for _, d in out.aside), *(d for _, _, tried in out.choices for d in tried)]
    names = apart(b, {**{x.key: _label(b, x) for x in (*(x for x, _, _ in out.choices), *(x for _, x, _ in out.unknown), *more)}, **{d.cells[0].key: _called(b, d.cells) for d in ds}})
    for d in ds:
        d.label = names[d.cells[0].key]
    out.choices = [(x, names[x.key], tried) for x, _, tried in out.choices]
    out.unknown = [(names[x.key], x, why) for _, x, why in out.unknown]
    return names


def _nudged(x: Cell, way: float = 1.1):
    """The value a tenth further (way 1.1) or a tenth less (0.9). Of a year typed as a number the next one (way 0)."""
    v = x.v
    if isinstance(v, _dt.time):
        return v
    if isinstance(v, (_dt.date, _dt.datetime)):
        return v + _dt.timedelta(days=30)
    if v == 0:
        return 0.01 if "%" in str(x.fmt or "") else 1
    if not way:
        return v + 1
    if isinstance(v, int) and 1 < abs(v) <= 20 and "%" not in str(x.fmt or ""):
        return v + (1 if v > 0 else -1)
    return float(f"{v * way:.12g}")


def _way(b: Book, m, xs: list) -> float:
    """How these inputs are moved: a tenth more, a tenth less where that would take a share over the whole, 0 for a year."""
    return 0.0 if len(xs) == 1 and _a_year(b, m, xs[0]) else 0.9 if any(x.num and x.v * 1.1 > 1 and is_share(b, m, x) for x in xs) else 1.1


def is_share(b: Book, m, x: Cell) -> bool:
    """A part of a whole, which has its end at 100%: written as a percentage of at most that, or a figure whose rest up to 1 a formula works with."""
    if not x.num or not 0 <= x.v <= 1:
        return False
    return "%" in str(x.fmt or "") or any(n[0] == "o" and n[1] == "-" and n[2][0] == "n" and n[2][1] == 1 and _is(n[3], x.key) for u in _direct(b, m, x) for n in walk(u.tree))


def _direct(b: Book, m, x: Cell) -> list:
    return [b.cells[u] for u in list(m.direct.get(x.key, ()))[:200] if b.cells[u].tree is not None]


def _is(n: tuple, k: tuple) -> bool:
    return n[0] == "r" and n[1:4] == k and n[2:4] == n[4:6]


def _a_year(b: Book, m, x: Cell) -> bool:
    """2028 typed as a number: a formula sets it against a year of the model's own headings, or against the year of a date."""
    def year(v) -> bool:
        return isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer() and 1900 <= v <= 2100

    def of_time(n) -> bool:
        if n[0] == "f":
            return n[1] == "YEAR"
        z = b.cells.get(n[1:4]) if n[0] == "r" and n[2:4] == n[4:6] else None
        return z is not None and year(z.v) and any((h := hs.get(i)) is not None and h.period for hs, i in ((b.head_rows[z.sheet].get(z.r, {}), z.c), (b.head_cols[z.sheet].get(z.c, {}), z.r)))
    return year(x.v) and any(n[0] == "o" and n[1] in ("=", "<>", "<", ">", "<=", ">=", "-") and (_is(n[2], x.key) and of_time(n[3]) or _is(n[3], x.key) and of_time(n[2])) for u in _direct(b, m, x) for n in walk(u.tree))


_UNITS = frozenset((12, 24, 52, 60, 100, 360, 365, 366, 1000, 3600, 8760, 1_000_000, 1_000_000_000))


def _no_measure(b: Book, m, d: Driver) -> str:
    """Why the move of an input says nothing of its weight (a key of WHY), or "". Each is proved from the workbook: the line that an event stands in
    holds nothing any more, the result is an error, or every formula divides by the input, and it is a number of units in another or the whole
    result is so much smaller."""
    x = d.cells[0]
    if d.result is None:
        return "out" if (isinstance(x.v, _dt.date) or _a_year(b, m, x)) and _out_of_time(b, m, d) else ""
    if (isinstance(x.v, _dt.date) or len(d.cells) == 1 and _a_year(b, m, x)) and _out_of_time(b, m, d):
        return "out"
    if _figure(d.then) is None:
        return "error"
    if len(d.cells) > 1 or not x.num or not x.v or not d.tried or not _divides(b, m, x.key):
        return ""
    whole = _figure(d.result.v) is not None and math.isclose(d.then * d.tried, d.result.v * d.now, rel_tol=1e-9)
    return "divisor" if whole or x.v in _UNITS else ""


def _out_of_time(b: Book, m, d: Driver) -> bool:
    """Whether a line of formulas that asks for this date held something and holds nothing once it is moved: the event has left the periods."""
    lines: dict = defaultdict(set)
    todo, seen = [(u, 0) for u in m.direct.get(d.cells[0].key, ())], set()
    while todo and len(seen) < 2000:
        u, deep = todo.pop()
        if u in seen:
            continue
        seen.add(u)
        lines[u[0], "row", u[1]].add(u)
        lines[u[0], "column", u[2]].add(u)
        if deep < 3 and not any(q != u and (q[1] == u[1] or q[2] == u[2]) and q[0] == u[0] for q in m.direct.get(d.cells[0].key, ())):
            todo += [(q, deep + 1) for q in m.users.get(u, ())]        # a cell by itself hands the date on: its year, the end of its month
    lines = {at: ks for at, ks in lines.items() if len(ks) > 1}
    then, lost = m.repair({x.key: Cell(*x.key, _nudged(x, 0.0 if x.num else 1.1), _nudged(x, 0.0 if x.num else 1.1), x.fmt) for x in d.cells}, list({k for ks in lines.values() for k in ks})) if lines else ({}, {})
    nothing = lambda v: v in (None, "", 0, False) or isinstance(v, XlError)
    return any(not any(k in lost for k in ks) and any(not nothing(m.v.get(k)) for k in ks) and all(nothing(then.get(k)) for k in ks) for ks in lines.values())


def _divides(b: Book, m, k: tuple, deep: int = 0) -> bool:
    """Whether every formula that reads this cell divides by it, a plain link to it included."""
    def under(n, by: bool) -> bool:
        if n[0] == "r":
            return by if _is(n, k) else not (n[1] == k[0] and n[2] <= k[1] <= n[4] and n[3] <= k[2] <= n[5])
        if n[0] == "o" and n[1] in ("*", "/"):
            return under(n[2], by) and under(n[3], by if n[1] == "*" else not by)
        return under(n[2], by) if n[0] == "u" else all(under(p, False) for p in (n[2:4] if n[0] == "o" else n[2] if n[0] == "f" else ()))
    us = [b.cells[u] for u in (m.direct.get(k) or m.users.get(k, ()))]
    return bool(us) and deep < 4 and all(_divides(b, m, u.key, deep + 1) if u.tree is not None and _is(u.tree, k) else u.tree is not None and under(u.tree, False) for u in us)


def _try(b: Book, m, xs: list, now, then, main: list, wanted: list, out: Drivers, way: float = 1.1) -> Driver | None:
    """What the main results do when these inputs change; None, with a word in out.unknown, when that isn't known."""
    values = [then] if len(xs) == 1 else [x.v if x.v == 0 and any(y.v for y in xs) else _nudged(x, way) for x in xs]      # a gap in a line stays a gap
    got, lost = m.repair({x.key: Cell(*x.key, v, v, x.fmt) for x, v in zip(xs, values)}, wanted)
    d = Driver(xs, _called(b, xs), now, then)
    for n, y in enumerate(main):
        if y.key in lost:
            if not n:
                out.unknown.append((d.label, xs[0], lost[y.key]))
                return None
            continue
        a, c = m.v.get(y.key), got[y.key]
        p, q = _figure(a), _figure(c)
        if _text(a) == _text(c) if p is None or q is None else math.isclose(p, q, rel_tol=1e-9, abs_tol=1e-9):
            continue
        d.result, d.then = y, c
        d.share = (q - p) / abs(p) if p and q is not None else math.inf
        step = abs(then / now - 1) if way and _figure(now) and _figure(then) is not None else 0.1
        d.weight = min(abs(d.share), 1e12) * 0.1 / (step or 0.1)
        break
    return d


def _called(b: Book, xs: list) -> str:
    x = xs[0]
    if len(xs) == 1:
        return _label(b, x)
    if xs[-1].r != x.r:                                                # a column: its heading names it
        head = b.header(*x.key)
        return head.text if head is not None and head.text else next((ln.label for t, ln, _ in b.place.get(x.key, ()) if t.down), "") or _label(b, x)
    first, last = (h.text if (h := b.header(*y.key)) is not None else "" for y in (x, xs[-1]))
    return ((b.said(x)[0] if W.period(b.name(x)) else b.name(x))[:60].rstrip() or x.where) + (f", {first} to {last}" if first and last else "")


def _bundles(b: Book, m, behind: set, no: set) -> list:
    """The typed figures behind the results, those that belong together as one; what most formulas read comes first."""
    heads = {h.cell.key for side in (b.head_rows, b.head_cols) for hs in side.values() for g in hs.values() for h in g.values() if h.cell is not None and h.period}
    heads |= b.headings()
    held, column = [], defaultdict(int)
    for k, us in m.direct.items():
        x = b.cells[k]
        if k in no or k in heads or x.v in (0, 1) and W.step(b.name(x)) or not (x.num or isinstance(x.v, _dt.date)) or not any(u in behind for u in us):
            continue
        own = k in b.one and any((y.sheet, y.r) != k[:2] for y in b.one[k])      # another place names this one figure
        held.append((x, own))
        column[k[0], k[2]] += not own
    groups: dict = defaultdict(list)
    for x, own in held:
        t, ln = next(((t, ln) for t, ln, _ in b.place.get(x.key, ()) if t.of == "period"), (None, None))
        at = ("list", x.sheet, x.c) if not own and column[x.sheet, x.c] > LIST else (t.down, x.sheet, ln.i) if t is not None else x.key
        groups[at].append(x)
    out = []
    for xs in groups.values():
        xs.sort(key=lambda x: (x.r, x.c))
        name = b.name(xs[0])
        if _CHOSEN.search(name) or not name and not _word(b, xs[0]) and len(xs) == 1 and xs[0].v in _CONSTANTS:
            continue                                                   # 365 days, 1,000 to a thousand: nobody's assumption
        out.append(xs)
    return sorted(out, key=lambda xs: -sum(len(m.direct[x.key]) for x in xs))


PICKS, OPTIONS = 6, 5


def _choices(b: Book, m, behind: set) -> tuple:
    """([(cell, its other options)], the cells that choose, all of them): a cell that formulas compare, look up or pick by."""
    lists, found = _dropdowns(b), {}
    rest = set()
    for k, us in m.direct.items():
        x = b.cells[k]
        if isinstance(x.v, float) and not x.v.is_integer() or isinstance(x.v, _dt.date) or not any(u in behind for u in us):
            continue
        seen: list = []
        for u in list(us)[:200]:
            for n in walk(b.cells[u].tree) if b.cells[u].tree is not None else ():
                seen += _picks(b, m, n, k)
        if not seen:
            continue
        rest.add(k)
        if _of_a_row(b, m, k):
            continue
        options = [v for v in dict.fromkeys([*lists.get(k, ()), *seen]) if isinstance(v, bool) == isinstance(x.v, bool) and isinstance(v, str) == isinstance(x.v, str) and _text(_same(v)) != _text(_same(x.v))]
        if options:
            found[k] = (x, options[:OPTIONS], len(us) + 1000 * (k in lists))
    best = sorted(found.values(), key=lambda t: -t[2])
    return ([(x, options) for x, options, _ in best[:PICKS]] if len(found) <= LIST else [(x, o) for x, o, _ in best[:PICKS] if x.key in lists]), rest


def _of_a_row(b: Book, m, k) -> bool:
    """The currency of a unit, the grade of a loan: the cell above or below is read the same way by the formula above or below, so it says
    something of its row and is no switch of the model."""
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        by = m.direct.get((k[0], k[1] + dr, k[2] + dc), ())
        for u in list(m.direct[k])[:200] if by else ():
            v = (u[0], u[1] + dr, u[2] + dc)
            if v in by and v not in m.direct[k] and b.cells[u].tree is not None and b.cells[v].tree is not None and _far(b.cells[u]) == _far(b.cells[v]):
                return True
    return False


def _same(v):
    """1.0 and 1 are one option."""
    return int(v) if isinstance(v, float) and v.is_integer() else v


def _picks(b: Book, m, n, k) -> list:
    """The values a cell could take, by what this part of a formula does with it."""
    def is_it(a) -> bool:
        return a[0] == "r" and a[1:4] == k and not a[7]

    def held(a) -> list:
        return [_same(v) for y in b.inside(b._clip(a))[:12] if (v := m.v.get(y.key)) is not None and isinstance(v, (str, int, float))]
    if n[0] == "o" and n[1] in ("=", "<>") and (is_it(n[2]) or is_it(n[3])):
        a = n[3] if is_it(n[2]) else n[2]
        return [_same(a[1])] if a[0] in "ns" else held(a) if a[0] == "r" else []
    if n[0] != "f" or not n[2]:
        return []
    a = n[2]
    if n[1] == "CHOOSE" and is_it(a[0]):
        return list(range(1, len(a)))
    if n[1] in ("MATCH", "XMATCH", "XLOOKUP", "LOOKUP") and len(a) > 1 and is_it(a[0]) and a[1][0] == "r":
        return held(a[1])
    if n[1] in ("VLOOKUP", "HLOOKUP") and len(a) > 1 and is_it(a[0]) and a[1][0] == "r":
        r = a[1]
        return held(r[:4] + ((r[4], r[3]) if n[1] == "VLOOKUP" else (r[2], r[5])) + r[6:])
    if n[1] == "INDEX" and len(a) > 1 and a[0][0] == "r" and any(is_it(p) for p in a[1:3]):
        r = a[0]
        rows, cols = r[4] - r[2] + 1, r[5] - r[3] + 1
        many = rows if is_it(a[1]) and (rows > 1 or len(a) > 2) else cols
        return list(range(1, min(many, 12) + 1))
    if n[1] in ("IF", "AND", "OR", "NOT") and any(is_it(p) for p in (a[:1] if n[1] == "IF" else a)):
        return [not b.cells[k].v] if isinstance(b.cells[k].v, bool) else [1 - b.cells[k].v] if b.cells[k].v in (0, 1) else []
    return []


def _dropdowns(b: Book) -> dict:
    """{cell: the options of its list}, for lists on single cells."""
    out = {}
    for ws in b.wb.worksheets:
        for dv in getattr(getattr(ws, "data_validations", None), "dataValidation", ()):
            f = str(dv.formula1 or "")
            if dv.type != "list" or not f:
                continue
            if f[:1] == '"':
                options = [_number(t.strip()) for t in f.strip('"').split(",")]
            else:
                try:
                    n = _Parser(f.removeprefix("="), ws.title, b.names).whole()
                except (Unsupported, RecursionError, ValueError, IndexError):
                    continue
                options = [_same(y.v) for y in b.inside(b._clip(n))[:12] if y.v is not None] if n[0] == "r" else []
            for rng in dv.sqref.ranges:
                if rng.size["rows"] * rng.size["columns"] <= 4:
                    out.update({(ws.title, r, c): options for r in range(rng.min_row, rng.max_row + 1) for c in range(rng.min_col, rng.max_col + 1)})
    return out


def _number(t: str):
    try:
        return _same(float(t))
    except ValueError:
        return t


__all__ = ["Driver", "Drivers", "apart", "attach", "combined", "drivers", "outputs", "together"]
