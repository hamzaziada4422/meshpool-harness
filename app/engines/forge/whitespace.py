"""P20: dead space. The largest empty rectangle in a slide's body, measured on the rendered page.

Calibrated on the reference decks (scratchpad measurement, 13 Nov 2026): McKinsey content pages have a median of 6%
of the body as their largest empty block (p90 12%, max 17% bar one page at 30%); Bain content pages 13-15%. Light
grey panels count as empty: a panel with nothing in it is still dead space.
"""
from __future__ import annotations

import numpy as np


def largest_empty(mask: np.ndarray) -> tuple[int, int, int, int, int]:
    """mask True = empty. Returns (area, top_row, left_col, rows, cols) of the largest all-empty rectangle."""
    R, C = mask.shape
    h = np.zeros(C, int)
    best = (0, 0, 0, 0, 0)
    for r in range(R):
        h = np.where(mask[r], h + 1, 0)
        st: list[tuple[int, int]] = []
        for c in range(C + 1):
            cur = int(h[c]) if c < C else 0
            start = c
            while st and st[-1][1] >= cur:
                s, hh = st.pop()
                if hh * (c - s) > best[0]:
                    best = (hh * (c - s), r - hh + 1, s, hh, c - s)
                start = s
            st.append((start, cur))
    return best


def _gray(page, dpi: int):
    """The page as a grayscale PIL image, rendered under the app-wide PDFium lock (bitmap closed at once)."""
    from meshpool_harness import pdfium_lock as PL
    with PL.LOCK:
        return PL.page_image(page, scale=dpi / 72, mode="L")


def page_empty(page, width_in: float, height_in: float, top: float, bottom: float, side: float = 0.04,
               dpi: int = 20, light: int = 225, filled: list | None = None) -> dict:
    """Largest empty block inside the body band [top, bottom] (fractions of page height) of a pypdfium2 page.
    `filled` boxes (x, y, w, h in inches; chart frames) count as content: white space inside a plot is data, not
    layout."""
    img = np.asarray(_gray(page, dpi), dtype=int)
    H, W = img.shape
    for (bx, by, bw, bh) in filled or []:
        img[int(by / height_in * H):int((by + bh) / height_in * H), int(bx / width_in * W):int((bx + bw) / width_in * W)] = 0
    y0, y1, x0, x1 = int(top * H), int(bottom * H), int(side * W), int((1 - side) * W)
    body = img[y0:y1, x0:x1] > light
    area, r, c, rows, cols = largest_empty(body)
    ph, pw = height_in / H, width_in / W
    return {"share": area / body.size if body.size else 0.0, "w_in": cols * pw, "h_in": rows * ph,
            "x_in": (x0 + c) * pw, "y_in": (y0 + r) * ph}


def where(e: dict, W: float, H: float) -> str:
    cx, cy = e["x_in"] + e["w_in"] / 2, e["y_in"] + e["h_in"] / 2
    v = "upper" if cy < H * 0.45 else ("lower" if cy > H * 0.6 else "middle")
    hz = "left" if cx < W * 0.4 else ("right" if cx > W * 0.6 else "centre")
    return f"{v} {hz}" if not (v == "middle" and hz == "centre") else "centre"


def bottom_blank(page, width_in: float, height_in: float, top_in: float, rule_in: float, notes: bool = False,
                 left_in: float = 0.6, right_in: float | None = None, dpi: int = 50, light: int = 250) -> dict:
    """How far above its foot a slide's content ends: the blank band under the lowest content row of the body, as a
    share of the body height. The body runs from `top_in` to the source rule (`rule_in`), or to the first footnote
    line when the slide has footnotes; light grey panels count as content here (a panel that fits its text is not
    empty space), only white is blank. `right_in` limits the columns read (an argument half-panel that runs the full
    height is left out)."""
    img = np.asarray(_gray(page, dpi), dtype=int)
    H, W = img.shape
    px = lambda inch: max(0, min(H - 1, int(inch * dpi)))  # noqa: E731
    x0 = int(left_in / width_in * W)
    x1 = int((right_in if right_in else width_in - left_in) / width_in * W)
    band = img[:, x0:int((width_in - left_in) / width_in * W)] < 235
    dark = band.any(axis=1)
    solid = band.mean(axis=1) > 0.5                       # a filled band, not a line of footnote text
    content = (img[:, x0:x1] < light).any(axis=1)
    limit = rule_in - 0.1
    if notes:                                             # walk up through the footnote lines (8 pt, small gaps)
        r = px(rule_in - 0.06)
        while r > px(top_in) and not dark[r]:
            r -= 1
        gap = 0
        while r > px(top_in) and r > px(rule_in - 0.6):  # three footnote lines at most
            if solid[r]:
                break
            gap = 0 if dark[r] else gap + 1
            if gap > 0.07 * dpi:
                break
            r -= 1
        limit = (r + gap) / dpi
    rows = np.where(content[px(top_in):px(limit)])[0]
    last = (rows.max() + px(top_in)) / dpi if len(rows) else top_in
    body = max(0.01, limit - top_in)
    return {"share": max(0.0, (limit - last) / body), "blank_in": max(0.0, limit - last), "content_to": last,
            "body_to": limit}


def strip_ends(page, width_in: float, height_in: float, top_in: float, bottom_in: float, strips: int = 3,
               side_in: float = 0.6, dpi: int = 40, light: int = 250) -> list[float]:
    """For each of `strips` vertical bands across the body, the share of the body height left blank under its lowest
    content row (1.0 for a band with nothing in it). Light grey panels count as content; only white is blank."""
    img = np.asarray(_gray(page, dpi), dtype=int)
    H, W = img.shape
    y0, y1 = int(top_in / height_in * H), int(bottom_in / height_in * H)
    x0, x1 = int(side_in / width_in * W), int((width_in - side_in) / width_in * W)
    out = []
    for k in range(strips):
        a = x0 + (x1 - x0) * k // strips
        b = x0 + (x1 - x0) * (k + 1) // strips
        rows = np.where((img[y0:y1, a:b] < light).any(axis=1))[0]
        out.append(1.0 if not len(rows) else max(0.0, (y1 - y0 - 1 - rows.max()) / max(1, y1 - y0)))
    return out


# ====================================================================== quality gate (Q1)
# Deterministic detectors on the built slide, read from the pptx geometry (no render needed, so they are fast and run on
# every draw). They catch what P20 (largest empty block on the render) does not: the bank deck's slide 4 ("38 bp 2021",
# "36 bp 2025" on a blank page) and slide 7 (three bullet columns under small icons). Each detector returns a problem
# {"code", "message", "fix"}; quality() returns one record per slide: {"n", "ok", "problems": [...], "metrics": {...}}.
#
#   dead_space       share of the body that is empty, or an empty band wider than a third of the body
#   thin_evidence    the whole content is one or two numbers, one comparison of two values, or a sham chart
#   words_only       blocks of bullets with no container, chart, table, tiles or diagram
#   unframed         three or more text blocks floating with no panel or header band
#
# Thresholds live in rules.yaml under quality.gate (defaults below).
import math
import re

GATE_DEFAULTS = {
    "body_top_in": 1.45, "foot_in": 7.02, "side_in": 0.6, "cell_in": 0.1, "pad_in": 0.12,
    "max_empty_share": 0.5,          # all empty cells of the body (text and exhibits dilated by pad_in)
    "max_empty_block": 0.32,         # largest empty rectangle, as a share of the body
    "gap_h_in": 1.5,                 # an empty rectangle this tall and gap_w_in wide is a gap between parts
    "gap_w_in": 3.0,
    "max_band": 1 / 3,               # an empty band (full height or full width of the body) wider than this
    "thin_numbers": 2, "thin_words": 60, "thin_numbers_short": 3, "thin_words_short": 25,
    "sham_points": 2,                # a chart with this many data points or fewer
    "words_only_blocks": 2, "words_only_min_words": 12, "words_only_framed": 0.25,
    "unframed_blocks": 3, "unframed_min_words": 6, "unframed_framed": 0.4,
    "exempt": ["cover", "section_divider", "appendix_divider", "agenda", "end", "closing", "next_steps"],
}
_CHROME = re.compile(r"^(Title|TitleRule|Source|SourceRule|Firm|Footnotes|ov_SectionNo|ov_Section|Footer|Logo|"
                     r"role_subtitle_Subtitle|Subtitle|Tracker|ov_Tracker|Stamp|ov_Stamp|SlideNo|Date)", re.I)
_YEAR = re.compile(r"^(19|20)\d\d$")
_NUM = re.compile(r"(?<![\w.])[-+]?[$£€]?\d[\d,]*(?:\.\d+)?")
_FLOW = ("chevron", "rightarrow", "homeplate", "pentagon", "leftarrow", "uparrow", "downarrow", "curvedright")
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def gate_settings(rules: dict | None = None) -> dict:
    cfg = dict(GATE_DEFAULTS)
    q = ((rules or {}).get("quality") or {}).get("gate") if isinstance(rules, dict) else None
    if isinstance(q, dict):
        cfg.update(q)
    return cfg


def _emu(v) -> float:
    return (v or 0) / 914400.0


def _flatten(shapes):
    for sh in shapes:
        if sh.shape_type == 6:                       # group
            yield from _flatten(sh.shapes)
        else:
            yield sh


def _sppr(sh):
    return getattr(sh._element, "spPr", None)


def _visible_fill(sh) -> bool:
    sp = _sppr(sh)
    return sp is not None and any(sp.find(_A + k) is not None for k in ("solidFill", "gradFill", "pattFill"))


def _visible_line(sh) -> bool:
    sp = _sppr(sh)
    ln = sp.find(_A + "ln") if sp is not None else None
    return ln is not None and ln.find(_A + "noFill") is None and ln.find(_A + "solidFill") is not None


def _prst(sh) -> str:
    sp = _sppr(sh)
    g = sp.find(_A + "prstGeom") if sp is not None else None
    return (g.get("prst") or "").lower() if g is not None else ""


_FONT: dict = {}


def _font():
    if "f" not in _FONT:
        try:
            from engines.forge.common import font_file
            _FONT["f"] = font_file("Arial", False, False, (("Arial", "Liberation Sans"),))[0]
        except Exception:  # noqa: BLE001
            _FONT["f"] = None
    return _FONT["f"]


def _width(text: str, pt: float) -> float:
    try:
        from engines.forge.common import text_width_in
        return text_width_in(text, pt, _font())
    except Exception:  # noqa: BLE001
        return len(text) * pt * 0.52 / 72


def _text_ink(sh):
    """(x, y, w, h) in inches of the text of a shape as it is drawn: wrapped lines at the run size, aligned in the box."""
    tf = sh.text_frame
    if not tf.text.strip():
        return None
    bx, by, bw, bh = _emu(sh.left), _emu(sh.top), _emu(sh.width), _emu(sh.height)
    ml = _emu(tf.margin_left if tf.margin_left is not None else 91440)
    mr = _emu(tf.margin_right if tf.margin_right is not None else 91440)
    mt = _emu(tf.margin_top if tf.margin_top is not None else 45720)
    mb = _emu(tf.margin_bottom if tf.margin_bottom is not None else 45720)
    inner = max(0.2, bw - ml - mr)
    wrap = tf.word_wrap is not False
    h = 0.0
    wmax = 0.0
    for p in tf.paragraphs:
        txt = "".join(r.text for r in p.runs) or p.text
        sizes = [r.font.size.pt for r in p.runs if r.font.size] or ([p.font.size.pt] if p.font.size else [])
        pt = max(sizes) if sizes else 14.0
        if not txt.strip():
            h += pt * 1.2 / 72
            continue
        lines, cur, wline = 1, "", 0.0
        for word in txt.split():
            trial = f"{cur} {word}".strip()
            w = _width(trial, pt)
            if wrap and cur and w > inner * 0.97:
                lines += 1
                wmax = max(wmax, wline)
                cur, wline = word, _width(word, pt)
            else:
                cur, wline = trial, w
            if wrap and wline > inner:                 # a word longer than the line (a web address) runs on over more
                lines, wline = lines + int(wline / inner), wline % inner
        wmax = max(wmax, wline)
        h += lines * pt * 1.2 / 72 + (p.space_before.pt / 72 if h and p.space_before else 0)
    w = min(inner, wmax) if wrap else wmax
    h = h + mt + mb
    if bh:
        h = min(h, bh)
    anchor = tf._txBody.bodyPr.get("anchor") or "t"
    y = by if anchor == "t" else (by + (bh - h) / 2 if anchor == "ctr" else by + bh - h)
    algn = next((p.alignment for p in tf.paragraphs if p.text.strip()), None)
    a = str(algn or "")
    x = bx + ml
    if "CENTER" in a:
        x = bx + (bw - w) / 2
    elif "RIGHT" in a:
        x = bx + bw - mr - w
    return (x, y, w, h)


def _inside(inner, outer, tol=0.05) -> bool:
    cx, cy = inner[0] + inner[2] / 2, inner[1] + inner[3] / 2
    return outer[0] - tol <= cx <= outer[0] + outer[2] + tol and outer[1] - tol <= cy <= outer[1] + outer[3] + tol


_FIELD = re.compile(r"ov_(?:Statement|Quote)Field")      # the field one sentence stands on is the page's block, not its ground


def slide_items(slide, cfg: dict, slide_w: float = 13.333) -> dict:
    """The body of one slide, sorted into what it holds: text blocks, containers (panels, tiles, header bands), charts,
    tables, pictures, flow shapes (chevrons, arrows) and decoration (icons). Chrome (title, source, footnotes, page
    number, section tag) and anything outside the body band are left out."""
    top, foot = cfg["body_top_in"], cfg["foot_in"]
    names = {sh.name: _emu(sh.top) for sh in slide.shapes}
    for k in ("Footnotes", "SourceRule", "Source"):
        if k in names and 5.0 < names[k] < foot:
            foot = min(foot, names[k] - 0.02)
    body = (cfg["side_in"], top, slide_w - 2 * cfg["side_in"], max(0.5, foot - top))
    out = {"text": [], "containers": [], "charts": [], "tables": [], "pictures": [], "flow": [], "icons": [],
           "body": body, "foot": foot}
    for sh in _flatten(slide.shapes):
        if _CHROME.match(sh.name or "") or sh.is_placeholder or (sh.name or "").startswith("ov_FlowPointer"):
            continue                                    # the chevron in a gap is not content: it hid the gap
        x, y, w, h = _emu(sh.left), _emu(sh.top), _emu(sh.width), _emu(sh.height)
        if y < top - 0.05 or y >= foot or (w <= 0.02 and h <= 0.02):
            continue
        rect = (x, y, w, h)
        if getattr(sh, "has_chart", False) and sh.has_chart:
            out["charts"].append((sh, rect))
            continue
        if getattr(sh, "has_table", False) and sh.has_table:
            out["tables"].append((sh, rect))
            continue
        if sh.shape_type == 13:
            out["pictures"].append((sh, rect))
            continue
        if sh.shape_type == 9 or (h < 0.03 and w > 0.3) or (w < 0.03 and h > 0.3):      # a rule
            continue
        has_text = bool(sh.has_text_frame and sh.text_frame.text.strip())
        prst = _prst(sh)
        if sh.shape_type == 5 or (sh.name or "").startswith(("ov_Icon", "Icon")) or (w < 0.8 and h < 0.8 and not has_text):
            out["icons"].append((sh, rect))
            continue
        if any(k in prst for k in _FLOW) and (not has_text or (w < 2.5 and h < 1.2)):
            out["flow"].append((sh, rect))
        framed = sh.shape_type == 1 and (_visible_fill(sh) or _visible_line(sh)) and w >= 1.0 and h >= 0.3 \
            and (not (w * h > 0.7 * body[2] * body[3]) or bool(_FIELD.match(sh.name or "")))
        if framed:
            out["containers"].append((sh, rect, has_text))
        if has_text:
            ink = _text_ink(sh)
            if ink:
                out["text"].append({"sh": sh, "rect": rect, "ink": ink, "text": sh.text_frame.text,
                                    "self_framed": bool(framed)})
    for t in out["text"]:      # a text block is framed when it is itself a panel or sits inside one
        t["framed"] = t["self_framed"] or any(c[0] is not t["sh"] and _inside(t["ink"], c[1]) for c in out["containers"])
    return out


def _words(text: str) -> int:
    return len(re.findall(r"\w[\w'%$£€.,-]*", text))


_COUNT = re.compile(r"^(?:0\d|\d)\.?$")


def _count_mark(sh) -> bool:
    """The page's own "01" or "02" beside a point: not a figure."""
    return "role_numeral" in str(sh.name) and bool(_COUNT.match(sh.text_frame.text.strip()))


def _own_words(t: dict) -> str:
    """A row's words without the page's own count over them ("1" on its own line, then the point)."""
    head, _nl, rest = t["sh"].text_frame.text.strip().partition("\n")
    row = re.match(r"ov_(?:Point|Step)\d+$", str(t["sh"].name)) and rest and _COUNT.match(head.strip())
    return rest if row else t["text"]


def _numbers(text: str) -> set[str]:
    got = set()
    for m in _NUM.findall(text):
        t = m.strip("$£€+-").replace(",", "").rstrip(".")
        if t and not _YEAR.match(t):
            got.add(t)
    return got


def _chart_points(ch) -> tuple[int, int]:
    """(categories, data points) of a native chart."""
    try:
        plot = ch.plots[0]
        return len(list(plot.categories)), sum(len(list(s.values)) for s in plot.series)
    except Exception:  # noqa: BLE001
        return 0, 0


def dead_space(items: dict, cfg: dict) -> tuple[dict, list[dict]]:
    """Share of the body that is empty (text and exhibits dilated by a small pad), the largest empty block and the
    widest empty band running the full height or width of the body."""
    bx, by, bw, bh = items["body"]
    c = cfg["cell_in"]
    nx, ny = max(1, int(round(bw / c))), max(1, int(round(bh / c)))
    ink = np.zeros((ny, nx), bool)
    pad = cfg["pad_in"]

    def mark(x, y, w, h):
        x0, x1 = int((x - pad - bx) / c), int(math.ceil((x + w + pad - bx) / c))
        y0, y1 = int((y - pad - by) / c), int(math.ceil((y + h + pad - by) / c))
        ink[max(0, y0):max(0, min(ny, y1)), max(0, x0):max(0, min(nx, x1))] = True

    for k in ("charts", "tables", "pictures", "icons", "flow"):
        for _sh, rect in items[k]:
            mark(*rect)
    if len(items["icons"]) >= 6:          # a matrix of balls, marks or badges: the grid is the exhibit
        xs = [r[0] for _s, r in items["icons"]]
        ys = [r[1] for _s, r in items["icons"]]
        mark(min(xs), min(ys), max(r[0] + r[2] for _s, r in items["icons"]) - min(xs),
             max(r[1] + r[3] for _s, r in items["icons"]) - min(ys))
    for t in items["text"]:
        mark(*t["ink"])
    empty = ~ink
    share = float(empty.mean())
    area, _r0, _c0, rows_, cols_ = largest_empty(empty)
    block = area / empty.size
    gap_w, gap_h = cols_ * c, rows_ * c

    def longest(v):
        best = cur = 0
        for x in v:
            cur = cur + 1 if x else 0
            best = max(best, cur)
        return best
    vband = longest(empty.all(axis=0)) / nx
    hband = longest(empty.all(axis=1)) / ny
    m = {"empty_share": round(share, 2), "largest_empty": round(block, 2), "empty_band_v": round(vband, 2),
         "empty_band_h": round(hband, 2)}
    m["largest_empty_in"] = [round(gap_w, 1), round(gap_h, 1)]
    probs = []
    gap = gap_h >= cfg["gap_h_in"] and gap_w >= cfg["gap_w_in"] and \
        bool(ink[:_r0, _c0:_c0 + cols_].any()) and bool(ink[_r0 + rows_:, _c0:_c0 + cols_].any())   # between parts
    if gap and not (share > cfg["max_empty_share"] or block > cfg["max_empty_block"]
                    or max(vband, hband) > cfg["max_band"]):
        probs.append({"code": "dead_space", "message": f"an empty gap of {gap_w:.1f} x {gap_h:.1f} in sits in the "
                                                       "body (a short part, then nothing, then the next one)",
                      "fix": "fill the gap with real evidence for this claim (a breakdown, a second exhibit or the "
                             "figures behind the tiles), or recompose so the parts sit together"})
    if share > cfg["max_empty_share"] or block > cfg["max_empty_block"] or max(vband, hband) > cfg["max_band"]:
        why = (f"{share:.0%} of the body is empty" if share > cfg["max_empty_share"] else
               f"one empty block fills {block:.0%} of the body" if block > cfg["max_empty_block"] else
               f"an empty band covers {max(vband, hband):.0%} of the body")
        probs.append({"code": "dead_space", "message": f"much of the page is blank ({why})",
                      "fix": "fill the page with real evidence (a chart, table or breakdown from facts not yet used) "
                             "or merge this slide into a neighbour"})
    return m, probs


def quality_slide(slide, cfg: dict | None = None, slide_w: float = 13.333) -> dict:
    """Run the four detectors on one python-pptx slide."""
    cfg = cfg or GATE_DEFAULTS
    it = slide_items(slide, cfg, slide_w)
    text_all = " ".join(_own_words(t) for t in it["text"] if not _count_mark(t["sh"]))
    words = _words(text_all)
    nums = _numbers(text_all)
    charts = [_chart_points(sh.chart) for sh, _r in it["charts"]]
    real_charts = [c for c in charts if c[1] > cfg["sham_points"]]
    sham = [c for c in charts if c[1] <= cfg["sham_points"]]
    real_tables = []
    for sh, _r in it["tables"]:
        try:
            cells = sum(1 for r_ in sh.table.rows for c_ in r_.cells if c_.text_frame.text.strip())
        except Exception:  # noqa: BLE001
            cells = 6
        if cells >= 6:
            real_tables.append(sh)
    tiles = [c for c in it["containers"] if c[2] and "role_numeral" not in str(c[0].name)]     # the block and its band: one
    exhibit = bool(real_charts or real_tables or it["pictures"] or len(it["flow"]) >= 2 or len(tiles) >= 3
                   or len(it["icons"]) >= 6)
    m, probs = dead_space(it, cfg)
    m.update({"words": words, "numbers": len(nums), "charts": len(charts), "tables": len(it["tables"]),
              "containers": len(it["containers"]), "text_blocks": len(it["text"])})
    if not (it["text"] or charts or it["tables"] or it["pictures"]):
        return {"ok": True, "problems": [], "metrics": m, "empty": True}
    thin = False                           # the whole content is one or two numbers, or a sham chart
    if not exhibit and not it["tables"]:
        thin = (len(nums) <= cfg["thin_numbers"] and words <= cfg["thin_words"]) or \
               (len(nums) <= cfg["thin_numbers_short"] and words <= cfg["thin_words_short"])
    if sham and not real_tables and not it["pictures"] and not real_charts and \
            (words <= cfg["thin_words"] or len(nums) <= cfg["thin_numbers"] + 2):
        thin = True
    if thin:
        probs.append({"code": "thin_evidence", "message": "the whole slide is " + (
            "a chart of one or two values" if sham else f"{len(nums)} number{'s' if len(nums) != 1 else ''}"
            + " and a label") + ", which is not enough to carry a page",
            "fix": "rebuild it as a richer exhibit (a trend or comparison over several periods or peers with the "
                   "driver figures beside it, from facts not yet used) or fold it into the neighbouring slide"})
    blocks = [t for t in it["text"] if _words(t["text"]) >= cfg["unframed_min_words"]]
    framed_words = sum(_words(t["text"]) for t in blocks if t["framed"])
    share_framed = framed_words / (sum(_words(t["text"]) for t in blocks) or 1)
    heavy = [t for t in it["text"] if _words(t["text"]) >= cfg["words_only_min_words"]]
    if not exhibit and not thin and len(heavy) >= cfg["words_only_blocks"] and share_framed < cfg["words_only_framed"]:
        probs.append({"code": "words_only", "message": "it is columns of text with no container, chart, table, tiles or "
                      "diagram", "fix": "turn the points into a visual: a table or matrix, tiles with a figure each, a "
                      "process or comparison diagram, or a chart of the numbers in them"})
    elif not thin and not exhibit and len(blocks) >= cfg["unframed_blocks"] and share_framed < cfg["unframed_framed"]:
        probs.append({"code": "unframed", "message": f"{len(blocks)} text blocks float on the page with no panel or "
                      "header band", "fix": "put each block in a framed panel with a header band (or a tile with its "
                      "figure), so the page has visible structure"})
    m["framed_share"] = round(share_framed, 2)
    return {"ok": not probs, "problems": probs, "metrics": m}


# a figure the writer (or a rewrite pass) left unfilled: "$X", "X%", "XX bp", "TBD", "[GAP ...]", "lorem ipsum"
PLACEHOLDER = re.compile(r"(?:[$\u20ac\u00a3]\s?X{1,3}\b|\bX{1,3}\s?(?:%|bp|bps|x)(?!\w)|\bX{2,3}\b|\b(?:TBD|TBC)\b|"
                         r"\[\s*(?:TBD|TBC|insert|placeholder)\b[^\]]*\]|\blorem ipsum\b|\?\?\?)", re.I)


def placeholders(slide) -> list[str]:
    """The unfilled figures on one python-pptx slide (text frames and table cells), as written."""
    found = []
    for sh in slide.shapes:
        texts = []
        if sh.has_text_frame:
            texts.append(sh.text_frame.text)
        if getattr(sh, "has_table", False) and sh.has_table:
            texts += [c.text_frame.text for r in sh.table.rows for c in r.cells]
        for t in texts:
            found += [m.group(0) for m in PLACEHOLDER.finditer(t or "")]
    return found


def quality(path: str, archetypes: list | None = None, rules: dict | None = None) -> list[dict]:
    """The gate: one record per slide of the deck at `path`, {"n", "ok", "problems": [{"code", "message", "fix"}],
    "metrics"}. `archetypes` (the build's slide specs' archetypes, same order) exempts cover, agenda and divider pages;
    without it they are recognised by their shapes."""
    from pptx import Presentation
    cfg = gate_settings(rules)
    prs = Presentation(path)
    sw = prs.slide_width / 914400.0
    out = []
    for n, sl in enumerate(prs.slides, 1):
        arch = archetypes[n - 1] if archetypes and n - 1 < len(archetypes) else None
        names = " ".join(sh.name or "" for sh in sl.shapes)
        if arch in cfg["exempt"] or (not arch and re.search(r"CoverField|AgendaName|Divider|SectionTitle|ClosingField",
                                                              names)):
            out.append({"n": n, "ok": True, "problems": [], "metrics": {}, "exempt": True})
            continue
        try:
            rec = quality_slide(sl, cfg, sw)
        except Exception as e:  # noqa: BLE001 - a detector that cannot run must not block or crash the build
            rec = {"ok": True, "problems": [], "metrics": {"error": f"{type(e).__name__}: {e}"[:120]}}
        rec["n"] = n
        out.append(rec)
    for rec, sl in zip(out, prs.slides):                    # every page, cover included: an unfilled figure never ships
        ph = placeholders(sl)
        if ph:
            rec["ok"] = False
            rec.setdefault("problems", []).append({
                "code": "placeholder", "message": "an unfilled figure is on the page: " + ", ".join(repr(x) for x in ph[:3]),
                "fix": "write the real figure from the facts, or drop the line; never leave a placeholder"})
    return out
