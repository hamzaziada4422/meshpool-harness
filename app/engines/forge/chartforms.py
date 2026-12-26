"""Chart forms and the think-cell annotation grammar, drawn natively (python-pptx charts, preset shapes, theme slots).

render._chart hands every chart kind it does not draw itself to `draw()` here:

- 100% stacked column and bar (native *_STACKED_100): each segment labelled with its share of the column, the
  absolute total above the column.
- stacked column and bar with two or more series: segment values inside, the stack total above.
- area, stacked area, 100% area (native AREA_*), labelled at the first and the last period.
- doughnut (hole 65) and pie: one series, at most six slices, each slice's share in it, a legend under it.
- tornado: two mirrored bar charts on one scale, the category names in the centre column.
- combo: columns plus a line on a secondary axis (a c:lineChart injected into the column chart's plot area).
- marimekko: native rectangles, column widths from the column totals (or `x`), white separators, segment labels only
  where they fit, column totals, a % or unit axis, an optional weighted average line.
- scatter: the bubble chart's label solver with equal, small markers.

The annotation grammar (column, clustered column, stacked column, line; totals, deltas and value lines on bars too):
  "totals": stack totals above the columns (on by default for stacked charts of two or more series);
  "cagr": true, {"from", "to", "series", "style": "elbow" | "arrow", "decimals"} or a list of them; "arrow" is
      think-cell's straight 2.25 pt arrow with a white ellipse pill "+8% p.a." on its midpoint (0 decimals);
  "deltas": [{"from", "to", "series", "format": "pct" | "abs" | "multiple", "implied": dashed, "label"}];
  "level_delta": {"from", "to", "series"}: dashed level lines and a vertical arrow outside the bars;
  "value_line": {"value", "label"} (and "target" on stacked or clustered charts): a dashed accent line with a marker;
  "brackets": [{"from", "to", "label"}]: a sum bracket over a run of columns with the run's total;
  "callout": {"text", "category"}: the "so what" in a white box with an accent outline, placed in clear space inside
      the plot (found by scanning for a spot that touches no bar, label, arrow or line), else above everything the
      plot carries; a leader line runs to the category when that path is free.
Every derived number (CAGR, difference, share, total, sum) is computed from the chart's own data; the text is tracked
with the chart's provenance so validate_pptx traces it (P13) and finds it among the derived numbers (P14).

Measured think-cell conventions (design targets only; nothing copied): CAGR arrow 2.25 pt from 0.146 in above the
first value label to 0.146 in above the last, ellipse pill 0.33 in high with a 0.75 pt outline, width text + 0.3 in;
difference arrows 1.0 pt, the run above the higher label, legs ending 0.04 in above the labels they point at;
level lines 0.5 pt dashed with a 2.25 pt arrow outside the bars; value line 0.75 pt long dash; stacked gap 80 and
overlap 100; labels 14 pt when the bars are wide enough (style "focus"). The difference run sits 0.27 in above the
higher label (think-cell 0.21) so its pill keeps visual_check.BRACKET_CLEAR (0.1 in) from every value label.

Styles: "classic" (the default, as before: navy first series, accent second) or "focus" (one accent1 focus series,
the context in grey accent6 and pale accent5, 14 pt labels where they fit, CAGR as the straight arrow).
"""
from __future__ import annotations

import contextvars
import math
import re

from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.dml import MSO_LINE, MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from . import meaning as MG
from . import quantity
from . import render as R
from .chart_auto import growth_years
from .common import is_rtl, label_year, positive_axis_ids
from .label_decimals import asked, counted, whole_format

# ------------------------------------------------------------------ kinds
CHART_KINDS = ("bar", "column", "stacked_column", "stacked_bar", "pct_stacked_column", "pct_stacked_bar", "line",
               "area", "stacked_area", "pct_stacked_area", "combo", "waterfall", "marimekko", "scatter", "bubble",
               "tornado", "pie", "doughnut")
EXTRA_KINDS = ("diverging_bar", "histogram", "dot_plot", "box_summary")    # chartextra.py
INTERNAL_KINDS = ("range", "stats")                         # football field, stat stack: drawn by render itself
NOT_CHARTS = {"gantt": "the gantt archetype or a gantt part",
              "harvey_balls": "a harvey part in a grid slide",
              "matrix_2x2": "a matrix2x2 part in a grid slide (or the matrix_3x3 archetype)"}
NATIVE = {"bar": XL_CHART_TYPE.BAR_CLUSTERED, "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
          "stacked_column": XL_CHART_TYPE.COLUMN_STACKED, "stacked_bar": XL_CHART_TYPE.BAR_STACKED,
          "pct_stacked_column": XL_CHART_TYPE.COLUMN_STACKED_100, "pct_stacked_bar": XL_CHART_TYPE.BAR_STACKED_100,
          "line": XL_CHART_TYPE.LINE_MARKERS, "area": XL_CHART_TYPE.AREA,
          "stacked_area": XL_CHART_TYPE.AREA_STACKED, "pct_stacked_area": XL_CHART_TYPE.AREA_STACKED_100}
HORIZONTAL = ("bar", "stacked_bar", "pct_stacked_bar")
STACKED = ("stacked_column", "stacked_bar", "pct_stacked_column", "pct_stacked_bar")
PCT = ("pct_stacked_column", "pct_stacked_bar", "pct_stacked_area")
AREAS = ("area", "stacked_area", "pct_stacked_area")
SLICES_MAX = 6
# the texts that this engine works out from the bars and writes on a chart itself: no figure of the person's
WORKED_OUT = ("ov_CagrLabel", "ov_SegCagr", "ov_DeltaLabel", "ov_LevelLabel", "ov_BracketLabel", "ov_StackTotal", "ov_ValueLabelOwn")
GRAMMAR = ("deltas", "level_delta", "value_line", "brackets", "totals", "callout")

# ------------------------------------------------------------------ think-cell measures (inches, points)
PILL_H = 0.33              # ellipse label height
PILL_PAD = 0.3             # ellipse label width past its text
CAGR_PT = 2.25             # CAGR arrow and level-difference arrow weight
DIFF_PT = 1.0              # difference arrow weight
CAGR_ABOVE = 0.146         # the CAGR arrow starts and ends this far above the value labels
RUN_ABOVE = 0.30           # a difference run sits this far above the highest label it spans (think-cell 0.21)
END_STEP = 0.13            # arrows that end on one label sit side by side, this far apart
BESIDE_H = 2.7             # a stacked chart lower than this names its series beside the last stack, not in a legend
LEG_CLEAR = 0.12           # a leg (and its head) ends this far above the label it points at: think-cell uses 0.04,
# but a review here read a head 0.08 in over the label as touching it (visual_check keeps heads 0.1 in away)
LABEL_CLEAR = 0.10         # a pill or a label keeps this far from any value label (visual_check.BRACKET_CLEAR)
LEVEL_PT = 0.5             # level lines (dashed)
VALUE_PT = 0.75            # value line (long dash)
DASH_KEY = 0.95            # inches a dashed line's sample takes in a legend, its gaps included
STACK_GAP = 80             # gap width of stacked columns and bars (think-cell's most common setting)

CLASSIC = [TC.TEXT_2, TC.ACCENT_1, TC.ACCENT_5, TC.ACCENT_4]
FOCUS = [TC.ACCENT_1, TC.ACCENT_6, TC.ACCENT_5, TC.BACKGROUND_2]
SLICE = [TC.ACCENT_1, TC.ACCENT_6, TC.ACCENT_5, TC.TEXT_2, TC.ACCENT_4, TC.ACCENT_2]
DARK = {TC.TEXT_1, TC.TEXT_2, TC.ACCENT_1, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_6}   # white text reads on these
PREFIX = contextvars.ContextVar("chart_prefix", default="")      # "$" in "$210.4m" (a company template shows the unit on the label)
STYLE = {"name": None}     # deck default chart style (or FORGE_CHART_STYLE=focus); None: "classic"


def style_of(c: dict) -> str:
    import os
    s = str(c.get("style") or STYLE["name"] or os.environ.get("FORGE_CHART_STYLE") or "classic").strip().lower()
    return "focus" if s in ("focus", "think-cell", "thinkcell", "tc") else "classic"


def palette(c: dict) -> list:
    if c.get("_palette"):                                  # a company template's own accent order (strict.py)
        return c["_palette"]
    return FOCUS if style_of(c) == "focus" else CLASSIC


THEME = contextvars.ContextVar("chart_theme", default=None)    # the deck's slot -> hex, set per slide by the renderer


def ink(fill) -> object:
    """Label colour on a fill: white or the text colour, whichever stands out more on the deck's own colour for that
    slot (a company's mid-tone slot is dark in the stock palette and not in theirs); the stock slots when the theme
    is not known."""
    th = THEME.get()
    if isinstance(fill, str):                             # one of the fixed status colours (meaning.py)
        from .component import _ratio
        lt, dk = (th or {}).get("lt1", "FFFFFF"), (th or {}).get("dk1", "0A1A2F")
        return TC.BACKGROUND_1 if _ratio(lt, fill) >= _ratio(dk, fill) else TC.TEXT_1
    if th:
        try:
            slot = {TC.TEXT_1: "dk1", TC.TEXT_2: "dk2", TC.BACKGROUND_1: "lt1", TC.BACKGROUND_2: "lt2"}.get(fill) \
                or f"accent{fill.name.rsplit('_', 1)[1]}"
            from .component import _ratio
            f = th[slot]
            return TC.BACKGROUND_1 if _ratio(th["lt1"], f) >= _ratio(th["dk1"], f) else TC.TEXT_1
        except (KeyError, AttributeError, ValueError, IndexError):
            pass
    return TC.BACKGROUND_1 if fill in DARK else TC.TEXT_1


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def kind_problems(c: dict) -> list[str]:
    """A chart kind that would not draw as itself is a content error naming the kinds that do."""
    k = c.get("kind") or "column"
    if k in NOT_CHARTS:
        return [f"'{k}' is not a chart kind: draw it as {NOT_CHARTS[k]}"]
    if k not in CHART_KINDS + INTERNAL_KINDS + EXTRA_KINDS:
        return [f"chart kind '{k}' is not supported; use one of {', '.join(CHART_KINDS)}"]
    if k in EXTRA_KINDS:
        from . import chartextra as CX
        return CX.problems(c)
    series = [se for se in c.get("series") or [] if isinstance(se, dict)]
    vals = [v for se in series for v in se.get("values") or []]
    nums = [v for v in vals if _num(v) is not None]
    cats = c.get("categories") or []
    out = []
    if k in PCT + ("stacked_column", "stacked_bar", "stacked_area") and any(v < 0 for v in nums):
        out.append(f"a {k.replace('_', ' ')} chart adds parts to a whole: its values cannot be negative; use a "
                   "clustered column or a waterfall for changes")
    if k in PCT and len(series) < 2:
        out.append(f"a {k.replace('_', ' ')} chart needs two or more series (the parts of each whole)")
    if k in ("pie", "doughnut"):
        if len(series) != 1:
            out.append(f"a {k} shows one whole: give exactly one series (got {len(series)})")
        if not 2 <= len(cats) <= SLICES_MAX:
            out.append(f"a {k} reads with 2 to {SLICES_MAX} slices (got {len(cats)}); group the smallest into "
                       "'Other' or use a bar chart")
        if any(v <= 0 for v in nums):
            out.append(f"every {k} slice needs a positive value")
    if k == "tornado" and len(series) != 2:
        out.append(f"a tornado mirrors two series, left and right (got {len(series)})")
    if k == "combo":
        lines = [se for se in series if str(se.get("kind") or "").lower() == "line"]
        if len(series) < 2:
            out.append("a combo chart needs two or more series: columns and one line (mark it \"kind\": \"line\")")
        elif len(lines) >= len(series):
            out.append("a combo chart needs at least one column series beside its line")
    if k == "marimekko":
        if len(cats) < 2:
            out.append("a marimekko needs two or more columns (categories)")
        if any(v < 0 for v in nums):
            out.append("marimekko values cannot be negative")
        xs = c.get("x")
        if str(c.get("axis") or "%").strip() not in ("%", "pct", "percent") and \
                not (isinstance(xs, list) and len(xs) == len(cats) and all(_num(x) and x > 0 for x in xs)):
            out.append("a unit-axis marimekko needs 'x': one positive width per column (units produced, market size)")
    if k in AREAS and len(cats) < 3:
        out.append("an area chart needs three or more periods; use columns for fewer")
    if k == "scatter":
        pts = c.get("points")
        xs = c.get("x")
        if not (isinstance(pts, list) and len(pts) >= 3) and not (
                isinstance(xs, list) and series and len(xs) == len(series[0].get("values") or []) >= 3):
            out.append("a scatter needs 'points' [{x, y, label}] (three or more) or 'x' with one series of y values")
    return out


def annotation_problems(c: dict) -> list[str]:
    """Annotations that name a category or a series the chart does not have (the new grammar keys only)."""
    cats = [str(v) for v in c.get("categories") or []]
    names = [str(se.get("name", "")).strip().lower() for se in c.get("series") or [] if isinstance(se, dict)]
    out = []

    def ref(v, what):
        if v is not None and _cat_index(cats, v) is None:
            out.append(f"{what} names '{v}', which is not one of the categories ({', '.join(cats[:8])})")

    def ser(v, what):
        if v not in (None, "total") and not (isinstance(v, int) and 0 <= v < len(names)) and \
                str(v).strip().lower() not in names:
            out.append(f"{what} names the series '{v}', which the chart does not have")

    cg = c.get("cagr")
    for sp in (_as_list(cg) if isinstance(cg, (dict, list)) else []):
        if isinstance(sp, dict):
            ref(sp.get("from"), "a CAGR arrow")
            ref(sp.get("to"), "a CAGR arrow")
            ser(sp.get("series"), "a CAGR arrow")
    for key, what in (("deltas", "a difference arrow"), ("brackets", "a sum bracket"), ("level_delta", "a level "
                                                                                       "difference")):
        for d in _as_list(c.get(key)):
            if not isinstance(d, dict):
                out.append(f"'{key}' takes objects with 'from' and 'to'")
                continue
            ref(d.get("from"), what)
            ref(d.get("to"), what)
            ref(d.get("at"), what)
            for k_ in ("series", "from_series", "to_series"):
                ser(d.get(k_), what)
            if (d.get("from") is None or d.get("to") is None) and not (key == "level_delta" and (
                    d.get("at") is not None or d.get("from") is not None or d.get("to") is not None)):
                out.append(f"{what} needs 'from' and 'to' (two categories)")
    vl = c.get("value_line")
    if vl is not None and not (isinstance(vl, dict) and _num(vl.get("value")) is not None):
        out.append("'value_line' takes {\"value\": a number, \"label\": what it is}")
    return out


# ------------------------------------------------------------------ small drawing helpers
def _txt_w(text: str, size: float, bold: bool = False) -> float:
    return R._need_w(text, size, bold) * (1.15 if is_rtl(text) else 1)    # an Arabic face is measured by another one, which is narrower


def _lh(size: float) -> float:
    return size * 1.2 / 72


def _label_size(c: dict, slot: float, texts: list[str]) -> float:
    """14 pt chart labels in the focus style when the widest label fits its bar slot; the deck size otherwise."""
    base = R.T["label"]
    if style_of(c) == "focus" and texts and max(_txt_w(t, 14) for t in texts) + 0.08 <= slot:
        return max(base, 14)
    return base


def fmt_num(v: float, dec: int, usfx: str = "") -> str:
    body = f"{PREFIX.get()}{abs(v):,.{dec}f}{usfx}"
    return ("−" if v < 0 else "") + body


def _line(sl, x0, y0, x1, y1, name, color=TC.TEXT_1, weight=1.0, dash=None):
    ln = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x0), Inches(y0), Inches(x1), Inches(y1))
    ln.name = name
    R._strip_style(ln)
    ln.line.color.theme_color = color
    ln.line.width = Pt(weight)
    if dash:
        l_ = ln.line._get_or_add_ln()
        for e in l_.findall(qn("a:prstDash")):
            l_.remove(e)
        pd = l_.makeelement(qn("a:prstDash"), {"val": dash})
        tail = l_.find(qn("a:round")) or l_.find(qn("a:headEnd")) or l_.find(qn("a:tailEnd"))
        if tail is not None:
            tail.addprevious(pd)
        else:
            l_.append(pd)
    return ln


def _pill(ctx, sl, n, cx, cy, text, name, prov, size, oval=True, color=TC.TEXT_1):
    """think-cell's label: a white ellipse with a hairline outline, bold text centred in it."""
    w = _txt_w(text, size, True) + PILL_PAD
    shp = R._fill(sl, cx - w / 2, cy - PILL_H / 2, w, PILL_H, TC.BACKGROUND_1, name,
                  MSO_SHAPE.OVAL if oval else MSO_SHAPE.RECTANGLE)
    if oval:
        shp.line.color.theme_color = color
        shp.line.width = Pt(0.75)
    tf = shp.text_frame
    tf.word_wrap = False
    R._shape_text(shp, [{"text": text, "size": size, "bold": True, "numbers": False, "color": color,
                         "align": PP_ALIGN.CENTER}], ctx, n, (cx - w / 2, cy - PILL_H / 2, w, PILL_H),
                  MSO_ANCHOR.MIDDLE)
    tf.word_wrap = False
    ctx.track(n, text, prov)
    return shp


def _manual_layout(parent, x, y, w, h, inner=True):
    lay = parent.find(qn("c:layout"))
    if lay is None:
        lay = parent.makeelement(qn("c:layout"), {})
        parent.insert(0, lay)
    for e in list(lay):
        lay.remove(e)
    ml = lay.makeelement(qn("c:manualLayout"), {})
    vals = ((("c:layoutTarget", "inner"),) if inner else ()) + (
        ("c:xMode", "edge"), ("c:yMode", "edge"), ("c:x", x), ("c:y", y), ("c:w", w), ("c:h", h))
    for tag, val in vals:
        ml.append(ml.makeelement(qn(tag), {"val": f"{val:.5f}" if isinstance(val, float) else str(val)}))
    lay.append(ml)
    return lay


def _legend_at(ch, x, y, w, h, size, names=None, frame_w=None, key=0.5):
    """A native legend at a fixed place (fractions of the chart frame), so annotations know where it is; given the
    entry names and the frame width, one centred row as wide as its entries (think-cell's bottom legend). `key`: a sample and its gaps."""
    if names and frame_w:
        need = sum(_txt_w(str(nm), size) + key for nm in names) + 0.2
        if need < frame_w:
            w = need / frame_w
            x = (1 - w) / 2
    from pptx.enum.chart import XL_LEGEND_POSITION
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    ch.legend.font.size = Pt(size)
    leg = ch._chartSpace.find(".//" + qn("c:legend"))
    lay = leg.find(qn("c:layout"))
    if lay is None:
        lay = leg.makeelement(qn("c:layout"), {})
        anchor = leg.findall(qn("c:legendEntry")) or leg.findall(qn("c:legendPos"))
        if anchor:
            anchor[-1].addnext(lay)
        else:
            leg.insert(0, lay)
    for e in list(lay):
        lay.remove(e)
    ml = lay.makeelement(qn("c:manualLayout"), {})
    for tag, val in (("c:xMode", "edge"), ("c:yMode", "edge"), ("c:x", x), ("c:y", y), ("c:w", w), ("c:h", h)):
        ml.append(ml.makeelement(qn(tag), {"val": val if isinstance(val, str) else f"{val:.5f}"}))
    lay.append(ml)


def _legend_rows(names, size, w, key=0.5) -> int:
    """How many rows a legend needs in a frame this wide. One row dropped the name that did not fit; more rows stand in
    columns as wide as the longest name."""
    each = [_txt_w(str(nm), size) + key for nm in names]
    if sum(each) + 0.2 <= w:
        return 1
    return min(3, math.ceil(len(each) / max(1, int((w - 0.2) // max(each)))))


def _delete_label(pt) -> None:
    """No label on this point (a segment too thin for its number)."""
    dl = pt.data_label._get_or_add_dLbl()
    for e in list(dl):
        if e.tag != qn("c:idx"):
            dl.remove(e)
    dl.append(dl.makeelement(qn("c:delete"), {"val": "1"}))


def _point_text(pt, text, size, color, bold=False, position=None):
    dl = pt.data_label
    dl.has_text_frame = True
    dl.text_frame.text = text
    if position is not None:
        dl.position = position
    for f in (dl.font, dl.text_frame.paragraphs[0].runs[0].font):
        f.size = Pt(size)
        f.bold = bold
        f.color.theme_color = color
    R._no_wrap(dl)


def _horizontal_ticks(axis) -> None:
    """Tick labels lie flat (never tilted to 45 degrees)."""
    try:
        axis.tick_labels.font.size = axis.tick_labels.font.size or Pt(R.T["label"])
        tx = axis._element.find(qn("c:txPr"))
        bp = tx.find(qn("a:bodyPr")) if tx is not None else None
        if bp is not None:
            bp.set("rot", "0")
            bp.set("vert", "horz")
    except Exception:  # noqa: BLE001, S110 - styling only
        pass


def nice_step(span: float, n: int = 6) -> float:
    raw = abs(span) / max(1, n) or 1.0
    mag = 10 ** math.floor(math.log10(raw))
    return next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw - 1e-12)


def step_format(step: float, usfx: str = "") -> str:
    d = 0 if abs(step - round(step)) < 1e-9 else (1 if abs(step * 10 - round(step * 10)) < 1e-9 else 2)
    f = "#,##0" + ("." + "0" * d if d else "")
    return f'{f}"{usfx}";-{f}"{usfx}"' if usfx else f


# ------------------------------------------------------------------ the category grid (column, bar, line, area)
class Grid:
    """Where every bar, point and value label of a category chart sits, in inches, once the plot area is fixed.

    Annotations are placed in abstract coordinates: u along the category axis (slide x for columns, slide y for
    bars) and v away from the baseline (inches above zero for columns, to the right for bars)."""

    def __init__(self, kind, cats, series, x, y, w, h, gap, fr, M, mn, lsize, dec, usfx, totals_on):
        self.kind, self.cats, self.series = kind, cats, series
        self.horizontal = kind in HORIZONTAL
        self.stacked = kind in STACKED or kind in ("stacked_area", "pct_stacked_area")
        self.pct = kind in PCT
        self.x, self.y, self.w, self.h = x, y, w, h
        self.px, self.py, self.pw, self.ph = x + w * fr[0], y + h * fr[1], w * fr[2], h * fr[3]
        self.M, self.mn = M, mn
        self.k = len(cats)
        self.ns = len(series)
        self.lsize, self.dec, self.usfx = lsize, dec, usfx
        self.lh = _lh(lsize)
        self.band = (self.ph if self.horizontal else self.pw) / max(1, self.k)
        self.L = self.pw if self.horizontal else self.ph
        self._obs, self.line, self.inside = [], None, set()  # a value line across the plot; the labels moved out of its way
        self.group = self.band / (1 + gap)
        self.bw = self.group if self.stacked or kind in ("line",) + AREAS else self.group / max(1, self.ns)
        self.totals_on = totals_on
        cols = [[_num(se["values"][j]) if j < len(se["values"]) else None for se in series] for j in range(self.k)]
        self.cols = cols
        self.tot = [sum(v for v in col if v is not None and v > 0) for col in cols]
        self.base = (self.px - self.pw * self.mn / (self.M - self.mn)) if self.horizontal else \
            (self.py + self.ph * self.M / (self.M - self.mn))
        self.vlab = self._side_labels()

    def _lab_w(self, val) -> float:
        return _txt_w(fmt_num(val, self.dec, self.usfx), self.lsize) + 0.06

    def _side_labels(self) -> dict:
        """(j, i) -> "in" or "out": the value labels of a clustered column chart turned on their side, when two
        neighbours in a category would print over each other ("1,319" on "1,335" in a narrow card, live run 10 Dec
        2026). On its side a label is one line tall, so it fits its own bar's width: inside the bar's top when the bar
        is tall enough, else just above it. {} when the labels sit flat without touching."""
        if self.kind != "column" or self.ns < 2 or self.bw < self.lh + 0.02:
            return {}
        clash = False
        for col in self.cols:
            for a, b in zip(col, col[1:]):
                if a is None or b is None:
                    continue
                if (self._lab_w(a) + self._lab_w(b)) / 2 > self.bw + 0.02 and \
                        abs(self.v(max(a, 0.0)) - self.v(max(b, 0.0))) < self.lh + 0.03:
                    clash = True
        if not clash:
            return {}
        out = {}
        for j, col in enumerate(self.cols):
            for i, val in enumerate(col):
                if val is None or val < 0:
                    continue
                out[(j, i)] = "in" if self.v(val) >= self._lab_w(val) + 0.1 else "out"
        return out

    # value -> inches from the baseline
    def v(self, val: float) -> float:
        if self.pct and self.stacked:
            return 0.0
        return val / (self.M - self.mn) * self.L

    def vshare(self, share: float) -> float:
        return share * self.L

    def u(self, j: int) -> float:
        return (self.py if self.horizontal else self.px) + self.band * (j + 0.5)

    def ubar(self, j: int, i: int) -> float:
        if self.stacked or self.kind in ("line",) + AREAS:
            return self.u(j)
        return self.u(j) - self.group / 2 + (i + 0.5) * self.bw

    def text_du_dv(self, tw: float, th: float) -> tuple[float, float]:
        return (th, tw) if self.horizontal else (tw, th)

    def rect(self, u0, u1, v0, v1) -> tuple[float, float, float, float]:
        """Abstract rectangle -> slide rectangle (x0, y0, x1, y1)."""
        if self.horizontal:
            return (self.base + v0, u0, self.base + v1, u1)
        return (u0, self.base - v1, u1, self.base - v0)

    def point(self, u, v) -> tuple[float, float]:
        return (self.base + v, u) if self.horizontal else (u, self.base - v)

    def top_v(self, j: int) -> float:
        """The far end of category j's bars (its stack total, or its tallest bar)."""
        col = self.cols[j]
        if self.pct:
            return self.L
        if self.stacked:
            return self.v(self.tot[j])
        return max([self.v(v) for v in col if v is not None] + [0.0])

    def total_v(self, j: int, dv: float) -> float:
        """Where category j's total starts: over its stack, or past a value line that would run through it."""
        at, line = self.top_v(j) + _tg(self), None if self.line is None or self.pct else self.v(self.line)
        return line + 0.12 if line is not None and at - 0.12 < line < at + dv + 0.2 else at

    def total_text(self, j: int) -> str:
        return fmt_num(self.tot[j], self.dec, "" if self.pct else self.usfx)

    def obstacles(self) -> list[tuple]:
        """(u0, u1, v0, v1, what) of every bar, value label and total, in abstract coordinates."""
        out = []
        for j in range(self.k):
            col = self.cols[j]
            if self.kind in ("line",) + AREAS:
                for i, val in enumerate(col):
                    if val is None:
                        continue
                    vv = self.v(val) if not self.pct else self.L
                    tw = _txt_w(fmt_num(val, self.dec, self.usfx), self.lsize) + 0.06
                    du, dv = self.text_du_dv(tw, self.lh)
                    if self.kind == "line":
                        out.append((self.u(j) - du / 2, self.u(j) + du / 2, vv + 0.04, vv + 0.04 + dv, "label"))
                    out.append((self.u(j) - 0.05, self.u(j) + 0.05, 0.0, vv, "point"))
                continue
            if self.stacked:
                out.append((self.u(j) - self.group / 2, self.u(j) + self.group / 2, 0.0, self.top_v(j), "bar"))
                if self.totals_on:
                    tw = _txt_w(self.total_text(j), self.lsize, True) + 0.06
                    du, dv = self.text_du_dv(tw, self.lh)
                    tv = self.total_v(j, dv)
                    out.append((self.u(j) - du / 2, self.u(j) + du / 2, tv, tv + 0.04 + dv, "total"))
                continue
            for i, val in enumerate(col):
                if val is None:
                    continue
                c_ = self.ubar(j, i)
                vv = self.v(max(val, 0.0))
                out.append((c_ - self.bw / 2, c_ + self.bw / 2, 0.0, vv, "bar"))
                side = self.vlab.get((j, i))
                if side == "in":                           # on its side inside the bar: nothing above it
                    continue
                if side == "out":                          # on its side above the bar: one line wide, its text tall
                    out.append((c_ - self.lh / 2, c_ + self.lh / 2, vv + 0.03, vv + 0.03 + self._lab_w(val), "label"))
                    continue
                tw = _txt_w(fmt_num(val, self.dec, self.usfx), self.lsize) + 0.06
                du, dv = self.text_du_dv(tw, self.lh)
                if self.line is not None and vv < self.v(self.line) <= vv + 0.14 + dv and vv > dv + 0.1 and self.bw >= du - 0.04:
                    self.inside.add((j, i))                # the line would run through this label: it goes inside the bar's end
                    continue
                out.append((c_ - du / 2, c_ + du / 2, vv + 0.03, vv + 0.03 + dv, "label"))
        return out

    def label_top(self, j: int, obs: list) -> float:
        """The far edge of everything drawn at category j (its labels and bars)."""
        lo, hi = self.u(j) - self.band / 2, self.u(j) + self.band / 2
        return max([o[3] for o in obs if o[0] < hi and o[1] > lo] + [0.0])

    def span_top(self, u0: float, u1: float, obs: list) -> float:
        return max([o[3] for o in obs if o[0] < u1 and o[1] > u0] + [0.0])

    def value_at(self, j: int, which) -> float | None:
        """The value a reference names: a series (name or index), or "total" (the stack total, else the series)."""
        col = self.cols[j]
        if which in (None, "total"):
            if self.stacked or which == "total":
                return self.tot[j]
            return col[0]
        if isinstance(which, int) and 0 <= which < self.ns:
            return col[which]
        names = [str(se.get("name", "")).strip().lower() for se in self.series]
        if str(which).strip().lower() in names:
            return col[names.index(str(which).strip().lower())]
        return None

    def end_v(self, j: int, which) -> float:
        """Where a reference to category j ends: on top of its own label (the far edge of that bar or point)."""
        val = self.value_at(j, which)
        if val is None:
            return 0.0
        if which in (None, "total") and (self.stacked or self.ns == 1):
            return self.label_top(j, self._obs)
        if self.pct:
            return self.L
        i = self._series_index(which)
        vv = self.v(max(val, 0.0))
        if self.kind == "line":
            return vv + 0.04 + self.lh
        side = self.vlab.get((j, i)) if i is not None else None
        if side == "in":
            return vv
        if side == "out":
            return vv + 0.03 + self._lab_w(val)
        return vv + 0.03 + self.lh if i is not None else vv

    def _series_index(self, which):
        if isinstance(which, int):
            return which
        names = [str(se.get("name", "")).strip().lower() for se in self.series]
        w = str(which or "").strip().lower()
        return names.index(w) if w in names else (0 if self.ns == 1 else None)

    def end_u(self, j: int, which) -> float:
        i = self._series_index(which) if which not in (None, "total") else None
        return self.ubar(j, i) if i is not None and not self.stacked else self.u(j)


def _cat_index(cats, v):
    if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < len(cats):
        return v
    t = str(v).strip().lower()
    return next((j for j, cv in enumerate(cats) if str(cv).strip().lower() == t), None)


def _as_list(v):
    if v is None or v is False:
        return []
    return v if isinstance(v, list) else [v]


# ------------------------------------------------------------------ annotation planning
class Plan:
    """Draw operations for the annotations at one plot layout, and how far past the plot top they reach."""

    def __init__(self):
        self.ops = []          # (fn, args)
        self.reach = 0.0       # far edge (abstract v) of everything placed
        self.right = 0.0       # inches needed right of the plot (level arrows, value-line labels)
        self.notes = []
        self.placed = []       # (u0, u1, v0, v1) of placed pills
        self.runs = []         # ... of placed runs and legs (a pill keeps clear of them; a CAGR line may cross)
        self.ends: dict = {}   # category -> arrows that already end or start there


def _years(cats: list, j0: int, j1: int) -> float:
    """The periods a CAGR runs over: the years between two year labels ("2025" to "2032" is 7, also with only those
    two columns drawn; p3 battery: "+207% p.a." for 410 to 1,260 over 2025 to 2032), else the columns between."""
    a, b = (label_year(cats[j]) if j < len(cats) else None for j in (j0, j1))
    if a is not None and b is not None and b > a:
        return float(b - a)
    return float(j1 - j0)


def cagr_label(g: float, style: str, dec: int) -> str:
    pct = g * 100
    sign = "+" if pct >= 0 else "−"
    if style == "arrow":
        return f"{sign}{abs(pct):.{dec}f}% p.a."
    return f"CAGR {'+' if pct >= 0 else ''}{pct:.{dec}f}%"


def _slide_says(words: str, label: str) -> bool:
    """Does the slide's text state the figure in a difference label ("+6 pp" in "West leads North by 6 points")?"""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", label or "")
    if not m:
        return True
    want = float(m.group(0).replace(",", ""))
    for t in re.findall(r"\d[\d,]*(?:\.\d+)?", words or ""):
        try:
            v = float(t.replace(",", ""))
        except ValueError:
            continue
        if abs(v - want) <= max(0.051, 0.005 * want) or round(v) == round(want):
            return True
    return False


def delta_label(a: float, b: float, fmt: str, dec: int, usfx: str, unit: str, words: str = "") -> str:
    if fmt == "multiple" and a:
        q = b / a
        return (f"{q:.0f}x" if q >= 10 else re.sub(r"\.0x$", "x", f"{q:.1f}x"))
    if fmt == "pct" and a:
        p = (b / a - 1) * 100
        fine = f"{abs(p):.1f}%"                           # "+20%" beside a title that says 19.6%: as exact as the words
        exact = re.search(r"(?<![\d.,])" + re.escape(fine), words or "")
        return f"{'+' if p >= 0 else chr(0x2212)}{fine if exact else format(abs(p), '.0f') + '%'}"
    d = b - a
    sfx = " pp" if unit.strip() == "%" else usfx
    return ("+" if d >= 0 else "−") + f"{abs(d):,.{dec}f}{sfx}"


def plan_annotations(ctx, sl, n, c, G: Grid, prov) -> Plan:
    P = Plan()
    obs = G.obstacles()
    G._obs = obs
    cats = G.cats
    style = style_of(c)
    size = G.lsize
    unit = str(c.get("unit") or "")
    # stack totals
    if G.totals_on and G.stacked and G.kind not in AREAS:
        for j in range(G.k):
            if not G.tot[j]:
                continue
            text = G.total_text(j)
            tw = _txt_w(text, size, True) + 0.06
            du, dv = G.text_du_dv(tw, G.lh)
            tv = G.total_v(j, dv)
            # the box with its 0.02 in insets: its text sits 0.04 in over the bar, and what a check measures is
            # what is drawn
            P.ops.append(("total", (j, text, G.rect(G.u(j) - du / 2, G.u(j) + du / 2, tv, tv + 0.04 + dv))))
            P.reach = max(P.reach, tv + 0.04 + dv)
    P.reach = max([P.reach] + [o[3] for o in obs])
    vert = not G.horizontal
    # differences
    ds = _as_list(c.get("deltas"))
    if isinstance(c.get("delta"), dict):
        ds = [c["delta"]] + ds
    ds = [d for d in ds if isinstance(d, dict)]
    ds.sort(key=lambda d: abs((_cat_index(cats, d.get("to")) or 0) - (_cat_index(cats, d.get("from")) or 0)))
    for d in ds:
        j0, j1 = _cat_index(cats, d.get("from")), _cat_index(cats, d.get("to"))
        which = d.get("series")
        if j0 is None or j1 is None or j0 == j1:
            P.notes.append(f"a difference arrow needs two different categories (got {d.get('from')!r}, "
                           f"{d.get('to')!r})")
            continue
        a, b = G.value_at(j0, which), G.value_at(j1, which)
        if a is None or b is None:
            P.notes.append("a difference arrow points at a value the chart does not have")
            continue
        fmt = str(d.get("format") or ("abs" if unit.strip() == "%" else "pct")).lower()
        if unit.strip() == "%" and fmt in ("pct", "multiple"):
            # Edita: "+684%" between biscuits' 8.2% growth and rusks' 64.3%: a change of a rate is in points
            fmt = "abs"
        lab = R._txt(d.get("label") or "") or delta_label(a, b, fmt, G.dec, G.usfx, unit,
                                                             getattr(ctx, "slide_words", None) or "")
        said = getattr(ctx, "slide_words", None)
        if G.ns >= 2 and not G.stacked and not all(R._PERIOD.match(cv) for cv in cats) and said is not None \
                and not d.get("label") and not _slide_says(said, lab):
            # Edita FY2025: "-4,970.2" from Cakes' FY2025 bar to Bakery's on a chart whose story is each segment's
            # change from FY2024: a gap between two categories of a grouped chart is drawn only when the slide makes
            # that point (its figure is in the words)
            P.notes.append(f"a difference arrow from {d.get('from')!r} to {d.get('to')!r} ({lab}) was left out: the "
                           "slide's words do not make that comparison")
            continue
        _plan_elbow(P, G, obs, j0, j1, which, lab, size, prov, dashed=bool(d.get("implied")), arrow=True)
    for br in [b_ for b_ in _as_list(c.get("brackets")) if isinstance(b_, dict)]:
        j0, j1 = _cat_index(cats, br.get("from")), _cat_index(cats, br.get("to"))
        if j0 is None or j1 is None:
            P.notes.append("a sum bracket needs 'from' and 'to' among the categories")
            continue
        j0, j1 = min(j0, j1), max(j0, j1)
        tot = sum(G.value_at(j, br.get("series")) or 0.0 for j in range(j0, j1 + 1))
        if j1 - j0 + 1 == G.k and G.k >= 3 and all(R._PERIOD.match(cv) for cv in cats):
            # the sum of every year on the chart is no figure anyone reads ("380" over 2021-2025 revenue), and its
            # bracket ran into the CAGR arrow over the same columns (p3 battery)
            P.notes.append("a sum bracket over every period was left out: a total across all the years is not a figure")
            continue
        given = R._txt(br.get("label") or "")
        said = re.search(r"\d[\d,]*(?:\.\d+)?", given) if "%" not in str(c.get("unit") or "") else None
        if said and re.match(r"\s*%", given[said.end():]):
            said = None                                    # "57% of MENA": a share, not the run's sum
        if said and tot and abs(float(said.group(0).replace(",", "")) - abs(tot)) > max(0.006 * abs(tot), 0.05 + 0.5 * 10 ** -G.dec):
            # "$32.8bn" (Saudi Arabia + UAE) over a run that also held Rest of MENA: the bracket would say a sum its
            # columns do not add up to (p3 battery Mekko deck)
            P.notes.append(f"a sum bracket labelled {given!r} was left out: its columns add up to "
                           f"{fmt_num(tot, G.dec, G.usfx)}")
            continue
        lab = given or fmt_num(tot, G.dec, G.usfx)
        _plan_elbow(P, G, obs, j0, j1, br.get("series"), lab, size, prov, dashed=False, arrow=False)
    # CAGR arrows (columns and lines: categories are periods)
    cg = c.get("cagr")
    periods = cg is None and vert and growth_years(c, None if G.stacked else 0)
    if cg is None and style == "focus" and G.ns == 1 and G.kind == "column" and periods:
        cg = True                                          # a run of periods gets its growth rate, as before
    if cg is None and G.stacked and G.totals_on and vert and G.ns >= 2 and G.kind not in AREAS + PCT and periods:
        cg = True                                          # stacked periods: the CAGR of the totals, the consulting grammar
    specs = [] if cg is False else ([{}] if cg is True else _as_list(cg))
    if specs and ds and vert:                              # one bracket per chart: a difference arrow and a CAGR
        P.notes.append("the CAGR bracket was left out: the chart already shows the change between the same ends")
        specs = []                                         # elbow over the same bars said the growth twice
    shown_rates: list[float] = []                          # growth rates an arrow already shows
    for sp in specs if vert else []:
        if not isinstance(sp, dict):
            continue
        j0 = _cat_index(cats, sp.get("from", 0))
        j1 = _cat_index(cats, sp.get("to", G.k - 1))
        which = sp.get("series")
        if j0 is None or j1 is None or j1 <= j0:
            P.notes.append("a CAGR arrow needs 'from' before 'to' among the categories")
            continue
        a, b = G.value_at(j0, which), G.value_at(j1, which)
        if not a or not b or a <= 0 or b <= 0:
            P.notes.append("a CAGR needs positive values at both ends")
            continue
        g = (b / a) ** (1 / _years(cats, j0, j1)) - 1
        st = str(sp.get("style") or ("arrow" if style == "focus" else "elbow")).lower()
        st = "arrow" if st in ("arrow", "straight", "diagonal") else "elbow"
        dec = sp.get("decimals")
        dec = int(dec) if isinstance(dec, int) else (0 if st == "arrow" else 1)
        lab = str(sp.get("label") or cagr_label(g, st, dec))
        i = G._series_index(which) if G.ns > 1 and which not in (None, "total") else None
        name = str(G.series[i].get("name") or "") if i is not None and i < G.ns else ""
        if name and name not in lab:                       # two lines or groups: the arrow says which one it is about
            lab = f"{name} \u200e{lab}\u200e" if is_rtl(name) else f"{name} {lab}"
        _plan_cagr(P, G, obs, j0, j1, which, lab, st, size, prov)
        shown_rates.append(g * 100)
    lv = c.get("level_delta")
    if isinstance(lv, dict) and vert:
        j0 = _cat_index(cats, lv.get("from", lv.get("at", G.k - 1)))
        j1 = _cat_index(cats, lv.get("to", lv.get("at", G.k - 1)))
        which = lv.get("series")
        wa, wb = lv.get("from_series", which), lv.get("to_series", which)
        a = G.value_at(j0, wa) if j0 is not None else None
        b = G.value_at(j1, wb) if j1 is not None else None
        if a is None or b is None:
            P.notes.append("a level difference needs two categories with values")
        else:
            fmt = str(lv.get("format") or "abs").lower()
            lab = R._txt(lv.get("label") or "") or delta_label(a, b, fmt, G.dec, G.usfx, unit,
                                                             getattr(ctx, "slide_words", None) or "")
            _plan_level(P, G, obs, j0, j1, (wa, wb), a, b, lab, size, prov)
    vl = c.get("value_line")
    if not isinstance(vl, dict) and _num(c.get("target")) is not None:
        vl = {"value": c["target"], "label": c.get("target_label") or
              "Target " + fmt_num(float(c["target"]), 0 if float(c["target"]).is_integer() else G.dec, G.usfx)}
    if isinstance(vl, dict) and _num(vl.get("value")) is not None:
        _plan_value_line(P, G, obs, float(vl["value"]), R._txt(vl.get("label") or "") or
                         fmt_num(float(vl["value"]), G.dec, G.usfx), size, prov, bool(vl.get("own")))
    co = c.get("callout")
    if isinstance(co, dict) and shown_rates and _restates_rate(R._txt(co.get("text") or ""), shown_rates):
        P.notes.append("the callout repeated the growth rate the CAGR arrow shows and was left out")
        co = None                                          # "Revenue up 8% a year" under "CAGR +8.4%": said twice
    if isinstance(co, dict) and R._txt(co.get("text") or "").strip() and G.kind not in AREAS:
        _plan_callout(P, G, obs, co, vl if isinstance(vl, dict) else None, size, prov, c)
    return P


def _restates_rate(text: str, rates: list[float]) -> bool:
    """A callout whose point is a growth rate an arrow on the same chart already shows (8% against +8.4%)."""
    t = re.sub(r"\*\*", "", text or "")
    if not re.search(r"(?i)\b(?:a year|per year|annual(?:ly)?|cagr|compound|p\.a\.|a yr|yoy)\b", t):
        return False
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", t):
        v = float(m.group(1))
        dec = len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
        if any(abs(v - r) <= 0.5 * 10 ** -dec + 0.05 for r in rates):
            return True
    return False


def _wrap_words(text: str, width: float, size: float) -> list[str]:
    lines, cur = [], ""
    for w_ in text.split():
        t = (cur + " " + w_).strip()
        if cur and _txt_w(t, size, True) > width:
            lines.append(cur)
            cur = w_
        else:
            cur = t
    return lines + ([cur] if cur else [])


def _clear(box, blocks, margin) -> bool:
    return not any(b[0] < box[1] + margin and b[1] > box[0] - margin and b[2] < box[3] + margin and b[3] > box[2] - margin
                   for b in blocks)


def _plan_callout(P, G, obs, co, vl, size, prov, c):
    """The so-what box. Found by scanning the plot for a spot clear of every bar, label, arrow and line (margin 0.08 in);
    when there is none it goes above everything the plot carries (the plot shrinks to make the room)."""
    text = R._txt(co.get("text")).strip()
    wmax = max(1.4, min(2.7, 0.4 * G.pw))
    lines = _wrap_words(text, wmax - 0.26, size)[:4]
    wbox = min(wmax, max(_txt_w(ln, size, True) for ln in lines) + 0.3)
    hbox = len(lines) * _lh(size) + 0.14
    du, dv = G.text_du_dv(wbox, hbox)
    j = _cat_index(G.cats, co.get("category")) if co.get("category") is not None else None
    if j is None and c.get("highlight_categories"):
        j = _cat_index(G.cats, (c.get("highlight_categories") or [None])[0])
    ua = G.u(j) if j is not None else None
    va = G.label_top(j, obs) if j is not None else None
    blocks = [(o[0], o[1], o[2], o[3]) for o in obs] + [tuple(p[:4]) for p in P.placed + P.runs]
    u_lo, u_hi = G.u(0) - G.band / 2, G.u(G.k - 1) + G.band / 2
    if vl and _num(vl.get("value")) is not None:
        vv = G.v(float(vl["value"]))
        blocks.append((u_lo, u_hi, vv - 0.07, vv + 0.07))
    best = None
    steps_u = max(2, int((u_hi - u_lo - du) / 0.08))
    steps_v = max(2, int((G.L - dv - 0.1) / 0.08))
    for iu in range(steps_u + 1):
        u0 = u_lo + (u_hi - u_lo - du) * iu / steps_u
        for iv in range(steps_v + 1):
            v0 = 0.08 + (G.L - dv - 0.18) * iv / steps_v
            if v0 < 0.08 or v0 + dv > G.L - 0.02:
                continue
            if not _clear((u0, u0 + du, v0, v0 + dv), blocks, 0.08):
                continue
            d = -v0 if ua is None else math.hypot((u0 + du / 2) - ua, (v0 + dv / 2) - va)
            if best is None or d < best[0]:
                best = (d, u0, v0)
    if best is None:                                       # no clear spot: above everything, over its category
        v0 = P.reach + 0.1
        u0 = min(max((ua if ua is not None else (u_lo + u_hi) / 2) - du / 2, u_lo), u_hi - du)
        P.reach = max(P.reach, v0 + dv + 0.02)
    else:
        _, u0, v0 = best
    P.ops.append(("callout", (u0, v0, du, dv, lines, ua, va, prov)))
    P.placed.append((u0, u0 + du, v0, v0 + dv))
    P.runs.append((u0, u0 + du, v0, v0 + dv))


def _plan_cagr(P, G, obs, j0, j1, which, lab, st, size, prov):
    u0, u1 = G.u(j0), G.u(j1)
    e0, e1 = G.end_v(j0, which), G.end_v(j1, which)
    pw = _txt_w(lab, size, True) + PILL_PAD
    if st == "elbow":
        u0, u1 = _nudge(P, j0, u0), _nudge(P, j1, u1)
        e0 = max(e0, G.span_top(u0 - 0.03, u0 + 0.03, obs))   # above the neighbour series' label too
        e1 = max(e1, G.span_top(u1 - 0.03, u1 + 0.03, obs))
        span_top = max(G.span_top(u0 - 0.05, u1 + 0.05, obs), max([p[3] for p in P.placed + P.runs
                                                                    if p[0] < u1 and p[1] > u0] + [0.0]))
        run = span_top + max(0.5, 0.2 + PILL_H / 2 + LABEL_CLEAR)
        P.ops.append(("elbow", (u0, u1, e0 + 0.27, e1 + 0.27, run, lab, "Cagr", False, True, prov)))
        P.placed.append(((u0 + u1) / 2 - pw / 2, (u0 + u1) / 2 + pw / 2, run - PILL_H / 2, run + PILL_H / 2))
        P.reach = max(P.reach, run + PILL_H / 2 + 0.02)
        return
    a_v, b_v = e0 + CAGR_ABOVE, e1 + CAGR_ABOVE
    lift = 0.0
    for _ in range(40):                                    # parallel lift until the line and its pill clear
        def line_v(u):
            t = (u - u0) / (u1 - u0)
            return a_v + lift + t * (b_v - a_v)
        bad = False
        for o in obs + [(p[0], p[1], p[2], p[3], "pill") for p in P.placed]:
            if o[1] <= u0 + 0.02 or o[0] >= u1 - 0.02:
                continue
            lo = max(o[0], u0)
            hi = min(o[1], u1)
            if min(line_v(lo), line_v(hi)) < o[3] + 0.06:
                bad = True
                break
        mu, mv = (u0 + u1) / 2, (a_v + b_v) / 2 + lift
        pill = (mu - pw / 2, mu + pw / 2, mv - PILL_H / 2, mv + PILL_H / 2)
        for o in obs + [(p[0], p[1], p[2], p[3], "pill") for p in P.placed + P.runs]:
            if o[0] < pill[1] + LABEL_CLEAR and o[1] > pill[0] - LABEL_CLEAR and o[3] + LABEL_CLEAR > pill[2] \
                    and o[2] < pill[3]:
                bad = True
                break
        if not bad:
            break
        lift += 0.05
    if lift > 0.35:                                        # a straight arrow would float far over the bars: elbow
        _plan_cagr(P, G, obs, j0, j1, which, lab, "elbow", size, prov)
        return
    P.ops.append(("cagr_arrow", (u0, a_v + lift, u1, b_v + lift, lab, prov)))
    mv = (a_v + b_v) / 2 + lift
    P.placed.append(((u0 + u1) / 2 - pw / 2, (u0 + u1) / 2 + pw / 2, mv - PILL_H / 2, mv + PILL_H / 2))
    P.runs.append((u0, u1, min(a_v, b_v) + lift, max(a_v, b_v) + lift))
    P.reach = max(P.reach, a_v + lift, b_v + lift, mv + PILL_H / 2)


def _tg(G) -> float:
    """How far past the bar end a stack total starts: bars across need a clearer gap than columns (0.02 in touched)."""
    return 0.06 if G.horizontal else 0.02


def _nudge(P, j, u):
    """Arrows that meet on one label stand side by side, never on top of each other."""
    k = P.ends.get(j, 0)
    P.ends[j] = k + 1
    return u + (0 if k == 0 else END_STEP * ((k + 1) // 2) * (1 if k % 2 else -1))


def _plan_elbow(P, G, obs, j0, j1, which, lab, size, prov, dashed, arrow):
    ua, ub = G.end_u(j0, which), G.end_u(j1, which)
    if arrow:
        ua, ub = _nudge(P, j0, ua), _nudge(P, j1, ub)
    lo_u, hi_u = min(ua, ub), max(ua, ub)
    if not arrow:                                          # a sum bracket spans whole columns
        lo_u, hi_u = G.u(min(j0, j1)) - G.group / 2, G.u(max(j0, j1)) + G.group / 2
        ua, ub = lo_u, hi_u
    ea, eb = (G.end_v(j0, which), G.end_v(j1, which)) if arrow else (
        max(G.label_top(j, G._obs) for j in range(min(j0, j1), max(j0, j1) + 1)),) * 2
    if arrow:   # a leg stops above anything under it: the neighbour series' label too (the head sat on "2,010")
        ea = max(ea, G.span_top(ua - 0.03, ua + 0.03, obs))
        eb = max(eb, G.span_top(ub - 0.03, ub + 0.03, obs))
    pw = _txt_w(lab, size, True) + PILL_PAD
    du, dv = G.text_du_dv(pw, PILL_H)
    mid = (lo_u + hi_u) / 2
    top = G.span_top(lo_u - 0.02, hi_u + 0.02, obs)
    top = max(top, ea, eb)
    for p in P.placed + P.runs:                            # above the runs and pills already placed over this span
        if p[0] < max(hi_u, mid + du / 2) and p[1] > min(lo_u, mid - du / 2):
            top = max(top, p[3])
    run = top + (RUN_ABOVE if not G.horizontal else 0.12 + dv / 2)
    P.ops.append(("elbow", (ua, ub, ea + LEG_CLEAR, eb + LEG_CLEAR, run, lab, "Delta" if arrow else "Bracket",
                            dashed, arrow, prov)))
    P.placed.append((mid - du / 2, mid + du / 2, run - dv / 2, run + dv / 2))
    P.runs.append((lo_u, hi_u, run - 0.02, run + 0.02))
    for uu, ee in ((ua, ea), (ub, eb)):                    # the legs
        P.runs.append((uu - 0.03, uu + 0.03, ee, run))
    P.reach = max(P.reach, run + dv / 2 + 0.02)


def _plan_level(P, G, obs, j0, j1, which, a, b, lab, size, prov):
    va, vb = G.v(a), G.v(b)
    pw = _txt_w(lab, size, True) + PILL_PAD
    P.right = max(P.right, 0.2 + pw + 0.05)
    P.ops.append(("level", (j0, j1, which, va, vb, lab, prov)))


def _plan_value_line(P, G, obs, val, lab, size, prov, auto=False):
    tw = _txt_w(lab, size, True) + 0.1
    if not G.horizontal:
        P.right = max(P.right, 0.26 + min(tw, 1.6))
    else:
        P.reach = max(P.reach, G.v(val))
    P.ops.append(("value_line", (val, lab, tw, prov, auto)))


# ------------------------------------------------------------------ figure rows and segment growth (0.0.42)
# Two devices of the consulting exhibit: a row of figures under the categories that the bars do not show ("Number of
# deals 143 90 101 76"), and each segment's growth beside the last stack ("CAGR 2022-25: 27%, -41%").
def figure_rows(c, cats) -> list[dict]:
    """The chart's "rows": [{"label", "values": one per category}] (at most two), each kept only when it has a value
    for every category."""
    raw = c.get("rows") if isinstance(c.get("rows"), list) else ([c["row"]] if isinstance(c.get("row"), dict) else [])
    out = []
    for r in raw[:2]:
        if not isinstance(r, dict) or not str(r.get("label") or "").strip():
            continue
        vals = list(r.get("values") or [])
        if len(vals) != len(cats) or any(str(v).strip() == "" for v in vals):
            continue
        out.append({"label": str(r["label"]).strip(), "values": [str(v) for v in vals], "prov": r.get("prov")})
    return out


def _row_h(r, left, size) -> float:
    lines = max(1, min(2, math.ceil(_txt_w(r["label"], size, True) / max(0.3, left - 0.3))))
    return lines * _lh(size) + 0.08


def segment_cagr(c, cats, series, kind) -> dict | None:
    """Each segment's growth from the first category to the last (or "from"/"to"), for a stacked column chart of
    periods with "segment_cagr": true. None when it does not apply."""
    sc = c.get("segment_cagr")
    if not sc or kind not in STACKED or kind in HORIZONTAL or len(series) < 2 or len(cats) < 2:
        return None
    spec = sc if isinstance(sc, dict) else {}
    j0 = _cat_index(cats, spec.get("from")) if spec.get("from") is not None else 0
    j1 = _cat_index(cats, spec.get("to")) if spec.get("to") is not None else len(cats) - 1
    if j0 is None or j1 is None or j1 <= j0:
        return None
    yrs = _years(cats, j0, j1)
    dec = int(spec.get("decimals", 0))
    labels = []
    for se in series:
        a = _num(se["values"][j0]) if j0 < len(se["values"]) else None
        b = _num(se["values"][j1]) if j1 < len(se["values"]) else None
        if a is None or b is None or a <= 0 or b <= 0 or yrs <= 0:
            labels.append("n/m")
            continue
        g = ((b / a) ** (1 / yrs) - 1) * 100
        labels.append(f"{'+' if g > 0.05 else ''}{g:.{dec}f}%".replace("-", "−"))
    return {"j0": j0, "j1": j1, "labels": labels, "head": "CAGR", "period": f"{cats[j0]}–{cats[j1]}"}


def _draw_figure_rows(ctx, sl, n, c, G, rows, size, cat_lines, left):
    y0 = G.base + cat_lines * _lh(size) + 0.14
    prov = _prov(ctx, c)
    R._rule(sl, G.x, y0 - 0.04, G.px + G.pw - G.x, TC.ACCENT_5, 0.5, "ov_FigRowRule")
    for k, r in enumerate(rows):
        rh = _row_h(r, left, size)
        R._write(R._box(sl, G.x, y0, left - 0.06, rh, f"ov_FigRowLabel{k + 1}", MSO_ANCHOR.MIDDLE),
                 [{"text": r["label"], "size": size, "bold": True, "numbers": False}])
        for j, v in enumerate(r["values"]):
            tb = R._box(sl, G.u(j) - G.band / 2, y0, G.band, rh, f"ov_FigRow{k + 1}_{j + 1}", MSO_ANCHOR.MIDDLE)
            R._write(tb, [{"text": v, "size": size, "numbers": False, "align": PP_ALIGN.CENTER}])
            ctx.track(n, v, r.get("prov") or prov)
        y0 += rh


def _draw_segment_cagr(ctx, sl, n, c, G, seg, size):
    j = seg["j1"]
    col = G.cols[j]
    tot = sum(v for v in col if v is not None and v > 0) or 1.0
    x0 = G.u(j) + G.bw / 2 + 0.22
    wd = G.x + G.w - x0
    if wd < 0.35:
        return
    top = G.base - (G.vshare(1.0) if G.pct else G.v(tot))
    hy = min(top, G.py) - 2 * _lh(size) - 0.06
    hy = max(G.y, hy)
    R._write(R._box(sl, x0, hy, wd, 2 * _lh(size) + 0.04, "ov_SegCagrHead", MSO_ANCHOR.BOTTOM),
             [{"text": seg["head"], "size": size, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER},
              {"text": seg["period"], "size": size, "numbers": False, "align": PP_ALIGN.CENTER}])
    lo = 0.0
    prov = _prov(ctx, c)
    for i, lab in enumerate(seg["labels"]):
        v = col[i] if i < len(col) and col[i] is not None and col[i] > 0 else 0.0
        mid = lo + v / 2
        lo += v
        if v <= 0:
            continue
        cy = G.base - (G.vshare(mid / tot) if G.pct else G.v(mid))
        R._write(R._box(sl, x0, cy - _lh(size) / 2 - 0.02, wd, _lh(size) + 0.04, f"ov_SegCagr{i + 1}",
                        MSO_ANCHOR.MIDDLE),
                 [{"text": lab, "size": size, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER,
                   "color": TC.ACCENT_1 if not lab.startswith("−") else TC.TEXT_1}])
        ctx.track(n, lab, prov)


# ------------------------------------------------------------------ drawing the plan
def _draw_plan(ctx, sl, n, c, G: Grid, P: Plan, size):
    seen: dict = {}
    for op, a in P.ops:
        if op == "total":
            j, text, (x0, y0, x1, y1) = a
            an = MSO_ANCHOR.BOTTOM if not G.horizontal else MSO_ANCHOR.MIDDLE
            al = PP_ALIGN.CENTER if not G.horizontal else PP_ALIGN.LEFT
            tb = R._box(sl, x0 - 0.05, y0, x1 - x0 + 0.1, y1 - y0, f"ov_StackTotal{j + 1}", an)
            tb.text_frame.word_wrap = False
            R._write(tb, [{"text": text, "size": size, "bold": True, "numbers": False, "align": al,
                           "line_spacing": 1.0}])
            ctx.track(n, text, _prov(ctx, c))
        elif op == "cagr_arrow":
            u0, v0, u1, v1, lab, prov = a
            x0, y0 = G.point(u0, v0)
            x1, y1 = G.point(u1, v1)
            ex, ey = R.head_chevron(sl, x0, y0, x1, y1, TC.TEXT_1, size=0.2, name="ov_Head_Cagr")
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            pw = _txt_w(lab, size, True) + PILL_PAD
            vx, vy = x1 - x0, y1 - y0
            L = math.hypot(vx, vy) or 1.0
            # the line stops at the pill's edge on either side (never runs through its text)
            t_ = min(pw / 2 / abs(vx) if vx else 9.0, PILL_H / 2 / abs(vy) if vy else 9.0) * 0.98
            segs = [((x0, y0), (mx - vx * t_, my - vy * t_)), ((mx + vx * t_, my + vy * t_), (ex, ey))]
            if L * (1 - 2 * t_) < 0.05:
                segs = [((x0, y0), (ex, ey))]
            for k_, (p0, p1) in enumerate(segs):
                _line(sl, p0[0], p0[1], p1[0], p1[1], f"ov_CagrArrow{k_ + 1}", TC.TEXT_1, CAGR_PT)
            _pill(ctx, sl, n, mx, my, lab, "ov_CagrLabel", prov, size)
        elif op == "elbow":
            ua, ub, la, lb, run, lab, tag, dashed, arrow, prov = a
            seen[tag] = seen.get(tag, 0) + 1
            sfx = "" if seen[tag] == 1 else f"_{seen[tag]}"      # a second difference arrow: ov_DeltaArrow1_2 ...
            pa, pb = G.point(ua, la), G.point(ub, lb)
            ra, rb = G.point(ua, run), G.point(ub, run)
            color = TC.TEXT_1
            dash = "dash" if dashed else None
            w_ = DIFF_PT
            stem = f"ov_{tag}Arrow" if arrow else f"ov_{tag}"
            _line(sl, pa[0], pa[1], ra[0], ra[1], f"{stem}1{sfx}", color, w_, dash)
            _line(sl, ra[0], ra[1], rb[0], rb[1], f"{stem}2{sfx}", color, w_, dash)
            if arrow:
                ex, ey = R.head_chevron(sl, rb[0], rb[1], pb[0], pb[1], color, size=0.15, name=f"ov_Head_{tag}{sfx}")
                _line(sl, rb[0], rb[1], ex, ey, f"{stem}3{sfx}", color, w_, dash)
            else:
                _line(sl, rb[0], rb[1], pb[0], pb[1], f"{stem}3{sfx}", color, w_, dash)
            mx, my = (ra[0] + rb[0]) / 2, (ra[1] + rb[1]) / 2
            _pill(ctx, sl, n, mx, my, lab, f"ov_{tag}Label{sfx.replace('_', '')}", prov, size)
        elif op == "level":
            _draw_level(ctx, sl, n, G, a, size)
        elif op == "value_line":
            _draw_value_line(ctx, sl, n, G, a, size)
        elif op == "callout":
            _draw_callout(ctx, sl, n, G, a, size)


def _draw_callout(ctx, sl, n, G, a, size):
    u0, v0, du, dv, lines, ua, va, prov = a
    x0, y0, x1, y1 = G.rect(u0, u0 + du, v0, v0 + dv)
    if ua is not None and va is not None and v0 > va + 0.12 and not G.horizontal:
        # the leader: straight down from the box to the category's label, only when nothing stands in between
        if not any(o[0] < ua + 0.03 and o[1] > ua - 0.03 and o[3] > va + 0.05 and o[2] < v0 for o in G._obs
                   if o[4] == "total") and u0 <= ua <= u0 + du:
            (px, py), (qx, qy) = G.point(ua, va + 0.04), G.point(ua, v0)
            _line(sl, px, py, qx, qy, "ov_CalloutLeader", TC.ACCENT_1, 0.75)
    shp = R._fill(sl, x0, y0, x1 - x0, y1 - y0, TC.BACKGROUND_1, "ov_Callout", MSO_SHAPE.RECTANGLE)
    shp.line.color.theme_color = TC.ACCENT_1
    shp.line.width = Pt(1.0)
    R._shape_text(shp, [{"text": " ".join(lines), "size": size, "bold": True, "numbers": False, "color": TC.TEXT_1,
                         "align": PP_ALIGN.LEFT, "line_spacing": 1.0, "prov": prov}], ctx, n,
                  (x0 + 0.1, y0 + 0.05, x1 - x0 - 0.2, y1 - y0 - 0.1), MSO_ANCHOR.MIDDLE)


def _prov(ctx, c):
    return c.get("prov") or getattr(ctx, "slide_prov", None) or ["calc"]


def _breaks(G, y, x0, x1, obs) -> list[tuple[float, float]]:
    """Runs of a horizontal line at slide height y from x0 to x1 that skip every value label it would cross."""
    cuts = []
    for o in obs:
        if o[4] not in ("label", "total"):
            continue
        r = G.rect(o[0], o[1], o[2], o[3])
        if r[1] - 0.04 <= y <= r[3] + 0.04:
            cuts.append((r[0] - 0.04, r[2] + 0.04))
    runs, cur = [], x0
    for a, b in sorted(cuts):
        if b <= cur or a >= x1:
            continue
        if a > cur + 0.05:
            runs.append((cur, a))
        cur = max(cur, b)
    if x1 > cur + 0.05:
        runs.append((cur, x1))
    return runs


def _breaks_v(G, x, y0, y1, obs) -> list[tuple[float, float]]:
    """Runs of a vertical line at slide x from y0 to y1 that skip every value label it would cross (horizontal bars)."""
    cuts = []
    for o in obs:
        if o[4] not in ("label", "total"):
            continue
        r = G.rect(o[0], o[1], o[2], o[3])
        if r[0] - 0.1 <= x <= r[2] + 0.14:                  # a label is set wider than it is measured: keep well clear
            cuts.append((r[1] - 0.04, r[3] + 0.04))
    runs, cur = [], y0
    for a, b in sorted(cuts):
        if b <= cur or a >= y1:
            continue
        if a > cur + 0.05:
            runs.append((cur, a))
        cur = max(cur, b)
    if y1 > cur + 0.05:
        runs.append((cur, y1))
    return runs


def _draw_level(ctx, sl, n, G, a, size):
    j0, j1, which, va, vb, lab, prov = a
    xr = G.px + G.pw + 0.18                                  # the arrow stands right of the bars
    ya, yb = G.base - va, G.base - vb
    for j, yy, wh in ((j0, ya, which[0]), (j1, yb, which[1])):
        i = G._series_index(wh) if wh not in (None, "total") else None
        xs = (G.ubar(j, i) if i is not None and not G.stacked else G.u(j)) + G.bw / 2
        for k_, (p, q) in enumerate(_breaks(G, yy, xs, xr + 0.08, G._obs)):
            _line(sl, p, yy, q, yy, f"ov_LevelLine{j + 1}_{k_ + 1}", TC.TEXT_1, LEVEL_PT, "dash")
    ex, ey = R.head_chevron(sl, xr, ya, xr, yb, TC.TEXT_1, size=0.2, name="ov_Head_Level")
    _line(sl, xr, ya, ex, ey, "ov_ArrowLevel", TC.TEXT_1, CAGR_PT)
    pw = _txt_w(lab, size, True) + PILL_PAD
    _pill(ctx, sl, n, xr + 0.1 + pw / 2, (ya + yb) / 2, lab, "ov_LevelLabel", prov, size)


def _draw_value_line(ctx, sl, n, G, a, size):
    val, lab, tw, prov, auto = a
    # a label that gives the value the line stands at is the chart's own; any other figure in it is read against the chart (P14)
    own = any(abs(v * k - abs(val)) <= h * k + 1e-9 for f in quantity.read(lab) for v, h in zip(f.values, f.halves) for k in (1, 1e3, 1e6, 1e-3, 1e-6))
    called = "ov_ValueLabel" + ("Own" if auto else "" if own else "Said")
    if G.horizontal:
        xv = G.base + G.v(val)
        for k_, (p, q) in enumerate(_breaks_v(G, xv, G.py - 0.05, G.py + G.ph, G._obs)):
            _line(sl, xv, p, xv, q, "ov_ValueLine" + (str(k_ + 1) if k_ else ""), TC.ACCENT_1, VALUE_PT, "lgDash")
        mk = R._fill(sl, xv - 0.07, G.py - 0.22, 0.14, 0.12, TC.TEXT_1, "ov_ValueMark", MSO_SHAPE.ISOSCELES_TRIANGLE)
        mk.rotation = 180
        # centred on the line, but never past the chart's edges: a line near the right end ran its label off the
        # slide ("Market price $40.00", 0.0.39 stress-case page); clamped, it is aligned to the side it meets
        lx = min(max(xv - tw / 2, G.x), G.x + G.w - tw)
        al = PP_ALIGN.CENTER if abs(lx - (xv - tw / 2)) < 0.01 else (PP_ALIGN.RIGHT if lx < xv - tw / 2 else PP_ALIGN.LEFT)
        tb = R._box(sl, lx, G.py - 0.5, tw, 0.27, called, MSO_ANCHOR.BOTTOM)
        tb.text_frame.word_wrap = False
        R._write(tb, [{"text": lab, "size": size, "bold": True, "numbers": False, "color": TC.ACCENT_1,
                       "align": al}], ctx, n)
        ctx.track(n, lab, prov)
        return
    yv = G.base - G.v(val)
    x1 = G.px + G.pw
    for k_, (p, q) in enumerate(_breaks(G, yv, G.px, x1, G._obs)):
        _line(sl, p, yv, q, yv, "ov_ValueLine" + (str(k_ + 1) if k_ else ""), TC.ACCENT_1, VALUE_PT, "lgDash")
    mk = R._fill(sl, x1 + 0.03, yv - 0.083, 0.141, 0.167, TC.TEXT_1, "ov_ValueMark", MSO_SHAPE.ISOSCELES_TRIANGLE)
    mk.rotation = 270                                        # points left, at the line
    lw = min(tw, max(0.6, G.x + G.w - (x1 + 0.2)))
    tb = R._box(sl, x1 + 0.2, yv - 0.3, lw, 0.6, called, MSO_ANCHOR.MIDDLE)
    R._write(tb, [{"text": lab, "size": size, "bold": True, "numbers": False, "color": TC.ACCENT_1,
                   "line_spacing": 1.0}])
    ctx.track(n, lab, prov)


# ------------------------------------------------------------------ category charts
def _wants_grammar(c: dict, kind: str, nser: int) -> bool:
    if kind in ("pct_stacked_column", "pct_stacked_bar") + AREAS:
        return True
    if kind in ("stacked_column", "stacked_bar"):
        return nser >= 2 or any(c.get(k) for k in GRAMMAR + ("cagr", "delta", "target"))
    if any(c.get(k) for k in GRAMMAR) or isinstance(c.get("cagr"), (dict, list)):
        return True
    if style_of(c) == "focus" and kind in ("column", "bar", "line"):
        return True
    return nser > 1 and kind in ("column", "bar", "line") and any(c.get(k) not in (None, False)
                                                                     for k in ("cagr", "delta", "target"))


def handles(c: dict) -> bool:
    """Does this module draw the chart (render._chart draws the rest)?"""
    kind = c.get("kind") or "column"
    if kind in ("pie", "doughnut", "tornado", "combo", "marimekko", "scatter") + EXTRA_KINDS:
        return True
    if kind in NATIVE and kind not in ("waterfall",):
        return _wants_grammar(c, kind, len(c.get("series") or []))
    return False


def draw(ctx, sl, n, c, x, y, w, h, name="Chart"):
    kind = c.get("kind") or "column"
    probs = kind_problems(c)
    if probs:
        raise ValueError("; ".join(probs))
    if kind in EXTRA_KINDS:
        from . import chartextra as CX
        if kind in CX.NATIVE_EXTRA:
            return category(ctx, sl, n, CX.native(c), x, y, w, h, name)
        return CX.draw(ctx, sl, n, c, x, y, w, h, name)
    if kind in ("pie", "doughnut"):
        return pie(ctx, sl, n, c, x, y, w, h, name)
    if kind == "tornado":
        return tornado(ctx, sl, n, c, x, y, w, h, name)
    if kind == "combo":
        return combo(ctx, sl, n, c, x, y, w, h, name)
    if kind == "marimekko":
        return mekko(ctx, sl, n, c, x, y, w, h, name)
    if kind == "scatter":
        return scatter(ctx, sl, n, c, x, y, w, h)
    return category(ctx, sl, n, c, x, y, w, h, name)


def _fmt(dec, usfx):
    f = "#,##0" + ("." + "0" * dec if dec else "")
    pf = PREFIX.get()
    if pf:
        f = f'"{pf}"{f}'
    return f'{f}"{usfx}";-{f}"{usfx}"' if usfx else f'{f};-{f}' if pf else f


def _dec_usfx(c, allv, series=None):
    dec = asked(c, series or [se for se in c.get("series") or [] if isinstance(se, dict)], R._decimals(allv))
    u = str(c.get("unit", "")).strip()
    usfx = {"%": "%", "x": "x", "pp": " pp"}.get(u.lower(), "")
    if c.get("_unit_fmt"):                                 # ("$", "m"): the unit rides on every label
        usfx = c["_unit_fmt"][1]
    return dec, usfx, u


def category(ctx, sl, n, c, x, y, w, h, name="Chart"):
    """Column, bar, stacked, 100% stacked, line and area charts with the annotation grammar."""
    uf = c.get("_unit_fmt")
    token = PREFIX.set(uf[0] if uf else PREFIX.get())
    try:
        return _category(ctx, sl, n, c, x, y, w, h, name)
    finally:
        PREFIX.reset(token)


def _category(ctx, sl, n, c, x, y, w, h, name="Chart"):
    kind = c.get("kind") or "column"
    cats = [str(v) for v in c["categories"]]
    if kind == "bar" and not c.get("_keep_bars") and R._stands_up(kind, cats):
        # 0.0.50: a few short bars stand up as columns, full height, as render._chart and the layout's
        # chart_natural_h already assume; drawn flat here they shrank to 1.7in at the top of a 4.5in panel and left
        # the rest of it empty (the user's Vietnam coffee slide, +13 pp)
        kind = c["kind"] = "column"
    series = [se for se in c["series"] if isinstance(se, dict)]
    allv = [float(v) for se in series for v in se["values"] if _num(v) is not None]
    dec, usfx, u = _dec_usfx(c, allv)
    whole = counted(series, u, kind in STACKED or kind in AREAS)
    pal = palette(c)
    look = MG.read(dict(c, kind=kind), *R.head_of(ctx, c), theme=THEME.get())    # status words, losses, actual and plan
    if kind == "line" or kind in AREAS:
        look.mark = {}
    horizontal = kind in HORIZONTAL
    stacked = kind in STACKED
    nser = len(series)
    totals_on = (stacked and nser >= 2 and c.get("totals", True) is not False) or (stacked and c.get("totals"))
    if kind in PCT and c.get("totals") is None and all(
            abs(sum(_num(se["values"][j]) or 0 for se in series) - 100) < 0.6 for j in range(len(cats))):
        totals_on = False                                  # the values are already shares: "100" says nothing
    # label size from the bar slot (14 pt in the focus style when the labels fit)
    slot = ((w if not horizontal else 3.0) / max(1, len(cats))) * (0.62 if not horizontal else 1.0)
    texts = [fmt_num(v, dec, usfx) for v in allv[:60]]
    if look.mark and not stacked and max(_txt_w(t + " ●", R.T["label"]) for t in texts) > slot / max(1, nser):
        look.mark = {}                                    # no room for a mark beside the figure over a narrow column
    lsize = _label_size(c, slot / (1 if stacked or kind not in ("column", "bar") else max(1, nser)), texts)
    multi = nser > 1
    show_legend = multi and c.get("legend", True) is not False
    if horizontal:                                        # bars keep about 0.4 in thick: the frame fits the data
        x, y, w, h = R._chart_box(kind, len(cats), nser, x, y, w, h)
    # the frame: category labels and the legend below the plot (bars: names on the left)
    names_w = 0.0
    if horizontal:
        names_w = min(w * 0.32, max(_txt_w(cv, lsize) for cv in cats) + 0.15)
    cat_lines = 1
    if not horizontal:
        per = w / max(1, len(cats)) - 0.08
        cat_lines = max(1, min(3, max(math.ceil(_txt_w(cv, lsize) / max(0.3, per)) for cv in cats)))
    # 0.0.41: a legend on top for a chart in a row of peers, so its axis sits on the same line as theirs (under the
    # plot it lifted the baseline 0.36in above its neighbours' in a 2x2)
    leg_top = 0.36 if show_legend and not horizontal and c.get("legend_pos") == "top" else 0.0
    beside = bool(leg_top) and stacked and nser <= 4 and h < BESIDE_H and not c.get("segment_cagr") and all(
        (_num(se["values"][-1]) or 0) > 0 for se in series if se["values"])
    if beside:                                            # a low chart: the legend took a sixth of its height, so each
        leg_top, show_legend = 0.0, False                 # name stands beside its part of the last stack instead
    leg_names = [look.name(i, se.get("name", "")) for i, se in enumerate(series)]
    leg_key = DASH_KEY if look.dash and kind == "line" else 0.5
    leg_rows = 1 if leg_top or not show_legend else _legend_rows(leg_names, lsize, w, leg_key)
    bottom = (0.0 if horizontal else cat_lines * _lh(lsize) + 0.12) + (0.02 + 0.34 * leg_rows if show_legend and not leg_top else 0.0)
    frows = figure_rows(c, cats) if not horizontal else []    # 0.0.42: rows of figures under the categories
    left_ = 0.0
    if frows:
        left_ = min(0.3 * w, max(_txt_w(r["label"], lsize, True) for r in frows) + 0.3)
        bottom += sum(_row_h(r, left_, lsize) for r in frows) + 0.06
    seg = segment_cagr(c, cats, series, kind) if not horizontal else None
    cd = CategoryChartData()
    cd.categories = cats
    fmt = _fmt(dec, usfx)
    for i, se in enumerate(series):
        cd.add_series(look.name(i, se.get("name", "")), [None if _num(v) is None else float(v) for v in se["values"]], fmt)
    gf = sl.shapes.add_chart(NATIVE[kind], Inches(x), Inches(y), Inches(w), Inches(h), cd)
    positive_axis_ids(gf.chart)
    gf.name = name
    ch = gf.chart
    ch.has_title = False
    ch.font.size = Pt(lsize)
    ch.font.color.theme_color = TC.TEXT_1
    plot = ch.plots[0]
    gap = None
    if kind not in ("line",) + AREAS:
        gap = R._gap_for(kind, len(cats), nser, w, h)
        if isinstance(c.get("gap_width"), (int, float)):
            gap = int(c["gap_width"])
        if stacked:
            gap = max(STACK_GAP, gap)
            plot.overlap = 100
        plot.gap_width = gap
    preset = False
    try:                                                  # the user's slide library: a chart preset of this kind styles
        if c.get("_no_preset"):
            raise ValueError("a company template styles its own charts")
        from .library import style_chart                  # it (series colours as theme slots, gap); the numbers, format
        if c.get("_histogram"):                           # touching bars: a histogram is native only (library.STYLE_BORROW)
            raise ValueError("histogram bars touch")
        preset = bool(style_chart(sl, gf, kind, nser, "gap" if c.get("_sign_colors") or look else None))   # and labels stay the deck's own. Before the layout, so the
    except Exception:                                     # noqa: BLE001 - annotations use the preset's gap
        preset = False
    if preset and gap is not None:
        own, gap = gap, plot.gap_width
        if horizontal and not c.get("gap_width") and gap > own * 1.3:
            # 0.0.50: horizontal bars borrow a column preset's gap (219 and up), which drew 0.15in slivers with an
            # inch of air between two bars (the user's Vietnam coffee slide). The frame is already sized for ~0.4in
            # bars (_chart_box), so the bars keep about that thickness.
            # A frame with taller slots (_bar_slot) gives the bars the room, not the air: up to 0.45in thick.
            thick = (h * 0.85 / max(1, len(cats)) / (0.45 * max(1, nser if kind == "bar" else 1)) - 1) * 100
            gap = plot.gap_width = int(min(own * 1.3, max(130, thick)))
        if look.mark and stacked and not horizontal and not c.get("gap_width"):
            gap = plot.gap_width = max(STACK_GAP, min(gap, 120))      # room for the figure and its status mark
        c["_gap"] = gap / 100
    gapf = (gap if gap is not None else 0) / 100
    va = ch.value_axis
    va.has_major_gridlines = False
    va.visible = False
    ca = ch.category_axis
    if horizontal:                                        # 0.0.40: a label taller than its row is hidden by the renderer (every
        lsize = min(lsize, R._bar_label_size(cats, w, h))     # second stress case on the Harbor deck); 0.0.53: the values too
    ca.tick_labels.font.size = Pt(lsize)
    ca.format.line.color.theme_color = TC.TEXT_1
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    if horizontal:
        ca.reverse_order = True
    else:
        _horizontal_ticks(ca)
    # value range
    pct = kind in PCT
    if pct:
        top_val, mn = 1.0, 0.0
    else:
        if stacked or kind in ("stacked_area",):
            cols = list(zip(*[[_num(v) or 0.0 for v in se["values"]] for se in series]))
            top_val = max([sum(v for v in col if v > 0) for col in cols] + [0.0])
            low = min([sum(v for v in col if v < 0) for col in cols] + [0.0])
        else:
            top_val = max(allv + [0.0])
            low = min(allv + [0.0])
        if c.get("_shared_max"):
            top_val = max(top_val, float(c["_shared_max"]))
        mn = low * (1.35 if c.get("_sign_colors") else 1.12) if low < 0 else 0.0
    # the annotation room, found by trying: the plot shrinks from the top until everything fits the frame
    prov = _prov(ctx, c)
    right_ = 0.0
    if kind in AREAS:                                     # the last period's values stand right of the plot
        right_ = max(_txt_w(fmt_num(v, dec, usfx), lsize, True) for v in allv) + 0.2
    if beside:
        right_ = max(_txt_w(look.name(i, se.get("name", "")), lsize) for i, se in enumerate(series)) + 0.12
    if seg:                                               # the growth of each segment stands right of the last stack
        right_ = max(right_, max(_txt_w(t_, lsize, True) for t_ in [seg["head"], seg["period"]] + seg["labels"])
                     + 0.3)
    reserve = 0.05 + leg_top
    if horizontal and (isinstance(c.get("value_line"), dict) or _num(c.get("target")) is not None):
        reserve = 0.6                                     # a vertical value line carries its label above the plot
    best = None
    for _ in range(14):
        fr_x = (names_w / w) if horizontal else 0.01 + left_ / w
        fr_w = 1 - fr_x - 0.01 - right_ / w
        fr_y = reserve / h
        fr_h = 1 - fr_y - bottom / h - 0.01
        if fr_h <= 0.25:
            break
        plot_len = (w * fr_w) if horizontal else (h * fr_h)
        room = _lh(lsize) + 0.08
        if horizontal:
            room = max(_txt_w(t, lsize, stacked) for t in texts or ["0"]) + 0.1
        if pct or top_val <= 0:
            M = 1.0 if pct else 1.0
        else:
            M = top_val / max(0.35, 1 - room / plot_len) if kind not in AREAS else top_val * 1.02
        if mn < 0:
            M = max(M, 0.0)
        G = Grid(kind, cats, series, x, y, w, h, gapf, (fr_x, fr_y, fr_w, fr_h), M, mn, lsize, dec, usfx,
                 totals_on and kind not in AREAS)
        G.shares = bool(c.get("shares")) and G.stacked and not G.pct
        G.line = _num(c["value_line"].get("value")) if isinstance(c.get("value_line"), dict) else _num(c.get("target"))
        P = plan_annotations(ctx, sl, n, c, G, prov)
        far = (G.base - P.reach) if not horizontal else (G.base + P.reach)
        over = (y + leg_top + 0.02 - far) if not horizontal else (far - (x + w - 0.02 - P.right))
        need_right = P.right
        best = (G, P, (fr_x, fr_y, fr_w, fr_h), M)
        if need_right > right_ + 0.01:
            right_ = need_right
            continue
        if over <= 0.005:
            break
        if horizontal:
            right_ += over + 0.02
        else:
            reserve += over + 0.02
    if best is None:                                      # the frame left no plot at all: say so (the caller
        raise ValueError(f"the chart's frame ({w:.1f} x {h:.1f}in) is too small for its plot")   # shows figures)
    G, P, (fr_x, fr_y, fr_w, fr_h), M = best
    pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
    _manual_layout(pa, fr_x, fr_y, fr_w, fr_h)
    if pct:
        va.minimum_scale, va.maximum_scale = 0, 1
    else:
        va.minimum_scale, va.maximum_scale = (mn if mn < 0 else 0), M
    if show_legend:
        _legend_at(ch, 0.0, (0.02 / h) if leg_top else 1 - 0.34 * leg_rows / h, 1.0, (0.34 * leg_rows - 0.04) / h, lsize,
                   leg_names, w, key=leg_key)
    else:
        ch.has_legend = False
    # series colours and labels
    hl = {str(v) for v in c.get("highlight_categories") or []}
    focus_i = _focus_series(c, series)
    for i, s in enumerate(plot.series):
        col = pal[(i - focus_i) % len(pal)] if style_of(c) == "focus" else pal[i % len(pal)]
        own = preset and not look and kind != "line" and _preset_fill(s)
        col = look.fill.get(i) or look.positive or col
        if own:                                           # keep the preset's colour; labels read on it
            col = own
        if kind == "line":
            MG.ink(s.format.line.color, col)
            s.format.line.width = Pt(2)
            s.smooth = False
            MG.fill(s.marker.format.fill, col)
        else:
            if not own:                                   # a preset that set no fill on this series left it to the
                MG.fill(s.format.fill, col)                # app's default colours (a pale accent 2 under white labels)
            if stacked or kind in AREAS:
                s.format.line.color.theme_color = TC.BACKGROUND_1      # white separators
                s.format.line.width = Pt(0.75)
            if kind == "area" and nser == 1 and not own:  # one series: a light field under a line in the accent. A
                _light_area(s, pal[0] if c.get("_palette") else TC.ACCENT_1)   # solid dark one filled the page
            if nser == 1 and hl and c.get("_context_color") is not None:
                s.format.fill.solid()                      # a company template: the series keeps its own accent and
                s.format.fill.fore_color.theme_color = pal[0]          # the bars that are not the subject go quiet
                for j, cv in enumerate(cats):
                    f = s.points[j].format
                    f.fill.solid()
                    f.fill.fore_color.theme_color = pal[0] if cv in hl else c["_context_color"]
            elif nser == 1 and hl:
                s.format.fill.solid()
                s.format.fill.fore_color.theme_color = TC.ACCENT_5 if style_of(c) == "classic" else TC.ACCENT_6
                for j, cv in enumerate(cats):
                    if cv in hl:
                        f = s.points[j].format
                        f.fill.solid()
                        f.fill.fore_color.theme_color = look.positive or TC.ACCENT_1
        if c.get("_sign_colors") and nser == 1:            # a diverging bar: gains in the accent, losses in their own colour
            s.invert_if_negative = False
            for j, v in enumerate(series[0]["values"]):
                if _num(v) is not None:
                    f = s.points[j].format
                    f.fill.solid()
                    f.fill.fore_color.theme_color = pal[0] if (style_of(c) == "focus" or c.get("_palette")) \
                        else look.positive or TC.ACCENT_1
                    if v < 0:                              # a grey, never a second blue beside the first; a loss is red
                        f.fill.fore_color.theme_color = c.get("_neg_color", TC.ACCENT_6)   # (look.paint below)
        if c.get("_neg_color") is not None and not c.get("_sign_colors") and kind not in ("line",) + AREAS:
            for j, v in enumerate(series[i]["values"]):        # a company template keeps one colour for negative numbers
                if _num(v) is not None and v < 0:
                    f = s.points[j].format
                    f.fill.solid()
                    f.fill.fore_color.theme_color = c["_neg_color"]
        look.paint(s, i)
        _series_labels(s, i, kind, G, series, {"dark": TC.ACCENT_5, "light": TC.TEXT_2}.get(series[i].get("label_ink") or c.get("label_ink"), col),
                       lsize, dec, usfx, whole_format(fmt) if whole[i] else fmt, hl, look.mark.get(i, ""))   # label_ink: a re-layout flips the label colour on a fill that hid it
    _draw_plan(ctx, sl, n, c, G, P, lsize)
    if beside:
        _names_beside(sl, G, [dict(se, name=look.name(i, se.get("name", ""))) for i, se in enumerate(series)], lsize)
    if frows:
        _draw_figure_rows(ctx, sl, n, c, G, frows, lsize, cat_lines, left_)
    if seg:
        _draw_segment_cagr(ctx, sl, n, c, G, seg, lsize)
    if kind in AREAS:
        _area_labels(ctx, sl, n, c, G, plot, lsize)
    R._alt(gf, c.get("alt") or f"{kind.replace('_', ' ')} chart of "
           f"{', '.join(str(se.get('name', '')) for se in series)} ({c.get('unit', '')})")
    return gf


def _names_beside(sl, G: Grid, series, size) -> None:
    """Each series' name right of its part of the last stack, never closer than a line to the name under it."""
    lo, floor, j = 0.0, G.base + 1.0, len(G.cols) - 1
    x = G.u(j) + G.bw / 2 + 0.1
    for i, se in enumerate(series):
        v = _num(se["values"][j]) or 0.0
        cy = min(G.base - (G.vshare((lo + v / 2) / (sum(q or 0.0 for q in G.cols[j]) or 1.0)) if G.pct else G.v(lo + v / 2)), floor - _lh(size))
        lo, floor = lo + v, cy
        R._write(R._box(sl, x, cy - _lh(size) / 2 - 0.01, G.x + G.w - x, _lh(size) + 0.02, f"ov_SeriesName{i + 1}", MSO_ANCHOR.MIDDLE),
                 [{"text": str(se.get("name", "")), "size": size, "numbers": False}])


def _light_area(s, col) -> None:
    s.format.fill.solid()
    s.format.fill.fore_color.theme_color = col
    clr = s.format.fill._xPr.find(".//" + qn("a:schemeClr"))
    clr.append(clr.makeelement(qn("a:alpha"), {"val": "22000"}))
    s.format.line.color.theme_color = col
    s.format.line.width = Pt(1.75)


def _area_labels(ctx, sl, n, c, G, plot, lsize):
    """Each band's value (or share) at the last period, right of the plot at the band's middle."""
    j = max(jj for jj in range(G.k) if any(v is not None for v in G.cols[jj]))
    acc = 0.0
    x0 = G.px + G.pw + 0.06
    prov = _prov(ctx, c)
    for i, v in enumerate(G.cols[j]):
        if v is None:
            continue
        if G.kind == "area":
            lo_, hi_ = v, v
        else:
            lo_, hi_ = acc, acc + v
            acc += v
        if G.kind == "pct_stacked_area":
            mid = (lo_ + hi_) / 2 / (G.tot[j] or 1)
            yy = G.base - mid * G.L
            text = f"{v / (G.tot[j] or 1) * 100:.0f}%"
        else:
            yy = G.base - G.v((lo_ + hi_) / 2)
            text = fmt_num(v, G.dec, G.usfx)
        tb = R._box(sl, x0, yy - 0.14, G.x + G.w - x0, 0.28, f"ov_AreaLabel{i + 1}", MSO_ANCHOR.MIDDLE)
        tb.text_frame.word_wrap = False
        R._write(tb, [{"text": text, "size": lsize, "bold": True, "numbers": False}])
        ctx.track(n, text, prov)


def _focus_series(c, series) -> int:
    f = c.get("focus_series")
    if isinstance(f, int) and 0 <= f < len(series):
        return f
    names = [str(se.get("name", "")).strip().lower() for se in series]
    if f is not None and str(f).strip().lower() in names:
        return names.index(str(f).strip().lower())
    return next((i for i, se in enumerate(series) if se.get("highlight")), 0)


LINE_CROWD = 0.06   # two line labels on one period closer than this share of the value range would overprint


def line_label_gap(allv, h, lsize, axis_lo=None) -> float:
    """The difference in value under which two labels of a line chart h inches high touch: a label's height, on the scale
    the chart is really drawn at (from zero unless the axis starts higher)."""
    lo = axis_lo if axis_lo is not None else min(0.0, min(allv))
    return 1.25 * lsize / 72 / max(0.6, h - 0.75) * ((max(allv) - lo) * 1.1 or 1.0)


def _crowded_line_label(series, i, j, gap=None):
    """None when series i's label at period j stands clear of every other line's; else "above" (the top of a
    crowded group), "below" (its bottom) or "drop" (in between)."""
    vs = [(k, _num((se.get("values") or [None] * (j + 1))[j]) if j < len(se.get("values") or []) else None)
          for k, se in enumerate(series)]
    allv = [_num(v) for se in series for v in se.get("values") or [] if _num(v) is not None]
    me = dict(vs).get(i)
    if me is None or len(allv) < 2:
        return None
    gap_, gap = gap, max(gap or 0.0, LINE_CROWD * ((max(allv) - min(allv)) or 1.0))
    if gap_ and len(series) == 2:                          # two lines: the upper one's values above it, the lower one's
        gap = float("inf")                                 # below, so they never meet in between nor cross a line
    group = sorted((v, k) for k, v in vs if v is not None and abs(v - me) < gap)
    if len(group) < 2:
        return None
    return "above" if group[-1][1] == i else "below" if group[0][1] == i else "drop"


def _point_label_pos(pt, fmt, lsize, pos):
    dl = pt.data_label
    dl.show_value = True
    dl.number_format = fmt
    dl.number_format_is_linked = False
    dl.position = pos
    dl.font.size = Pt(lsize)
    dl.font.color.theme_color = TC.TEXT_1


def _side_label(pt, fmt, lsize, side, color):
    """A column's value label turned on its side (reading upward): inside the bar's top, or just above it."""
    _point_label_pos(pt, fmt, lsize, XL_LABEL_POSITION.INSIDE_END if side == "in" else XL_LABEL_POSITION.OUTSIDE_END)
    pt.data_label.font.color.theme_color = color
    try:
        bp = pt.data_label._get_or_add_dLbl().get_or_add_txPr().find(qn("a:bodyPr"))   # the point's own label
        if bp is not None:
            bp.set("rot", "-5400000")
            bp.set("vert", "horz")
            bp.set("wrap", "none")
    except Exception:  # noqa: BLE001, S110 - styling only
        pass


def _preset_fill(s):
    """The theme slot a library preset filled this series with, or None when it set no plain solid fill."""
    try:
        if s.format.fill.type != 1:                        # MSO_FILL.SOLID
            return None
        fc = s.format.fill.fore_color
        return fc.theme_color if fc.type == 2 and not fc.brightness else None   # MSO_COLOR_TYPE.SCHEME, no tint
    except (AttributeError, TypeError, ValueError):
        return None


def _series_labels(s, i, kind, G, series, col, lsize, dec, usfx, fmt, hl, mark=""):
    vals = [_num(v) for v in series[i]["values"]]
    dls = s.data_labels
    if kind in ("column", "bar"):
        dls.show_value = True
        dls.number_format = fmt = f'{fmt}" {mark}"' if mark else fmt
        dls.number_format_is_linked = False
        dls.font.size = Pt(lsize)
        dls.font.color.theme_color = TC.TEXT_1
        dls.position = XL_LABEL_POSITION.OUTSIDE_END
        R._no_wrap(dls)
        for j in range(len(vals)):
            side = G.vlab.get((j, i))
            if side:
                _side_label(s.points[j], fmt, lsize, side, ink(col) if side == "in" else TC.TEXT_1)
            elif (j, i) in G.inside:
                _point_label_pos(s.points[j], fmt, lsize, XL_LABEL_POSITION.INSIDE_END)
                own = s.points[j].format.fill              # a bar picked out has a colour of its own
                if own.type is None:                       # asking for it gives the bar an empty look: the series' one is said again
                    MG.fill(own, col)
                s.points[j].data_label.font.color.theme_color = ink(own.fore_color.theme_color if own.type == 1 and own.fore_color.type == 2 else col)
        return
    if kind == "line":
        dls.show_value = True
        dls.number_format = fmt
        dls.number_format_is_linked = False
        dls.font.size = Pt(lsize)
        dls.font.color.theme_color = TC.TEXT_1
        lower = i > 0 and sum(1 for a_, b_ in zip(vals, [_num(v) for v in series[0]["values"]])
                              if a_ is not None and b_ is not None and a_ < b_) > len(vals) / 2
        dls.position = XL_LABEL_POSITION.BELOW if lower else XL_LABEL_POSITION.ABOVE   # two lines never stack
        R._no_wrap(dls)                                                            # their labels on one point
        keep = set(range(len(vals)))
        if len(vals) > 8:                                  # long series: the points the story needs, not all
            nums = [(j, v) for j, v in enumerate(vals) if v is not None]
            keep = {nums[0][0], nums[-1][0], max(nums, key=lambda t: t[1])[0], min(nums, key=lambda t: t[1])[0]}
            keep |= {j for j, cv in enumerate(G.cats) if cv in hl}
            for j, v in enumerate(vals):
                if j not in keep and v is not None:
                    _delete_label(s.points[j])
        for j in sorted(keep):                             # lines that meet ("133" over "131"): the top label above, the bottom one
            pos = _crowded_line_label(series, i, j, G.lh * (G.M - G.mn) / G.ph)   # below, any between them dropped
            if pos == "drop":
                _delete_label(s.points[j])
            elif pos:
                _point_label_pos(s.points[j], fmt, lsize, XL_LABEL_POSITION.ABOVE if pos == "above"
                                 else XL_LABEL_POSITION.BELOW)
        return
    if kind in AREAS:                                      # labelled right of the last period (_area_labels)
        return
    # stacked and 100% stacked: inside the segment, only where it fits; a share on a 100% chart
    dls.show_value = True                                  # the series' labels are on (each point below is set or deleted)
    dls.number_format = f'{fmt}" {mark}"' if mark else fmt
    dls.number_format_is_linked = False
    dls.position = XL_LABEL_POSITION.CENTER

    def segs(z):                                           # (j, text, fits) for every non-zero segment at size z
        out = []
        for j, v in enumerate(vals):
            if v is None or v == 0:
                continue
            if G.pct:
                share = v / G.tot[j] if G.tot[j] else 0
                text, seg = f"{share * 100:.0f}%", share * G.L
            else:
                text, seg = fmt_num(v, dec, usfx), G.v(abs(v))
            opts = [text]
            if getattr(G, "shares", False) and G.tot[j] and v > 0:   # "120 (28%)": the value and its share of the stack
                opts.insert(0, f"{text} ({v / G.tot[j] * 100:.0f}%)")
            if mark:                                       # the status mark beside the figure, wherever both fit
                opts = [f"{t} {mark}" for t in opts] + opts
            lh = G.lh * z / lsize + 0.02
            for t in opts:
                tw = _txt_w(t, z) + 0.06
                along, across = (tw, lh) if G.horizontal else (lh, tw)
                if seg >= along and G.bw >= across:
                    break
            out.append((j, t, seg >= along and G.bw >= across))
        return out
    # 0.0.41: a series is labelled whole: up to two points smaller when that lets every segment carry its number
    # (a row of numbers with one gap read as missing data in a condensed 2x2), else the ones that fit at full size
    z = next((z for z in (lsize, lsize - 1, lsize - 2) if z >= 8 and all(f for _, _, f in segs(z))), lsize)
    dls.font.size = Pt(z)
    dls.font.color.theme_color = ink(col)
    for j, v in enumerate(vals):
        if v == 0:
            _delete_label(s.points[j])
    for j, text, fits in segs(z):
        if fits:
            _point_text(s.points[j], text, z, ink(col), False, XL_LABEL_POSITION.CENTER)
        else:
            _delete_label(s.points[j])


# ------------------------------------------------------------------ pie and doughnut
SLIVER = 0.035         # the share under which a slice holds no label


def pie(ctx, sl, n, c, x, y, w, h, name="Chart", hole=None):
    kind = c.get("kind")
    cats = [str(v) for v in c["categories"]]
    vals = [float(v) for v in c["series"][0]["values"]]
    tot = sum(vals) or 1.0
    if c.get("legend", True) is not False and "%" in str(c.get("unit") or "") and abs(tot - 100) < 1.5:
        cats = [f"{cv} {v:g}%" if v / tot < SLIVER else cv for cv, v in zip(cats, vals)]   # a slice too thin for its label says
    #                                                                      its share in the legend, never nowhere
    look = MG.read(c, *R.head_of(ctx, c), theme=THEME.get())
    cats = [look.cat(j, cv) for j, cv in enumerate(cats)]
    lsize = _label_size(c, 9.0, ["100%"]) if style_of(c) == "focus" else R.T["label"]
    legend = c.get("legend", True) is not False
    leg_h = 0.0
    if legend:
        row = sum(_txt_w(cv, lsize) + 0.5 for cv in cats)
        leg_h = 0.34 * max(1, math.ceil(row / max(1.0, w - 0.2)))
    d = min(w - 0.1, h - leg_h - 0.1)
    cd = CategoryChartData()
    cd.categories = cats
    cd.add_series(c["series"][0].get("name", ""), vals)
    gx = x + (w - d) / 2
    y = y + max(0.0, (h - d - leg_h - 0.05) / 2)            # centred in its area
    gf = sl.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT if kind == "doughnut" else XL_CHART_TYPE.PIE,
                             Inches(x), Inches(y), Inches(w), Inches(d + leg_h + 0.05), cd)
    gf.name = name
    ch = gf.chart
    ch.has_title = False
    ch.font.size = Pt(lsize)
    ch.font.color.theme_color = TC.TEXT_1
    pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
    total_h = d + leg_h + 0.05
    _manual_layout(pa, (gx - x) / w, 0.0, d / w, d / total_h)
    if legend:
        _legend_at(ch, 0.0, (d + 0.08) / total_h, 1.0, (leg_h - 0.04) / total_h, lsize, cats, w)
    else:
        ch.has_legend = False
    plot = ch.plots[0]
    plot.vary_by_categories = True
    if kind == "doughnut":
        hs = pa.find(".//" + qn("c:holeSize"))
        hole = int(hole or c.get("hole") or 65)
        if hs is None:
            dn = pa.find(qn("c:doughnutChart"))
            hs = dn.makeelement(qn("c:holeSize"), {})
            dn.append(hs)
        hs.set("val", str(max(10, min(90, hole))))
    fa = pa.find(".//" + qn("c:firstSliceAng"))
    if fa is not None:
        fa.set("val", "0")
    ser = plot.series[0]
    hl = {str(v) for v in c.get("highlight_categories") or []}
    focus = next((j for j, cv in enumerate(c["categories"]) if str(cv) in hl), 0)
    order = [focus] + [j for j in range(len(cats)) if j != focus]
    colors = {}
    for k_, j in enumerate(order):
        colors[j] = SLICE[k_ % len(SLICE)]
    if isinstance(c.get("_colors"), list) and len(c["_colors"]) >= len(cats):   # a layout's own legend swatches
        colors = {j: c["_colors"][j] for j in range(len(cats))}
    colors.update({j: col for (_, j), col in look.point.items()})
    centre = R._txt(c.get("center") or "").strip() if kind == "doughnut" else ""
    said = next((j for j in range(len(cats)) if centre and centre == f"{vals[j] / tot * 100:.0f}%"), None)
    named = None                                          # "46% institutional": the share and what it is of
    if said is None and centre:
        m = re.match(r"\s*(\d+(?:\.\d+)?)\s*%", centre)
        if m:
            named = next((j for j in range(len(cats)) if abs(float(m.group(1)) - vals[j] / tot * 100) < 0.6), None)
    for j in range(len(cats)):
        pt = ser.points[j]
        MG.fill(pt.format.fill, colors[j])
        pt.format.line.color.theme_color = TC.BACKGROUND_1
        pt.format.line.width = Pt(1.5)
        share = vals[j] / tot
        text = f"{share * 100:.0f}%"
        if abs(tot - 100) < 1.5 and "%" in str(c.get("unit") or ""):   # the figure as given: 96.5% said "96%" beside a legend
            text = f"{vals[j]:.{int(round(vals[j], 1) != round(vals[j]))}f}%"       # that says 2.5%, and 68% said "69%"
        if share < SLIVER or j in (said, named):          # the centre already names this slice's share
            _delete_label(pt)
            continue
        inside = ink(colors[j]) if isinstance(colors[j], str) else TC.BACKGROUND_1 if colors[j] in DARK else TC.TEXT_1
        if j in look.cat_mark and share >= 0.1:
            text = f"{text} {look.cat_mark[j]}"
        _point_text(pt, text, lsize, inside, True,
                    XL_LABEL_POSITION.CENTER if kind == "pie" else None)
    if c.get("center") and kind == "doughnut":
        cx, cy = gx + d / 2, y + d / 2
        r_in = d / 2 * (hole or 65) / 100
        tb = R._box(sl, cx - r_in * 0.9, cy - r_in * 0.6, r_in * 1.8, r_in * 1.2, "ov_DonutCentre", MSO_ANCHOR.MIDDLE)
        paras = [{"text": R._txt(c["center"]), "size": lsize + (6 if said is not None else 0), "bold": True,
                  "numbers": False, "align": PP_ALIGN.CENTER}]
        if said is not None:                              # "52%" alone in the hole: say what it is a share of
            paras.append({"text": cats[said], "size": max(10, lsize - 1), "numbers": False, "align": PP_ALIGN.CENTER})
        R._write(tb, paras, ctx, n)
    R._alt(gf, c.get("alt") or f"{kind} chart: " + "; ".join(f"{cv} {v / tot * 100:.0f}%" for cv, v in zip(cats, vals)))
    return gf


def ring(ctx, sl, n, share: float, cx: float, cy: float, d: float, name: str, color=TC.ACCENT_1):
    """A KPI ring: a native doughnut with hole 90, the share in the accent and the rest in pale grey."""
    share = max(0.0, min(1.0, share))
    cd = CategoryChartData()
    cd.categories = ["value", "rest"]
    cd.add_series("share", [share, 1 - share])
    gf = sl.shapes.add_chart(XL_CHART_TYPE.DOUGHNUT, Inches(cx - d / 2), Inches(cy - d / 2), Inches(d), Inches(d), cd)
    gf.name = name
    ch = gf.chart
    ch.has_title = False
    ch.has_legend = False
    pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
    _manual_layout(pa, 0.0, 0.0, 1.0, 1.0)
    hs = pa.find(".//" + qn("c:holeSize"))
    if hs is not None:
        hs.set("val", "90")
    fa = pa.find(".//" + qn("c:firstSliceAng"))
    if fa is not None:
        fa.set("val", "0")
    plot = ch.plots[0]
    plot.vary_by_categories = True
    for j, col in enumerate((color, TC.BACKGROUND_2)):
        pt = plot.series[0].points[j]
        pt.format.fill.solid()
        pt.format.fill.fore_color.theme_color = col
        pt.format.line.fill.background()
    plot.has_data_labels = False
    R._alt(gf, f"ring: {share * 100:.0f}%")
    return gf


# ------------------------------------------------------------------ tornado
def tornado(ctx, sl, n, c, x, y, w, h, name="Chart"):
    """Two bar charts mirrored on one scale, the category names in the centre column, series names on top."""
    cats = [str(v) for v in c["categories"]]
    sa, sb = c["series"][0], c["series"][1]
    va_ = [_num(v) for v in sa["values"]]
    vb_ = [_num(v) for v in sb["values"]]
    allv = [abs(v) for v in va_ + vb_ if v is not None]
    dec, usfx, u = _dec_usfx(c, [v for v in va_ + vb_ if v is not None])
    lsize = R.T["label"] if style_of(c) != "focus" else 14
    head = _lh(lsize) + 0.12
    mid_w = min(w * 0.28, max(_txt_w(cv, lsize) for cv in cats) + 0.52)
    side = (w - mid_w) / 2
    k = len(cats)
    ph = min(h - head, k * R.BAR_SLOT_MAX * 1.6)          # four drivers: wider rows, not a chart in the upper half
    lab_w = max(_txt_w(fmt_num(v, dec, usfx), lsize) for v in allv) + 0.12
    M = max(allv) / max(0.4, 1 - lab_w / side) if allv else 1.0
    pal = palette(c)
    cols = (pal[1], pal[0]) if style_of(c) == "focus" else (TC.TEXT_2, TC.ACCENT_1)
    gfs = []
    for j_, (se, vals, sx, left) in enumerate(((sa, va_, x, True), (sb, vb_, x + side + mid_w, False))):
        cd = CategoryChartData()
        cd.categories = cats
        cd.add_series(se.get("name", ""), [None if v is None else abs(v) for v in vals], _fmt(dec, usfx))
        gf = sl.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(sx), Inches(y + head), Inches(side),
                                 Inches(ph), cd)
        positive_axis_ids(gf.chart)
        gf.name = f"{name}_{'L' if left else 'R'}"
        ch = gf.chart
        ch.has_title = False
        ch.has_legend = False
        ch.font.size = Pt(lsize)
        pa = ch._chartSpace.find(".//" + qn("c:plotArea"))
        _manual_layout(pa, 0.0, 0.0, 1.0, 1.0)
        plot = ch.plots[0]
        plot.gap_width = 60
        ca = ch.category_axis
        ca.reverse_order = True
        ca.tick_label_position = XL_TICK_LABEL_POSITION.NONE
        ca.format.line.color.theme_color = TC.TEXT_1
        ca.format.line.width = Pt(0.75)
        vax = ch.value_axis
        vax.visible = False
        vax.has_major_gridlines = False
        vax.minimum_scale, vax.maximum_scale = 0, M
        if left:
            vax.reverse_order = True
        s = plot.series[0]
        s.format.fill.solid()
        s.format.fill.fore_color.theme_color = cols[j_]
        for j, v in enumerate(vals):
            if v is None:
                continue
            _point_text(s.points[j], fmt_num(v, dec, usfx), lsize, TC.TEXT_1, False, XL_LABEL_POSITION.OUTSIDE_END)
        R._alt(gf, f"tornado, {'left' if left else 'right'} half: {se.get('name', '')}")
        gfs.append(gf)
        hb = R._box(sl, sx, y, side, head - 0.06, f"ov_TornadoHead{j_ + 1}", MSO_ANCHOR.BOTTOM)
        R._write(hb, [{"text": R._txt(se.get("name")), "size": lsize, "bold": True, "numbers": False,
                       "align": PP_ALIGN.RIGHT if left else PP_ALIGN.LEFT}], ctx, n)
    band = ph / k
    for j, cv in enumerate(cats):
        tb = R._box(sl, x + side + 0.2, y + head + band * j, mid_w - 0.4, band, f"ov_TornadoName{j + 1}",
                    MSO_ANCHOR.MIDDLE)
        R._write(tb, [{"text": cv, "size": lsize, "numbers": False, "align": PP_ALIGN.CENTER,
                       "line_spacing": 1.0}], ctx, n)
    prov = _prov(ctx, c)
    for v in va_ + vb_:
        if v is not None:
            ctx.track(n, fmt_num(v, dec, usfx), prov)
    return gfs[0]


# ------------------------------------------------------------------ combo: columns + a line on a secondary axis
def combo(ctx, sl, n, c, x, y, w, h, name="Chart"):
    cats = [str(v) for v in c["categories"]]
    series = [se for se in c["series"] if isinstance(se, dict)]
    line_i = [i for i, se in enumerate(series) if str(se.get("kind") or "").lower() == "line"]
    bar_i = [i for i in range(len(series)) if i not in line_i]
    bars = [series[i] for i in bar_i]
    lines = [series[i] for i in line_i]
    bv = [float(v) for se in bars for v in se["values"] if _num(v) is not None]
    lv = [float(v) for se in lines for v in se["values"] if _num(v) is not None]
    dec, usfx, u = _dec_usfx(c, bv, bars)
    lunit = str(lines[0].get("unit") or "").strip()
    lsfx = {"%": "%", "x": "x", "pp": " pp"}.get(lunit.lower(), "")
    ldec = asked(lines[0], lines, R._decimals(lv))
    lsize = R.T["label"] if style_of(c) != "focus" else 14
    cd = CategoryChartData()
    cd.categories = cats
    for se in bars + lines:
        f = _fmt(ldec, lsfx) if se in lines else _fmt(dec, usfx)
        cd.add_series(se.get("name", ""), [None if _num(v) is None else float(v) for v in se["values"]], f)
    stacked = bool(c.get("stacked")) and len(bars) > 1
    gf = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED if stacked else XL_CHART_TYPE.COLUMN_CLUSTERED,
                             Inches(x), Inches(y), Inches(w), Inches(h), cd)
    positive_axis_ids(gf.chart)
    gf.name = name
    ch = gf.chart
    ch.has_title = False
    ch.font.size = Pt(lsize)
    va = ch.value_axis                                     # the primary axis first: python-pptx finds the last
    va.has_major_gridlines = False                         # value axis once the secondary one is in
    va.visible = False
    btop = max(bv + [0.0]) if not stacked else max(sum(_num(se["values"][j]) or 0 for se in bars)
                                                     for j in range(len(cats)))
    va.minimum_scale, va.maximum_scale = 0, (btop / 0.66 if btop > 0 else 1)
    cs = ch._chartSpace
    pa = cs.find(".//" + qn("c:plotArea"))
    bar = pa.find(qn("c:barChart"))
    sers = bar.findall(qn("c:ser"))
    lc = bar.makeelement(qn("c:lineChart"), {})
    lc.append(lc.makeelement(qn("c:grouping"), {"val": "standard"}))
    lc.append(lc.makeelement(qn("c:varyColors"), {"val": "0"}))
    for ser in sers[len(bars):]:
        bar.remove(ser)
        for tag in ("c:invertIfNegative", "c:shape", "c:pictureOptions"):
            for e in ser.findall(qn(tag)):
                ser.remove(e)
        mk = ser.makeelement(qn("c:marker"), {})
        mk.append(mk.makeelement(qn("c:symbol"), {"val": "circle"}))
        mk.append(mk.makeelement(qn("c:size"), {"val": "6"}))
        anchor = ser.find(qn("c:spPr")) if ser.find(qn("c:spPr")) is not None else ser.find(qn("c:tx"))
        anchor.addnext(mk)
        ser.append(ser.makeelement(qn("c:smooth"), {"val": "0"}))
        lc.append(ser)
    lc.append(lc.makeelement(qn("c:marker"), {"val": "1"}))
    lc.append(lc.makeelement(qn("c:axId"), {"val": "70001"}))
    lc.append(lc.makeelement(qn("c:axId"), {"val": "70002"}))
    bar.addnext(lc)
    axes = [e for e in pa if e.tag in (qn("c:catAx"), qn("c:valAx"), qn("c:dateAx"))]
    last = axes[-1]
    cat2 = last.makeelement(qn("c:catAx"), {})
    for tag, attrs in (("c:axId", {"val": "70001"}), ("c:scaling", None), ("c:delete", {"val": "1"}),
                       ("c:axPos", {"val": "b"}), ("c:majorTickMark", {"val": "none"}),
                       ("c:minorTickMark", {"val": "none"}), ("c:tickLblPos", {"val": "none"}),
                       ("c:crossAx", {"val": "70002"}), ("c:crosses", {"val": "autoZero"}),
                       ("c:auto", {"val": "1"}), ("c:lblAlgn", {"val": "ctr"}), ("c:lblOffset", {"val": "100"}),
                       ("c:noMultiLvlLbl", {"val": "0"})):
        e = cat2.makeelement(qn(tag), attrs or {})
        if tag == "c:scaling":
            e.append(e.makeelement(qn("c:orientation"), {"val": "minMax"}))
        cat2.append(e)
    lo, hi = (min(lv), max(lv)) if lv else (0.0, 1.0)
    rng = (hi - lo) or abs(hi) or 1.0
    smin, smax = lo - rng * 0.78 / 0.2, hi + rng * 0.06 / 0.2      # the line rides in the top fifth of the plot
    val2 = last.makeelement(qn("c:valAx"), {})
    for tag, attrs in (("c:axId", {"val": "70002"}), ("c:scaling", None), ("c:delete", {"val": "0"}),
                       ("c:axPos", {"val": "r"}), ("c:numFmt", {"formatCode": "General", "sourceLinked": "1"}),
                       ("c:majorTickMark", {"val": "none"}), ("c:minorTickMark", {"val": "none"}),
                       ("c:tickLblPos", {"val": "none"}), ("c:spPr", None), ("c:crossAx", {"val": "70001"}),
                       ("c:crosses", {"val": "max"}), ("c:crossBetween", {"val": "between"})):
        e = val2.makeelement(qn(tag), attrs or {})
        if tag == "c:scaling":
            e.append(e.makeelement(qn("c:orientation"), {"val": "minMax"}))
            e.append(e.makeelement(qn("c:max"), {"val": f"{smax:.6g}"}))
            e.append(e.makeelement(qn("c:min"), {"val": f"{smin:.6g}"}))
        if tag == "c:spPr":                                # kept (LibreOffice drops a deleted secondary axis and
            ln = e.makeelement(qn("a:ln"), {})             # plots the line on the primary scale), but unseen
            ln.append(ln.makeelement(qn("a:noFill"), {}))
            e.append(ln)
        val2.append(e)
    last.addnext(cat2)
    cat2.addnext(val2)
    plot = ch.plots[0]
    plot.gap_width = max(80, R._gap_for("column", len(cats), len(bars), w, h))
    if stacked:
        plot.overlap = 100
    try:                                                  # a library column style lends its gap (colours stay: the
        from .library import style_chart                  # line and the bars keep their roles; library.STYLE_BORROW)
        if not c.get("_no_preset"):
            style_chart(sl, gf, "combo", len(bars))
    except Exception as _swx:                             # noqa: BLE001 - a preset never breaks the chart
        R.swallowed(_swx, "forge.chartforms.combo")
    ca = ch.category_axis
    ca.tick_labels.font.size = Pt(lsize)
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    _horizontal_ticks(ca)
    leg_h = 0.34
    _manual_layout(pa, 0.01, 0.03, 0.98, 1 - 0.03 - (leg_h + _lh(lsize) + 0.16) / h)
    _legend_at(ch, 0.0, 1 - leg_h / h, 1.0, (leg_h - 0.04) / h, lsize, [se.get("name", "") for se in bars + lines],
               w, key=DASH_KEY if any(MG.is_plan(se.get("name")) for se in lines) else 0.5)
    pal = palette(c)
    look = MG.read(dict(c, kind="column", series=bars), *R.head_of(ctx, c), theme=THEME.get())
    bar_cols = [look.fill.get(i) or look.positive or pal[(i + (0 if style_of(c) == "classic" else 1)) % len(pal)]
                for i in range(len(bars))]
    for i, s in enumerate(ch.plots[0].series):
        MG.fill(s.format.fill, bar_cols[i])
        look.paint(s, i)
        dls = s.data_labels
        dls.show_value = True
        dls.number_format = _fmt(dec, usfx)
        dls.number_format_is_linked = False
        dls.font.size = Pt(lsize)
        dls.font.color.theme_color = TC.TEXT_1 if not stacked else ink(bar_cols[i])
        dls.position = XL_LABEL_POSITION.OUTSIDE_END if not stacked else XL_LABEL_POSITION.CENTER
        R._no_wrap(dls)
    lcol = TC.ACCENT_1 if style_of(c) == "focus" or TC.ACCENT_1 not in bar_cols else TC.ACCENT_4
    for i, s in enumerate(ch.plots[1].series):
        s.format.line.color.theme_color = lcol
        if MG.is_plan(lines[i].get("name")):
            s.format.line.dash_style = MSO_LINE.DASH
        s.format.line.width = Pt(2)
        s.marker.format.fill.solid()
        s.marker.format.fill.fore_color.theme_color = lcol
        s.marker.format.line.color.theme_color = TC.BACKGROUND_1
        dls = s.data_labels
        dls.show_value = True
        dls.number_format = _fmt(ldec, lsfx)
        dls.number_format_is_linked = False
        dls.font.size = Pt(lsize)
        dls.font.bold = True
        dls.font.color.theme_color = lcol
        dls.position = XL_LABEL_POSITION.ABOVE
        R._no_wrap(dls)
    R._alt(gf, c.get("alt") or f"combo chart: columns {', '.join(se.get('name', '') for se in bars)}; line "
           f"{', '.join(se.get('name', '') for se in lines)} on its own axis")
    return gf


# ------------------------------------------------------------------ marimekko (native shapes)
def mekko(ctx, sl, n, c, x, y, w, h, name="Mekko"):
    """Columns as wide as their totals (or `x`), segments as tall as their share (% axis) or their value (unit axis),
    white separators, labels only where they fit, column totals above, the axis on the left, a legend below."""
    cats = [str(v) for v in c["categories"]]
    series = [se for se in c["series"] if isinstance(se, dict)]
    k = len(cats)
    vals = [[_num(se["values"][j]) or 0.0 if j < len(se["values"]) else 0.0 for se in series] for j in range(k)]
    tots = [sum(col) for col in vals]
    allv = [v for col in vals for v in col]
    dec, usfx, u = _dec_usfx(c, allv + tots)
    unit_axis = str(c.get("axis") or "%").strip() not in ("%", "pct", "percent")
    if unit_axis and tots and all(abs(t - 100) <= 0.6 for t in tots):
        unit_axis = False      # shares that make 100 in every column: a % Mekko ("Ø 100%" over it said nothing)
    own_x = isinstance(c.get("x"), list) and len(c["x"]) == k and not all(
        abs((_num(xv) or 0.0) - t) <= max(0.02 * abs(t), 0.05) for xv, t in zip(c["x"], tots))
    if unit_axis and not own_x:
        # widths that are the columns' own totals with heights in the same unit scale every column twice: the Gulf
        # filled the plot and four regions were slivers (p3 battery, market share by region and player). A Mekko of
        # one measure is shares within columns as wide as their totals.
        unit_axis = False
    xs = [float(v) for v in c["x"]] if isinstance(c.get("x"), list) and len(c["x"]) == k else tots
    xdec = R._decimals(xs)
    prov = _prov(ctx, c)
    lsize = R.T["label"] if style_of(c) != "focus" else 14
    small = max(12, lsize - 1)
    # one colour per series, never repeated: a seventh series took the first one's navy and a sixth the card's own
    # pale fill, so "Local & social sellers" read as Amazon and "Shein" had no swatch (p3 battery Mekko)
    pal = list(dict.fromkeys(palette(c) + [TC.ACCENT_2, TC.ACCENT_6, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_5,
                                           TC.TEXT_2, TC.ACCENT_1]))
    if len(series) > len(pal):                            # the smallest series together, as "Other"
        order = sorted(range(len(series)), key=lambda i: -sum(_num(v) or 0.0 for v in series[i].get("values") or []))
        keep, rest = sorted(order[:len(pal) - 1]), order[len(pal) - 1:]
        other = {"name": "Other", "values": [sum((_num(series[i]["values"][j]) or 0.0) if j < len(series[i]["values"])
                                                 else 0.0 for i in rest) for j in range(k)]}
        series = [series[i] for i in keep] + [other]
        vals = [[_num(se["values"][j]) or 0.0 if j < len(se["values"]) else 0.0 for se in series] for j in range(k)]
    look = MG.read(dict(c, series=series), *R.head_of(ctx, c), theme=THEME.get())
    cols_ = [look.fill.get(i) or pal[i % len(pal)] for i in range(len(series))]
    # frame: axis labels on the left, totals above, category names and the legend below
    ax_w = 0.55
    top = _lh(lsize) + 0.1
    leg_rows, cur_ = 1, x + ax_w                            # the legend wraps onto more rows, never off the page
    for se in series:                                       # (p3 battery: three of six keys ran past the edge)
        iw = 0.33 + _txt_w("● " * bool(look.mark) + R._txt(se.get("name")), small) + 0.1
        if cur_ + iw > x + w and cur_ > x + ax_w:
            leg_rows, cur_ = leg_rows + 1, x + ax_w
        cur_ += iw + 0.25
    leg_h = 0.34 * leg_rows
    name_h = 2 * _lh(lsize) + 0.08
    avg_w = 0.0
    avg = None
    if unit_axis and c.get("average", True) is not False:
        avg = sum(t * xw for t, xw in zip(tots, xs)) / (sum(xs) or 1.0)
        avg_w = _txt_w("Ø " + fmt_num(avg, dec, usfx), lsize, True) + 0.35
    pl, pt_ = x + ax_w, y + top
    pw = w - ax_w - avg_w - 0.05
    cws_ = [pw * xw / (sum(xs) or 1.0) for xw in xs]
    if any(_txt_w(cv, small) + 0.06 > cw_ for cv, cw_ in zip(cats, cws_)):
        name_h += 2 * _lh(lsize)                          # a name too wide for its column may drop a row
    if any(_txt_w(fmt_num(xw, R._decimals(xs), ""), lsize, True) + 0.06 > cw_ for xw, cw_ in zip(xs, cws_)):
        top += _lh(lsize)                                 # ... and so may a total ("4.23.62.6", p3 battery)
        pt_ = y + top
    ph = h - top - name_h - leg_h
    hmax = max(tots) if unit_axis else 1.0
    if unit_axis:
        step = nice_step(hmax, 5)
        hmax = math.ceil(hmax / step) * step
    sx = sum(xs) or 1.0
    # the axis
    _line(sl, pl, pt_, pl, pt_ + ph, "ov_MekkoAxis", TC.TEXT_1, 0.75)
    ticks = [i / 5 for i in range(6)] if not unit_axis else [i * step for i in range(int(round(hmax / step)) + 1)]
    for tv in ticks:
        yy = pt_ + ph * (1 - tv / hmax)
        _line(sl, pl - 0.05, yy, pl, yy, f"ov_MekkoTick{len(sl.shapes)}", TC.TEXT_1, 0.75)
        lab = f"{tv * 100:.0f}%" if not unit_axis else fmt_num(tv, 0 if float(step).is_integer() else 1, "")
        tb = R._box(sl, x, yy - 0.12, ax_w - 0.08, 0.24, f"ov_MekkoTickLabel{len(sl.shapes)}", MSO_ANCHOR.MIDDLE)
        tb.text_frame.word_wrap = False
        R._write(tb, [{"text": lab, "size": small, "numbers": False, "align": PP_ALIGN.RIGHT, "color": TC.TEXT_1}])
        ctx.track(n, lab, prov)                              # the scale of the chart's own data
    cx_ = pl
    name_right = [-1e9, -1e9]
    tot_right = [-1e9, -1e9]
    labels = []                                            # where segment labels sit (the average line skips them)
    for j in range(k):
        cw = pw * xs[j] / sx
        acc = 0.0
        for i, v in enumerate(vals[j]):
            seg = (v / tots[j] if tots[j] else 0.0) if not unit_axis else v / hmax
            sh_ = ph * seg
            if sh_ <= 0:
                continue
            y1 = pt_ + ph * (1 - acc) - sh_ if not unit_axis else pt_ + ph * (1 - acc / hmax) - sh_
            col = cols_[i]
            shp = R._fill(sl, cx_, y1, cw, sh_, col, f"ov_MekkoSeg{j + 1}_{i + 1}")
            shp.line.color.theme_color = TC.BACKGROUND_1
            shp.line.width = Pt(0.75)
            text = f"{seg * 100:.0f}%" if not unit_axis else fmt_num(v, dec, usfx)
            if i in look.mark and _txt_w(f"{text} ●", small) + 0.08 <= cw:
                text = f"{text} {look.mark[i]}"
            if _txt_w(text, small) + 0.08 <= cw and _lh(small) + 0.04 <= sh_:
                R._shape_text(shp, [{"text": text, "size": small, "numbers": False, "color": ink(col),
                                     "align": PP_ALIGN.CENTER}], ctx, n, (cx_, y1, cw, sh_), MSO_ANCHOR.MIDDLE)
                shp.text_frame.word_wrap = False
                ctx.track(n, text, prov)
                tw_ = _txt_w(text, small) + 0.2
                labels.append((cx_ + cw / 2 - tw_ / 2, y1 + sh_ / 2 - _lh(small) / 2 - 0.03,
                               cx_ + cw / 2 + tw_ / 2, y1 + sh_ / 2 + _lh(small) / 2 + 0.03))
            acc += seg if not unit_axis else v
        # the column's total above it, its name under it
        ctop = pt_ + ph * (1 - (1.0 if not unit_axis else tots[j] / hmax))
        ttext = fmt_num(xs[j], xdec, "") if not unit_axis else fmt_num(tots[j], dec, usfx)
        tw_t = max(cw + 0.4, _txt_w(ttext, lsize, True) + 0.1)
        tx_t = cx_ + cw / 2 - tw_t / 2
        half_t = _txt_w(ttext, lsize, True) / 2 + 0.04           # the text itself, centred on its column
        row_t = 0 if cx_ + cw / 2 - half_t >= tot_right[0] else 1
        tot_right[row_t] = cx_ + cw / 2 + half_t
        tb = R._box(sl, tx_t, ctop - _lh(lsize) * (1 + row_t) - 0.06, tw_t, _lh(lsize) + 0.04,
                    f"ov_MekkoTotal{j + 1}", MSO_ANCHOR.BOTTOM)
        tb.text_frame.word_wrap = False
        R._write(tb, [{"text": ttext, "size": lsize, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER}])
        ctx.track(n, ttext, prov)
        nz = small if _txt_w(cats[j], lsize) > cw else lsize
        word = max(cats[j].split() or [cats[j]], key=lambda t_: _txt_w(t_, nz))
        while nz > 10 and _txt_w(word, nz) + 0.06 > cw:     # a word never breaks: "Nort / h Africa" (p3 battery);
            # never under 10 pt (P5): a name still wider than its column takes a row of its own below
            nz -= 0.5
        nw = max(cw, _txt_w(word, nz) + 0.08)
        nx = cx_ + cw / 2 - nw / 2
        row_n = 0 if nx >= name_right[0] - 0.02 else 1      # wider than its column and into the last name: a row
        name_right[row_n] = nx + nw                          # down, below that name's two lines
        ny = pt_ + ph + 0.04 + row_n * (2 * _lh(nz) + (_lh(small) if unit_axis else 0) + 0.02)
        nb = R._box(sl, nx, ny, nw, name_h - 0.04 - (ny - pt_ - ph - 0.04), f"ov_MekkoName{j + 1}", MSO_ANCHOR.TOP)
        nbl = [{"text": cats[j], "size": nz, "numbers": False, "align": PP_ALIGN.CENTER, "line_spacing": 1.0}]
        if unit_axis:                                     # the width basis under the name (units produced)
            nbl.append({"text": fmt_num(xs[j], xdec, ""), "size": small, "numbers": False, "color": TC.ACCENT_6,
                        "align": PP_ALIGN.CENTER, "line_spacing": 1.0})
            ctx.track(n, fmt_num(xs[j], xdec, ""), prov)
        R._write(nb, nbl)
        cx_ += cw
    _line(sl, pl, pt_ + ph, pl + pw, pt_ + ph, "ov_MekkoBase", TC.TEXT_1, 0.75)
    if avg is not None:
        ya = pt_ + ph * (1 - avg / hmax)
        cur, runs = pl, []
        for a_, _, b_, _ in sorted(r_ for r_ in labels if r_[1] <= ya <= r_[3]):
            if a_ > cur + 0.05:
                runs.append((cur, a_))
            cur = max(cur, b_)
        runs.append((cur, pl + pw + 0.05))
        for k_, (a_, b_) in enumerate(runs):              # broken around the segment labels it would cross
            _line(sl, a_, ya, b_, ya, "ov_MekkoAverage" + (str(k_ + 1) if k_ else ""), TC.TEXT_1, 0.75, "dash")
        mk = R._fill(sl, pl + pw + 0.06, ya - 0.07, 0.12, 0.14, TC.TEXT_1, "ov_MekkoAverageMark",
                     MSO_SHAPE.ISOSCELES_TRIANGLE)
        mk.rotation = 270
        lab = "Ø " + fmt_num(avg, dec, usfx)
        tb = R._box(sl, pl + pw + 0.2, ya - 0.14, avg_w - 0.15, 0.28, "ov_MekkoAverageLabel", MSO_ANCHOR.MIDDLE)
        tb.text_frame.word_wrap = False
        R._write(tb, [{"text": lab, "size": lsize, "bold": True, "numbers": False}])
        ctx.track(n, lab, prov)
    # legend: swatch and name per series, one row under the names
    lx = pl
    ly = y + h - leg_h + 0.06
    for i, se in enumerate(series):
        nm = look.name(i, R._txt(se.get("name")))
        tw = _txt_w(nm, small) + 0.1
        if lx + 0.33 + tw > x + w and lx > pl:
            lx, ly = pl, ly + 0.34
        R._fill(sl, lx, ly + 0.04, 0.27, 0.2, cols_[i], f"ov_MekkoKey{i + 1}")
        tb = R._box(sl, lx + 0.33, ly, tw, 0.28, f"ov_MekkoKeyName{i + 1}", MSO_ANCHOR.MIDDLE)
        tb.text_frame.word_wrap = False
        R._write(tb, [{"text": nm, "size": small, "numbers": False}])
        lx += 0.33 + tw + 0.25
    return None


# ------------------------------------------------------------------ scatter (the bubble solver, equal markers)
def scatter(ctx, sl, n, c, x, y, w, h):
    pts = c.get("points")
    if not (isinstance(pts, list) and pts):
        se = c["series"][0]
        cats = c.get("categories") or []
        pts = [{"x": xv, "y": yv, "label": str(cats[j]) if j < len(cats) else None}
               for j, (xv, yv) in enumerate(zip(c["x"], se["values"])) if _num(xv) is not None and _num(yv) is not None]
    pts = [dict(p, size=1) for p in pts if isinstance(p, dict)]
    xs, ys = [float(p["x"]) for p in pts], [float(p["y"]) for p in pts]

    def bounds(vs):
        lo, hi = min(vs), max(vs)
        st = nice_step((hi - lo) or abs(hi) or 1.0, 5)
        return math.floor(lo / st) * st - (st if lo % st == 0 and lo != 0 else 0), math.ceil(hi / st) * st, st
    x0, x1, xm = bounds(xs)
    y0, y1, ym = bounds(ys)
    c2 = {"kind": "bubble", "points": pts, "x_range": c.get("x_range") or [x0, x1],
          "y_range": c.get("y_range") or [y0, y1], "x_major": c.get("x_major") or xm, "y_major": c.get("y_major") or ym,
          "x_cross": c.get("x_cross", (c.get("x_range") or [x0])[0]),
          "y_cross": c.get("y_cross", (c.get("y_range") or [y0])[0]), "x_title": c.get("x_title"),
          "max_diameter": 0.13, "_scatter": True, "series_name": (c.get("series") or [{}])[0].get("name", "points"),
          "prov": c.get("prov"), "x_unit": c.get("x_unit"), "y_unit": c.get("unit")}
    return R._bubble_drawn(ctx, sl, n, c2, x, y, w, h)
