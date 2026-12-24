"""Geometry checks on a built deck, no model: what a reviewer sees that a text lint does not (Hamza's water-deck review, 9 Dec 2026).
- text boxes that sit on a table or chart frame (the page-7 footnote printed over a table row)
- the same graphic on two pages (a loop drawn on pages 4 and 8: same shape structure, same positions)
- the same icon picture on one slide or on neighbouring slides
- a page with a title and no body at all (water21 page 2)
Each finding is (slide number, message) on the LATER page, so that page alone is rewritten."""
from __future__ import annotations

import collections
import re
from pptx.enum.text import PP_ALIGN
import hashlib

from meshpool_harness.core.swallowed import swallowed



# Labels the renderer draws onto its own chart at data positions (a football field's reference-price label sits in the
# head room the chart leaves above its bars). 0.0.37: "Market price: 21.20 EGP" was reported as text on the chart.
_ON_CHART = re.compile(r"^ov_(?:MarkerLabel|RangeLow|RangeHigh)\d+$")

def _shapes(sl):
    for sh in sl.shapes:
        if sh.shape_type == 6:                       # a group: its children count
            try:
                yield from _flat(sh)
            except Exception:  # noqa: BLE001
                yield sh
        else:
            yield sh


def _flat(g):
    for c in g.shapes:
        if c.shape_type == 6:
            yield from _flat(c)
        else:
            yield c


def _box(sh):
    try:
        return sh.left / 914400, sh.top / 914400, sh.width / 914400, sh.height / 914400
    except Exception:  # noqa: BLE001
        return None


def _inter(a, b) -> float:
    x = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    y = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return x * y


def _geom(sh) -> str:
    try:
        v = sh._element.xpath(".//a:prstGeom/@prst")
        return v[0] if v else str(sh.shape_type)
    except Exception:  # noqa: BLE001
        return "?"


def _text_of(sh) -> str:
    return sh.text_frame.text.strip() if getattr(sh, "has_text_frame", False) and sh.has_text_frame else ""


import re as _re_mod
_re_w = _re_mod.compile(r"[a-z0-9]+")


def _lum_hex(h: str) -> float:
    def ch(v):
        v = int(v, 16) / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(h[0:2]) + 0.7152 * ch(h[2:4]) + 0.0722 * ch(h[4:6])


LABEL_GAP = 0.04                      # inches: two labels on one line closer than this read as one word


def _label_ink(sh):
    """(left, top, right, bottom, text) of the drawn text of a one-line label, in inches, or None. The width is
    measured with the deck's body font metrics; a word that cannot wrap runs past its box, centred or aligned as the
    paragraph says."""
    try:
        tf = sh.text_frame
        paras = [p for p in tf.paragraphs if p.text.strip()]
        if len(paras) != 1:
            return None
        text = paras[0].text.strip()
        if not text or len(text) > 30:
            return None
        size, bold = 18.0, False
        for r in paras[0].runs:
            if r.font.size:
                size = r.font.size.pt
            bold = bold or bool(r.font.bold)
        from .common import text_width_in
        from .render import _font
        ink = text_width_in(text, size, _font("body", bold))
        x, y, w, h = _box(sh)
        ml = (tf.margin_left if tf.margin_left is not None else 91440) / 914400
        mr = (tf.margin_right if tf.margin_right is not None else 91440) / 914400
        inner = max(0.0, w - ml - mr)
        if " " in text and tf.word_wrap is not False and ink > inner:
            return None                           # it wraps inside its box: one line no longer
        al = paras[0].alignment
        al = int(al) if al is not None else 1
        if al == 2:                               # centre
            c = x + ml + inner / 2
            left = c - ink / 2
        elif al == 3:                             # right
            left = x + w - mr - ink
        else:
            left = x + ml
        line = size * 1.2 / 72
        anchor = tf.vertical_anchor
        top = y + (h - line) / 2 if anchor is not None and int(anchor) == 3 else \
            (y + h - line if anchor is not None and int(anchor) == 4 else y + (tf.margin_top or 45720) / 914400)
        return left, top, left + ink, top + line, text
    except Exception:  # noqa: BLE001 - a label that cannot be measured is not judged
        return None


def label_collision(shapes) -> tuple[str, str] | None:
    """The first two one-line labels of a slide whose drawn text touches or overlaps, or None."""
    inks = [i for i in (_label_ink(s) for s in shapes) if i]
    for k, a_ in enumerate(inks):
        for b_ in inks[k + 1:]:
            vy = min(a_[3], b_[3]) - max(a_[1], b_[1])
            if vy < 0.5 * min(a_[3] - a_[1], b_[3] - b_[1]):
                continue                          # not on the same line
            gap = max(b_[0] - a_[2], a_[0] - b_[2])
            if gap < LABEL_GAP:
                return a_[4], b_[4]
    return None


def contrast_findings(prs) -> list[tuple[int, str]]:
    """Text unreadable on the fill behind it (ratio under 3:1): the shape's own solid fill, or else the topmost solid-filled shape under
    its centre; a run without a colour is read as black (what the template's default text draws as on a light fill)."""
    out = []
    for n, sl in enumerate(prs.slides, 1):
        shapes = [s for s in sl.shapes]
        fills = []
        for s in shapes:
            try:
                if not s.is_placeholder and s.fill.type == 1:
                    fills.append((s, str(s.fill.fore_color.rgb)))
            except Exception:  # noqa: BLE001
                continue
        for sh in shapes:
            try:
                if not (sh.has_text_frame and sh.text_frame.text.strip()):
                    continue
                bg = None
                own = False
                try:
                    if sh.fill.type == 1:
                        bg = str(sh.fill.fore_color.rgb); own = True
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "forge.layoutcheck.fill")
                if bg is None:
                    cx, cy = sh.left + sh.width / 2, sh.top + sh.height / 2
                    for f, c in fills:
                        if f is not sh and f.left <= cx <= f.left + f.width and f.top <= cy <= f.top + f.height and f.width * f.height > sh.width * sh.height * 0.9:
                            bg = c
                if bg is None:
                    continue
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if not r.text.strip():
                            continue
                        fg = "000000"
                        if r.font.color and r.font.color.type is not None and r.font.color.rgb is not None:
                            fg = str(r.font.color.rgb)
                        elif not own and not sh.is_placeholder:
                            pass
                        a, b = sorted((_lum_hex(fg), _lum_hex(bg)), reverse=True)
                        if (a + 0.05) / (b + 0.05) < 3.0:
                            out.append((n, f"the text '{r.text.strip()[:30]}' is unreadable on its fill ({fg} on {bg}): use white on dark fills and dark text on light fills"))
                            raise StopIteration
            except StopIteration:
                continue
            except Exception:  # noqa: BLE001
                continue
    return out


def _parallel(a: str, b: str) -> bool:
    """Two labels built on one pattern, the shared figure in the same bracket ("Trading multiples (weight 0%)" and
    "Precedent transactions (weight 0%)"): rows of a grid naming different things, not one point said twice."""
    br = re.compile(r"\([^()]*\d[^()]*\)")
    pa, pb = br.findall(a), br.findall(b)
    if not pa or pa != pb:
        return False
    rest = lambda t: {w.lower() for w in re.findall(r"[A-Za-z]{4,}", br.sub(" ", t))}   # noqa: E731
    return not (rest(a) & rest(b))


def _ink(sh, box):
    """The part of a text box its text covers: a one-line, left-aligned label in a wide box covers only its own
    width ("7,909 EGP m" in an 8 in stat box does not reach the label set 3.8 in to its right)."""
    try:
        tf = sh.text_frame
        paras = [p for p in tf.paragraphs if p.text.strip()]
        if len(paras) != 1 or paras[0].alignment not in (None, PP_ALIGN.LEFT):
            return box
        sz = max([r.font.size.pt for r in paras[0].runs if r.font.size] or [18])
        w = len(paras[0].text) * sz * 0.56 / 72 + 0.15
        return (box[0], box[1], min(box[2], w), box[3]) if w < box[2] else box
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "forge.layoutcheck.ink")
        return box


def _badge_in_margin(a, ba, b, bb) -> bool:
    """A number badge ("01") drawn in a card's left inset, clear of the card's text: the card's text starts right of
    the badge. 0.0.37: every numbered point card on the Edita deck was reported as two texts on top of each other."""
    for x, bx, y, by in ((a, ba, b, bb), (b, bb, a, ba)):
        if len((_text_of(x) or "").strip()) <= 3:
            try:
                ml = (y.text_frame.margin_left or 0) / 914400
            except Exception:  # noqa: BLE001
                continue
            if by[0] + ml >= bx[0] + bx[2] - 0.02:
                return True
    return False


def repeated_points(prs) -> list[tuple[int, str]]:
    """Two short text boxes on one page that carry the same figure and a shared key word say the same thing twice ("Math & Music
    drew 93" and "Our best internal event drew 93"): the page says it once."""
    import re as _r
    out: list[tuple[int, str]] = []
    for n, sl in enumerate(prs.slides, 1):
        items = []
        for sh in _shapes(sl):
            t = _text_of(sh)
            ws = t.split()
            if sh.name in ("Source", "Footnotes", "Firm") or t.lstrip().lower().startswith(("source:", "sources:")):
                continue                                   # where the page's facts come from is not a point
            if sh.has_text_frame and 3 <= len(ws) <= 14 and "\n" not in t.strip():
                nums = frozenset(_r.findall(r"\d[\d,.]*", t))
                if nums:
                    items.append((t, nums, {w.lower() for w in _r.findall(r"[A-Za-z]{4,}", t)}))
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                if a[1] == b[1] and a[2] & b[2] and a[0] != b[0] and not (len(a[1]) > 1) and not _parallel(a[0], b[0]):
                    out.append((n, f"the points '{a[0][:30]}' and '{b[0][:30]}' say the same thing twice: state the figure once and use the other point for a different fact"))
                    break
    return out


def findings(path, sources=None) -> list[tuple[int, str]]:
    from pptx import Presentation
    out: list[tuple[int, str]] = []
    try:
        prs = Presentation(str(path))
    except Exception:  # noqa: BLE001
        return out
    out += contrast_findings(prs)
    out += repeated_points(prs)
    try:                                                  # a sentence or phrase that stops before it is finished
        from . import cutoff as _CO
        out += _CO.findings(prs, sources)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "forge.layoutcheck.cutoff")
    mixes: list = []
    icon_last: dict = {}
    seen_charts: dict = {}
    for n, sl in enumerate(prs.slides, 1):                # the same chart data on two pages is one exhibit shown twice
        for sh in sl.shapes:
            if getattr(sh, "has_chart", False) and sh.has_chart:
                try:
                    ch = sh.chart
                    key = tuple(sorted(tuple(sorted(round(v or 0, 4) for v in s.values)) for s in ch.plots[0].series))   # the same numbers, whatever the order or labels
                except Exception:  # noqa: BLE001
                    continue
                if key in seen_charts and seen_charts[key] != n:
                    out.append((n, f"this chart shows the same data as the chart on page {seen_charts[key]}: show a different exhibit here (another cut of the data, a table or a library visual)"))
                seen_charts.setdefault(key, n)
    tab_words: list = []                                  # two tables that say the same thing (findings, then recommendations)
    for n, sl in enumerate(prs.slides, 1):
        for sh in sl.shapes:
            if getattr(sh, "has_table", False) and sh.has_table:
                ws = set(w for r in sh.table.rows for c in r.cells for w in _re_w.findall(c.text.lower()) if len(w) > 3)
                if len(ws) >= 12:
                    for ws0, n0 in tab_words:
                        if n0 != n and len(ws & ws0) / len(ws | ws0) >= 0.35:
                            out.append((n, f"this table repeats the table on page {n0}: show something new here (a chart, the decision, the next step) instead of the same rows"))
                            break
                    tab_words.append((ws, n))
    # a stated average or total must be what the page's own series add up to (the partner average that left a row out)
    import re as _re0
    for n, sl in enumerate(prs.slides, 1):
        series: list = []
        for sh in sl.shapes:
            try:
                if getattr(sh, "has_chart", False) and sh.has_chart:
                    series += [[float(v) for v in s_.values if v is not None] for s_ in sh.chart.plots[0].series]
                elif getattr(sh, "has_table", False) and sh.has_table:
                    from .table_check import reading_order
                    rows = [[c.text for c in r] for r in reading_order(sh.table)][1:]
                    for j in range(1, len(rows[0]) if rows else 0):
                        col = [float(_re0.sub(r"[^0-9.\-]", "", r_[j])) for r_ in rows if _re0.search(r"\d", r_[j])]
                        if len(col) >= 3 and len(col) == len(rows):
                            series.append(col)
            except Exception:  # noqa: BLE001
                continue
        series = [x for x in series if len(x) >= 3]
        if not series:
            continue
        body = " ".join(_text_of(x) or "" for x in _shapes(sl))
        for m in _re0.finditer(r"(?i)\b(average|avg\.?|mean|total|sum)\b[^0-9\n]{0,25}(\d[\d,]*\.?\d*)", body):
            try:
                v = float(m.group(2).replace(",", "").rstrip("."))
            except ValueError:
                continue
            kind = m.group(1).lower()
            prev = body[:m.start()].split()[-1].lower().strip(",.;:()") if body[:m.start()].split() else ""
            if prev and prev not in ("the", "a", "an", "overall", "an", "is", "was", "at", "and", "of", "with", "average", "total", "our", "this", "that", "its", "their", "across", "to", "from", "by", "in", "on"):
                continue                                      # 'academic average', 'partner total': a stated subset, not the page's whole series
            cands = [(sum(x) / len(x)) if kind in ("average", "avg", "avg.", "mean") else sum(x) for x in series]
            if v and not any(abs(v - c) <= 0.015 * max(abs(c), 1e-9) + 0.051 for c in cands) and any(0.0 < abs(v - c) / max(abs(c), 1e-9) <= 0.25 for c in cands):   # a near miss (a row left out), not a subset figure
                out.append((n, f"the page says '{m.group(0).strip()}' but its own data gives {', '.join(f'{c:.4g}' for c in cands[:3])}: recompute it from every row of the data (a row left out changes it) and state the right figure"))
    # the same labelled figure (e.g. 'academic average') with two different values on different pages
    import re as _re1
    seen_fig: dict = {}
    for n, sl in enumerate(prs.slides, 1):
        body = " ".join(_text_of(x) or "" for x in _shapes(sl))
        for m in _re1.finditer(r"(?i)\b([a-z]+(?: [a-z]+)?)\s+(average|avg\.?|mean|total)\b(?: of| is| was| at|:)?\s*(\d[\d,]*\.?\d*)", body):
            qual = m.group(1).lower().split()[-1]
            if qual in ("the", "a", "an", "of", "and", "is", "was", "at", "with", "an", "our", "its", "their", "this", "that"):
                continue
            try:
                v = float(m.group(3).replace(",", "").rstrip("."))
            except ValueError:
                continue
            k = (qual, m.group(2).lower().rstrip("."))
            if k in seen_fig and seen_fig[k][1] != n and abs(v - seen_fig[k][0]) > 0.015 * max(abs(v), 1e-9) + 0.051:
                out.append((n, f"the {qual} {k[1]} is {v:g} here but {seen_fig[k][0]:g} on page {seen_fig[k][1]}: one figure, one value; recompute it once from the facts and use it on every page"))
            seen_fig.setdefault(k, (v, n))
    # a note may not cite a number the slides do not carry ("the 183")
    import re as _re
    for n, sl in enumerate(prs.slides, 1):
        if not sl.has_notes_slide:
            continue
        note = sl.notes_slide.notes_text_frame.text if sl.notes_slide.notes_text_frame is not None else ""
        body = " ".join(_text_of(s) or "" for s in _shapes(sl))
        allt = " ".join(" ".join(_text_of(s) or "" for s in _shapes(x)) for x in prs.slides)
        for m in _re.finditer(r"\bthe (\d[\d,.]*)\b", note):
            v = m.group(1).rstrip(".,")
            if len(v) > 1 and v not in allt:
                out.append((n, f"the speaker note cites 'the {v}', which appears nowhere on the slides: state what it counts, with its source, or remove it"))
    for n, sl in enumerate(prs.slides, 1):
        if n == 1:
            continue
        shapes = [s for s in _shapes(sl) if _box(s)]
        texts = [s for s in shapes if _text_of(s)]
        frames = [s for s in sl.shapes if getattr(s, "has_table", False) and s.has_table or getattr(s, "has_chart", False) and s.has_chart]
        # 1. a text box on a table or chart frame (not the frame's own caption inside it)
        for t in texts:
            if _ON_CHART.match(t.name or ""):   # the renderer's own labels, placed in the room it left on the chart
                continue
            tb = _box(t)
            area = max(tb[2] * tb[3], 1e-6)
            for f in frames:
                fb = _box(f)
                if _inter(tb, fb) / area > 0.25 and t.top > f.top - 1 and len(_text_of(t)) > 12:
                    out.append((n, f"the text '{_text_of(t)[:40]}' sits on top of a table/chart: move it clear of the exhibit, or shrink the exhibit"))
                    break
        # 1b. a table is taller than its frame says (wrapped cells grow the rows): its real bottom may not reach the text under it
        for f in frames:
            if not (getattr(f, "has_table", False) and f.has_table):
                continue
            try:
                fb = _box(f); tbl = f.table; need = 0.0
                widths = [c.width / 914400 for c in tbl.columns]
                for ri, row in enumerate(tbl.rows):
                    rh = row.height / 914400
                    for ci, cell in enumerate(row.cells):
                        sz = 12
                        for pa in cell.text_frame.paragraphs:
                            for r in pa.runs:
                                if r.font.size:
                                    sz = r.font.size.pt
                        chars = max(4, int(widths[ci] * 72 / (sz * 0.52)))
                        lines = sum(max(1, -(-len(pa.text) // chars)) for pa in cell.text_frame.paragraphs)
                        rh = max(rh, lines * sz * 1.2 / 72 + 0.1)
                    need += rh
                bottom = fb[1] + need
                for t in texts:
                    tb2 = _box(t)
                    if tb2[1] > fb[1] + 0.3 and tb2[1] < bottom - 0.05 and tb2[0] < fb[0] + fb[2] and tb2[0] + tb2[2] > fb[0] and len(_text_of(t)) > 12:
                        out.append((n, f"the table is taller than its frame (about {need:.1f} in once cells wrap) and runs under the text '{_text_of(t)[:30]}': shorten the cells, drop a row or move the text"))
                        break
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "forge.layoutcheck.table_height")
        # 1c. two text boxes on top of each other
        for i_, a_ in enumerate(texts):
            ba = _ink(a_, _box(a_))
            for b_ in texts[i_ + 1:]:
                bb = _ink(b_, _box(b_))
                small = max(min(ba[2] * ba[3], bb[2] * bb[3]), 1e-6)
                if _inter(ba, bb) / small > 0.3 and not (a_.is_placeholder or b_.is_placeholder) \
                        and not _badge_in_margin(a_, ba, b_, bb):
                    out.append((n, f"the texts '{_text_of(a_)[:25]}' and '{_text_of(b_)[:25]}' overlap: move one clear of the other"))
                    break
            else:
                continue
            break
        # 1g. short labels whose drawn text runs into each other (axis ticks wider than their spacing): the boxes may
        # overlap only a little while the words themselves touch ("1,000,00010,000,000", water21 page 3)
        hit = label_collision(texts)
        if hit:
            short = " (for example 1M, 10M)" if re.search(r"\d,\d{3},\d{3}", hit[0] + hit[1]) else ""
            out.append((n, f"the labels '{hit[0]}' and '{hit[1]}' overlap where they are drawn: space them further "
                           f"apart, show fewer of them or shorten them{short}"))
        # 1e. a chart frame with no drawn data (a chart that did not draw leaves half the page empty)
        for f in frames:
            try:
                if getattr(f, "has_chart", False) and f.has_chart:
                    vals = [v for pl in f.chart.plots for se in pl.series for v in se.values if v is not None]
                    if not vals or not any(abs(float(v)) > 0 for v in vals):
                        out.append((n, "a chart on the page has no data to draw: give it its series or replace it with a table or a visual"))
                        break
            except Exception:  # noqa: BLE001
                continue
        # 1f. a large empty region inside the content frame (half a page with nothing in it)
        try:
            gx0, gx1, gy0, gy1, cw, ch_ = 0.4, 12.9, 1.4, 6.0, 0.5, 0.46
            cols, rows_ = int((gx1 - gx0) / cw), int((gy1 - gy0) / ch_)
            grid = [[False] * cols for _ in range(rows_)]
            for sh in shapes:
                bx = _box(sh)
                if not bx or sh.is_placeholder and not _text_of(sh):
                    continue
                if sh.shape_type == 1 and not _text_of(sh) and not (sh.fill.type == 1):
                    continue
                if getattr(sh, "has_chart", False) and sh.has_chart:
                    try:
                        if not [v for pl in sh.chart.plots for se in pl.series for v in se.values if v is not None]:
                            continue
                    except Exception as _e:  # noqa: BLE001
                        swallowed(_e, "forge.layoutcheck.chart_values")
                for r_ in range(rows_):
                    for c_ in range(cols):
                        cx0, cy0 = gx0 + c_ * cw, gy0 + r_ * ch_
                        ox = max(0, min(bx[0] + bx[2], cx0 + cw) - max(bx[0], cx0))
                        oy = max(0, min(bx[1] + bx[3], cy0 + ch_) - max(bx[1], cy0))
                        if ox * oy > 0.3 * cw * ch_:
                            grid[r_][c_] = True
            best_area, heights = 0, [0] * cols            # largest empty rectangle (histogram method)
            for r_ in range(rows_):
                heights = [(heights[c_] + 1) if not grid[r_][c_] else 0 for c_ in range(cols)]
                for c_ in range(cols):
                    mn = heights[c_]
                    for d_ in range(c_, cols):
                        mn = min(mn, heights[d_])
                        if mn == 0:
                            break
                        best_area = max(best_area, mn * (d_ - c_ + 1))
            if best_area >= 0.4 * cols * rows_ and len([s for s in shapes if _text_of(s)]) >= 1:
                out.append((n, "about half of the page body is empty: fill it with the exhibit it is meant to hold or resize the other content to use the space"))
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "forge.layoutcheck.blank_region")
        # 1d. a big filled box with nothing in it
        for sh in shapes:
            try:
                bx = _box(sh)
                if sh.shape_type == 1 and sh.fill.type == 1 and bx[2] > 2 and bx[3] > 0.9 and not _text_of(sh) and 1.3 < bx[1] < 6.4:
                    inside = [t for t in texts if _inter(_box(t), bx) / max(_box(t)[2] * _box(t)[3], 1e-6) > 0.5]
                    if not inside and not any(getattr(f, "has_chart", False) and f.has_chart or getattr(f, "has_table", False) and f.has_table for f in frames if _inter(_box(f), bx) > 0):
                        out.append((n, "an empty filled box sits on the page: put its content in it or remove it"))
                        break
            except Exception:  # noqa: BLE001
                continue
        # 2. no body at all
        body = [s for s in shapes if 1.3 < s.top / 914400 < 6.6 and (_text_of(s) or s.shape_type in (13, 19) or getattr(s, "has_chart", False))]
        if not body:
            out.append((n, "the page has a title and no body: add the exhibit and its supporting points, or cut the page"))
        # 3. the same graphic as an earlier page (>= 5 non-text shapes with the same geometry and positions)
        geo = sorted((_geom(s), round(_box(s)[0], 1), round(_box(s)[1], 1),
                      round(_box(s)[2], 1), round(_box(s)[3], 1)) for s in shapes if not _text_of(s) and s.shape_type != 13)
        if len(geo) >= 8:                       # a larger graphic is the same one when its shape mix is (80% overlap), at any size or place
            mix = collections.Counter(g[0] for g in geo)
            for m_, pg in mixes:
                inter = sum(min(mix[k], m_[k]) for k in mix)
                union = sum(max(mix[k], m_[k]) for k in set(mix) | set(m_))
                if union and inter / union >= 0.8:
                    out.append((n, f"this page draws the same graphic as page {pg}: a deck never shows one visual twice; use a different "
                                   "layout, chart or map here"))
                    break
            else:
                mixes.append((mix, n))
        # 4. the same icon picture on the same or the next slide
        pics = set()
        for s in shapes:
            if s.shape_type == 13:
                try:
                    pics.add(hashlib.md5(s.image.blob).hexdigest())
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "forge.layoutcheck.image")
        for h in pics:
            if h in icon_last and n - icon_last[h] <= 1:
                out.append((n, f"an icon repeats one used on page {icon_last[h]}: no icon twice on a slide or on neighbouring slides"))
                break
        for h in pics:
            icon_last[h] = n
    return out
