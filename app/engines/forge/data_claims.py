"""What the slides say about the user's own table, read against the table.

The number checks ask whether a figure is in the files. They do not ask whether the sentence around it is true: "WR-02 scores
71, below SR-02" (66), "none opens before October 2027" (one opens in August) and "ER-04 size and rent inputs are missing" (both
are in the file) all passed, on two decks made from one CSV (24 Dec 2026). Here the order of every column, the first and last
date, who is in which group and which cells are empty are worked out in code; one model call reads the slides' lines against
them, and a correction goes in only when every number in it comes from the table or the line it replaces.

    review(slides, facts, client, only=None, main_model=None) -> report     # slides are edited in place
"""
from __future__ import annotations

import json
import re
import uuid
from concurrent.futures import ThreadPoolExecutor

from .whole import MONTH  # noqa: E402
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_PAIR = re.compile(r"([^:;]{1,40}): ([^;]*)(?:;|$)")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_GONE = re.compile(r"(?i)\b(?:missing|not (?:available|given|provided|supplied|stated|recorded|held|known)|unavailable|incomplete|partial data|"
                   r"no (?:data|figure|value)s?)\b")
MAX_ROWS = 60

PROMPT = """You check the sentences of a slide deck against the user's own table. You get the table, facts worked out from it
(the order of each column, the dates in order, the groups, the empty cells), and the deck's lines, each with an id. Under a line
that names rows of the table stand those rows' own values, each with its place in the order.
Find every line that says something the table shows to be false: a wrong comparison ("A scores below B" when it scores above), a
wrong "highest", "lowest", "first", "last", "only", "none", "all", "every", "before" or "after", a wrong count or total, a status or
date of the wrong row, a figure given to the wrong row, or a note that data is missing when the table has it.
Read a line as its reader would. A line that is true, or that the table cannot settle, is left out. A comparison that does not say
with what is left out too; one that says "every other site", "of the group", "on the list" or "none" is read against all of them.
A recommendation, a request, a plan or an opinion is not a claim about the table: it stays, with the rows it names. A figure
you cannot work out exactly from the table stays too.
The deck has other sources: a part of a line the table says nothing about stays word for word in the corrected line.
For each false line give the corrected line: the same language, style, bold marks (**) and about the same length, true by the table,
only with names (as the table writes them) and figures from the table. When nothing true is left to say, give "" and the line is taken out.
For each line: what it claims, what the rows it speaks of show, whether every one of them bears it out. One row against it makes the
line false. Decide each line once and go on to the next.
Return ONLY JSON: {"edits": [{"id": "s2.3", "text": "the corrected line", "why": "what the table shows"}]}"""


PROMPT_FILES = """You check the lines of a slide deck against the user's own files, given in full under FILES, and the request under GIVEN.
The writer had nothing else: no web page, no talk with anyone. Find every line that states as a fact something the files do not say: a
cause, a date, a name, a decision, an amount, a trend or a result that stands nowhere in them, or one the files contradict.
A line that says what the files say in other words, a sum or a difference of their figures, and a recommendation, a condition or a next
step worded as one stay as they are. For each other line give the corrected line: the same language, style, bold marks (**) and
about the same length, only with what the files say; when nothing is left to say, give "" and the line is taken out.
Return ONLY JSON: {"edits": [{"id": "s2.3", "text": "the corrected line", "why": "what the files say, or that they do not say it"}]}"""
CONFIRM_FILES = """You are the second reader. A first reader wants to change lines of a slide deck because the user's files, given in full
under FILES, do not bear them out. The first reader is often wrong. Look for the place in the files that bears the line out. Say "no"
when there is one, or when the line is a recommendation, a plan or an opinion worded as one. Say "yes" when there is none and every part of
the changed line is in the files. Return ONLY JSON: {"items": [{"id": "s2.3", "answer": "yes"}]}"""


def rows_of(facts: list[dict]) -> list[list[dict]]:
    """The user's tables as the facts hold them ("Site: NR-01; Score: 88; ..."): rows with the same column names."""
    groups: dict = {}
    for f in facts or []:
        if not isinstance(f, dict) or f.get("agent_asserted"):
            continue
        got = [(k.strip(), v.strip()) for k, v in _PAIR.findall(str(f.get("text") or ""))]
        if len(got) >= 3 and len({k for k, _ in got}) == len(got):
            groups.setdefault(tuple(k for k, _ in got)[:1], []).append(dict(got))
    return [g for g in groups.values() if len(g) >= 3]


def _num(v: str) -> float | None:
    m = re.fullmatch(r"[^\d-]{0,4}(-?\d[\d,]*(?:\.\d+)?)\s*%?", str(v).strip())
    return float(m.group(1).replace(",", "")) if m and _date(v) is None else None      # "Oct 2027" is a date, not 2027


def _date(v: str) -> tuple | None:
    m = re.fullmatch(rf"(?i)(?:(\d{{1,2}})\s+)?({MONTH})\.?\s+((?:19|20)\d\d)", str(v).strip())       # "Marketing 2027" is no March
    if m:
        return int(m.group(3)), MONTHS[m.group(2)[:3].lower()], int(m.group(1) or 0)
    m = re.fullmatch(r"((?:19|20)\d\d)-(\d\d)(?:-(\d\d))?(?:[ T].*)?", str(v).strip())
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else None


_SIZE = (r"\b(?:sq\w* ?m\w*|square met\w*|sqm|m2|m²|area|size)\b|المساحة|م²", r"\b(?:units?|qty|quantity|how many|pieces|number|count)\b|الكمية|العدد",
         r"\b(?:heads?|headcount|staff|employees|people|persons?)\b|الموظف", r"\bhours?\b|ساع", r"\bmonths?\b|شهر", r"\b(?:days?|nights?)\b|يوم|ليلة")
_RATE = re.compile(r"(?i)^(.+?)\s*(?:\bper\b|/|لكل|\bللـ?)\s*(.+)$|^((?:unit|price|cost).*)$")
_NOT_COUNTED = re.compile(r"(?i)score|rating|rank|year|grade|index|%|percent|\bid\b|درجة|تقييم|سنة|نسبة")


def with_worked_out(rows: list[dict]) -> list[dict]:
    """The rows with what follows from them: the total where the table holds a size and a rate ("Square metres" x "Rent SAR per
    sqm") and that total for each one of what is counted ("for each of Homes within 1.5 km"). A deck was given 190 riyals "per
    1,000 homes" for 190 a home, and the reader who had no such column "corrected" the right figure (24 Dec 2026)."""
    cols = list(dict.fromkeys(k for r in rows for k in r))
    nums = {c: [_num(r.get(c, "")) for r in rows] for c in cols}
    whole = [c for c in cols if all(v is not None for v in nums[c])]
    for rate in whole:
        m = _RATE.match(rate)
        if not m:
            continue
        unit = m.group(2) or "unit"
        kind = next((k for k in _SIZE if re.search(k, unit, re.I)), None)
        size = next((c for c in whole if kind and c != rate and not _RATE.match(c) and re.search(kind, c, re.I)), None)
        if not size:
            continue
        total = f"{(m.group(1) or rate).strip()} in total ({size} x {rate})"
        out = [dict(r, **{total: f"{a * b:,.0f}"}) for r, a, b in zip(rows, nums[size], nums[rate])]
        for c in whole:
            if c not in (rate, size) and not _RATE.match(c) and not _NOT_COUNTED.search(c) and min(nums[c]) >= 100:
                for r, a, b, n in zip(out, nums[size], nums[rate], nums[c]):
                    r[f"that total for each one of {c}"] = f"{a * b / n:,.1f}"
        return out
    return rows


def derived_facts(facts: list[dict]) -> list[dict]:
    """The worked-out columns as facts, so a writer copies them and the figure check knows them."""
    out = []
    for t in rows_of(facts):
        more = with_worked_out(t)
        cols = [c for c in more[0] if c not in t[0]]
        label = _label(t, list(t[0]))
        for c in cols if len(t) <= MAX_ROWS else []:
            out.append({"id": f"W{len(out) + 1}", "calc": True,
                        "text": f"{c}, worked out from the table - " + ", ".join(f"{_name(r, label[:1])} {r[c]}" for r in more)})
        for line in orders(t) if len(t) <= MAX_ROWS else []:
            out.append({"id": f"W{len(out) + 1}", "calc": True, "text": f"The order of the table, worked out from it - {line}"})
    return out


def _ranked(rows: list[dict], c: str) -> list[tuple] | None:
    """(value, row) of a column in its order: numbers from the highest, dates from the earliest. None for a column of words."""
    for read in (_num, _date):
        keyed = [(read(r.get(c, "")), r) for r in rows]
        if sum(k is not None for k, _ in keyed) >= max(3, 0.7 * len(rows)):
            return sorted((x for x in keyed if x[0] is not None), key=lambda x: x[0], reverse=read is _num)
    return None


def orders(rows: list[dict]) -> list[str]:
    """Who stands where in every column, and who is in which group. A writer who had to sort 14 rows in their head left the fourth
    best site out of "the five best" and put the sixth in (24 Dec 2026)."""
    cols = list(rows[0])
    label, out = _label(rows, cols)[:1], []
    for c in cols:
        got = None if c in label else _ranked(rows, c)
        if got and len({k for k, _ in got}) > 2:
            how = "from the highest" if isinstance(got[0][0], float) else "from the earliest"
            line = ", ".join(f"{i}. {_name(r, label)} {r[c]}" for i, (_, r) in enumerate(got[:20], 1))
            out.append(f"{c} {how}: {line}" + (f" and {len(got) - 20} more" if len(got) > 20 else ""))
        elif c not in label:
            by: dict = {}
            for r in rows:
                by.setdefault(r.get(c, ""), []).append(_name(r, label))
            if 1 < len(by) <= 6 and max(map(len, by.values())) > 1:
                out.append(f"{c}: " + "; ".join(f"{v or 'empty'} ({len(ns)}): {', '.join(ns[:20])}" for v, ns in by.items()))
    return out


_COUNT = {w: i for i, ws in enumerate(("two|موقعين", "three|ثلاثة|ثلاث", "four|أربعة|أربع", "five|خمسة|خمس", "six|ستة|ست", "seven|سبعة|سبع",
                                       "eight|ثمانية|ثماني", "nine|تسعة|تسع", "ten|عشرة|عشر"), 2) for w in ws.split("|")}
_BEST = re.compile(r"(?i)\b(?:top|best|highest|leading|strongest)\b|أفضل|أعلى|أقوى")
_WORST = re.compile(r"(?i)\b(?:bottom|worst|lowest|weakest|cheapest)\b|أدنى|أضعف|أقل|أرخص|أسوأ")
_PICKED = re.compile(r"(?i)recommend|shortlist|proposed|select|موصى|مقترح|مختار")


def not_the_top(slides: list[dict], facts: list[dict]) -> dict[int, list[str]]:
    """{slide number: messages} for an exhibit called "the five best" that is not the first five of the column it shows, and for one
    that shows most rows of the table and leaves a few out without a word."""
    tables = [t for t in rows_of(facts) if len(t) <= MAX_ROWS]
    out: dict[int, list[str]] = {}
    for n, s in enumerate(slides or [], 1):
        parts = [p for p in s.get("parts") or [] if isinstance(p, dict)]
        for x, head in [(s.get("chart"), ""), (s.get("table"), "")] + [(p.get("chart"), p.get("heading")) for p in parts] + [(p, p.get("heading")) for p in parts if p.get("rows")]:
            if not isinstance(x, dict):
                continue
            names = [str(c).strip() for c in x.get("categories") or [r.get("label") if isinstance(r, dict) else (r or [""])[0] for r in x.get("rows") or []]]
            for t in tables:
                key = _label(t, list(t[0]))[0]
                at = {r[key].lower(): r for r in t if r.get(key)}
                shown = [r for c in names if (r := at.get(c.lower()) or next((r for k, r in at.items() if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", c.lower())), None))]
                if len(shown) < 2 or len(shown) < len(names) or len(shown) == len(t):
                    continue
                said = " ".join(str(v or "") for v in (s.get("topic"), s.get("title"), s.get("subtitle"), head, x.get("title")))
                count = {len(shown)} & ({int(v) for v in re.findall(r"(?<![\d.,-])\d{1,2}(?![\d.,-])", said)} | {_COUNT[w] for w in re.findall(r"\w+", said.lower()) if w in _COUNT})
                vals = [_num(str(v)) for v in ((x.get("series") or [{}])[0].get("values") or [])] if len(x.get("series") or []) == 1 else []
                col = next((c for c in t[0] if vals and len(vals) == len(shown) and all(v is not None and _num(r.get(c, "")) == v for v, r in zip(vals, shown))), None)
                side = 1 if _BEST.search(said) else -1 if _WORST.search(said) else 0
                if col and count and side and not _PICKED.search(said):
                    order = [r for _, r in _ranked(t, col) or []][::side]
                    k = len(shown)
                    if len(order) > k and sorted(vals, reverse=side > 0) != sorted((_num(r[col]) for r in order[:k]), reverse=side > 0):
                        true = ", ".join(f"{r[key]} {r[col]}" for r in order[:k])
                        out.setdefault(n, []).append(
                            f"the slide says these are the {k} {'highest' if side > 0 else 'lowest'} by {col}; the table's are {true}. Show those {k}, in the "
                            "chart and in every line, or say in the title and the subtitle by what else the ones shown were picked")
                elif 0.6 * len(t) <= len(shown) and not count and not _PICKED.search(said) and not re.search(rf"(?<![\d.,]){len(t)}(?![.,]?\d)", " ".join([said] + [str(f) for f in s.get("footnotes") or []])):
                    left = [r[key] for r in t if r not in shown]
                    out.setdefault(n, []).append(f"the exhibit shows {len(shown)} of the {len(t)} rows of the table and does not say so: add {', '.join(left[:8])}, "
                                                 f"or say in the subtitle that it shows {len(shown)} of {len(t)} and which were left out")
    return out


_PER_1000 = re.compile(r"(?i)((?:\bper|\bfor every|لكل|/)\s*)(\**)(?:1[,.]?000|(?:a )?thousand|ألف)(\**\s+)(homes|people|customers|residents|households|units|visits)?")
_ONE = {"homes": "home", "people": "person", "customers": "customer", "residents": "resident", "households": "household", "units": "unit", "visits": "visit"}


def right_scale(slides: list[dict], tables: list[list[dict]], only=None) -> list[dict]:
    """"190 riyals per 1,000 homes" where the table gives 190 for each home: the thousand goes, in every line of the deck."""
    rates = [v for t in tables for c in t[0] if c.startswith("that total for each one of ") for r in t if (v := _num(r[c]))]
    if not rates:
        return []
    from .clarity import _set
    found = [(i, p, t, [float(n.replace(",", "")) for n in _NUM.findall(_PER_1000.sub(" ", t))]) for i, p, t in all_lines(slides, only) if _PER_1000.search(t)]
    is_one = lambda x: any(abs(x - r) <= max(0.6, r * 0.01) for r in rates)              # noqa: E731
    is_thousand = lambda x: any(abs(x - r * 1000) <= r * 20 for r in rates)               # noqa: E731
    if not any(is_one(x) for *_, ns in found for x in ns) or any(is_thousand(x) for *_, ns in found for x in ns):
        return []
    out = []
    for i, p, t, _ in found:
        new = _PER_1000.sub(lambda m: m.group(1) + m.group(2) + (m.group(3) if m.group(2) else m.group(3).lstrip()) + _ONE.get((m.group(4) or "").lower(), m.group(4) or ""), t)
        _set(slides, p, new)
        out.append({"id": i, "old": t, "new": new, "issue": "the table gives this for one, not for a thousand"})
    return out


ALIAS = "also written"
_N = r"(\d{1,2}|" + "|".join(sorted((w for w in _COUNT if w != "موقعين"), key=len, reverse=True)) + ")"
_TOP = re.compile(rf"(?i)\b(?:top|best|highest[- ](?:scoring|rated|ranked))\s+{_N}\b|\b{_N}\s+(?:best|top|highest[- ](?:scoring|rated|ranked))\b|"
                  rf"(?<!\w)(?:ال)?{_N}\s+(?:الأوائل|الأولى|الأوَل|الأفضل)|(?:أفضل|أعلى)\s+{_N}(?!\w)")
_RANKS = re.compile(r"(?i)\bscore\b|\brating\b|\bpoints\b|درجة|تقييم")
_NOT_IN = re.compile(r"(?i)(?:\b(?:not|never|nor|cannot)|n't)\s+(?:(?:yet|be|rank|make|enter|reach|belong|get|come|one|of|part|in|into|among|to|within|on|the)\s+)*$|"
                     r"\b(?:outside|misses|falls out of|drops out of|out of)\s+(?:the\s+)?$|"
                     r"(?<!\w)(?:لا|لم|لن|ليس|ليست)\s+(?:(?:يدخل|تدخل|يكون|تكون|يصل|تصل|يبلغ|من|ضمن|في|بين|إلى|المواقع|قائمة)\s+)*$|(?<!\w)خارج\s+(?:(?:المواقع|قائمة)\s+)*$")
_ONLY_IF = re.compile(r"(?i)^\s+(?:only (?:if|with|at|when)\b|إلا\b)")
_BY_ELSE = re.compile(r"(?i)^\s+(?:sites?\s+|rows?\s+)?(?:by|for|in terms of|من حيث|حسب)\s+(?!(?:the\s+)?(?:score|rating|الدرجة|التقييم))")
_SUM = re.compile(r"(?i)(?<![\w.,])(\d[\d,]*(?:\.\d+)?)(\s*)(million|mn|m|مليون|ملايين)?(?![\w²])")


def also_written(tables: list[list[dict]], facts: list[dict]) -> list[list[dict]]:
    """The rows with the name another script gives them: "NR-03 القيروان (...)" in the request, "Al Qirawan" in the table. A line that
    said "القيروان" was read with no values beside it, and a wrong rank was put in the place of a wrong sentence (24 Dec 2026)."""
    said = "\n".join(str(f.get("text") or "") for f in facts or [] if isinstance(f, dict) and not f.get("calc"))
    out = []
    for t in tables:
        key, rows = next(iter(t[0])), []
        for r in t:
            k = r.get(key, "")
            got: dict = {}
            for m in re.finditer(rf"(?<![\w-]){re.escape(k)}\s+([^\W\d_][^\n(،؛,;:.]{{1,40}}?)\s*[(،؛,:]", said) if len(k) > 2 else ():
                w = m.group(1).strip()
                if len(w.split()) <= 3 and not w.isascii():
                    got[w] = got.get(w, 0) + 1
            rows.append({**r, ALIAS: max(got, key=got.get)} if got else dict(r))
        out.append(rows)
    return out


def _named(text: str, rows: list[dict], label: list[str]) -> list[dict]:
    """The rows a line names, by a name of the table or by the one the request writes, with the little words Arabic joins to it."""
    def there(v: str) -> bool:
        w = re.escape(v)
        joined = rf"(?:[وفبلك]{{0,2}}{w}" + (rf"|[وف]?لل{re.escape(v[2:])}" if v.startswith("ال") else "") + ")" if not v.isascii() else w
        if v.isascii():                                      # "وSR-01": the little word is joined to a code as well
            return len(v) > 2 and bool(re.search(rf"(?<![A-Za-z0-9_])(?<![A-Za-z0-9]-){joined}(?![A-Za-z0-9_])", text, re.I))
        return len(v) > 2 and bool(re.search(rf"(?<!\w){joined}(?!\w)", text, re.I))
    return [r for r in rows if any(there(r.get(c, "")) for c in [*label, ALIAS])]


def top_count(text: str) -> int | None:
    """6 for "the top six", "six best sites", "الستة الأوائل", "أفضل 6"."""
    for m in _TOP.finditer(text or ""):
        w = next(g for g in m.groups() if g).lower()
        n = int(w) if w.isdigit() else _COUNT[w]
        if 2 <= n <= 20:
            return n
    return None


def _best(rows: list[dict], n: int) -> list[dict]:
    """The first n rows by the table's own score, [] when it has none or the n-th place is shared."""
    c = next((c for c in rows[0] if _RANKS.search(c) and _ranked(rows, c)), None)
    got = _ranked(rows, c) if c else None
    if not got or len(got) <= n or got[n - 1][0] == got[n][0]:
        return []
    return [r for _, r in got[:n]]


def false_rank(text: str, tables: list[list[dict]]) -> bool:
    """ "Al Qirawan is not in the top six" of a site that is fourth: false, whatever reason the line gives for it."""
    n = top_count(text)
    if not n or not any((_NOT_IN.search(text[:m.start()]) or _ONLY_IF.search(text[m.end():])) and not _BY_ELSE.search(text[m.end():])
                        for m in _TOP.finditer(text)):
        return False
    for t in tables:
        said, best = _named(text, t, _label(t, list(t[0]))), _best(t, n)
        if best and len(said) == 1 and said[0] in best:
            return True
    return False


def right_totals(text: str, tables: list[list[dict]]) -> str:
    """The total of "the top six" is the sum of six rows: 5.57 million was the sum of the first five. Changed only where the figure
    said is exactly the sum of another number of the same rows, so nothing else is touched."""
    def of_line(line: str) -> str:
        n = top_count(line)
        if not n or not re.search(r"\d", line):
            return line
        for t in tables:
            best = _best(t, n)
            for c in list(t[0]) if best else []:
                vals = [_num(r.get(c, "")) for _, r in _ranked(t, next(k for k in t[0] if _RANKS.search(k) and _ranked(t, k)))]
                if _RATE.match(c) and " in total (" not in c or _NOT_COUNTED.search(c) or any(v is None for v in vals) or min(vals) < 100:
                    continue
                sums = {k: sum(vals[:k]) for k in range(1, len(vals) + 1)}

                def put(m, sums=sums):
                    v, unit = float(m.group(1).replace(",", "")), 1e6 if m.group(3) else 1
                    d = len(m.group(1).partition(".")[2])
                    same = [k for k, s in sums.items() if round(s / unit, d) == v]
                    if v * unit < 1000 or len(same) != 1 or same[0] == n or abs(same[0] - n) > 2 or same[0] < 2 or \
                            any(w.isdigit() and int(w) == same[0] or _COUNT.get(w.removeprefix("ال")) == same[0] for w in re.findall(r"(?<![\w.,])\w+(?![.,]\d)", line.lower())):
                        return m.group(0)
                    return f"{sums[n] / unit:,.{d}f}{m.group(2)}{m.group(3) or ''}"
                line = _SUM.sub(put, line)
        return line
    return "".join(of_line(x) for x in re.split(r"(?<=[.؛;!?])(\s+)|(\n)", text or "") if x)


def _name(row: dict, keys: list[str]) -> str:
    return " ".join(row.get(k, "") for k in keys).strip()


def _label(rows: list[dict], cols: list[str]) -> list[str]:
    return [cols[0]] + [c for c in cols[1:3] if _num(rows[0].get(c, "")) is None and _date(rows[0].get(c, "")) is None
                        and len({r.get(c) for r in rows}) == len(rows)][:1]


def beside(text: str, rows: list[dict]) -> str:
    """The values of the rows a line names, each with its place in its column: "NR-03 Al Qirawan: Rent 980 (8 of 14 from the
    lowest); Opens Aug 2027 (4 of 14 from the earliest)". Read beside the line, not looked up in a list."""
    cols = list(dict.fromkeys(k for r in rows for k in r))
    label = _label(rows, cols)
    said = _named(text, rows, label)
    if not 0 < len(said) <= 8:
        return ""
    order = {}
    for c in cols:
        for read, word in ((_num, "lowest"), (_date, "earliest")):
            vals = [read(r.get(c, "")) for r in rows]
            if c not in label and sum(v is not None for v in vals) >= max(2, 0.7 * len(rows)):
                order[c] = (read, word, sorted(v for v in vals if v is not None))
                break
    out = []
    for r in said:
        cells = []
        for c in cols:
            v = r.get(c, "")
            if c in label or c == ALIAS or not v:
                continue
            read, word, ranked = order.get(c, (None, "", []))
            k = read(v) if read else None
            cells.append(f"{c} {v}" + (f" ({ranked.index(k) + 1} of {len(ranked)} from the {word})" if k is not None else ""))
        out.append(f"{_name(r, label)}{' (' + r[ALIAS] + ')' if r.get(ALIAS) else ''}: " + "; ".join(cells))
    return "\n    ".join(out)


def worked_out(rows: list[dict]) -> str:
    """The order of each column, the groups and the empty cells, in words a reader cannot get wrong."""
    cols = list(dict.fromkeys(k for r in rows for k in r if k != ALIAS))
    label = _label(rows, cols)
    out = [f"{len(rows)} rows."]
    for c in cols:
        if c in label:
            continue
        vals = [(r, r.get(c, "")) for r in rows]
        have = [(r, v) for r, v in vals if v]
        for read, how in ((_num, "highest to lowest"), (_date, "earliest to latest")):
            keyed = [(read(v), r, v) for r, v in have]
            if keyed and sum(k is not None for k, _, _ in keyed) >= max(2, 0.7 * len(keyed)):
                keyed = sorted((x for x in keyed if x[0] is not None), key=lambda x: x[0], reverse=read is _num)
                out.append(f"{c}, {how}: " + ", ".join(f"{_name(r, label)} {v}" for _, r, v in keyed) + ".")
                break
        else:
            by: dict = {}
            for r, v in have:
                by.setdefault(v, []).append(_name(r, label))
            if len(by) <= 8:
                out.append(f"{c}: " + "; ".join(f"{v} ({len(ns)}): {', '.join(ns)}" for v, ns in by.items()) + ".")
    empty = [f"{_name(r, label)} {c}" for r in rows for c in cols if not r.get(c)]
    out.append("Empty cells: " + (", ".join(empty[:20]) if empty else "none, every cell has a value") + ".")
    return "\n".join(out)


def false_gap(text: str, tables: list[list[dict]]) -> bool:
    """A note that a row's data is missing when the table has every value the note names (or, naming none, all of them)."""
    if not _GONE.search(text or ""):
        return False
    low = text.lower()
    for rows in tables:
        for r in rows:
            key = next(iter(r.values()), "")
            if len(key) < 3 or not re.search(r"(?<![\w-])" + re.escape(key.lower()) + r"(?![\w-])", low):
                continue
            said = [c for c in list(r)[1:] if any(len(w) > 3 and w in low for w in re.findall(r"[a-z]+", c.lower()))]
            if said and all(r.get(c) for c in said):
                return True
    return False


def _drop(slides, path) -> bool:
    """Take a line out of the list it stands in; a list never loses its last line unless it is the footnotes or a step's milestones."""
    k = next((i for i in range(len(path) - 1, -1, -1) if isinstance(path[i], int)), None)
    if not k:
        return False
    obj = slides
    for p in path[:k]:
        obj = obj[p]
    if not isinstance(obj, list) or (len(obj) < 2 and path[k - 1] not in ("footnotes", "milestones")) or k == 0:
        return False
    obj[path[k]] = None                                    # taken out at the end, so the other paths still hold
    return True


def _sweep(obj):
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, list) and any(x is None for x in v) and k in ("bullets", "footnotes", "points", "items", "milestones"):
                obj[k] = [x for x in v if x is not None]
            _sweep(obj[k])
    elif isinstance(obj, list):
        for x in obj:
            _sweep(x)


def all_lines(slides: list[dict], only: set[int] | None = None) -> list[tuple[str, list, str]]:
    from .clarity import lines
    out = lines(slides, only)
    for si, s in enumerate(slides):
        if only is None or si in only:
            out += [(f"s{si + 1}.f{i}", [si, "footnotes", i], t) for i, t in enumerate(s.get("footnotes") or [])
                    if isinstance(t, str) and t.strip()]
    return out


def acceptable(old: str, new: str, allowed: set[str]) -> str | None:
    nums = {n.replace(",", "") for n in _NUM.findall(new)}
    if nums - allowed - {n.replace(",", "") for n in _NUM.findall(old)}:
        return "a number that is not in the table"
    if ("**" in old) != ("**" in new):
        return "bold markup changed"
    if len(new) > len(old) * 1.25 + 12:
        return "longer than the line it replaces"
    if sorted(re.findall(r"\^\w+", old)) != sorted(re.findall(r"\^\w+", new)):
        return "footnote markers changed"
    return None


# A sentence that sets rows side by side, counts them or speaks for all of them. A plain figure is traced elsewhere, and a list
# of every line was thought about until the whole answer was spent (three calls of four, on one deck).
_CLAIM = re.compile(r"(?i)\b(?:cheap\w*|dear\w*|costl\w+|high(?:er|est)|low(?:er|est)|larg(?:er|est)|small(?:er|est)|bigg\w+|first|last|only|"
                    r"none|no|not|never|all|every|each|both|before|after|earl(?:y|ier|iest)|lat(?:er|est)|more|less|fewer|most|least|above|below|"
                    r"behind|ahead|best|worst|top|half|missing|same|rank\w*|lead\w*|than|beats?|between|neither|any|other|alone)\b"
                    r"|أعلى|أقل|أدنى|أكبر|أصغر|أول|آخر|الأخير|قبل|بعد|جميع|(?<!\w)كل(?!\w)|(?<!\w)لا(?!\w)|ليس|فقط|أكثر|أرخص|أغلى|فوق|تحت|دون|أفضل|أسوأ")
CONFIRM = """You are the second reader. A first reader wants to change lines of a slide deck because the user's table shows them to be
false. The first reader is often wrong. For each item you get the line as it stands, the change, and the rows' own values with their
place in the order. Say "yes" only when the values prove the line as it stands false AND prove every part of the changed line true.
Say "no" when the line is a recommendation, a plan or an opinion, when it can be read as true, or when the change names another row
than the reader of the slide should act on. Return ONLY JSON: {"items": [{"id": "s2.3", "answer": "yes"}]}"""
PART = 6                                                     # lines per call
ALONE = """

The writer had nothing but this table and the words under GIVEN: no web page, no other file, no talk with anyone. So a line is also false
when it states as a fact something neither of them says: a rent about to rise, a limit or a target nobody set, a step already agreed or
signed, a date the table gives for something else (an opening date told as the signing date), a reason why a row's value is what it is.
Correct it to what the table does say, or give "". What anyone can see in the table, a sum or a difference of its figures, and a
recommendation, a condition or a next step worded as one stay as they are."""
ALONE_YES = """

The writer had nothing but this table and the words under GIVEN. "Yes" also when the line as it stands tells as a fact something neither of
them says, and the changed line leaves it out."""


def given_words(facts: list[dict]) -> str | None:
    """The words the writer had beside the user's tables; None when they are more than a request (another file, pages from the web), so
    that a line the table does not bear out may well come from there."""
    rows = {tuple(r.items()) for t in rows_of(facts) for r in t}
    rest = []
    for f in facts or []:
        if not isinstance(f, dict) or f.get("agent_asserted") or f.get("agent_said") or f.get("worked_out") or f.get("calc") or f.get("option"):
            continue                                        # what the assistant wrote about the job is no word of the user's
        if f.get("url") or re.search(r"https?://", str(f.get("text") or "")):
            return None
        if tuple((k.strip(), v.strip()) for k, v in _PAIR.findall(str(f.get("text") or ""))) not in rows:
            rest.append(str(f.get("text") or "").strip())
    words = "\n".join(rest)
    return words if len(rest) <= 25 and len(words) <= 4000 else None


def _near(item: tuple, items: list, tables: list) -> list[str]:
    """The values of the rows a line speaks of; a line that names none ("Bring the visit forward") speaks of the row named in the
    same block of the slide."""
    _, path, text = item
    got = [b for b in (beside(text, x) for x in tables) if b]
    if got:
        return got
    for depth in range(len(path) - 1, 2, -1):
        for _, p, t in items:
            if p[:depth] == path[:depth] and p != path:
                got = [b for b in (beside(t, x) for x in tables) if b]
                if got:
                    return got
    return []


def _parts(items: list, tables: list, alone: bool = False) -> list[list[str]]:
    """The lines a table can bear out or not, in calls of PART lines, each line with its rows' values under it."""
    out = []
    for i, p, t in items:
        near = _near((i, p, t), items, tables)
        if (alone or _CLAIM.search(t)) and (near or _NUM.search(t)):       # "Cheaper sites cannot open as early": than which, its page says
            out.append(f"{i}: {t}" + "".join(f"\n    {b}" for b in near))
    return [out[k:k + PART] for k in range(0, len(out), PART)]


def review(slides: list[dict], facts: list[dict], client, only: set[int] | None = None, main_model: str | None = None,
           task_id: str = "claims", files_text: str = "") -> dict:
    """Edit `slides` in place. Returns {"checked", "changed", "edits", "rejected", "doubted"[, "status", "errors"]}. With no table but
    files of words (a memo, notes), the lines are read against those words instead."""
    from .clarity import _set
    tables = also_written([with_worked_out(t) for t in rows_of(facts) if len(t) <= MAX_ROWS], facts)
    scaled = right_scale(slides, tables, only)
    prose = "" if tables or any(f.get("url") for f in facts or [] if isinstance(f, dict)) else str(files_text or "").strip()
    prose = prose if 200 <= len(prose) <= 23000 else ""     # cut short, it would call a true line invented
    items = all_lines(slides, only) if tables or prose else []
    rep: dict = {"kind": "claims", "checked": len(items), "changed": 0, "edits": scaled, "rejected": [], "errors": [], "doubted": []}
    if not items:
        return rep
    for i, p, t in list(items):                             # plain to see without a model
        if "footnotes" in p and false_gap(t, tables) and _drop(slides, p):
            rep["edits"].append({"id": i, "old": t, "new": "", "issue": "the table has this data"})
            items.remove((i, p, t))
        elif false_rank(t, tables) and _drop(slides, p):
            rep["edits"].append({"id": i, "old": t, "new": "", "issue": "the row is among the first ones of the table"})
            items.remove((i, p, t))
        elif (new_ := right_totals(t, tables)) != t:
            _set(slides, p, new_)
            rep["edits"].append({"id": i, "old": t, "new": new_, "issue": "the total of these rows in the table"})
            items[items.index((i, p, t))] = (i, p, new_)
    text = "\n\n".join("TABLE\n" + "\n".join("; ".join(f"{k}: {v}" for k, v in r.items()) for r in t)
                       + "\n\nWORKED OUT FROM IT\n" + worked_out(t) for t in tables)
    if prose:
        text = "FILES\n" + prose
    given = given_words(facts)
    if given is not None and not prose:
        text = text[:19000] + "\n\nGIVEN\n" + given
    elif prose:
        text += "\n\nGIVEN\n" + "\n".join(str(f.get("text")) for f in facts if isinstance(f, dict) and f.get("kind") == "request" and not f.get("agent_said"))[:1000]
    allowed = {n.replace(",", "") for n in _NUM.findall(text)} | {str(n) for n in range(1, max(map(len, tables), default=1) + 1)}
    allowed |= {f"{float(n):.0f}" for n in allowed if re.fullmatch(r"\d+\.\d", n)}
    from meshpool_harness.core.models import reviewer_models
    models = reviewer_models(None, main_model) or ([main_model] if main_model else [])

    def ask(system: str, user: str, key: str, limit: int) -> list | None:
        for m in [*models, *models[:1]]:                    # the first one again at the end: a cut answer is often whole the second time
            try:
                r = client.chat(model=m, messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user + f"\n<run id=\"{uuid.uuid4().hex[:8]}\"/>"}],
                    max_tokens=limit, temperature=0.0, task_id=task_id, role="verifier", extra={"response_format": {"type": "json_object"}})
                txt = r["choices"][0]["message"].get("content") or ""
                if "{" not in txt:                          # all of it spent on thinking: not the same as "nothing is wrong"
                    raise RuntimeError("no answer")
                got = json.loads(txt[txt.find("{"): txt.rfind("}") + 1]).get(key) or []
                rep["model"] = m
                return got if isinstance(got, list) else []
            except Exception as e:  # noqa: BLE001 - the next model; said in the report when none answers
                rep["errors"].append(f"{m}: {type(e).__name__}")
        return None

    def one(part: list[str]) -> list | None:
        return ask(PROMPT_FILES if prose else PROMPT + (ALONE if given is not None else ""), text[:24000] + "\n\nTHE DECK'S LINES\n" + "\n".join(part), "edits", 8000)

    parts = _parts(items, tables, given is not None)
    if prose:
        said_ = [f"{i}: {t}" for i, _, t in items if len(t.split()) >= 5]
        parts = [said_[k:k + 2 * PART] for k in range(0, len(said_), 2 * PART)]
    with ThreadPoolExecutor(max_workers=6) as ex:
        answers = list(ex.map(one, parts))
    edits = [e for a in answers for e in a or []]
    if any(a is None for a in answers):
        rep["status"] = "not_run" if all(a is None for a in answers) else "partly_run"
    by_id = {i: (p, t) for i, p, t in items}
    edits = [e for e in edits if isinstance(e, dict) and e.get("id") in by_id and str(e.get("text") or "").strip() != by_id[e["id"]][1].strip()]
    if edits:                                               # a second reader has to agree: a wrong correction is worse than none
        shown = "\n\n".join(f"{e['id']}\nas it stands: {by_id[e['id']][1]}\nchanged to: {str(e.get('text') or '(taken out)').strip()}\n"
                            f"the first reader's reason: {e.get('why') or ''}\n    " + "\n    ".join(
                                dict.fromkeys(_near((e["id"], *by_id[e["id"]]), items, tables) + [b for b in (beside(str(e.get("text") or ""), x) for x in tables) if b]))
                            for e in edits)
        said = ask(CONFIRM_FILES if prose else CONFIRM + (ALONE_YES if given is not None else ""), text[:24000] + "\n\nTHE CHANGES\n" + shown, "items", 8000)
        agreed = {x.get("id") for x in said or [] if isinstance(x, dict) and str(x.get("answer")).lower() == "yes"}
        heard = {x.get("id") for x in said or [] if isinstance(x, dict)}
        rep["doubted"] += [by_id[e["id"]][1].strip() for e in edits if e["id"] not in heard]      # called false, and nobody said otherwise
        rep["rejected"] += [{"id": e["id"], "old": by_id[e["id"]][1], "new": str(e.get("text") or ""), "why": "the second reader did not agree"}
                            for e in edits if e["id"] not in agreed]
        edits = [e for e in edits if e["id"] in agreed]
    for e in edits:
        path, old = by_id[e["id"]]
        new = str(e.get("text") or "").strip()
        if new == old.strip():
            continue
        why = acceptable(old, new, allowed) if new else None if _drop(slides, path) else "the only line there"
        if why:
            rep["rejected"].append({"id": e["id"], "old": old, "new": new, "why": why})
            rep["doubted"].append(old.strip())               # both readers call it false: with no usable correction it still goes
            continue
        if new:
            _set(slides, path, new)
        rep["edits"].append({"id": e["id"], "old": old, "new": new, "issue": str(e.get("why") or "")})
    for s in slides:
        _sweep(s)
    rep["changed"] = len(rep["edits"])
    return rep
