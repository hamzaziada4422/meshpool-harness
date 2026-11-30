"""A title's share words hold for the numbers on its slide: "most", "the majority", "the bulk", "nearly all", "half".

p3 battery (r2 item 7): the user gave Retail 40, 46, 52, 60, 70 and SME 10, 14, 20, 28, 40; the title said "Retail
drove most of that growth". Retail added 30 of the 60, which is half, not most. Nothing checked a share word against
the chart. Deterministic, no model call, and only where the title names a series or a category of the slide's chart
in the same clause as the share word, so false positives stay low:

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
_GROWTH = re.compile(r"(?i)\b(?:grow\w*|grew|growth|increase\w*|rise|rose|risen|gain\w*|add\w*|uplift|expan\w*|"
                     r"increment\w*)\b")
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


def _clauses(title: str) -> list[str]:
    return [c for c in re.split(r"[,;:]|\band\b|\bbut\b|\bwhile\b|\bwhereas\b|–|—", title or "") if c.strip()]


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
    cats = [str(c) for c in chart.get("categories") or []]
    names = [str(s.get("name") or "") for s in chart.get("series") or [] if isinstance(s, dict)] + \
        [c for c in cats if not _PERIOD.match(c)]          # a period is when, not who
    out = []
    for clause in _clauses(re.sub(r"\*\*|\^\w+", "", str(title or ""))):
        word = next(((m, lo, hi, need) for rx, lo, hi, need in _WORDS
                     for m in [re.search(rx, clause, re.I)] if m), None)
        if not word:
            continue
        subj = [n for n in names if _name_in(n, clause)]
        if len(subj) != 1:
            continue                                   # no subject, or two (a comparison): not a share claim
        m, lo, hi, need = word
        since = re.search(r"(?i)\b(?:since|after|from)\s+(\S+)", clause)   # "the growth after 2023"
        start = next((j for j, c in enumerate(cats) if since and c.strip().lower() == since.group(1).strip(".,").lower()),
                     0)
        got = shares(chart, subj[0], bool(_GROWTH.search(clause)), start)
        if not got or any(lo - 1e-9 <= sh <= hi + 1e-9 for sh, _ in got):
            continue
        sh, how = got[0]
        out.append(f"the title says \"{m.group(0).strip()}\" ({clause.strip()}), which needs {need}, but {how} "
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
        cats = [str(c) for c in plot.categories]
        series = [{"name": str(s.name), "values": list(s.values)} for p in ch.plots for s in p.series]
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
