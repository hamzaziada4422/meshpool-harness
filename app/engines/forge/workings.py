"""Every line about the user's table, with its working shown and run.

Rules in code know the ways a line has been worked out from a table before; a new subject says it another way. On 24 subjects they had
not seen they called a true line false more than one time in four, and let half of the false ones through (25 Dec 2026). So a model
says how each line is worked out, as a small sum over the rows, and never does the sum: code runs it on the table. The model reads the
line with its figures taken out ("sold [n1] units"), so it cannot bend the sum to the figure that stands there.

    judge(slides, src, ask, known)     # `known` gets {(slide, line): Verdict}: "true", "false" (and what the table gives), or "" when open
"""
from __future__ import annotations

import ast
import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from . import whole

PART = 12                                                   # lines per call
GIVEN = 12_000                                              # characters of the request and the files' words that go with the tables
NOBODY = "neither the table nor the request says it"
STEPS = 400_000                                             # of one sum

PROMPT = """You show how each line of a slide deck is worked out from the user's tables. You never judge a line and never do the sum
yourself: code runs what you write on every row and compares it with the line.

The figures of a line are hidden: [n1], [n2] stand for them. Write what the line SAYS, in its plain meaning, even when you can see in the
table that it is wrong. Never change the line's meaning to make it fit.

Write each sum as one Python expression. T1, T2 are lists of rows; r["Column name"] is a cell: a number (12.4k, 1.2m and a column headed
"USD k" are already whole numbers: 12400, 1200000; 40% is 40), a text, a date as "2026-03-31", or None when empty. Rows keep the order
of the table, so T1[-1] is the last. Never divide by 1,000 or 1,000,000 to change the unit: a hidden figure is a whole number too, so
"AED [n1]m" is in dirhams. You may use sum, len, next, min, max, avg, median, abs, round, sorted, count, any, all, set, list, range,
zip, enumerate, lambda, comprehensions, and .lower() .startswith() .endswith(). Give shares, rates and changes as percentages (times 100).

Lines with the same first number stand on one slide, in order: "that" and "it" speak of the line before.

For each line give:
- "n": for every hidden figure, the sum that gives it: {"n1": "sum(r[\"Sales\"] for r in T1)"}. A sum may use another hidden figure by its
  name: "n1 shops sold over n2" is {"n1": "len([r for r in T1 if r[\"Sales\"] > n2])"}. A figure that is only a limit ("above n1") gets
  no sum: write it in a test. A figure that GIVEN states in so many words and the tables do not hold: "given".
- "tests": everything else the line says, each an expression that is True or False: which row is the highest or lowest, that one is above
  or below another, that something rose, fell or doubled, "all", "none", "only", "most", numbers in words ("three sites"), a status, an
  owner, a date, a limit ("r[\"Rate\"] > n1"). Words like "nearly half" or "about twice" are a fair range (45 to 50; 1.8 to 2.2).
  When the line says "highest", test it against every row or group it is compared with, not two of them.
- "outside": the words of the line that state as a fact something neither the tables nor GIVEN say: a cause, a decision, an event, a
  plan already agreed, a comparison with a market or a year that is not there. "" when there is none. Advice, a request, an opinion or
  what a column plainly means is not outside.
- "proposed": the hidden figures that are a target or a limit the line suggests, not a fact: ["n2"].

Return ONLY JSON: {"lines": [{"id": "3", "n": {}, "tests": [], "outside": "", "proposed": []}]}, one entry for every line."""

_WORDS = {"sum", "next", "reversed", "bool", "len", "min", "max", "avg", "median", "abs", "round", "sorted", "count", "any", "all", "set", "list", "range", "zip", "enumerate", "float", "int", "str", "tuple", "dict"}
_METHODS = {"lower", "upper", "strip", "startswith", "endswith", "split", "count", "index", "get", "values", "keys", "items"}
_SCALE = re.compile(r"(?i)(?:\b(?:USD|EUR|AED|SAR|GBP|EGP|QAR|KWD|CHF|INR|JPY)|[$€£(])\s*(k|'?000s?|thousands?|m|mn|mln|millions?|bn?|billions?)\b|\bin (thousand|million|billion)s?\b|\((k|m|mn|bn|'000)\)|(?<=[a-zA-Z\d])[_ ](?-i:(k|mn|bn|000s?|thousands?|millions?|billions?))$")


@dataclass
class Verdict:
    says: str = ""                                          # "true", "false" or "": not settled
    why: str = ""
    proposed: tuple = ()


class Unclear(Exception):
    """The sum cannot be run: it says nothing of the line."""


# ---- the tables
def _scale(name: str) -> float:
    m = _SCALE.search(name)
    w = next((g for g in m.groups() if g), "").lower().strip("'") if m else ""
    if re.search(r"(?i)%|percent|\bratio\b", name):
        return 1.0
    return 1e3 if w[:1] in ("k", "t", "0") else 1e6 if w[:1] == "m" else 1e9 if w[:1] == "b" else 1.0


def cells(rows: list[dict]) -> list[dict]:
    """The rows as numbers in whole units, dates that sort, and words."""
    out: list[dict] = [{} for _ in rows]
    for c in rows[0] if rows else []:
        vals = [r.get(c) for r in rows]
        full = [v for v in vals if v is not None and str(v).strip() not in ("", "-", "n/a", "N/A")]
        nums, days = [whole.number(v) for v in vals], [whole.day(v) for v in vals]
        numeric = full and sum(x is not None for x in nums) >= 0.8 * len(full)
        for r, v, x, d in zip(out, vals, nums, days):
            empty = v is None or str(v).strip() in ("", "-", "n/a", "N/A")
            written = bool(re.search(r"(?i)\d\s*(?:k|m|mn|bn|b|thousand|million|billion)\b", str(v or "")))
            r[c] = None if empty else x * (1 if written else _scale(c)) if numeric and x is not None else \
                d.isoformat() if d and re.search(r"\d.*\d{4}|\d{4}.*\d", str(v)) and re.search(r"\d{4}-\d\d-\d\d|\d{1,2}[ /.-]\w+[ /.-]\d{4}", str(v)) else str(v).strip()
    return out


# ---- one sum, run without Python's own eval: only what is written here can happen
class _Run:
    def __init__(self, names: dict):
        self.names, self.steps, self.read = names, 0, False

    def __call__(self, text: str):
        if len(text) > 1500:
            raise Unclear("too long")
        try:
            return self.of(ast.parse(text.strip(), mode="eval").body, {})
        except Unclear:
            raise
        except RecursionError as e:
            raise Unclear("too deep") from e
        except (SyntaxError, ValueError, TypeError, KeyError, IndexError, ZeroDivisionError, AttributeError, OverflowError, StopIteration, MemoryError) as e:
            raise Unclear(f"{type(e).__name__}: {e}") from e

    def of(self, n, env: dict):
        self.steps += 1
        if self.steps > STEPS:
            raise Unclear("too many steps")
        f = getattr(self, "_" + type(n).__name__, None)
        if f is None:
            raise Unclear(f"{type(n).__name__} is not allowed")
        return f(n, env)

    def _Constant(self, n, env):
        if isinstance(n.value, (int, float, str, bool, type(None))):
            return n.value
        raise Unclear("a constant of another kind")

    def _Name(self, n, env):
        if n.id in env:
            return env[n.id]
        if n.id in self.names:
            self.read |= bool(re.fullmatch(r"T\d+", n.id))
            return self.names[n.id]
        raise Unclear(f"no {n.id}")

    def _Tuple(self, n, env):
        return tuple(self.of(x, env) for x in n.elts)

    def _List(self, n, env):
        return [self.of(x, env) for x in n.elts]

    def _Set(self, n, env):
        return {_key(self.of(x, env)) for x in n.elts}

    def _Dict(self, n, env):
        return {self.of(k, env): self.of(v, env) for k, v in zip(n.keys, n.values)}

    def _IfExp(self, n, env):
        return self.of(n.body if self.of(n.test, env) else n.orelse, env)

    def _BoolOp(self, n, env):
        v = None
        for x in n.values:
            v = self.of(x, env)
            if bool(v) != isinstance(n.op, ast.And):
                return v
        return v

    def _UnaryOp(self, n, env):
        v = self.of(n.operand, env)
        return not v if isinstance(n.op, ast.Not) else -v if isinstance(n.op, ast.USub) else +v

    def _BinOp(self, n, env):
        a, b, op = self.of(n.left, env), self.of(n.right, env), type(n.op)
        if isinstance(a, (set, frozenset)) and isinstance(b, (set, frozenset)) and op in (ast.Sub, ast.BitAnd, ast.BitOr):
            return a - b if op is ast.Sub else a & b if op is ast.BitAnd else a | b
        if op is ast.Add and type(a) is type(b) and isinstance(a, (list, tuple, str)):
            return a + b
        if not all(isinstance(x, (int, float)) for x in (a, b)):
            raise Unclear("a sum with an empty cell or words")
        if op not in (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod) and not (op is ast.Pow and abs(b) <= 12):
            raise Unclear("an operation that is not allowed")
        return a + b if op is ast.Add else a - b if op is ast.Sub else a * b if op is ast.Mult else a / b if op is ast.Div else a // b if op is ast.FloorDiv else a % b if op is ast.Mod else float(a) ** b

    def _Compare(self, n, env):
        a = self.of(n.left, env)
        for op, c in zip(n.ops, n.comparators):
            b = self.of(c, env)
            if not _holds(type(op), a, b):
                return False
            a = b
        return True

    def _Subscript(self, n, env):
        v = self.of(n.value, env)
        if isinstance(n.slice, ast.Slice):
            s = [None if x is None else self.of(x, env) for x in (n.slice.lower, n.slice.upper, n.slice.step)]
            return v[slice(*s)]
        k = self.of(n.slice, env)
        if isinstance(v, dict) and isinstance(k, str) and k not in v:
            like = [c for c in v if isinstance(c, str) and _key(c) == _key(k)]
            if len(like) != 1:
                raise Unclear(f"no column {k}")
            k = like[0]
        return v[k]

    def _Attribute(self, n, env):
        raise Unclear("only the methods named may be used")

    def _Lambda(self, n, env):
        names = [a.arg for a in n.args.args]
        return lambda *vals: self.of(n.body, {**env, **dict(zip(names, vals))})

    def _loop(self, n, env, make):
        def go(gens, env):
            if not gens:
                yield make(env)
                return
            g = gens[0]
            for v in self.of(g.iter, env):
                self.steps += 1
                if self.steps > STEPS:
                    raise Unclear("too many steps")
                inner = dict(env)
                _bind(g.target, v, inner)
                if all(self.of(c, inner) for c in g.ifs):
                    yield from go(gens[1:], inner)
        return go(n.generators, env)

    def _ListComp(self, n, env):
        return list(self._loop(n, env, lambda e: self.of(n.elt, e)))

    def _GeneratorExp(self, n, env):
        return list(self._loop(n, env, lambda e: self.of(n.elt, e)))

    def _SetComp(self, n, env):
        return {_key(x) for x in self._loop(n, env, lambda e: self.of(n.elt, e))}

    def _DictComp(self, n, env):
        return dict(self._loop(n, env, lambda e: (self.of(n.key, e), self.of(n.value, e))))

    def _Call(self, n, env):
        args = [x for a in n.args for x in (self.of(a.value, env) if isinstance(a, ast.Starred) else [self.of(a, env)])]
        kw = {k.arg: self.of(k.value, env) for k in n.keywords if k.arg in ("key", "reverse", "default", "start")}
        if isinstance(n.func, ast.Attribute):
            v = self.of(n.func.value, env)
            if n.func.attr not in _METHODS or not isinstance(v, (str, list, tuple, dict)) or not hasattr(v, n.func.attr):
                raise Unclear(f".{n.func.attr} is not allowed")
            got = getattr(v, n.func.attr)(*args)
            return list(got) if n.func.attr in ("values", "keys", "items") else got
        if isinstance(n.func, ast.Lambda):
            return self.of(n.func, env)(*args)
        if not isinstance(n.func, ast.Name) or n.func.id not in _WORDS:
            raise Unclear("a word that is not allowed")
        return _call(n.func.id, args, kw)


def _bind(target, v, env):
    if isinstance(target, ast.Name):
        env[target.id] = v
    elif isinstance(target, (ast.Tuple, ast.List)):
        vals = list(v)
        if len(vals) != len(target.elts):
            raise Unclear("names that do not fit")
        for t, x in zip(target.elts, vals):
            _bind(t, x, env)
    else:
        raise Unclear("a name that is not allowed")


def _key(v):
    return " ".join(v.casefold().split()) if isinstance(v, str) else v


def _holds(op, a, b) -> bool:
    if op in (ast.In, ast.NotIn):
        if isinstance(a, str) and isinstance(b, str):
            got = _key(a) in _key(b)
        else:
            got = _key(a) in ({_key(x) for x in b} if all(isinstance(x, (str, int, float, bool, tuple, type(None))) for x in b) else b)
        return got if op is ast.In else not got
    if op in (ast.Is, ast.IsNot):
        return (a is b) == (op is ast.Is)
    if op in (ast.Eq, ast.NotEq):
        same = abs(a - b) <= 1e-9 * max(1, abs(a), abs(b)) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else _key(a) == _key(b)
        return same if op is ast.Eq else not same
    if a is None or b is None:
        return False                                        # an empty cell is neither above nor below
    if isinstance(a, str) != isinstance(b, str):
        raise Unclear("words set against a number")
    return a < b if op is ast.Lt else a <= b if op is ast.LtE else a > b if op is ast.Gt else a >= b


def _call(name: str, args: list, kw: dict):
    if name in ("sum", "avg", "median", "min", "max") and (len(args) == 1 or name == "sum"):
        vals = [x for x in args[0] if x is not None]
        if name == "sum":
            return sum(vals)
        if not vals:
            if "default" in kw:
                return kw["default"]
            raise Unclear("nothing to add up")
        if name == "avg":
            return sum(vals) / len(vals)
        if name == "median":
            vals = sorted(vals)
            return (vals[(len(vals) - 1) // 2] + vals[len(vals) // 2]) / 2
    if name == "count":
        return sum(bool(x) for x in args[0]) if len(args) == 1 else sum(_holds(ast.Eq, x, args[1]) for x in args[0])
    if name in ("min", "max", "sorted"):
        kw.pop("start", None)
        if name == "sorted":
            kw.pop("default", None)
            key = kw.get("key") or (lambda x: x)
            vals = [x for x in args[0] if key(x) is not None]
            return sorted(vals, key=key, reverse=bool(kw.get("reverse")))
        kw.pop("reverse", None)
        if len(args) == 1 and kw.get("key"):
            args = [[x for x in args[0] if kw["key"](x) is not None]]
        elif len(args) == 1:
            args = [[x for x in args[0] if x is not None]]
        return (min if name == "min" else max)(*args, **kw)
    if name == "next":
        if not args[0]:
            if len(args) > 1:
                return args[1]
            raise Unclear("no such row")
        return args[0][0]
    if name == "range":
        if any(abs(x) > 100_000 for x in args):
            raise Unclear("too long a range")
        return list(range(*args))
    if name in ("zip", "enumerate"):
        return list(zip(*args)) if name == "zip" else list(enumerate(*args, **{k: v for k, v in kw.items() if k == "start"}))
    if name in ("set",):
        return {_key(x) for x in args[0]} if args else set()
    if name == "any":
        return any(args[0])
    if name == "all":
        return all(args[0])
    return {"len": len, "abs": abs, "round": round, "list": list, "tuple": tuple, "float": float, "int": int, "str": str, "dict": dict, "bool": bool, "reversed": lambda x: list(x)[::-1]}[name](*args)


# ---- the lines
def hidden(text: str, rows: list | None = None) -> tuple[str, dict]:
    """The line with its figures taken out, and what stood there: "sold [n1] units", {"n1": (as written, value, unit, where)}."""
    from .truth import figures
    flat = text.replace("**", "")
    figs, out, at = {}, "", 0
    for k, (raw, v, u, pos) in enumerate(sorted(figures(flat, rows), key=lambda f: f[3]), 1):
        if re.fullmatch(r"(?:19|20)\d\d", raw) or pos < at or re.fullmatch(r"10*", re.sub(r"\D", "", raw)) and re.search(r"(?i)(?:\bper |\bevery |/ ?|لكل )$", flat[:pos]):
            continue                                        # "per 1,000 residents", "L/100 km": the measure, not a figure
        name = f"n{len(figs) + 1}"
        figs[name] = (raw, v, u, pos)
        out += flat[at:pos] + f"[{name}]"
        at = pos + len(raw)
    return out + flat[at:], figs


_OVER = re.compile(r"(?i)\b(?:over|more than|above|exceed\w*|at least|well over|past|beyond|north of|passed|topp\w+|upwards of)\s+(?:an? |the )?(?:USD |EUR |AED |SAR |GBP |[$€£])?$|(?:أكثر من|فوق|تجاوز\w*)\s+$")
_UNDER = re.compile(r"(?i)\b(?:under|less than|fewer than|below|almost|nearly|just under|up to|at most|close to|approaching|within)\s+(?:an? |the )?(?:USD |EUR |AED |SAR |GBP |[$€£])?$|(?:أقل من|دون|تحت|قرابة)\s+$")
_ABOUT = re.compile(r"(?i)\b(?:about|around|roughly|approximately|some|circa|near(?:ly)?|almost|close to|just|over|under|more than|less than)\b|~|≈|نحو|حوالي|تقريب")
_ADVISES = re.compile(r"(?i)\b(?:should|could|must|aim|target|goal|propos\w+|recommend\w*|suggest\w*|let us|let's|need to|plan to|would|if)\b|ينبغي|يجب|نوصي|نقترح|هدف")


_OR = re.compile(r"(?i)^[^.;]{0,24}?\b(?:or|and) (?:more|less|fewer|lower|higher|better|worse|above|below|under|over|up|longer|shorter|later|earlier|older|newer)\b|^\s*\+|^[^.;]{0,16}(?:أو أكثر|أو أقل|فأكثر|فأقل)")


def _limit(line: str, fig: tuple) -> bool:
    before, after = line[:fig[3]], line[fig[3] + len(fig[0]):]
    return bool(_OVER.search(before) or _UNDER.search(before) or _OR.search(after))


def _fits(fig: tuple, x, line: str) -> bool:
    raw, v, u, at = fig
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise Unclear("no number")
    x = abs(float(x))
    before = line[:at]
    d = len(raw.partition(".")[2])
    unit = v / float(raw.replace(",", "")) if float(raw.replace(",", "")) else 1
    half = 0.5 * 10 ** -d * unit * 1.0001
    whole_ = re.sub(r"\D", "", raw)
    zeros = len(whole_) - len(whole_.rstrip("0")) if not d else 0
    loose = max(half, 0.04 * v) if _ABOUT.search(before[-30:]) else max(half, 0.5 * 10 ** zeros * unit * 0.02) if zeros else half
    if _OVER.search(before):
        return v - half <= x <= max(v * 1.25, v + 2 * half)
    if _UNDER.search(before):
        return v * 0.8 <= x <= v + half
    return abs(x - v) <= loose


def _near(fig: tuple, v: float) -> bool:
    from .truth import _close
    return _close(fig[0], fig[1], v)


def _said(v) -> str:
    return f"{v:,.4g}" if isinstance(v, float) and abs(v) < 1000 else f"{v:,.0f}" if isinstance(v, (int, float)) else str(v)


def settle(line: str, figs: dict, got: dict, tables: list[list[dict]], known: set = frozenset(), cut: bool = False) -> Verdict:
    """What the sums say of the line. `got` is the model's entry for it, `known` the figures of the request and the files' words; `cut`:
    the model did not see all of those words, so it cannot say that something is not in them."""
    names = {f"T{k}": t for k, t in enumerate(tables, 1)} | {k: f[1] for k, f in figs.items()}
    sums, tests = got.get("n") or {}, [t for t in (got.get("tests") if isinstance(got.get("tests"), list) else []) if isinstance(t, str) and t.strip()]
    if not isinstance(sums, dict):
        return Verdict()
    outside = str(got.get("outside") or "").strip()
    if outside and cut:
        return Verdict("", "the files say more than was shown")
    if outside:
        return Verdict("false", f"{NOBODY}: {outside[:120]}")
    from .follows import asks
    aims = got.get("proposed") if isinstance(got.get("proposed"), list) else []
    free = {k for k in aims if k in figs and (_ADVISES.search(line) or asks(line))}
    seen, unclear, read = set(), "", False
    for k, text in sums.items():
        if k not in figs or k in free or not isinstance(text, str) or not text.strip():
            continue
        if text.strip().lower() == "given":
            if any(fu == figs[k][2] and _near(figs[k], fv) for fv, fu in known):
                seen.add(k)
                read = True
            continue
        run = _Run(names)
        try:
            x = run(text)
            ok = _fits(figs[k], x, line.replace("**", ""))
            if not ok and (by := re.search(r"/\s*(1_?000(?:_?000)?|1e[36])\b", text)):        # "in millions", said although the cells are whole
                ok = _fits(figs[k], x * float(by.group(1).replace("_", "")), line.replace("**", ""))
        except Unclear as e:
            unclear = unclear or str(e)
            continue
        if not run.read:
            continue                                        # a sum that never looks at the table proves nothing
        if not ok:
            return Verdict("false", f"{figs[k][0]}{figs[k][2]}: the table gives {_said(x)}")
        read = True
        seen |= {k} | {m for m in figs if re.search(rf"\b{m}\b", text)}
    for text in tests:
        run = _Run(names)
        try:
            x = run(text)
        except Unclear as e:
            unclear = unclear or str(e)
            continue
        if not run.read:
            continue
        if any(re.search(rf"\b{m}\b", text) and abs(figs[m][1]) >= 1000 for m in figs) and re.search(r"/\s*(?:1_?000(?:_?000)?|1e[36])\b", text):
            unclear = unclear or "two units in one test"
            continue
        if not isinstance(x, bool):
            unclear = unclear or "a test that gives no yes or no"
            continue
        if not x:
            return Verdict("false", "the table does not bear it out: " + text[:160])
        read = True
        for m in figs:                                      # a limit is held by a test only where the line speaks of a limit
            if re.search(rf"\b{m}\b", text) and re.search(rf"[<>]=?\s*{m}\b|\b{m}\s*[<>]", text) and _limit(line.replace("**", ""), figs[m]):
                seen.add(m)
            elif re.search(rf"==\s*{m}\b|\b{m}\s*==|abs\(.*\b{m}\b", text):
                seen.add(m)
    open_ = [figs[m][0] for m in figs if m not in seen and m not in free]
    if unclear or open_ or not read:
        return Verdict("", unclear or (f"no working for {open_[0]}" if open_ else "no working"), tuple(free))
    return Verdict("true", "", tuple(free))


def shown(tables: list[list[dict]], raw: list[list[dict]]) -> str:
    out = []
    for k, (t, r) in enumerate(zip(tables, raw), 1):
        head = list(r[0])
        out.append(f"T{k} ({len(r)} rows)\n" + " | ".join(head) + "\n" + "\n".join(
            " | ".join("" if t[i][c] is None else f"{t[i][c]:.10g}" if isinstance(t[i][c], float) else str(t[i][c]) for c in head) for i in range(len(r))))
    return "\n\n".join(out)


def asked(part: list[tuple[str, str]], tables, raw, given: str) -> str:
    return "TABLES\n" + shown(tables, raw) + ("\n\nGIVEN\n" + given.strip()[:GIVEN] if given.strip() else "") + "\n\nLINES\n" + "\n".join(f"{i}: {hidden(t, raw)[0]}" for i, t in part)


def answered(txt: str) -> dict:
    try:
        got = json.loads(txt[txt.find("{"): txt.rfind("}") + 1]).get("lines") or []
    except (ValueError, AttributeError):
        return {}
    if not isinstance(got, list):
        return {}
    return {str(x.get("id")): x for x in got if isinstance(x, dict)}


def read(lines: list[tuple[str, str]], raw: list[list[dict]], given: str, ask, known: set = frozenset()) -> dict[str, Verdict]:
    """`ask(system, user) -> text`. A line called false is worked out a second time, by itself; two different answers settle nothing,
    but where they differ on words that nobody gave, a third reading decides."""
    room, kept = 24_000, []
    for t in raw:
        room -= sum(len(str(v)) + 3 for x in t for v in x.values())
        if t and (room >= 0 or not kept):
            kept.append(t)
    raw = kept
    if not raw or not lines:
        return {}
    tables = [cells(t) for t in raw]
    text = dict(lines)

    def once(todo):
        parts = [todo[k:k + PART] for k in range(0, len(todo), PART)]
        with ThreadPoolExecutor(max_workers=6) as ex:
            got: dict = {}
            for a in ex.map(lambda p: answered(ask(PROMPT, asked(p, tables, raw, given)) or ""), parts):
                got |= a
        return {i: settle(t, hidden(t, raw)[1], got[i], tables, known, len(given.strip()) > GIVEN) if i in got else Verdict("", "no answer") for i, t in todo}
    out = once(lines)
    again, split = [(i, text[i]) for i, v in out.items() if v.says != "true"], set()
    for i, v in once(again).items() if again else ():
        if out[i].says == "":
            out[i] = v if v.says != "false" else Verdict("", v.why)             # called false once only
        elif v.says == "true":
            split |= {i} if out[i].why.startswith(NOBODY) else set()
            out[i] = Verdict("", "two workings that do not agree")
    for i, v in once([(i, text[i]) for i in sorted(split)]).items() if split else ():       # one reading found words that nobody gave, one did not
        out[i] = v if v.says == "true" or v.why.startswith(NOBODY) else out[i]
    return out


# ---- a deck
def said_in(slides: list[dict]) -> list[tuple[int, str]]:
    """(slide from 1, line) of everything the slides and their notes say, in order."""
    from .truth import SENTENCE, lines
    out = [(p[0] + 1, t) for p, t in lines(slides)]
    for i, s in enumerate(slides, 1):
        if isinstance(s, dict) and isinstance(s.get("notes"), str) and not s.get("fixed"):
            out += [(i, t) for t in SENTENCE.split(s["notes"])]
    out = [(i, t) for i, t in dict.fromkeys(out) if len(t.split()) >= 3 or re.search(r"\d", t)]
    return sorted(out, key=lambda x: x[0])


def judge(slides: list[dict], src, ask, known: dict) -> dict:
    """Works out every line of the deck that `known` does not hold yet, and adds it there."""
    todo = [x for x in said_in(slides) if x not in known] if src else []
    ids, count = {}, {}
    for n, t in todo:
        count[n] = count.get(n, 0) + 1
        ids[f"{n}.{count[n]}"] = (n, t)
    got = read([(i, t) for i, (_, t) in ids.items()], src.tables, src.given, ask, src.numbers) if ids else {}
    known.update({ids[i]: v for i, v in got.items()})
    return known


def asker(client, main_model: str | None, task_id: str, errors: list):
    """A reader for `read`: the models that check a deck, one after the other until one answers."""
    from meshpool_harness.core.models import reviewer_models
    models = reviewer_models(None, main_model) or ([main_model] if main_model else [])

    def ask(system: str, user: str) -> str:
        for m in models:
            try:
                got = client.chat(model=m, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], max_tokens=9000, temperature=0.0,
                                  task_id=task_id, role="verifier", extra={"response_format": {"type": "json_object"}})
                txt = got["choices"][0]["message"].get("content") or ""
                if answered(txt):
                    return txt
                errors.append(f"{m}: no answer")
            except Exception as e:  # noqa: BLE001 - the next model; said in the report when none answers
                errors.append(f"{m}: {type(e).__name__}")
        return ""
    return ask
