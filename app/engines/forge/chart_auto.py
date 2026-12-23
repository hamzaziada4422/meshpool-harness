"""Annotations that explain a chart, added by the engine from the slide's own data and takeaway.

`auto_annotate(chart, slide)` returns the chart with the annotation its message needs, decided by rules (no model
call), so a deck gets the growth arrow, the difference arrow, the average line, the highlight and the group bracket
without the writer having to ask for each one. It never overrides a key the writer set (even `false`) and leaves a
chart alone when the data does not show the message (`"auto": false` turns it off for one chart).

A mark is drawn only when it proves what the slide says. One sentence has to make the point: the title or the
takeaway compares two bars, adds up a run of bars, or states the average. It has to be about the measure the chart
shows, and the bars have to stand the way it says. A figure that sentence gives has to be the figure the mark shows;
when the chart does not give it, there is no mark. At most one such mark per chart.

    growth over time, one series named in the title    -> CAGR arrow on that series, with its name
    two bars compared in one sentence                  -> difference arrow between them
    an average, a benchmark or a target the slide states   -> a line at that figure
    neighbouring bars the sentence adds up             -> sum bracket over them
    a bridge                                           -> the step the title names, else its largest step, highlighted

`chart_catalogue()` lists every chart kind with the data shape it needs and the annotations it supports, for the
chart selector (vizgraph) to read.
"""
from __future__ import annotations

import re

from . import chart_levels as CL
from . import chart_math as CM
from . import chart_words as CW
from .chart_about import growth_fits


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _same_precision(chart: dict, slide: dict | None) -> dict:
    """A CAGR arrow shows the growth rate the way the slide's own text writes it ("16.6%" in a bullet: "+16.6% p.a."),
    when that figure is what the bars give."""
    cg = chart.get("cagr")
    if not isinstance(cg, dict) or isinstance(cg.get("decimals"), int) or cg.get("label"):
        return chart
    cats = [str(v) for v in chart.get("categories") or []]
    series = [se for se in chart.get("series") or [] if isinstance(se, dict)]
    try:
        j0 = cats.index(str(cg.get("from", cats[0])))
        j1 = cats.index(str(cg.get("to", cats[-1])))
        pick = cg.get("series")
        se = next((x for i, x in enumerate(series) if x.get("name") == pick or i == pick), series[0])
        a, b = _num(se["values"][j0]), _num(se["values"][j1])
        g = CM.growth(cats, a, b, j0, j1)
    except Exception:  # noqa: BLE001 - the renderer's own default stands
        return chart
    if g is None or not g.per:
        return chart
    vdec = CM.decimals_of([a, b])
    for m in re.finditer(r"(\d+(?:\.(\d+))?)\s*%", " ".join(t for _, t in CW.sentences(slide))):
        dec = len(m.group(2) or "")
        if abs(float(m.group(1)) - abs(g.pct)) <= (0.15 if dec else 0.5) and CM.rate_holds(m.group(0), cats, a, b, j0, j1, vdec):
            return dict(chart, cagr=dict(cg, decimals=dec, stated=m.group(1)))
    return chart                                          # no figure of the slide to match: the renderer's default stands


def auto_annotate(chart: dict, slide: dict | None = None) -> dict:
    """The chart with the annotations its data and the slide's wording call for (a new dict; the input is untouched)."""
    if not isinstance(chart, dict) or chart.get("auto") is False:
        return chart
    return _same_precision(_auto_annotate(chart, slide), slide)


def growth_allowed(chart: dict, slide: dict | None, ab=None, said=None) -> bool:
    """May this chart (one series of columns, or a stack and its totals) get a growth arrow by itself, given what the
    slide says? True too when there is no arrow to speak of."""
    cats = [str(v) for v in chart.get("categories") or []]
    series = [se for se in chart.get("series") or [] if isinstance(se, dict)]
    rows = [[_num(v) for v in se.get("values") or []] for se in series]
    if not rows or any(len(r) != len(cats) or None in r for r in rows):
        return True
    names, total = [str(se.get("name") or "") for se in series], [sum(col) for col in zip(*rows)]
    g = CM.auto_growth(cats, total, CM.unit_of(chart), names)
    if g is None:
        return True
    if CM.auto_growth(cats, total, chart.get("unit"), [str((slide or {}).get("subtitle") or "")]) is None:
        return False                                       # no unit on the chart, "Gross margin, %" in the subtitle
    return growth_fits(ab or CW.About(chart, slide, cats), said if said is not None else CW.sentences(slide), g.pct,
                       others=names if len(names) > 1 else ())


COMPARING = ("delta", "deltas", "brackets", "level_delta", "value_line", "target")    # one of these per chart


def _auto_annotate(chart: dict, slide: dict | None = None) -> dict:
    kind = chart.get("kind") or "column"
    cats = [str(v) for v in chart.get("categories") or []]
    series = [se for se in chart.get("series") or [] if isinstance(se, dict)]
    if not cats or not series or kind not in ("column", "bar", "line", "stacked_column", "stacked_bar", "waterfall"):
        return chart
    ns, k = len(series), len(cats)
    vals = [[_num(v) for v in se.get("values") or []] for se in series]
    if any(len(v) != k for v in vals) or all(v is None for row in vals for v in row):
        return chart
    out = dict(chart)
    told = CW.told(slide)
    said = [(where, t) for where, t, _ in told]
    ab = CW.About(chart, slide, cats)
    head = [t for where, t in said if where == "title"], [t for where, t in said if where == "takeaway"]
    unit = CM.unit_of(chart)
    periods = CM.all_periods(cats)

    def named(texts):
        return sorted({j for t in texts for _, _, j in CW.names_in(t, cats)})
    # 1. a bridge: the step the title is about stands out, else its biggest (a subtotal is no step)
    if kind == "waterfall":
        if "highlight_categories" not in chart and ns == 1 and k >= 4:
            from .render import _wf_totals
            totals, _ = _wf_totals([v or 0.0 for v in vals[0]])
            steps = [j for j, v in enumerate(vals[0]) if v and j not in totals]
            about = next((hit for hit in ([j for j in named(t) if j in steps] for t in head) if 1 <= len(hit) <= 2), None)
            if about or steps:
                out["highlight_categories"] = [cats[j] for j in about or [max(steps, key=lambda j: abs(vals[0][j]))]]
        return out
    # 2. the bars the title (else the takeaway) names are the ones to look at; over time, the turn the title names
    if "highlight_categories" not in chart and k >= 3 and ns == 1:
        hit = next((h for h in (named(t) for t in head) if h), [])
        if periods:
            row = vals[0]
            hit = [j for j in named(head[0]) if 0 < j < k - 1 and None not in row and row[j] in (max(row), min(row))][:1]
        if 1 <= len(hit) <= 2:
            out["highlight_categories"] = [cats[j] for j in hit]
    # 3. growth over time: the arrow of the series the title is about, which it names (single-series columns and
    #    stacks get theirs from the renderer)
    if "cagr" not in chart and periods and 3 <= k <= 10 and kind in ("column", "line") and ns >= 2:
        names = [str(se.get("name") or "") for se in series]
        lead = CW.grows(head[0] + head[1], names)
        # over a line chart the arrow lands on the top line: it is drawn for that line only
        top = lead is not None and all(vals[lead][j] is not None and vals[lead][j] >= max(
            row[j] if row[j] is not None else 0 for row in vals) for j in (0, -1))
        g = CM.auto_growth(cats, vals[lead], unit, names[lead:lead + 1]) if lead is not None and (kind == "column" or top) else None
        if g and growth_fits(ab, said, g.pct, names[lead], names[:lead] + names[lead + 1:]):
            out["cagr"] = {"from": cats[0], "to": cats[-1], "series": series[lead].get("name") or lead, "style": "arrow"}
    elif "cagr" not in chart and periods and not growth_allowed(chart, slide, ab, said):
        out["cagr"] = False                                # the renderer would draw one, and the slide says otherwise
    # 4. one mark that proves the comparison the slide makes
    if ns != 1 or kind not in ("column", "bar") or any(chart.get(key) for key in COMPARING) or None in vals[0] or (
            periods and k > 2):
        return out
    subject = bool(out.get("highlight_categories"))
    for source, text, before in told:
        first = source == "title"
        if source in ("title", "takeaway"):
            d = None if "delta" in chart or "deltas" in chart else CW.compared(text, cats, vals[0], unit, first, ab, before)
            if d:
                look = {str(v) for v in out.get("highlight_categories") or [] if isinstance(v, str)}
                if d["from"] in look and d["to"] not in look and d.get("format") in (None, "abs"):
                    d.update({"from": d["to"], "to": d["from"]})      # the arrow ends on the bar the slide looks at
                out["delta"] = d
                break
            run = None if "brackets" in chart else CW.added_up(text, cats, vals[0], unit, first, ab, before)
            if run:
                out["brackets"] = [{"from": cats[run[0]], "to": cats[run[1]]}]
                break
        if k >= 3 and (first or subject) and "value_line" not in chart and "target" not in chart:
            line = CL.reference(text, cats, vals[0], unit, ab, before)
            if line:
                out["value_line"] = line
                break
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
                about = {"takeaway": p.get("takeaway") or s.get("takeaway"), "subtitle": p.get("heading") or s.get("subtitle")}
                p = dict(p, chart=auto_annotate(p["chart"], dict(s, **about)))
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
