"""What a reply says about itself, against what code can see: a calculation written out that does not come out, a table whose total is not
the sum of its rows, a weekday that is not the one of its date, "sent" after the mail failed, "I read all of it" after a cut read, a quotation
that stands in no file, a link nobody opened.

Whether a figure is the right one for its row, period, name or unit is no question for a pattern: engines/review/claims.py states the
facts with the figure book, the reader of the finished work says which sentence claims something else, and code proves it.

What is found goes back to the model once, together. A reply that keeps it is delivered with a plain line under it. No model is asked here.
The parts: saidnum.py reads the numbers of a calculation and words; evidence.py has the files and the steps of this turn; rightsteps.py
checks what the reply says was done, read and quoted.
"""
from __future__ import annotations

import ast
import operator
import os
import re
import time
from dataclasses import dataclass, replace

from meshpool_harness.agent import evidence as E, saidnum as S
from meshpool_harness.agent.sendback import WHOLE


@dataclass
class Finding:
    key: str                     # the same mistake has the same key, so it is sent back only once
    told: str                    # to the model: what the reply says and what the source says
    line: str                    # to the person, when the reply keeps it


_LINKED = re.compile(r"\s*\(\s*\[[^\]]*\]\([^)]*\)\s*\)|(?<=\])\([^)\s]*\)|https?://[^\s)]+")


def parts(reply: str) -> tuple[list[str], list[list[list[str]]]]:
    """(sentences, tables) of a reply in Markdown, code left out."""
    text = re.sub(r"```.*?(?:```|\Z)", "\n", str(reply or ""), flags=re.S)
    sents, tables, rows = [], [], []
    for line in [*text.splitlines(), ""]:
        t = line.strip()
        if t.startswith("|") and t.count("|") >= 2:
            cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", t.strip("|"))]
            if not all(re.fullmatch(r":?-{2,}:?|", c) for c in cells):
                rows.append([re.sub(r"\*\*|__|`", "", c).strip() for c in cells])
            continue
        if rows:
            tables.append(rows)
            rows = []
        t = re.sub(r"^(?:[-*>•]+|\d{1,3}[.)])\s+", "", t)
        if t:
            sents += [s for s in re.split(r"(?<=[.!?؟;])\s+(?=[^\W\d_a-z]|\d|[\"'*(\[«“\u0600-\u06ff])", t) if s.strip()]
    return sents, tables


def _short(t: str, n: int = 160) -> str:
    t = re.sub(r"\s+", " ", re.sub(r"\*\*|`", "", str(t))).strip()
    return t if len(t) <= n else t[:n - 3].rsplit(" ", 1)[0] + "..."


# ---------------------------------------------------------------------------------------------------------------- dates
def weekdays_check(ev: E.Evidence, reply: str) -> list[Finding]:
    """"Monday 3 April" beside a date that is a Friday, unless a file writes it so."""
    source = S.plain(ev.now_text)
    return [Finding(f"weekday:{d}", f'"{said}": {S.says_date(d)} is a {d.strftime("%A")}.', f"{S.says_date(d)} is a {d.strftime('%A')}.")
            for said, d in S.weekdays_off(reply) if said not in source]


# ----------------------------------------------------------------------------------------------- arithmetic in the reply
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _value(expr: str, by: dict) -> tuple[float, float] | None:
    """(value, how far rounding of what is written can move it) of "n0+n1*n2"."""
    try:
        tree = ast.parse(expr, mode="eval").body
    except (SyntaxError, ValueError):
        return None

    def go(t):
        if isinstance(t, ast.Name):
            return by[t.id]
        if isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.USub):
            v, e = go(t.operand)
            return -v, e
        a, ea = go(t.left)
        b, eb = go(t.right)
        op = _OPS[type(t.op)]
        if isinstance(t.op, (ast.Add, ast.Sub)):
            return op(a, b), ea + eb
        v = op(a, b)
        return v, abs(v) * ((ea / abs(a) if a else 0) + (eb / abs(b) if b else 0))
    try:
        return go(tree)
    except (KeyError, TypeError, ZeroDivisionError, AttributeError):
        return None


_NOT_A_SUM = re.compile(r"[\\^√∑{}<>√²³|]|==|!=|\w\(|\d[xyzabn]\b(?!\s*\d)|\d/\d+/\d|=\s*[A-Z]+\(|https?:")
_SPACED_SIGN = re.compile(r"\s(?:[-+*/×÷]|x|times)[\s(]|×|÷")


def _gap(text: str, percent: bool) -> str:
    """The operator (with its brackets) between two numbers of a calculation: "3 chairs x 150" gives "*". "" when the
    text between them is anything else: "11.3% × g 3.7%" names a figure that is not written out."""
    if percent and re.fullmatch(r"\s*of\s+(?:[A-Z]{3}\s?|[$€£])?", text):                        # 15% of 80
        return "*"
    if re.fullmatch(r"[^-+*/×÷(),;:]{0,30}\+\s*(?:[^\W\d_]+\s+){1,3}(?:[A-Z]{3}\s?|[$€£])?", text):   # food 120 + taxis 45
        return "+"
    m = re.fullmatch(r"([^-+*/×÷(,;]{0,30}?)(\)*)\s*(-|\+|\*|/|×|÷|(?<=\s)x(?=[\s(])|(?<=\s)times(?=\s))\s*(\(*)\s*"
                     r"(?:[A-Z]{3}\s?|[$€£])?\s*", text)
    return m.group(2) + {"×": "*", "x": "*", "times": "*", "÷": "/"}.get(m.group(3), m.group(3)) + m.group(4) if m else ""


def _calculation(m: str, left: list, end: int) -> tuple[str, list] | None:
    """The calculation that ends at the "=" (at `end`), and the numbers in it; None when it is not all there."""
    if not left or not re.fullmatch(r"\s*(?:[^\W\d_]+\s*){0,3}\)*\s*(?:[^\W\d_]+\s*){0,3}", m[left[-1].end:end]):
        return None
    k, gaps = len(left) - 1, []
    while k > 0:
        between = m[left[k - 1].end:left[k].start]
        g = _gap(between, left[k - 1].pct)
        if not g:
            if _SPACED_SIGN.search(between) or not re.search(r"[,;:]|[^\W\d_]{3}", between):
                return None                                   # "2 1/2", "3 h 20 min": two numbers that are one
            break
        gaps.insert(0, g)
        k -= 1
    ns = left[k:]
    before = m[left[k - 1].end if k else 0:ns[0].start]
    if len(ns) < 2 or _SPACED_SIGN.search(before.lstrip(" -*")):
        return None
    opened = re.search(r"\(*\s*(?:[A-Z]{3}\s?|[$€£])?\s*$", before).group(0).count("(")
    expr = "(" * opened + "n0" + "".join(f"{g}n{i + 1}" for i, g in enumerate(gaps)) + ")" * m[ns[-1].end:end].count(")")
    if opened > expr.count(")") and expr.count("(") == expr.count(")") + 1:
        expr = expr[1:]                                       # the bracket opened round the whole remark
    return (expr, ns) if expr.count("(") == expr.count(")") else None


def _percent_of(expr: str, ns: list) -> str:
    """"1,200 - 25%" takes a quarter of the 1,200 off: the form of it that says so."""
    if "(" in expr or not re.fullmatch(r"n0(?:[-+]n\d+)+", expr) or ns[0].pct or not any(n.pct for n in ns):
        return expr
    out = "n0"
    for sign, k in re.findall(r"([-+])n(\d+)", expr):
        out = f"({out}*(one{sign}n{k}))" if ns[int(k)].pct else f"({out}{sign}n{k})"
    return out


def _comes_to(expr: str, ns: list, r: S.Num, whole: bool) -> tuple[bool, float] | None:
    """(the result written after "=" is right, what the calculation comes to). whole: with "million" and "bn" counted."""
    def v(n):
        return n.value if whole else n.value / n.scale
    percent = not all(n.pct for n in ns)
    got = _value(expr, {"one": (1.0, 0.0), **{f"n{i}": (v(n) / (100.0 if n.pct and percent else 1.0),
                                  n.fine / (1.0 if whole else n.scale) / (100.0 if n.pct else 1.0)) for i, n in enumerate(ns)}})
    if got is None:
        return None
    want, err = got
    said, by = v(r), 100.0 if r.pct and percent else 1.0
    round_ = 0.5 if "." not in r.raw and abs(want * by - round(want * by)) > 1e-9 else 0.0        # 383 / 4 = 96
    fine = max(r.fine / (1.0 if whole else r.scale), round_ * (r.scale if whole else 1.0))
    ok = any(abs(want * by * k - said) <= err * by * k + fine + 1e-6 * max(1.0, abs(said)) 
             for k in ((1, 1e-3, 1e-6) if percent and not any(n.pct for n in ns) else (1, 1e-3, 1e-6, 100, 0.01)))
    return ok, want * by


def _miscounted(expr: str, ns: list, r: S.Num, want: float) -> bool:
    """The wrong result looks like a sum gone wrong: near the right one, a slip of the pen, a sign taken the other way
    or the steps done from left to right."""
    said = r.value
    if want and abs(said / want - 1) <= 0.35 and max(abs(said), abs(want)) >= 5 or _slip(r.value, want) == SWAP:
        return True
    if abs(said + want) < 1e-6:
        return True
    others = [expr[:i] + {"+": "-", "-": "+"}[ch] + expr[i + 1:] for i, ch in enumerate(expr) if ch in "+-"]
    if "(" not in expr:
        flat = "n0"
        for op, name in re.findall(r"([-+*/])(n\d+)", expr):
            flat = f"({flat}{op}{name})"
        others.append(flat)
    return any(x and abs(x[1] - said) <= max(r.fine, 1e-6 * abs(said)) for e in others for x in [_comes_to(e, ns, r, True)])


def sums_check(reply: str) -> list[Finding]:
    """"48 × 37 = 1,796": every line that writes a calculation out."""
    out = []
    text = re.sub(r"```.*?(?:```|\Z)|`[^`\n]*`", lambda m: re.sub(r"[^\n]", " ", m.group(0)), str(reply or ""), flags=re.S)
    for line in re.split(r"\n|(?<=[.;!])\s+(?=[^\W\d_])", text):
        t = line.strip().strip("|").strip()
        if "=" not in t or len(t) > 400 or _NOT_A_SUM.search(t):
            continue
        ns, m = S.numbers(t), S.mask(t).replace("−", "-").replace("–", "-").replace("·", "×")
        for i in (k for k, ch in enumerate(m) if ch == "="):
            since = max(m.rfind(c, 0, i) for c in "=:;") + 1
            left, right = [n for n in ns if since <= n.start and n.end <= i], [n for n in ns if n.start > i]
            if not right or not re.fullmatch(r"\s*(?:[A-Z]{3}|[$€£≈~]|about|approx\.?)?\s*[$€£-]?\s*", m[i + 1:right[0].start]) \
                    or _SPACED_SIGN.match(m[right[0].end:] + " "):                                # 24 = 4 × 6
                continue
            r, calc, rest = right[0], _calculation(m, left, i), m[right[0].end:]
            if not calc or re.match(r"\s*(?:[^\W\d_]{1,8}\.?)?\s*\d", rest) and not re.match(r"\s+(?:and|or|so|then)\b", rest):
                continue                                      # 8 h 45 min; 1 1/2
            over = re.match(r"/(\d+)(?![\d/.])", rest)       # 1/2 + 1/4 = 3/4
            if over:
                if not int(over.group(1)):
                    continue
                r = replace(r, value=r.value / int(over.group(1)), raw=r.raw + over.group(0), fine=0.0, alts=())
            elif rest.startswith("/"):
                continue
            expr, used = calc
            if any(ch.isdigit() and m[used[0].start + k] != ch for k, ch in enumerate(t[used[0].start:i])):
                continue                                      # part of it was read as a date or an id: "1.15-13.30"
            units = [n.unit for n in (*used, r) if n.unit]
            mixed = len({n.scale for n in (*used, r)}) > 1
            forms = [(used, r)]                               # "1.500 EUR + 500 EUR = 2.000 EUR": dots as thousands
            if any(n.alts for n in (*used, r)):
                forms.append(([replace(n, value=n.alts[0], fine=0.0) if n.alts else n for n in used], replace(r, value=r.alts[0], fine=0.0) if r.alts else r))
            tries = [x for us, res in forms for e in dict.fromkeys((_percent_of(expr, us), expr)) for whole in (True, False)
                     for x in [_comes_to(e, us, res, whole)] if x]
            if not tries or any(ok for ok, _ in tries) or len({(u[0], u[1]) for u in units}) > 1 or \
                    mixed and 1.0 in {n.scale for n in (*used, r)} and not re.fullmatch(r"[n\d()*/]+", expr) or \
                    r.scale != 1.0 and all(n.scale == 1.0 for n in used):
                continue                                      # 90 min + 30 min = 2 hours; $20.21 + 15.82 = $36.03B
            want = tries[0][1]
            if not _miscounted(expr, used, r, want):
                continue                                      # "Set 4 + 1 = 49 EGP", "1 + 1 = 10 in binary": no sum
            shown = S.fmt(want) + ("%" if r.pct else "")
            at = used[0].start
            what = t[at - len(re.search(r"(?:[A-Z]{3}\s?|[$€£]\s?|)$", t[:at]).group(0)):i].strip()
            what = "(" * max(0, what.count(")") - what.count("(")) + what
            out.append(Finding(f"sum:{r.value}:{want:.2f}", f'"{_short(t)}": that comes to {shown}, not {r.raw}.',
                               f"{_short(what, 90)} is {shown}, not {r.raw}."))
    return out


_NOT_ADDED = re.compile(r"(?i)\b(?:price|rate|avg|average|mean|per|growth|margin|ratio|unit|year|score|index|rank|change|temperature|age|"
                        r"yield|cagr|multiple|probability|id|no|date|cumulative|running|balance|opening|closing|median|min|max|target|variance|grade|gpa|level|density)\b|#|\bvs\b")
_LESS = re.compile(r"(?i)\b(?:less|minus|discount|refund\w*|deduct\w*|returns|credit|rebate|expense\w*|costs?|tax withheld)\b|^\s*[-(]")
_PICKED = re.compile(r"(?i)\b(?:top|largest|biggest|main|major|selected|sample|excerpt|first \w+|key|examples?|some|remaining|others?|rest|of which|including)\b")


_LEFT = re.compile(r"(?i)\b(?:net|profit|loss|left|remain\w*|balance|saved|savings?|surplus|deficit|result|margin|pay|take[- ]home|due|owed|payable|after)\b|صاف|الباقي|ربح")
_TIME = re.compile(r"(?i)\b(?:days?|weeks?|months?|hours?|hrs?|minutes?|mins?|duration|time)\b")
_AT_ONCE = re.compile(r"(?i)\b(?:parallel|overlap\w*|while|at the same time|together|meanwhile|alongside|during|simultaneous\w*|concurrent\w*)\b")


def _signed(xs: list[float]) -> set[float]:
    """What some of these come to when each is added, taken off or already counted: income less costs less tax."""
    out = {0.0}
    for x in xs[:12]:
        out |= {o + x for o in out} | {o - x for o in out}
        if len(out) > 60_000:
            break
    return out - {0.0}


SWAP, ONE = 2, 1


def _slip(v: float, t: float) -> int:
    v, t = abs(v), abs(t)
    if not v or not t or abs(v / t - 1) < 0.002:
        return 0
    r = v / t
    if max(v, t) >= 100 and any(abs(r / k - 1) < 1e-6 for k in (10, 0.1)):
        return SWAP                                           # a zero lost or added
    if not 0.05 < r < 20:
        return 0
    d = 0
    while d < 4 and (abs(v * 10 ** d - round(v * 10 ** d)) > 1e-6 or abs(t * 10 ** d - round(t * 10 ** d)) > 1e-6):
        d += 1
    a, b = str(round(v * 10 ** d)), str(round(t * 10 ** d))
    if len(a) == len(b):
        off = [i for i in range(len(a)) if a[i] != b[i]]
        if len(off) == 2 and off[1] == off[0] + 1 and a[off[0]] == b[off[1]] and a[off[1]] == b[off[0]]:
            return SWAP
        if len(off) == 1 and len(a) > 1:
            return SWAP if min(len(a.rstrip("0")), len(b.rstrip("0"))) >= 4 else ONE
    a, b = sorted((a.rstrip("0"), b.rstrip("0")), key=len)
    if len(b) >= 3 and len(b) == len(a) + 1 and any(b[:i] + b[i + 1:] == a for i in range(len(b))) and 0.09 < r < 11 and abs(r - 1) > 0.03:
        return SWAP
    return 0


def added_up(labels: list[str], vals: list, slack: float) -> list[tuple[int, float]]:
    """(row, what it should be) for each total row that is not the sum of the rows above it. vals: a number or None.
    A total of what is left ("Total net pay") may take rows off; a number between the smallest and the largest row is
    an average or the last balance, unless it is one digit away from the sum."""
    off, block, done, all_rows = [], [], [], []
    for i, (lab, v) in enumerate(zip(labels, vals)):
        if v is None:
            continue
        if not E.TOTAL_ROW.search(lab):
            block.append(v if not (_LESS.search(lab) and v > 0) else (v,))
            all_rows.append(block[-1])
            continue

        def flat(xs):
            return [x if isinstance(x, float) else x[0] for x in xs]

        def sums(xs):                                         # "less discount 50" may be written as 50 or as -50
            minus = [x if isinstance(x, float) else -x[0] for x in xs]
            return {sum(flat(xs)), sum(minus)}
        options = sums(block) if block else set()
        options |= sums(all_rows) | ({sum(done)} if done else set())
        if done:
            options |= {done[-1] + x for x in sums(block)} | {sum(done) + x for x in sums(block)}
        every = flat(all_rows)
        hidden = {2 * every[0] - sum(every)} if every else set()                                 # income, then what was spent
        if _LEFT.search(lab):
            hidden |= _signed([*every, *done])
        n = max(len(all_rows), 2)
        near = 0.5 * n if v > 200 * n else 0.0                 # each row rounded to a whole number
        if len(all_rows) >= 2 and not any(abs(v - x) <= max(slack * (n + 1), near) + 1e-6 for x in options | hidden):
            want = max(options, key=lambda x: -abs(x - v))
            if not min(every) <= v <= max(every) or min(every) < 0 or _slip(v, want):
                off.append((i, want))
        done.append(v)
        block = []
    return off


def table_sums_check(ev: E.Evidence, reply: str, tables: list) -> list[Finding]:
    """A Markdown table whose total row is not the sum of its rows."""
    out = []
    sents = " ".join(parts(reply)[0])
    for rows in tables:
        head, body = rows[0], rows[1:]
        if len(body) < 3 or not any(E.TOTAL_ROW.search(r[0]) for r in body if r):
            continue
        labels = [r[0] if r else "" for r in body]
        if _PICKED.search(" ".join([*head, *labels])) or _PICKED.search(sents[:300]):
            continue
        for j in range(1, len(head)):
            cells = [S.numbers(r[j]) if j < len(r) else [] for r in body]
            if any(len(c) > 1 for c in cells) or _NOT_ADDED.search(head[j]):
                continue
            nums = [c[0] if c else None for c in cells]
            have = [n for n in nums if n]
            pct = [n.pct for n in have]
            if len(have) < 3 or len({n.cur for n in have if n.cur}) > 1 or any(pct) != all(pct) or any(n.unit for n in have):
                continue
            if any(pct) or "%" in head[j]:
                if not re.search(r"(?i)share|of total|mix|split|%", head[j]) or not any(n and E.TOTAL_ROW.search(lab) and abs(n.value - 100) < 1e-6
                                                                                        for n, lab in zip(nums, labels)):
                    continue
            slack = max(max(n.fine for n in have), 0.0)
            timed = bool(_TIME.search(head[j]))
            if timed and _AT_ONCE.search(" ".join([*labels, sents, ev.asked])):
                continue
            for i, want in added_up(labels, [n.value if n else None for n in nums], slack):
                n = nums[i]
                if timed and not _slip(n.value, want):
                    continue                                  # steps may run side by side
                if n.raw.strip() in ev.now_text:
                    continue                                  # the file's own total, under some of its rows
                out.append(Finding(f"table:{n.value}", f'The table\'s "{labels[i]}" row says {n.raw}, but the rows above it add up to {S.fmt(want)}.',
                                   f"The rows of the table add up to {S.fmt(want)}, not {n.raw}."))
    return out


# ----------------------------------------------------------------------------------------------------------------- all
def _own_books(agent, g: dict, ev: E.Evidence, final: str, made: list) -> list[str]:
    """The workbooks this turn wrote, not one that another chat or the person saved meanwhile: the app's file tools or the
    chat's journal of its tool calls have it, and a call that does more than read, or the reply, names it."""
    from pathlib import Path
    from meshpool_harness.agent import look, rightsteps as RS
    own = {Path(str(f)).name for f in getattr(agent.ws, "turn_files", ()) or ()}
    did = " ".join(str(c.args) + " " + c.out[:20_000] for c in ev.steps
                   if c.ok and not E.READ_TOOL.search(c.name) and not E.FETCH_TOOL.search(c.name) and not (c.cmd and RS._LOOKS.search(c.cmd)))
    said = " ".join(s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])|\n+", final) if re.search(r"(?i)\b(?:made|created|saved|built|updated|added|wrote|written|changed|put)\b|أنشأت|حفظت|عملت|تم ", s))
    out = []
    booked = getattr(agent, "checkpoint", None) is not None   # without a journal: whatever is new, where a call names it
    for p in look._changed(agent, g) if booked else [Path(agent.root) / f for f in made]:
        if p.suffix.lower() in (".xlsx", ".xlsm") and (p.name in own or p.name in did or p.name in said):
            out.append(str(p))
    return out


def findings(agent, g: dict, final: str) -> list[Finding]:
    """What is wrong with this reply, worst first. [] when nothing is."""
    from meshpool_harness.agent import grader as GR, rightsteps as RS
    start = g.get("msg0", 0)
    made = GR.files_changed(agent.root, g.get("t0", 0) + 1, getattr(agent.ws, "turn_files", ()) or ())
    ev = E.Evidence(agent.root, agent.messages[:-1] if agent.messages and agent.messages[-1].get("role") == "assistant" else agent.messages,
                    start, made)
    sents, tables = parts(final)
    sents = [_LINKED.sub("", s) for s in sents]               # a link's words are not the reply's
    out: list[Finding] = []
    checks = [lambda: RS.done_check(ev, final, made), lambda: RS.read_check(ev, final), lambda: RS.books_check(ev, final, _own_books(agent, g, ev, final, made), agent.root),
              lambda: RS.links_check(ev, final), lambda: RS.pages_check(ev, sents), lambda: RS.quotes_check(ev, final),
              lambda: sums_check(final), lambda: table_sums_check(ev, final, tables), lambda: weekdays_check(ev, final)]
    for c in checks:
        try:
            out += c()
        except Exception as e:  # noqa: BLE001 - one check that fails leaves the others and the reply alone
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "agent.rightcheck")
    seen, res = set(), []
    for f in out:
        if f.key not in seen:
            seen.add(f.key)
            res.append(f)
    return res


NOTE = ("[meshpool] Before your answer goes to the user, it was compared with the files, pages and tool results of this "
        "chat. These points do not agree:\n- {points}\nLook at each one. Correct what is wrong (read the file or do the step "
        "again if you need to), and if something could not be done or is not certain, say so plainly. Where you are sure "
        "you are right, keep it and say in a few words what it rests on." + WHOLE)


def gate(agent, g: dict, final: str, may_send: bool = True) -> tuple[str, str]:
    """(note for the model, reply): a note sends the reply back; else the reply, with a plain line when it keeps a
    mistake it was told about. MH_CLAIMS=0 turns it off with the other checks of what a reply claims."""
    if (os.environ.get("MH_CLAIMS", "1") == "0" or agent.profile == "code" or getattr(agent, "_is_grader", False)
            or getattr(agent, "_delegate_depth", 0) or getattr(agent, "reports_to_agent", False) or not str(final or "").strip()):
        return "", final
    t0 = time.time()
    bad = findings(agent, g, final)
    g["right_s"] = round(time.time() - t0, 3)
    if not bad:
        return "", final
    told = g.setdefault("right_told", set())
    new = [f for f in bad if f.key not in told]
    if new and may_send and g.get("right_n", 0) < 2:
        g["right_n"] = g.get("right_n", 0) + 1
        told |= {f.key for f in bad}
        return NOTE.format(points="\n- ".join(f.told for f in bad[:8])), final
    line = agent._in_its_voice(g, "Please check: " + " ".join(f.line for f in bad[:4]), final)
    return "", final.rstrip() + "\n\n" + line if line else final
