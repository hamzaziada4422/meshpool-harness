"""Is the reply right? One look at the finished reply before the person sees it, whichever model wrote it.

A program can see some mistakes without judging: a number that is not the one the file gives for that name, a table
whose total is not the sum of its rows, "Monday" beside a Thursday, a quotation that is not in the document, "sent"
after the mail failed, "I read all of it" after a cut read. Each check needs the same thing named on both sides and a
plain difference; anything it cannot decide (a comparison, a plan, an estimate, a number of the model's own) it leaves
alone and says nothing.

What it finds goes back to the model once, together, with what the source says. A reply that keeps the mistake is
delivered with a plain line under it. No tool call is ever refused here, no model is asked, and a reply with nothing
to correct is not touched or delayed. The parts: saidnum.py reads numbers, dates and words; evidence.py reads the files
and pages as they are now; rightsteps.py checks what the reply says was done, read and quoted.
"""
from __future__ import annotations

import ast
import operator
import os
import re
import time
from dataclasses import dataclass, replace

from meshpool_harness.agent import evidence as E, samefact as SF, saidnum as S, saidtotal as ST


@dataclass
class Finding:
    key: str                     # the same mistake has the same key, so it is sent back only once
    told: str                    # to the model: what the reply says and what the source says
    line: str                    # to the person, when the reply keeps it


# ---- words that make a number something else than what the file says ---------------------------------------------------
HYPO = re.compile(r"(?i)\b(?:would|could|should|might|may(?! \d)|if|unless|suppos\w*|assum\w*|target\w*|aim\w*|goals?|plan\w*|propos\w*|"
                  r"suggest\w*|recommend\w*|estimat\w*|forecast\w*|project(?:ed|ions?)|predict\w*|expect\w*|scenario\w*|examples?|e\.g\.|"
                  r"for instance|imagin\w*|illustrat\w*|negotiat\w*|ideally|let'?s|you can|try|will|typically|usually|generally|"
                  r"often|commonly|frequently|tend(?:s)? to|industry|benchmark\w*|competitors?)\b|لو |إذا|سوف|نقترح|أقترح|المتوقع|تقريب|هدف")
PAST = re.compile(r"(?i)\b(?:before|previous\w*|earlier|(?<!years )(?<!year )old(?:er)?|originally|formerly|used to|last (?:year|month|quarter|week)|"
                  r"next (?:year|month|quarter|week)|a year ago|prior|was .{0,30}\bnow|up from|down from|instead of|rather than|not)\b"
                  r"|السابق|القديم|قبل|ليس")
COMPARE = re.compile(r"(?i)\b(?:more|less|fewer|than|ahead|behind|differ\w*|gap|versus|vs|compar\w*|grew|grow\w*|increas\w*|decreas\w*|"
                     r"rose|rise\w*|fell|fall\w*|drop\w*|higher|lower|times|per|each|every|average|mean|median|ratio|half|third|quarter of|"
                     r"doubl\w*|twice|triple|shares?|remain\w*|left|over|under|above|below|between|range\w*|at least|at most|up to|"
                     r"exceed\w*|short of|both|together|combined|totals?|sum|net of|after|by|convert\w*|equals?|rounded|up|down|"
                     r"extra|additional|plus|minus|leaving|from|change\w*|respectively|out of|variance|increment\w*|cut|raise\w*|"
                     r"all|overall|altogether|adds?|cumulative|excluding|including|without|except|only|part|top)\b"
                     r"|[=×÷≈→]|\d\s*[x*/+]\s*\d|أكثر|أقل|متوسط|مجموع|إجمالي|اجمالي|زيادة|فرق|بنسبة|من أصل")
ABOUT = re.compile(r"(?i)\b(?:about|around|roughly|approx\w*|nearly|almost|some|circa|ca\.|just (?:over|under)|over|under|close to)\s*$|[~≈]\s*$|حوالي|نحو")
_ORDINARY = set("""yes no ok other others all none new open closed item items name type status date note notes value amount high
low medium active done pending the and for with in out on off up down true false male female""".split())


_LINKED = re.compile(r"\s*\(\s*\[[^\]]*\]\([^)]*\)\s*\)|(?<=\])\([^)\s]*\)|https?://[^\s)]+")


def _claim(text: str) -> bool:
    """A plain statement of what is, not a plan, a comparison or something from before."""
    return not (HYPO.search(text) or PAST.search(text) or COMPARE.search(text) or "?" in text or "؟" in text)


def _loose(text: str, n: S.Num) -> float:
    """How far off a number may be: "about EGP 120,000" is right for 118,400."""
    before = re.sub(r"(?:[A-Z]{3}|[$€£])\s?$", "", S.plain(text)[:n.start])
    return 0.1 if ABOUT.search(before[-20:]) else 0.0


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


_PART = re.compile(r"(?:,(?!\d{3}\b|\d{1,2}\b(?!\d))|;|\s[-–—]\s|\band\b|\bwhile\b|\bbut\b|(?<=\s)و(?=ال))\s*")


def _clauses(sentence: str) -> list[str]:
    """The sentence in its parts: "North 120.5k, South 98.2k and East 143.8k" are three."""
    return [c for c in _PART.split(sentence) if c.strip()]


def _said(sentence: str, docs=None):
    """(the part of the sentence, a number in it, the sentence, an aside was taken out) for each number: "including 14%
    VAT" says what is in the number before it, so it is left out there, and it is all there is to say about the 14%."""
    cuts = [0, *(x for m in _PART.finditer(sentence) for x in m.span()), len(sentence)]
    for a, b in zip(cuts[::2], cuts[1::2]):
        for n in S.numbers(sentence[a:b]):
            at = a + n.start
            own = ST.own_aside(sentence, at)
            t = own or ST.without_asides(sentence, at, docs, n)
            if t != sentence:
                k = max(m.end() for m in [*_PART.finditer(t), re.match("", t)] if m.end() <= at)
                e = min(m.start() for m in [*_PART.finditer(t), re.search(r"\Z", t)] if m.start() >= at)
                again = next((x for x in S.numbers(t[k:e]) if k + x.start == at), None)
                if again:
                    yield t[k:e], again, t, not own
                    continue
            yield sentence[a:b], n, sentence, False


def _short(t: str, n: int = 160) -> str:
    t = re.sub(r"\s+", " ", re.sub(r"\*\*|`", "", str(t))).strip()
    return t if len(t) <= n else t[:n - 3].rsplit(" ", 1)[0] + "..."


# ------------------------------------------------------------------------------------------------ a number from a table
_MONTH_WORDS = {S.stem(m) for m in S._MONTHS}
_PLAIN_VERBS = {S.stem(w) for w in """make spend spent sell earn generate book record bring take list contain include have total sum region file sheet
table month year quarter period sale report column row together four three five six whole entire full overall comes amounts""".split()}


def _name_key(words: str) -> str:
    """A row's name as it may be said: "red pens" for "Red pen", "June" for "Jun"."""
    return " ".join(f"m{S._MONTHS[w]}" if w in S._MONTHS and w != "may" else S.stem(w) for w in words.split())


def _named_rows(t: E.Table, text: str) -> tuple[list[str], list[int]]:
    """(the names of rows this text uses, the rows they all point at)."""
    if not hasattr(t, "_said_as"):
        t._said_as = {}
        for x in t.labels:
            t._said_as.setdefault(_name_key(x), x)
    ws = E.words(text).split()
    keys = [_name_key(w) for w in ws]
    names, sets = [], []
    i = 0
    while i < len(ws):
        for k in range(min(7, len(ws) - i), 0, -1):
            w = " ".join(ws[i:i + k])
            w = w if w in t.labels else t._said_as.get(" ".join(keys[i:i + k]), "")
            if w and not (k == 1 and (w in _ORDINARY or len(w) < 3 and not re.search(r"\d", w)) or w.isdigit()):
                names.append(w)
                sets.append(set(t.labels[w]))
                i += k - 1
                break
        i += 1
    if not sets:                                              # a row named by a sentence: "I am proud to work here"
        said = SF.content(text)
        for x, rows in t.labels.items() if len(t.labels) <= 200 else ():
            own = SF.content(x) if len(x.split()) >= 4 else set()
            if len(own) >= 2 and own <= said:
                names.append(x)
                sets.append(set(rows))
    if not sets:
        return [], []
    return list(dict.fromkeys(names)), sorted(set.intersection(*sets))


def _head_stems(h: str) -> set[str]:
    return S.stems(re.sub(r"[_.\-/()]+", " ", h)) - {S.stem(c) for c in S._CODES}


def _head_cur(h: str) -> frozenset:
    for w in re.findall(r"[A-Za-z]+|[$€£]", h):
        c = S._CUR.get(w.lower()) if w in "$€£" or w.lower() not in ("le",) else None
        if c:
            return frozenset(c)
    return frozenset()


def _column(t: E.Table, text: str, asked: str, n: S.Num | None) -> int | None:
    """The column of amounts a number is about: by the word after it, its currency, the words around it, the question."""
    cols = t.numeric
    if n is not None and n.noun:
        hit = [c for c in cols if S.stem(n.noun) in _head_stems(t.head[c])]
        if len(hit) == 1:
            return hit[0]
    if n is not None and n.cur:
        money = [c for c in cols if _head_cur(t.head[c])]
        if len(money) == 1:
            return money[0]
        cols = money or cols
    for t_ in (text, asked):                                  # a column for each year
        hit = [c for c in cols if SF.years(t.head[c]) and SF.years(t.head[c]) <= SF.years(t_)]
        if hit or SF.years(t_):
            if len(hit) == 1:
                return hit[0]
            break
    for words in (S.stems(text), SF._wide(S.stems(text)), SF._wide(S.stems(text) | S.stems(asked))):
        score = {c: len(_head_stems(t.head[c]) & words) for c in cols}
        best = max(score.values(), default=0)
        hit = [c for c in cols if score[c] == best]
        if len(hit) > 1:                                      # "agree" is the column Agree, not Strongly agree
            hit = [c for c in hit if _head_stems(t.head[c]) <= words] or hit
        if best and len(hit) == 1:
            return hit[0]
    return cols[0] if len(cols) == 1 else None


def _sums(vals: list[float]) -> set[float]:
    """Every sum of some of these values, when they are few."""
    if len(vals) > 12:
        return {sum(vals)}
    out = {0.0}
    for v in vals:
        out |= {x + v for x in out}
    return out - {0.0}


def _groups(t: E.Table, col: int, rows=None) -> list[list[float]]:
    """The column's values by each word of the other columns, and by month and year."""
    by: dict = {}
    for i in t.data(rows):
        v = t.rows[i][col]
        if not isinstance(v, float):
            continue
        for c, x in enumerate(t.rows[i]):
            if isinstance(x, str) and c != col:
                by.setdefault((c, x.strip().lower()), []).append(v)
                if re.match(r"\d{4}-\d{2}", x):
                    by.setdefault((c, x[:7]), []).append(v)
                    by.setdefault((c, x[:4]), []).append(v)
    return list(by.values())


def _months_of(t: E.Table) -> set[str]:
    if not hasattr(t, "_months"):
        t._months = {m.group(0) for r in t.rows for x in r if isinstance(x, str) for m in [re.match(r"\d{4}-\d{2}", x)] if m}
    return t._months


def _narrowed(t: E.Table, text: str, col: int, names=()) -> bool:
    """The text holds a word that may pick some of the rows only ("in Q2", "to new customers")."""
    left = S.stems(S.mask(text)) - _head_stems(t.head[col]) - _PLAIN_VERBS - {S.stem(w) for n in names for w in n.split()}
    left -= {s for h in t.head for s in _head_stems(h)} | S.stems(re.sub(r"[_.\-]", " ", t.where)) | {S.stem(c) for c in S._CUR}
    if len(_months_of(t)) <= 1:
        left -= _MONTH_WORDS
    left = SF.missing(left, _head_stems(t.head[col]))
    return bool(left - {S.stem(w) for w in "altogether average mean add up down approximately data checked against sum answer".split()})


def _cell_says(t: E.Table, col: int) -> str:
    h = " ".join(w for w in re.split(r"[\s_]+", t.head[col]) if w.upper() not in S._CODES).strip()
    return h or "the amount"


def _agrees(n: S.Num, values, loose: float = 0.0) -> bool:
    return any(n.is_(abs(v) if n.value > 0 else v, loose) or n.scale == 1.0 and v and any(n.is_(abs(v) / k, loose) for k in (1e3, 1e6) if abs(v) >= k)
               or n.is_(abs(v) * 1e3, loose) or n.is_(abs(v) * 1e6, loose) for v in values if v is not None)


def rows_check(ev: E.Evidence, sents: list[str], tables: list) -> list[Finding]:
    """"North made 102,500" when the file gives 120,500 for North."""
    src = [(d, t) for d in ev.docs if not d.made for t in d.tables]
    out = []
    for s in sents if src else ():
        if HYPO.search(s) or PAST.search(s) or "?" in s or "؟" in s:
            continue
        whole = {x for _d, t in src for x in _named_rows(t, s)[0]}
        for c in _clauses(s):                                 # "Sara earns the most, EGP 14,000": the name is in the part before
            far = len(whole) == 1 and not any(_named_rows(t, c)[0] for _d, t in src)
            for n in S.numbers(c):
                if not n.pct:
                    out += _row_value(ev, src, s if far else c, s if far else c, SF.Claim(n, s if far else c, s, ev.asked, _loose(c, n), len(ev.docs) < 2), least=SF.SWAP if far else SF.FAR)
    for rows in tables if src else ():
        head = rows[0]
        for r in rows[1:]:
            if not r or E.TOTAL_ROW.search(r[0]) or not _claim(r[0]):
                continue
            for j in range(1, min(len(r), len(head))):
                ns = S.numbers(r[j])
                if len(ns) == 1 and not ns[0].pct and "%" not in head[j] and _claim(head[j]):
                    line = " | ".join(r[:1] + [head[j]] + [x for k, x in enumerate(r) if k not in (0, j)])
                    out += _row_value(ev, src, r[0], head[j], SF.Claim(ns[0], f"{r[0]} {head[j]}", line, ev.asked, alone=len(ev.docs) < 2), table=True)
    return out


def _row_value(ev, src, label_text: str, about: str, c: SF.Claim, table: bool = False, least: int = SF.FAR) -> list[Finding]:
    n, miss, source = c.n, None, []
    if ev.late or ev.given(n):
        return []
    c.alone = c.alone or len(ev.docs) == len(src) and all(_named_rows(t, label_text)[0] for _d, t in src)
    for d, t in src:
        names, rows = _named_rows(t, label_text)
        rows = t.data(rows)
        if not rows:
            continue
        cells = [v for i in rows for v in t.rows[i] if isinstance(v, float)]
        everything = [*cells, *(sum(x for x in t.rows[i] if isinstance(x, float)) for i in rows)]
        if n.period:                                          # a month's pay said by the year
            everything += [v * k for v in cells for k in (12, 4, 52, 365, 1 / 12, 1 / 4, 1 / 52, 1 / 365)]
        source += cells[:40]
        everything += [x * y for i in rows[:200] for r in [[v for v in t.rows[i] if isinstance(v, float)][:8]] for k, x in enumerate(r) for y in r[k + 1:]]      # users times price
        if _agrees(n, everything, c.loose):
            return []                                         # another table, or another column of the row, says it
        col = _column(t, c.said, "" if table else ev.asked, n)
        if table and col is not None and not (SF._wide(_head_stems(t.head[col])) & S.stems(about) or _head_cur(t.head[col]) & (_head_cur(about) or n.cur)):
            continue
        if n.noun and col is not None and S.stem(n.noun) not in _head_stems(t.head[col]) and any(S.stem(n.noun) in _head_stems(h) for h in t.head):
            continue                                          # "3 departments": a count of another column
        if col is not None and (n.cur and _head_cur(t.head[col]) and not n.cur & _head_cur(t.head[col]) and not table
                                or n.unit and not _head_stems(t.head[col]) & S.stems(n.unit[1])):
            col = None                                        # another currency or unit than this column's
            if n.cur:
                continue
        have = SF.row_words(t, rows)
        strict, look = False, 0
        if len(rows) > 1 and col is not None:
            vals = t.values(col, rows)
            pool = _sums(vals) | {sum(vals) / max(1, len(vals))} | {f(g) for g in _groups(t, col, rows) for f in (sum, max, min)}
            near = len(vals) <= 12 or 0.5 * sum(vals) < n.value < 1.5 * sum(vals)
            if not vals or _narrowed(t, c.said, col, names) or _narrowed(t, ev.asked, col, names) or not near or _agrees(n, pool, c.loose):
                return []
            v = sum(vals)
        elif len(rows) > 1:
            continue
        elif col is not None and isinstance(t.rows[rows[0]][col], float):
            v = t.rows[rows[0]][col]
        else:                                                 # no column is named: only a slip of one of them, or of their sum
            strict = True
            near = [x for x in everything if SF.slip(n, x) == SF.SWAP]
            if not near or n.unit and any(w in S.UNITS for h in t.head for w in E.words(h).split()):
                continue
            v = near[0]
        others = [t.rows[i][k] for k in ([col] if col is not None else []) for i in t.data() if i not in rows and isinstance(t.rows[i][k], float)]
        look = SF.BEFORE if d.old and ev.in_old(d, n) else SF.slip(n, v) or (SF.OTHER if _agrees(n, others) else SF.FAR if v and 0.2 < n.value / v < 5 else 0)
        if look < least or not c.wrong(look, have, ev.words) or strict and look < SF.SWAP:
            continue
        if n.period and look < SF.SWAP and SF.missing({S.stem(n.period)}, have):
            continue
        lines = [ln for ln in ev.tool_text.splitlines() if any(x in E.words(ln) for x in names)][:200]
        if any(_agrees(n, [m.value for m in S.numbers(ln)]) for ln in lines) and not _agrees(n, others):
            return []                                         # this turn worked it out for that name
        miss = miss or (d, t, names, col, v, look)
    if not miss or SF.derived(n, [SF.amount(v) for v in source], c.around, miss[-1] >= SF.SWAP and not n.period):
        return []
    d, t, names, col, v, _look = miss
    name = t.shown(names[0])
    now = " now" if d.old and ev.in_old(d, n) else ""
    cur = _head_cur(t.head[col]) if col is not None else ()
    amount = (next(iter(cur)) + " " if len(cur) == 1 else "") + S.fmt(v)
    changed = f" ({d.name} changed since it was read)" if now else ""
    what = f" ({_cell_says(t, col)})" if col is not None else ""
    return [Finding(f"row:{names[0]}:{n.value}", f'"{_short(about if not table else label_text + ": " + n.raw)}": {t.where}{now} gives {amount} for {name}'
                    f"{what}, not {n.raw}{changed}.",
                    f"{t.where}{now} gives {amount} for {name}, not {n.raw}{changed}.")]


# ----------------------------------------------------------------------------- totals, averages, shares, growth, counts
_TOTAL = re.compile(r"(?i)\b(?:totals?|totall?ed|altogether|in all|overall|combined|together|sum|adds? up to|sums? to)\b|إجمالي|اجمالي|مجموع")
_AVG = re.compile(r"(?i)\b(?:average|mean)\b|متوسط")
_SHARE = re.compile(r"(?i)\b(?:of (?:the |all )?total|shares?|makes? up|accounts? for|of all)\b")
_GROW = re.compile(r"(?i)\b(?:grew|grow(?:n|th|s)?|rose|risen|increas\w+|up|fell|fallen|declin\w+|decreas\w+|dropp?\w*|down)\b")
_COUNT = re.compile(r"(?i)\b(?:lists?|has|have|contains?|there (?:are|is)|includes?|covers?|shows?)\s+(?:only |just |exactly |data (?:for|on) |a total of )*"
                    r"(\d{1,6}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+(?:different |distinct |unique |separate )?([a-z]+)\b([^.;]*)")
_SMALL = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}


def totals_check(ev: E.Evidence, sents: list[str]) -> list[Finding]:
    src = [(d, t) for d in ev.docs if not d.made for t in d.tables]
    out = []
    for s in sents:
        if HYPO.search(s) or PAST.search(s) or not src:
            continue
        ns = S.numbers(s)
        for n in ns:
            avg, share, grow = _AVG.search(s), _SHARE.search(s), _GROW.search(re.sub(r"(?i)\bmak\w+ up\b|\badds? up\b", "", s))
            if n.pct:
                f = _share(src, ev, s, n) if share and not grow else _growth(src, ev, s, n) if grow and not share else None
            elif len(ns) == 1 and avg and not grow:
                f = _over_rows(src, ev, s, n, "average")
            elif len(ns) == 1 and _TOTAL.search(s) and not grow and not re.search(
                    r"(?i)\b(?:more|less|than|ahead|per|each|times|share|difference|minus|excluding|without|except|target|budget)\b", s):
                f = _over_rows(src, ev, s, n, "total")
            else:
                f = None
            out += [f] if f else []
        out += _count(src, s)
    return out


def _products(t: E.Table) -> set[float]:
    """The sums of one column times another, over all rows and for each name: what the stock is worth."""
    out = set()
    for a in t.numeric[:8]:
        for b in t.numeric[:8]:
            if a < b:
                pairs = [(i, t.rows[i][a] * t.rows[i][b]) for i in t.data() if isinstance(t.rows[i][a], float) and isinstance(t.rows[i][b], float)]
                by: dict = {}
                for i, v in pairs:
                    for c, x in enumerate(t.rows[i]):
                        if isinstance(x, str):
                            by[c, x] = by.get((c, x), 0.0) + v
                out |= {sum(v for _i, v in pairs), *by.values()}
    return out


def _over_rows(src, ev, s: str, n: S.Num, what: str) -> Finding | None:
    miss = None
    for d, t in src:
        col = _column(t, s, ev.asked, n)
        names = [x for x in _named_rows(t, s)[0] if not E.TOTAL_ROW.search(x)]                    # the total's own row is no part of it
        for c in t.numeric:                                   # right for any column, group or stored cell: right
            vals = t.values(c)
            groups = [vals, *_groups(t, c)]
            pool = {v for g in groups for v in (sum(g), sum(g) / len(g)) if g} | _sums(vals if len(vals) <= 12 else vals[:1])
            pool |= {r[c] for r in t.rows if isinstance(r[c], float)}
            if _agrees(n, pool, _loose(s, n)):
                return None
        if col is None and what == "total":                   # Qty, Price, Amount: the total's own row has one number
            filled = {c for i in range(len(t.rows)) if any(isinstance(x, str) and E.TOTAL_ROW.search(x) for x in t.rows[i]) for c in t.numeric if isinstance(t.rows[i][c], float)}
            col = filled.pop() if len(filled) == 1 else None
        if col is None or n.cur and _head_cur(t.head[col]) and not n.cur & _head_cur(t.head[col]):
            continue
        if n.unit and not _head_stems(t.head[col]) & S.stems(n.unit[1]):
            continue
        if _agrees(n, _products(t), _loose(s, n)):
            return None                                       # price times quantity
        both = [i for i in t.data() if any(i in t.labels[x] for x in names)] if names else None
        vals = t.values(col, both)
        if len(vals) < 2 or _narrowed(t, s, col, names):
            continue
        v = sum(vals) / (len(vals) if what == "average" else 1)
        if SF.slip(n, v) or v and 0.4 < abs(n.value / v) < 2.5:
            miss = miss or (t, col, v)                        # "EGP 102,554 a month" beside salaries of 34,000: another figure
    if not miss or any(_agrees(n, [m.value for m in S.numbers(c.out[:4000])]) for c in ev.steps if len(c.out) < 4000):
        return None                                           # worked out by a script this turn
    t, col, v = miss
    if ev.said_before(n) and not ev.known(n) and not any(d.old for d, _ in src):
        return None
    return Finding(f"{what}:{n.value}", f'"{_short(s)}": the {what} of {_cell_says(t, col)} in {t.where} is {S.fmt(v)}, not {n.raw}.',
                   f"The {what} of {_cell_says(t, col)} in {t.where} is {S.fmt(v)}, not {n.raw}.")


def _pct_right(n: S.Num, vals) -> bool:
    slack = max(n.step / 2, 0.05) * 1.02
    return any(abs(abs(n.value) - abs(v)) <= slack for v in vals)


def _share(src, ev, s: str, n: S.Num) -> Finding | None:
    miss = None
    for _d, t in src:
        names, rows = _named_rows(t, s)
        rows = t.data(rows)
        if len(names) != 1 or not rows:
            continue
        col = _column(t, s, ev.asked, None)
        got = {}
        for c in t.numeric:
            for g in [t.values(c), *_groups(t, c)]:
                if sum(g):
                    got.setdefault(c, []).append(100 * sum(t.values(c, rows)) / sum(g))
        if _pct_right(n, [v for x in got.values() for v in x]) or ev.known(n):
            return None
        if col in got and not _narrowed(t, s, col, [*names, "share make up account of total"]):
            miss = miss or (t, names[0], col, got[col][0])
    if not miss:
        return None
    t, name, col, v = miss
    return Finding(f"share:{n.value}", f'"{_short(s)}": {t.shown(name)} is {v:.1f}% of {_cell_says(t, col)} in {t.where}, not {n.raw}.',
                   f"{t.shown(name)} is {v:.1f}% of {_cell_says(t, col)} in {t.where}, not {n.raw}.")


def _growth(src, ev, s: str, n: S.Num) -> Finding | None:
    """"Revenue grew 18% from Q1 2025 to Q1 2026", by the two rows it names."""
    m = re.search(r"(?i)\b(?:from|between)\s+(.{2,40}?)\s+(?:to|and)\s+(.{2,40}?)(?:[.,;]|$)", s)
    if not m or re.search(r"(?i)\b(?:cagr|a year|per year|annual|each|average|points?)\b", s) or sum(x.pct for x in S.numbers(s)) != 1:
        return None
    for _d, t in src:
        a, b = (t.data(_named_rows(t, x)[1]) for x in m.groups())
        col = _column(t, s, ev.asked, None)
        if not a or not b or a == b or col is None:
            continue
        rates = {c: 100 * (sum(t.values(c, b)) / sum(t.values(c, a)) - 1) for c in t.numeric if sum(t.values(c, a))}
        if _pct_right(n, rates.values()) or col not in rates or ev.known(n):
            return None
        return Finding(f"growth:{n.value}", f'"{_short(s)}": from {m.group(1)} to {m.group(2)}, {_cell_says(t, col)} in {t.where} changed by '
                       f"{rates[col]:.1f}%, not {n.raw}.", f"By {t.where} the change is {rates[col]:.1f}%, not {n.raw}.")
    return None


def _count(src, s: str) -> list[Finding]:
    m = _COUNT.search(s)
    if not m or len(src) != 1:
        return []
    said = int(m.group(1)) if m.group(1).isdigit() else _SMALL[m.group(1).lower()]
    noun, rest = m.group(2), S.stems(m.group(3)) - {"file", "data", "sheet", "tabl"}
    t = src[0][1]
    data = t.data()
    n_rows = {len(data), len(t.rows), len(t.rows) + 1}
    if rest or re.search(r"(?i)\b(?:top|with|where|whose|above|below|of which|new|other|more|missing)\b", s):
        return []
    if noun.lower().rstrip("s") in ("row", "record", "entrie", "entry", "line"):
        have, right = len(data), n_rows
    else:
        cols = [c for c, h in enumerate(t.head) if S.stem(noun) in _head_stems(h) and c not in t.numeric]
        if not cols:
            return []
        have = len({str(t.rows[i][cols[0]]).strip().lower() for i in data if t.rows[i][cols[0]] not in (None, "")})
        right = {have, have + 1} if len(data) != len(t.rows) else {have}
        if len(data) != have:
            right |= {len(data)}
    if said in right:
        return []
    word = noun if have != 1 else noun.rstrip("s")
    return [Finding(f"count:{said}{noun}", f'"{_short(s)}": {t.where} has {have} {word}, not {said}.', f"{t.where} has {have} {word}, not {said}.")]


# ------------------------------------------------------------------------------------------- a number from a sentence
def text_check(ev: E.Evidence, sents: list[str]) -> list[Finding]:
    """"The monthly fee is USD 15,200" when the contract's one sentence about the monthly fee says 12,500."""
    docs = [d for d in ev.docs if not d.made and d.text and not (d.tables and d.path.lower().endswith((".csv", ".tsv", ".xlsx", ".xlsm")))]
    out, reply, before = [], " ".join(sents), ev.user_words.rsplit(ev.asked, 1)[0] if ev.asked else ""
    for s in sents if docs else ():
        plain = re.sub(r"(?i)\bat year end\b|\bmay\b", "", s)  # "either party may end the lease": how contracts speak
        if PAST.search(plain) or "?" in s or "؟" in s or '"' in s or "“" in s or "«" in s or S.ranges(s):
            continue
        for c, n, bare, aside in _said(plain, docs):
            if ev.late or ev.given(n) or n.pct and not n.period and abs(n.value) in (0, 100) \
                    or re.search(r"%\s+of\s+(?:[A-Z]{3}\s?|[$€£])?$", S.plain(c)[:n.start]):
                continue
            hit = SF.in_text(docs, SF.Claim(n, c, bare, ev.asked, _loose(c, n), len(ev.docs) < 2, whole=plain, aside=aside, before=before), ev.words,
                             lambda d, n=n: bool(d.old) and ev.in_old(d, n), HYPO, reply)
            if not hit or n.pct and re.match(r"\s*of\b", n.after) and SF.slip(n, hit[1].n.value) < SF.SWAP:
                continue                                  # "6.4% of revenue": worked out from two figures
            d, text = hit[0], hit[1].text
            now = " now" if d.old and ev.in_old(d, n) else ""
            changed = f" ({d.name} changed since it was read)" if now else ""
            out.append(Finding(f"text:{n.value}", f'"{_short(c)}": {d.name}{now} says "{_short(text)}"{changed}, not {n.raw}.',
                               f'{d.name}{now} says "{_short(text)}", not {n.raw}.'))
    return out


# ------------------------------------------------------------------- the right digits with another currency, unit or scale
def units_check(ev: E.Evidence, sents: list[str], tables: list) -> list[Finding]:
    out = []
    for s in sents:
        if HYPO.search(s) and not re.search(r"(?i)\bmaximum|minimum\b", s) or re.search(r"(?i)\b(?:convert\w*|equals?|equivalent|at \d+[^.]* per|instead of|not)\b|[=≈]", s):
            continue
        for n in S.numbers(s):
            if not (n.cur or n.unit or n.scale != 1.0 or n.period) or ev.given(n):
                continue
            bare = ST.own_aside(s, n.start) or ST.without_asides(s, n.start)
            words = SF.content(bare) - ST._FREE or SF.content(ev.asked) - ST._FREE or SF.content(s) - SF._GOES_ON
            f = _unit(ev, s, words, n, not SF.content(bare) - ST._FREE)
            out += [f] if f else []
    return out


def _unit(ev, s: str, words: set, n: S.Num, nameless: bool) -> Finding | None:
    if ev.late:
        return None
    if n.cur and any(_head_cur(x) & n.cur for x in [ev.user_words]):
        return None                                           # the person named that currency
    tables = [] if not n.cur else [(d, t, c) for d in ev.docs if not d.made for t in d.tables for c in t.numeric if _head_cur(t.head[c])]
    same = [(d, t, c) for d, t, c in tables if any(isinstance(r[c], float) and n.is_(r[c]) for r in t.rows)]
    if same and not any(_head_cur(t.head[c]) & n.cur for _d, t, c in same) and n.value >= 10:
        others = [m for d in ev.docs if not d.tables for x, _w in d.sentences for m in S.numbers(x) if m.is_(n.value) and m.cur & n.cur]
        if not others and _named_rows(same[0][1], s)[0]:
            d, t, c = same[0]
            cur = "/".join(sorted(_head_cur(t.head[c])))
            return Finding(f"cur:{n.value}", f'"{_short(s)}": {t.where} gives {_cell_says(t, c)} in {cur} ("{t.head[c]}"), not {n.raw}.',
                           f"{t.where} gives this amount in {cur}, not as {n.raw}.")
    seen = _same_digits(ev, n, words)
    if not seen and nameless:                     # "The total is USD 117,420": no words, so every place with these digits
        seen = _same_digits(ev, n, set())
        if len(re.sub(r"\D|0+$", "", n.raw)) < 4 and not any(m.value == f.n.value for d, _t, m, _k in seen for f in ST.totals(d)):
            return None
    if not seen:
        return None
    for d, text, m, _k in seen:                               # one place that agrees is enough
        if _fits(n, m, text, s):
            return None
    d, text, m, _k = max(seen, key=lambda x: x[3])
    if n.scale != m.scale and ev.known(n, scaled=False):
        return None
    return Finding(f"unit:{n.raw}", f'"{_short(s)}": {d.name} says "{_short(text)}", so {n.raw}{_tail(n)} has the wrong '
                   f"{_what(n, m)}.", f'{d.name} says "{_short(text)}", not {n.raw}{_tail(n)}.')


def _same_digits(ev, n: S.Num, words: set) -> list:
    """(document, sentence, number, words it shares) for each place with the digits of n."""
    seen, digits = [], n.value / n.scale
    for d in ev.docs:
        for text, have in () if d.made else d.sentences:
            hit = len(words - SF.missing(words, have))
            if not words or hit and 2 * hit >= len(words):
                seen += [(d, text, m, hit) for m in S.numbers(text) if abs(m.value / m.scale - digits) < 1e-9 and m.pct == n.pct]
    return seen


def _tail(n: S.Num) -> str:
    return f" {n.unit[1]}" if n.unit and n.unit[1][0] != "°" else f" per {n.period}" if n.period else ""


def _what(n, m) -> str:
    return ("currency" if n.cur and m.cur and not n.cur & m.cur else "size" if n.scale != m.scale else
            "unit" if n.unit and m.unit and n.unit[1] != m.unit[1] else "period")


def _fits(n: S.Num, m: S.Num, text: str, s: str) -> bool:
    """The two carry nothing that contradicts: the same currency, unit, scale and period, or one of them says none."""
    if n.cur and m.cur and not n.cur & m.cur:
        return False
    if n.scale != m.scale:
        return not (n.scale != 1.0 and m.scale != 1.0)
    if n.unit and m.unit and n.unit[0] == m.unit[0] and n.unit[1] != m.unit[1]:
        return False
    return not (n.period and m.period and n.period != m.period)


# ---------------------------------------------------------------------------------------------------------------- dates
def dates_check(ev: E.Evidence, reply: str, sents: list[str]) -> list[Finding]:
    out = []
    source = S.plain(ev.now_text)
    for said, d in S.weekdays_off(reply):
        if said not in source:
            day = d.strftime("%A")
            out.append(Finding(f"weekday:{d}", f'"{said}": {S.says_date(d)} is a {day}.', f"{S.says_date(d)} is a {day}."))
    known = {x for _s, _e, ds in S.dates(ev.now_text) for x in ds}
    said = {x for _s, _e, ds in S.dates(reply) for x in ds}
    there = _dated(ev) if said - known else []
    for s in sents:
        out += _span(s)
        if HYPO.search(re.sub(r"(?i)\bmay\b", "", s)) or PAST.search(s) or not there:
            continue
        for _s, _e, ds in S.dates(s):
            if any(x in known for x in ds) or len(ds) != 1 or _SPAN.search(S.plain(s)):
                continue
            x = ds[0]
            c = SF.Claim(S.Num("", 0, 0, 0.0, 1.0), s, s, ev.asked)
            ws = SF._wide(c.words - SF._NEUTRAL)
            top = max((len(ws & have) for _d, _t, _y, have in there), default=0)
            for d, text, y, have in there if top else ():
                if len(ws & have) < top or y in said:         # the date of the file is there too: this is another day
                    continue
                if c.wrong(_date_slip(x, y), have, ev.words) and not _shift_of(x, y, ev, s):
                    out.append(Finding(f"date:{x}", f'"{_short(s)}": {d.name} says "{_short(text)}" The date there is {S.says_date(y)}, not {S.says_date(x)}.',
                                       f"{d.name} says {S.says_date(y)}, not {S.says_date(x)}."))
                    break
    return out


def _dated(ev: E.Evidence) -> list:
    """(document, its words, a date in them, their stems) for each date of the files; a row brings its column's name."""
    out = []
    for d in ev.docs:
        if d.made:
            continue
        for t in d.tables:
            for r in t.rows[:3000]:
                line = " | ".join(str(v) for v in r if v not in (None, ""))
                for h, v in zip(t.head, r):
                    for _s, _e, ds in S.dates(v) if isinstance(v, str) else ():
                        out += [(d, line, ds[0], S.stems(re.sub(r"[_|]", " ", line + " " + h)))] if len(ds) == 1 else []
        if not d.tables or d.path.lower().endswith(".docx"):
            for text, have in d.sentences:                    # "valid from 10 June 2026 to 9 June 2027": a start and an end
                for s, _e, ds in S.dates(text):
                    m = re.search(r"(?i)\b(from|to|until|till|through)\s*(?:the )?$", S.plain(text)[:s])
                    out += [(d, text, x, have | ({"start" if m.group(1).lower() == "from" else "end"} if m else set())) for x in ds]
    return out


def _date_slip(x, y) -> int:
    """How much one date looks like a slip for another."""
    if (x.day, x.month, x.year) == (y.month, y.day, y.year):
        return SF.SWAP
    if (x.day == y.day) + (x.month == y.month) + (x.year == y.year) != 2:
        return 0
    if x.day == y.day:
        return SF.ONE
    a, b = f"{x.day:02d}", f"{y.day:02d}"
    return SF.SWAP if a == b[::-1] else SF.ONE if a[0] == b[0] or a[1] == b[1] else 0


def _shift_of(x, y, ev, s: str) -> bool:
    """x is y plus a number of days, weeks, months or years that the document or the person gave."""
    if not re.search(r"(?i)\b(?:after|before|later|within|days?|weeks?|months|years|notice|deadline|expir\w*|ends?|due|until|renew\w*)\b|بعد|قبل|ينتهي", s + " " + ev.asked):
        return False
    ks = {(int(n.value), n.unit[1]) for t in [ev.user_words, *(d.text[:100_000] for d in ev.docs)] for n in S.numbers(t)
          if n.unit and n.unit[0] == "time" and n.value == int(n.value) and abs(n.value) < 5000}
    ks |= {(_SMALL[m.group(1).lower()], m.group(2).lower() + "s") for t in [ev.user_words, *(d.text[:100_000] for d in ev.docs)]
           for m in re.finditer(r"(?i)\b(" + "|".join(_SMALL) + r")[ -](day|week|month|year)s?\b", t)}
    return any((lambda z: z and abs((z - x).days) <= 1)(S.shifted(y, k * sign, u)) for k, u in ks for sign in (1, -1))


_SPAN = re.compile(r"(?i)\b(\d{1,4})[ -](day|week|month|year)s?\b[^.\d]{0,20}?\b(from|after|before)\s+")


def _span(s: str) -> list[Finding]:
    """"24 months from 3 April 2026 ends in April 2029"."""
    m = _SPAN.search(S.plain(s))
    if not m or re.search(r"(?i)\b(?:working|business|banking)\b", s):
        return []
    ds = S.dates(s)
    a = next((x for x in ds if x[0] == m.end() or x[0] - m.end() in range(0, 5)), None)
    if not a or len(a[2]) != 1:
        return []
    rest = S.plain(s)[a[1]:]
    if not re.match(r"(?i)[^.\d]{0,25}\b(?:is|ends?|expires?|falls?|on|in|=)\b", rest) and "=" not in rest[:6]:
        return []
    n = int(m.group(1)) * (-1 if m.group(3).lower() == "before" else 1)
    want = S.shifted(a[2][0], n, m.group(2).lower() + "s")
    b = next((x for x in ds if x[0] > a[0]), None)
    if want is None:
        return []
    if b:
        right = any(abs((x - want).days) <= 1 for x in b[2])
        got, said = S.says_date(want), S.plain(s)[b[0]:b[1]]
    else:
        my = S.MONTH_YEAR.search(rest)
        if not my:
            return []
        import datetime as dt
        ok = {(want + dt.timedelta(days=k)).strftime("%Y-%m") for k in (-1, 0)}
        right = f"{my.group(2)}-{S._MONTHS[my.group(1).lower()]:02d}" in ok
        got, said = f"{S.says_date(want)}", my.group(0)
    return [] if right else [Finding(f"span:{said}", f'"{_short(s)}": that comes to {got}, not {said}.', f"That comes to {got}, not {said}.")]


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
    if want and abs(said / want - 1) <= 0.35 and max(abs(said), abs(want)) >= 5 or SF.slip(replace(r, scale=1.0), want) == SF.SWAP:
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
    for s in parts(reply)[0]:
        out += _from_to(s)
    return out


def _from_to(s: str) -> list[Finding]:
    """"grew from 450 to 500, about 15%"."""
    if not _GROW.search(s) or re.search(r"(?i)\b(?:cagr|a year|per year|annual\w*|each|average|points?|margin|respectively)\b", s):
        return []
    ns = S.numbers(s)
    pcts = [n for n in ns if n.pct]
    amounts = [n for n in ns if not n.pct]
    if len(pcts) != 1 or len(amounts) < 2:
        return []
    a, b = amounts[0], amounts[1]
    between, head = S.plain(s)[a.end:b.start], S.plain(s)[:a.start]
    if not re.search(r"(?i)\bfrom\s+(?:[A-Z]{3}\s?|[$€£])?$", head[-12:]) or not re.fullmatch(r"(?i)\s*(?:[a-z ]{0,14})?\s*to\s+(?:[A-Z]{3}\s?|[$€£])?", between) or a.value <= 0:
        return []
    n = pcts[0]
    apart = S.plain(s)[b.end:n.start] if n.start > b.end else S.plain(s)[n.end:a.start]
    if len(apart) > 45 or re.search(r"[;:]|\b(?:cut|and)\b", apart):               # "...; cut the cost by 6%"
        return []
    if b.scale != a.scale and 1.0 in (a.scale, b.scale) or a.cur and b.cur and not a.cur & b.cur:
        return []
    rate = 100 * (b.value / a.value - 1)
    err = 100 * (a.fine + b.fine + 1e-9) / a.value * (1 + b.value / a.value)
    if abs(abs(n.value) - abs(rate)) <= n.step / 2 + err + 0.01:
        return []
    return [Finding(f"rate:{n.value}", f'"{_short(s)}": from {a.raw} to {b.raw} is {rate:+.1f}%, not {n.raw}.', f"From {a.raw} to {b.raw} is {rate:+.1f}%, not {n.raw}.")]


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
            if not min(every) <= v <= max(every) or min(every) < 0 or SF._slip(v, want):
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
                if timed and not SF._slip(n.value, want):
                    continue                                  # steps may run side by side
                if any(_agrees(n, [sum(t.values(c))]) for d in ev.docs for t in d.tables for c in t.numeric):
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
    lang = S.language(" ".join(sents))
    out: list[Finding] = []
    checks = [lambda: RS.done_check(ev, final, made), lambda: RS.read_check(ev, final), lambda: RS.books_check(ev, final, _own_books(agent, g, ev, final, made), agent.root),
              lambda: RS.links_check(ev, final), lambda: RS.pages_check(ev, sents), lambda: RS.quotes_check(ev, final),
              lambda: sums_check(final), lambda: table_sums_check(ev, final, tables), lambda: dates_check(ev, final, sents)]
    if lang in ("", "en", "ar") and ev.docs:                  # the words that make a number a plan or a comparison are
        checks += [lambda: rows_check(ev, sents, tables), lambda: totals_check(ev, sents),       # known in these languages
                   lambda: units_check(ev, sents, tables), lambda: text_check(ev, sents)]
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
        "you are right, keep it and say in a few words what it rests on. Then give the whole answer again, without "
        "mentioning this message.")


_ARABIC = [
    (r'(.+?)(?: now)? gives (.+?) for (.+?), not (.+?)(?: \(.*\))?\.', r"\3 في \1: \2، وليس \4."),
    (r'(.+?)(?: now)? says "(.*)", not (.+?)\.', r'ورد في \1: "\2"، وليس \3.'),
    (r"(.+?)(?: now)? says (.+?), not (.+?)\.", r"ورد في \1: \2، وليس \3."),
    (r"The total of (.+?) in (.+?) is (.+?), not (.+?)\.", r"مجموع \1 في \2 هو \3، وليس \4."),
    (r"The average of (.+?) in (.+?) is (.+?), not (.+?)\.", r"متوسط \1 في \2 هو \3، وليس \4."),
    (r"The rows of the table add up to (.+?), not (.+?)\.", r"مجموع صفوف الجدول هو \1، وليس \2."),
    (r"This step failed(?: for (.+?))?, so it was not done: (.+)", r"فشلت هذه الخطوة ولم تُنفذ \1: \2"),
    (r"(.+?) is (.+?), not (.+?)\.", r"\1: الصحيح \2، وليس \3."),
]


def _in_arabic(line: str) -> str:
    """The plain line for an Arabic reply; one of another shape stays as it is."""
    for a, b in _ARABIC:
        m = re.fullmatch(a, line, re.S)
        if m:
            return re.sub(r" +(?=[ :])", "", m.expand(b))
    return line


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
    if S.language(final) == "ar":
        return "", final.rstrip() + "\n\nيرجى التحقق: " + " ".join(_in_arabic(f.line) for f in bad[:4])
    return "", final.rstrip() + "\n\nPlease check: " + " ".join(f.line for f in bad[:4])
