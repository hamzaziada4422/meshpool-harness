"""What a result depends on, a low and a high case with their reasons, and the value one input needs for the result to reach a limit.

    study(book, machine, given, result, limit, full) -> Study      given: [{"input", "low", "high", "reason"}]; full(changes, cell): the result after a
                                                                   recalculation of the whole workbook, which has the last word on the two cases
    clear(wb) -> [parts] or None                                   takes the sheet of earlier runs away; write() gets its parts back
    write(wb, study, parts) -> str                                 one sheet for all results, each with a line that says when the workbook has changed since
    words(study) -> str                                            the same for the reply

Figures come from the evaluator of shake.py. What it can't follow is named and never given a figure."""
from __future__ import annotations

import datetime as _dt
import importlib.util
import math
import re
import time
from copy import copy
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations, product
from pathlib import Path

from engines.sheets import effect
from engines.sheets.graph import Book, Cell
from engines.sheets.trace import figure, key_of, place

SECONDS = 25                                      # for the drivers, and again for the turning points; what is left then is named
MARK = "meshpool_cases"                           # the hidden name of the sheet, so that a second run takes the place of the first
MOVERS, ALONE = 8, 5
STEPS = (0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 4.0, 9.0)

AR = {"Cases": "الحالات", "Now": "الآن", "Reason": "السبب", "Input": "المدخل", "Cell": "الخلية", "Moved to": "يتحرك إلى", "Moves the result by": "يحرك النتيجة بمقدار",
      "Has to be": "يجب أن يكون", "Low and high case": "الحالة المنخفضة والحالة المرتفعة", "What it depends on most, one input moved at a time": "أكثر ما تعتمد عليه، مدخل واحد في كل مرة",
      "These figures fit the workbook as it is now.": "هذه الأرقام توافق المصنف كما هو الآن.", "The workbook has changed since these figures were worked out: run again.": "تغيّر المصنف منذ حساب هذه الأرقام: أعد التشغيل (run again).",
      "What it takes to reach {0}, one input alone": "ما يلزم للوصول إلى {0}، مدخل واحد وحده", "{0}: {1} today, {2} in the low case and {3} in the high case": "{0}: {1} اليوم، {2} في الحالة المنخفضة و{3} في الحالة المرتفعة",
      "The low case is the lowest result that the values below give together, the high case the highest. All else is as in the workbook.": "الحالة المنخفضة هي أدنى نتيجة تعطيها القيم أدناه معا، والمرتفعة أعلى نتيجة. وما عدا ذلك كما في المصنف.",
      "The values below give the lower result in the low case and the higher one in the high case. All else is as in the workbook.": "القيم أدناه تعطي النتيجة الأدنى في الحالة المنخفضة والأعلى في الحالة المرتفعة. وما عدا ذلك كما في المصنف.",
      "Low case": "الحالة المنخفضة", "High case": "الحالة المرتفعة",
      "Notes": "ملاحظات"}


class Refused(Exception):
    """One sentence for the person: nothing was written."""


@dataclass
class Case:
    x: Cell
    label: str
    low: object
    high: object
    reason: str


@dataclass
class Turn:
    x: Cell
    label: str
    value: float | None
    why: str = ""                                 # said when there is no value


@dataclass
class Study:
    x: Cell
    label: str
    limit: float
    cases: list                                   # low and high: the value that each input has in the low and in the high case
    base: float
    low: float | None = None
    high: float | None = None
    movers: list = field(default_factory=list)    # [effect.Driver]
    turns: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    ends: bool = True                             # whether the two cases are known to be the lowest and the highest that the values give


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _at(b: Book, text: str) -> Cell | None:
    got = key_of(str(text or ""), b.sheets)
    key = effect._key(b, f"{got[0]}!{got[1]}") if got else None
    return b.cells.get(key) if key else None


def _given(b: Book, given: list, value) -> list:
    """The cases as cells of the workbook. value(text, now): what a person means by a text such as "12%"."""
    if not isinstance(given, list) or not given or not all(isinstance(g, dict) for g in given):
        raise Refused('Give `cases` as a list: [{"input": "Inputs!B2", "low": 9, "high": 12, "reason": "why these two"}].')
    out = []
    for g in given:
        at, x = str(g.get("input") or ""), _at(b, g.get("input"))
        if x is None or x.key in b.areas or not (x.given or x.f is None and isinstance(x.v, _dt.date)):
            what = "is worked out by a formula" if x is not None and (x.f or x.key in b.areas) else "is not a cell of this workbook with a figure"
            raise Refused(f"{at or 'A case without `input`'} {what}, so it is no input that can be moved. Name the cell where the figure is typed (excel_trace finds it).")
        name = effect._label(b, x)
        if any(c.x is x for c in out):
            raise Refused(f"{at} ({name}) stands twice in the cases. Give it one low and one high value.")
        if not str(g.get("reason") or "").strip():
            raise Refused(f"{at} ({name}) has no reason for its low and high value. Say in `reason` where the two come from: a case without a reason is a guess.")
        low, high = (value(v, x.v) if isinstance(v, str) else v for v in (g.get("low"), g.get("high")))
        for word, v in (("low", low), ("high", high)):
            if not (_num(v) if x.num else isinstance(v, _dt.date)):
                raise Refused(f"{at} ({name}) needs a {word} value like the {figure(x.v, x.fmt)} it holds; it got {g.get(word)!r}.")
        out.append(Case(x, name, low, high, str(g["reason"]).strip()))
    return out


def study(b: Book, m, given: list, result: str = "", limit: float = 0.0, full=None, value=lambda t, now: t) -> Study:
    cases = _given(b, given, value)
    x = _at(b, result) if result else next((x for x in effect.outputs(b, m) if _num(x.v)), None)
    if x is None or x.tree is None or not _num(x.v):
        raise Refused(f"{result} is not a formula with a figure, so it can't be the result. Name the cell of the main result (excel_map lists them)." if result else
                      "No cell stands out as the main result. Name it in `result`, such as Summary!B1.")
    s = Study(x, effect._label(b, x), float(limit or 0), cases, float(x.v))

    def f(changes: dict) -> float:
        """The result with these inputs changed. _Dark says why it isn't known."""
        got, lost = m.repair({c.key: Cell(*c.key, v, v, c.fmt) for c, v in changes.items()}, [x.key])
        if x.key in lost or not _num(got[x.key]):
            raise _Dark(lost[x.key]) if x.key in lost else _Shown(effect._text(got[x.key]))
        return float(got[x.key])

    unsure, m.end = m.why, time.monotonic() + SECONDS
    given = {c.x: (c.low, c.high) for c in cases}
    def more() -> None:
        m.end = time.monotonic() + SECONDS
    try:
        picks, s.ends, had = _ends(cases, f, more) if not m.why else (None, False, {})
    except (_Dark, TimeoutError):
        picks, s.ends, had = None, False, {}                                   # an error under one of the mixes: all low against all high
    s.ends = s.ends or len(cases) == 1
    for c, lo, hi in zip(cases, *picks) if picks else ():
        c.low, c.high = given[c.x][lo], given[c.x][hi]
    m.end = time.monotonic() + SECONDS
    for side in ("low", "high"):
        moved = {c.x: getattr(c, side) for c in cases}
        try:
            mine = f(moved) if not m.why else None
        except _Shown as e:                                                    # an error or a word is what the model gives there, and that is known
            mine = e.args[0]
        except (_Dark, TimeoutError) as e:
            mine, unsure = None, unsure or str(e) or "the time ran out"
        whole = full(moved, x) if full else mine
        if full and mine is not None and (_num(whole) != _num(mine) or _num(whole) and not math.isclose(whole, mine, rel_tol=1e-6, abs_tol=1e-6)):
            unsure = f"moving the inputs gives {mine if isinstance(mine, str) else figure(mine)} here and {figure(whole)} in a full recalculation"
        if not _num(whole):
            s.notes.append(f"The {side} case has no figure: {'the result shows ' + str(whole) if whole is not None else unsure or 'the workbook could not be recalculated with it'}.")
        setattr(s, side, float(whole) if _num(whole) else None)
    swapped = _num(s.low) and _num(s.high) and s.low > s.high
    if swapped:                                                                # two costs: the high values give the low result
        s.low, s.high = s.high, s.low
        for c in cases:
            c.low, c.high = c.high, c.low
        if picks is None and len(cases) > 1:
            s.notes.append("All the low values together gave the higher result, so they stand in the high case. Which way each input works by itself was not worked out.")
    D = effect.Drivers() if unsure else effect.drivers(b, m, SECONDS, answer=x)
    names = effect.name_them(b, D, tuple(c.x for c in cases))                  # one name for one input, whichever table it stands in
    for c in cases:
        c.label = names[c.x.key]
    if s.low == s.high == s.base:
        s.notes.append(f"None of these inputs moves {s.label} ({place(*x.key)}). Is it the right result, or are they not linked to it?")

    def turns_down(c: Case) -> tuple:
        """Why the higher value of an input stands in the low case, as far as it was seen: the input turned alone there, in the high case, and from today's values."""
        k = cases.index(c)

        def lower(mix: tuple) -> bool:
            """Whether the higher value of this input gives the lower result beside the others of a mix."""
            two = [had.get((*mix[:k], side, *mix[k + 1:])) for side in (0, 1)]
            two = two if given[c.x][0] <= given[c.x][1] else two[::-1]
            return None not in two and two[1] < two[0] - 1e-9 * max(1.0, abs(two[0]))

        def lifts(mix: tuple) -> bool:
            two = [had.get((*mix[:k], side, *mix[k + 1:])) for side in (0, 1)]
            two = two if given[c.x][0] <= given[c.x][1] else two[::-1]
            return None not in two and two[1] > two[0] + 1e-9 * max(1.0, abs(two[0]))

        def today() -> bool | None:
            """Whether it lifts the result from today's values; None when that is not known. Without an effect there it does not: a rate on a loan not drawn yet."""
            try:
                return f({c.x: max(given[c.x])}) > f({c.x: min(given[c.x])}) + 1e-9 * max(1.0, abs(s.base))
            except (_Dark, TimeoutError):
                return None
        if picks and not swapped and lower(picks[0]):
            m.end = max(m.end, time.monotonic() + 1)
            both = lifts(picks[1]) or today()
            return " moves the result both ways" if both else "" if both is None else " works the other way", "with the other values of the low case it takes the result down" if both is not False else "it takes the result down there"
        return (" works the other way", "it takes the result down there") if len(cases) == 1 else ()
    for c in cases:
        a, z = given[c.x]
        if not min(a, z) <= c.x.v <= max(a, z):
            s.notes.append(f"{c.label} is {figure(c.x.v, c.x.fmt)} today, which lies outside its {figure(a, c.x.fmt)} to {figure(z, c.x.fmt)}. Is that meant?")
        if c.low == c.high and a != z:
            s.notes.append(f"{c.label} has the value {figure(c.low, c.x.fmt)} in both cases" + (": with it the others give the lowest and the highest result." if s.ends else "."))
        elif c.low > c.high and s.low != s.high and (why := turns_down(c)):
            s.notes.append(f"{c.label}{why[0]}: its higher value, {figure(c.low, c.x.fmt)}, stands in the low case, because {why[1]}.")
    s.ends = s.ends and (not unsure or len(cases) == 1)
    if not s.ends:
        s.notes.append("Whether another mix of these values gives a lower or a higher result can't be followed here.")
    if unsure:
        s.notes.append(f"What each input does by itself is not known here, because the result can't be followed: {unsure}. That holds for {', '.join(f'{c.label} ({place(*c.x.key)})' for c in cases)} too.")
        return s

    begins = _begins(b, m, x)
    over = [d for d in D.inputs if all(_closed(b, begins, y) and all(c.x is not y for c in cases) for y in d.cells)]
    s.movers = [d for d in D.inputs if d not in over][:MOVERS]
    if over:
        s.notes.append("Not moved, because they stand in a period before the first one that is worked out: " + ", ".join(f"{d.label} ({place(*d.cells[0].key)}), {figure(d.now, d.cells[0].fmt)}" for d in over) + ".")
    if D.choices:
        s.notes.append("Not moved, because a case is chosen there: " + ", ".join(f"{label} ({place(*c.key)}), now {figure(c.v)}" for c, label, _ in D.choices) + ".")
    for kind, why in effect.WHY.items():
        if ds := [d for k, d in D.aside if k == kind]:
            s.notes.append(f"Not ranked, because {why}: " + "; ".join(f"{d.label} ({place(*d.cells[0].key)}), {figure(d.now, d.cells[0].fmt)}" + ("" if kind == "divisor" else f" to {figure(d.tried, d.cells[0].fmt)}")
                                                                     + (f", gives {d.then if isinstance(d.then, str) else effect._text(d.then)}" if kind == "error" else "") for d in ds[:6]) + (f"; and {len(ds) - 6} more" if len(ds) > 6 else "") + ".")
    if D.unknown:
        s.notes.append("Not followed: " + "; ".join(f"{label} ({place(*c.key)}): {why}" for label, c, why in D.unknown[:6]) + ".")
    if D.left:
        s.notes.append(f"The time ran out for {D.left} more inputs, so one of them may move the result as much.")
    alone = [d.cells[0] for d in s.movers if len(d.cells) == 1 and d.cells[0].num]
    asked, end = list(dict.fromkeys([c.x for c in cases if c.x.num] + alone[:ALONE])), time.monotonic() + SECONDS
    for k, y in enumerate(asked):
        m.end = time.monotonic() + max(0.0, end - time.monotonic()) / (len(asked) - k)      # one that never gets there leaves time for the others
        value_, why = _turn(lambda v, y=y: f({y: v}), float(y.v), s.base, s.limit, "%" in str(y.fmt or "") or effect.is_share(b, m, y), lambda v, y=y: figure(v, y.fmt))
        s.turns.append(Turn(y, names.get(y.key) or effect._label(b, y), value_, why))
    return s


def _mark(head) -> str:
    """What stands behind the year of a heading: the A of 2026A."""
    got = re.search(r"\d\s*([^\W\d]+)\W*$", head.text)
    return got[1].casefold() if got else ""


def _begins(b: Book, m, x: Cell) -> dict:
    """{(sheet, kind of period): the heading of the first period in which something behind the result is worked out, sums of that period alone aside}."""
    out: dict = {}
    for key in m._lead(frozenset([x.key])):
        z = b.cells.get(key)
        h = b.named(z)[2] if z is not None and z.f is not None else None
        if h is None or not h.period or (at := (z.sheet, h.period[0])) in out and h.period >= out[at].period:
            continue
        reads = {k.period for w in b.reads(z) if (k := b.named(w)[2]) is not None and k.period and k.period[0] == h.period[0]}
        if any(p > h.period for p in reads):                                   # a result of the years beside it has no year of its own
            continue
        if any(p < h.period for p in reads) or re.sub(r"(?i)\bSUM\b|\$?[A-Z]{1,3}\$?\d+|[-+=(),:;\s]", "", z.f):
            out[at] = h
    return out


def _closed(b: Book, begins: dict, y: Cell) -> bool:
    """A typed figure of a period that is over: it stands before the first one that is worked out, and the two headings are marked apart, such as
    2026A and 2027. Without such a mark it may be the first year of the plan."""
    head = b.named(y)[2]
    first = begins.get((y.sheet, head.period[0])) if head is not None and head.period else None
    return first is not None and head.period < first.period and _mark(head) != _mark(first)


class _Dark(Exception):
    """The result can't be worked out with this change."""


class _Shown(_Dark):
    """It can, and it is no figure: an error or a word."""

    def __str__(self) -> str:
        return f"the result shows {self.args[0]}"


MIXES = 6                                         # inputs of which every mix of low and high is worked out


def _ends(cases: list, f, more=lambda: None) -> tuple:
    """((which value each input has where the result is lowest, the same where it is highest), whether every mix was worked out, what was): 0 is the low value
    of an input, 1 its high one. A low cost lifts the profit that a low price takes down, so all the low values together need not give the low result. From
    both ends one input is turned at a time, then two, then every mix is worked out where that fits into the time. The ends are the lowest and the highest of
    all that was seen. When the time is over, more() sets it anew once. Where inputs tie, each keeps its own side."""
    had: dict = {}

    def at(mix: tuple) -> float:
        if mix not in had:
            had[mix] = f({c.x: (c.low, c.high)[k] for c, k in zip(cases, mix)})
        return had[mix]

    def turned(now: tuple, sign: int, many: int) -> tuple:
        """The best mix from here on, up to so many inputs turned at a time until none helps."""
        again = True
        while again:
            again = False
            for ks in (ks for n in range(1, many + 1) for ks in combinations(range(len(cases)), n)):
                new = tuple(1 - v if k in ks else v for k, v in enumerate(now))
                if sign * (at(new) - at(now)) > 1e-9 * max(1.0, abs(at(now))):
                    now, again = new, True
        return now

    def work() -> bool:
        start = time.monotonic()
        ends = {-1: (0,) * len(cases), 1: (1,) * len(cases)}
        for mix in ends.values():
            at(mix)
        for many in (1, 2):
            for sign in (-1, 1, -1, 1):                                        # on the way to one end something further on the other side may be seen
                top = max(had, key=lambda x: sign * had[x])
                ends[sign] = turned(top if sign * had[top] > sign * had[ends[sign]] else ends[sign], sign, many)
        if len(cases) > MIXES and (len(cases) > 20 or 2 ** len(cases) * (time.monotonic() - start) / len(had) > SECONDS / 2):
            return False
        for mix in product((0, 1), repeat=len(cases)):
            at(mix)
        return True
    sure = False
    for last in (False, True):
        try:
            sure = work()
            break
        except TimeoutError:
            if last:
                break
            more()
        except _Dark:                                                          # an error under one of many mixes: what was seen stands
            if len(cases) <= MIXES or len(had) < 2 * len(cases):
                raise
            break
    if len(had) < 2:
        raise TimeoutError
    lo, hi = min(had.values()), max(had.values())
    near = lambda v, end: math.isclose(v, end, rel_tol=1e-9, abs_tol=1e-9)
    return (min((x for x, v in had.items() if near(v, lo)), key=sum), max((x for x, v in had.items() if near(v, hi)), key=sum)), sure, had


def _turn(f, now: float, base: float, limit: float, share: bool, said) -> tuple:
    """(the value nearest to today's at which the result reaches the limit, "") or (None, why there is none). The input keeps its sign."""
    near = 1e-9 * max(1.0, abs(base), abs(limit))
    if abs(base - limit) <= near:
        return now, ""
    size = abs(now) or (0.1 if share else 1.0)
    none = lambda v: 0.0 if abs(v) <= 1e-9 * size else v  # noqa: E731 - 3.8e-12 beside a rent of 410 is no rent
    ways = [[now + d * size * k for k in STEPS if d * size * k + now >= 0 or now <= 0] for d in (1, -1)] if now >= 0 else [[now - d * size * k for k in STEPS if now - d * size * k <= 0] for d in (1, -1)]
    if share and 0 <= now <= 1:
        ways = [sorted({min(v, 1.0) for v in ways[0]}), [v for v in ways[1] if v >= 0]]
    ends, jumps, dark, gap = [now], [], "", ""
    prev = [(now, base), (now, base)]
    try:
        a, fa, v = now, base - limit, now + 0.01 * size * (1 if now >= 0 else -1)
        for _ in range(6):                                                     # most results move in a line with one input: along it first
            fv = f(v) - limit
            if abs(fv) <= near:
                return none(v), ""
            if fv == fa:
                break
            a, fa, v = v, fv, v - fv * (v - a) / (fv - fa)
            if not min(0.0, 10 * now) <= v <= (1.0 if share and 0 <= now <= 1 else max(0.0, 10 * now) or 9 * size):
                break
    except _Dark:
        pass                                                                   # step by step then, from today's value outwards
    except TimeoutError:
        return None, "the time ran out before a value was found"
    try:
        for k in range(max(map(len, ways))):
            hits = []
            for side in (0, 1):
                if k >= len(ways[side]) or prev[side] is None:
                    continue
                v = ways[side][k]
                try:
                    got = f(v)
                except _Shown as e:                                            # an error at this one value: the search goes on behind it
                    prev[side], gap = (), gap or str(e)
                    continue
                except _Dark as e:
                    prev[side], dark = None, dark or str(e)
                    continue
                a, fa = prev[side] or (v, got)
                prev[side] = (v, got)
                ends.append(v)
                if a != v and (fa - limit) * (got - limit) <= 0:
                    at, r = _close(f, a, fa - limit, v, got - limit, limit, near)
                    (hits if abs(r) <= near else jumps).append(at)
            if hits:
                return none(min(hits, key=lambda v: abs(v - now))), ""
    except _Dark as e:
        dark = str(e)
    except TimeoutError:
        return None, "the time ran out before a value was found"
    if jumps:
        return None, f"no value gives exactly this: the result jumps past it at about {said(float(f'{jumps[0]:.4g}'))}"
    return None, f"no value from {said(min(ends))} to {said(max(ends))} gets there" + (f"; beyond that it is not known: {dark}" if dark else f" (for some of them {gap})" if gap else "")


def _close(f, a, fa, b, fb, limit, near) -> tuple:
    """Where f crosses the limit between a and b: the line between the two ends, kept honest by halving."""
    for k in range(80):
        if abs(fb) <= near or abs(b - a) <= 1e-13 * max(abs(a), abs(b), 1e-9):
            break
        v = b - fb * (b - a) / (fb - fa) if k % 3 and fb != fa else (a + b) / 2
        got = f(v) - limit
        if got * fb <= 0:
            a, fa = b, fb
        b, fb = v, got
        if abs(fa) < abs(fb):
            a, fa, b, fb = b, fb, a, fa
    return b, fb


# ------------------------------------------------------------------------------------------------ in words
def words(s: Study) -> str:
    show = lambda v: "not known" if v is None else figure(v, s.x.fmt)
    out = [f"{s.label} ({place(*s.x.key)}) is {show(s.base)} today, {show(s.low)} in the low case and {show(s.high)} in the high case."]
    if len(s.cases) > 1:
        out += [f"{word} case: " + ", ".join(f"{c.label} {figure(getattr(c, word.lower()), c.x.fmt)}" for c in s.cases) + "." for word in ("Low", "High")]
    if s.movers:
        out.append("It depends most on: " + "; ".join(f"{d.label} ({place(*d.cells[0].key)}), {_step(d)} gives {show(d.then) if _num(d.then) else d.then}" for d in s.movers[:4]) + ".")
    if s.turns:
        out.append(f"It reaches {show(s.limit)}, with one input changed alone:")
        out += [f"- {t.label} ({place(*t.x.key)}), {figure(t.x.v, t.x.fmt)} today: {figure(float(f'{t.value:.6g}'), t.x.fmt) if t.value is not None else t.why}" for t in s.turns]
    return "\n".join(out + s.notes)


def _step(d) -> str:
    return f"each figure {_tenth(d)}" if len(d.cells) > 1 else f"{figure(d.now, d.cells[0].fmt)} to {figure(d.tried, d.cells[0].fmt)}"


def _tenth(d) -> str:
    return "a tenth less" if _num(d.now) and _num(d.tried) and abs(d.tried) < abs(d.now) else "a tenth more"


# ------------------------------------------------------------------------------------------------ the sheet
@lru_cache(maxsize=1)
def _kit():
    """The parts every workbook of a chat is written with (sheet.py of the skill excel-model)."""
    from meshpool_harness import config as C
    spec = importlib.util.spec_from_file_location("meshpool_sheet_kit", Path(C.APP) / "defaults" / "skills" / "excel-model" / "sheet.py")
    kit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kit)
    return kit


@dataclass
class Part:
    """What an earlier run wrote for one result, taken off the sheet to be put on it again."""
    result: tuple | None                          # (sheet, cell)
    rows: list = field(default_factory=list)      # [[(column, value, looks, where a click leads)]] from its title on


def clear(wb) -> list | None:
    """Takes the sheet of an earlier run away and gives back its parts, one for each result; None when there was no such sheet."""
    name = wb.defined_names.get(MARK)
    if name is None:
        return None
    del wb.defined_names[MARK]
    sheet = str(name.attr_text).rpartition("!")[0].strip("'").replace("''", "'")
    if sheet not in wb.sheetnames or len(wb.sheetnames) < 2:
        return []
    parts = _parts(wb[sheet])
    del wb[sheet]
    return parts


_PAIR = re.compile(r"ABS\([A-Z]+\d+-(.+?)\)<=")          # a figure of the sheet against the live cell it has to fit; the last pair is the result's


def _parts(ws) -> list:
    """Each part begins two rows over the formula that says whether its figures still fit."""
    states = [(r, _PAIR.findall(v)) for r in range(3, ws.max_row + 1) if isinstance(v := ws.cell(r, 1).value, str) and v.startswith("=") and _PAIR.search(v)]
    out = []
    for (r, pairs), end in zip(states, [r - 2 for r, _ in states[1:]] + [ws.max_row + 1]):
        p = Part(key_of(pairs[-1], ws.parent.sheetnames))
        for q in range(r - 2, end):
            p.rows.append([(c.column, c.value, (copy(c.font), copy(c.alignment), copy(c.border), copy(c.fill), c.number_format, c.quotePrefix), c.hyperlink.location if c.hyperlink else None)
                           for c in ws[q] if c.value is not None or c.has_style])
        while p.rows and not any(v is not None for _, v, *_ in p.rows[-1]):
            p.rows.pop()
        out.append(p)
    return out


def _again(K, sh, p: Part) -> None:
    """The part on the sheet from its next row on. What it says of itself, by the names of its own cells, moves with it."""
    ws, top, own = sh.ws, sh.row, 3                                           # the formula that says whether it fits stands in its third row
    was = next((int(m[1]) for _, v, *_ in p.rows[own - 1] if isinstance(v, str) and (m := re.search(r"ABS\([A-Z]+(\d+)-", v))), 0)
    first = next((k for k, row in enumerate(p.rows) if k >= own and sum(v is not None for _, v, *_ in row) > 1), 0) + 1     # its first table: the heading, then these cells
    by, table = top + first - was, []
    for k, row in enumerate(p.rows):
        full = [v for _, v, *_ in row if v is not None]
        for c, v, looks, to in row:
            x = ws.cell(top + k, c)
            x.font, x.alignment, x.border, x.fill, x.number_format = looks[:5]
            if v is None:
                continue
            if isinstance(v, str) and v.startswith("=") and not looks[5]:
                x.value = _shift(K, v, by)
            elif isinstance(v, str):
                K._words(x, v)
            else:
                x.value = v
            if to:
                K._link(x, sh.book, location=to)
        if len(full) > 1:
            table.append(top + k)
        elif len(full) == 1 and isinstance(full[0], str) and not full[0].startswith("=") or full and k < 2:
            x = ws.cell(top + k, 1)                                            # a title or a note: it breaks where the sheet ends now
            x.alignment = sh._side()
            sh.long.append(x)
        if table and (len(full) < 2 or k == len(p.rows) - 1):
            head = [str(ws.cell(table[0], c).value or "") for c in range(1, max(c for r in table for c in range(1, 8) if ws.cell(r, c).value is not None) + 1)]
            sh.tables.append(K.Table(sh, head, table[0] + 1, table[-1], ""))
            table = []
    sh.row = top + len(p.rows) + 1


def _shift(K, formula: str, by: int) -> str:
    """The formula with the cells of its own sheet so many rows further on. Those of other sheets stay."""
    def one(m):
        return m[0] if m[1] or m[2] else re.sub(r"\d+", lambda n: str(int(n[0]) + by), m[0])
    return "".join(t if k % 2 else K._CELLS.sub(one, t) for k, t in enumerate(re.split(r'("[^"]*")', formula)))


def write(wb, s: Study, kept: list | None = None) -> str:
    """The sheet in this workbook, last. Its name. kept: the parts that clear() gave back. The one for this result makes room for the new one, the
    others stand on the sheet again, each in its place."""
    from openpyxl.workbook.defined_name import DefinedName
    K, home = _kit(), wb[s.x.sheet]
    rtl = bool(home.sheet_view.rightToLeft)
    t = (lambda w: AR.get(w, w)) if rtl else (lambda w: w)
    book = K.Book(font=home.cell(s.x.r, s.x.c).font.name or "Calibri", rtl=rtl)
    book.wb = wb
    main = [v for v in (s.base, s.low, s.high) if v is not None]
    out = s.x.fmt if s.x.fmt and s.x.fmt != "General" else K._format(main, "number")
    if len({K._shown(v, out) for v in main}) < len(set(main)):               # two that differ don't read the same
        out = max((K._whole(float(f"{v:.6g}"), out) for v in main), key=len)
    show = lambda v: "-" if v is None else K._shown(v, out)
    kept, own = kept or [], (s.x.sheet, place(*s.x.key).rpartition("!")[2])
    at = next((k for k, p in enumerate(kept) if p.result == own), len(kept))
    sh = K.Sheet(book, wb.create_sheet(t("Cases")))
    for p in kept[:at]:
        _again(K, sh, p)
    sh.begin(t("{0}: {1} today, {2} in the low case and {3} in the high case").format(s.label, *(show(v) for v in (s.base, s.low, s.high))),
                    t("The low case is the lowest result that the values below give together, the high case the highest. All else is as in the workbook." if s.ends else
                      "The values below give the lower result in the low case and the higher one in the high case. All else is as in the workbook."))
    ws = sh.ws
    sh.row -= 1
    status = sh.row
    sh.row += 2
    form = lambda x, *vs: max((K._whole(float(f"{v:.6g}"), fmt) for v in vs if _num(v)), key=len, default=fmt) if (fmt := x.fmt if x.fmt and x.fmt != "General" else K._format([v for v in vs if _num(v)], "number") if x.num else "d mmm yyyy") else ""

    def rows(head, body, title, mark=()):
        """body: [(the row, {column: format})]"""
        tb = sh.table([t(h) for h in head], [[K._said(v) for v in (r[0], f"{r[1].sheet}, {r[1].at}", *r[2:])] for r, _ in body], title=title, mark=mark, typed=False)
        for i, (r, fmts) in enumerate(body):
            K._link(ws.cell(tb.first + i, 2), book, location=place(*r[1].key))                 # one click to the cell
            for c, fmt in fmts.items():
                if r[c] is not None and not isinstance(r[c], str):
                    ws.cell(tb.first + i, c + 1).number_format = fmt
                    sh.wide[c] = max(sh.wide[c], len(K._shown(r[c], fmt)) + 2.5)
        return tb
    body = [([c.label, c.x, c.low, c.x.v, c.high, c.reason], dict.fromkeys((2, 3, 4), form(c.x, c.low, c.x.v, c.high))) for c in s.cases]
    tb = rows(["Input", "Cell", "Low case", "Now", "High case", "Reason"], [*body, ([s.label, s.x, s.low, s.base, s.high, ""], dict.fromkeys((2, 3, 4), out))], t("Low and high case"), mark=[s.label])
    # figures of a day, and the live cells that they have to fit
    pairs = [(f"D{tb.first + i}", place(*x.key)) for i, x in enumerate([*(c.x for c in s.cases), s.x])]
    fit = ",".join(f"ABS({a}-{live})<=0.000001*MAX(1,ABS({a}))" for a, live in pairs)
    c = ws.cell(status, 1, f'=IF(IFERROR(AND({fit}),FALSE),"{t("These figures fit the workbook as it is now.")}","{t("The workbook has changed since these figures were worked out: run again.")}")')
    c.font, c.alignment = sh._font(bold=True), sh._side()
    if s.movers:
        step = max((K._whole(float(f"{d.then - s.base:.2g}"), out) for d in s.movers if _num(d.then)), key=len, default=out)
        rows(["Input", "Cell", "Now", "Moved to", "Moves the result by"],
             [([f"{d.label}{f' ({len(d.cells)} figures, each {_tenth(d)})' if len(d.cells) > 1 else ''}", d.cells[0], None if len(d.cells) > 1 else d.now, None if len(d.cells) > 1 else d.tried, d.then - s.base if _num(d.then) else str(d.then)],
               {2: form(d.cells[0], d.now, d.tried), 3: form(d.cells[0], d.now, d.tried), 4: step}) for d in s.movers], t("What it depends on most, one input moved at a time"))
    if s.turns:
        body = [([y.label, y.x, y.x.v, y.value if y.value is not None else y.why.capitalize()], dict.fromkeys((2, 3), form(y.x, y.x.v, None if y.value is None else float(f"{y.value:.4g}")))) for y in s.turns]
        tb = rows(["Input", "Cell", "Now", "Has to be"], body, t("What it takes to reach {0}, one input alone").format(figure(s.limit, s.x.fmt)))
        for r in range(tb.first - 1, tb.last + 1):
            if isinstance(ws.cell(r, 4).value, str) and r >= tb.first:         # words where the others have a figure run over the empty cells beside them
                ws.cell(r, 4).alignment = K.Alignment(horizontal="right" if rtl else "left", vertical="top", indent=1)
            else:
                ws.cell(r, 4).alignment = K.Alignment(horizontal="right", vertical="top" if r >= tb.first else "center")
        sh.wide[3] = max(len(K._shown(r[3], f[3])) + 2.5 for r, f in body if not isinstance(r[3], str)) if any(not isinstance(r[3], str) for r, _ in body) else sh.wide[2]
        sh.wide[3] = max(sh.wide[3], 13)
    if s.notes:
        sh.note(*s.notes, head=t("Notes"))
    for p in kept[at + 1:]:
        _again(K, sh, p)
    sh._finish()
    wb.defined_names[MARK] = DefinedName(MARK, attr_text=K._ref(ws, "$A$1"), hidden=True)
    return ws.title


__all__ = ["Refused", "Study", "clear", "study", "words", "write"]
