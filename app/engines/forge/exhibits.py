"""Exhibits that show an argument, one shape of data for a slide, a memo and a workbook.

An exhibit is headed by what it shows and holds the figures that show it. Its kind says what the reader compares:

    support   the price, or the loan, against each thing that supports it     rows {label, low, high} or {label, value}; line {label, value}
    cases     the loss, or the return, in each case, with its probability      rows {label, value, chance}; line {label, value}
    path      a figure period by period against its floor or its covenant       rows {label, value}; line {label, value or each: [one for each row]}
    bridge    budget to actual by driver                                        start, steps, end, each {label, value}
    peers     ours beside others like it                                        rows {label, value}; mark: our row
    flow      who pays whom                                                     parties [{name, role}]; payments [{from, to, what}]
    grid      one result under two drivers against its hurdle                   across, down, cells; hurdle; base [row, column]
    table     a few rows to read across                                         columns, rows; mark: the row that matters

    settle(ex)            the exhibit with its numbers read ("1.31x" is 1.31 and its unit x), whatever wrote it
    faults(ex)            why it shows nothing, or would mislead: words for its writer ([] when it is good)
    chart(shapes, ex, x, y, w, h, look)    a native chart on a slide
    chart_parts(ex, look, w, h)            the same chart as (xml, workbook) for a Word file

A chart is always a real one: its values open in Excel, and a floor or a covenant is a series of the chart, not a line laid over it.
"""
from __future__ import annotations

import contextvars
import copy
import re

from lxml import etree
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION as POS, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.dml import MSO_LINE, MSO_THEME_COLOR as TC
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

CHARTS = ("support", "cases", "path", "bridge", "peers")
KINDS = CHARTS + ("flow", "grid", "table")
RED = "C0392B"                                          # the one fixed colour: bad news (meaning.RED)

# what a colour is for -> a theme slot on a slide, a hex value in Word (doc_look)
SLIDE_LOOK = {"main": TC.ACCENT_1, "dark": TC.TEXT_2, "quiet": TC.ACCENT_5, "bad": RED, "line": TC.TEXT_1, "text": TC.TEXT_1,
              "muted": TC.ACCENT_6, "ground": TC.BACKGROUND_1, "size": 12, "font": None}

_NUM = re.compile(r"[-+\u2212(]?\s*(?:[^\d\s.,()+\-\u2212%]{0,4}\s?)[-\u2212]?\d[\d,\u066c]*(?:[.\u066b]\d+)?")
_EASTERN = str.maketrans("\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669\u066b", "0123456789.")


def number(v) -> tuple[float | None, str, int]:
    """(value, its unit when that is "x" or "%", decimals) of a figure as somebody wrote it: 1.31, "1.31x", "(4.2)", "\u20ac12.5m"."""
    if isinstance(v, bool) or v is None:
        return None, "", 0
    if isinstance(v, (int, float)):
        t = f"{v:.4f}".rstrip("0")
        return float(v), "", min(2, len(t.split(".")[1]) if "." in t else 0)
    t = str(v).translate(_EASTERN).replace("\u066a", "%").strip()
    m = _NUM.search(t)
    if not m:
        return None, "", 0
    core = re.sub(r"[^\d.]", "", m.group(0)).strip(".")
    if not core:
        return None, "", 0
    neg = bool(re.search(r"[-\u2212]", m.group(0))) or m.group(0).strip().startswith("(") and ")" in t
    unit = "%" if re.match(r"\s*%", t[m.end():]) else "x" if re.match(r"\s*[x\u00d7]\b", t[m.end():]) else ""
    return (-1 if neg else 1) * float(core), unit, min(2, len(core.split(".")[1]) if "." in core else 0)


def text(v) -> str:
    return " ".join(str("" if v is None else v).split())


def _point(p) -> dict:
    p = p if isinstance(p, dict) else {"label": "", "value": p}
    out = dict(p, label=text(p.get("label") or p.get("name")))
    for k in ("value", "low", "high"):
        if p.get(k) is not None:
            out[k], out[f"_{k}u"], out[f"_{k}d"] = number(p[k])
    return out


def settle(ex: dict) -> dict:
    """The exhibit with every figure read and one unit and one number of decimals for all of them. The original is not changed."""
    ex = copy.deepcopy(ex) if isinstance(ex, dict) else {}
    if "decimals" in ex:                                   # settled already
        return ex
    ex["kind"] = text(ex.get("kind")).lower()
    for k in ("head", "unit", "source"):
        ex[k] = text(ex.get(k))
    for k in ("rows", "steps") if ex["kind"] in CHARTS else ():
        ex[k] = [_point(r) for r in ex.get(k) or [] if r not in (None, "")] if isinstance(ex.get(k), list) else []
    for k in ("start", "end", "line") if ex["kind"] in CHARTS else ():
        if ex.get(k) not in (None, "", {}):
            vals = ex[k].get("each") if isinstance(ex[k], dict) else None
            ex[k] = _point(ex[k])
            if isinstance(vals, list) and vals:
                got = [number(v) for v in vals]
                ex[k].update(each=[g[0] for g in got], _valueu=next((g[1] for g in got if g[1]), ""), _valued=max(g[2] for g in got))
        else:
            ex[k] = None
    if ex["kind"] in CHARTS:
        pts = [p for p in ex["rows"] + ex["steps"] + [ex["start"], ex["end"], ex["line"]] if p]
        units = [p.get(f"_{k}u") for p in pts for k in ("value", "low", "high") if p.get(k) is not None]
        said = "%" if re.search(r"%|\bper cent\b", ex["unit"]) and not any(units) else ""
        ex["mark_unit"] = next((u for u in units if u), "") or said
        ex["decimals"] = max([p.get(f"_{k}d") or 0 for p in pts for k in ("value", "low", "high")] or [0])
    return ex


_PERIOD = re.compile(r"(?i)^\W*(?:[^\W\d_]{1,9}\W{0,2})?(?:'?\d{1,4})(?:\s*[-/\u2013]\s*'?\d{2,4})?(?:\W{0,2}[^\W\d_]{0,6})?(?:\W{0,2}\d{2,4})?(?:\W{0,2}[^\W\d_]{1,2})?\W*$")
_MONTH = re.compile(r"(?i)^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]{0,6}\.?(?:\W*\d{2,4})?$")


def period(label) -> bool:
    """A label that names a period: 2027, FY27E, Q3 26, Week 4, W4, 2026/27, March."""
    t = text(label).translate(_EASTERN)
    return bool(_PERIOD.match(t) or _MONTH.match(t))


def head_words(ex: dict) -> int:
    return len(re.findall(r"\w[\w'\u2019.,%-]*", ex.get("head") or ""))


def faults(ex: dict) -> list[str]:
    """Why this exhibit does not show an argument, or would mislead. For its writer, in plain words."""
    ex = ex if "decimals" in (ex or {}) or (ex or {}).get("kind") not in CHARTS else settle(ex)
    kind, out = ex.get("kind"), []
    if kind not in KINDS:
        return [f"its kind is \"{kind}\"; use one of {', '.join(KINDS)}"]
    if head_words(ex) < 4:
        out.append("its head has to say what the exhibit shows, in a sentence, not name the measure")
    if kind in CHARTS:
        out += _chart_faults(ex)
    elif kind == "flow":
        names = {text(p.get("name")) for p in ex.get("parties") or [] if isinstance(p, dict)}
        pays = [p for p in ex.get("payments") or [] if isinstance(p, dict)]
        if len(names) < 2 or not pays:
            out.append("a flow needs its parties and at least one payment between two of them")
        lost = {text(p.get(k)) for p in pays for k in ("from", "to")} - names
        if lost:
            out.append(f"these are paid or pay and are not among the parties: {', '.join(sorted(lost))}")
        if any(not text(p.get("what")) for p in pays):
            out.append("every payment says what is paid, with its amount")
        if len(names) > 6 or len(pays) > 7:
            out.append("at most 6 parties and 7 payments: put the ones the decision turns on")
    elif kind == "grid":
        vals = ex.get("cells")
        rows, cols = (ex.get("down") or {}).get("labels") or [], (ex.get("across") or {}).get("labels") or []
        if not (isinstance(vals, list) and len(vals) == len(rows) >= 2 and len(cols) >= 2 and all(isinstance(r, list) and len(r) == len(cols) for r in vals)):
            out.append("a grid needs one value for each pair of its two drivers (cells: a list for each of down.labels, with one figure for each of across.labels)")
        elif len(rows) > 7 or len(cols) > 7:
            out.append("at most 7 by 7 values: keep the range that can happen")
        elif any(number(v)[0] is None for r in vals for v in r):
            out.append("every cell of a grid is a figure")
    else:
        cols, rows = ex.get("columns") or [], ex.get("rows") or []
        if len(cols) < 2 or not rows or any(not isinstance(r, list) or len(r) != len(cols) for r in rows):
            out.append("a table needs its columns and rows, each row with one cell for each column")
        elif len(rows) > 8 or len(cols) > 6:
            out.append("at most 8 rows and 6 columns: keep the rows the decision turns on")
    return out


def one_figure(chart: dict | None) -> str:
    """Why a chart of any slide holds a single figure, or "". A share with its rest, or two amounts with their ratio beside them, is one
    figure drawn as many marks: it says less than the sentence it came from."""
    ch = chart if isinstance(chart, dict) else {}
    sers = [s for s in ch.get("series") or [] if isinstance(s, dict)]
    if len(sers) != 1 or str(ch.get("kind") or "") in ("waterfall", "line"):
        return ""
    vals = [v for v in (number(v)[0] for v in sers[0].get("values") or []) if v is not None]
    if len(vals) == 1:
        return "it plots one figure"
    if len(vals) == 2 and min(vals) >= 0 and abs(sum(vals) - 100) < 0.51 and "%" in str(ch.get("unit") or "%"):
        return "it plots one share and what is left of the whole"
    if len(vals) == 3 and min(map(abs, vals)) > 0:
        a, b, c = vals
        if any(abs(z - x / y * k) <= 0.006 * abs(z) for x, y, z in ((a, b, c), (b, a, c), (a, c, b), (c, a, b), (b, c, a), (c, b, a)) for k in (1, 100)) and \
                not any(period(t) for t in ch.get("categories") or []):
            return "it plots two amounts and the ratio between them"
    return ""


def _chart_faults(ex: dict) -> list[str]:
    kind, out = ex["kind"], []
    pts = ex["rows"] if kind != "bridge" else [p for p in [ex["start"], *ex["steps"], ex["end"]] if p]
    if kind == "bridge":
        if not (ex["start"] and ex["end"] and ex["steps"]):
            return ["a bridge needs its start, the steps between and its end"]
        got = [p.get("value") for p in pts]
        if None in got:
            return ["every step of a bridge is a figure"]
        gap = got[0] + sum(got[1:-1]) - got[-1]
        tol = 0.6 * 10 ** -ex["decimals"] * max(1, len(got) - 1)
        if abs(gap) > tol:
            out.append(f"the steps do not lead from {show(ex, got[0])} to {show(ex, got[-1])}: they are {show(ex, abs(gap))} "
                       f"{'over' if gap > 0 else 'short'}; name what is missing or correct it")
        if len(ex["steps"]) > 8:
            out.append("at most 8 steps: put the small ones together")
        return out
    has = [p for p in pts if p.get("value") is not None or p.get("low") is not None and p.get("high") is not None]
    if len(has) != len(pts) or not pts:
        return ["every row has a label and a figure (value, or low and high)"]
    if any(not p["label"] for p in pts):
        out.append("every row has a label")
    if len({p["label"] for p in pts}) != len(pts):
        out.append("two rows have the same label")
    line = ex["line"]
    if len(pts) < 2 or len(pts) == 2 and not line:
        out.append("two figures are a sentence, not an exhibit: add the level they are held against, or a row for each case, period or peer")
    units = {p.get(f"_{k}u") for p in pts + ([line] if line else []) for k in ("value", "low", "high") if p.get(k) is not None}
    if len(units - {""}) > 1:
        out.append("its rows are in different units (x and %): one exhibit, one measure")
    times = [period(p["label"]) for p in pts]
    if len(pts) >= 3 and sum(times) >= 0.6 * len(pts) and not all(times):
        odd = ", ".join(p["label"] for p, t in zip(pts, times) if not t)
        out.append(f"a row of periods holds periods only; {odd} is none: leave it out or say it in the head")
    if kind == "path" and not line:
        out.append("say what the path is held against: its floor, covenant, limit or budget (line)")
    if kind == "support" and not line:
        out.append("a price stands against what supports it: give the price, or the loan, as line")
    if line and line.get("each") and len(line["each"]) != len(pts):
        out.append(f"line.each needs one figure for each of the {len(pts)} rows")
    if line and line.get("value") is None and not any(v is not None for v in line.get("each") or []):
        out.append("line needs a label and a figure")
    chances = [number(p.get("chance"))[0] for p in pts if p.get("chance") not in (None, "")]
    if chances and (len(chances) != len(pts) or None in chances):
        out.append("give a probability for every case or for none")
    elif chances:
        total = sum(chances) * (100 if max(chances) <= 1 else 1)
        if abs(total - 100) > 0.6:
            out.append(f"the probabilities add up to {total:.0f}%, not 100%")
    if len(pts) > {"path": 16, "support": 7, "cases": 7, "peers": 10}[kind]:
        out.append("too many rows to read: keep the ones the decision turns on")
    return out


def show(ex: dict, v: float) -> str:
    """A value as the exhibit writes it."""
    if not v:
        return "0" + (ex.get("mark_unit") or "")
    return f"{v:,.{ex.get('decimals', 0)}f}{ex.get('mark_unit') or ''}"


def figures(ex: dict) -> list[float]:
    """Every value the exhibit holds."""
    ex = settle(ex)
    out: list[float] = []
    if ex["kind"] in CHARTS:
        for p in ex["rows"] + ex["steps"] + [p for p in (ex["start"], ex["end"], ex["line"]) if p]:
            out += [p[k] for k in ("value", "low", "high") if p.get(k) is not None] + [v for v in p.get("each") or [] if v is not None]
    elif ex["kind"] == "grid":
        out += [n for r in ex.get("cells") or [] for v in r if (n := number(v)[0]) is not None]
    return out


# ------------------------------------------------------------------------------------------------------------- the chart
def _ink(fmt, colour) -> None:
    if isinstance(colour, str):
        fmt.rgb = RGBColor.from_string(colour)
    else:
        fmt.theme_color = colour


def _fill(fmt, colour) -> None:
    if colour is None:
        fmt.background()
        return
    fmt.solid()
    _ink(fmt.fore_color, colour)


def _text(font, look, colour="text", bold=False, size=None) -> None:
    font.size, font.bold = Pt(size or look["size"]), bold
    if look.get("font"):
        font.name = look["font"]
    _ink(font.color, look[colour] if colour in look else colour)


def _below(ex) -> bool:
    """Is a value under the line good? Only when the writer says that lower is better (a loss, a price, leverage)."""
    return text(ex.get("good")).lower() in ("below", "under", "lower", "down")


def _colours(ex, vals, limits, look) -> list:
    out = []
    mark = text(ex.get("mark")).lower()
    for p, v, lim in zip(ex["rows"], vals, limits):
        if lim is not None:
            miss = v > lim if _below(ex) else v < lim
            out.append(look["bad"] if miss else look["main"])
        elif v < 0:
            out.append(look["bad"])
        elif mark:
            out.append(look["main"] if p["label"].lower() == mark else look["quiet"])
        else:
            out.append(look["main"])
    if _below(ex) and not mark and all(lim is None for lim in limits) and max(vals) > 0:      # losses side by side: the worst one is the news
        out[vals.index(max(vals))] = look["bad"]
    return out


def _series(ex: dict, look: dict) -> tuple[list[str], list[dict], str]:
    """(categories, series, "column" or "bar"). A series: name, values, role (bar, clear, line, words), colours, labels."""
    kind = ex["kind"]
    if kind == "bridge":
        pts = [ex["start"], *ex["steps"], ex["end"]]
        vals = [p["value"] for p in pts]
        clear, bars, inks, at, tops = [], [], [], 0.0, []
        for i, v in enumerate(vals):
            total = i in (0, len(vals) - 1)
            lo, hi = (min(0, v), max(0, v)) if total else (min(at, at + v), max(at, at + v))
            at = v if total else at + v
            clear.append(lo)
            bars.append(hi - lo)
            tops.append(hi)
            worse = v < 0 if not _below(ex) else v > 0
            inks.append(look["dark"] if total else look["bad"] if worse else look["main"])
        words = [show(ex, v) if i in (0, len(vals) - 1) else ("+" if v > 0 else "\u2212" if v < 0 else "") + show(ex, abs(v)) for i, v in enumerate(vals)]
        return [p["label"] for p in pts], [{"name": "\u200b", "values": clear, "role": "clear"},
                                            {"name": ex["unit"] or ex["head"], "values": bars, "role": "bar", "colours": inks, "totals": True},
                                            {"name": "\u200b\u200b", "values": tops, "role": "words", "labels": words}], "column"
    cats = []
    for p in ex["rows"]:
        c = number(p.get("chance"))[0] if p.get("chance") not in (None, "") else None
        cats.append(p["label"] + (f"\n({c * 100 if c <= 1 else c:.0f}%)" if c is not None else ""))
    line = ex.get("line")
    n = len(ex["rows"])
    limits = (line.get("each") or [line.get("value")] * n) if line else [None] * n
    if kind == "peers":
        rows = sorted(ex["rows"], key=lambda p: p["value"], reverse=True)
        ex = dict(ex, rows=rows)
        vals = [p["value"] for p in rows]
        return [p["label"] for p in rows], [{"name": ex["unit"] or ex["head"], "values": vals, "role": "bar",
                                             "colours": _colours(ex, vals, [None] * n, look)}], "bar"
    if any(p.get("low") is not None for p in ex["rows"]):
        lows = [p["low"] if p.get("low") is not None else 0 for p in ex["rows"]]
        highs = [p["high"] if p.get("high") is not None else p["value"] for p in ex["rows"]]
        words = [show(ex, h) if p.get("low") is None else f"{show(dict(ex, mark_unit=''), lo)}\u2013{show(ex, h)}" for p, lo, h in zip(ex["rows"], lows, highs)]
        inks = [look["quiet"] if lim is not None and (h < lim if not _below(ex) else lo > lim) else look["main"] for lo, h, lim in zip(lows, highs, limits)]
        series = [{"name": "Low", "values": lows, "role": "clear"},
                  {"name": "High", "values": [h - lo for lo, h in zip(lows, highs)], "role": "bar", "colours": inks},
                  {"name": "\u200b", "values": highs, "role": "words", "labels": words}]
    else:
        vals = [p["value"] for p in ex["rows"]]
        series = [{"name": ex["unit"] or ex["head"], "values": vals, "role": "bar", "colours": _colours(ex, vals, limits, look), "own": True}]
    if line:
        series.append({"name": line["label"] or "Limit", "values": list(limits), "role": "line"})
    return cats, series, "column"


def _bounds(series: list[dict]) -> tuple[float, float]:
    clear = next((s["values"] for s in series if s["role"] == "clear"), None)
    tops, feet = [], []
    bridge = [s for s in series if s["role"] == "bar" and s.get("totals")]
    if bridge:                                             # a total stands on the ground; what is read is where the steps are
        bars, last = bridge[0]["values"], len(clear) - 1
        feet = [bars[i] if i in (0, last) else clear[i] for i in range(len(clear))]
        hi, lo = max(c + b for c, b in zip(clear, bars)), min(feet)
        if min(clear) < 0 or lo <= 0.45 * hi:
            lo = min(0, min(clear))
        else:
            lo -= max((hi - lo) * 0.6, 0.02 * hi)
        return (lo - 0.16 * (hi - lo) if lo < 0 else lo), hi + 0.16 * (hi - lo)
    for s in series:
        for i, v in enumerate(s["values"]):
            if v is None:
                continue
            hi = v + clear[i] if s["role"] == "bar" and clear else v
            tops.append(hi)
            if s["role"] != "clear" or v > 0 or min(clear or [0]) < 0:
                feet.append(clear[i] if s["role"] == "bar" and clear else v)
    hi, lo = max(tops + [0]), min(feet + [0])
    if clear and lo >= 0 and min(feet) > 0.45 * hi:       # ranges and bridges far from zero: the gap is what is read; said by the feet
        room = hi - min(feet)
        lo = max(0.0, min(feet) - max(room * 0.6, 0.06 * hi))
    span = (hi - lo) or 1
    return lo - (0.16 * span if lo < 0 else 0), hi + 0.16 * span


def cut_axis(ex: dict) -> bool:
    """Does the axis of this chart start above zero? Its writer then says so in the unit line."""
    ex = settle(ex)
    return ex["kind"] in ("bridge", "support") and _bounds(_series(ex, SLIDE_LOOK)[1])[0] > 0


def _move_lines(chart, idx: list[int]) -> None:
    """The chosen series of a column chart become the lines of the same chart, on the same axes."""
    plot = chart._chartSpace.find(f".//{qn('c:plotArea')}")
    bars = plot.find(qn("c:barChart"))
    sers = [s for s in bars.findall(qn("c:ser")) if int(s.find(qn("c:idx")).get("val")) in idx]
    if not sers:
        return
    line = etree.SubElement(plot, qn("c:lineChart"))
    bars.addnext(line)
    etree.SubElement(line, qn("c:grouping")).set("val", "standard")
    etree.SubElement(line, qn("c:varyColors")).set("val", "0")
    for s in sers:
        for tag in ("c:invertIfNegative",):
            for el in s.findall(qn(tag)):
                s.remove(el)
        line.append(s)
        etree.SubElement(s, qn("c:smooth")).set("val", "0")
    etree.SubElement(line, qn("c:marker")).set("val", "1")
    for ax in bars.findall(qn("c:axId")):
        etree.SubElement(line, qn("c:axId")).set("val", ax.get("val"))


def _reach(ser) -> None:
    """A level line runs from edge to edge of the chart, not from the middle of the first column to the middle of the last."""
    trend = etree.Element(qn("c:trendline"))
    sp = ser.find(qn("c:spPr"))
    if sp is not None:
        trend.append(copy.deepcopy(sp))
    for tag, v in (("c:trendlineType", "linear"), ("c:forward", "0.5"), ("c:backward", "0.5"), ("c:dispRSqr", "0"), ("c:dispEq", "0")):
        etree.SubElement(trend, qn(tag)).set("val", v)
    ser.find(qn("c:cat")).addprevious(trend)


def _area(chart, x, y, w, h) -> None:
    plot = chart._chartSpace.find(f".//{qn('c:plotArea')}")
    for el in plot.findall(qn("c:layout")):
        plot.remove(el)
    lay = etree.Element(qn("c:layout"))
    man = etree.SubElement(lay, qn("c:manualLayout"))
    for tag, v in (("layoutTarget", "inner"), ("xMode", "edge"), ("yMode", "edge"), ("x", x), ("y", y), ("w", w), ("h", h)):
        etree.SubElement(man, qn(f"c:{tag}")).set("val", v if isinstance(v, str) else f"{v:.4f}")
    plot.insert(0, lay)


FACE: contextvars.ContextVar = contextvars.ContextVar("exhibit_face", default=None)       # a document's own typeface; None: the deck's


def _wide(t: str, size: float) -> float:
    """About how wide a line of this text is, in inches, in bold."""
    from .common import font_file, text_width_in
    from .render import METRIC, _font
    return text_width_in(t, size, font_file(FACE.get(), True, False, METRIC)[0] if FACE.get() else _font("body", True)) * 1.03


def _wrapped(label: str, w: float, size: float) -> int:
    n = 0
    for part in label.split("\n"):
        at = 0.0
        n += 1
        for word in part.split():
            ww = _wide(word + " ", size)
            if at and at + ww > w:
                n, at = n + 1, 0.0
            at += ww
    return n


def cat_size(cats: list[str], slot: float, size: float, least: float = 10) -> float:
    """The largest type in which no word of a label is wider than its column."""
    long_ = max([_wide(word, 1) for c in cats for word in c.split()] or [0.1])
    return max(least, min(size, int(slot * 0.96 / long_)))


def long_labels(ex: dict, w: float, most: int, size: float = 12) -> list[str]:
    """The labels under the columns that need more than `most` lines when the chart is w inches wide."""
    ex = settle(ex)
    cats, series, way = _series(ex, SLIDE_LOOK)
    if way == "bar":
        return [c for c in cats if _wide(c, size) > 0.42 * w]
    slot = (w * 0.99 - _side(series, size)) / len(cats)
    size = cat_size(cats, slot, size)
    return [c.split("\n")[0] for c in cats if _wrapped(c, slot * 0.97, size) > most]


def _side(series: list[dict], size: float) -> float:
    """The room beside the columns for the name of the line."""
    line = next((s for s in series if s["role"] == "line"), None)
    return min(1.5, max(_wide(p, size) for p in _split(line["name"])) + 0.15) if line else 0.04


def chart(shapes, ex: dict, x: float, y: float, w: float, h: float, look: dict | None = None, name: str = "Exhibit"):
    """The exhibit as a native chart at (x, y, w, h) in inches. Returns the graphic frame."""
    look = {**SLIDE_LOOK, **(look or {})}
    ex = settle(ex)
    cats, series, way = _series(ex, look)
    size, n = look["size"], len(cats)
    unit = f'"{ex["mark_unit"]}"' if ex["mark_unit"] else ""
    fmt = "#,##0" + ("." + "0" * ex["decimals"] if ex["decimals"] else "") + unit
    fmt = f"{fmt};\u2212{fmt};0{unit}"
    data = CategoryChartData(number_format=fmt)
    data.categories = cats
    for s in series:
        data.add_series(s["name"], s["values"])
    stacked = any(s["role"] == "clear" for s in series)
    kind = XL_CHART_TYPE.BAR_CLUSTERED if way == "bar" else XL_CHART_TYPE.COLUMN_STACKED if stacked else XL_CHART_TYPE.COLUMN_CLUSTERED
    gf = shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), data)
    gf.name = ("Waterfall " if ex["kind"] == "bridge" else "") + name
    ch = gf.chart
    ch.has_legend = ch.has_title = False
    _text(ch.font, look)
    _move_lines(ch, [i for i, s in enumerate(series) if s["role"] in ("line", "words")])
    lo, hi = _bounds(series)
    va, ca = ch.value_axis, ch.category_axis
    va.has_major_gridlines = va.has_minor_gridlines = False
    va.visible = False
    va.minimum_scale, va.maximum_scale = lo, hi
    ca.has_major_gridlines = False
    ca.major_tick_mark = ca.minor_tick_mark = XL_TICK_MARK.NONE
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    _ink(ca.format.line.color, look["quiet"])
    ca.format.line.width = Pt(0.75)
    plot = ch.plots[0]
    line = next((s for s in series if s["role"] == "line"), None)
    side = _side(series, size) / w
    if way == "bar":
        ca.reverse_order = True
        left = min(0.42 * w, max(_wide(c, size) for c in cats) + 0.15) / w
        _area(ch, left, 0.01, 0.98 - left - (_wide(show(ex, max(series[0]["values"], key=abs)), size) + 0.05) / w, 0.98)
        plot.gap_width = 45
        size_c = size
    else:
        slot = w * (0.99 - side) / n
        size_c = cat_size(cats, slot, size)
        lines = max(_wrapped(c, slot * 0.94, size_c) for c in cats)
        foot = (lines * size_c * 1.22 / 72 + 0.1) / h
        _area(ch, 0.005, 0.01, 0.99 - side, max(0.3, 0.985 - foot))
        plot.gap_width = 40 if n > 7 else 55 if n > 3 else 90
        if stacked:
            plot.overlap = 100
    _text(ca.tick_labels.font, look, size=size_c)
    ca._element.find(f"{qn('c:txPr')}/{qn('a:bodyPr')}").set("rot", "0")      # never on their side
    turned = bool(look.get("rtl")) and way == "column" and ex["kind"] in ("support", "cases")      # read from the right; time runs on
    if turned:
        ca.reverse_order = True
    tall = h * 0.7
    # the width of a column's own figure decides its size
    slot_w = w * (0.99 - side) / n if way != "bar" else w
    lab = max(10, min(size, int(size * slot_w * 0.98 / max(0.05, max(_wide(show(ex, v), size) for s in series if s["role"] == "bar" for v in s["values"])))))
    by_name = {s.name: s for p in ch.plots for s in p.series}
    for s in series:
        se = by_name[s["name"]]
        if s["role"] == "clear":
            _fill(se.format.fill, None)
            se.format.line.fill.background()
        elif s["role"] == "bar":
            se.invert_if_negative = False
            _fill(se.format.fill, look["main"])
            for i, c in enumerate(s["colours"]):
                _fill(se.points[i].format.fill, c)
            if s.get("own") or way == "bar":
                dl = se.data_labels
                dl.show_value, dl.number_format, dl.number_format_is_linked = True, fmt, False
                dl.position = POS.OUTSIDE_END
                _text(dl.font, look, bold=True, size=lab)
                dl._element.find(qn("c:txPr")).find(qn("a:bodyPr")).set("wrap", "none")
                limits = line["values"] if line else [None] * n
                band = lab * 1.35 / 72 / tall * (hi - lo)
                under = [i for i, (v, lim) in enumerate(zip(s["values"], limits)) if None not in (v, lim) and 0 <= v < lim]
                close = [i for i in under if limits[i] < s["values"][i] + band * 1.1]      # their figure would stand on the line
                need = max((_wide(show(ex, s["values"][i]), lab) for i in close), default=0)
                if need and way != "bar" and need >= slot_w * 100 / (100 + plot.gap_width) * 0.94:      # wider columns, so that it goes inside
                    plot.gap_width = max(25, min(plot.gap_width, int(slot_w * 94 / need) - 101))
                fits = {i for i in under if s["values"][i] - lo > band * 1.2 and _wide(show(ex, s["values"][i]), lab) < slot_w * 100 / (100 + plot.gap_width) * 0.94}
                for i in under if close and fits.issuperset(under) else close:              # inside its column, with the others under the line where all have room
                    _place(se.points[i], fmt, POS.INSIDE_END if i in fits else POS.OUTSIDE_END, look, lab, "ground" if i in fits else "text", i not in fits)
        elif s["role"] == "words":
            se.format.line.fill.background()
            _no_marker(se)
            for i, t in enumerate(s["labels"]):
                _label(se.points[i], t, POS.ABOVE, look, lab, "text")
        else:
            level = len({v for v in s["values"]}) == 1
            f = se.format.line
            _ink(f.color, look["line"])
            f.width, f.dash_style = Pt(1.5), MSO_LINE.DASH
            _no_marker(se)
            last = max(i for i, v in enumerate(s["values"]) if v is not None)
            if turned:
                last = min(i for i, v in enumerate(s["values"]) if v is not None)
            _label(se.points[last], "\n".join(_split(s["name"], show(ex, s["values"][last]))), POS.RIGHT, look, size, "line")
            if level:
                _reach(se._element)
                f.fill.background()                         # the drawn line is the longer one
                push = etree.Element(qn("c:layout"))         # its name clears the last column's edge
                man = etree.SubElement(push, qn("c:manualLayout"))
                etree.SubElement(man, qn("c:x")).set("val", f"{(slot_w / 2) / w:.4f}")
                etree.SubElement(man, qn("c:y")).set("val", "0")
                d = se._element.find(f"{qn('c:dLbls')}/{qn('c:dLbl')}")
                d.find(qn("c:idx")).addnext(push)
            _no_leader(se)
    return gf


def _split(name: str, value: str = "") -> list[str]:
    """The name of a line on short lines beside the chart, its figure last."""
    out, at = [], ""
    for word in name.split():
        if at and len(at) + len(word) > 12:
            out, at = out + [at], word
        else:
            at = f"{at} {word}".strip()
    out += [at] if at else []
    return out + ([value] if value and not re.search(re.escape(value), name) else [])


def _no_leader(se) -> None:
    """No thin line from a label to the point it was moved from."""
    box = se._element.find(qn("c:dLbls"))
    ns = "http://schemas.microsoft.com/office/drawing/2012/chart"
    ext = etree.SubElement(etree.SubElement(box, qn("c:extLst")), qn("c:ext"), nsmap={"c15": ns})
    ext.set("uri", "{CE6537A1-D6FC-4f65-9D91-7224C49458BB}")
    etree.SubElement(ext, f"{{{ns}}}showLeaderLines").set("val", "0")


def _no_marker(se) -> None:
    for el in se._element.findall(qn("c:marker")):
        se._element.remove(el)
    m = etree.Element(qn("c:marker"))
    etree.SubElement(m, qn("c:symbol")).set("val", "none")
    sp = se._element.find(qn("c:spPr"))
    (sp if sp is not None else se._element.find(qn("c:tx"))).addnext(m)


def _place(point, fmt: str, pos, look, size, colour, over=False) -> None:
    """One column's own figure, somewhere else than the others: still the figure, so it follows the data when that is changed."""
    dl = point.data_label
    _text(dl.font, look, colour, True, size)
    dl.position = pos
    el = dl._get_or_add_dLbl()
    ink = el.find(qn("c:txPr"))
    ink.find(qn("a:bodyPr")).set("wrap", "none")
    num = etree.Element(qn("c:numFmt"))
    num.set("formatCode", fmt)
    num.set("sourceLinked", "0")
    ink.addprevious(num)
    if over:
        ink.addprevious(_behind(look))


def _behind(look):
    """The page's own ground behind a figure that stands on a line."""
    sp, plain = etree.Element(qn("c:spPr")), isinstance(look.get("ground"), str)
    etree.SubElement(etree.SubElement(sp, qn("a:solidFill")), qn("a:srgbClr" if plain else "a:schemeClr")).set("val", look["ground"] if plain else "bg1")
    return sp


def _label(point, words: str, pos, look, size, colour, over=False) -> None:
    """over: the figure stands on a line, so it gets the page's own ground behind it."""
    dl = point.data_label
    tf = dl.text_frame
    tf.text = words
    for p in tf.paragraphs:
        for r in p.runs:
            _text(r.font, look, colour, True, size)
    dl.position = pos
    el = dl._get_or_add_dLbl()
    tf._txBody.find(qn("a:bodyPr")).set("wrap", "none")     # its lines are broken here, not by the program that opens it
    if over:
        next(el.iterchildren(qn("c:tx"))).addnext(_behind(look))


def chart_parts(ex: dict, w: float, h: float, look: dict) -> tuple[bytes, bytes]:
    """(the chart's xml, its workbook) for a Word file: drawn as on a slide, on a slide nobody keeps."""
    from pptx import Presentation
    prs = Presentation()
    part = chart(prs.slides.add_slide(prs.slide_layouts[6]).shapes, ex, 0, 0, w, h, look).chart.part
    space = part._element                                  # Word frames a chart that says nothing about its edge
    if space.find(qn("c:spPr")) is None:
        sp = etree.Element(qn("c:spPr"))
        etree.SubElement(sp, qn("a:noFill"))
        etree.SubElement(etree.SubElement(sp, qn("a:ln")), qn("a:noFill"))
        space.find(qn("c:chart")).addnext(sp)
    return etree.tostring(part._element, xml_declaration=True, encoding="UTF-8", standalone=True), part.chart_workbook.xlsx_part.blob
