"""What the summary of a workbook's own checks (its master flag) says: is all well, and if not, which rows make it so.

No list of words tells which answer is the good one. The formula of the master does: it is worked out again (meshpool_harness/xl_eval.py) with every
row at one of its answers and then with one row at another. A master needs all its checks, so with every check holding any single row is
enough to change what it says, and with one or two failing the rest no longer matters. A row that only shows a difference holds at nought.

  1. The master stands for bad: that is told, with the rows that make it so.
  2. It stands for good: nothing is said of any row, save a question about one that it does not count.
  3. There is none, or its formula tells nothing: only FALSE and an error value are certain, and the rest is a question for the builder.

    read(wb, vals, master, sheets, judged) -> Said"""
from __future__ import annotations

import itertools
import math
from collections import Counter
from dataclasses import dataclass, field

from openpyxl.formula.tokenizer import Token
from openpyxl.utils.cell import coordinate_from_string

from engines.forge.plain_budget import _args, _tokens

HUGE = 1e9
FLIPS = 40                                        # rows of one master that are changed, one at a time
STATES = 512                                      # sets of answers that are all tried; with more, rows that answer alike go together
JUNK = "\u00a7"                                     # an answer that no formula names
COMPARES = ("=", "<>", "<", ">", "<=", ">=")


@dataclass
class Said:
    master: bool | None = None                    # does the master say that all is well; None when that can't be told
    bad: list = field(default_factory=list)       # the checks that make it say so, or the master itself; without a master those that are FALSE
    uncounted: list = field(default_factory=list) # the rows that say something else and that the master does not count
    ask: str = ""                                 # what is not certain, for the builder
    seen: int = 0                                 # how many cells answer like a check


@dataclass(frozen=True)
class Answer:
    """One answer a formula can give: a "whole" text, TRUE or FALSE, a "figure", a "part" (a text with a figure in it), or an "other", worked out."""
    kind: str
    what: object = None

    def is_(self, v) -> bool:
        if self.kind == "part":
            return isinstance(v, str) and self.what in v.casefold()
        return self.kind in ("whole", "figure") and type(v) is type(self.what) and v == self.what

    @property
    def sample(self):
        return self.what if self.kind in ("whole", "figure") else f"{self.what}3" if self.kind == "part" else 12345.5


NOUGHT, MORE, LESS = Answer("figure", 0.0), Answer("figure", HUGE), Answer("figure", -HUGE)


def _plain(v):
    return v.strip().casefold() if isinstance(v, str) else float(v) if isinstance(v, int) and not isinstance(v, bool) else v


def _leaves(toks: list) -> list[Answer]:
    if toks and toks[0].type == Token.FUNC and toks[0].value.upper() == "IF(" and toks[-1].subtype == Token.CLOSE:
        return [a for arg in _args(toks)[1:3] for a in _leaves(arg)]
    if toks and toks[0].value.upper() in ("TRUE(", "FALSE("):
        return [Answer("whole", toks[0].value.upper() == "TRUE(")]
    if len(toks) == 2 and toks[0].value == "-" and toks[1].subtype == Token.NUMBER:
        return [Answer("figure", -float(toks[1].value))]
    if len(toks) == 1 and toks[0].type == Token.OPERAND and toks[0].subtype in (Token.TEXT, Token.NUMBER, Token.LOGICAL):
        t = toks[0]
        if t.subtype == Token.NUMBER:
            return [Answer("figure", float(t.value))]
        return [Answer("whole", _plain(t.value[1:-1].replace('""', '"')) if t.subtype == Token.TEXT else t.value.upper() == "TRUE")]
    text = next((t.value[1:-1].strip().casefold() for t in toks if t.type == Token.OPERAND and t.subtype == Token.TEXT and t.value[1:-1].strip()), "")
    return [Answer("part", text)] if text else [Answer("other")]


def _as_figure(toks: list) -> bool:
    """A test turned into 1 and 0: --(B3>0), N(B3>0), (B3>0)*1, 0+(B3>0). Only a comparison outside every other call counts."""
    bare, was = toks, None
    while len(bare) != was:
        was = len(bare)
        ends = [t.value for t in bare]
        if ends[:2] == ["-", "-"]:
            bare = bare[2:]
        elif ends[-2:] in (["*", "1"], ["+", "0"], ["/", "1"], ["^", "1"]):
            bare = bare[:-2]
        elif ends[:2] in (["1", "*"], ["0", "+"]):
            bare = bare[2:]
        elif bare and (bare[0].type == Token.PAREN or bare[0].value.upper() in ("N(", "INT(", "VALUE(", "SIGN(", "ABS(")) and _closes(bare) == len(bare) - 1:
            bare = bare[1:-1]
    deep = 0
    for t in bare:
        deep += (t.subtype == Token.OPEN) - (t.subtype == Token.CLOSE)
        if not deep and t.type == Token.OP_IN and t.value in COMPARES:
            return len(bare) < len(toks)
    return False


def _closes(toks: list) -> int:
    """Where the call or the bracket that the first token opens is closed."""
    deep = 0
    for i, t in enumerate(toks):
        deep += (t.subtype == Token.OPEN) - (t.subtype == Token.CLOSE)
        if not deep:
            return i
    return -1


class _Book:
    def __init__(self, wb, vals):
        from meshpool_harness.xl_eval import Calc
        self.wb, self.vals, self.calc = wb, vals, Calc(wb, vals)
        self._known: dict = {}
        self._read: dict = {}

    def formula(self, loc) -> str:
        try:
            f = self.wb[loc[0]][loc[1]].value
        except (KeyError, ValueError):
            return ""
        return f if isinstance(f, str) and f.startswith("=") else ""

    def now(self, loc):
        try:
            v = _plain(self.vals[loc[0]][loc[1]].value)
        except (KeyError, ValueError):
            return None
        if v is None and any(a.what == "" for a in _leaves(_tokens(self.formula(loc)))):
            return ""                              # an empty text is read back as nothing
        return float(v) if isinstance(v, bool) and _as_figure(_tokens(self.formula(loc))) else v      # LibreOffice writes --(B2>0) as TRUE

    def refs(self, loc) -> set:
        from engines.forge.validate_xlsx import _master_cells
        if loc not in self._read:
            self._read[loc] = _master_cells(self.wb, loc, depth=9) if self.formula(loc) else set()
        return self._read[loc]

    def answers(self, loc) -> frozenset:
        """The answers a check cell can give; empty for a cell that gives none."""
        if loc not in self._known:
            f, now, got = self.formula(loc), self.now(loc), frozenset()
            if f and isinstance(now, bool):
                got = frozenset((Answer("whole", True), Answer("whole", False)))
            elif isinstance(now, float) and _as_figure(_tokens(f)):
                got = frozenset((Answer("figure", 1.0), Answer("figure", 0.0)))
            elif f.upper().startswith("=IF(") and now is not None:
                got = frozenset(_leaves(_tokens(f)))
                figures = [a for a in got if a.kind == "figure"]
                if len(got) < 2 or figures and {a.what for a in figures} not in ({0.0, 1.0}, {-1.0, 1.0}) or figures and len(figures) < len(got) \
                        or not figures and not any(a.kind != "other" for a in got) or self.state(loc, got) is None:
                    got = frozenset()
            self._known[loc] = got
        return self._known[loc]

    def state(self, loc, answers) -> Answer | None:
        now = self.now(loc)
        return next((a for a in answers if a.is_(now)), None) or next((a for a in answers if a.kind == "other"), None)

    def sums_up(self, loc) -> bool:
        """A cell that only reads the answers of others: the total of a block of checks."""
        read = self.refs(loc)
        return any(self.answers(x) for x in read) and all(self.answers(x) or not self.formula(x) for x in read)

    def run(self, loc, changes: dict, formula: str = ""):
        from meshpool_harness.xl_eval import Unsupported, XlError
        self.calc.reset()
        self.calc.over.update(changes)
        try:
            return _plain(self.calc.run(formula or self.formula(loc)[1:], loc[0]))
        except (Unsupported, XlError, RecursionError, TypeError, ValueError, KeyError, IndexError, OverflowError):
            return None

    def after(self, loc, changes: dict) -> dict:
        """The changes and what they do to the cells between them and loc, 3,000 cells at most."""
        changes, been = dict(changes), set()

        def walk(at):
            for x in sorted(self.refs(at)):
                if x in changes or x in been or not self.formula(x) or len(been) > 3000:
                    continue
                been.add(x)
                walk(x)
                if self.refs(x) & changes.keys() and (new := self.run(x, changes)) is not None and new != self.now(x):
                    changes[x] = new
        try:
            walk(loc)
        except RecursionError:
            pass
        return changes


def _inputs(b: _Book, master, sheets) -> tuple[dict, list]:
    """What a master sums up: ({row: its answers}, the counts and totals between them and it, the ones it reads last first). A check typed as a
    word on a checks sheet can say what the others say."""
    rows, typed, gaps, between, todo, been = {}, [], [], [], [(master, 0)], {master}
    while todo:
        loc, deep = todo.pop(0)
        for x in sorted(b.refs(loc) - been):
            been.add(x)
            if b.answers(x) and not b.sums_up(x):
                rows[x] = sorted(b.answers(x), key=repr)
            elif b.formula(x) and deep < 4 and (b.answers(x) or any(b.answers(y) or b.formula(y) and any(map(b.answers, b.refs(y))) for y in b.refs(x))):
                between.append(x)
                todo.append((x, deep + 1))
            elif x[0] in sheets and not b.formula(x) and isinstance(b.now(x), (str, bool)):
                typed.append(x)
            elif isinstance(b.now(x), float) and b.formula(x) and _apart(b, x):
                gaps.append(x)
    named = {_plain(t.value[1:-1]) for x in [master, *between] for t in _tokens(b.formula(x)) if t.type == Token.OPERAND and t.subtype == Token.TEXT}
    if typed and (words := sorted({b.now(x) for x in typed} | named | {a.what for p in rows.values() for a in p if a.kind == "whole"}, key=repr)[:6]):
        rows.update({x: [Answer("whole", w) for w in dict.fromkeys([*words, b.now(x), JUNK])] for x in typed})
    if len(gaps) <= 200:
        rows.update({x: [NOUGHT, MORE, LESS] for x in gaps})
    return rows, between


def _apart(b: _Book, loc, deep: int = 0) -> bool:
    """A figure that is a difference: its formula takes something away, or that of a cell it reads."""
    return any(t.type == Token.OP_IN and t.value == "-" for t in _tokens(b.formula(loc))) \
        or deep < 3 and any(_apart(b, x, deep + 1) for x in sorted(b.refs(loc))[:12] if b.formula(x))


def _left_out(b: _Book, rows, master, judged: set) -> list:
    """The checks above and below those of the master, in one block with them and with the same answers, that it does not read."""
    known, out = set(rows), []
    for loc in rows:
        col, row = coordinate_from_string(loc[1])
        for step in (1, -1):
            r = row + step
            while r > 0 and (x := (loc[0], f"{col}{r}")) not in known and x != master and x not in judged \
                    and b.answers(x) and b.answers(x) == b.answers(loc) and not b.refs(x) & known:
                known.add(x)
                out.append(x)
                r += step
    return out


def _by_a_difference(b: _Book, loc, compared: bool = False) -> Answer | None:
    """What a check says when two figures agree: with a huge difference between them, either way, it says something else. compared: "=" and "<>" count
    as well as ABS( ). The difference has to be huge then: a change that stands on both sides of it takes itself away."""
    from engines.forge.validate_xlsx import _master_cells
    toks, size = _tokens(b.formula(loc)), []
    text = lambda ts: "".join(x.value for x in ts)  # noqa: E731
    for i, t in enumerate(toks):
        if t.type == Token.FUNC and t.value.upper() == "ABS(":
            size += ["ABS(" + text(arg) + ")" for arg in _args(toks[i:])[:1]]
    if compared:
        test = _args(toks)[0] if toks and toks[0].value.upper() in ("IF(", "N(") else [t for t in toks if t.value != "-" or t.type != Token.OP_PRE]
        test = test[1:-1] if len(test) > 2 and test[0].type == Token.PAREN and test[-1].type == Token.PAREN else test
        at = [i for i, t in enumerate(test) if t.type == Token.OP_IN and t.value in COMPARES]
        if len(at) == 1 and test[at[0]].value in ("=", "<>"):
            size.append(f"({text(test[:at[0]])})-({text(test[at[0] + 1:])})")
    for gap in size:
        for y in sorted(_master_cells(b.wb, loc, depth=9, formula="=" + gap)):
            if isinstance(b.now(y), float) and isinstance(far := b.run(loc, {y: HUGE}, gap), float) and abs(far) > HUGE / 1000:
                far = [b.run(loc, {y: v}) for v in (HUGE, -HUGE)]
                if far[0] is not None and far[0] == far[1]:
                    return next((a for a in b.answers(loc) if not a.is_(far[0])), None) if len(b.answers(loc)) == 2 else None
    return None


class _Master:
    """The master worked out again with its rows at other answers."""
    def __init__(self, b: _Book, loc, judged: set, sheets):
        self.b, self.loc = b, loc
        self.rows, self.between = _inputs(b, loc, sheets)
        self.beside = _left_out(b, self.rows, loc, judged)
        self._said: dict = {}
        self.good = None                           # what it says when all is well
        self.at: dict = {}                         # {row: an answer that holds}

    def says(self, state: dict):
        """What it says with the rows at these answers, None when that can't be worked out."""
        key = tuple(state.get(x) for x in self.rows)
        if key not in self._said:
            changes = {x: a.sample for x, a in state.items()}
            for x in reversed(self.between):
                changes[x] = self.b.run(x, changes)
                if changes[x] is None:
                    self._said[key] = None
                    return None
            self._said[key] = self.b.run(self.loc, changes)
        return self._said[key]

    def _states(self):
        """The sets of answers to look at: all of them, or for many rows those where the ones that answer alike say the same."""
        n = math.prod(map(len, self.rows.values()))
        every = lambda: [dict(zip(self.rows, one)) for one in itertools.product(*self.rows.values())]  # noqa: E731
        if n <= STATES:
            yield every()
            return
        kinds = list(dict.fromkeys(map(tuple, self.rows.values())))
        alike = [{x: dict(zip(kinds, one))[tuple(p)] for x, p in self.rows.items()} for one in itertools.islice(itertools.product(*kinds), 32)]
        now = {x: self.state(x) for x in self.rows}
        some = list(self.rows)[::max(1, len(self.rows) // FLIPS)]
        yield alike
        yield [now, *({**now, x: a} for x in some for a in self.rows[x] if a != now[x])][:FLIPS * 2]      # as it stands, and with one row changed
        if n <= STATES * 8:
            yield every()

    def state(self, x) -> Answer:
        now = self.b.now(x)
        if NOUGHT in self.rows[x] and MORE in self.rows[x]:
            return Answer("figure", now)
        return next((a for a in self.rows[x] if a.is_(now)), None) or next((a for a in self.rows[x] if a.kind == "other"), None) or Answer("whole", now)

    def read(self) -> set:
        """Finds what it says when all is well (good, at). -> all that it may be, when its formula leaves more than one open."""
        now, again = self.b.now(self.loc), self.b.run(self.loc, {x: v for x in self.b.refs(self.loc) if isinstance(v := self.b.now(x), float)})
        if again != now and not (isinstance(now, float) and isinstance(again, float) and math.isclose(now, again, abs_tol=1e-6)):
            return set()                           # our calculator reads this formula in another way than the office program does
        some = list(self.rows)[::max(1, len(self.rows) // FLIPS)]
        for states in self._states():
            seen = []
            for st in states:
                if (whole := self.says(st)) is not None:
                    seen.append((st, whole, {x: [self.says({**st, x: a}) != whole for a in self.rows[x] if a != st[x]] for x in some}))
            counts = [x for x in some if any(any(turn[x]) for _, _, turn in seen)]
            tight = [(sum(t.count(False) for x, t in turn.items() if x in counts), st, whole) for st, whole, turn in seen if counts and all(any(turn[x]) for x in counts)]
            if not tight:
                continue
            best = [(st, whole) for n, st, whole in tight if n == min(t[0] for t in tight)]
            if any(MORE in self.rows[x] for x in counts) and any(isinstance(whole, float) for _, whole in best):
                return set()                       # the smallest of some figures, or their sum: a figure like them, and no answer
            if len({repr(whole) for _, whole in best}) == 1 and len(counts) > 1:
                return self._is(best)
            return self._between([(st, whole) for _, st, whole in tight], counts)
        return set()

    def _is(self, best: list) -> set:
        self.good = best[0][1]
        self.at = min((st for st, _ in best), key=lambda st: sum(st[x] != self.state(x) for x in self.rows))
        return {self.good}

    def _between(self, tight: list, counts: list) -> set:
        """Each row counts for itself (a sum of faults), or there is one row: then a row that compares two figures tells which way round it is."""
        kind = lambda x: tuple(self.rows[x])  # noqa: E731
        even = [(st, w) for st, w in tight if len({(kind(x), st[x]) for x in counts}) == len({kind(x) for x in counts})]
        agree = {kind(x): NOUGHT for x in counts if MORE in self.rows[x]}
        for x in [*counts, *self.beside]:
            if (own := _by_a_difference(self.b, x, True)) is not None:
                agree.setdefault(tuple(sorted(self.b.answers(x), key=repr)), own)
        told = [(st, w) for st, w in even if all(st[x] == agree[kind(x)] for x in counts if kind(x) in agree)] if agree else even
        if len({repr(w) for _, w in told}) == 1 and (len(told) < len(even) or len(even) == 1):
            return self._is(told)
        return {w for _, w in told} if len({repr(w) for _, w in told}) > 1 else set()

    def holds_with(self, x, a: Answer) -> bool:
        return self.says({**self.at, x: a}) == self.good


def _is_error(v) -> bool:
    return v in ("#n/a", "#div/0!", "#value!", "#ref!", "#name?", "#num!", "#null!")


def read(wb, vals, master, sheets: list, judged: set) -> Said:
    """master: its (sheet, cell), None without one; sheets: the checks sheets; judged: the rows under them that are a matter of opinion."""
    b = _Book(wb, vals)
    rows = [x for s in sheets for row in wb[s].iter_rows() for c in row if c.value is not None and (x := (s, c.coordinate)) != master and x not in judged]
    certain = lambda x: b.now(x) is False and _by_a_difference(b, x, True) != Answer("whole", False) or _is_error(b.now(x))  # noqa: E731
    out = Said(seen=sum(bool(b.answers(x)) or isinstance(b.now(x), bool) for x in rows))
    m = _Master(b, master, judged, sheets) if master and b.formula(master) else None
    may = m.read() if m and m.rows else set()
    said = b.now(master) if master else None
    name = f"{master[0]}!{master[1]}" if master else ""
    if m and m.good is None and not m.rows and (good := _by_a_difference(b, master, True)) is not None:       # the master compares two figures itself
        out.master, out.seen = b.state(master, b.answers(master)) == good, out.seen + 1
        out.bad = [] if out.master else [master]
        return out
    if m and (_is_error(said) or m.good is None and may and said not in may):                                 # whichever way round it is, not all is well
        out.master, out.bad, out.seen = False, [x for x in sorted(b.refs(master)) if _is_error(b.now(x))] or [master], out.seen + len(m.rows)
        return out
    if m is None or m.good is None:
        out.bad = [x for x in ([master] if master and certain(master) else []) or rows if certain(x)]
        out.master = False if master and certain(master) else None
        if not out.bad and master and said is not None and not isinstance(said, bool):
            out.ask = f"{name} says '{vals[master[0]][master[1]].value}', and its formula does not tell whether that means that every check holds. Let it read each check, so that one that fails changes it."
        return out
    out.master, out.seen = said == m.good, out.seen + len(m.rows)
    differ = [x for x in m.rows if (own := _by_a_difference(b, x)) is not None and own in m.rows[x] and not m.holds_with(x, own)]
    failing = [] if out.master else [x for x in m.rows if not m.holds_with(x, m.state(x))]
    if not differ and len(failing) == len(m.rows) > 1 and not any(certain(x) or MORE in m.rows[x] or _by_a_difference(b, x, True) is not None for x in failing):
        x = failing[0]                             # every check fails at once, or none does and one that holds is enough for it
        out.master, out.ask = None, (f"{name} says '{said}' while every check says what {x[0]}!{x[1]} says, '{b.now(x)}', and it would say '{m.good}' if every one said something else. "
                                     "Is the summary the wrong way round?")
        return out
    if differ:                                     # it would call all well when a check finds a huge difference: it may be the wrong way round
        x = differ[0]
        out.master, out.ask = None, (f"{name} says '{m.good}' when {x[0]}!{x[1]} says '{m.at[x].sample}', which is what that check says when its two figures are far apart. "
                                     "Is the summary the wrong way round?")
        return out
    if not out.master:
        out.bad = failing or [master]
    usual = Counter(b.now(x) for x in m.rows)
    for x, p in m.rows.items():
        now = b.now(x)
        if not isinstance(now, str) or not now or x in out.bad or sum(m.holds_with(x, a) for a in p if a.what != JUNK) < 2 or not m.holds_with(x, Answer("whole", JUNK)):
            continue                               # the formula names it, or it is the one answer that holds
        most = max(n for v, n in usual.items() if v != now) if len(usual) > 1 else 0
        if usual[now] < most or usual[now] == most and not any(a.is_(now) for y, q in m.rows.items() if y != x for a in q):
            out.uncounted.append(x)
    for x in m.beside:
        a = next((a for a in b.answers(x) if a.is_(b.now(x))), None)
        if a and not any(m.holds_with(y, a) for y in m.rows if b.answers(y) == b.answers(x)):
            out.uncounted.append(x)
    return out
