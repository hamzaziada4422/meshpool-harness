"""A title's share words hold for the numbers on its slide: "most", "the majority", "the bulk", "nearly all", "half".

p3 battery (r2 item 7): the user gave Retail 40, 46, 52, 60, 70 and SME 10, 14, 20, 28, 40; the title said "Retail
drove most of that growth". Retail added 30 of the 60, which is half, not most. Nothing checked a share word against
the chart. Deterministic, no model call, and only where a series or a category of the slide's chart is certainly what
has the share (`_claims`): "Most of the wait happens before the nurse calls" names the nurse and is about the bars before:

    msgs = slide_checks(slides)            # {slide no: [message]} on the spec, before anything is drawn
    failures = deck_failures(path)         # rule P35 on a built .pptx (a hand edit is caught too)

What a share word needs (share of the whole the chart shows):
- "nearly all", "almost all", "virtually all": at least 85%; "the vast majority": at least 75%;
- "most", "the majority", "the bulk", "the lion's share", "more than half", "over half": more than 50%;
- "half", "about half": 40% to 60%; "less than half", "under half": under 50%;
- "two thirds": 60% to 73%; "a third": 28% to 40%; "a quarter": 20% to 30%.
The share is the subject's part of the growth when the clause speaks of growth (its change from the first period to
the last against the total's change), else its part of the last period's total or of the sum over all periods
(either holds). "The most" (the largest) is not a share and is not checked.
"""
from __future__ import annotations

import re

from engines.forge.common import a_check
from engines.forge.meaning import unmarked

_SKIP_KINDS = {"waterfall", "marimekko", "mekko", "range", "scatter", "bubble", "pct_stacked_column",
               "pct_stacked_bar", "tornado", "football_field", "combo", "stats"}
# (pattern, low, high, what it needs in words); the first that matches a clause wins
_WORDS = (
    (r"\b(?:nearly|almost|virtually|practically) all\b", 0.85, 1.0, "at least 85%"),
    (r"\bthe vast majority\b", 0.75, 1.0, "at least 75%"),
    (r"\b(?:more than|over) half\b", 0.5001, 1.0, "more than half"),
    (r"\b(?:less than|under|below) half\b", 0.0, 0.4999, "less than half"),
    (r"\btwo[- ]thirds\b", 0.60, 0.73, "about two thirds"),
    (r"\b(?:the )?majority\b|\bthe bulk\b|\bthe lion'?s share\b|(?<!\bthe )(?<!\bat )\bmost\b(?!\s+\w+est\b)",
     0.5001, 1.0, "more than half"),
    (r"\b(?:about |roughly |around |nearly |almost )?half\b", 0.40, 0.60, "about half"),
    (r"\b(?:a|one)[- ]third\b", 0.28, 0.40, "about a third"),
    (r"\b(?:a|one)[- ]quarter\b", 0.20, 0.30, "about a quarter"),
)
_PERIOD = re.compile(r"^\s*(?:FY|CY)?\s*'?\d{2,4}[A-Za-z]?\s*$|^\s*(?:Q[1-4]|H[12])\b|^\s*(?:19|20)\d\d\b")


def _num(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


_NEXT = re.compile(r"(\s*;\s*|\.\s+|,\s+(?:and|but|while|whereas)\s+)", re.I)
_CHANGE = r"(?:growth|increase|rise|gain|uplift|expansion)"


def _claims(title: str, names: list[str], whole: str = ""):
    """(subject, the share word, low, high, need, sentence, of the growth?, "after" what, something said before it) for
    each sentence of the title that says which share a bar or a line has. Only a sentence with nothing else in it counts,
    in one of two forms: "Retail drove most of the growth" (or of `whole`, the name of the chart's one series) and "Most
    projects are red". What stands before or after may narrow it down ("In 2025, ...", "..., but only in Cairo") or
    share it ("Retail and SME drove ..."): then nothing is certain, and nothing is said."""
    parts = _NEXT.split(re.sub(r"\s+", " ", title).strip().rstrip(".!"))
    of = "|".join([_CHANGE] + ([re.escape(whole)] if whole else []))
    for k in range(0, len(parts), 2):
        if (k and "and" in parts[k - 1].lower() and "," in parts[k - 2]) or (k + 1 < len(parts) and
                                                                            not re.search(r"(?i)[;.]|and", parts[k + 1])):
            continue                                       # the end of a list; or a "but" that takes some of it back
        for name in (n for n in names if len(n.strip()) >= 2):
            who = re.escape(name.strip())
            for rx, lo, hi, need in _WORDS:
                m = re.fullmatch(rf"(?i)(?:the )?{who}s? \w+(?: for)? (?P<w>{rx}) (?:of )?(?:the |that |this )?(?P<of>{of})"
                                 r"(?: (?:since|after|from) (?P<since>\S+))?", parts[k])
                m = m or re.fullmatch(rf"(?i)(?P<w>{rx}) (?:of )?(?:the |our |all )?\w+ (?:are|is|were|was) {who}", parts[k])
                if m:
                    g = m.groupdict()
                    grew = (g.get("of") or whole).lower() != whole.lower()
                    yield name, g["w"], lo, hi, need, parts[k], grew, g.get("since") or "", k > 0
                    break


def _counted_twice(rows: list) -> bool:
    """One of three or more rows is the sum of the others (a total beside its parts), all along."""
    return len(rows) > 2 and any(
        all(abs(2 * v - sum(col)) <= 0.01 * abs(sum(col)) for v, col in zip(row, zip(*rows))) for row in rows)


def _name_in(name: str, clause: str) -> bool:
    n = re.escape(str(name or "").strip())
    return bool(n) and len(name.strip()) >= 2 and bool(re.search(r"(?i)(?<!\w)" + n + r"(?:s|'s)?(?!\w)", clause))


def shares(chart: dict, subject: str, growth: bool, start: int = 0) -> list[tuple[float, str]]:
    """[(share, how it was measured)] of `subject` (a series or a category name) in the chart."""
    cats = [str(c) for c in chart.get("categories") or []]
    series = [s for s in chart.get("series") or [] if isinstance(s, dict)]
    vals = [[_num(v) for v in s.get("values") or []] for s in series]
    out: list[tuple[float, str]] = []
    k = len(cats)
    names = [str(s.get("name") or "") for s in series]
    hit_s = next((i for i, n in enumerate(names) if n.strip().lower() == subject.strip().lower()), None)
    hit_c = next((j for j, c in enumerate(cats) if c.strip().lower() == subject.strip().lower()), None)
    if hit_s is not None and len(series) >= 2 and k:
        def at(j):
            col = [v[j] if j < len(v) else None for v in vals]
            return None if any(x is None for x in col) else col
        first, last = at(start if start < k - 1 else 0), at(k - 1)
        periods = k >= 2 and all(_PERIOD.match(c) for c in cats)
        if growth and periods and first and last:
            tot = sum(last) - sum(first)
            mine = last[hit_s] - first[hit_s]
            if tot > 0:
                out.append((mine / tot, f"{subject} added {mine:g} of the {tot:g} growth"))
        if not (growth and periods):
            if last and sum(last) > 0:
                out.append((last[hit_s] / sum(last), f"{subject} is {last[hit_s]:g} of {sum(last):g} in {cats[-1]}"))
            cols = [at(j) for j in range(k)]
            if all(cols):
                mine, tot = sum(c[hit_s] for c in cols), sum(sum(c) for c in cols)
                if tot > 0:
                    out.append((mine / tot, f"{subject} is {mine:g} of {tot:g} over all periods"))
    elif hit_c is not None and len(series) == 1 and not all(_PERIOD.match(c) for c in cats):
        v = vals[0]
        if all(x is not None and x >= 0 for x in v) and sum(v) > 0 and hit_c < len(v):
            out.append((v[hit_c] / sum(v), f"{subject} is {v[hit_c]:g} of {sum(v):g}"))
    return out


def title_issues(title: str, chart: dict) -> list[str]:
    """Messages for each share word in the title that the chart's numbers do not carry."""
    if not isinstance(chart, dict) or str(chart.get("kind") or "column").lower() in _SKIP_KINDS:
        return []
    unit = str(chart.get("unit") or "")
    if "%" in unit and str(chart.get("kind") or "") not in ("pie", "doughnut"):
        return []                                     # rates and shares per category do not add up to a whole
    chart = dict(chart, categories=[unmarked(c) for c in chart.get("categories") or []],     # "● Green" in a built deck is Green
                 series=[dict(s, name=unmarked(s.get("name") or "")) for s in chart.get("series") or [] if isinstance(s, dict)])
    cats = chart["categories"]
    names = [s["name"] for s in chart["series"]] + \
        [c for c in cats if not _PERIOD.match(c)]          # a period is when, not who
    vals = [[_num(v) for v in x.get("values") or []] for x in chart["series"]]
    if any(None in v or len(v) != len(cats) for v in vals) or _counted_twice(vals if len(vals) != 1 else [[v] for v in vals[0]]):
        return []                                         # a hole, or a total beside its parts: no whole to divide by
    whole = names[0] if len(vals) == 1 else ""
    periods = len(cats) >= 2 and all(_PERIOD.match(c) for c in cats)
    out = []
    for subj, said, lo, hi, need, clause, growth, since, after in _claims(re.sub(r"\*\*|\^\w+", "", str(title or "")), names, whole):
        start = next((j for j, c in enumerate(cats) if c.strip().lower() == since.strip(".,").lower()), None) if since else 0
        if start is None or (growth or since) and not (periods and len(vals) > 1):
            continue                                      # a growth the chart does not show
        got = shares(chart, subj, growth, start)
        # "Revenue grew 22 in 2025, and Retail drove most of that growth": the growth of any stretch up to the last period
        more = [x for j in range(1, len(cats) - 1) for x in shares(chart, subj, True, j)] if growth and after and not since else []
        if not got or any(lo - 1e-9 <= sh <= hi + 1e-9 for sh, _ in got + more):
            continue
        if not growth and got[0][0] > hi:
            continue                                      # the chart may leave some of the whole out
        sh, how = got[0]
        out.append(f"the title says \"{said.strip()}\" ({clause.strip()}), which needs {need}, but {how} "
                   f"({sh:.0%}); state the share the numbers give (\"half\", \"{sh:.0%}\") or a claim they carry")
    return out


def _charts_of(s: dict) -> list[dict]:
    out = [c for c in [s.get("chart")] + list(s.get("charts") or []) if isinstance(c, dict)]
    for p in s.get("parts") or []:
        if isinstance(p, dict) and p.get("type") == "chart":
            c = p.get("chart") if isinstance(p.get("chart"), dict) else p
            if isinstance(c, dict):
                out.append(c)
    return out


@a_check(dict)
def slide_checks(slides: list) -> dict[int, list[str]]:
    """{slide no: messages} for every slide of the spec whose title's share words its chart does not carry."""
    out: dict[int, list[str]] = {}
    for n, s in enumerate(slides or [], 1):
        if not isinstance(s, dict) or s.get("fixed"):
            continue
        for c in _charts_of(s):
            msgs = title_issues(str(s.get("title") or ""), c)
            if msgs:
                out.setdefault(n, []).extend(msgs)
                break
    return out


def _deck_chart(gf) -> dict | None:
    """A python-pptx chart as {kind, categories, series}; None for a waterfall's invisible base or a percent stack."""
    try:
        ch = gf.chart
        plot = ch.plots[0]
        cats = [unmarked(c) for c in plot.categories]
        series = [{"name": unmarked(s.name), "values": list(s.values)} for p in ch.plots for s in p.series]
    except Exception:  # noqa: BLE001
        return None
    xml = ch.part.blob.decode("utf-8", "replace") if hasattr(ch, "part") else ""
    if any(re.search(r"(?i)^base$|below zero|invisible", s["name"]) for s in series) or \
            re.search(r'<c:grouping val="percentStacked"', xml):
        return None
    kind = "pie" if re.search(r"<c:(?:pie|doughnut)Chart\b", xml) else "column"
    return {"kind": kind, "categories": cats, "series": series}


def deck_failures(path: str, prs=None) -> list[dict]:
    """Rule P35 on a built deck: a title's share words hold for the chart on its slide."""
    from .common import failure as F
    if prs is None:
        from pptx import Presentation
        prs = Presentation(path)
    out = []
    for n, sl in enumerate(prs.slides, 1):
        title = ""
        for sh in sl.shapes:
            if sh.is_placeholder and getattr(sh.placeholder_format, "type", None) in (1, 3) and sh.has_text_frame:
                title = sh.text_frame.text
                break
        if not title:
            continue
        for sh in sl.shapes:
            if getattr(sh, "has_chart", False) and sh.has_chart:
                c = _deck_chart(sh)
                msgs = title_issues(title, c) if c else []
                if msgs:
                    out.append(F("P35", "title_share", f"Slide {n}: " + msgs[0] + ".", slide=n, measured=len(msgs),
                                 fix_scope="content"))
                    break
    return out


# ---------- text arithmetic: "SME added 20m of the 30m rise since 2023" (rule P36) -------------------------------------------
# p3 last round: a bullet said SME added 20m of the 30m rise since 2023 while the chart's totals rose 38. The share word
# check above reads titles only; this reads every sentence of the slide that splits a change into a part and a whole
# ("A added/contributed/drove/accounted for X of the Y rise/growth/increase/gain/change [since/from P] [to Q]", or just
# "X of the Y rise"), and computes both changes from the chart on the slide: the named series' change and the total
# change over the stated period (the whole run when none is stated). It speaks only when the series named is one of the
# chart's, the period is on its axis and the numbers miss beyond rounding.
_UNIT = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}
_NUM = r"[-+]?[£$€]?\s?\d[\d,]*(?:\.\d+)?\s?(?:bn|mn|million|billion|thousand|k|m|b)?\b"
_RISE = r"(?:rise|growth|increase|gain|change|uplift)"
_SPLIT = re.compile(
    r"(?i)(?P<x>" + _NUM + r")\s+of\s+the\s+(?P<y>" + _NUM + r")\s+(?:\w+\s+)?" + _RISE + r"\b"
    r"(?:\s+(?:since|from)\s+(?P<p>(?:FY|CY)?\s*'?[\w]+))?(?:\s+to\s+(?P<q>(?:FY|CY)?\s*'?[\w]+))?")
_VERB = re.compile(r"(?i)\b(?:added|adds|contributed|contributes|drove|drives|delivered|accounted for|accounts for)\b")


def _amount(tok: str) -> tuple[float, float, int]:
    """(value, unit scale, decimals shown) of "20m", "£1.2bn", "1,200"."""
    t = tok.strip().lower().replace(",", "")
    m = re.search(r"(\d+(?:\.(\d+))?)\s*([a-z]*)$", re.sub(r"^[-+£$€\s]+", "", t))
    if not m:
        return 0.0, 1.0, 0
    return float(m.group(1)), _UNIT.get(m.group(3), 1.0), len(m.group(2) or "")


def _chart_scale(chart: dict) -> float:
    m = re.search(r"(?i)(?:^|[^a-z])(bn|billion|mn|million|m|k|thousand)\b", str(chart.get("unit") or ""))
    return _UNIT.get(m.group(1).lower(), 1.0) if m else 1.0


def _same(text_v: float, chart_v: float, dec: int, scale: float = 1.0) -> bool:
    """Equal to the decimals the sentence shows (in the chart's unit), or within 2% (a rounded chart value)."""
    return abs(text_v - chart_v) <= max((0.5 * 10 ** -dec + 1e-9) * scale, 0.02 * abs(chart_v))


def _col(cats: list[str], tok: str | None) -> int | None:
    if not tok:
        return None
    t = tok.strip(" .,;").lower()
    for j, c in enumerate(cats):
        if c.strip().lower() == t:
            return j
    return None


def arith_issues(text: str, chart: dict) -> list[str]:
    """Messages for each part-of-a-change sentence in `text` that the chart's own changes do not carry."""
    if not isinstance(chart, dict) or str(chart.get("kind") or "column").lower() in _SKIP_KINDS:
        return []
    if "%" in str(chart.get("unit") or ""):
        return []
    cats = [str(c) for c in chart.get("categories") or []]
    series = [s for s in chart.get("series") or [] if isinstance(s, dict)]
    vals = [[_num(v) for v in s.get("values") or []] for s in series]
    k = len(cats)
    if k < 2 or not series or not all(_PERIOD.match(c) for c in cats):
        return []
    if any(len(v) != k or any(x is None for x in v) for v in vals):
        return []
    names = [str(s.get("name") or "") for s in series]
    scale = _chart_scale(chart)
    out = []
    for sent in re.split(r"(?<=[.!?])\s+|\n|;", re.sub(r"\*\*|\^\w+", "", str(text or ""))):
        m = _SPLIT.search(sent)
        if not m:
            continue
        j0, j1 = _col(cats, m.group("p")), _col(cats, m.group("q"))
        if m.group("p") and j0 is None:
            continue                                     # a period not on the chart's axis: nothing to compute
        if m.group("q") and j1 is None and _PERIOD.match(m.group("q")):
            continue
        j0 = 0 if j0 is None else j0
        j1 = k - 1 if j1 is None else j1                 # "to 110" names a level, not a period
        if j1 <= j0:
            continue
        before = sent[:m.start("x")]
        subj = [i for i, n in enumerate(names) if _name_in(n, before)]
        if len(subj) > 1:
            continue                                     # two series named: a comparison, not one part
        verb = _VERB.search(before)
        xv, xs, xd = _amount(m.group("x"))
        yv, ys, yd = _amount(m.group("y"))
        total = sum(v[j1] for v in vals) - sum(v[j0] for v in vals)
        per = [v[j1] - v[j0] for v in vals]
        # the sentence's scale: its own suffix when the chart's unit gives one to compare with, else both as written
        xr = xv * (xs if xs != 1.0 else scale)
        yr = yv * (ys if ys != 1.0 else scale)
        if scale == 1.0:
            xr, yr = xv, yv
        cr_total, cr_per = total * scale, [p * scale for p in per]
        span = f"{cats[j0]} to {cats[j1]}"
        bad = []
        if not _same(yr, cr_total, yd, scale) and not any(_same(yr, p, yd, scale) for p in cr_per):
            bad.append(f"the chart's total changes by {total:g}{_u(chart)} from {span}, not {m.group('y').strip()}")
        if len(subj) == 1 and verb and not _same(xr, cr_per[subj[0]], xd, scale):
            bad.append(f"{names[subj[0]]} changes by {per[subj[0]]:g}{_u(chart)} from {span}, not "
                       f"{m.group('x').strip()}")
        if bad:
            out.append(f"\"{sent.strip()[:140]}\" does not match the chart: " + "; ".join(bad) +
                       ". Use the figures the chart gives")
    return out


def _u(chart: dict) -> str:
    return str(chart.get("unit") or "").strip().lstrip("£$€ ")[:6]


def _slide_text(node, skip=("chart", "charts", "prov", "notes", "node", "id", "archetype", "layout", "look", "kind",
                            "type", "icon", "_qa")) -> list[str]:
    out: list[str] = []
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, dict):
        if node.get("type") == "chart":
            return out
        for key, v in node.items():
            if key not in skip:
                out += _slide_text(v)
    elif isinstance(node, list):
        for v in node:
            out += _slide_text(v)
    return out


@a_check(dict)
def arith_slide_checks(slides: list) -> dict[int, list[str]]:
    """{slide no: messages} for each slide of the spec whose text splits a change the chart does not carry."""
    out: dict[int, list[str]] = {}
    for n, s in enumerate(slides or [], 1):
        if not isinstance(s, dict) or s.get("fixed"):
            continue
        charts = _charts_of(s)
        if not charts:
            continue
        text = "\n".join(_slide_text({k: v for k, v in s.items() if k not in ("chart", "charts")}))
        for c in charts:
            msgs = arith_issues(text, c)
            if msgs:
                out.setdefault(n, []).extend(msgs)
                break
    return out


def arith_deck_failures(path: str, prs=None) -> list[dict]:
    """Rule P36 on a built deck: a sentence that splits a change into a part and a whole holds for the slide's chart."""
    from .common import failure as F
    if prs is None:
        from pptx import Presentation
        prs = Presentation(path)
    out = []
    for n, sl in enumerate(prs.slides, 1):
        charts = [c for sh in sl.shapes if getattr(sh, "has_chart", False) and sh.has_chart
                  for c in [_deck_chart(sh)] if c]
        if not charts:
            continue
        text = "\n".join(p.text for sh in sl.shapes if sh.has_text_frame and not sh.name.startswith("ov_")
                         for p in sh.text_frame.paragraphs)
        for c in charts:
            msgs = arith_issues(text, c)
            if msgs:
                out.append(F("P36", "text_arithmetic", f"Slide {n}: " + msgs[0] + ".", slide=n, measured=len(msgs),
                             fix_scope="content"))
                break
    return out
