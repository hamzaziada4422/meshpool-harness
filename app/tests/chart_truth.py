"""Reads the marks on a finished .pptx the way a reader does, and works every figure out again from the chart itself.

Used by test_chart_truth.py. Nothing here comes from the engine: the bars come from the native chart's data and plot
layout, which bars a mark belongs to comes from where it stands on the slide, and the dates are read from the labels.
"""
from __future__ import annotations

import re

from pptx.oxml.ns import qn

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
GOAL = re.compile(r"(?i)\b(target|goal|plan|ambition|required|needed)\b")
RATE = re.compile(r"(?i)cagr|p\.a\.|a year|per year|annual")
COMPARES = re.compile(r"(?i)\b(vs\.?|versus|than|gap|above|below|behind|ahead|lead\w*|lag\w*|trail\w*|beat\w*|outpac\w*|"
                      r"twice|half|double\w*|triple\w*|exceed\w*|undercut\w*)\b")
SUMS = re.compile(r"(?i)\b(together|combined|make up|makes up|account(?:s|ed)? for|top \w+)\b")


def when(label: str) -> float | None:
    """The date a category stands for, in years; None when it does not say (Q1 with no year, a name)."""
    t = str(label).strip()
    m = re.search(r"\b((?:19|20)\d\d)(?=\D|$)", t) or re.search(r"(?i)\b(?:FY|CY)\s?'?(\d\d(?:\d\d)?)(?=\D|$)", t)
    if not m:
        return None
    y = float(m.group(1))
    y = y + 2000 if y < 100 else y
    q, h = re.search(r"(?i)\bQ([1-4])\b", t), re.search(r"(?i)\bH([12])\b", t)
    mo = re.search(r"(?i)\b(" + "|".join(MONTHS) + r")[a-z]*\b", t)
    part = (int(q.group(1)) - 1) / 4 if q else (int(h.group(1)) - 1) / 2 if h else \
        MONTHS.index(mo.group(1).lower()) / 12 if mo else 0.0
    return y + part


def number(text: str) -> tuple[float, int] | None:
    """(signed value, decimals shown) of the first number in a label."""
    m = re.search(r"([-\u2212+(]?)\s*[^\d\s+\u2212-]{0,3}\s*(\d[\d,]*(?:\.(\d+))?)", text or "")
    if not m:
        return None
    v = float(m.group(2).replace(",", ""))
    return (-v if m.group(1) in ("-", "\u2212", "(") else v), len(m.group(3) or "")


def same(shown: tuple[float, int], true: float) -> bool:
    return abs(shown[0] - true) <= 0.5 * 10 ** -shown[1] + 1e-6


class Chart:
    def __init__(self, frame):
        self.frame = frame
        ch = frame.chart
        plot = ch.plots[0]
        self.xml = plot._element.tag.split("}")[-1]
        self.cats = [str(v) for v in plot.categories]
        self.rows = [(s.name, [None if v is None else float(v) for v in s.values]) for s in plot.series]
        g = plot._element.find(qn("c:grouping"))
        self.stacked = g is not None and "tacked" in g.get("val", "")
        self.flat = self.xml == "barChart" and plot._element.find(qn("c:barDir")).get("val") == "bar"
        self.bridge = any(n.endswith("(below zero)") for n, _ in self.rows)
        ml = ch._chartSpace.find(".//" + qn("c:plotArea") + "/" + qn("c:layout") + "/" + qn("c:manualLayout"))
        self.plot = None if ml is None else [float(ml.find(qn(f"c:{k}")).get("val")) for k in "xywh"]
        ax = ch._chartSpace.find(".//" + qn("c:catAx") + "/" + qn("c:scaling") + "/" + qn("c:orientation"))
        self.reversed = ax is not None and ax.get("val") == "maxMin"

    def totals(self) -> list[float]:
        return [sum(r[j] or 0 for _, r in self.rows) for j in range(len(self.cats))]

    def values(self) -> dict[str, list[float]]:
        out = {} if self.stacked and len(self.rows) > 1 else dict(self.rows)
        if self.stacked:
            out["total"] = self.totals()
        return out

    def holds(self, sh) -> bool:
        f, pad = self.frame, 330000
        cx, cy = sh.left + sh.width / 2, sh.top + sh.height / 2
        return f.left - pad <= cx <= f.left + f.width + pad and f.top - pad <= cy <= f.top + f.height + pad

    def at(self, x: float, y: float) -> int:
        """The category that stands at a point of the slide."""
        assert self.plot, "a marked chart needs a fixed plot area: its marks are placed by it"
        px, py, pw, ph = self.plot
        f, k = self.frame, len(self.cats)
        u = ((y - f.top) / f.height - py) / ph if self.flat else ((x - f.left) / f.width - px) / pw
        j = min(k - 1, max(0, int(u * k)))
        back = self.reversed != self.flat                      # a flat chart reads from the bottom unless reversed
        return k - 1 - j if back else j


def mark_ends(sl, ch: Chart, kind: str, suffix: str) -> tuple[int, int] | None:
    """(first, last) category of an arrow or bracket: where its first line starts and where its head (or end) is."""
    stem = {"Cagr": "ov_CagrArrow", "Delta": "ov_DeltaArrow", "Bracket": "ov_Bracket"}[kind]
    lines = [s for s in sl.shapes if re.fullmatch(stem + r"\d?" + (f"_{suffix}" if suffix else ""), s.name)
             and ch.holds(s)]
    if not lines:
        return None
    lines.sort(key=lambda s: s.name)
    a, b = lines[0], lines[-1]
    head = next((s for s in sl.shapes if s.name == f"ov_Head_{kind}" + (f"_{suffix}" if suffix else "")
                 and ch.holds(s)), None)

    def mid(s):
        return s.left + s.width / 2, s.top + s.height / 2
    if len(lines) == 3:                                       # leg, run, leg
        p0, p1 = mid(a), mid(head or b)
    else:
        p0, p1 = (a.begin_x, a.begin_y), mid(head or b)
    if kind == "Bracket":                                     # it stands on the outer edges of its bars: step inside
        dx, dy = (0, 60000) if ch.flat else (60000, 0)
        p0, p1 = sorted((p0, p1), key=lambda p: p[1] if ch.flat else p[0])
        p0, p1 = (p0[0] + dx, p0[1] + dy), (p1[0] - dx, p1[1] - dy)
    return ch.at(*p0), ch.at(*p1)


FIGURE = re.compile(r"ov_(CagrLabel|DeltaLabel|BracketLabel|StackTotal|Total|SegCagr|LevelLabel)(\d*)$")


def wrong_figures(sl) -> list[str]:
    """Every figure the engine wrote over the native charts of a slide that the chart's own data does not give."""
    out = []
    charts = [Chart(s) for s in sl.shapes if getattr(s, "has_chart", False) and s.has_chart]
    for sh in sl.shapes:
        m = FIGURE.match(sh.name or "")
        if not m or not sh.has_text_frame or not sh.text_frame.text.strip():
            continue
        ch = next((c for c in charts if c.holds(sh)), None)
        text = sh.text_frame.text.strip()
        if ch is None or ch.bridge:
            continue
        why = _check(sl, ch, sh, m.group(1), m.group(2), text)
        if why:
            out.append(f"{sh.name} {text!r}: {why}")
    return out


def _check(sl, ch: Chart, sh, what: str, no: str, text: str) -> str | None:
    shown = number(text)
    if shown is None:
        return "no figure in it"
    if what in ("StackTotal", "Total"):
        j = ch.at(sh.left + sh.width / 2, sh.top + sh.height / 2)
        return None if same(shown, ch.totals()[j]) else f"stands over {ch.cats[j]}, whose total is {ch.totals()[j]:g}"
    if what == "SegCagr":
        name, row = ch.rows[int(no) - 1]
        return _rate(ch, [row], 0, len(ch.cats) - 1, shown, text)
    if what == "LevelLabel":
        return None
    kind = what.replace("Label", "")
    ends = mark_ends(sl, ch, kind, no)
    if ends is None:
        return "no arrow or bracket belongs to it"
    j0, j1 = ends
    rows = list(ch.values().values())
    if kind == "Cagr":
        return _rate(ch, rows, j0, j1, shown, text)
    where = f"from {ch.cats[j0]} to {ch.cats[j1]}"
    if kind == "Bracket":
        sums = [sum(r[j] or 0 for j in range(j0, j1 + 1)) for r in rows]
        return None if any(same(shown, s) for s in sums) else f"{where} the bars add up to {sums}"
    pairs = [(r[j0], r[j1]) for r in rows if r[j0] is not None and r[j1] is not None]
    if re.search(r"\dx\b", text):
        ok = any(a and same(shown, b / a) for a, b in pairs) or \
            "lower" in text and any(b and same(shown, a / b) for a, b in pairs)
    elif "%" in text:
        ok = any(a and same(shown, (b / a - 1) * 100) for a, b in pairs)
    else:
        ok = any(same(shown, b - a) for a, b in pairs)
    return None if ok else f"{where} the values are {pairs}"


def _rate(ch: Chart, rows: list, j0: int, j1: int, shown, text: str) -> str | None:
    a, b = when(ch.cats[j0]), when(ch.cats[j1])
    where = f"from {ch.cats[j0]!r} to {ch.cats[j1]!r}"
    if not RATE.search(text) and "%" not in text:
        return "a growth label that is no rate"
    if a is None or b is None:
        return f"a yearly rate {where}, which are not dates"
    if b <= a:
        return f"the arrow runs back in time, {where}"
    if b - a < 2:
        return f"a yearly rate over {b - a:g} years, {where}"
    rates = [((r[j1] / r[j0]) ** (1 / (b - a)) - 1) * 100 for r in rows if (r[j0] or 0) > 0 and (r[j1] or 0) > 0]
    if not any(same(shown, g) for g in rates):
        return f"{where} is {b - a:g} years, so the rate is {' or '.join(f'{g:.1f}%' for g in rates)}"
    return None


# ------------------------------------------------------------------------------------------ does a mark fit the slide?
def words(s: dict, keys=("title", "takeaway", "subtitle", "bullets", "blocks", "callout", "parts", "points")) -> str:
    out = []

    def walk(v):
        if isinstance(v, str):
            out.append(v.rstrip(".") + ".")
        elif isinstance(v, list):
            [walk(x) for x in v]
        elif isinstance(v, dict):
            [walk(x) for k, x in v.items() if k not in ("chart", "table", "prov", "type", "id", "node", "layout", "look")]
    [walk(s.get(k)) for k in keys]
    return re.sub(r"\*\*", "", " ".join(out))


def states(text: str, shown: tuple[float, int]) -> bool:
    got = [number(t) for t in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]
    return any(abs(g[0] - abs(shown[0])) <= 0.5 * 10 ** -min(g[1], shown[1]) + 1e-9 for g in got if g)


def named(sentence: str, cat: str) -> bool:
    return re.search(r"(?i)(?<!\w)" + re.escape(cat) + r"(?!\w)", sentence) is not None


def unproved_marks(sl, s: dict) -> list[str]:
    """The reference lines, difference arrows and sum brackets the engine added by itself that the slide does not
    call for. A line: its figure is on the slide. An arrow or bracket: its figure is in the title or the takeaway, or
    the title compares (adds up) those very bars. A growth rate: no target at its end, no peak or trough between."""
    given = [c for c in [s.get("chart")] + [p.get("chart") for p in s.get("parts") or [] if isinstance(p, dict)]
             if isinstance(c, dict)]
    asked = {k for c in given for k in ("cagr", "delta", "deltas", "brackets", "value_line", "target") if c.get(k)}
    out = []
    head = words(s, ("title", "takeaway"))
    title = words(s, ("title",))
    charts = [Chart(x) for x in sl.shapes if getattr(x, "has_chart", False) and x.has_chart]
    for sh in sl.shapes:
        m = re.match(r"ov_(Cagr|Delta|Bracket|Value)Label(\d*)$", sh.name or "")
        ch = next((c for c in charts if c.holds(sh)), None) if m else None
        if ch is None:
            continue
        kind, text = m.group(1), sh.text_frame.text.strip()
        shown = number(text)
        if kind == "Value":
            if not asked & {"value_line", "target"} and not states(words(s), shown):
                out.append(f"{text!r}: the slide never says {shown[0]:g}")
            continue
        ends = mark_ends(sl, ch, kind, m.group(2))
        if ends is None:
            continue
        j0, j1 = ends
        a, b = ch.cats[j0], ch.cats[j1]
        if kind == "Cagr":
            if "cagr" in asked:
                continue
            if GOAL.search(b) and not GOAL.search(text):
                out.append(f"{text!r} ends on {b!r}, which has not happened")
            for name, r in ch.values().items():
                lo, hi = sorted((r[j0], r[j1]))
                mid = r[min(j0, j1) + 1:max(j0, j1)]
                if len(ch.values()) == 1 and mid and (max(mid) > 1.1 * hi or min(mid) < 0.9 * lo):
                    out.append(f"{text!r} hides the turn in {name}: {r}")
            if len(ch.values()) > 1 and not any(n in text for n in ch.values()):
                out.append(f"{text!r} does not say which of {list(ch.values())} it is about")
            continue
        if asked & ({"delta", "deltas"} if kind == "Delta" else {"brackets"}):
            continue
        rule = COMPARES if kind == "Delta" else SUMS
        proved = states(head, shown) or rule.search(title) and (
            named(title, a) and named(title, b) or kind == "Delta" and len(ch.cats) == 2)
        if not proved:
            out.append(f"{text!r} from {a} to {b}: the title makes another point")
    return out
