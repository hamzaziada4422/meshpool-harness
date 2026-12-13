"""One registry over every deck asset: a content-addressed hash table that files each slide, part, unit, chart style and
icon once and returns the best match for a slide in one lookup.

Sources: the user's own slide library, the shared one and the built-in one (kb.roots()), the house kit's cut slides
and parts (office_kits/deck/house/library), the chart presets of every library, and the icons (the bundled sets in
engines/icons and the library icons). Everything is written to kb.cache_dir()/registry, never into a library:

    registry/blobs/<2 hex>/<2 hex>/<id>.<ext>   recipes and other files, written once, named by content id
    registry/registry.db                          SQLite: assets, recipes, anchors, ops, signatures, icons, pictures,
                                                  usage, an FTS5 index and (with sqlite-vec) a vector table
    registry/lookup.msgpack                       signature -> ranked asset ids (lookup.json without msgpack)

Three ids per asset: content_id (BLAKE3 of the bytes; a part or unit is the id of its parent plus the shapes it
keeps), struct_id (the id of its normalised recipe: geometry snapped to a fine grid, text replaced by role tokens,
colours as theme slots, so layouts that differ only in words or brand colours share one) and phash (the 64-bit
difference hash of its thumbnail; a Hamming distance of PHASH_DUP or less is a near duplicate and the better one is
kept).

Levels: slide (a whole layout), part (a piece that stands alone: a diagram, a panel, a text column) and unit (one
repeat element of a series). Every slot the model fills is an anchor with a role and a capacity measured with the
deck's font metrics at the type size the asset gets on the page.

    python -m engines.forge.assets.registry build [--force]     # incremental; --force rebuilds from scratch
    python -m engines.forge.assets.registry lookup "process|5|light|chevrons|nodata|full|-|wide"
    python -m engines.forge.assets.registry stats | bench
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

from .. import kb
from . import ids as I
from . import signature as SG

log = logging.getLogger("forge.assets.registry")
SCHEMA_VERSION = 5
LABEL_VERSION = "labels.sqlite rules+vision, slide_meta.json vision (Dec 2026)"
PHASH_DUP = 6                    # Hamming distance of two dHashes at or under which two slides are near duplicates
EMU = 914400
HOUSE = Path(__file__).resolve().parents[2] / "office_kits" / "deck" / "house" / "library"
JOBS = {"cycle": "cycle", "process_flow": "process", "timeline_roadmap": "timeline", "matrix_framework": "matrix",
        "pyramid_funnel": "pyramid", "venn_overlap": "venn", "text_layout": "text", "agenda_toc": "agenda",
        "chart": "chart", "table": "table", "kpi_metrics": "kpi", "comparison": "text", "hierarchy_org": "org",
        "map_geo": "map", "cover_title": "cover", "quote_callout": "quote", "executive_summary": "text",
        "shape_basic": "shape", "gantt": "gantt", "other": "other"}
ROLES = ("title", "subtitle", "body", "bullet", "label", "number", "kpi_value", "kpi_label", "icon", "picture", "chart",
         "table", "logo", "source", "footnote")
_SAMPLE = "Revenue grew in every region and margin held near target"
_LOCK = threading.RLock()                  # build() calls itself once with force=True when the schema changed
_MEM: dict = {}
_OFF = {"warned": False}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS assets(content_id TEXT PRIMARY KEY, struct_id TEXT, level TEXT, kind TEXT, job TEXT,
  subtype TEXT, count INT, count_range TEXT, density TEXT, visual TEXT, data TEXT, aspect TEXT, source TEXT,
  origin TEXT, quality REAL, golden INT, tier TEXT, style_tags TEXT, license TEXT, phash TEXT, thumb TEXT,
  label_version TEXT, item TEXT, parent TEXT, keep TEXT, signature TEXT, text TEXT, dup_of TEXT, usage REAL DEFAULT 0,
  bbox TEXT);
CREATE INDEX IF NOT EXISTS assets_item ON assets(item);
CREATE INDEX IF NOT EXISTS assets_job ON assets(job, level);
CREATE TABLE IF NOT EXISTS recipes(struct_id TEXT PRIMARY KEY, recipe_blob TEXT);
CREATE TABLE IF NOT EXISTS anchors(asset_id TEXT, anchor_id TEXT, role TEXT, x REAL, y REAL, w REAL, h REAL, z INT,
  capacity_chars INT, capacity_lines INT, min_pt REAL, max_pt REAL, align TEXT, grp INT, ord INT, axis TEXT,
  PRIMARY KEY(asset_id, anchor_id));
CREATE TABLE IF NOT EXISTS ops(asset_id TEXT PRIMARY KEY, subset INT, scale TEXT, recount_min INT, recount_max INT,
  compose INT, picture_slots INT, recount_kind TEXT);
CREATE TABLE IF NOT EXISTS signatures(signature TEXT, asset_id TEXT, score REAL, PRIMARY KEY(signature, asset_id));
CREATE TABLE IF NOT EXISTS icons(icon_id TEXT PRIMARY KEY, "set" TEXT, version TEXT, license TEXT, style TEXT,
  keywords TEXT, concepts TEXT, svg_id TEXT);
CREATE TABLE IF NOT EXISTS pictures(cache_key TEXT PRIMARY KEY, source TEXT, provider TEXT, query_or_prompt TEXT,
  model TEXT, size TEXT, cost_usd REAL, license TEXT, attribution TEXT, content_id TEXT, created REAL, vec TEXT);
CREATE TABLE IF NOT EXISTS usage(asset_id TEXT, deck_id TEXT, slide_no INT, outcome TEXT, at REAL);
CREATE TABLE IF NOT EXISTS seen(content_id TEXT PRIMARY KEY, label_version TEXT, schema INT);
CREATE TABLE IF NOT EXISTS vectors(asset_id TEXT PRIMARY KEY, text_vec TEXT, look_vec TEXT);
CREATE TABLE IF NOT EXISTS misses(at REAL, signature TEXT, step TEXT, why TEXT);
"""
FTS = "CREATE VIRTUAL TABLE IF NOT EXISTS assets_fts USING fts5(asset_id UNINDEXED, text)"
ICON_FTS = "CREATE VIRTUAL TABLE IF NOT EXISTS icons_fts USING fts5(icon_id UNINDEXED, text)"


# ------------------------------------------------------------------ where it lives
def root() -> Path:
    return kb.cache_dir() / "registry"


def db_path() -> Path:
    return root() / "registry.db"


def on() -> bool:
    """The registry is used unless MH_ASSET_REGISTRY=0 or no library holds items."""
    if os.environ.get("MH_ASSET_REGISTRY", "1") == "0":
        return False
    if not kb.roots():
        if not _OFF["warned"]:
            _OFF["warned"] = True
            log.info("asset registry off: no library holds items, decks are drawn natively")
        return False
    return True


def blob_path(cid: str, ext: str) -> Path:
    return root() / "blobs" / cid[:2] / cid[2:4] / f"{cid}.{ext.lstrip('.')}"


def put_blob(data: bytes, ext: str) -> str:
    """Write data once under its content id; return the id."""
    cid = I.content_id(data)
    p = blob_path(cid, ext)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + f".{os.getpid()}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)
    return cid


def get_blob(cid: str, ext: str) -> bytes | None:
    p = blob_path(cid, ext)
    return p.read_bytes() if p.is_file() else None


def _vec_ext(con) -> bool:
    try:
        import sqlite_vec
        con.enable_load_extension(True)
        sqlite_vec.load(con)
        con.enable_load_extension(False)
        return True
    except Exception:                                  # noqa: BLE001 - optional: numpy cosine is used instead
        return False


def connect(write: bool = False) -> sqlite3.Connection:
    root().mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path()), timeout=30)
    con.row_factory = sqlite3.Row
    if write:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        con.execute(FTS)
        con.execute(ICON_FTS)
    return con


# ------------------------------------------------------------------ measuring an asset
def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def capacity(w_in: float, h_in: float, size_pt: float, ins=(91440, 45720, 91440, 45720), geom: float = 1.0,
             bold: bool = False) -> tuple[int, int]:
    """(characters, lines) a box holds at size_pt, measured with the deck's body font, as library_pick._fits does."""
    from ..common import text_width_in
    from ..render import _font
    iw = w_in * geom - (ins[0] + ins[2]) / EMU
    ih = h_in * geom - (ins[1] + ins[3]) / EMU
    if iw <= 0.1 or ih <= 0:
        return 0, 0
    line_h = size_pt * 1.2 / 72
    lines = max(1, int((ih + 0.04) // line_h))
    avg = text_width_in(_SAMPLE, size_pt, _font("body", bold)) / len(_SAMPLE)
    per_line = max(1, int(iw * 0.95 / max(avg, 1e-4)))
    return per_line * lines, lines


def _body_box():
    from .. import parts as P
    from .. import render as R
    return P.regions("full", R.BODY_Y + 0.05, R.BODY_B)[0]


def _families(series: list) -> list[list]:
    """Groups of aligned series of one length (one per unit role), best first: most members times most room."""
    from .. import library_pick as LP
    fams = []
    for s_ in series:
        fam = [s_] + [t for t in series if t is not s_ and LP._aligned(s_, t)]
        keyset = frozenset(m["k"] for x in fam for m in x["members"])
        if any(frozenset(m["k"] for x in f for m in x["members"]) == keyset for f in fams):
            continue
        fams.append(fam)
    # the longest series first (five steps beat five rows of a label and its text), a grid before its rows, then the
    # family with more aligned roles, then more room
    fams.sort(key=lambda f: (-len(f[0]["members"]), f[0]["orient"] != "grid", -len(f),
                             -sum(LP._room(m) for x in f for m in x["members"])))
    return fams


def _roles(fam: list, slots: list) -> dict:
    """k -> role for every slot: in the main family numbers, labels and bodies (as library_pick.fit assigns them);
    loose slots by size and sample text."""
    from .. import library_pick as LP
    out = {}
    if fam:
        nums = [x for x in fam if all(m["num"] for m in x["members"])]
        words = sorted([x for x in fam if x not in nums], key=lambda x: sum(LP._room(m) for m in x["members"]))
        for x in nums:
            for m in x["members"]:
                out[m["k"]] = "number"
        if len(words) == 1:
            for m in words[0]["members"]:
                out[m["k"]] = "body" if m["lines"] > 1 or LP._room(m) > 1.2 else "label"
        elif words:
            for m in words[-1]["members"]:
                out[m["k"]] = "body"
            for x in words[:-1]:
                figure = all(re.search(r"\d", m["text"]) for m in x["members"]) and \
                    x["members"][0]["size"] >= 1.25 * words[-1]["members"][0]["size"]
                for m in x["members"]:
                    out[m["k"]] = "kpi_value" if figure else "label"
    for s_ in slots:
        if s_["k"] in out:
            continue
        room = s_["w"] * s_["h"] / EMU ** 2
        if PIC_WORDS.match(s_["text"] or ""):
            out[s_["k"]] = "picture"
        elif LP.NUM.match(s_["text"]):
            out[s_["k"]] = "number"
        elif s_["size"] >= 24 and len(s_["text"]) <= 12 and re.search(r"\d", s_["text"]):
            out[s_["k"]] = "kpi_value"
        elif s_["lines"] > 1 or room > 1.5:
            out[s_["k"]] = "body"
        else:
            out[s_["k"]] = "label"
    return out


PIC_WORDS = re.compile(r"^\s*(insert |your |add |place )?(an? )?(image|picture|photo|photograph|logo)( here)?\s*$", re.I)
CHART_CATS = {"chart", "gantt"}


def _chartlike(job: str, slots: list) -> bool:
    """A chart drawn as shapes (think-cell style): ticks, data labels and legend entries are part of the drawing, not
    anchors a slide fills. Charts are filed as chart styles, never as text layouts."""
    if job in CHART_CATS:
        return True
    small = [s_ for s_ in slots if len((s_.get("text") or "").strip()) <= 8 and re.search(r"\d", s_.get("text") or "")
             and (s_.get("size") or 14) <= 14]
    return len(small) >= 6 and len(small) >= 0.5 * max(1, len(slots))


def _ring_family(slots: list) -> list:
    """A ring of same-size text slots around one centre (cycle, venn, petal and wheel labels), largest first, as a
    family with one series ordered clockwise from the top; [] when there is none of three or more."""
    best = []
    groups: dict = {}
    for s_ in slots:
        if not (s_.get("text") or "").strip() or PIC_WORDS.match(s_.get("text") or ""):
            continue
        groups.setdefault((round((s_.get("size") or 14) / 2), min(3, s_.get("lines") or 1) > 1), []).append(s_)
    for g in groups.values():
        if len(g) < 3:
            continue
        xs = [m["x"] + m["w"] / 2 for m in g]
        ys = [m["y"] + m["h"] / 2 for m in g]
        if not _ringlike(xs, ys):
            continue
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        order = sorted(g, key=lambda m: math.atan2(m["x"] + m["w"] / 2 - cx, -(m["y"] + m["h"] / 2 - cy)) % (2 * math.pi))
        if len(order) > len(best):
            best = order
    return [{"orient": "ring", "members": best}] if best else []


def _elements(item: str):
    """[(k, rect, kind, fill role, text?)] of an item's drawable top-level shapes and its pictures, or None."""
    from .. import component as CP
    try:
        prs, slide, kept = CP._prepare(item)
    except Exception:                                   # noqa: BLE001 - unreadable: not filed as shapes
        return None
    W, H = CP._dims(prs)
    els = []
    for k, el in kept:
        r = CP._rect(el)
        if r is None or CP._chrome(el, W, H):
            continue
        tag = CP.local(el)
        g = el.find(f"{CP.pn('spPr')}/{CP.a('prstGeom')}") if tag in ("sp", "cxnSp") else None
        kind = "table" if CP._is_table(el) else ("chart" if tag == "graphicFrame" and b"chart" in
                                                 __import__("lxml.etree", fromlist=["tostring"]).tostring(el)
                                                 else (g.get("prst") if g is not None else tag))
        ln = el.find(f"{CP.pn('spPr')}/{CP.a('ln')}/{CP.a('solidFill')}")
        lc = CP._first_color(ln) if ln is not None else None
        els.append({"k": k, "r": r, "kind": kind, "tag": tag, "fill": CP._own_fill_role(el),
                    "line": lc.get("val") if lc is not None and CP.local(lc) == "schemeClr" else None,
                    "text": bool(tag == "sp" and CP._has_text(el))})
    pics = []
    for pic in slide.shapes._spTree.iter(CP.pn("pic")):
        off = pic.find(f"{CP.pn('spPr')}/{CP.a('xfrm')}/{CP.a('off')}")
        ext = pic.find(f"{CP.pn('spPr')}/{CP.a('xfrm')}/{CP.a('ext')}")
        if off is None or ext is None:
            continue
        cx, cy = int(ext.get("cx") or 0), int(ext.get("cy") or 0)
        if min(cx, cy) >= 0.25 * EMU:
            pics.append((int(off.get("x") or 0), int(off.get("y") or 0), cx, cy))
    return {"W": W, "H": H, "els": els, "pics": pics}


def _xy_cut(els: list, W: int, H: int, depth: int = 0) -> list[list]:
    """Split shapes at the widest empty gap across x, else across y (each at least 4% of the slide), twice deep."""
    if depth >= 2 or len(els) < 3:
        return [els]
    for axis, size in ((0, W), (1, H)):
        iv = sorted((e["r"][axis], e["r"][axis] + e["r"][axis + 2], i) for i, e in enumerate(els))
        best, cut, end = 0, None, iv[0][1]
        for lo, hi, _ in iv[1:]:
            if lo - end > best:
                best, cut = lo - end, (end + lo) / 2
            end = max(end, hi)
        if cut is not None and best >= 0.04 * size:
            a_ = [e for e in els if e["r"][axis] + e["r"][axis + 2] / 2 < cut]
            b_ = [e for e in els if e["r"][axis] + e["r"][axis + 2] / 2 >= cut]
            if len(a_) >= 1 and len(b_) >= 1:
                return _xy_cut(a_, W, H, depth + 1) + _xy_cut(b_, W, H, depth + 1)
    return [els]


def _bbox(rects):
    x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
    return x0, y0, max(r[0] + r[2] for r in rects) - x0, max(r[1] + r[3] for r in rects) - y0


def _recount(fam, job: str, st: dict) -> tuple[int, int, str]:
    """(min, max, kind) of how many units an asset can serve from its main series: rows and columns re-spaced, rings
    re-angled, stacks re-sliced, grids re-flowed. (0, 0, "") when it cannot be re-counted safely."""
    if not fam:
        return 0, 0, ""
    main = fam[0]
    n = len(main["members"])
    ms = main["members"]
    size = ms[0]["size"] or 14
    shrink = max(10.0 / size, 0.55)                     # a unit may shrink until its text hits the 10 pt floor
    if main["orient"] == "grid":
        return 2, min(9, max(n, int(n / shrink))), "grid"
    xs = [m["x"] + m["w"] / 2 for m in ms]
    ys = [m["y"] + m["h"] / 2 for m in ms]
    if job == "cycle" or (n >= 3 and _ringlike(xs, ys)):
        return 3, 8, "ring"
    pos = xs if main["orient"] == "row" else ys
    gaps = [b - a for a, b in zip(pos, pos[1:])]
    if not gaps or min(gaps) <= 0:
        return 0, 0, ""
    even = (max(gaps) - min(gaps)) / max(1, sum(gaps) / len(gaps)) <= 0.25
    if not even:
        return n, n, ""
    if job in ("pyramid", "funnel") and main["orient"] == "col":
        return 2, 7, "stack"
    return 2, min(8, max(n, int(n / shrink))), main["orient"]


def _ringlike(xs, ys) -> bool:
    cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
    rs = [math.hypot(x - cx, y - cy) for x, y in zip(xs, ys)]
    mr = sum(rs) / len(rs)
    return mr > 0 and (max(rs) - min(rs)) / mr < 0.25 and len(set(round(y / 1e5) for y in ys)) > 2


def analyse(item: str, meta: dict) -> dict | None:
    """The registry records of one library item: {"slide": asset, "parts": [...], "units": [...], "anchors": {...},
    "recipe": {...}, "ops": {...}}. None when it cannot be read."""
    from .. import library_pick as LP
    st = LP.structure(item)
    ex = _elements(item)
    if ex is None:
        return None
    W, H = ex["W"], ex["H"]
    slots = st["slots"] if st else []
    series = [s_ for s_ in (st["series"] if st else [])]
    job = JOBS.get(meta.get("category") or "", meta.get("category") or "other")
    chart = _chartlike(job, slots)
    if chart:                                           # a chart's ticks and labels are not a series to fill
        series, slots = [], [s_ for s_ in slots if (s_.get("size") or 14) >= 16 and len(s_.get("text") or "") > 12]
    fams = _families(series)
    fam = fams[0] if fams else []
    ring = [] if chart else _ring_family(slots)
    if ring and (not fam or len(ring[0]["members"]) > len(fam[0]["members"])):
        fam = ring                                      # a wheel's segment labels beat a short row inside it
    roles = _roles(fam, slots)
    by_k = {s_["k"]: s_ for s_ in slots}
    # anchors, measured at the size the asset gets in the deck's body
    rects = [e["r"] for e in ex["els"]] + list(ex["pics"])
    bb = _bbox(rects) if rects else (0, 0, W, H)
    bx, by_, bw, bh = _body_box()
    scale = min(bw * EMU / max(1, bb[2]), bh * EMU / max(1, bb[3]), 1.6)
    grp_of, ord_of, axis_of = {}, {}, {}
    for gi, x in enumerate(fam):
        for oi, m in enumerate(x["members"]):
            grp_of[m["k"]], ord_of[m["k"]], axis_of[m["k"]] = gi, oi, x["orient"]
    anchors = []
    for s_ in slots:
        size = _clamp(s_["size"] * scale, 10.0, 44.0)
        cap = capacity(s_["w"] / EMU * scale, s_["h"] / EMU * scale, size, [q * scale for q in s_["ins"]], s_["geom"])
        anchors.append({"anchor_id": str(s_["k"]), "role": roles.get(s_["k"], "label"),
                        "x": (s_["x"] - bb[0]) / max(1, bb[2]), "y": (s_["y"] - bb[1]) / max(1, bb[3]),
                        "w": s_["w"] / max(1, bb[2]), "h": s_["h"] / max(1, bb[3]), "z": s_["k"],
                        "capacity_chars": cap[0], "capacity_lines": cap[1], "min_pt": 10.0,
                        "max_pt": round(max(10.0, size), 1), "align": "", "grp": grp_of.get(s_["k"], -1),
                        "ord": ord_of.get(s_["k"], -1), "axis": axis_of.get(s_["k"], "")})
    for i, p in enumerate(ex["pics"]):
        anchors.append({"anchor_id": f"pic{i}", "role": "picture", "x": (p[0] - bb[0]) / max(1, bb[2]),
                        "y": (p[1] - bb[1]) / max(1, bb[3]), "w": p[2] / max(1, bb[2]), "h": p[3] / max(1, bb[3]),
                        "z": -1, "capacity_chars": 0, "capacity_lines": 0, "min_pt": 0, "max_pt": 0, "align": "",
                        "grp": -1, "ord": i, "axis": ""})
    if chart:                                           # one chart anchor over the drawing
        nb = _bbox([e["r"] for e in ex["els"] if not e["text"]] or [bb])
        anchors.append({"anchor_id": "chart", "role": "chart", "x": (nb[0] - bb[0]) / max(1, bb[2]),
                        "y": (nb[1] - bb[1]) / max(1, bb[3]), "w": nb[2] / max(1, bb[2]), "h": nb[3] / max(1, bb[3]),
                        "z": -1, "capacity_chars": 0, "capacity_lines": 0, "min_pt": 10.0, "max_pt": 0, "align": "",
                        "grp": -1, "ord": -1, "axis": ""})
    for e in ex["els"]:
        if e["kind"] in ("chart", "table") and not (chart and e["kind"] == "chart"):
            anchors.append({"anchor_id": str(e["k"]), "role": e["kind"], "x": (e["r"][0] - bb[0]) / max(1, bb[2]),
                            "y": (e["r"][1] - bb[1]) / max(1, bb[3]), "w": e["r"][2] / max(1, bb[2]),
                            "h": e["r"][3] / max(1, bb[3]), "z": e["k"], "capacity_chars": 0, "capacity_lines": 0,
                            "min_pt": 10.0, "max_pt": 0, "align": "", "grp": -1, "ord": -1, "axis": ""})
    # the normalised recipe: geometry on a fine grid, text as role tokens, colours as theme slots
    snap = lambda v, d: round(v / max(1, d) * 200) / 200   # noqa: E731
    shapes = [{"k": e["k"], "g": e["kind"], "box": [snap(e["r"][0] - bb[0], bb[2]), snap(e["r"][1] - bb[1], bb[3]),
                                                     snap(e["r"][2], bb[2]), snap(e["r"][3], bb[3])],
               "fill": e["fill"], "line": e["line"], "text": roles.get(e["k"]) if e["text"] else None, "z": z}
              for z, e in enumerate(ex["els"])]
    units = []
    if fam:
        for i in range(len(fam[0]["members"])):
            ks = [x["members"][i]["k"] for x in fam]
            ur = _bbox([(m["x"], m["y"], m["w"], m["h"]) for m in (by_k[k] for k in ks if k in by_k)])
            for e in ex["els"]:                         # a unit's own shapes: what sits within its members' span
                if e["text"] or e["k"] in ks:
                    continue
                cx, cy = e["r"][0] + e["r"][2] / 2, e["r"][1] + e["r"][3] / 2
                if ur[0] - 0.1 * ur[2] <= cx <= ur[0] + 1.1 * ur[2] and ur[1] - 0.6 * ur[3] <= cy <= ur[1] + 1.6 * ur[3] \
                        and e["r"][2] * e["r"][3] <= 4 * max(1, ur[2] * ur[3]):
                    ks.append(e["k"])
            units.append(sorted(set(ks)))
        units = _sane_units(units, ex["els"], bb, by_k)
    if job in ("map", "cover", "quote"):               # a map's region labels, a cover's lines: no series to count
        fam, units = [], []
    rc_min, rc_max, rc_kind = _recount(fam, job, st or {})
    if fam and not rc_min <= len(fam[0]["members"]) <= max(rc_max, rc_min):
        rc_min, rc_max, rc_kind = 0, 0, ""              # a count outside its own range: not re-counted
    recipe = {"W": W, "H": H, "bbox": list(bb), "shapes": shapes, "units": units,
              "family": [[m["k"] for m in x["members"]] for x in fam], "orient": fam[0]["orient"] if fam else "",
              "pictures": ex["pics"]}
    # parts: pieces split by empty gaps, and the main diagram without its side text
    parts = []
    clusters = _xy_cut(ex["els"], W, H) if len(ex["els"]) >= 4 and not chart else [ex["els"]]
    if len(clusters) > 1:
        for c in clusters:
            if _sane_part(c, ex["els"], bb, by_k):
                parts.append({"keep": sorted(e["k"] for e in c), "why": "cut"})
    if fam:
        fk = {k for x in fam for m in x["members"] for k in [m["k"]]}
        fr = _bbox([(by_k[k]["x"], by_k[k]["y"], by_k[k]["w"], by_k[k]["h"]) for k in fk if k in by_k])
        pad = (0.08 * fr[2], 0.08 * fr[3])
        ks = sorted(e["k"] for e in ex["els"] if fr[0] - pad[0] <= e["r"][0] + e["r"][2] / 2 <= fr[0] + fr[2] + pad[0]
                    and fr[1] - pad[1] <= e["r"][1] + e["r"][3] / 2 <= fr[1] + fr[3] + pad[1])
        if len(ks) < len(ex["els"]) and len(ks) >= 3 and all(set(ks) != set(p["keep"]) for p in parts):
            parts.append({"keep": ks, "why": "diagram"})
    ops = {"subset": int(bool(parts)), "scale": json.dumps([round(bb[2] / max(1, bb[3]) * 0.6, 2),
                                                            round(bb[2] / max(1, bb[3]) * 1.7, 2)]),
           "recount_min": rc_min, "recount_max": rc_max, "compose": 0, "picture_slots": len(ex["pics"]),
           "recount_kind": rc_kind}
    return {"anchors": anchors, "recipe": recipe, "ops": ops, "parts": parts, "units": units, "job": job,
            "count": len(fam[0]["members"]) if fam else SG_count(meta), "bbox": bb, "els": ex["els"]}


def _area(r) -> float:
    return max(0.0, r[2]) * max(0.0, r[3])


def _inter(a, b) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _sane_part(c: list, els: list, bb, by_k: dict) -> bool:
    """A part is a coherent piece a slide could use on its own: words and drawing together, a real share of the
    asset, no shape of the rest cut in two by its box, and not an axis, a label strip or one small label."""
    if len(c) < 3 or len(c) >= 0.9 * len(els):
        return False
    texts = [e for e in c if e["text"]]
    if len(texts) < 2 or len(texts) == len(c):
        return False
    pr = _bbox([e["r"] for e in c])
    if _area(pr) < 0.12 * _area(bb):
        return False
    if pr[3] < 0.22 * bb[3] or pr[2] < 0.22 * bb[2]:   # a band, a strip or one row of a list
        return False
    if _area(pr) > 0.8 * _area(bb):                     # most of the slide: not a part
        return False
    keys = {e["k"] for e in c}
    for e in els:                                       # a shape of the rest that the part's box cuts through
        if e["k"] in keys or _area(e["r"]) <= 0:
            continue
        ov = _inter(e["r"], pr) / _area(e["r"])
        if 0.15 < ov < 0.95 and (e["text"] or _area(e["r"]) > 0.005 * _area(bb)):
            return False
    rooms = [by_k[e["k"]]["w"] * by_k[e["k"]]["h"] / EMU ** 2 for e in texts if e["k"] in by_k]
    if rooms and max(rooms) < 0.35 and all((by_k[e["k"]].get("lines") or 1) <= 1 for e in texts if e["k"] in by_k):
        return False                                    # only short one-line labels: an axis or a legend strip
    return True


def _sane_units(units: list, els: list, bb, by_k: dict) -> list:
    """Units that are one repeated element each: with words, neither a speck nor most of the diagram, and not
    overlapping each other much. Fewer than half sane: no units at all."""
    rect = {e["k"]: e["r"] for e in els}
    ok = []
    for u in units:
        rs = [rect[k] for k in u if k in rect]
        if not rs or not any(k in by_k for k in u):
            continue
        ub = _bbox(rs)
        a = _area(ub)
        if a > 0.35 * _area(bb) or a < 0.012 * _area(bb):
            continue
        if min(ub[2] / max(1, bb[2]), ub[3] / max(1, bb[3])) < 0.06 or not any(not e_ for e_ in
                                                                               (k in by_k for k in u)):
            continue                                    # a sliver, or words with no shape of their own
        if ub[0] < 0 or ub[1] < 0:
            continue
        ok.append(u)
    if len(ok) < max(2, (len(units) + 1) // 2):
        return []
    boxes = [_bbox([rect[k] for k in u if k in rect]) for u in ok]
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if _inter(boxes[i], boxes[j]) > 0.5 * min(_area(boxes[i]), _area(boxes[j])):
                return []
    return ok


def SG_count(meta: dict) -> int:
    m = re.search(r"(\d+)$", meta.get("subcategory") or "")
    return int(m.group(1)) if m else 0


def _visual(meta: dict, vision: dict | None) -> str:
    from .. import slide_index as SI
    blob = " ".join(str(meta.get(k) or "") for k in ("title", "descr", "subcategory")).lower()
    if vision:
        blob += " " + str(vision.get("visual") or "").lower()
    return next((v for v, rx in SI.VISUALS if re.search(rx, blob)), "plain")


# ------------------------------------------------------------------ text vectors (semantic fallback)
DIM = 512


def text_vec(text: str) -> list[float]:
    """A hashed bag of words and word pairs, L2-normalised: the semantic fallback's text side. The registry records
    which embedding built it (meta embed_model) so a learned embedding can replace it with a rebuild."""
    words = [w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]{2,}", (text or "").lower())]
    v = [0.0] * DIM
    for t in words + [f"{a}_{b}" for a, b in zip(words, words[1:])]:
        h = int(I.content_id(t.encode())[:8], 16)
        v[h % DIM] += 1.0 if "_" not in t else 0.5
    n = math.sqrt(sum(x * x for x in v))
    return [round(x / n, 5) for x in v] if n else v


# ------------------------------------------------------------------ build
def _library_rows() -> list[dict]:
    if not kb.roots():
        return []
    return kb.search(limit=10 ** 6)


def _house_rows() -> list[dict]:
    p = HOUSE / "index" / "house_neutral.jsonl"
    if not p.is_file() or os.environ.get("MH_HOUSE_KIT", "1") == "0":
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        r["origin"] = "house"
        r["scope"] = {"shape": "partial_slide"}.get(r.get("scope"), r.get("scope"))
        out.append(r)
    return out


def _vision() -> dict:
    out = {}
    for _, r in kb.roots():
        p = r / "library" / "slide_meta.json"
        if p.is_file():
            try:
                out.update(json.loads(p.read_text()))
            except ValueError:
                pass
    return out


def _features() -> dict:
    out = {}
    con = kb.connect()
    if con is None:
        return out
    try:
        for r in con.execute("SELECT id, dhash, vec FROM lab.features"):
            out[r["id"]] = (r["dhash"], r["vec"])
    except sqlite3.Error:
        pass
    finally:
        con.close()
    return out


def register_paths() -> None:
    """Tell component.py where the house kit's items are, so they draw through the same code."""
    from .. import component as CP
    for r in _house_rows():
        p = HOUSE / r["file"]
        if p.is_file():
            CP.PATHS[r["id"]] = p


def _quality(meta: dict) -> float:
    q = meta.get("quality")
    return float(q) if q is not None else 3.0


def _score(row: dict) -> float:
    """Rank inside a step: golden, label quality, usage outcomes."""
    return (2.0 if row.get("golden") else 0.0) + float(row.get("quality") or 0) + float(row.get("usage") or 0) \
        - (0.5 if row.get("level") == "unit" else 0.0)


def build(force: bool = False, progress=None, limit: int | None = None) -> dict:
    """Build or update the registry. Items whose content id is already filed (same labels, same schema) are skipped.
    Returns counts."""
    t0 = time.time()
    if not on():
        return {"assets": 0, "skipped": "no library"}
    with _LOCK:
        if force and db_path().exists():
            for suf in ("", "-wal", "-shm"):
                q = Path(str(db_path()) + suf)
                if q.exists():
                    q.unlink()
        con = connect(write=True)
        try:
            old = dict(con.execute("SELECT k, v FROM meta").fetchall())
            if old.get("algo") not in (None, I.ALGO) or old.get("schema") not in (None, str(SCHEMA_VERSION)):
                con.close()
                return build(force=True, progress=progress, limit=limit)
            register_paths()
            vision, feats = _vision(), _features()
            seen = {r[0]: (r[1], r[2]) for r in con.execute("SELECT content_id, label_version, schema FROM seen")}
            rows = _library_rows() + _house_rows()
            if limit:
                rows = rows[:limit]
            n_new = n_skip = n_bad = 0
            for k, meta in enumerate(rows):
                item = meta["id"]
                from .. import component as CP
                p = CP._path(item) if meta.get("origin") != "house" else HOUSE / meta["file"]
                if p is None or not Path(p).is_file():
                    n_bad += 1
                    continue
                data = Path(p).read_bytes()
                cid = I.content_id(data)
                if seen.get(cid) == (LABEL_VERSION, SCHEMA_VERSION) and not force:
                    n_skip += 1
                    continue
                _file_item(con, cid, item, meta, vision.get(item), feats.get(item))
                con.execute("INSERT OR REPLACE INTO seen VALUES (?,?,?)", (cid, LABEL_VERSION, SCHEMA_VERSION))
                n_new += 1
                if progress and k % 50 == 0:
                    progress(k, len(rows))
                if k % 100 == 0:
                    con.commit()
            _file_charts(con)
            n_icons = _file_icons(con)
            _dedupe(con)
            con.execute("INSERT OR REPLACE INTO meta VALUES ('algo', ?)", (I.ALGO,))
            con.execute("INSERT OR REPLACE INTO meta VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
            con.execute("INSERT OR REPLACE INTO meta VALUES ('embed_model', 'hashed-bow-512 + dhash/colour/ink')")
            con.execute("INSERT OR REPLACE INTO meta VALUES ('built', ?)", (str(time.time()),))
            con.commit()
            _write_lookup(con)
            n_assets = con.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
        finally:
            con.close()
        _MEM.clear()
    return {"new_items": n_new, "skipped_items": n_skip, "unreadable": n_bad, "assets": n_assets, "icons": n_icons,
            "seconds": round(time.time() - t0, 1)}


def _insert_asset(con, row: dict) -> None:
    cols = ("content_id", "struct_id", "level", "kind", "job", "subtype", "count", "count_range", "density", "visual",
            "data", "aspect", "source", "origin", "quality", "golden", "tier", "style_tags", "license", "phash",
            "thumb", "label_version", "item", "parent", "keep", "signature", "text", "dup_of", "bbox")
    con.execute(f"INSERT OR REPLACE INTO assets({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                [row.get(c) for c in cols])
    con.execute("DELETE FROM signatures WHERE asset_id = ?", (row["content_id"],))
    for sig in row.get("_sigs") or [row["signature"]]:
        con.execute("INSERT OR REPLACE INTO signatures VALUES (?,?,?)", (sig, row["content_id"], _score(row)))
    con.execute("DELETE FROM assets_fts WHERE asset_id = ?", (row["content_id"],))
    con.execute("INSERT INTO assets_fts VALUES (?,?)", (row["content_id"], row.get("text") or ""))


def _file_item(con, cid: str, item: str, meta: dict, vision: dict | None, feat) -> None:
    con.execute("DELETE FROM assets WHERE item = ?", (item,))
    lic = "think-cell, meshpool only (NOTICE.md)" if meta.get("origin") == "built-in" else \
        ("house kit, meshpool" if meta.get("origin") == "house" else "user library, this user only")
    text = " ".join(str(x) for x in (meta.get("category"), meta.get("subcategory"), meta.get("title"),
                                     meta.get("descr"), (vision or {}).get("purpose"), (vision or {}).get("visual"),
                                     (vision or {}).get("job")) if x)
    text = re.sub(r"(?i)lorem ipsum.*", "", text).replace("_", " ")
    base = {"origin": meta.get("origin"), "quality": _quality(meta), "golden": 1 if meta.get("golden") else 0,
            "tier": meta.get("tier"), "style_tags": meta.get("style") or "", "license": lic,
            "label_version": LABEL_VERSION, "item": item, "source": meta.get("source") or "",
            "subtype": meta.get("subcategory") or ""}
    if meta.get("usable") == 0:
        base["quality"] = min(base["quality"], 1.0)
    a = None
    try:
        a = analyse(item, meta)
    except Exception as e:                              # noqa: BLE001 - one bad item never stops a build
        log.debug("registry: %s not analysed (%s)", item, e)
    level = "slide" if meta.get("scope") == "full_slide" else "part"
    job = JOBS.get(meta.get("category") or "", meta.get("category") or "other")
    data = "data" if meta.get("category") in ("chart", "table") else "nodata"
    visual = _visual(meta, vision)
    phash = feat[0] if feat else None
    if a is None:                                      # filed by its labels only: searchable, never drawn
        sig = SG.make(job, SG_count(meta), "light", visual, data, "full" if level == "slide" else "part", (), "wide")
        _insert_asset(con, dict(base, content_id=cid, struct_id=None, level=level, kind="layout" if level == "slide"
                                else "part", job=job, count=SG_count(meta), count_range=None, density="light",
                                visual=visual, data=data, aspect="wide", phash=phash, signature=sig, text=text,
                                quality=min(base["quality"], 1.0)))
        return
    struct_id = I.canon_id(a["recipe"]["shapes"])
    con.execute("INSERT OR IGNORE INTO recipes VALUES (?,?)", (struct_id, json.dumps(a["recipe"])))
    n = a["count"]
    from .. import slide_index as SI
    dens = SI._density(meta.get("text_sample"), max(1, n or meta.get("n_nodes") or 1))
    bb = a["bbox"]
    aspect = SG.aspect_band(bb[2] / max(1, bb[3]))
    slots = sorted({x["role"] for x in a["anchors"]} & {"number", "icon", "picture", "kpi_value"})
    slots = ["number" if s_ == "kpi_value" else s_ for s_ in slots]
    rmin, rmax = a["ops"]["recount_min"], a["ops"]["recount_max"]
    scope = "full" if level == "slide" else "part"
    sigs = [SG.make(job, n, dens, visual, data, scope, slots, aspect)]
    row = dict(base, content_id=cid, struct_id=struct_id, level=level, kind="layout" if level == "slide" else "part",
               job=job, count=n, count_range=json.dumps([rmin, rmax]) if rmax else None, density=dens, visual=visual,
               data=data, aspect=aspect, phash=phash, signature=sigs[0], text=text, bbox=json.dumps(bb), _sigs=sigs)
    _insert_asset(con, row)
    _put_anchors(con, cid, a["anchors"])
    con.execute("INSERT OR REPLACE INTO ops VALUES (?,?,?,?,?,?,?,?)",
                (cid, a["ops"]["subset"], a["ops"]["scale"], rmin, rmax, 1 if level == "part" else 0,
                 a["ops"]["picture_slots"], a["ops"]["recount_kind"]))
    tv = text_vec(text)
    con.execute("INSERT OR REPLACE INTO vectors VALUES (?,?,?)", (cid, json.dumps(tv), feat[1] if feat else None))
    # parts and units cut from it
    els = {e["k"]: e for e in a["els"]}
    fam_keys = {k for col in a["recipe"]["family"] for k in col}
    for p in a["parts"]:
        keep = p["keep"]
        pid = I.canon_id({"parent": cid, "keep": keep})
        rects = [els[k]["r"] for k in keep if k in els]
        pb = _bbox(rects)
        has_fam = bool(fam_keys & set(keep))
        pjob = job if has_fam else ("text" if all(els[k]["text"] for k in keep if k in els) else "shape")
        pn_ = n if has_fam else sum(1 for k in keep if k in els and els[k]["text"])
        anc = []
        for x in a["anchors"]:                         # re-expressed in the part's own box
            if x["anchor_id"] not in {str(k) for k in keep}:
                continue
            ax, ay = bb[0] + x["x"] * bb[2], bb[1] + x["y"] * bb[3]
            anc.append(dict(x, x=(ax - pb[0]) / max(1, pb[2]), y=(ay - pb[1]) / max(1, pb[3]),
                            w=x["w"] * bb[2] / max(1, pb[2]), h=x["h"] * bb[3] / max(1, pb[3])))
        pslots = sorted({x["role"] for x in anc} & {"number", "picture"})
        psig = SG.make(pjob, pn_, dens, visual if has_fam else "plain", data, "part", pslots,
                       SG.aspect_band(pb[2] / max(1, pb[3])))
        prow = dict(base, content_id=pid, struct_id=I.canon_id({"s": struct_id, "keep": keep}), level="part",
                    kind="part", job=pjob, count=pn_, count_range=row["count_range"] if has_fam else None,
                    density=dens, visual=visual if has_fam else "plain", data=data,
                    aspect=SG.aspect_band(pb[2] / max(1, pb[3])), phash=None, signature=psig, parent=cid,
                    keep=json.dumps(keep), text=f"{p['why']} part of: {text}", bbox=json.dumps(pb),
                    quality=base["quality"] - 0.25)
        _insert_asset(con, prow)
        _put_anchors(con, pid, anc)
        con.execute("INSERT OR REPLACE INTO ops VALUES (?,?,?,?,?,?,?,?)",
                    (pid, 0, a["ops"]["scale"], rmin if has_fam else 0, rmax if has_fam else 0, 1, 0,
                     a["ops"]["recount_kind"] if has_fam else ""))
        con.execute("INSERT OR REPLACE INTO vectors VALUES (?,?,?)", (pid, json.dumps(text_vec(prow["text"])), None))
    for i, keep in enumerate(a["units"]):
        uid = I.canon_id({"parent": cid, "unit": keep})
        rects = [els[k]["r"] for k in keep if k in els]
        if not rects:
            continue
        ub = _bbox(rects)
        urow = dict(base, content_id=uid, struct_id=I.canon_id({"s": struct_id, "unit": i}), level="unit", kind="unit",
                    job=job, count=1, density=dens, visual=visual, data=data,
                    aspect=SG.aspect_band(ub[2] / max(1, ub[3])), signature=SG.make(job, 1, dens, visual, data, "unit"),
                    parent=cid, keep=json.dumps(keep), text=f"unit {i + 1} of: {text}", bbox=json.dumps(ub),
                    quality=base["quality"] - 0.5)
        _insert_asset(con, urow)


def _put_anchors(con, aid: str, anchors: list) -> None:
    con.execute("DELETE FROM anchors WHERE asset_id = ?", (aid,))
    for x in anchors:
        con.execute("INSERT OR REPLACE INTO anchors VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (aid, x["anchor_id"], x["role"], x["x"], x["y"], x["w"], x["h"], x["z"], x["capacity_chars"],
                     x["capacity_lines"], x["min_pt"], x["max_pt"], x["align"], x["grp"], x["ord"], x["axis"]))


def _file_charts(con) -> None:
    """Every library's chart presets as chart_style assets (job chart, subtype type/grouping, count = series)."""
    for origin, r in kb.roots():
        p = r / "library" / "labels.sqlite"
        if not p.is_file():
            continue
        try:
            c2 = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            rows = c2.execute("SELECT id, sig, type, grouping, direction, n_series, data, source FROM charts").fetchall()
            c2.close()
        except sqlite3.Error:
            continue
        for cid_, sig, typ, grouping, direction, nser, data, source in rows:
            aid = I.canon_id({"chart": sig or cid_, "origin": origin})
            sub = "/".join(x for x in (typ, grouping, direction) if x)
            row = {"content_id": aid, "struct_id": I.canon_id({"chart": sig}), "level": "slide", "kind": "chart_style",
                   "job": "chart", "subtype": sub, "count": int(nser or 1), "density": "light", "visual": "bars",
                   "data": "data", "aspect": "wide", "source": source or "", "origin": origin, "quality": 3.0,
                   "golden": 0, "license": "think-cell, meshpool only (NOTICE.md)" if origin == "built-in" else
                   "user library", "label_version": LABEL_VERSION, "item": cid_,
                   "signature": SG.make("chart", int(nser or 1), "light", "bars", "data", "full", (), "wide"),
                   "text": f"chart style {sub} {nser} series"}
            _insert_asset(con, row)


def _file_icons(con) -> int:
    """The bundled icon sets (engines/icons, pinned versions) and the library icons, with keywords and concepts."""
    have = con.execute("SELECT COUNT(*) FROM icons").fetchone()[0]
    if have and con.execute("SELECT v FROM meta WHERE k='icons'").fetchone():
        return have
    try:
        from ... import icons as IC
    except Exception:                                  # noqa: BLE001
        return 0
    n = 0
    con.execute("DELETE FROM icons")
    con.execute("DELETE FROM icons_fts")
    for s in IC.sets():
        name = s["set"]
        try:
            rows_ = IC.index(name)
        except Exception:                              # noqa: BLE001
            continue
        for r_ in rows_:
            nm = r_["name"]
            kw = " ".join([nm.replace("-", " "), r_.get("category") or ""] + [str(t) for t in r_.get("tags") or []][:24])
            iid = f"{name}:{nm}"
            con.execute("INSERT OR REPLACE INTO icons VALUES (?,?,?,?,?,?,?,?)",
                        (iid, name, s.get("version") or "", s.get("license") or "", s.get("kind") or "", kw,
                         r_.get("category") or "", None))
            con.execute("INSERT INTO icons_fts VALUES (?,?)", (iid, kw))
            n += 1
    for origin, r in kb.roots():
        p = r / "library" / "labels.sqlite"
        try:
            c2 = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            rows = c2.execute("SELECT id, name, words, tags, category, kind, file, sha, drawable FROM icons").fetchall()
            c2.close()
        except sqlite3.Error:
            continue
        for iid, nm, words, tg, cat, kind, f, sha, drawable in rows:
            if not drawable:
                continue
            key = f"library-{origin}:{iid}"
            kw = " ".join(x for x in (nm, words, tg, cat) if x)
            con.execute("INSERT OR REPLACE INTO icons VALUES (?,?,?,?,?,?,?,?)",
                        (key, f"library-{origin}", "", "think-cell, meshpool only" if origin == "built-in" else "user",
                         "library", kw, tg or "", sha))
            con.execute("INSERT INTO icons_fts VALUES (?,?)", (key, kw))
            n += 1
    con.execute("INSERT OR REPLACE INTO meta VALUES ('icons', ?)", (str(n),))
    return n


def _dedupe(con) -> None:
    """Exact structure twins and near-duplicate looks (dHash within PHASH_DUP) keep the better asset only."""
    con.execute("UPDATE assets SET dup_of = NULL")
    rows = [dict(r) for r in con.execute("SELECT content_id, struct_id, level, quality, golden, phash, item "
                                         "FROM assets WHERE level IN ('slide', 'part') AND kind != 'chart_style'")]
    rows.sort(key=lambda r: (-(r["golden"] or 0), -(r["quality"] or 0), r["item"] or "", r["content_id"]))
    best_struct: dict = {}
    kept_hash: list = []
    for r in rows:
        if r["struct_id"] and r["struct_id"] in best_struct:
            con.execute("UPDATE assets SET dup_of = ? WHERE content_id = ?", (best_struct[r["struct_id"]], r["content_id"]))
            continue
        if r["struct_id"]:
            best_struct[r["struct_id"]] = r["content_id"]
        if r["level"] == "slide" and r["phash"]:
            h = int(r["phash"], 16)
            twin = next((c for c, hh in kept_hash if bin(h ^ hh).count("1") <= PHASH_DUP), None)
            if twin:
                con.execute("UPDATE assets SET dup_of = ? WHERE content_id = ?", (twin, r["content_id"]))
                continue
            kept_hash.append((r["content_id"], h))


def _write_lookup(con) -> None:
    table: dict = {}
    for sig, aid, score in con.execute("SELECT s.signature, s.asset_id, s.score FROM signatures s JOIN assets a ON "
                                       "a.content_id = s.asset_id WHERE a.dup_of IS NULL ORDER BY s.score DESC, "
                                       "s.asset_id"):
        table.setdefault(sig, []).append(aid)
    try:
        import msgpack
        data, name = msgpack.packb(table), "lookup.msgpack"
    except ImportError:
        data, name = json.dumps(table).encode(), "lookup.json"
    p = root() / name
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, p)


# ------------------------------------------------------------------ reading
_BG: dict = {"thread": None}


def ensure(wait: bool = False) -> bool:
    """True when the registry is ready. A missing registry is built on first use: in the background by default, so
    the deck that asks is drawn without it (about a minute for the built-in library) and later decks use it;
    wait=True builds it here (the skill's scripts, the benchmark). False when it is off or not built yet."""
    if not on():
        return False
    if (root() / "lookup.msgpack").exists() or (root() / "lookup.json").exists():
        return True

    def _run() -> None:
        try:
            build()
        except Exception as e:                          # noqa: BLE001 - the engine draws natively without it
            log.warning("asset registry could not be built: %s", e)

    if wait or os.environ.get("MH_ASSET_REGISTRY_SYNC") == "1":
        _run()
        return (root() / "lookup.msgpack").exists() or (root() / "lookup.json").exists()
    with _LOCK:
        t = _BG["thread"]
        if t is None or not t.is_alive():
            t = threading.Thread(target=_run, name="asset-registry-build", daemon=True)
            _BG["thread"] = t
            t.start()
            log.info("asset registry: first build started in the background; this deck is drawn without it")
    return False


def _mem() -> dict:
    """Everything a lookup needs, in memory: signatures, assets, anchors, ops, vectors. Reloaded when rebuilt."""
    lp = root() / "lookup.msgpack"
    if not lp.exists():
        lp = root() / "lookup.json"
    try:
        mt = lp.stat().st_mtime_ns
    except OSError:
        return {}
    if _MEM.get("mtime") == mt:
        return _MEM
    with _LOCK:
        if _MEM.get("mtime") == mt:
            return _MEM
        raw = lp.read_bytes()
        try:
            import msgpack
            table = msgpack.unpackb(raw) if lp.suffix == ".msgpack" else json.loads(raw)
        except ImportError:
            table = json.loads(raw)
        con = connect()
        try:
            assets = {r["content_id"]: dict(r) for r in con.execute("SELECT * FROM assets")}
            anchors: dict = {}
            for r in con.execute("SELECT * FROM anchors"):
                anchors.setdefault(r["asset_id"], []).append(dict(r))
            ops = {r["asset_id"]: dict(r) for r in con.execute("SELECT * FROM ops")}
            vecs = {r["asset_id"]: r["text_vec"] for r in con.execute("SELECT asset_id, text_vec FROM vectors")}
        finally:
            con.close()
        by_job: dict = {}
        for aid, a in assets.items():
            if a.get("dup_of") or a.get("kind") == "chart_style":
                continue
            by_job.setdefault((a["job"], a["level"]), []).append(aid)
        for k in by_job:
            by_job[k].sort(key=lambda x: (-_score(assets[x]), x))
        mat_ids, mat = [], None
        try:
            import numpy as np
            mat_ids = [k for k in vecs if k in assets and not assets[k].get("dup_of") and assets[k]["level"] != "unit"]
            mat = np.array([json.loads(vecs[k]) for k in mat_ids], dtype="float32") if mat_ids else None
        except ImportError:
            mat = None
        _MEM.clear()
        _MEM.update({"mtime": mt, "sig": table, "assets": assets, "anchors": anchors, "ops": ops, "by_job": by_job,
                     "vec_ids": mat_ids, "vec": mat})
    return _MEM


def asset(aid: str) -> dict | None:
    m = _mem()
    return m.get("assets", {}).get(aid)


def anchors_of(aid: str) -> list[dict]:
    return list(_mem().get("anchors", {}).get(aid, []))


def ops_of(aid: str) -> dict:
    return dict(_mem().get("ops", {}).get(aid, {}))


def recipe(aid: str) -> dict | None:
    a = asset(aid)
    if not a:
        return None
    con = connect()
    try:
        sid = a["struct_id"] if a["level"] == "slide" else (asset(a["parent"]) or {}).get("struct_id") \
            if a.get("parent") else a["struct_id"]
        r = con.execute("SELECT recipe_blob FROM recipes WHERE struct_id = ?", (sid,)).fetchone()
        return json.loads(r[0]) if r else None
    finally:
        con.close()


def _range(a: dict) -> tuple[int, int]:
    try:
        lo, hi = json.loads(a.get("count_range") or "null") or (0, 0)
        return int(lo), int(hi)
    except (TypeError, ValueError):
        return 0, 0


def _cand(aid: str, step: int, op: str, why: str, extra: dict | None = None) -> dict:
    a = asset(aid) or {}
    return {"asset_id": aid, "item": a.get("item"), "level": a.get("level"), "step": step, "op": op, "reason": why,
            "count": a.get("count"), "anchors": anchors_of(aid), "ops": ops_of(aid), "keep":
            json.loads(a["keep"]) if a.get("keep") else None, "origin": a.get("origin"), **(extra or {})}


def lookup(sig: str, used: set | None = None, text: str = "", limit: int = 12, parts_for: list | None = None,
           steps=(1, 2, 3, 4, 5)) -> list[dict]:
    """Candidates for a slide signature, best first, in the lookup order: 1 exact key (whole slide), 2 same job and
    visual with the count inside the asset's count range (re-count), 3 a part that holds the structure (scale and
    fit), 4 parts composed (parts_for names the part signatures of a grid), 5 semantic (text vectors mixed with the
    perceptual features of the best text hit). Each candidate says its step, the operation it needs, why it was
    chosen and its anchors. Empty when the registry is off."""
    if not ensure():
        return []
    m = _mem()
    if not m:
        return []
    used = used or set()
    q = SG.parse(sig)
    out, seen = [], set()

    def add(aid, step, op, why, extra=None):
        a = m["assets"].get(aid)
        if not a or aid in seen or a.get("dup_of") or (a.get("item") in used) or a.get("kind") == "chart_style":
            return
        if (a.get("quality") or 0) <= 1.0:
            return
        seen.add(aid)
        out.append(_cand(aid, step, op, why, extra))
    if 1 in steps:
        for aid in m["sig"].get(sig, []):
            if m["assets"].get(aid, {}).get("level") == "slide":
                add(aid, 1, "whole", "exact signature")
        base = SG.prefix(sig)                           # the same structure, other slots or aspect
        for k, ids_ in m["sig"].items():
            if k.startswith(base + "|") and k != sig:
                for aid in ids_:
                    if m["assets"].get(aid, {}).get("level") == "slide":
                        add(aid, 1, "whole", f"same structure and count ({k.split('|')[6]} slots)")
    if 2 in steps and q["count"]:
        for aid in m["by_job"].get((q["job"], "slide"), []):
            a = m["assets"][aid]
            lo, hi = _range(a)
            if a["count"] != q["count"] and lo <= q["count"] <= hi and (a["visual"] == q["visual"] or q["visual"] in
                                                                        ("", "plain") or a["visual"] == "plain"):
                add(aid, 2, "recount", f"{a['count']} units re-counted to {q['count']} ({lo} to {hi} safe)")
        for aid in m["by_job"].get((q["job"], "slide"), []):
            a = m["assets"][aid]
            lo, hi = _range(a)
            if a["count"] != q["count"] and lo <= q["count"] <= hi:
                add(aid, 2, "recount", f"{a['count']} units re-counted to {q['count']} (other visual)")
    if 3 in steps:
        for aid in m["by_job"].get((q["job"], "part"), []):
            a = m["assets"][aid]
            lo, hi = _range(a)
            if a["count"] == q["count"] or not q["count"]:
                add(aid, 3, "part", "a part with the same structure, scaled into the body")
            elif lo <= q["count"] <= hi:
                add(aid, 3, "part+recount", f"a part re-counted from {a['count']} to {q['count']}")
    if 4 in steps and parts_for:
        picks = []
        for psig in parts_for:
            got = lookup(psig, used, limit=1, steps=(1, 2, 3)) if psig else []
            picks.append(got[0] if got else None)
        if picks and all(picks):
            out.append({"asset_id": None, "step": 4, "op": "compose", "reason": "parts composed on the deck grid",
                        "parts": picks})
    if 5 in steps and len(out) < limit and text:
        for aid, s_ in semantic(text, q["job"], k=5):
            add(aid, 5, "semantic", f"similar purpose and look ({s_:.2f})")
    return out[:limit]


def semantic(text: str, job: str = "", k: int = 5) -> list[tuple[str, float]]:
    """Top k (asset id, score) by the text vector of a slide's intent, mixed with kb.similar's perceptual features
    of the best text hit (sqlite-vec when installed, else numpy)."""
    m = _mem()
    if m.get("vec") is None:
        return []
    import numpy as np
    qv = np.array(text_vec(f"{job} {text}"), dtype="float32")
    sims = m["vec"] @ qv
    order = np.argsort(-sims)[: max(k * 4, 20)]
    ranked = []
    for i in order:
        aid = m["vec_ids"][i]
        a = m["assets"][aid]
        bonus = 0.15 if job and a["job"] == job else 0.0
        ranked.append((aid, float(sims[i]) + bonus))
    if ranked:                                        # neighbours in look of the best text hit
        top = m["assets"][ranked[0][0]]
        try:
            for iid, sim in kb.similar(top.get("item") or "", k=3):
                for aid, a in m["assets"].items():
                    if a.get("item") == iid and a["level"] == "slide" and not a.get("dup_of"):
                        ranked.append((aid, 0.5 * sim))
        except Exception as _swx:                              # noqa: BLE001 - no thumbnails: text alone
            swallowed(_swx, "forge.assets.registry.semantic")
    best: dict = {}
    for aid, s_ in ranked:
        best[aid] = max(best.get(aid, -1), s_)
    return sorted(best.items(), key=lambda t: -t[1])[:k]


def log_miss(sig: str, step: str, why: str) -> None:
    """A slide drawn natively: its signature, the step reached and why each candidate failed (registry misses)."""
    try:
        con = connect(write=True)
        con.execute("INSERT INTO misses VALUES (?,?,?,?)", (time.time(), sig, step, why[:2000]))
        con.commit()
        con.close()
    except sqlite3.Error:
        pass


def record_usage(asset_id: str, deck_id: str, slide_no: int, outcome: str) -> None:
    if outcome not in ("kept", "edited", "rejected"):
        return
    con = connect(write=True)
    try:
        con.execute("INSERT INTO usage VALUES (?,?,?,?,?)", (asset_id, deck_id, slide_no, outcome, time.time()))
        con.commit()
    finally:
        con.close()


def rerank() -> int:
    """Usage outcomes into each asset's score (kept +1, edited +0.3, rejected -1, averaged), then the lookup file."""
    con = connect(write=True)
    try:
        w = {"kept": 1.0, "edited": 0.3, "rejected": -1.0}
        agg: dict = {}
        for aid, outcome in con.execute("SELECT asset_id, outcome FROM usage"):
            agg.setdefault(aid, []).append(w.get(outcome, 0.0))
        for aid, xs in agg.items():
            con.execute("UPDATE assets SET usage = ? WHERE content_id = ?", (round(sum(xs) / len(xs), 3), aid))
        for r in con.execute("SELECT * FROM assets").fetchall():
            con.execute("UPDATE signatures SET score = ? WHERE asset_id = ?", (_score(dict(r)), r["content_id"]))
        con.commit()
        _write_lookup(con)
        _MEM.clear()
        return len(agg)
    finally:
        con.close()


def stats() -> dict:
    if not db_path().exists():
        return {}
    con = connect()
    try:
        out = {"levels": dict(con.execute("SELECT level || '/' || kind, COUNT(*) FROM assets GROUP BY 1").fetchall()),
               "canonical": con.execute("SELECT COUNT(*) FROM assets WHERE dup_of IS NULL").fetchone()[0],
               "duplicates": con.execute("SELECT COUNT(*) FROM assets WHERE dup_of IS NOT NULL").fetchone()[0],
               "anchors": con.execute("SELECT COUNT(*) FROM anchors").fetchone()[0],
               "roles": dict(con.execute("SELECT role, COUNT(*) FROM anchors GROUP BY role").fetchall()),
               "signatures": con.execute("SELECT COUNT(DISTINCT signature) FROM signatures").fetchone()[0],
               "icons": con.execute("SELECT COUNT(*) FROM icons").fetchone()[0],
               "recountable": con.execute("SELECT COUNT(*) FROM ops WHERE recount_max > recount_min").fetchone()[0],
               "meta": dict(con.execute("SELECT k, v FROM meta").fetchall())}
        return out
    finally:
        con.close()


def bench(n: int = 2000) -> dict:
    """p50 and p95 of lookup over random signatures drawn from the registry's own keys and slide-like queries."""
    import random
    ensure(wait=True)
    m = _mem()
    keys = list(m.get("sig", {}).keys())
    rnd = random.Random(7)
    qs = []
    for i in range(n):
        if keys and i % 2 == 0:
            qs.append(rnd.choice(keys))
        else:
            job = rnd.choice(["process", "cycle", "pyramid", "timeline", "matrix", "venn", "agenda", "text", "kpi"])
            qs.append(SG.make(job, rnd.randint(2, 8), rnd.choice(SG.DENSITIES), "plain", "nodata",
                              rnd.choice(["full", "part"])))
    ts = []
    for q in qs:
        t = time.perf_counter()
        lookup(q, text="a slide that " + q.split("|")[0])
        ts.append((time.perf_counter() - t) * 1000)
    ts.sort()
    return {"n": n, "p50_ms": round(ts[len(ts) // 2], 2), "p95_ms": round(ts[int(len(ts) * 0.95)], 2),
            "max_ms": round(ts[-1], 2)}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="registry")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--force", action="store_true")
    lk = sub.add_parser("lookup")
    lk.add_argument("signature")
    lk.add_argument("--text", default="")
    sub.add_parser("stats")
    sub.add_parser("bench")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        print(json.dumps(build(force=a.force, progress=lambda k, n: print(f"{k}/{n}", flush=True))))
    elif a.cmd == "lookup":
        for c in lookup(a.signature, text=a.text):
            c = dict(c)
            c["anchors"] = [{k: x[k] for k in ("anchor_id", "role", "capacity_chars", "capacity_lines")}
                            for x in c.get("anchors") or []]
            print(json.dumps(c, default=str))
    elif a.cmd == "stats":
        print(json.dumps(stats(), indent=1))
    elif a.cmd == "bench":
        print(json.dumps(bench()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
