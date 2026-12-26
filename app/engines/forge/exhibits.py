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

A value is a number, with the unit of all of them in "in" ("\u20acm", "%", "x"), a figure of the workbook ({"n", "unit", "places"}), or words that hold
one figure and can be read for certain (amount.py).

    settle(ex)            the exhibit with its figures read and changed into one unit and one scale, whatever wrote it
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

from engines.sheets import units as U

from . import amount as A
from .common import is_rtl

CHARTS = ("support", "cases", "path", "bridge", "peers")
KINDS = CHARTS + ("flow", "grid", "table")
RED = "C0392B"                                          # the one fixed colour: bad news (meaning.RED)

# what a colour is for -> a theme slot on a slide, a hex value in Word (doc_look)
SLIDE_LOOK = {"main": TC.ACCENT_1, "dark": TC.TEXT_2, "quiet": TC.ACCENT_5, "bad": RED, "line": TC.TEXT_1, "text": TC.TEXT_1,
              "muted": TC.ACCENT_6, "ground": TC.BACKGROUND_1, "size": 12, "font": None}

def number(v) -> tuple[float | None, str, int]:
    """(value, its unit, decimals) of a figure as somebody wrote it: 1.31, "1.31x", "(4.2)", "\u20ac12.5m"."""
    a = A.read(v)
    return a.n, a.unit, a.places


def text(v) -> str:
    return " ".join(str("" if v is None else v).split())


def _point(p) -> dict:
    p = p if isinstance(p, dict) else {"label": "", "value": p}
    return dict(p, label=text(p.get("label") or p.get("name")))


def _unit(ex: dict) -> str:
    """The unit an exhibit gives for all its figures: in "in", else in the line under its head."""
    return A.unit_of(ex["in"]) or text(ex["in"]) if text(ex.get("in")) else A.unit_of(ex.get("unit"))


def settle(ex: dict) -> dict:
    """The exhibit with every figure read, all of them in one unit and with one number of decimals. "asks" holds what could not be read for
    certain; nothing is drawn then. The original is not changed."""
    ex = copy.deepcopy(ex) if isinstance(ex, dict) else {}
    if "decimals" in ex:                                   # settled already
        return ex
    ex["kind"] = text(ex.get("kind")).lower()
    for k in ("head", "unit", "source"):
        ex[k] = text(ex.get(k))
    ex["lang"] = text(ex.get("lang")) or ("ar" if A.lang() in ("", "en") and is_rtl(ex["head"]) else A.lang())       # an Arabic heading is no English page
    if ex["kind"] == "grid":
        _grid_in_one_unit(ex)
    if ex["kind"] not in CHARTS:
        return ex
    for k in ("rows", "steps"):
        ex[k] = [_point(r) for r in ex.get(k) or [] if r not in (None, "")] if isinstance(ex.get(k), list) else []
    for k in ("start", "end", "line"):
        ex[k] = _point(ex[k]) if ex.get(k) not in (None, "", {}) else None
    was = A.LANG.set(ex["lang"])
    try:
        _figures_in_one_unit(ex)
    finally:
        A.LANG.reset(was)
    return ex


def _figures_in_one_unit(ex: dict) -> None:
    said, slots, got = _unit(ex), [], []
    for p in [*ex["rows"], *ex["steps"], *(p for p in (ex["start"], ex["end"], ex["line"]) if p)]:
        own = A.unit_of(p["in"]) or text(p["in"]) if text(p.get("in")) else ""
        at = [(p, k) for k in ("value", "low", "high") if p.get(k) is not None]
        if isinstance(p.get("each"), list):
            at += [(p["each"], i) for i in range(len(p["each"]))]
        for holder, k in at:
            a = A.read(holder[k])
            slots.append((holder, k))
            got.append(a._replace(unit=a.unit or own))
    asks = list(dict.fromkeys(a.why or f"every row has a label and a figure, and \"{text(h[k])[:40]}\" is words" for (h, k), a in zip(slots, got) if a.why or a.n is None and text(h[k])))
    unit, places, vals = "", 0, [None] * len(got)
    if not asks:
        unit, places, vals, why = A.one_scale(got, said)
        asks = [why] if why else []
    for (holder, k), v in zip(slots, vals if not asks else [None] * len(got)):
        holder[k] = None if v is None else round(v, 10)
    line = A.unit_of(ex["unit"])
    ex["asks"], ex["in"] = asks, unit
    ex["decimals"] = ex["places"] if isinstance(ex.get("places"), int) else places
    ex["mark_unit"] = unit if unit in ("%", "x", "bps") or U.money(unit) and unit != line else ""
    if unit and not ex["mark_unit"] and unit != line and unit.lower() not in ex["unit"].lower():
        asks.append(f"say in its unit line what its figures count in ({unit})")
    chances = [A.read(p.get("chance")) for p in ex["rows"]]
    if any(c.n is not None for c in chances):
        whole = any(c.unit == "%" for c in chances) or sum(c.n or 0 for c in chances) > 1.01      # 0.45 and 45 are the same probability
        for p, c in zip(ex["rows"], chances):
            if c.n is not None:
                p["chance"] = round(c.n * (1 if whole else 100), 6)
            elif text(p.get("chance")):
                p["chance"] = None


def _grid_in_one_unit(ex: dict) -> None:
    h, cells = ex.get("hurdle"), ex.get("cells")
    if not isinstance(cells, list) or not all(isinstance(r, list) for r in cells):
        return
    lim = h.get("value") if isinstance(h, dict) else h
    was = A.LANG.set(ex["lang"])
    try:
        said = [*(v for r in cells for v in r), lim]
        got = [A.read(v) for v in said]
    finally:
        A.LANG.reset(was)
    asks = list(dict.fromkeys(a.why or f"every cell of a grid is a figure, and \"{text(v)[:40]}\" is words" for v, a in zip(said, got) if a.why or a.n is None and text(v)))
    unit, places, vals, why = A.one_scale(got, _unit(ex)) if not asks else ("", 0, [None] * len(got), "")
    ex["asks"] = asks or ([why] if why else [])
    vals = iter(vals if not ex["asks"] else [None] * len(got))
    ex["cells"] = [[None if (v := next(vals)) is None else round(v, 10) for _ in r] for r in cells]
    if lim not in (None, ""):
        ex["hurdle"] = dict(h if isinstance(h, dict) else {"label": ""}, value=next(vals))
    ex["in"], ex["decimals"] = unit, ex["places"] if isinstance(ex.get("places"), int) else places
    ex["mark_unit"] = unit if unit in ("%", "x", "bps") or U.money(unit) and unit != A.unit_of(ex["unit"]) else ""


def cell(v, lang: str = "") -> str:
    """What stands in a cell of a table: words as they are, a number as the page's language writes it, a year as a year."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return text(v)
    return str(int(v)) if float(v).is_integer() and 1900 <= v <= 2100 else A.say(v, A.read(v).places, "", lang)


_SIGNS = (lambda first, rest: first + rest, lambda first, rest: first - rest, lambda first, rest: rest - first)


def _off(lines: list[list], least: int) -> bool:
    """Do these lines of (figure, decimals, unit) hold a sum that is out by the last digit in one of them? The same place has to be the sum of the
    same places before it in every line, within what rounding allows; a sum that is wrong, or none at all, is no matter of rounding."""
    n = min((len(ln) for ln in lines), default=0)
    for end in range(2, n):
        best = None
        for start in range(end - 1):
            gaps, big = [], 0
            for ln in lines:
                part = ln[start:end + 1]
                if None in part or len({u for _v, _d, u in part if u}) > 1:
                    continue
                unit, dec = 10.0 ** -max(d for _v, d, _u in part), max(d for _v, d, _u in part)
                first, *mid, last = [v for v, _d, _u in part]
                gap = min(abs(round(sign(first, sum(mid)) - last, dec + 3)) for sign in _SIGNS)
                gaps.append(gap / unit if gap <= unit * (len(part) / 2 + 0.01) else None)
                big += max(abs(first), abs(last)) > 10 * unit
            if len(gaps) >= least and None not in gaps and big >= 2:
                best = min(sum(gaps), best if best is not None else 1e9)
        if best and best > 0.5:
            return True
    return False


def rounded(ex: dict) -> bool:
    """A table or a bridge whose shown figures miss their own sum by the last digit, because each was rounded by itself."""
    def fig(v):
        a = A.read(v)
        return None if a.n is None else (a.n, a.places, a.unit)
    if ex.get("kind") == "bridge":
        ex = settle(ex)
        got = [p.get("value") for p in [ex["start"], *ex["steps"], ex["end"]] if p]
        if len(got) < 3 or None in got:
            return False
        got = [round(v, ex["decimals"]) for v in got]
        return 0.5 < abs(got[0] + sum(got[1:-1]) - got[-1]) * 10 ** ex["decimals"] <= len(got) / 2 + 0.01
    if ex.get("kind") != "table":
        return False
    rows = [[fig(c) for c in list(r)[1:]] for r in ex.get("rows") or [] if isinstance(r, (list, tuple)) and len(r) > 1]
    if len(rows) < 2:
        return False
    wide = max(map(len, rows))
    rows = [r + [None] * (wide - len(r)) for r in rows]
    return _off([list(c) for c in zip(*rows)], 2) or _off(rows, 3)


def period(label) -> bool:
    """A label that names a period: 2027, FY27E, Q3 26, March."""
    t = text(label)
    return bool(U.period(t) or not any(c.isdigit() for c in U.western(t)) and U.period(f"{t} 2027"))


def _shape(label: str) -> str:
    return re.sub(r"\d+", "0", U.western(text(label)))


def _periods(rows: list[dict]) -> list[bool]:
    """Which rows of a path are periods. "W1" to "W13" are, by running on; so is where a path starts: "At close", "Today"."""
    labels = [p["label"] for p in rows]
    runs = [sum(_shape(o) == _shape(t) for o in labels) >= 3 and any(c.isdigit() for c in t) for t in labels]
    out = [period(t) or r for t, r in zip(labels, runs)]
    if len(out) > 2 and not out[0] and all(out[1:3]):
        rest = [p["value"] for p in rows[1:] if p.get("value") is not None]
        v = rows[0].get("value")
        out[0] = v is None or not rest or not any(abs(v - s) < 1e-9 + 1e-3 * abs(s) for s in (sum(rest), sum(rest) / len(rest)))
    return out


def head_words(ex: dict) -> int:
    return len(re.findall(r"\w[\w'\u2019.,%-]*", ex.get("head") or ""))


def faults(ex: dict) -> list[str]:
    """Why this exhibit does not show an argument, or would mislead. For its writer, in plain words."""
    ex = settle(ex) if (ex or {}).get("kind") in CHARTS + ("grid",) else ex or {}
    kind, out = ex.get("kind"), []
    if kind not in KINDS:
        return [f"its kind is \"{kind}\"; use one of {', '.join(KINDS)}"]
    if ex.get("asks"):                                     # what cannot be read for certain comes first: the rest rests on it
        return list(ex["asks"])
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
        elif any(v is None or not isinstance(v, (int, float)) for r in settle(ex)["cells"] for v in r):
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
    times = _periods(pts) if kind == "path" else [period(p["label"]) for p in pts]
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
    chances = [p.get("chance") for p in pts if p.get("chance") not in (None, "")]
    if chances and len(chances) != len(pts):
        out.append("give a probability for every case or for none")
    elif chances and abs(sum(chances) - 100) > 0.6:
        out.append(f"the probabilities add up to {sum(chances):.0f}%, not 100%")
    if len(pts) > {"path": 36, "support": 7, "cases": 7, "peers": 10}[kind]:
        out.append("too many rows to read: keep the ones the decision turns on")
    return out


def show(ex: dict, v: float, plus: bool = False, bare: bool = False) -> str:
    """A value as the exhibit writes it, in the language of its page."""
    return A.say(v, ex.get("decimals", 0), "" if bare else ex.get("mark_unit") or "", ex.get("lang") or "", plus)


def figures(ex: dict) -> list[float]:
    """Every value the exhibit holds."""
    ex = settle(ex)
    out: list[float] = []
    if ex["kind"] in CHARTS:
        for p in ex["rows"] + ex["steps"] + [p for p in (ex["start"], ex["end"], ex["line"]) if p]:
            out += [p[k] for k in ("value", "low", "high") if p.get(k) is not None] + [v for v in p.get("each") or [] if v is not None]
    elif ex["kind"] == "grid":
        out += [v for r in ex.get("cells") or [] for v in r if isinstance(v, (int, float))]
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


def _on(fill, look) -> str:
    """The ink that is read on a column of this colour. on_bad: the red is the same on every template, so a dark page keeps its light ink there."""
    return "text" if fill == look["quiet"] else "on_bad" if fill == look["bad"] and "on_bad" in look else "ground"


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
        elif v < 0 and not _below(ex):                     # a fall in costs is no bad news
            out.append(look["bad"])
        elif mark:
            out.append(look["main"] if p["label"].lower() == mark else look["quiet"])
        else:
            out.append(look["main"])
    if ex["kind"] == "cases" and _below(ex) and not mark and all(lim is None for lim in limits) and max(vals) > max(0, min(vals)):      # losses side by side: the worst one is the news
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
        # on a page read from the right some programs draw the plus behind its figure ("1.3+"): a rise stands there without a sign, a fall keeps its minus
        words = [show(ex, v, plus=0 < i < len(vals) - 1 and ex.get("lang") != "ar") for i, v in enumerate(vals)]
        return [p["label"] for p in pts], [{"name": "\u200b", "values": clear, "role": "clear"},
                                            {"name": ex["unit"] or ex["head"], "values": bars, "role": "bar", "colours": inks, "totals": True},
                                            {"name": "\u200b\u200b", "values": tops, "role": "words", "labels": words}], "column"
    cats = []
    for p in ex["rows"]:
        c = p.get("chance")
        cats.append(p["label"] + (f"\n({A.say(c, 1 if c % 1 else 0, '%', ex.get('lang') or '')})" if isinstance(c, (int, float)) else ""))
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
        words = [show(ex, h) if p.get("low") is None else f"{show(ex, lo, bare=not A.parts(ex.get('mark_unit') or '', ex.get('lang') or '')[0])}\u2013{show(ex, h)}" for p, lo, h in zip(ex["rows"], lows, highs)]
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
    from .common import ARABIC, font_file, text_width_in
    from .render import METRIC, _font
    return text_width_in(t, size, font_file(FACE.get(), True, False, METRIC)[0] if FACE.get() else _font("body", True)) * (1.18 if ARABIC.search(t) else 1.03)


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
    return [c.split("\n")[0] for c in cats if _wrapped(c, slot * _every(cats, slot, size) * 0.97, size) > most]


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
    fmt = A.number_format(ex["decimals"], ex["mark_unit"], ex.get("lang") or "")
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
        lines = max(_wrapped(c, slot * _every(cats, slot, size_c) * 0.94, size_c) for c in cats)
        foot = (lines * size_c * 1.22 / 72 + 0.1) / h
        _area(ch, 0.005, 0.01, 0.99 - side, max(0.3, 0.985 - foot))
        plot.gap_width = max(40 if n > 7 else 55 if n > 3 else 90, min(400, int(100 * (slot / 1.15 - 1))))       # a few columns on a wide place stay columns
        if stacked:
            plot.overlap = 100
        step = _every(cats, slot, size_c)
        if step > 1:                                       # two years of months: every third is named, all are drawn
            skip = etree.Element(qn("c:tickLblSkip"))
            skip.set("val", str(step))
            ca._element.find(qn("c:lblOffset")).addnext(skip)
    _text(ca.tick_labels.font, look, size=size_c)
    ca._element.find(f"{qn('c:txPr')}/{qn('a:bodyPr')}").set("rot", "0")      # never on their side
    turned = bool(look.get("rtl")) and way == "column" and ex["kind"] in ("support", "cases")      # read from the right; time runs on
    if turned:
        ca.reverse_order = True
    tall = h * 0.7
    # the width of a column's own figure decides its size
    slot_w = w * (0.99 - side) / n if way != "bar" else w
    own_size = int(size * slot_w * 0.98 / max(0.05, max(_wide(show(ex, v), size) for s in series if s["role"] == "bar" for v in s["values"])))
    lab = max(10, min(size, own_size))
    # too many to write a figure over each: they would not fit, or run into one another like "4.0x4.0x4.1x"
    few = _worth_saying(ex, slot_w, lab) if ex["kind"] == "path" and (own_size < 10 or n > 12 and own_size < 13) else None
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
            if few is not None:
                for i in few:
                    _place(se.points[i], fmt, POS.OUTSIDE_END, look, lab, "text")
                    _lift(se.points[i], s["values"][i], line["values"][i] if line else None, lo, hi, lab, h)
            elif s.get("own") or way == "bar":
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
                fits = {i for i in under if s["values"][i] - max(lo, 0) > band * 1.3 and _wide(show(ex, s["values"][i]), lab) < slot_w * 100 / (100 + plot.gap_width) * 0.94}
                inside = bool(close) and fits.issuperset(under)
                for i in under if inside else close:       # inside its column where all have room, else over the line, never on it
                    _place(se.points[i], fmt, POS.INSIDE_END if inside else POS.OUTSIDE_END, look, lab, _on(s["colours"][i], look) if inside else "text")
                    if not inside:
                        _lift(se.points[i], s["values"][i], limits[i], lo, hi, lab, h)
            if few is not None or s.get("own") or way == "bar":
                _no_leader(se)
        elif s["role"] == "words":
            se.format.line.fill.background()
            _no_marker(se)
            low = next((c["values"] for c in series if c["role"] == "clear"), [None] * n)
            limits = line["values"] if line else [None] * n
            band = lab * 1.35 / 72 / tall * (hi - lo)
            crossed = [i for i, (v, lim) in enumerate(zip(s["values"], limits)) if None not in (v, lim) and v < lim < v + band * 1.1]
            room = slot_w * 100 / (100 + plot.gap_width) * 0.94
            inside = bool(crossed) and all(b is not None and v - b > band * 1.3 and _wide(t, lab) < room and not (lim is not None and v - band * 1.2 < lim <= v)
                                           for v, b, t, lim in zip(s["values"], low, s["labels"], limits))
            inks = next((c["colours"] for c in series if c["role"] == "bar"), [])
            for i, t in enumerate(s["labels"]):            # inside every range where all have room, else over the line, never on it
                _label(se.points[i], t, POS.BELOW if inside else POS.ABOVE, look, lab, _on(inks[i], look) if inside else "text")
                if i in crossed and not inside:
                    _lift(se.points[i], s["values"][i], limits[i], lo, hi, lab, h)
            _no_leader(se)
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


def _every(cats: list[str], slot: float, size: float) -> int:
    """Every how many columns a name stands under one: each, unless its longest word is wider than the column."""
    word = max([_wide(w, size) for c in cats for w in c.split()] or [0])
    return 1 if len(cats) < 8 or word <= slot * 0.98 else next((k for k in (2, 3, 4, 6, 12) if word <= slot * k * 0.9), 12)


def _worth_saying(ex: dict, slot: float, size: float) -> list[int]:
    """Of a path too long to write a figure over each column: the worst, where the limit is first missed, the last, the first and the best."""
    vals = [p["value"] for p in ex["rows"]]
    line = ex.get("line") or {}
    limits = line.get("each") or [line.get("value")] * len(vals)
    miss = [i for i, (v, lim) in enumerate(zip(vals, limits)) if lim is not None and (v > lim if _below(ex) else v < lim)]
    low, high = vals.index(min(vals)), vals.index(max(vals))
    out: list[int] = []
    for i in [high if _below(ex) else low, *miss[:1], len(vals) - 1, 0, low if _below(ex) else high]:
        if all(abs(i - j) * slot > _wide(show(ex, vals[i]), size) * 1.1 for j in out):
            out.append(i)
    return sorted(out)


def _lift(point, v, lim, lo: float, hi: float, size: float, h: float) -> None:
    """A figure that would stand on the line goes over it, still above its own column."""
    band = size * 1.35 / 72 / (h * 0.7) * (hi - lo)
    if None in (v, lim) or not v < lim < v + band * 1.1:
        return
    d = point.data_label._get_or_add_dLbl()
    lay = etree.Element(qn("c:layout"))
    man = etree.SubElement(lay, qn("c:manualLayout"))
    etree.SubElement(man, qn("c:x")).set("val", "0")
    etree.SubElement(man, qn("c:y")).set("val", f"{-((lim - v) / (hi - lo) * 0.78 + 0.012):.4f}")
    for old in d.findall(qn("c:layout")):
        d.remove(old)
    d.find(qn("c:idx")).addnext(lay)


def _place(point, fmt: str, pos, look, size, colour) -> None:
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


def _label(point, words: str, pos, look, size, colour) -> None:
    dl = point.data_label
    tf = dl.text_frame
    tf.text = words
    for p in tf.paragraphs:
        for r in p.runs:
            _text(r.font, look, colour, True, size)
    dl.position = pos
    tf._txBody.find(qn("a:bodyPr")).set("wrap", "none")     # its lines are broken here, not by the program that opens it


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
