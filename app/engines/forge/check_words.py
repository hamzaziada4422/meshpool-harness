"""What the rows of a checks sheet and its master flag say, in whatever words or figures they answer: "yes" and "no", TRUE and FALSE, 1 and 0,
"level" and "out by 3".

Which answer means that a check holds is seen, not read. The master is worked out again with every row at one answer and then with one row at another:
a master that holds needs them all. A row that allows a difference for rounding is given a huge one. The formulas are run by the app's own calculator
(meshpool_harness/xl_eval.py); one it does not know tells nothing.

    read(wb, vals, master, sheets, judged) -> Said"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from openpyxl.formula.tokenizer import Token
from openpyxl.utils.cell import coordinate_from_string

from engines.forge.plain_budget import _OPEN, _args, _tokens, verdict

HUGE = 1e9
FLIPS = 40                                        # rows of one master that are made to fail, one at a time


@dataclass
class Said:
    rows: dict = field(default_factory=dict)      # {(sheet, cell): does the check hold}; a row that can't be told is not in it
    left: dict = field(default_factory=dict)      # the same for the rows beside them that the master does not read
    master: bool | None = None                    # does the master say that all is well
    seen: set = field(default_factory=set)        # every cell that answers like a check
    note: str = ""                                # what the master does, when it can't be told which answer is the good one
    apart: dict = field(default_factory=dict)     # {what they say: the checks}: they differ, so some fail, and the master reads only a part of them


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


def _not_run(text) -> bool:
    """No answer: empty, a dash, "n/a", "pending". A tick and a cross are answers."""
    return isinstance(text, str) and bool(_OPEN.match(text)) and (any(map(str.isalnum, text)) or not text.strip(" -\u2013\u2014."))


def _plain(v):
    return v.strip().casefold() if isinstance(v, str) else float(v) if isinstance(v, int) and not isinstance(v, bool) else v


def _leaves(toks: list) -> list[Answer]:
    if toks and toks[0].type == Token.FUNC and toks[0].value.upper() == "IF(" and toks[-1].subtype == Token.CLOSE:
        return [a for arg in _args(toks)[1:3] for a in _leaves(arg)]
    if toks and toks[0].value.upper() in ("TRUE(", "FALSE("):
        return [Answer("whole", toks[0].value.upper() == "TRUE(")]
    if len(toks) == 1 and toks[0].type == Token.OPERAND and toks[0].subtype in (Token.TEXT, Token.NUMBER, Token.LOGICAL):
        t = toks[0]
        if t.subtype == Token.NUMBER:
            return [Answer("figure", float(t.value))]
        return [Answer("whole", _plain(t.value[1:-1].replace('""', '"')) if t.subtype == Token.TEXT else t.value.upper() == "TRUE")]
    text = next((t.value[1:-1].strip().casefold() for t in toks if t.type == Token.OPERAND and t.subtype == Token.TEXT and t.value[1:-1].strip()), "")
    return [Answer("part", text)] if text else [Answer("other")]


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
            return _plain(self.vals[loc[0]][loc[1]].value)
        except (KeyError, ValueError):
            return None

    def refs(self, loc) -> set:
        from engines.forge.validate_xlsx import _master_cells
        if loc not in self._read:
            self._read[loc] = _master_cells(self.wb, loc, depth=9) if self.formula(loc) else set()
        return self._read[loc]

    def answers(self, loc) -> frozenset:
        """The answers a check cell can give; empty for a cell that gives none, or that says now that it was not run."""
        if loc not in self._known:
            f, now, got = self.formula(loc), self.now(loc), frozenset()
            if f and isinstance(now, bool):
                got = frozenset((Answer("whole", True), Answer("whole", False)))
            elif f.upper().startswith("=IF(") and now is not None and not _not_run(now):
                got = frozenset(a for a in _leaves(_tokens(f)) if not _not_run(a.what))
                figures = [a for a in got if a.kind == "figure"]
                if len(got) < 2 or figures and {a.what for a in figures} != {0.0, 1.0} or figures and len(figures) < len(got) \
                        or not figures and not any(a.kind != "other" for a in got) or self.state(loc, got) is None:
                    got = frozenset()
            self._known[loc] = got
        return self._known[loc]

    def state(self, loc, answers) -> Answer | None:
        now = self.now(loc)
        return next((a for a in answers if a.is_(now)), None) or next((a for a in answers if a.kind == "other"), None)

    def says(self, loc) -> bool:
        return bool(self.answers(loc)) or verdict(self.vals[loc[0]][loc[1]].value if self.now(loc) is not None else None, self.formula(loc)) is not None

    def sums_up(self, loc) -> bool:
        """A cell that only reads the answers of others: the total of a block of checks."""
        read = self.refs(loc)
        return any(self.says(x) for x in read) and all(self.says(x) or not self.formula(x) for x in read)

    def run(self, loc, changes: dict, formula: str = ""):
        from meshpool_harness.xl_eval import Unsupported, XlError
        self.calc.reset()
        self.calc.over.update(changes)
        try:
            return _plain(self.calc.run(formula or self.formula(loc)[1:], loc[0]))
        except (Unsupported, XlError, RecursionError, TypeError, ValueError, KeyError, IndexError, OverflowError):
            return None


def _rows_of(b: _Book, master) -> tuple[list, list]:
    """The checks a master reads, and the counts and totals between them and it, the ones it reads last first."""
    rows, between, todo, been = [], [], [(master, 0)], {master}
    while todo:
        loc, deep = todo.pop(0)
        for x in sorted(b.refs(loc) - been):
            been.add(x)
            if b.says(x) and not b.sums_up(x):
                rows.append(x)
            elif b.formula(x) and deep < 4 and (b.says(x) or any(b.says(y) or b.formula(y) and any(map(b.says, b.refs(y))) for y in b.refs(x))):
                between.append(x)
                todo.append((x, deep + 1))
    return rows, between


def _left_out(b: _Book, rows: list, master, judged: set) -> list:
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


def _by_a_difference(b: _Book, loc) -> Answer | None:
    """The good answer of a check that allows a small difference: with a huge one, either way, it gives the other. The difference has to be huge
    then: a change that stands on both sides of it takes itself away."""
    from engines.forge.validate_xlsx import _master_cells
    answers, toks, size = b.answers(loc), _tokens(b.formula(loc)), []
    for i, t in enumerate(toks):
        if t.type == Token.FUNC and t.value.upper() == "ABS(":
            size += ["ABS(" + "".join(x.value for x in arg) + ")" for arg in _args(toks[i:])[:1]]
    for y, gap in [(y, gap) for gap in size for y in sorted(_master_cells(b.wb, loc, depth=9, formula="=" + gap))] if len(answers) == 2 else ():
        if isinstance(b.now(y), float) and isinstance(far := b.run(loc, {y: HUGE}, gap), float) and far > HUGE / 1000:
            far = [next((a for a in answers if a.is_(v)), None) for v in (b.run(loc, {y: HUGE}), b.run(loc, {y: -HUGE}))]
            if far[0] and far[0] == far[1]:
                return next(a for a in answers if a != far[0])
    return None


def _plainly(a: Answer) -> bool | None:
    return verdict(a.what) if a.kind == "whole" and isinstance(a.what, str) else None


class _Master:
    """The master worked out again with its rows at other answers."""
    def __init__(self, b: _Book, loc, rows: list, between: list):
        self.b, self.loc, self.rows, self.between = b, loc, rows, between

    def with_(self, state: dict):
        changes = {loc: a.sample for loc, a in state.items()}
        for x in reversed(self.between):
            changes[x] = self.b.run(x, changes)
            if changes[x] is None:
                return None
        return self.b.run(self.loc, changes)

    def needs(self, state: dict) -> dict | None:
        """{answers: the good ones} when one row at another answer is enough for the master to say something else, None when it is not."""
        whole = self.with_(state)
        if whole is None or whole is False or isinstance(whole, str) and verdict(whole) is False:
            return None
        good: dict = {}
        for loc in self.rows[::max(1, len(self.rows) // FLIPS)]:
            pair = self.b.answers(loc)
            same = {a for a in pair if a == state[loc] or self.with_({**state, loc: a}) == whole}
            if same == pair or good.setdefault(pair, same) != same:
                return None
        return good


def _good_answers(b: _Book, master: _Master | None, rows: list) -> tuple[dict, bool, set]:
    """{the answers of a row: the good ones among them}, whether only the master's formula tells which they are, and those that a difference tells."""
    pairs = list(dict.fromkeys(b.answers(x) for x in rows))
    sure, sized = {}, set()
    for pair in pairs:
        by_words = {a for a in pair if _plainly(a)} if any(_plainly(a) is False for a in pair) or len(pair) == 2 else set()
        by_size = {a for x in rows if b.answers(x) == pair and (a := _by_a_difference(b, x))}
        if len(by_size) == 1:
            sized.add(pair)
        if by_size or by_words:
            sure[pair] = by_size if pair in sized else by_words
    seen = []
    if master and len(rows) > 1:
        for one in itertools.islice(itertools.product(*(sorted(p, key=repr) for p in pairs)), 64):
            at = dict(zip(pairs, one))
            if all(a in sure.get(p, (a,)) for p, a in at.items()) and (got := master.needs({x: at[b.answers(x)] for x in rows})) and got not in seen:
                seen.append(got)
    good = {**(seen[0] if len(seen) == 1 else {}), **sure}
    for pair in pairs:
        if pair not in good and (true := Answer("whole", True)) in pair:
            good[pair] = sure[pair] = {true}
    return {p: g for p, g in good.items() if g}, any(p not in sure for p in good), sized


def read(wb, vals, master, sheets: list, judged: set) -> Said:
    """master: its (sheet, cell), None without one; sheets: the checks sheets; judged: the rows under them that are a matter of opinion."""
    b = _Book(wb, vals)
    rows, between = _rows_of(b, master) if master and b.formula(master) else ([], [])
    reads = bool(rows)
    if not reads:                                  # a typed master, or one whose references can't be followed: every check of the sheets
        rows = [x for s in sheets for row in wb[s].iter_rows() for c in row if c.value is not None and (x := (s, c.coordinate)) != master
                and x not in judged and b.says(x) and Answer("figure", 1.0) not in b.answers(x)]
    left = _left_out(b, rows, master, judged)
    asked = [x for x in rows if b.answers(x)]
    m = _Master(b, master, asked, between) if reads and asked else None
    good, only_master, sized = _good_answers(b, m, asked)

    def holds(x) -> bool | None:
        shown = vals[x[0]][x[1]].value
        if master and not reads and b.answers(x) not in sized and verdict(shown) is None:
            return None                            # a typed master is held against the plain answers only
        if b.answers(x) in good:
            return b.state(x, b.answers(x)) in good[b.answers(x)]
        return verdict(shown, b.formula(x))
    out = Said({x: h for x in rows if (h := holds(x)) is not None}, {x: h for x in left if (h := holds(x)) is not None}, None, {*rows, *left})
    if master:
        whole = m.with_({x: next(iter(good[b.answers(x)])) for x in asked}) if m and all(b.answers(x) in good for x in asked) else None
        said = b.now(master)
        out.master = said == whole if whole is not None else verdict(vals[master[0]][master[1]].value, b.formula(master))
        if out.master is None and isinstance(said, str) and said == "true":
            out.master = True
    if left and not out.rows and not out.left:     # which answer is the good one is not known, but alike checks that differ do not all hold
        for x in [*asked, *left]:
            out.apart.setdefault(str(vals[x[0]][x[1]].value), []).append(x)
        out.apart = out.apart if len(out.apart) == 2 and {b.answers(x) for x in [*asked, *left]} == {b.answers(left[0])} else {}
    if only_master and out.rows and not any(out.rows.values()):     # every check fails at once: then the master may be the one that is the wrong way round
        x = asked[0]
        other = next(a.sample for a in b.answers(x) if a in good.get(b.answers(x), ()))
        out.note = (f"{master[0]}!{master[1]} says '{vals[master[0]][master[1]].value}' while every check says '{vals[x[0]][x[1]].value}', and it would say "
                    f"'{whole}' if every one said '{other}'. If '{vals[x[0]][x[1]].value}' means that a check holds, the master is the wrong way round.")
        out.rows, out.left, out.master = {}, {}, None
    return out
