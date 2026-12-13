"""The slide planner's library step: a slide whose structure a layout in the user's slide library shows (a funnel, a
pyramid, a cycle, a numbered process) is drawn from that layout, natively and in the deck's theme (component.py),
with the slide's own words in its slots. The slide as written stays as the fallback: when the library is off, holds
no fitting layout, or the layout cannot be drawn, the slide is drawn exactly as before.

How a layout is read (structure): its text shapes, without its title, its "Keywords:" line and footer text, are
grouped into series: shapes of one type size in a row (same top or middle) or a column (same left or centre),
spaced apart. Series of the same length whose members line up form units (one per step or stage). A slide with N
items takes a layout with series of exactly N members: the series with the most room holds each item's text, a
shorter one its name (and value), a series of numbers ("01", "Step 1") is numbered. A layout is chosen only when
it holds no picture (pictures are not drawn, and a layout built around them would show holes), every text fits its shape at the type size the layout gets on the page (never cut), it fills at least two thirds of
the space's width and height and what shows on it (the texts, shapes that stand off the page) spans at least 75% of
its height and 60% of its width (an emptier page fails the empty-space checks), it was not used on another
slide of the deck, and its own words (title, keywords, file) say it is that kind of layout. Among those, the one
whose words share the most with the slide's title, then the best scored, wins; ties go by id, so the same deck
always gets the same layouts.

A layout that fits is then drawn alone and measured against the engine's own drawing of the same slide
(libcheck.py): it is used only when it passes every check the native slide passes, has no decorative arrow against
the diagram's order, no gray or ghost-tint template leftovers, no more empty space and type sizes inside the deck's
scale; otherwise the next fitting layout is tried, then the native slide is kept (MH_LIBRARY_CHECK=0 skips the
measuring). A TAM, SAM and SOM funnel is drawn as the native market sizing diagram, never from the library.

MH_LIBRARY_PICK=0 turns the step off. Nothing about the layout (its id, file or name) is written into the deck.
"""
from __future__ import annotations

import os
import re
import threading

from . import kb
from meshpool_harness.core.swallowed import swallowed

EMU = 914400
NUM = re.compile(r"(?i)^\s*(?:(?:step|phase|stage|no\.?|#)\s*)?0?\d{1,2}\s*[.:)]?\s*$")
KEYWORDS = re.compile(r"(?i)^\s*(?:keywords?|tags?)\s*:")
# slide kind -> (library categories, words an item of that kind carries in its title, keywords or file name)
KINDS = {"funnel": (("pyramid_funnel",), r"funnel"),
         "pyramid": (("pyramid_funnel",), r"pyramid|layer|stack"),
         "cycle": (("cycle", "process_flow"), r"cycl|circ|loop|flywheel"),
         "process": (("process_flow", "timeline_roadmap"), r"process|step|phase|stage|flow|chevron"),
         # Text-only structures. A gantt (bars sit on dates) and a table (figures, alignment, a source per cell) are NOT
         # here on purpose: a layout fills words, never positions or numbers, so a library gantt would keep the
         # template's bars and a library table would lose the engine's own number formatting and checks.
         "timeline": (("timeline_roadmap",), r"timeline|roadmap|milestone|history|year|phase|stage|step|plan"),
         "matrix": (("matrix_framework",), r"matrix|swot|quadrant|block|2x2|framework|area"),
         "venn": (("venn_overlap",), r"venn|intersect|overlap|common|aspect|values|circle"),
         # a vertical list of text blocks (labelled "col<N>" by testkit/library_label.py) also lists sections
         "agenda": (("agenda_toc", "text_layout"), r"agenda|contents|schedule|toc|\bcol\d"),
         # two to four text blocks side by side ("three pillars", "key messages", "options"): any text layout
         "text": (("text_layout",), r".")}
# each kind added after the first eight has its own switch, MH_LIBRARY_KIND_<NAME>=0 turns it off
KIND_SWITCH = {"text": "TEXT_LAYOUT", "timeline_part": "TIMELINE_PART", "agenda_list": "AGENDA_TOC"}
# library items that drew badly with real content (see testkit/forge_pick_kinds.py): never picked. Pruned with
# testkit/library_winrate.py: an item tried at least 10 times that never won (Dec 2026, docs/deck-engine/library-report.md)
DENY: set = {
    "ing_shapes_diagrams_s061", "ing_shapes_diagrams_s052",                                    # a radial ring: step 1 landed on the ring, not on a label
    "ing_01_thinkcell_template_diagrams_funnels_funnels_s003",     # 11 tries: gray template rims, ghost tints, 21 pt
    "ing_01_thinkcell_template_matrices_swot_analyses_mat_s002",   # 20 tries: gray template decoration
}
# how many sets, sections or points a kind takes: the library holds layouts of those sizes only
SIZES = {"timeline": (3, 6), "matrix": (4, 4), "venn": (2, 4), "agenda": (3, 7), "text": (2, 4)}
DATEY = re.compile(r"(?i)^\s*(?:(?:19|20)\d{2}\b|q[1-4]\b|h[12]\b|fy\s?\d{2,4}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b"
                   r"|(?:week|month|day|year)\s?\d+|(?:phase|stage|wave)\s?\d+\b)")
MATRIX_WORDS = re.compile(r"(?i)\bswot\b|2\s?x\s?2|two[- ]by[- ]two|quadrants?|\bmatrix\b")
CONTENT_KEYS = ("stages", "levels", "steps", "parts", "layout", "look", "center", "hub", "spokes", "chart", "table",
                "blocks", "takeaway", "bullets", "sets", "overlap", "sections")
_STRUCT: dict = {}


class _Trial(threading.local):
    """Per thread: libcheck draws slides alone to measure them (depth > 0: no library step inside those), on the deck's
    own template (set by render._render while it plans its deck, then dropped). Process-wide, one chat's deck turned the
    library step off for another's, and a later deck was measured on an earlier deck's template (gone by then)."""

    def __init__(self):
        self.d = {"depth": 0}

    def get(self, k, default=None):
        return self.d.get(k, default)

    def __getitem__(self, k):
        return self.d[k]

    def __setitem__(self, k, v):
        self.d[k] = v

    def pop(self, k, default=None):
        return self.d.pop(k, default)


TRIAL = _Trial()
TRIES = 6                              # layouts measured per slide before the native slide is kept (each is checked)
LAST: list = []                        # (slide title, item, why it lost) of the last deck: what prefer decided


def kind_on(name: str) -> bool:
    """A kind added after the first eight, unless its switch MH_LIBRARY_KIND_<NAME> is 0."""
    sw = KIND_SWITCH.get(name)
    return not sw or os.environ.get(f"MH_LIBRARY_KIND_{sw}", "1") != "0"


def on() -> bool:
    return os.environ.get("MH_LIBRARY_PICK", "1") != "0" and kb.available() and not TRIAL.get("depth")


# ------------------------------------------------------------------ what a slide holds
def _t(v) -> str:
    if isinstance(v, dict):
        v = v.get("text") or v.get("title") or v.get("label") or ""
    return re.sub(r"\s+", " ", str(v or "")).strip()


def units_of(s: dict):
    """(kind, units [{"head", "value", "body", "prov"}], side {"takeaway", "bullets"}) of a slide the library can
    draw, or None."""
    a = s.get("archetype")
    side = {"takeaway": s.get("takeaway"), "bullets": s.get("bullets")}

    def items(lst, head, body):
        out = []
        for it in lst or []:
            if not isinstance(it, dict):
                it = {head: str(it)}
            out.append({"head": _t(it.get(head) or it.get("title") or it.get("label")),
                        "value": _t(it.get("value")) if it.get("value") not in (None, "") else "",
                        "body": _t(it.get(body) or it.get("detail")), "prov": it.get("prov")})
        return out
    if a == "venn" and not s.get("fixed"):                 # the sets and what they share, in this order
        sets = items(s.get("sets"), "title", "text")
        ov = s.get("overlap")
        if isinstance(ov, dict) and (_t(ov.get("title")) or _t(ov.get("text"))):
            sets += items([ov], "title", "text")
        return "venn", sets, side
    if a == "agenda" and not s.get("current"):             # a tracker (a section is current) stays the native slide
        return "agenda", items(s.get("sections"), "title", "detail"), side
    if a == "funnel":
        return "funnel", items(s.get("stages"), "label", "text"), side
    if a == "pyramid":
        return "pyramid", items(s.get("levels"), "title", "text"), side
    if a == "cycle" and not s.get("center"):
        return "cycle", items(s.get("steps"), "title", "text"), side
    if a == "grid":
        parts = [p for p in s.get("parts") or [] if isinstance(p, dict)]
        proc = [p for p in parts if p.get("type") == "process"]
        rest = [p for p in parts if p.get("type") != "process"]
        if len(proc) == 1 and len(rest) <= 1 and all(p.get("type") in ("text", "callout") for p in rest):
            if rest:
                side = {"takeaway": {"text": _t(rest[0].get("lead") or rest[0].get("text") or ""),
                                     "prov": rest[0].get("prov")},
                        "bullets": rest[0].get("bullets") or []}
            else:
                side = {"takeaway": None, "bullets": []}
            steps = items(proc[0].get("steps"), "title", "text")
            dated = bool(steps) and all(DATEY.match(u["head"] or "") for u in steps)
            return ("timeline" if dated else "process"), steps, side
        tl = [p for p in parts if p.get("type") == "timeline"]
        side_p = [p for p in parts if p.get("type") != "timeline"]
        if len(tl) == 1 and not proc and len(side_p) <= 1 and all(p.get("type") in ("text", "callout") for p in side_p) \
                and kind_on("timeline_part"):                # a roadmap part: each milestone's date, then what happens
            if side_p:
                side = {"takeaway": {"text": _t(side_p[0].get("lead") or side_p[0].get("text") or ""),
                                     "prov": side_p[0].get("prov")},
                        "bullets": side_p[0].get("bullets") or []}
            else:
                side = {"takeaway": None, "bullets": []}
            ms = [m for m in tl[0].get("milestones") or [] if isinstance(m, dict)]
            steps = [{"head": _t(m.get("date") or m.get("when")), "value": "",
                      "body": _t(m.get("label") or m.get("text") or m.get("title")), "prov": m.get("prov")}
                     for m in ms]
            if steps and all(DATEY.match(u["head"] or "") for u in steps):
                return "timeline", steps, side
        quad = [p for p in parts if p.get("type") in ("text", "callout")]
        if 2 <= len(parts) <= 4 and len(quad) == len(parts) and kind_on("text") and not (
                len(parts) == 4 and MATRIX_WORDS.search(" ".join(str(s.get(k) or "") for k in ("title", "subtitle")))) \
                and s.get("layout") in ("halves", "thirds", "quarters") and not _team(quad):   # blocks side by side
            blocks = []
            for p_ in quad:
                bl = [_t(b) for b in p_.get("bullets") or []]
                head = _t(p_.get("heading") or p_.get("title") or p_.get("lead"))
                lead = _t(p_.get("lead")) if _t(p_.get("heading") or p_.get("title")) else ""
                body = "\n".join(x for x in [lead] + bl if x) or (_t(p_.get("text")) if head != _t(p_.get("text"))
                                                                   else "")
                blocks.append({"head": head, "value": "", "body": body, "prov": p_.get("prov")})
            return "text", blocks, {"takeaway": None, "bullets": []}
        if len(parts) == 4 and len(quad) == 4 and MATRIX_WORDS.search(
                " ".join(str(s.get(k) or "") for k in ("title", "subtitle"))):
            cells = []
            for p_ in quad:
                bl = [_t(b) for b in p_.get("bullets") or []]
                cells.append({"head": _t(p_.get("lead") or p_.get("title")), "value": "",
                              "body": "\n".join(b for b in bl if b) or _t(p_.get("text")), "prov": p_.get("prov")})
            return "matrix", cells, side
    return None


def _team(parts: list) -> bool:
    """Parts that name people with their roles ("CEO" over "Sara"): the native slide draws them as a team (initials,
    names and roles), which no text layout does."""
    try:
        from .compose import person
    except ImportError:
        return False
    return bool(parts) and all(person(f"{_t(p.get('heading') or p.get('title'))}: {_t(p.get('lead'))}".replace("*", ""))
                               for p in parts)


# ------------------------------------------------------------------ how a layout is built
def _font_size(el) -> float:
    from .component import a
    sz = [int(r.get("sz")) / 100 for r in el.iter(a("rPr"), a("endParaRPr")) if r.get("sz")]
    return max(sz) if sz else 18.0


def structure(item_id: str) -> dict | None:
    """{"W", "H", "slots": [...], "series": [...], "bbox"} of a library layout, or None when it cannot be drawn."""
    from . import component as CP
    p = CP._path(item_id)
    if p is None:
        return None
    key = (str(p), p.stat().st_mtime_ns, os.environ.get("MH_LIBRARY_UNGROUP", "1"))
    if key in _STRUCT:
        return _STRUCT[key]
    res = None
    try:
        prs, slide, kept = CP._prepare(item_id)
        W, H = CP._dims(prs)
        pics = 0                                           # pictures are dropped when the layout is drawn: a
        for pic in slide.shapes._spTree.iter(CP.pn("pic")):  # layout built around them would show holes
            ext = pic.find(f"{CP.pn('spPr')}/{CP.a('xfrm')}/{CP.a('ext')}")
            if ext is not None and min(int(ext.get("cx") or 0), int(ext.get("cy") or 0)) >= 0.25 * EMU:
                pics += 1
        titles = set()
        for k, sh in enumerate(slide.shapes):
            try:
                if sh.is_placeholder and sh.placeholder_format.type in (1, 3):     # TITLE, CENTER_TITLE
                    titles.add(k)
            except Exception as _swx:                              # noqa: BLE001
                swallowed(_swx, "forge.library_pick.structure")
        slots, others, inked = [], [], []
        for k, el in kept:
            r = CP._rect(el)
            if r is None:
                continue
            text = CP._text_of(el) if CP.local(el) == "sp" else ""
            if CP.local(el) == "sp" and text:
                cy = r[1] + r[3] / 2
                if k in titles or KEYWORDS.match(text) or (cy > 0.9 * H and r[3] < 0.08 * H) or \
                        (cy < 0.13 * H and r[2] > 0.5 * W):
                    continue                               # the layout's own title, keywords, footer: cleared
                paras = [p_ for p_ in el.iter(CP.a("p"))]
                bp = el.find(f"{CP.pn('txBody')}/{CP.a('bodyPr')}")
                ins = [int(bp.get(q) if bp is not None and bp.get(q) is not None else d_) for q, d_ in
                       (("lIns", 91440), ("tIns", 45720), ("rIns", 91440), ("bIns", 45720))]
                g = el.find(f"{CP.pn('spPr')}/{CP.a('prstGeom')}")
                slots.append({"k": k, "x": r[0], "y": r[1], "w": r[2], "h": r[3], "text": text,
                              "size": _font_size(el), "lines": max(1, len(paras)), "num": bool(NUM.match(text)),
                              "ins": ins, "geom": CP.GEOM_FACTOR.get(g.get("prst"), 1.0) if g is not None else 1.0,
                              "grow": bp is not None and bp.get(CP.GROW) == "1" and CP._own_fill_role(el) is None})
            elif not CP._chrome(el, W, H) and CP.local(el) != "graphicFrame":
                others.append(r)
                if _inked(el):
                    inked.append(r)
        rects = [(x["x"], x["y"], x["w"], x["h"]) for x in slots] + others
        if not slots or not rects:
            res = None
        else:
            x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
            x1, y1 = max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects)
            ser = _series(slots)
            res = {"W": W, "H": H, "slots": slots, "series": ser + _grids(ser), "bbox": (x0, y0, x1 - x0, y1 - y0),
                   "inked": inked, "pictures": pics}
    except Exception:                                      # noqa: BLE001 - a layout that cannot be read is not used
        res = None
    if len(_STRUCT) > 256:
        _STRUCT.clear()
    _STRUCT[key] = res
    return res


def _inked(el) -> bool:
    """True when a shape (or a shape of a group) shows on the page: a fill or line that stands off white."""
    from . import component as CP
    for node in el.iter(CP.pn("sp"), CP.pn("cxnSp")):
        sp = node.find(CP.pn("spPr"))
        if sp is None:
            continue
        for f in (CP._fill_el(sp), sp.find(f"{CP.a('ln')}/{CP.a('solidFill')}")):
            if f is not None and CP.local(f) == "solidFill":
                c = CP._first_color(f)
                if c is not None and CP._ratio(CP._slot_hex(c.get("val"), CP.DEFAULT_THEME), "FFFFFF") >= 1.3:
                    return True
    return False


def _series(slots: list[dict]) -> list[dict]:
    """Rows and columns of same-size text shapes, spaced apart: [{"orient", "members"}], 2 or more members."""
    tol = 0.13 * EMU
    out = []
    for orient in ("row", "col"):
        n = len(slots)
        parent = list(range(n))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i in range(n):
            for j in range(i + 1, n):
                a, b = slots[i], slots[j]
                if abs(a["size"] - b["size"]) > 1.5:
                    continue
                if orient == "row":
                    same = abs(a["y"] - b["y"]) <= tol or abs((a["y"] + a["h"] / 2) - (b["y"] + b["h"] / 2)) <= tol
                    same = same and min(a["h"], b["h"]) >= 0.5 * max(a["h"], b["h"])
                else:
                    same = abs(a["x"] - b["x"]) <= tol or abs((a["x"] + a["w"] / 2) - (b["x"] + b["w"] / 2)) <= tol
                    same = same and min(a["h"], b["h"]) >= 0.4 * max(a["h"], b["h"])
                if same:
                    parent[find(i)] = find(j)
        groups: dict = {}
        for i in range(n):
            groups.setdefault(find(i), []).append(slots[i])
        for g in groups.values():
            if len(g) < 2:
                continue
            g.sort(key=lambda s_: s_["x"] if orient == "row" else s_["y"])
            ok = all((b["x"] >= a["x"] + 0.6 * a["w"]) if orient == "row" else (b["y"] >= a["y"] + 0.6 * a["h"])
                     for a, b in zip(g, g[1:]))
            if ok:
                out.append({"orient": orient, "members": g})
    return out


def _grids(series: list[dict]) -> list[dict]:
    """Rows of the same size and length stacked in a block (a 2x2 or 2x3 matrix: two rows of two) read as one series
    in reading order, so a matrix's four quadrants take four items: [{"orient": "grid", "members"}]."""
    rows = [s_ for s_ in series if s_["orient"] == "row" and len(s_["members"]) in (2, 3)]
    out = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            ma, mb = a["members"], b["members"]
            if len(ma) != len(mb) or {x["k"] for x in ma} & {x["k"] for x in mb}:
                continue
            if abs(ma[0]["size"] - mb[0]["size"]) > 1.5 or mb[0]["y"] <= ma[0]["y"] + 0.5 * ma[0]["h"]:
                continue
            if all(abs(x["x"] - y["x"]) <= 0.13 * EMU for x, y in zip(ma, mb)):
                out.append({"orient": "grid", "members": ma + mb})
    return out


def _aligned(a: dict, b: dict) -> bool:
    """Two series of one orientation whose i-th members belong to the same unit."""
    if a["orient"] != b["orient"] or len(a["members"]) != len(b["members"]):
        return False
    if {x["k"] for x in a["members"]} & {x["k"] for x in b["members"]}:
        return False
    if a["orient"] == "grid":                               # each member sits in the same cell as its partner
        return all(abs((p["x"] + p["w"] / 2) - (q["x"] + q["w"] / 2)) <= 0.5 * max(p["w"], q["w"]) and
                   abs((p["y"] + p["h"] / 2) - (q["y"] + q["h"] / 2)) <= 0.5 * max(p["h"], q["h"])
                   for p, q in zip(a["members"], b["members"]))
    c = (lambda s_: s_["x"] + s_["w"] / 2) if a["orient"] == "row" else (lambda s_: s_["y"] + s_["h"] / 2)
    ca, cb = [c(x) for x in a["members"]], [c(x) for x in b["members"]]
    pitch = (ca[-1] - ca[0]) / max(1, len(ca) - 1) or EMU
    return all(abs(p - q) <= 0.45 * pitch for p, q in zip(ca, cb))


def _room(x: dict) -> float:
    return x["w"] * x["h"] / EMU ** 2


# ------------------------------------------------------------------ fitting a slide to a layout
def _numbered(template: str, i: int) -> str:
    m = re.search(r"\d+", template)
    if not m:
        return str(i)
    d = m.group(0)
    return template[:m.start()] + str(i).zfill(len(d)) + template[m.end():]


def fit(item_id: str, units: list[dict], box: tuple, grid: bool = False, st: dict | None = None) -> dict | None:
    """How these units fill the layout inside box (x, y, w, h inches): {"slots": {k: {"text", "prov"}}, "unused":
    n, "aspect"}, or None when it does not take them (no series of the right length, or a text that would not fit).
    st: the structure of the adapted layout (assets/adapt.to_structure) instead of the layout as drawn."""
    st = st or structure(item_id)
    if not st or not units or st.get("pictures"):      # a picture anchor no step of the picture cascade fills would leave a gap
        return None
    n = len(units)
    fams = []
    cand = [s_ for s_ in st["series"] if len(s_["members"]) == n and (s_["orient"] == "grid") == grid]   # a matrix reads in blocks
    for s_ in cand:
        fam = [s_] + [t for t in cand if t is not s_ and _aligned(s_, t)]
        fams.append(fam)
    if not fams:
        return None
    fam = max(fams, key=lambda f: (len([x for x in f if not all(m["num"] for m in x["members"])]),
                                   sum(_room(m) for x in f for m in x["members"])))
    nums = [x for x in fam if all(m["num"] for m in x["members"])]
    words = [x for x in fam if x not in nums]
    if not words and nums:                                 # numbers only: the first becomes the text series
        words, nums = nums[:1], nums[1:]
    have_val = any(u["value"] for u in units)
    have_body = any(u["body"] for u in units)
    words.sort(key=lambda x: sum(_room(m) for m in x["members"]))
    roles: dict = {}
    if len(words) >= 3 and have_val and have_body:
        body = words[-1]
        rest = words[:-1]
        value = max(rest, key=lambda x: (x["members"][0]["size"], -sum(_room(m) for m in x["members"])))
        head = next(x for x in rest if x is not value)
        roles = {"head": head, "value": value, "body": body}
    elif len(words) >= 2 and have_body:
        roles = {"head": words[0], "body": words[-1]}
    elif len(words) >= 2 and have_val:
        value = max(words[:2], key=lambda x: x["members"][0]["size"])
        roles = {"value": value, "head": next(x for x in words[:2] if x is not value)}
    else:
        roles = {"all": words[-1]}
    used = {id(x) for x in roles.values()}
    bx, by, bw, bh = box
    x0, y0, w0, h0 = st["bbox"]
    scale = min(bw * EMU / max(1, w0), bh * EMU / max(1, h0), 1.6)
    if scale < 0.45:
        return None
    if w0 * scale / EMU < 0.65 * bw or h0 * scale / EMU < 0.65 * bh:
        return None                                        # a third of the body left empty: the checks fail it (P20)
    out = None
    for joined in (False, True):                           # a name and its value on two lines, else on one
        out = _texts(units, roles, nums, joined)
        if _fits(out, scale):
            break
        out = None
    if out is None:
        return None
    keys = set(out)
    ink = [(m["x"], m["y"], m["w"], m["h"]) for m in (v["_m"] for v in out.values())] + list(st.get("inked") or [])
    iy0, iy1 = min(r_[1] for r_ in ink), max(r_[1] + r_[3] for r_ in ink)
    ix0, ix1 = min(r_[0] for r_ in ink), max(r_[0] + r_[2] for r_ in ink)
    if (iy1 - iy0) * scale / EMU < 0.75 * bh or (ix1 - ix0) * scale / EMU < 0.6 * bw:
        return None                                        # what shows (text, visible shapes) leaves a big empty block
    unused = sum(1 for x in st["series"] if id(x) not in used and x not in nums
                 and not ({m["k"] for m in x["members"]} & keys))
    loose = sum(1 for s_ in st["slots"] if s_["k"] not in out)
    slots = {str(k): {"text": v["text"], **({"prov": v["prov"]} if v.get("prov") else {})} for k, v in out.items()}
    even = [[m["k"] for m in x["members"]] for x in list(roles.values()) + nums]
    return {"slots": slots, "unused": unused, "loose": loose, "aspect": w0 / max(1, h0), "scale": scale, "even": even}


def _texts(units, roles, nums, joined: bool) -> dict:
    """{k: {"text", "prov", "_m", "_role"}} for every slot the units fill (and the numbered series)."""
    out = {}
    for i, u in enumerate(units):
        texts = {}
        if "all" in roles:
            first = " ".join(t for t in (u["value"], u["head"]) if t)
            texts["all"] = "\n".join(t for t in (first, u["body"]) if t)
        else:
            if "value" in roles:
                texts["value"] = u["value"]
            if "head" in roles:
                texts["head"] = u["head"] if "value" in roles or not u["value"] else \
                    (f"{u['head']} {u['value']}" if joined else f"{u['value']}\n{u['head']}")
            if "body" in roles:
                texts["body"] = u["body"]
        for role, txt in texts.items():
            if txt:
                m = roles[role]["members"][i]
                out[m["k"]] = {"text": txt, "prov": u.get("prov"), "_m": m, "_role": role}
    for x in nums:                                         # a series of numbers is numbered
        for i, m in enumerate(x["members"]):
            out[m["k"]] = {"text": _numbered(m["text"], i + 1), "prov": None, "_m": m, "_role": "num"}
    return out


def _fits(out: dict, scale: float) -> bool:
    """Every text fits its shape at the size the layout gets on the page, measured as component._fit_shape does
    (the shape's insets, tight on a small badge, the room inside its geometry): nothing would be cut."""
    from . import render as R
    for v in out.values():
        m = v["_m"]
        w, h = m["w"] / EMU * scale, m["h"] / EMU * scale
        ins = [q * scale for q in m.get("ins") or (91440, 45720, 91440, 45720)]
        if min(w, h) < 0.7:
            ins = [min(q, 18288) for q in ins]
        f = m.get("geom", 1.0)
        iw, ih = w * f - (ins[0] + ins[2]) / EMU, h * f - (ins[1] + ins[3]) / EMU
        size = max(10.0, min(44.0, m["size"] * scale))
        lines = [ln for ln in v["text"].split("\n") if ln.strip()]
        room = ih + 0.04 if not m.get("grow") else max(ih + 0.04, 2.2 * ih, 0.45)   # a box that grows with its text
        if iw <= 0.1 or R._need([{"text": ln, "size": size, "bold": False} for ln in lines], iw) > room:
            return False
    return True


# ------------------------------------------------------------------ the planner step
def _boxes(side: bool, below: bool, tk=None, bullets=None):
    from . import parts as P
    from . import render as R
    if not side:
        return P.regions("full", R.BODY_Y + 0.05, R.BODY_B)[0]
    if below:
        from .component import below_band
        x, y, w, h = P.regions("full", R.BODY_Y + 0.05, R.BODY_B)[0]
        return (x, y, w, h - below_band(_t(tk), list(bullets or []), w, h) - P.GAP)
    return P.regions("main_side", R.BODY_Y + 0.05, R.BODY_B)[0]


def _words(t: str) -> set:
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z]{3,}", (t or "").lower())}


def _registry_on() -> bool:
    if os.environ.get("MH_ASSET_REGISTRY", "1") == "0":
        return False
    try:
        from .assets import registry as RG
        return RG.on()
    except Exception:                                      # noqa: BLE001 - no registry: the item search below
        return False


REG_SIZES = {"timeline": (2, 8), "matrix": (4, 4), "venn": (2, 4), "agenda": (2, 8), "text": (2, 5)}


def choose_registry(s: dict, kind: str, units: list, side: dict, used: set | None = None) -> dict | None:
    """The registry's lookup order for s: 1 exact signature, 2 same job re-counted, 3 a part scaled into the body
    (re-counted when it must be). Each candidate is fitted against the geometry it will have after adapting
    (assets/adapt.py); the first step with a fitting candidate wins, inside it the best by title words, unused
    series, quality. LAST_MISS keeps why each candidate failed when none fits."""
    from .assets import adapt as AD
    from .assets import registry as RG
    from .assets import signature as SG
    d = SG.describe(s)
    job = SG.JOB_OF.get(kind, kind)
    tk = side.get("takeaway")
    has_side = bool(_t(tk) or side.get("bullets"))
    sig = SG.make(job, len(units), d["density"], SG.VISUAL_OF.get(kind, "plain"), "nodata",
                  "part" if has_side else "full", d["slots"], "square" if has_side else "wide")
    title = " ".join(str(s.get(k) or "") for k in ("title", "subtitle"))
    cands = RG.lookup(sig, used=used, text=title, limit=60, steps=(1, 2, 3))
    cands = [c for c in cands if (RG.asset(c["asset_id"]) or {}).get("job") == job]
    pat = KINDS.get(kind, ((), r"."))[1]
    title_w = _words(title)
    why: list = []
    best = None
    for c in cands:
        if best is not None and c["step"] > best[0][0]:
            break                                          # an earlier step that fits beats any later one
        a = RG.asset(c["asset_id"]) or {}
        item = a.get("item")
        if not item or item in DENY or (used and item in used):
            continue
        blob = (a.get("text") or "").lower()
        if kind in ("funnel", "pyramid") and not re.search(pat, blob):
            why.append(f"{c['asset_id'][:8]}: not a {kind}")
            continue
        st0 = structure(item)
        rec = RG.recipe(c["asset_id"]) if c["op"] != "whole" or True else None
        if not st0 or not rec:
            why.append(f"{c['asset_id'][:8]}: cannot be read")
            continue
        ops = c.get("ops") or {}
        rkind = ops.get("recount_kind") or ""
        keep = c.get("keep")
        units_r = rec.get("units") or []
        for below in ((False, True) if has_side else (False,)):
            box = _boxes(has_side, below, tk, side.get("bullets"))
            asp = box[2] / max(0.1, box[3])
            n_want = len(units) if c["op"] in ("recount", "part+recount") else None
            adapt = None
            if c["op"] == "whole" and not keep:
                f = fit(item, units, box, kind == "matrix")
                if not f and rkind:                        # the same layout re-spaced to the box
                    adapt = {"units": units_r, "kind": rkind, "n": None, "box_aspect": asp, "keep": None}
            else:
                adapt = {"units": units_r, "kind": rkind, "n": n_want, "box_aspect": asp if rkind else None,
                         "keep": keep}
                f = None
            if adapt is not None:
                rects = AD.rects_of(item)
                pl = AD.plan(rects, adapt["units"], adapt["kind"], adapt["n"], adapt["box_aspect"], adapt["keep"])
                if pl is None:
                    why.append(f"{c['asset_id'][:8]}: cannot be adapted ({c['op']})")
                    break
                st1 = AD.to_structure(st0, pl, rec.get("pictures") or [])
                f = fit(item, units, box, kind == "matrix", st=st1) if st1 else None
            if not f:
                why.append(f"{c['asset_id'][:8]}: step {c['step']} {c['op']}: the words do not fit or the body stays empty")
                continue
            if has_side and not below and f["aspect"] > 2.1:
                continue
            match = len(title_w & _words(blob))
            key = (c["step"], -match, f["unused"], f["loose"], -(a.get("golden") or 0), -(a.get("quality") or 0),
                   below, c["asset_id"])
            if best is None or key < best[0]:
                best = (key, c, f, below, adapt)
            break
    if not best:
        LAST_MISS.append((str(s.get("title") or ""), sig, "; ".join(why[:12]) or "no candidate in the registry"))
        try:
            RG.log_miss(sig, "1-3", "; ".join(why[:20]) or "no candidate")
        except Exception as _swx:                          # noqa: BLE001
            swallowed(_swx, "forge.library_pick.miss")
        return None
    _, c, f, below, adapt = best
    a = RG.asset(c["asset_id"]) or {}
    lib = {k: v for k, v in s.items() if k not in CONTENT_KEYS and k != "archetype"}
    lib.update({"archetype": "library", "item": a["item"], "slots": f["slots"], "fallback": dict(s)})
    if adapt is None:
        lib["even"] = f["even"]
    else:
        lib["adapt"] = adapt
    lib["_asset"] = {"id": c["asset_id"], "step": c["step"], "op": c["op"] if adapt or c["op"] != "whole"
                     else "whole", "level": a.get("level")}
    if _t(tk):
        lib["takeaway"] = tk if isinstance(tk, dict) else {"text": _t(tk)}
    if side.get("bullets"):
        lib["bullets"] = side["bullets"]
    if below and has_side:
        lib["text_place"] = "below"
    return lib


LAST_MISS: list = []                   # (slide title, signature, why each candidate failed) of the last deck


def choose(s: dict, used: set | None = None) -> dict | None:
    """The library slide for s ({"archetype": "library", "item", "slots", ..., "fallback": s}), or None. With the
    asset registry on, its lookup order runs first (choose_registry); the item search is the fallback."""
    got = units_of(s)
    if not got:
        return None
    kind, units, side = got
    if not all(u["head"] or u["body"] for u in units):
        return None
    if _registry_on():
        lo, hi = REG_SIZES.get(kind, (2, 8))
        if lo <= len(units) <= hi:
            try:
                lib = choose_registry(s, kind, units, side, used)
            except Exception as _swx:                      # noqa: BLE001 - the planner never breaks a deck
                swallowed(_swx, "forge.library_pick.registry")
                lib = None
            if lib:
                return lib
    lo, hi = SIZES.get(kind, (2, 8))
    if not lo <= len(units) <= hi:
        return None
    cats, pat = KINDS[kind]
    tk = side.get("takeaway")
    has_side = bool(_t(tk) or side.get("bullets"))
    title_w = _words(" ".join(str(s.get(k) or "") for k in ("title", "subtitle")))
    best, best_key = None, None
    seen = set()
    for cat in cats:
        if kind == "agenda" and cat == "text_layout" and not kind_on("agenda_list"):
            continue
        for it in kb.search(category=cat, scope="full_slide", limit=400):
            iid = it["id"]
            if iid in seen or iid in DENY or (used and iid in used):
                continue
            seen.add(iid)
            if it.get("usable") == 0 or (it.get("quality") is not None and it["quality"] <= 2):
                continue
            blob = " ".join(str(it.get(k) or "") for k in ("title", "subcategory", "source", "descr")).lower()
            if not re.search(pat, blob.replace("_", " ")):
                continue
            for below in ((False, True) if has_side else (False,)):
                f = fit(iid, units, _boxes(has_side, below, tk, side.get("bullets")), kind == "matrix")
                if not f:
                    continue
                if has_side and not below and f["aspect"] > 2.1:
                    continue                               # a wide layout squeezed beside the text: below instead
                match = len(title_w & _words(blob))
                key = (-match, f["unused"], f["loose"], -(it.get("golden") is not None), -(it.get("quality") or 0),
                       -(it.get("score") or 0), below, iid)
                if best_key is None or key < best_key:
                    best_key, best = key, (iid, f, below)
                break
    if not best:
        return None
    iid, f, below = best
    lib = {k: v for k, v in s.items() if k not in CONTENT_KEYS and k != "archetype"}
    lib.update({"archetype": "library", "item": iid, "slots": f["slots"], "even": f["even"], "fallback": dict(s)})
    if _t(tk):
        lib["takeaway"] = tk if isinstance(tk, dict) else {"text": _t(tk)}
    if side.get("bullets"):
        lib["bullets"] = side["bullets"]
    if below and has_side:
        lib["text_place"] = "below"
    return lib


_SIZING = re.compile(r"(?i)^\s*(?:TAM|SAM|SOM)\b|\b(?:total|serviceable)\s+(?:addressable|available|obtainable)\b"
                     r"|\bobtainable market\b")
_MONEY = re.compile(r"^\s*(?P<cur>[$\u20ac\u00a3\u00a5]|[A-Z]{3}\s?)?\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*"
                    r"(?P<mag>tn|trillion|bn|billion|b|mn|million|m|k|thousand)?\s*$", re.I)


def market_sizing(s: dict) -> dict | None:
    """A funnel or pyramid whose stages are TAM, SAM and SOM, as the engine's own market sizing diagram (nested
    circles with each tier's value, basis and share of the tier above), or None. Phase 2: for a TAM/SAM/SOM slide
    the native market_sizing diagram beats a library funnel."""
    if not isinstance(s, dict) or s.get("archetype") not in ("funnel", "pyramid"):
        return None
    items = s.get("stages") if s.get("archetype") == "funnel" else s.get("levels")
    items = [it for it in items or [] if isinstance(it, dict)]
    if not 2 <= len(items) <= 4:
        return None
    heads = [_t(it.get("label") or it.get("title")) for it in items]
    if sum(1 for h in heads if _SIZING.search(h)) < 2:
        return None
    tiers, units = [], set()
    for it, head in zip(items, heads):
        m = _MONEY.match(_t(it.get("value")))
        if not m:
            return None
        mag = (m.group("mag") or "").lower()
        mag = {"trillion": "tn", "billion": "bn", "b": "bn", "million": "m", "mn": "m", "thousand": "k"}.get(mag, mag)
        cur = (m.group("cur") or "").strip()
        units.add(f"{cur}{' ' if len(cur) == 3 else ''}{mag}".strip())
        short = re.match(r"(?i)\s*(TAM|SAM|SOM)\b", head)
        tiers.append({"label": short.group(1).upper() if short else head,
                      "name": head if not short or len(head) > 4 else "",
                      "value": float(m.group("num").replace(",", "")),
                      "basis": _t(it.get("text") or it.get("detail")),
                      **({"prov": it["prov"]} if it.get("prov") else {})})
    if len(units) != 1:
        return None
    out = {k: v for k, v in s.items() if k not in ("stages", "levels", "archetype")}
    out.update({"archetype": "market_sizing", "unit": units.pop(), "tiers": tiers, "highlight": len(tiers) - 1})
    return out


def _order_texts(s: dict) -> list[str]:
    """The texts that must show, in order: each unit's name; for text blocks every line of each block as well (a
    block that loses a bullet loses to the native slide)."""
    got = units_of(s)
    if not got:
        return []
    out = [u["head"] or u["value"] for u in got[1]]
    if got[0] == "text":
        out += [ln for u in got[1] for ln in (u["body"] or "").split("\n") if ln.strip()]
    return out


def prefer(slides: list) -> list:
    """The planner step over a deck: each slide a library layout fits is drawn from it (its fallback is the slide as
    written), but only when the layout beats the engine's own drawing of the slide (libcheck.compare: every check
    the native slide passes, no arrow against the diagram's order, no gray or ghost template leftovers, no more empty
    space, type sizes inside the deck's scale). A layout is used once per deck. A TAM/SAM/SOM funnel is drawn as
    the native market sizing diagram. Slides it does not fit are returned as they are."""
    if TRIAL.get("depth"):
        return slides
    out, used = [], set()
    LAST.clear()
    LAST_MISS.clear()
    for s in slides:
        ms = market_sizing(s) if isinstance(s, dict) and not s.get("fixed") else None
        if ms:
            out.append(ms)
            continue
        lib = None
        tried: set = set()
        for _ in range(TRIES if on() and isinstance(s, dict) and not s.get("fixed") and s.get("library") is not False
                       else 0):                            # the best fitting layout, then the next, at most TRIES
            try:
                lib = choose(s, used | tried)
            except Exception:                              # noqa: BLE001 - the planner never breaks a deck
                lib = None
            if not lib or os.environ.get("MH_LIBRARY_CHECK", "1") == "0":
                break
            from . import libcheck
            why = libcheck.compare(lib, s, _order_texts(s), TRIAL.get("template"))
            if not why:
                break
            LAST.append((str(s.get("title") or ""), lib["item"], why))
            tried.add(lib["item"])
            lib = None
        if lib:
            used.add(lib["item"])
            out.append(lib)
        else:
            out.append(s)
    return out
