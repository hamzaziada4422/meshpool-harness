"""What a reply says about itself, against what code can see: a calculation written out that does not come out, a table whose total is not
the sum of its rows, a weekday that is not the one of its date, "sent" after the mail failed, "I read all of it" after a cut read, a quotation
that stands in no file, a link nobody opened.

Whether a figure is the right one for its row, period, name or unit is no question for a pattern: engines/review/claims.py states the
facts with the figure book, the reader of the finished work says which sentence claims something else, and code proves it.

What is found goes back to the model once, together. A reply that keeps it is delivered with a plain line under it. No model is asked here.
The parts: the figure book (engines/sheets/said.py) reads every number, saidnum.py dates and words; evidence.py has the files and the steps of this turn; rightsteps.py
checks what the reply says was done, read and quoted.
"""
from __future__ import annotations

import ast
import os
import re
import time
from dataclasses import dataclass, replace

from engines.sheets import said as F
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
_SIGNS = str.maketrans({"\u00d7": "*", "\u00f7": "/", "\u2212": "-", "\u2013": "-", "\u00b7": "*"})
_WRITTEN = re.compile(r"(?<![\w%.:*/^+=)-])(?<![N%.*/^+=)-] )([(]*N[()N ]*(?:[-+*/][ (]*N[) ]*)+)= *-?(N)(?! ?[\w/^*+=(\u00b0-])")


def _worked(expr: str, ns: list) -> set[float]:
    """What a calculation comes to, for each way its numbers can be read: with or without "million", 5% as a share, as points or as a part of
    what stands before it."""
    def go(t, at):
        if isinstance(t, ast.Name):
            return at[int(t.id[1:])]
        a, b = go(t.left, at), go(t.right, at)
        if isinstance(t.op, ast.Div):
            return a / b
        part = isinstance(t.right, ast.Name) and at is shares and ns[int(t.right.id[1:])].kind == "%"
        return a * b if isinstance(t.op, ast.Mult) else a + (b if isinstance(t.op, ast.Add) else -b) * (a if part else 1)
    out, shares = set(), [n.value for n in ns]
    for at in ([n.n for n in ns], [n.value for n in ns], shares):
        try:
            out.add(go(ast.parse(expr.strip(), mode="eval").body, at))
        except (SyntaxError, AttributeError, ZeroDivisionError):
            continue
    return out


def sums_check(reply: str) -> list[Finding]:
    """"48 \u00d7 37 = 1,796": a line that writes a calculation out, nothing but numbers and signs, with one unit at most. The figure book reads the numbers.
    Named is what looks like a sum gone wrong: near the right result, a sign taken the other way, or the steps done from left to right."""
    out = []
    for line in re.sub(r"```.*?(?:```|\Z)|`[^`\n]*`", lambda m: re.sub(r"[^\n]", " ", m.group(0)), str(reply or ""), flags=re.S).splitlines():
        text = F.U.western(line).translate(_SIGNS)               # "7 \u00d7" alone would be a multiple
        ns = [n if n.kind != "%" or "%" in n.text else replace(n, kind="num", scale=1.0) for n in F.mentions(text)] if "=" in text else []       # "20,000 - 11%" is no range here
        bare, k = text, len(ns)
        for n in reversed(ns):
            bare = bare[:n.start] + "N" + bare[n.end:]
        units = set(re.findall(r"(?<=N )[^\W\d_N]{1,3}\b", bare))
        for u in units if len(units) == 1 and bare.count(f"N {units and next(iter(units))}") == k else ():
            bare = bare.replace(f"N {u}", "N")
        bare = re.sub(r"(?<=[-+] )(?:[^\W\d_N]+ ){1,3}(?=N)", "", bare)          # food 120 + taxis 45
        for m in _WRITTEN.finditer(re.sub(r"(?<=N) (?:x|of) (?=[N(])" if "% of " in text else r"(?<=N) x (?=[N(])", " * ", bare)):
            first, many = bare[:m.start(1)].count("N"), m.group(1).count("N")
            used, r = ns[first:first + many], ns[first + many]
            if len({n.cur for n in (*used, r) if n.cur}) > 1 or m.group(1).count("(") != m.group(1).count(")"):
                continue
            i = iter(range(many))
            expr = re.sub("N", lambda _: f"n{next(i)}", m.group(1))
            minus = -1 if m.group(0).rpartition("=")[2].strip().startswith("-") or r.neg else 1
            said, slack = {minus * r.n, minus * r.value}, max(r.half, .505 * r.round_to if r.scale != 1 else 0) + sum(n.half for n in used if n.places)
            come = _worked(expr, used)
            near = lambda xs: any(abs(x * by - y) <= slack * max(1, abs(y) / r.n if r.n else 1) + 1e-6 * max(1, abs(y)) for x in xs for y in said for by in (1, 100, .01, 1e3, 1e-3, 1e6, 1e-6))  # noqa: E731
            if not come or near(come):
                continue
            other = [expr[:j] + {"+": "-", "-": "+"}[ch] + expr[j + 1:] for j, ch in enumerate(expr) if ch in "+-"]
            left = expr.split("n1")[0] if "(" in expr else "(" * (many - 1) + re.sub(r"(n[1-9]\d*)", r"\1)", expr)
            want = min(come, key=lambda x: abs(x - minus * r.value))
            if want and abs(minus * r.value / want - 1) <= .35 and max(abs(r.value), abs(want)) >= 5 or any(near(_worked(e, used)) for e in (*other, left)):
                shown, what = S.fmt(want * (100 if r.kind == "%" else 1)) + ("%" if r.kind == "%" else ""), text[used[0].start - expr.index("n0"):used[-1].end + m.group(1).rstrip().count(")", m.group(1).rfind("N"))].strip()
                out.append(Finding(f"sum:{r.value}:{want:.2f}", f'"{_short(line)}": that comes to {shown}, not {r.text.strip()}.', f"{_short(what, 90)} is {shown}, not {r.text.strip()}."))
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
            cells = [F.mentions(r[j]) if j < len(r) else [] for r in body]
            if any(len(c) > 1 for c in cells) or _NOT_ADDED.search(head[j]):
                continue
            nums = [c[0] if c else None for c in cells]
            have = [n for n in nums if n]
            pct = [n.kind == "%" for n in have]
            if len(have) < 3 or len({n.cur for n in have if n.cur}) > 1 or any(pct) != all(pct) or any(n.kind in ("x", "bps") for n in have):
                continue
            if any(pct) or "%" in head[j]:
                if not re.search(r"(?i)share|of total|mix|split|%", head[j]) or not any(n and E.TOTAL_ROW.search(lab) and abs(n.n - 100) < 1e-6
                                                                                        for n, lab in zip(nums, labels)):
                    continue
            worth = [n and (-1 if n.neg else 1) * (n.n if any(pct) else n.value) for n in nums]
            slack = max(n.half * (100 if any(pct) else 1) if n.places or n.scale not in (1, .01) else 0.0 for n in have)
            timed = bool(_TIME.search(head[j]))
            if timed and _AT_ONCE.search(" ".join([*labels, sents, ev.asked])):
                continue
            for i, want in added_up(labels, worth, slack):
                n = nums[i]
                if timed and not _slip(worth[i], want):
                    continue                                  # steps may run side by side
                if n.text.strip() in ev.now_text:
                    continue                                  # the file's own total, under some of its rows
                out.append(Finding(f"table:{n.value}", f'The table\'s "{labels[i]}" row says {n.text.strip()}, but the rows above it add up to {S.fmt(want)}.',
                                   f"The rows of the table add up to {S.fmt(want)}, not {n.text.strip()}."))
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
    agent._tell_beside(g, "Please check: " + " ".join(f.line for f in bad[:4]), final)
    return "", final
