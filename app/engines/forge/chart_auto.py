"""Annotations that explain a chart, added by the engine from the slide's own data and takeaway.

`auto_annotate(chart, slide)` returns the chart with the annotation its message needs, decided by rules (no model
call), so a deck gets the growth arrow, the difference arrow, the average line, the highlight and the group bracket
without the writer having to ask for each one. It never overrides a key the writer set (even `false`), never invents
a number (every figure is computed from the chart's own values by the chart drawer) and leaves a chart alone when the
data does not show the message (`"auto": false` turns it off for one chart).

    growth over time (3+ periods, several series)     -> CAGR arrow on the lead series
    two bars or two periods compared in the takeaway  -> difference arrow between them
    one subject against peers (a bar is highlighted)  -> average or median line of the others, the highlight
    a few neighbouring bars that "together" matter    -> sum bracket over them
    a bridge                                          -> its largest step highlighted

`chart_catalogue()` lists every chart kind with the data shape it needs and the annotations it supports, for the
chart selector (vizgraph) to read.
"""
from __future__ import annotations

import re
from statistics import mean, median

from .common import rate_years

PERIOD = re.compile(r"(?i)^\s*(?:(?:19|20)\d{2}[aefpb]?|fy\s?\d{2,4}[aefpb]?|q[1-4]|h[12])\b")
COMPARE = re.compile(r"(?i)\b(vs\.?|versus|than|gap|premium|discount|above|below|higher|lower|more|less|ahead|behind|"
                     r"outpac\w*|exceed\w*|double\w*|triple\w*|times|widen\w*|narrow\w*|beat\w*|lag\w*|trail\w*)\b")
GROUP = re.compile(r"(?i)\b(together|combined|account(?:s|ed)? for|top \d|top (?:two|three|four|five)|make[s]? up|"
                   r"represent\w*|largest \w+ (?:units|segments|regions|customers)|total of)\b")
_AVERAGE_IS = re.compile(r"(?i)\b(?:average|mean|median|norm)\b[^.;:]{0,24}?(\d[\d,]*(?:\.\d+)?)|(\d[\d,]*(?:\.\d+)?)[^.;:\d]{0,24}?\b(?:average|mean|median|norm)\b")
REFERENCE = re.compile(r"(?i)\b(average|mean|median|peers?|benchmark|industry|sector|typical|norm)\b")
NOT_PERCENT = ("%", "x", "pp")


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _says_another(said: str, ref: float, dec: int) -> bool:
    """The slide states an average, and it is not this one: the company average of 4.2 is not the mean of three bars."""
    told = [float((a or b).replace(",", "")) for a, b in _AVERAGE_IS.findall(said)]
    return bool(told) and not any(abs(t - ref) <= 0.5 * 10 ** -dec + 1e-9 for t in told)


def _said(chart: dict, slide: dict | None) -> str:
    s = slide or {}

    def txt(v):
        if isinstance(v, dict):
            return str(v.get("text") or "")
        return str(v or "")
    parts = [txt(s.get("title")), txt(s.get("takeaway")), txt(s.get("subtitle"))]
    parts += [txt(b) for b in (s.get("bullets") or [])[:3]]
    return re.sub(r"\*\*", "", " ".join(parts))


def _mentioned(cats: list[str], said: str) -> list[int]:
    low = said.lower()
    out = []
    for j, cv in enumerate(cats):
        name = str(cv).strip().lower()
        if len(name) >= 2 and re.search(r"(?<![\w])" + re.escape(name) + r"(?![\w])", low):
            out.append(j)
    return out


def _fmt(v: float, dec: int, unit: str) -> str:
    suffix = {"%": "%", "x": "x", "pp": " pp"}.get(unit.strip().lower(), "")
    return f"{v:,.{dec}f}{suffix}"


def _dec(chart: dict, vals: list[float]) -> int:
    d = chart.get("decimals")
    if isinstance(d, int):
        return d
    return 0 if all(abs(v - round(v)) < 1e-9 for v in vals) else 1


def _same_precision(chart: dict, slide: dict | None) -> dict:
    """A CAGR arrow shows the growth rate at the precision the slide's own text uses ("16.6%" in a bullet: "+16.6% p.a.")."""
    cg = chart.get("cagr")
    if not isinstance(cg, dict) or isinstance(cg.get("decimals"), int) or cg.get("label"):
        return chart
    cats = [str(v) for v in chart.get("categories") or []]
    series = [se for se in chart.get("series") or [] if isinstance(se, dict)]
    try:
        from .chartforms import _years
        j0 = cats.index(str(cg.get("from", cats[0])))
        j1 = cats.index(str(cg.get("to", cats[-1])))
        pick = cg.get("series")
        se = next((x for i, x in enumerate(series) if x.get("name") == pick or i == pick), series[0])
        a, b = _num(se["values"][j0]), _num(se["values"][j1])
        g = ((b / a) ** (1 / _years(cats, j0, j1)) - 1) * 100
    except Exception:  # noqa: BLE001 - the renderer's own default stands
        return chart
    dec = 1
    for tok in re.findall(r"(\d+(?:\.(\d+))?)\s*%", _said(chart, slide) + " " + " ".join(
            str(b.get("text") if isinstance(b, dict) else b) for b in (slide or {}).get("bullets") or [])):
        if abs(float(tok[0]) - abs(g)) < (0.15 if tok[1] else 0.51):
            dec = len(tok[1])
            if tok[1] and abs(float(tok[0]) - abs(g)) < 0.15:         # the slide's own figure is the one to show
                style = str(cg.get("style") or "elbow").lower()
                sign = "+" if g >= 0 else "\u2212"
                lab = f"{sign}{tok[0]}% p.a." if style in ("arrow", "straight", "diagonal") else f"CAGR {sign}{tok[0]}%"
                return dict(chart, cagr=dict(cg, decimals=dec, label=lab))
            break
    else:
        return chart                                          # no figure of the slide to match: the renderer's default stands
    return dict(chart, cagr=dict(cg, decimals=dec))


def auto_annotate(chart: dict, slide: dict | None = None) -> dict:
    """The chart with the annotations its data and the slide's wording call for (a new dict; the input is untouched)."""
    if not isinstance(chart, dict) or chart.get("auto") is False:
        return chart
    return _same_precision(_auto_annotate(chart, slide), slide)


def _auto_annotate(chart: dict, slide: dict | None = None) -> dict:
    if not isinstance(chart, dict) or chart.get("auto") is False:
        return chart
    kind = chart.get("kind") or "column"
    cats = [str(v) for v in chart.get("categories") or []]
    series = [se for se in chart.get("series") or [] if isinstance(se, dict)]
    if not cats or not series or kind not in ("column", "bar", "line", "stacked_column", "stacked_bar", "waterfall"):
        return chart
    ns, k = len(series), len(cats)
    vals = [[_num(v) for v in se.get("values") or []] for se in series]
    if any(len(v) != k for v in vals):
        return chart
    flat = [v for row in vals for v in row if v is not None]
    if not flat:
        return chart
    out = dict(chart)
    said = _said(chart, slide)
    unit = str(chart.get("unit") or "")
    periods = k >= 3 and all(PERIOD.match(cv) for cv in cats)
    added = 0

    def have(*keys):
        return any(key in chart for key in keys)
    # 1. a bridge: its biggest step stands out
    if kind == "waterfall":
        if not have("highlight_categories") and ns == 1 and k >= 4:
            steps = [(abs(v), j) for j, v in enumerate(vals[0]) if v is not None and 0 < j < k - 1]
            if steps:
                out["highlight_categories"] = [cats[max(steps)[1]]]
        return out
    # 2. the categories the takeaway names are the ones to look at
    named = _mentioned(cats, said)
    hl = chart.get("highlight_categories")
    if not have("highlight_categories") and 1 <= len(named) <= 2 and k >= 3 and ns == 1 and not periods:
        out["highlight_categories"] = [cats[j] for j in named]
        hl = out["highlight_categories"]
    # 3. growth over time: the CAGR arrow (single-series columns already get theirs from the renderer)
    if (not have("cagr") and periods and k <= 10 and kind in ("column", "line") and ns >= 2
            and unit.strip().lower() not in NOT_PERCENT):
        lead = next((i for i, row in enumerate(vals) if row[0] and row[-1] and row[0] > 0 and row[-1] > 0), None)
        yrs = None if lead is None else rate_years(cats, vals[lead])
        if yrs:
            g = (vals[lead][-1] / vals[lead][0]) ** (1 / yrs) - 1
            if abs(g) >= 0.01:
                out["cagr"] = {"from": cats[0], "to": cats[-1], "series": series[lead].get("name") or lead, "style": "arrow"}
                added += 1
    # 4. two things compared in the words: a difference arrow
    if kind in ("column", "bar") and ns == 1 and not have("delta", "deltas") and COMPARE.search(said) and not (
            periods and k > 2):
        row = vals[0]
        pair = None
        if k == 2 and all(v is not None for v in row) and row[0]:
            pair = (0, 1)                                  # two bars, compared in the words
        elif k >= 3 and len(named) == 2 and not periods and all(row[j] is not None for j in named):
            pair = tuple(named)                            # two of the bars are named in the same breath
        if pair and row[pair[0]] and row[pair[1]] is not None and row[pair[0]] != row[pair[1]]:
            out["delta"] = {"from": cats[pair[0]], "to": cats[pair[1]]}
            added += 1
    # 5. one subject against the others: the average (or median) of the others as a line
    if (kind in ("column", "bar") and ns == 1 and k >= 4 and not periods and hl and len(hl) <= 2
            and not have("value_line", "target") and REFERENCE.search(said)):
        rest = [vals[0][j] for j in range(k) if cats[j] not in hl and vals[0][j] is not None]
        use_median = bool(re.search(r"(?i)\bmedian\b", said))
        dec = _dec(chart, flat)
        ref = (median(rest) if use_median else mean(rest)) if len(rest) >= 3 else None
        if ref is not None and not _says_another(said, ref, dec):
            out["value_line"] = {"value": round(ref, 6), "label": f"{'Median' if use_median else 'Average'} "
                                 f"{_fmt(ref, dec, unit)}"}
            added += 1
    # 6. a few neighbouring bars that matter together: a sum bracket
    if (kind in ("column", "bar") and ns == 1 and 4 <= k <= 10 and not periods and not have("brackets")
            and unit.strip().lower() not in NOT_PERCENT and GROUP.search(said) and all(v is not None and v > 0 for v in vals[0])):
        if 2 <= len(named) <= 4 and named == list(range(named[0], named[0] + len(named))) and len(named) < k:
            out["brackets"] = [{"from": cats[named[0]], "to": cats[named[-1]]}]
            added += 1
    return out


def annotate_slide(s: dict) -> dict:
    """The slide with auto_annotate applied to its chart and to every chart part of a grid (a new dict)."""
    if not isinstance(s, dict):
        return s
    s = dict(s)
    if isinstance(s.get("chart"), dict):
        s["chart"] = auto_annotate(s["chart"], s)
    if isinstance(s.get("parts"), list):
        parts = []
        for p in s["parts"]:
            if isinstance(p, dict) and isinstance(p.get("chart"), dict):
                p = dict(p, chart=auto_annotate(p["chart"], dict(s, takeaway=p.get("takeaway") or s.get("takeaway"))))
            parts.append(p)
        s["parts"] = parts
    return s


# ------------------------------------------------------------------------------------------------ the catalogue
ANNOTATIONS = ("highlight", "cagr", "delta", "level_delta", "value_line", "bracket", "callout", "descriptors", "totals")
_COL = ("highlight", "cagr", "delta", "level_delta", "value_line", "bracket", "callout", "descriptors")
_BAR = ("highlight", "delta", "value_line", "bracket", "callout")
_STACK = ("totals", "cagr", "delta", "bracket", "callout")


def chart_catalogue() -> list[dict]:
    """Every chart kind the engine draws: what it needs and what it can carry.

    Each entry: kind, message (what it is for, in banking words), needs (the data shape: categories, series, signed,
    parts_sum_to_whole, periods, low_high, x_y, raw_values), min_categories, max_categories, min_series, max_series,
    annotations (the supported ones), native (True: a PowerPoint chart the user can edit; False: drawn shapes),
    strict (True: drawn on a company template too) and notes."""
    def e(kind, message, needs, *, cmin=2, cmax=12, smin=1, smax=1, ann=(), native=True, strict=True, notes=""):
        return {"kind": kind, "message": message, "needs": list(needs), "min_categories": cmin, "max_categories": cmax,
                "min_series": smin, "max_series": smax, "annotations": list(ann), "native": native, "strict": strict,
                "notes": notes}
    return [
        e("column", "growth over time, or a few items side by side", ["categories", "series"], cmax=10, smax=4, ann=_COL),
        e("bar", "a ranking against peers", ["categories", "series"], cmax=15, smax=3, ann=_BAR),
        e("stacked_column", "composition changing over time", ["categories", "series", "positive"], smin=2, smax=6, ann=_STACK),
        e("stacked_bar", "composition across items", ["categories", "series", "positive"], smin=2, smax=6, ann=_STACK),
        e("pct_stacked_column", "mix shares of each whole", ["categories", "series", "positive"], smin=2, smax=6, ann=("totals", "callout")),
        e("pct_stacked_bar", "mix shares across items", ["categories", "series", "positive"], smin=2, smax=6, ann=("totals", "callout")),
        e("line", "a trend over 6 or more periods", ["categories", "series", "periods"], cmin=4, cmax=40, smax=4, ann=("cagr", "delta", "value_line", "callout")),
        e("area", "volume over time", ["categories", "series", "periods"], cmin=4, cmax=40, ann=()),
        e("stacked_area", "composition over time", ["categories", "series", "periods", "positive"], cmin=4, cmax=40, smin=2, smax=6, ann=()),
        e("pct_stacked_area", "mix over time", ["categories", "series", "periods", "positive"], cmin=4, cmax=40, smin=2, smax=6, ann=()),
        e("combo", "columns plus a line on a second axis (for example revenue and margin)", ["categories", "series", "two_units"], cmin=3, cmax=10, smin=2, smax=3, ann=()),
        e("waterfall", "a bridge from a start to an end value", ["categories", "series", "signed", "start_and_end_totals"], cmin=4, cmax=12, ann=("highlight", "callout")),
        e("marimekko", "mix across two dimensions", ["categories", "series", "positive"], cmin=2, cmax=8, smin=2, smax=6, ann=("bracket",), strict=False),
        e("scatter", "correlation between two measures", ["x_y"], cmin=4, cmax=40, ann=(), strict=False),
        e("bubble", "correlation with a size", ["x_y", "size"], cmin=4, cmax=30, ann=(), native=False, strict=False),
        e("tornado", "driver sensitivity, low and high case", ["categories", "series", "signed"], cmin=3, cmax=10, smin=2, smax=2, ann=(), strict=False),
        e("pie", "one whole split in at most 5 parts", ["categories", "series", "parts_sum_to_whole", "positive"], cmin=2, cmax=6, ann=("highlight",)),
        e("doughnut", "one whole with a number in the middle", ["categories", "series", "parts_sum_to_whole", "positive"], cmin=2, cmax=6, ann=("highlight",)),
        e("range", "a valuation range by method (football field)", ["categories", "low_high"], cmin=2, cmax=10, smin=2, smax=2, ann=("value_line",), native=False, strict=False),
        e("stats", "three to four headline numbers", ["values"], cmin=1, cmax=4, ann=(), native=False),
        e("diverging_bar", "variance against a reference: gains and losses either side of zero", ["categories", "series", "signed"], cmin=3, cmax=14, ann=("highlight", "callout", "value_line")),
        e("dot_plot", "where each item sits on a scale, or the spread between two points per item (dumbbell)", ["categories", "series"], cmin=3, cmax=14, smax=3, ann=("highlight", "callout"), native=False),
        e("histogram", "how a set of values is spread", ["raw_values"], cmin=4, cmax=14, ann=("highlight", "callout")),
        e("box_summary", "the spread of each group: low, quartiles, median, high", ["categories", "five_number_summary"], cmin=2, cmax=10, ann=("highlight", "callout"), native=False),
    ]
