"""Visual checks a reader catches at a glance and the older rules did not (Daniel, 0.0.19: the QA loop said "all 19
passed" over a "Target 47%" label sitting on a bar, an empty "What it involves" column, a footnote starting
"months is the survey median...", a title wrapping to a lone "31", a source line cut to "... and others" and a
"Preliminary" stamp nobody asked for).

    failures = check(path, brief)          # rules P23-P27; deterministic, no LibreOffice needed

P23 chart labels clear of the bars: a text box drawn over a chart never sits on one of its bars.
P24 no empty column, box or placeholder: a column heading with nothing under it, a table column with no values, an
    empty text placeholder.
P25 footnotes and source lines are whole: a footnote never starts mid-sentence (lower case), a source line never ends
    "and others" or with an open parenthesis.
P26 titles wrap without a lone last word.
P27 no status stamp ("Preliminary", "Draft") the brief did not ask for (checked when the brief is known).

Round 2 (Daniel, the release candidate): what was still visible after those fixes.
P24 also fails a row of a grid or table left blank under a column the other rows fill ("What it involves" had text
    in rows 1 and 2, nothing in rows 3 and 4).
P30 source lines name the real source, once: no "the project fact base", "dossier" or fact ids in a source line or
    footnote, and no footnote that only repeats the source line.
P31 decorations, brackets and heads keep clear of the content: a pointer chevron squeezed against a panel, a
    difference bracket's or CAGR arrow's pill within 0.1 in of a value label or a stack total (its lines and heads
    within 0.03 in: think-cell ends the legs 0.04 in above the label they point at; a line is checked along its
    path, not its bounding box), a column head that wraps up into the section number or over the title rule.
P32 a two-column cover (title left, sections or figures right) spans at least 60% of its field.
P29 (nothing invented: a number, date or name the sources and the request do not give) is in grounded.py.
P35 a title's share words ("most", "the majority", "nearly all", "half") hold for the chart on its slide
    (quantifiers.py; p3 battery: "Retail drove most of the growth" at 30 of 60).
P36 a sentence that splits a change ("SME added 20m of the 30m rise since 2023") holds for the chart's own series
    and total over that period (quantifiers.py; the total rose 38).

Release report, Nov 2026 (a TAM, SAM and SOM funnel, built by hand): the description lines ran across the slanted
edges of the funnel's trapezoids, and text sat on a fill it hardly stood out from. Neither showed in a box check: the
text boxes sat inside the trapezoids' bounding boxes.
P33 text stays inside its shape and stands out from it: a line of text inside a trapezoid or triangle stays within
    the slanted edges at its own height, and text on a filled shape has a contrast of at least 3 to 1 with that fill.

Release report, round 2 (the same slide built by the engine): a clean layout with numbers that did not reconcile.
P34 market sizes reconcile: the bands of a sizing exhibit nest (each no larger than the one above, and a part of it),
    and a gap, share or currency conversion stated on the slide holds within the rounding shown (sizing.py). It runs
    on the file, so a hand edit is caught too.

Visualization QA (V3): P8 skips every shape named ov_* (39% of the shapes on the fixture decks), and P31 only knows a
fixed list of names.
P37 checks the overlays the way they are seen, by what they are and not by name: the real extent of each text (its
longest line, placed by alignment and anchor) against every other text, a connector's path against every text, and a
small marker (dot, diamond, triangle) against every text that is not its own. Pill labels and bracket pieces are
named in _PILL_PARTS: their own clearance is P31's. A panel, band, card or icon is a background, not an overlay.
"""
from __future__ import annotations

import contextlib
import contextvars
import re
from pathlib import Path

from pptx.oxml.ns import qn

from .common import failure as F
from meshpool_harness.core.swallowed import swallowed

EMU = 914400
NAMES = {
    "P23": "Chart labels clear of the bars",
    "P24": "No empty column, box or placeholder",
    "P25": "Footnotes and source lines are whole sentences",
    "P26": "Titles wrap without a lone last word",
    "P27": "No stamp the brief did not ask for",
    "P28": "The brand the request asks for (footer, colours, fonts)",
    "P29": "Nothing on the slides the sources or the request do not state",
    "P30": "Source lines name the real source, once",
    "P31": "Decorations, brackets and heads keep clear of the content",
    "P32": "The cover fills its page",
    "P33": "Text stays inside its shape and stands out from it",
    "P34": "Market sizes reconcile: bands nest and sums hold",
    "P35": "A title's share words hold for its chart (most, half, nearly all)",
    "P36": "A part of a change in the text holds for the chart (X of the Y rise)",
    "P37": "Declared overlays (labels, lines, markers) keep clear of text",
}
RULES = list(NAMES)


# One check reads each shape's geometry, text lines and extent once and reuses them: the same shape is asked for by
# P31, P33 and P37 (and its text is laid out for each of them). The memo lives only inside a check, so it never
# outlives the file it was read from; the shape elements are kept in it, so an element is never mistaken for another.
_MEMO: contextvars.ContextVar = contextvars.ContextVar("visual_check_memo", default=None)
MEMO_MISSES: dict = {"rect": 0, "extent": 0, "text_lines": 0, "shapes": 0}    # counted for the speed test


@contextlib.contextmanager
def _memo_scope():
    if _MEMO.get() is not None:
        yield
        return
    tok = _MEMO.set({})
    try:
        yield
    finally:
        _MEMO.reset(tok)


def _shapes(sl) -> list:
    """The shapes of a slide as one list, built once per check (python-pptx builds a new proxy per shape per pass)."""
    m = _MEMO.get()
    if m is None:
        return list(sl.shapes)
    k = ("s", sl._element)
    got = m.get(k)
    if got is None:
        MEMO_MISSES["shapes"] += 1
        got = m[k] = list(sl.shapes)
    return got


def _nm(sh):
    """A shape's name (the same value as sh.name), read from the XML once per check."""
    m = _MEMO.get()
    if m is None:
        return sh.name
    k = ("n", sh._element)
    if k in m:
        return m[k]
    got = m[k] = sh.name
    return got


def _rect(sh):
    m = _MEMO.get()
    if m is None:
        return _rect_raw(sh)
    k = ("r", sh._element)
    if k in m:
        return m[k]
    MEMO_MISSES["rect"] += 1
    got = m[k] = _rect_raw(sh)
    return got


def _rect_raw(sh):
    if sh.left is None or sh.width is None or sh.top is None or sh.height is None:
        return None
    return (sh.left / EMU, sh.top / EMU, (sh.left + sh.width) / EMU, (sh.top + sh.height) / EMU)


def _inter(a, b) -> tuple[float, float]:
    return min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])


def _float(el, path, ns) -> float | None:
    x = el.find(path, ns)
    try:
        return float(x.get("val")) if x is not None else None
    except (TypeError, ValueError):
        return None


C_NS = {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}


def _bars(gf) -> list[tuple]:
    """_columns(), where the reader sees them: from the right when the chart reads from the right (an Arabic slide)."""
    out = _columns(gf)
    if not out or gf.chart._chartSpace.find(".//c:catAx/c:scaling/c:orientation[@val='maxMin']", C_NS) is None:
        return out
    fx, fw = (_float(gf.chart._chartSpace.find(".//c:plotArea/c:layout/c:manualLayout", C_NS), f"c:{k}", C_NS) for k in ("x", "w"))
    ends = 2 * gf.left / EMU + gf.width / EMU * (2 * fx + fw)          # the plot's two edges, added: x and its mirror sum to it
    return [(ends - x1, y0, ends - x0, y1, name) for x0, y0, x1, y1, name in out]


def _columns(gf) -> list[tuple]:
    """Bar rectangles (x0, y0, x1, y1, label) of a clustered column chart whose plot area and value axis are fixed
    (the forge's annotated charts). Charts laid out by PowerPoint itself are skipped: their geometry is not known."""
    try:
        ch = gf.chart
        cs = ch._chartSpace
    except Exception:  # noqa: BLE001
        return []
    bar = cs.find(".//c:plotArea/c:barChart", C_NS)
    if bar is None or bar.find("c:barDir", C_NS) is None or bar.find("c:barDir", C_NS).get("val") != "col":
        return []
    grouping = bar.find("c:grouping", C_NS)
    stacked = grouping is not None and grouping.get("val") in ("stacked", "percentStacked")
    if grouping is not None and grouping.get("val") not in ("clustered", "stacked", "percentStacked", None):
        return []
    ml = cs.find(".//c:plotArea/c:layout/c:manualLayout", C_NS)
    if ml is None:
        return []
    fx, fy, fw, fh = (_float(ml, f"c:{k}", C_NS) for k in ("x", "y", "w", "h"))
    if None in (fx, fy, fw, fh):
        return []
    sc = cs.find(".//c:valAx/c:scaling", C_NS)
    mx = _float(sc, "c:max", C_NS) if sc is not None else None
    mn = (_float(sc, "c:min", C_NS) if sc is not None else None) or 0.0
    if mx is None or mx <= mn:
        return []
    gap = _float(bar, "c:gapWidth", C_NS)
    gap = 150.0 if gap is None else gap
    x, y, w, h = gf.left / EMU, gf.top / EMU, gf.width / EMU, gf.height / EMU
    px, py, pw, ph = x + w * fx, y + h * fy, w * fw, h * fh
    try:
        series = list(ch.plots[0].series)
        cats = list(ch.plots[0].categories)
    except Exception:  # noqa: BLE001
        return []
    if not cats or not series:
        return []
    band = pw / len(cats)
    group = band / (1 + gap / 100)
    bw = group / len(series)
    yv = lambda v: min(py + ph, max(py, py + ph * (1 - (v - mn) / (mx - mn))))   # noqa: E731  (a zoomed axis: a
    # bar below its minimum ends at the plot's floor, not under the page's footer)
    out = []
    if stacked:                                           # one bar per category: the whole stack
        pct = grouping.get("val") == "percentStacked"
        sp0 = series[0]._element.find(qn("c:spPr"))
        hidden = sp0 is not None and sp0.find(qn("a:noFill")) is not None   # a waterfall's invisible base: the
        for j in range(len(cats)):                                          # bar starts where it ends (p3 battery)
            tot = sum(max(0.0, se.values[j] or 0.0) for se in series if j < len(se.values))
            if tot <= 0:
                continue
            lo = max(0.0, series[0].values[j] or 0.0) if hidden and j < len(series[0].values) else 0.0
            x0 = px + band * j + (band - group) / 2
            out.append((x0, yv(1.0 if pct else tot), x0 + group, yv(lo), str(cats[j])))
        return out
    for k, se in enumerate(series):
        for j, v in enumerate(se.values):
            if v is None or j >= len(cats):
                continue
            x0 = px + band * j + (band - group) / 2 + k * bw
            out.append((x0, yv(max(v, 0.0)), x0 + bw, yv(min(v, 0.0)), str(cats[j])))
    return out


def _p23(n, sl, out):
    frames = [sh for sh in _shapes(sl) if getattr(sh, "has_chart", False) and sh.has_chart]
    if not frames:
        return
    bars = [b for gf in frames for b in _bars(gf)]
    if not bars:
        return
    hits = []
    for sh in _shapes(sl):
        if not sh.has_text_frame or not sh.text_frame.text.strip() or _nm(sh).startswith("ov_BarMark"):
            continue
        r = _rect(sh)
        if r is None:
            continue
        for b in bars:
            ix, iy = _inter(r, b)
            if ix > 0.04 and iy > 0.04:
                hits.append(f"'{sh.text_frame.text.strip()[:24]}' on the {b[4]} bar")
                break
    if hits:
        out.append(F("P23", "label_on_bar", f"Slide {n}: a label sits on a bar of the chart: {'; '.join(hits[:3])}. "
                     "Move the label clear of the bars.", slide=n, measured=len(hits), fix_scope="renderer"))


def _grid_gaps(sl, texts) -> list[str]:
    """Rows of a grid drawn as text boxes (the next steps: numbered rows under column heads) whose cell under a filled
    column is empty. Daniel, round 2: rows 3 and 4 of "What it involves" were blank while rows 1 and 2 had text, and
    the column check passed because the column was not empty as a whole."""
    heads = [(sh, r) for sh, r in texts if _nm(sh).startswith("role_subtitle_Head")]
    rows = sorted((r for sh, r in texts if re.fullmatch(r"role_numeral_\d+", _nm(sh))), key=lambda r: r[1])
    if len(heads) < 2 or len(rows) < 2:
        return []
    cells = [(sh, r) for sh, r in texts if not _nm(sh).startswith(("role_subtitle_Head", "role_numeral_", "ov_Tag"))
             and _nm(sh) not in ("Firm", "Source", "Footnotes")]
    out = []
    for hs, hr in heads:
        filled = []
        for rr in rows:
            filled.append(any(hr[0] - 0.05 <= (q[0] + q[2]) / 2 <= hr[2] + 0.05
                              and rr[1] - 0.05 <= (q[1] + q[3]) / 2 <= rr[3] + 0.05 for _, q in cells))
        if any(filled) and not all(filled):
            gone = [str(i + 1) for i, f in enumerate(filled) if not f]
            out.append(f"the column '{hs.text_frame.text.strip()[:30]}' has no text in row{'s' if len(gone) > 1 else ''} "
                       f"{', '.join(gone)}")
    return out


_FIGURE = re.compile(r"[^\w]*\d[\d.,\s\u066b\u066c]*[^\w]*\w{0,3}[^\w]*")        # "-20", "€4.2m", "35%", "12 d"


def _total_row(tb, rows: int, cols: int) -> str:
    """The table's last row has no word after its name, as a total, which has no owner: "sum" when a figure in it is the sum
    of those above (it has no price for one piece either), "place" when it has a figure in every column of figures, else ""."""
    col = [[tb.cell(ri, ci).text.strip() for ri in range(1, rows)] for ci in range(1, cols)]
    figures = [ts for ts in col if any(ts) and all(len(t) < 40 and _FIGURE.fullmatch(t) for t in ts if t)]
    if any(ts[-1] for ts in col if ts not in figures):
        return ""
    for ts in figures:
        try:
            *parts, last = [float(re.sub(r"[^\d.-]", "", t.replace("\u2212", "-"))) for t in ts if t and ts[-1]]
        except ValueError:                                # an empty last cell, or figures not written like this
            continue
        if len(parts) > 1 and last and abs(sum(parts) - last) <= 0.01 * abs(last):
            return "sum"
    return "place" if figures and all(ts[-1] for ts in figures) else ""


def _p24(n, sl, out):
    texts = [(sh, _rect(sh)) for sh in _shapes(sl) if sh.has_text_frame and sh.text_frame.text.strip() and _rect(sh)]
    empty = []
    empty += _grid_gaps(sl, texts)
    for sh, r in texts:                                   # a column heading with nothing under it
        if not _nm(sh).startswith("role_subtitle_Head"):
            continue
        under = [o for o, q in texts if o is not sh and not _nm(o).startswith(("role_subtitle_Head", "ov_Tag"))
                 and _nm(o) not in ("Firm", "Source", "Footnotes") and q[1] >= r[3] - 0.02
                 and r[0] - 0.05 <= (q[0] + q[2]) / 2 <= r[2] + 0.05]
        if not under:
            empty.append(f"the column '{sh.text_frame.text.strip()[:30]}' is empty")
    for sh in _shapes(sl):                                  # a table column without a value
        if getattr(sh, "has_table", False) and sh.has_table:
            tb = sh.table
            rows = list(tb.rows)
            if len(rows) < 2:
                continue
            total = _total_row(tb, len(rows), len(tb.columns))
            for ci in range(len(tb.columns)):
                head = tb.cell(0, ci).text.strip()
                body = [ri for ri in range(1, len(rows)) if tb.cell(ri, 0).text.strip() or ci == 0]
                full = [ri for ri in body if tb.cell(ri, ci).text.strip()]
                if head and not any(tb.cell(ri, ci).text.strip() for ri in range(1, len(rows))):
                    empty.append(f"the table column '{head[:30]}' is empty")
                elif head and ci and len(full) * 2 >= len(body) and len(full) < len(body):   # a column filled in
                    # most rows, with holes (an actual-year column blank under its forecast rows is by design)
                    gone = [str(ri) for ri in body if ri not in full]
                    if gone[-1] == str(len(rows) - 1) and (total == "sum" or total and len(gone) == 1):
                        gone.pop()                        # by its place alone it is a total only when no other cell is missing
                    if not gone:
                        continue
                    empty.append(f"the table column '{head[:30]}' has empty cells in row"
                                 f"{'s' if len(gone) > 1 else ''} {', '.join(gone)}")
    for sh in sl.placeholders:                            # an empty placeholder ("Click to add text")
        try:
            t = sh.placeholder_format.type
        except Exception:  # noqa: BLE001
            continue
        name = str(t).split(".")[-1].split(" ")[0].upper()
        if sh.has_text_frame and not sh.text_frame.text.strip() and not any(
                k in name for k in ("SLIDE_NUMBER", "DATE", "FOOTER", "PICTURE", "CHART", "TABLE", "MEDIA")):
            empty.append(f"a {name.lower().replace('_', ' ')} placeholder is empty")
    if empty:
        out.append(F("P24", "empty_box", f"Slide {n}: {'; '.join(empty[:3])}. Fill it or drop it.", slide=n,
                     measured=len(empty), fix_scope="renderer"))


def _p24_unfinished(n, sl, out, faces):
    """P24 on what a page leaves unfinished (unfinished.py): each fault under its own name."""
    from . import unfinished as U
    shapes, colors = _shapes(sl), faces.get("_colors") or {}
    for name, found in (("empty_panel", U.empty_panels(shapes, colors)), ("bare_heading", U.bare_headings(shapes)),
                        ("partial_icons", U.partial_icons(shapes)), ("unnamed_node", U.bare_nodes(shapes))):
        if found:
            fix = {"empty_panel": "Fill it or drop it.", "bare_heading": "Give it content or drop it.",
                   "partial_icons": "Give every item an icon, or none.", "unnamed_node": "Write each one's name in it or beside it."}[name]
            out.append(F("P24", name, f"Slide {n}: {'; '.join(found[:3])}. {fix}", slide=n, measured=len(found), fix_scope="renderer"))


_LABEL = re.compile(r"^\s*(?:\d{1,2}\u00a0\u00a0|\d{1,2}\.\s\s|[\u00b9\u00b2\u00b3\u2074-\u2079]+\s*)")   # the note numbers the renderer writes


def _p25(n, sl, out):
    bad = []
    for sh in _shapes(sl):
        if not sh.has_text_frame:
            continue
        if _nm(sh) == "Footnotes":
            for p in sh.text_frame.paragraphs:
                for part in re.split(r"\s{4,}", p.text):      # notes side by side on one line
                    t = _LABEL.sub("", part).strip()
                    if t and (t[0].islower() or t[0] in ",;:)"):
                        bad.append(f"the footnote '{t[:40]}' starts mid-sentence")
        elif _nm(sh) == "Source":
            t = sh.text_frame.text.strip()
            if re.search(r"(?i)\band others\s*$", t) or t.count("(") > t.count(")"):
                bad.append(f"the source line '... {t[-40:]}' is cut short")
    if bad:
        out.append(F("P25", "cut_sentence", f"Slide {n}: {'; '.join(bad[:3])}. Write it as a whole sentence.", slide=n,
                     measured=len(bad), fix_scope="renderer"))


def _lines(text: str, width: float, size: float, path, spare: float = 0.97) -> list[str]:
    from .common import text_width_in
    out = []
    for para in re.split(r"[\n\v\x0b]", text):
        cur = ""
        for word in para.split():
            trial = f"{cur} {word}".strip()
            if not cur or text_width_in(trial, size, path) <= width * spare:
                cur = trial
            else:
                out.append(cur)
                cur = word
        if cur:
            out.append(cur)
    return out


def _p26(n, sl, out, face):
    from .common import font_file
    t = sl.shapes.title if sl.shapes.title is not None else None
    if t is None or not t.has_text_frame or not t.text_frame.text.strip():
        return
    sizes = [r.font.size.pt for p in t.text_frame.paragraphs for r in p.runs if r.font.size is not None]
    try:
        from .client_frame import title_type
        from .render import METRIC
        # no size of its own: the template's, not a guess of 25 pt (a 38 pt cover was told a word stands alone)
        size = max(sizes) if sizes else title_type(sl.slide_layout)[0]
        said = [r.font.bold for p in t.text_frame.paragraphs for r in p.runs if r.font.bold is not None]
        if said:
            bold = any(said)
        else:                                             # a client's title in its own type: measured bold, a regular
            bold = title_type(sl.slide_layout)[1]         # serif seemed to leave a word alone that stands with four others
        path = font_file(face, bold, False, METRIC)[0]
    except Exception:  # noqa: BLE001
        return
    tf = t.text_frame
    ml = (tf.margin_left if tf.margin_left is not None else 91440) / EMU
    mr = (tf.margin_right if tf.margin_right is not None else 91440) / EMU
    width = t.width / EMU - ml - mr
    text = "\n".join(p.text for p in tf.paragraphs)
    lines = _lines(text, width, size, path)
    # a title that fills 97 to 100% of its line stands on one line: it was told its last word stands alone
    if len(lines) >= 2 and len(lines[-1].split()) == 1 and len(text.split()) >= 4 and len(_lines(text, width, size, path, 1.0)) >= 2:
        out.append(F("P26", "orphan_word", f"Slide {n}: the title wraps and leaves '{lines[-1]}' alone on its last "
                     "line. Rebalance the lines or shorten the title.", slide=n, fix_scope="renderer"))


# ------------------------------------------------------------------ round 2 (Daniel): what still showed
def _vis_rect(sh):
    """The rectangle a shape covers on the page: a shape turned 90 or 270 degrees swaps its width and height."""
    r = _rect(sh)
    if r is None:
        return None
    rot = round(getattr(sh, "rotation", 0.0) or 0.0) % 180
    if rot == 90:
        cx, cy, w, h = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2, r[2] - r[0], r[3] - r[1]
        return (cx - h / 2, cy - w / 2, cx + h / 2, cy + w / 2)
    return r


def _is_line(sh) -> bool:
    return (sh._element.tag or "").endswith("}cxnSp")


def _seg_hits(sh, r) -> bool:
    """Does the connector's straight path pass through rectangle r?"""
    m = _MEMO.get()
    k = ("g", sh._element)
    if m is not None and k in m:
        pts = m[k]
    else:
        try:
            pts = sh.begin_x / EMU, sh.begin_y / EMU, sh.end_x / EMU, sh.end_y / EMU
        except Exception:  # noqa: BLE001
            pts = None
        if m is not None:
            m[k] = pts
    if pts is None:
        return False
    x0, y0, x1, y1 = pts
    for k in range(41):
        t = k / 40
        px, py = x0 + t * (x1 - x0), y0 + t * (y1 - y0)
        if r[0] < px < r[2] and r[1] < py < r[3]:
            return True
    return False


def _grow(r, d):
    return (r[0] - d, r[1] - d, r[2] + d, r[3] + d)


def _hits(a, b, tol=0.0) -> bool:
    ix, iy = _inter(a, b)
    return ix > tol and iy > tol


_FALLBACK_PAD = 1.12


def _is_fallback(face: str, path) -> bool:
    """True when the font that measures this text is neither the face itself nor its metric-compatible twin (Gelasio for
    Georgia, Carlito for Calibri): on a computer without Georgia the stand-in serif is narrower, so a head that wraps
    in the reader's PowerPoint would measure as one line here."""
    if not path:
        return False
    from .render import METRIC
    name = Path(str(path)).name.lower().replace(" ", "")
    twins = [face.lower().replace(" ", "")] + [b.lower().replace(" ", "") for a, b in METRIC if a.lower() == face.lower()]
    return not any(name.startswith(t) for t in twins)


def _extent(sh, faces: dict):
    m = _MEMO.get()
    if m is None:
        return _extent_raw(sh, faces)
    k = ("e", sh._element, id(faces))
    if k in m:
        return m[k][0]
    MEMO_MISSES["extent"] += 1
    got = _extent_raw(sh, faces)
    m[k] = (got, faces)                                  # faces kept alive with the answer, so its id stays its own
    return got


def _extent_raw(sh, faces: dict):
    """Where a text box's text really sits (its box's width, the height of its wrapped lines), placed by its vertical
    anchor: text that needs more lines than the box holds grows out of the box (up, for a bottom-anchored head)."""
    from .common import font_file, text_width_in  # noqa: F401
    from .render import METRIC
    r = _rect(sh)
    if r is None or not sh.has_text_frame:
        return None
    tf = sh.text_frame
    m = lambda v, d: (v if v is not None else d) / EMU   # noqa: E731
    ml, mr, mt, mb = m(tf.margin_left, 91440), m(tf.margin_right, 91440), m(tf.margin_top, 45720), m(tf.margin_bottom, 45720)
    width = max(0.1, r[2] - r[0] - ml - mr)
    wrap = tf.word_wrap is not False
    h = 0.0
    for p in tf.paragraphs:
        runs = list(p.runs)
        if not p.text.strip():
            continue
        gap, dent = _spaced(p)
        h += gap if h else 0.0
        size = max([ru.font.size.pt for ru in runs if ru.font.size is not None] or [18.0])
        bold = any(ru.font.bold for ru in runs)
        lat = [ru._r.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}latin") for ru in runs]
        major = any(x is not None and str(x.get("typeface", "")).startswith("+mj") for x in lat)
        face = faces.get("major" if major else "minor") or "Segoe UI"
        try:
            path = font_file(face, bold, False, METRIC)[0]
        except Exception:  # noqa: BLE001
            path = None
        w = width / _FALLBACK_PAD if _is_fallback(face, path) else width   # a stand-in font is measured with room to spare
        n = len(_lines(p.text, max(0.1, w - dent), size, path)) if wrap else 1
        h += max(1, n) * size * 1.2 / 72
    h += mt + mb
    try:
        anchor = str(tf.vertical_anchor or "").upper()
    except Exception:  # noqa: BLE001
        anchor = ""
    x0, x1 = r[0] + ml, max(r[0] + ml + 0.1, r[2] - mr)   # 0.0.33: the text sits between the side insets (a label
    if "BOTTOM" in anchor:                                 # merged into a wheel segment is placed by its insets;
        return (x0, r[3] - h, x1, r[3])                    # the whole wedge counted as its text, and the wheel's
    if "MIDDLE" in anchor:                                 # labels "overlapped")
        c = (r[1] + r[3]) / 2
        return (x0, c - h / 2, x1, c + h / 2)
    return (x0, r[1], x1, r[1] + h)


def _faces(path) -> dict:
    try:
        from .requested import _theme
        return _theme(path)[1]
    except Exception:  # noqa: BLE001
        return {}


_INTERNAL = re.compile(r"(?i)\b(?:project |internal |our )?fact ?base\b|\bfacts? (?:list|sheet|file|ids?)\b|\bdossier\b|"
                       r"\bstory ?(?:line|board)\b|\bprovenance\b|\bresearch notes\b|\bthe facts\b|"
                       r"\b(?:F|C|W|O)\d{1,3}\b|\bS\d{1,3}[CO]\d{1,3}\b")


def _plain(t: str) -> str:
    t = re.sub(r"(?i)^\s*(?:sources?|notes?)\s*:\s*", "", str(t or ""))
    t = re.sub(r"^\s*(?:\d{1,2}\.?\s+|[¹²³⁴-⁹]+\s*)", "", t)
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def same_source(note: str, source: str) -> bool:
    """A footnote that only repeats the source line (Daniel, round 2: slide 7 printed "Northfield Research, Industry
    Benchmark Report 2025; economics modelled from 37 case studies" twice, as a note and as the source)."""
    a, b = _plain(note), _plain(source)
    if not a or not b:
        return False
    if a == b or (len(a) >= 20 and a in b):
        return True
    wa, wb = set(a.split()), set(b.split())
    return len(wa) >= 4 and len(wa & wb) / len(wa) >= 0.9


def _p30(n, sl, out):
    bad = []
    src = next((sh.text_frame.text.strip() for sh in _shapes(sl) if sh.has_text_frame and _nm(sh) == "Source"), "")
    for sh in _shapes(sl):
        if not sh.has_text_frame or _nm(sh) not in ("Source", "Footnotes"):
            continue
        t = sh.text_frame.text.strip()
        m = _INTERNAL.search(t)
        if m:
            bad.append(f"the {'source line' if _nm(sh) == 'Source' else 'footnote'} says '{m.group(0)}', a word for the "
                       "working files, not the source: name the report or file")
        if _nm(sh) == "Footnotes" and src:
            for p in sh.text_frame.paragraphs:
                for part in re.split(r"\s{4,}", p.text):
                    if part.strip() and same_source(part, src):
                        bad.append(f"the footnote '{part.strip()[:40]}' repeats the source line")
    if bad:
        out.append(F("P30", "source_words", f"Slide {n}: {'; '.join(bad[:3])}.", slide=n, measured=len(bad),
                     fix_scope="renderer"))


_DECOR = re.compile(r"^ov_(?:FlowPointer|Chevron|Pointer(?!Mark))")
_BRACKET = ("ov_DeltaArrow", "ov_Head_Delta", "ov_DeltaLabel", "ov_CagrArrow", "ov_Head_Cagr", "ov_CagrLabel",
            "ov_TargetLabel", "ov_Bracket", "ov_LevelLabel", "ov_ArrowLevel", "ov_Head_Level")
CLEAR = 0.06          # inches a decoration keeps from the content it sits beside
BRACKET_CLEAR = 0.1   # and a bracket's label (its pill) from a value label (0.08 in read as touching)
LEG_CLEAR = 0.03      # a bracket's plain line may come this close to the label it points at: think-cell ends
# its legs 0.04 in above the labels (measured on the library); a pill or label keeps BRACKET_CLEAR from every label


def _content(sl, skip=()):
    out = []
    for sh in _shapes(sl):
        if sh in skip or _DECOR.match(_nm(sh) or "") or (_nm(sh) or "").startswith(("ov_PointerMark",) + _BRACKET):
            continue
        try:
            pic = sh.shape_type == 13
        except Exception:  # noqa: BLE001
            pic = False
        has = (sh.has_text_frame and sh.text_frame.text.strip()) or (getattr(sh, "has_chart", False) and sh.has_chart) \
            or (getattr(sh, "has_table", False) and sh.has_table) or pic
        r = _rect(sh)
        if has and r is not None:
            out.append((sh, r))
    return out


def _labels(gf) -> list[tuple]:
    """Value labels a column chart prints above its bars (outside end): (x0, y0, x1, y1, text)."""
    try:
        cs = gf.chart._chartSpace
    except Exception:  # noqa: BLE001
        return []
    dl = cs.find(".//c:ser/c:dLbls", C_NS)
    if dl is None:
        return []
    show = dl.find("c:showVal", C_NS)
    pos = dl.find("c:dLblPos", C_NS)
    if show is None or show.get("val") not in ("1", "true") or (pos is not None and pos.get("val") != "outEnd"):
        return []
    sz = dl.find(".//a:defRPr", {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"})
    size = int(sz.get("sz")) / 100 if sz is not None and sz.get("sz") else 10.0
    h = size * 1.2 / 72
    vals = []
    try:
        vals = [v for se in gf.chart.plots[0].series for v in se.values]
    except Exception as _swx:  # noqa: BLE001
        swallowed(_swx, "forge.visual_check._labels")
    out = []
    for k, b in enumerate(_bars(gf)):
        v = vals[k] if k < len(vals) else None
        if v is None or v < 0:
            continue
        txt = f"{v:,.1f}".rstrip("0").rstrip(".")
        w = max(0.25, len(txt) * size * 0.6 / 72 + 0.06)
        cx = (b[0] + b[2]) / 2
        out.append((cx - w / 2, b[1] - 0.03 - h, cx + w / 2, b[1] - 0.03, txt))
    return out


def _legend_rect(gf):
    """A chart legend placed at a fixed spot (the forge's annotated charts): (x0, y0, x1, y1, "the legend")."""
    try:
        ml = gf.chart._chartSpace.find(".//c:legend/c:layout/c:manualLayout", C_NS)
    except Exception:  # noqa: BLE001
        return None
    if ml is None:
        return None
    fx, fy, fw, fh = (_float(ml, f"c:{k}", C_NS) for k in ("x", "y", "w", "h"))
    if None in (fx, fy, fw, fh):
        return None
    x, y, w, h = gf.left / EMU, gf.top / EMU, gf.width / EMU, gf.height / EMU
    return (x + w * fx, y + h * fy, x + w * (fx + fw), y + h * (fy + fh), "the legend")


def _p31(n, sl, out, faces):
    bad = []
    content = _content(sl)
    for sh in _shapes(sl):                                  # a pointer or chevron squeezed against a panel
        if not _DECOR.match(_nm(sh) or ""):
            continue
        d = _vis_rect(sh)
        hit = next((o for o, r in content if d is not None and _hits(_grow(d, CLEAR), r)), None)
        if hit is not None:
            what = hit.text_frame.text.strip()[:24] if hit.has_text_frame and hit.text_frame.text.strip() else \
                ("the chart" if getattr(hit, "has_chart", False) and hit.has_chart else _nm(hit))
            bad.append(f"the decoration {_nm(sh)} sits on or against '{what}'")
    labels = [lb for gf in _shapes(sl) if getattr(gf, "has_chart", False) and gf.has_chart for lb in _labels(gf)]
    labels += [lg for gf in _shapes(sl) if getattr(gf, "has_chart", False) and gf.has_chart     # a fixed legend
               for lg in [_legend_rect(gf)] if lg is not None]
    labels += [(*_extent(sh, faces), sh.text_frame.text.strip()) for sh in _shapes(sl)      # stack totals and other
               if (_nm(sh) or "").startswith(("ov_StackTotal", "ov_AreaLabel")) and sh.has_text_frame   # drawn labels
               and _extent(sh, faces) is not None]
    for sh in _shapes(sl):                                  # a bracket, arrow head or its label against a value label
        if not (_nm(sh) or "").startswith(_BRACKET):
            continue
        d = _vis_rect(sh)
        nm = _nm(sh) or ""                                # a pill, a label or an arrow head keeps BRACKET_CLEAR: a
        clear = BRACKET_CLEAR if ("Label" in nm or nm.startswith("ov_Head")) else LEG_CLEAR   # head 0.08 in over a label read as touching
        if _is_line(sh):                                  # a line by its path, never its bounding box (a diagonal
            lb = next((lb for lb in labels if _seg_hits(sh, _grow(lb[:4], clear))), None)    # CAGR arrow's box
        else:                                                                                 # covers the bars)
            lb = next((lb for lb in labels if d is not None and _hits(_grow(d, clear), lb[:4], -0.001)), None)
        if lb is not None:
            bad.append(f"{'the bracket' if 'Label' not in _nm(sh) else 'the label'} "
                       f"{('' + sh.text_frame.text.strip()[:24] + ' ') if sh.has_text_frame and sh.text_frame.text.strip() else ''}"
                       f"touches the value label '{lb[4]}'")
    sec = next((sh for sh in sl.shapes if _nm(sh) == "ov_SectionNo" and sh.has_text_frame), None)   # a fresh pass: the loop below never matches it by identity
    rule = next((sh for sh in _shapes(sl) if _nm(sh) == "TitleRule"), None)
    rule_y = rule.top / EMU if rule is not None else None
    for sh in _shapes(sl):                                  # text that grows out of its box into the section number
        if not sh.has_text_frame or not sh.text_frame.text.strip() or sh is sec or sh == sl.shapes.title:
            continue
        r = _rect(sh)
        if r is None or (rule_y is not None and r[1] < rule_y - 0.02):
            continue
        e = _extent(sh, faces)
        if e is None:
            continue
        if sec is not None and _hits(e, _rect(sec), 0.02):
            bad.append(f"'{sh.text_frame.text.strip()[:24]}' wraps up into the section number "
                       f"'{sec.text_frame.text.strip()}'")
        elif rule_y is not None and e[1] < rule_y - 0.04:
            bad.append(f"'{sh.text_frame.text.strip()[:24]}' wraps up over the title rule")
    if bad:
        out.append(F("P31", "crowded", f"Slide {n}: {'; '.join(list(dict.fromkeys(bad))[:3])}. Give it room or drop it.",
                     slide=n, measured=len(bad), fix_scope="renderer"))


COVER_FILL = 0.6      # the share of a two-column cover's field its content spans, top to bottom


def _p32(n, sl, out, faces):
    """A two-column cover (title on the left, the sections or figures on the right) fills its field: Daniel, round
    2, saw the content held in the middle half of the navy page, the top quarter empty."""
    names = [_nm(sh) or "" for sh in _shapes(sl)]
    if not any(x.startswith(("ov_CoverSec", "role_numeral_CoverMetric")) for x in names):
        return
    rule = next((sh for sh in _shapes(sl) if _nm(sh) == "CoverRule"), None)
    bottom = rule.top / EMU if rule is not None else 6.5
    ext = [e for sh in _shapes(sl) if sh.has_text_frame and sh.text_frame.text.strip() and _nm(sh) not in ("Date", "Firm")
           for e in [_extent(sh, faces)] if e is not None and e[1] < bottom]
    ext += [r for sh in _shapes(sl) if (_nm(sh) or "").startswith(("ov_CoverSecRule", "CoverMetricRule", "CoverBar"))
            for r in [_rect(sh)] if r is not None and r[1] < bottom]          # the list's hairlines and the bar
    if not ext:
        return
    top_, bot_ = min(e[1] for e in ext), max(e[3] for e in ext)
    share = (bot_ - top_) / bottom
    if share < COVER_FILL:
        out.append(F("P32", "empty_cover", f"Slide {n}: the cover's content spans {share:.0%} of its field "
                     f"({top_:.1f} in to {bot_:.1f} in of {bottom:.1f} in); the rest is empty. Spread the title "
                     "block and the list over the page.", slide=n, measured=round(share, 2), limit=COVER_FILL,
                     fix_scope="renderer"))


_SLANTED = {"trapezoid", "triangle", "flowChartManualOperation"}


def _prst(sh) -> str:
    g = sh._element.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom")
    return g.get("prst", "") if g is not None else ""


def _flip_v(sh) -> bool:
    x = sh._element.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm")
    return x is not None and x.get("flipV") == "1"


def _span(sh, y: float):
    """(left, right) of a trapezoid or triangle at height y (inches), from its preset geometry: a trapezoid is narrow
    at the top unless flipped (adj, default 25000, of the shorter side on each side); a flowchart manual operation is
    wide at the top; a triangle comes to a point at the top (or at its adj share across)."""
    x0, y0, x1, y1 = _rect(sh)
    w, h = x1 - x0, y1 - y0
    if h <= 0:
        return x0, x1
    t = min(1.0, max(0.0, (y - y0) / h))
    kind = _prst(sh)
    flip = _flip_v(sh)
    gd = sh._element.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}gd")
    try:
        adj = int((gd.get("fmla") or "val 25000").split()[-1]) / 100000 if gd is not None else None
    except ValueError:
        adj = None
    if kind == "triangle":
        a = 0.5 if adj is None else adj
        t = 1 - t if flip else t
        return x0 + a * w * (1 - t), x0 + a * w + (1 - a) * w * t
    if kind == "flowChartManualOperation":
        inset = 0.2 * w
        t = 1 - t if flip else t
        return x0 + inset * t, x1 - inset * t
    inset = (0.25 if adj is None else adj) * min(w, h)
    t = 1 - t if flip else t                             # unflipped: the inset is at the top
    return x0 + inset * (1 - t), x1 - inset * (1 - t)


def _text_lines(sh, faces) -> list[tuple[float, float, float, str, str]]:
    m = _MEMO.get()
    if m is None:
        return _text_lines_raw(sh, faces)
    k = ("t", sh._element, id(faces))
    if k in m:
        return m[k][0]
    MEMO_MISSES["text_lines"] += 1
    got = _text_lines_raw(sh, faces)
    m[k] = (got, faces)
    return got


def _spaced(p) -> tuple[float, float]:
    """(the space over a paragraph, the room its bullet takes from each line), in inches. Three points set 6 pt apart end
    a line lower than their lines alone: a takeaway printed over the last of them measured as clear of it."""
    sb = p.space_before
    ppr = p._p.pPr
    marl = ppr.get("marL") if ppr is not None else None
    return (sb.inches if sb is not None else 0.0), max(0, int(marl or 0)) / EMU


def _text_lines_raw(sh, faces) -> list[tuple[float, float, float, str, str]]:
    """(top, bottom, width, text, alignment) of each wrapped line of a shape's text, in inches, laid out from the top of its text
    frame, with the frame's left and right inset; the caller places them horizontally by the paragraph alignment."""
    from .common import font_file, text_width_in
    from .render import METRIC
    r = _rect(sh)
    tf = sh.text_frame
    m = lambda v, d: (v if v is not None else d) / EMU   # noqa: E731
    ml, mr, mt = m(tf.margin_left, 91440), m(tf.margin_right, 91440), m(tf.margin_top, 45720)
    width = max(0.1, r[2] - r[0] - ml - mr)
    out, y = [], r[1] + mt
    for p in tf.paragraphs:
        if not p.text.strip():
            continue
        gap, dent = _spaced(p)
        y += gap if out else 0.0
        runs = list(p.runs)
        size = max([ru.font.size.pt for ru in runs if ru.font.size is not None] or [18.0])
        bold = any(ru.font.bold for ru in runs)
        try:
            path = font_file(faces.get("minor") or "Segoe UI", bold, False, METRIC)[0]
        except Exception:  # noqa: BLE001
            path = None
        lines = _lines(p.text, max(0.1, width - dent), size, path) if tf.word_wrap is not False else [p.text]
        for ln in lines:
            lh = size * 1.2 / 72
            out.append((y, y + lh, text_width_in(ln, size, path) + dent, ln, str(p.alignment or "")))
            y += lh
    return out


def _p33(n, sl, out, faces):
    from .requested import _color_of
    from .brand import contrast
    shapes = [sh for sh in _shapes(sl) if _rect(sh) is not None]
    slanted = [sh for sh in shapes if _prst(sh) in _SLANTED]
    crossed = []
    for sh in shapes:
        if not getattr(sh, "has_text_frame", False) or not sh.text_frame.text.strip():
            continue
        r = _rect(sh)
        hosts = [t for t in slanted if t is sh or (t is not sh and r[0] >= _rect(t)[0] - 0.02 and r[2] <= _rect(t)[2] + 0.02
                                                    and r[1] >= _rect(t)[1] - 0.02 and r[3] <= _rect(t)[3] + 0.02)]
        if not hosts:
            continue
        tf = sh.text_frame
        ml = (tf.margin_left if tf.margin_left is not None else 91440) / EMU
        mr = (tf.margin_right if tf.margin_right is not None else 91440) / EMU
        for top, bot, wid, text, align in _text_lines(sh, faces):
            if "CENTER" in align:
                c = (r[0] + ml + r[2] - mr) / 2
                lx, rx = c - wid / 2, c + wid / 2
            elif "RIGHT" in align:
                lx, rx = r[2] - mr - wid, r[2] - mr
            else:
                lx, rx = r[0] + ml, r[0] + ml + wid
            for host in hosts:
                a, b = _span(host, top)
                c_, d = _span(host, bot)
                if lx < max(a, c_) - 0.03 or rx > min(b, d) + 0.03:
                    crossed.append(f"\"{text[:40]}\" crosses the edge of {_nm(host)}")
                    break
            else:
                continue
            break
    if crossed:
        out.append(F("P33", "text_crosses_shape", f"Slide {n}: {'; '.join(crossed[:3])}. Shorten the line, make the "
                     "text smaller or move it clear of the slanted edge.", slide=n, fix_scope="renderer"))
    # text on a filled shape it hardly stands out from (the shape's own text, on its own fill)
    cols = faces.get("_colors") or {}
    faint = []
    A_ = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    for sh in shapes:
        if not getattr(sh, "has_text_frame", False) or not sh.text_frame.text.strip():
            continue
        sp = sh._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}spPr")
        bg = _color_of(sp.find(A_ + "solidFill"), cols) if sp is not None else None
        if not bg:
            continue
        for r_ in sh._element.iter(A_ + "r"):
            fill = r_.find(A_ + "rPr/" + A_ + "solidFill")
            fg = _color_of(fill, cols) if fill is not None else None
            txt = "".join(t.text or "" for t in r_.iter(A_ + "t")).strip()
            if fg and txt and contrast(fg, bg) < 3.0:
                faint.append(f"\"{txt[:30]}\" (#{fg} on #{bg}, {contrast(fg, bg):.1f} to 1)")
                break
    if faint:
        out.append(F("P33", "low_contrast", f"Slide {n}: text hardly stands out from its fill: {'; '.join(faint[:3])}. "
                     "Use a darker or lighter text colour (at least 3 to 1, 4.5 to 1 for small text).", slide=n,
                     fix_scope="renderer"))


_PILL_PARTS = _BRACKET + ("ov_Head_", "ov_StackTotal", "ov_AreaLabel")   # P31 measures these against value labels
_BACKGROUND = re.compile(r"^ov_(?:Panel|ArgumentPanel|MetricsPanel|CoverField|RowBand|RoadBand|HvBand|Hv\d|Icon|Logo|"
                         r"PointCard|PointRule|Current|Quadrant|Decision|Step\d|Badge)")


def _ink(sh, faces):
    """The rectangle the text of a shape really covers (longest line wide, lines tall), placed by alignment and
    anchor; None when it has no text."""
    r = _rect(sh)
    if r is None or not getattr(sh, "has_text_frame", False) or not sh.text_frame.text.strip():
        return None
    lines = _text_lines(sh, faces)
    if not lines:
        return None
    tf = sh.text_frame
    ml = (tf.margin_left if tf.margin_left is not None else 91440) / EMU
    mr = (tf.margin_right if tf.margin_right is not None else 91440) / EMU
    top, bot = lines[0][0], lines[-1][1]
    ext = _extent(sh, faces)
    if ext is not None:                                   # anchor: _text_lines lays out from the top of the frame
        h_ = bot - top
        anchor = str(tf.vertical_anchor or "").upper()
        if "BOTTOM" in anchor:
            top, bot = r[3] - (tf.margin_bottom if tf.margin_bottom is not None else 45720) / EMU - h_, \
                r[3] - (tf.margin_bottom if tf.margin_bottom is not None else 45720) / EMU
        elif "MIDDLE" in anchor:
            c = (r[1] + r[3]) / 2
            top, bot = c - h_ / 2, c + h_ / 2
    wid = max(ln[2] for ln in lines)
    al = lines[0][4]
    if "CENTER" in al:
        c = (r[0] + ml + r[2] - mr) / 2
        return (c - wid / 2, top, c + wid / 2, bot)
    if "RIGHT" in al:
        return (r[2] - mr - wid, top, r[2] - mr, bot)
    return (r[0] + ml, top, r[0] + ml + wid, bot)


def _p37(n, sl, out, faces):
    items = []
    for sh in _shapes(sl):
        if sh.has_text_frame if hasattr(sh, "has_text_frame") else False:
            try:
                k = _ink(sh, faces)
            except Exception:  # noqa: BLE001
                k = None
            if k is not None:
                items.append((sh, k))
    bad = []
    for i, (a, ka) in enumerate(items):                   # text against text, when one of them is a declared overlay
        for b, kb in items[i + 1:]:
            if not ((_nm(a) or "").startswith("ov_") or (_nm(b) or "").startswith("ov_")):
                continue
            ix, iy = _inter(ka, kb)
            if ix > 0.03 and iy > 0.04:
                bad.append(f"the text '{a.text_frame.text.strip()[:20]}' overlaps '{b.text_frame.text.strip()[:20]}'")
    for sh in _shapes(sl):                                  # a connector's path through any text; a small marker on a text
        nm = _nm(sh) or ""
        if not nm.startswith("ov_") or nm.startswith(_PILL_PARTS) or _BACKGROUND.match(nm):
            continue
        if _is_line(sh):
            for o, k in items:
                if o is not sh and _seg_hits(sh, _grow(k, -0.02)):
                    bad.append(f"the line {nm} runs through '{o.text_frame.text.strip()[:20]}'")
                    break
            continue
        r = _vis_rect(sh)
        if r is None or (r[2] - r[0]) * (r[3] - r[1]) > 0.12 or getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip():
            continue
        if _prst(sh) not in ("ellipse", "diamond", "triangle", "rightArrow", "downArrow", "upArrow", "leftArrow"):
            continue
        for o, k in items:
            ix, iy = _inter(r, k)
            if ix > 0.03 and iy > 0.04:
                bad.append(f"the marker {nm} sits on '{o.text_frame.text.strip()[:20]}'")
                break
    if bad:
        out.append(F("P37", "overlay_clash", f"Slide {n}: {'; '.join(bad[:3])}. Move the label, line or marker clear of "
                     "the text.", slide=n, measured=len(bad), fix_scope="renderer"))


def layout_findings(path: str) -> list[str]:
    with _memo_scope():
        return _layout_findings(path)


def _layout_findings(path: str) -> list[str]:
    """What a reader sees at once on a deck built or edited by hand (python-pptx, edit_office_file), for the look
    step: text that runs out of its box (measure_pptx, as P5), text over other text, and P33 (text across a slanted
    edge, text that does not stand out from its fill). The engine's own builds get the full rules in validate_pptx;
    these are the ones that hold for any deck."""
    from pptx import Presentation
    prs = Presentation(path)
    over: dict = {}
    try:
        from .common import load_rules
        from .measure_pptx import measure
        for s_ in measure(path, load_rules())["slides"]:
            for sh in s_["shapes"]:
                ov = sh.get("overflow") or {}
                if ov.get("overflow_lines"):
                    over.setdefault(s_["n"], []).append(
                        f"\"{(sh.get('text') or '').strip().splitlines()[-1][:40]}\" runs {ov['overflow_lines']} "
                        f"line{'s' if ov['overflow_lines'] > 1 else ''} past its box")
    except Exception as _swx:  # noqa: BLE001 - a deck the measurer cannot read: the other checks still run
        swallowed(_swx, "forge.visual_check.layout_findings")
    faces = dict(_faces(path))
    try:
        from .requested import _theme as _thm
        faces["_colors"] = _thm(path)[0]
    except Exception as _swx:  # noqa: BLE001
        swallowed(_swx, "forge.visual_check.layout_findings")
    out: list[str] = []
    for n, sl in enumerate(prs.slides, 1):
        texts = []
        for sh in _shapes(sl):
            if getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip():
                try:
                    r = _extent(sh, faces)
                except Exception:  # noqa: BLE001
                    r = None
                if r is not None:
                    texts.append((sh, r))
        hits = []
        for i, (a, ra) in enumerate(texts):
            for b, rb in texts[i + 1:]:
                ix, iy = _inter(ra, rb)
                if ix > 0.05 and iy > 0.05:
                    try:                                  # 0.0.33: and where the words really are (a short label
                        ka, kb_ = _ink(a, faces), _ink(b, faces)   # centred in a wide wedge leaves its corners
                    except Exception:  # noqa: BLE001     # free for the next wedge's label or a number badge)
                        ka = kb_ = None
                    if ka is not None and kb_ is not None:
                        jx, jy = _inter(ka, kb_)
                        if not (jx > 0.03 and jy > 0.03):
                            continue
                    hits.append(f"\"{a.text_frame.text.strip()[:30]}\" overlaps \"{b.text_frame.text.strip()[:30]}\"")
        if over.get(n):
            out.append(f"Slide {n}: text does not fit: " + "; ".join(over[n][:3]) + ". Cut words or make the box "
                       "bigger.")
        if hits:
            out.append(f"Slide {n}: text overlaps other text: " + "; ".join(hits[:3]))
        found: list[dict] = []
        try:
            _p33(n, sl, found, faces)
        except Exception as _swx:  # noqa: BLE001
            swallowed(_swx, "forge.visual_check.layout_findings")
        out += [f["message"] for f in found]
    return out


def check(path: str, brief: dict | None = None) -> list[dict]:
    with _memo_scope():
        return _check(path, brief)


def _check(path: str, brief: dict | None = None) -> list[dict]:
    """Failures for rules P23-P34 (P27 only when the brief says which stamps it allows)."""
    try:
        from pptx import Presentation
        prs = Presentation(path)
    except Exception as e:  # noqa: BLE001
        return [F(r, "visual", f"The visual checks could not read the deck ({type(e).__name__}).", status="not_run",
                  severity="info", fix_scope="renderer") for r in ("P23", "P24", "P25", "P26", "P27")]
    try:
        from .requested import _theme
        face = _theme(path)[1].get("major") or "Segoe UI"
    except Exception:  # noqa: BLE001
        face = "Segoe UI"
    out: list[dict] = []
    stamps = (brief or {}).get("stamps")
    from .requested import is_stamp, stamp_ok
    faces = dict(_faces(path))
    try:
        from .requested import _theme as _thm
        faces["_colors"] = _thm(path)[0]                 # theme colours, for P33's contrast
    except Exception as _swx:  # noqa: BLE001
        swallowed(_swx, "forge.visual_check.check")
    for n, sl in enumerate(prs.slides, 1):
        for fn in (_p23, _p24, _p25, _p30):
            try:
                fn(n, sl, out)
            except Exception as _swx:  # noqa: BLE001 - a check that cannot read a shape never breaks validation
                swallowed(_swx, "forge.visual_check.check")
        try:
            _p26(n, sl, out, face)
        except Exception as _swx:  # noqa: BLE001
            swallowed(_swx, "forge.visual_check.check")
        for fn in (_p24_unfinished, _p31, _p32, _p33, _p37):
            try:
                fn(n, sl, out, faces)
            except Exception as _swx:  # noqa: BLE001
                swallowed(_swx, "forge.visual_check.check")
        if stamps is not None:
            bad = [sh.text_frame.text.strip() for sh in _shapes(sl) if sh.has_text_frame and _nm(sh).startswith("ov_Tag")
                   and is_stamp(sh.text_frame.text) and not stamp_ok(sh.text_frame.text, set(stamps))]
            if bad:
                out.append(F("P27", "stray_stamp", f"Slide {n}: the stamp '{bad[0]}' was not asked for in the brief. "
                             "Remove it.", slide=n, fix_scope="renderer"))
    try:
        from .unfinished import section_marks
        for n, what in section_marks(prs.slides):
            out.append(F("P24", "section_mark", f"Slide {n}: {what}. Number the sections in order on every page, or on none.",
                         slide=n, fix_scope="renderer"))
    except Exception as _swx:  # noqa: BLE001
        swallowed(_swx, "forge.visual_check.check")
    try:
        from .sizing import deck_failures
        out += deck_failures(path, prs)
    except Exception as e:  # noqa: BLE001 - reported, never a pass
        out.append(F("P34", "market_sizes", f"Not checked: the sizing check could not run ({type(e).__name__}).",
                     status="not_run", severity="info", fix_scope="content"))
    try:
        from .quantifiers import deck_failures as _shares
        out += _shares(path, prs)
    except Exception as e:  # noqa: BLE001 - reported, never a pass
        out.append(F("P35", "title_share", f"Not checked: the share-word check could not run ({type(e).__name__}).",
                     status="not_run", severity="info", fix_scope="content"))
    try:
        from .quantifiers import arith_deck_failures as _arith
        out += _arith(path, prs)
    except Exception as e:  # noqa: BLE001 - reported, never a pass
        out.append(F("P36", "text_arithmetic", f"Not checked: the text arithmetic check could not run "
                     f"({type(e).__name__}).", status="not_run", severity="info", fix_scope="content"))
    if stamps is None:
        out.append(F("P27", "stray_stamp", "No brief given; stamps were not checked.", status="not_run",
                     severity="info", fix_scope="renderer"))
    return out
