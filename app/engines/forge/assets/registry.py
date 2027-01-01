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

import hashlib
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

from .. import apart, kb
from . import ids as I
from . import signature as SG

log = logging.getLogger("forge.assets.registry")
SCHEMA_VERSION = 7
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


# ------------------------------------------------------------------ hand labels
# A labelling pass writes one JSON object per library item (kind, count, count_range, layout, numbered, icons, usable,
# why_not, units of cNvPr ids, and a role for every shape). Where an item carries labels they win over detection.
# The reader below touches only the labels files: component._prepare asks brand_ids() while a build runs, so it must
# never open the registry, ensure it or build it.
LABEL_ROLES = {"title", "subtitle", "label", "body", "number", "kpi_value", "icon", "picture", "chart", "table", "decor",
               "connector", "footer", "brand"}
SLOT_ROLE = {"title": "title", "subtitle": "subtitle", "label": "label", "body": "body", "number": "number",
             "kpi_value": "kpi_value", "picture": "picture", "chart": "chart", "table": "table", "footer": "footnote"}
FRAME_ROLES = {"title", "subtitle", "footer"}           # the page frame: anchors, never part of a unit or a part
KIND_JOB = {"funnel": "pyramid", "comparison": "text", "icon_list": "text", "single_shape": "shape"}
LAYOUT_AXIS = {"horizontal": "row", "vertical": "col", "radial": "ring", "grid": "grid", "stacked": "col",
               "free": "set"}
_LABELS: dict = {"key": None, "rows": {}, "bad": 0, "sha": "", "paths": []}
BUNDLED_LABELS = Path(__file__).resolve().parent / "library_labels.jsonl"


def label_paths() -> list[Path]:
    """The labels files that exist, strongest first: $MH_ASSET_LABELS, the cache's labels/library_labels.jsonl, the
    file shipped beside this module, then the library_labels.jsonl each library carries (kb.roots())."""
    out = []
    env = os.environ.get("MH_ASSET_LABELS")
    if env:
        out.append(Path(env).expanduser())
    try:
        out.append(kb.cache_dir() / "labels" / "library_labels.jsonl")
    except Exception as e:                              # noqa: BLE001 - no data folder: the other files still count
        swallowed(e)
    out.append(BUNDLED_LABELS)
    try:                                                # a library may carry its own labels (the online one does)
        out += [r / "library" / "library_labels.jsonl" for _, r in kb.roots()]
    except Exception as e:                              # noqa: BLE001
        swallowed(e)
    seen, res = set(), []
    for p in out:
        if p.is_file() and str(p.resolve()) not in seen:
            seen.add(str(p.resolve()))
            res.append(p)
    return res


def _clean_label(r) -> dict | None:
    """One label line checked and normalised, or None when it cannot be used."""
    if not isinstance(r, dict) or not isinstance(r.get("id"), str) or not r["id"].strip():
        return None
    count = r.get("count", 0)
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        return None
    cr = r.get("count_range") or [count, count]
    if not (isinstance(cr, list) and len(cr) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in cr)):
        return None
    units = r.get("units") or []
    if not isinstance(units, list) or not all(isinstance(u, list) and all(isinstance(i, int) for i in u)
                                              for u in units):
        return None
    shapes = []
    for sh in r.get("shapes") or []:
        if not isinstance(sh, dict) or not isinstance(sh.get("id"), int) or sh.get("role") not in LABEL_ROLES:
            return None
        u = sh.get("unit")
        shapes.append({"id": sh["id"], "role": sh["role"],
                       "unit": u if isinstance(u, int) and not isinstance(u, bool) and 0 <= u < len(units) else None})
    return {"id": r["id"].strip(), "kind": str(r.get("kind") or "other"), "count": count,
            "count_range": [min(cr), max(cr)], "layout": str(r.get("layout") or ""),
            "numbered": bool(r.get("numbered")), "icons": bool(r.get("icons")), "usable": r.get("usable") is not False,
            "why_not": str(r.get("why_not") or ""), "units": units, "shapes": shapes}


def labels() -> dict:
    """item id -> its label, read from every labels file (a stronger file wins an item). Re-read when a file changes;
    bad lines are skipped and counted (label_stats())."""
    paths = label_paths()
    try:
        key = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in paths)
    except OSError:
        key = None
    if key is not None and key == _LABELS["key"]:
        return _LABELS["rows"]
    rows: dict = {}
    bad = 0
    h = hashlib.sha256()
    for p in paths:
        try:
            data = p.read_bytes()
        except OSError as e:
            swallowed(e)
            continue
        h.update(data)
        for line in data.decode("utf-8", "replace").splitlines():
            if not line.strip():
                continue
            try:
                lab = _clean_label(json.loads(line))
            except ValueError:
                lab = None
            if lab is None:
                bad += 1
                continue
            rows.setdefault(lab["id"], lab)
    _LABELS.update(key=key, rows=rows, bad=bad, sha=h.hexdigest() if paths else "", paths=[str(p) for p in paths])
    return rows


def label_sha() -> str:
    """The sha-256 of the labels files as read (empty without labels): part of the registry's build key."""
    labels()
    return _LABELS["sha"]


def label_stats() -> dict:
    labels()
    return {"items": len(_LABELS["rows"]), "bad_lines": _LABELS["bad"], "sha": _LABELS["sha"],
            "paths": list(_LABELS["paths"])}


def label_of(item_id: str) -> dict | None:
    return labels().get(item_id)


def labelled(item_id: str) -> bool:
    """True when the item carries hand labels (they win over detection)."""
    return item_id in labels()


def brand_ids(item_id: str) -> set[int]:
    """cNvPr ids of the item's logos, vendor marks and stock pictures (role brand): the renderer drops them."""
    lab = labels().get(item_id)
    return {sh["id"] for sh in lab["shapes"] if sh["role"] == "brand"} if lab else set()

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


def _srect(s_: dict) -> tuple:
    return s_["x"], s_["y"], s_["w"], s_["h"]


def _centre(r) -> tuple:
    return r[0] + r[2] / 2, r[1] + r[3] / 2


def _gap(r, q) -> float:
    """The empty distance between two rectangles (0 when they touch or overlap)."""
    dx = max(0.0, max(r[0], q[0]) - min(r[0] + r[2], q[0] + q[2]))
    dy = max(0.0, max(r[1], q[1]) - min(r[1] + r[3], q[1] + q[3]))
    return math.hypot(dx, dy)


def _touch(r, q, pad: float = 0.0) -> bool:
    """True when two rectangles (lines of no width included) overlap or come within pad of each other."""
    return r[0] <= q[0] + q[2] + pad and q[0] <= r[0] + r[2] + pad and r[1] <= q[1] + q[3] + pad and \
        q[1] <= r[1] + r[3] + pad


def _lumps(vals: list, tol: float) -> list:
    """Centres of the clusters of a list of numbers (neighbours within tol join one cluster)."""
    out: list = []
    for v in sorted(vals):
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(c) / len(c) for c in out]


def _nearest(v: float, centres: list) -> int:
    return min(range(len(centres)), key=lambda i: abs(centres[i] - v))


def _alike(a: dict, b: dict, tol: float = 0.25) -> bool:
    """Two text slots of one kind: about the same box and type size, both numbers or both words."""
    return abs(a["w"] - b["w"]) <= tol * max(a["w"], b["w"]) and abs(a["h"] - b["h"]) <= tol * max(a["h"], b["h"]) \
        and abs((a.get("size") or 14) - (b.get("size") or 14)) <= 1.5 and bool(a.get("num")) == bool(b.get("num"))


def _even_dims(ms: list, orient: str) -> bool:
    """The members of one row or column look alike: a row's widths, a column's widths and heights within reach of
    each other (a narrow number box next to a wide text box is a pair, not a row of two members)."""
    ws, hs = [m["w"] for m in ms], [m["h"] for m in ms]
    if orient == "row":
        return min(ws) >= 0.6 * max(ws)
    if orient == "col":
        return min(ws) >= 0.6 * max(ws) and min(hs) >= 0.45 * max(hs)
    return True


def _classes(slots: list) -> list[list]:
    """Groups of text slots of one kind (same box, type size and number-ness), wherever they sit."""
    n = len(slots)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            if _alike(slots[i], slots[j]):
                parent[find(i)] = find(j)
    groups: dict = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(slots[i])
    return [g for g in groups.values() if len(g) >= 2]


def _grid_of(ms: list) -> dict | None:
    """Slots of one kind laid out in R rows and C columns (every cell taken once, R and C at least 2) as one series
    in reading order."""
    mw = sorted(m["w"] for m in ms)[len(ms) // 2]
    mh = sorted(m["h"] for m in ms)[len(ms) // 2]
    xs = _lumps([m["x"] + m["w"] / 2 for m in ms], max(0.15 * EMU, 0.25 * mw))
    ys = _lumps([m["y"] + m["h"] / 2 for m in ms], max(0.15 * EMU, 0.25 * mh))
    if len(xs) < 2 or len(ys) < 2 or len(xs) * len(ys) != len(ms):
        return None
    cells = {}
    for m in ms:
        key = (_nearest(m["y"] + m["h"] / 2, ys), _nearest(m["x"] + m["w"] / 2, xs))
        if key in cells:
            return None
        cells[key] = m
    return {"orient": "grid", "members": [cells[k] for k in sorted(cells)], "rows": len(ys), "cols": len(xs)}


def _ring_ok(ms: list) -> list | None:
    """The members ordered clockwise from the top when they sit around one centre at about one radius, spread all
    round it (not two columns, not a 2x2 grid, not a cluster to one side); else None."""
    n = len(ms)
    if n < 3:
        return None
    pts = [_centre(_srect(m)) for m in ms]
    cx, cy = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
    rs = [math.hypot(p[0] - cx, p[1] - cy) for p in pts]
    mr = sum(rs) / n
    if mr <= 0.15 * EMU or (max(rs) - min(rs)) / mr > 0.3:
        return None
    tol = 0.15 * EMU
    cols, rows = len(_lumps([p[0] for p in pts], tol)), len(_lumps([p[1] for p in pts], tol))
    if (n >= 4 and (cols < 3 or rows < 3)) or cols < 2 or rows < 2:
        return None
    if any(m["x"] <= cx <= m["x"] + m["w"] and m["y"] <= cy <= m["y"] + m["h"] for m in ms):
        return None                                     # a box over the centre: a panel, not a ring member
    ang = [math.atan2(p[0] - cx, -(p[1] - cy)) % (2 * math.pi) for p in pts]
    srt = sorted(ang)
    gaps = [(srt[(i + 1) % n] - srt[i]) % (2 * math.pi) for i in range(n)]
    step = 2 * math.pi / n
    if max(gaps) > 1.6 * step or min(gaps) < 0.35 * step:
        return None
    return [ms[i] for i in sorted(range(n), key=lambda i: ang[i])]


def _ring_family(slots: list) -> list:
    """A ring of same-size text slots around one centre (cycle, venn, petal and wheel labels), largest first, as a
    family with one series ordered clockwise from the top; [] when there is none of three or more."""
    best: list = []
    groups: dict = {}
    for s_ in slots:
        if not (s_.get("text") or "").strip() or PIC_WORDS.match(s_.get("text") or ""):
            continue
        groups.setdefault((round((s_.get("size") or 14) / 2), min(3, s_.get("lines") or 1) > 1), []).append(s_)
    for g in groups.values():
        order = _ring_ok(g) if len(g) >= 3 else None
        if order and len(order) > len(best):
            best = order
    return [{"orient": "ring", "members": best}] if best else []


def _apart(ms: list) -> bool:
    """No two members cover each other."""
    rs = [_srect(m) for m in ms]
    return all(_inter(a, b) <= 0.1 * min(_area(a), _area(b)) for i, a in enumerate(rs) for b in rs[i + 1:])


def _regular(ms: list, orient: str, k: float = 1.6) -> bool:
    """Members of one line spaced about evenly along it (not labels of several diagrams that happen to align). Two
    unlike boxes side by side are a pair, not a row."""
    a = 1 if orient == "col" else 0
    cs = sorted(_centre(_srect(m))[a] for m in ms)
    gaps = [b - c for c, b in zip(cs, cs[1:])]
    return min(gaps) > 0 and max(gaps) <= k * min(gaps)


def _one_cluster(ms: list) -> bool:
    """The slots hang together as one group: no part of them sits far off from the rest (several small diagrams
    side by side are several groups)."""
    cs = [_centre(_srect(m)) for m in ms]
    nn = sorted(min(math.dist(c, d) for j, d in enumerate(cs) if j != i) for i, c in enumerate(cs))
    thr = 2.0 * nn[len(nn) // 2]
    seen, todo = {0}, [0]
    while todo:
        i = todo.pop()
        for j, d in enumerate(cs):
            if j not in seen and math.dist(cs[i], d) <= thr:
                seen.add(j)
                todo.append(j)
    return len(seen) == len(cs)


def _candidates(series: list, slots: list) -> list:
    """Every way the slots repeat: rows and columns of like members (library_pick's), rings, full grids of one kind
    of slot, and sets of three or more slots of one kind wherever they sit (cog wheels, scattered numbered badges)."""
    keys = {s_["k"] for s_ in slots}
    out: list = []
    seen: set = set()

    def add(x):
        ks = frozenset(m["k"] for m in x["members"])
        if len(ks) < 2 or ks in seen or not ks <= keys:
            return
        seen.add(ks)
        out.append(x)
    for x in series:
        ms = x["members"]
        if x["orient"] in ("row", "col") and _even_dims(ms, x["orient"]) and \
                (_alike(ms[0], ms[1], 0.4) if len(ms) == 2 else _regular(ms, x["orient"], 2.0)):
            add(x)
        elif x["orient"] == "ring" and len(x["members"]) >= 3:
            add(x)
    for x in _ring_family(slots):
        add(x)
    for cls in _classes(slots):
        g = _grid_of(cls) if len(cls) >= 4 else None
        if g:
            add(g)
            continue
        if len(cls) < 3:
            continue
        c0 = _centre(_srect(cls[0]))
        if len(cls) <= 12 and all(math.dist(_centre(_srect(m)), c0) <= 0.1 * EMU for m in cls):
            add({"orient": "ring", "members": cls})     # words set on one circular path: a wheel's segments
            continue
        if len(cls) >= 6:                               # one kind of slot in several lines: each line a series
            for orient, key in (("col", lambda m: m["x"]), ("row", lambda m: m["y"] + m["h"] / 2)):
                lines: list = []
                for m in sorted(cls, key=key):
                    if lines and key(m) - key(lines[-1][-1]) <= 0.1 * EMU:
                        lines[-1].append(m)
                    else:
                        lines.append([m])
                for ln in lines:
                    if 3 <= len(ln) <= 12 and _regular(ln, orient):
                        add({"orient": orient, "members": sorted(ln, key=lambda m: (m["y"], m["x"]))})
        r = _ring_ok(cls)
        if not r and len(cls) >= 5:                     # a wheel's hub label set like its spokes
            cx = sum(_centre(_srect(m))[0] for m in cls) / len(cls)
            cy = sum(_centre(_srect(m))[1] for m in cls) / len(cls)
            hub = min(cls, key=lambda m: math.dist(_centre(_srect(m)), (cx, cy)))
            rad = sorted(math.dist(_centre(_srect(m)), (cx, cy)) for m in cls)
            if math.dist(_centre(_srect(hub)), (cx, cy)) < 0.35 * rad[len(rad) // 2]:
                r = _ring_ok([m for m in cls if m is not hub])
        if r:
            add({"orient": "ring", "members": r})
            continue
        ks = frozenset(m["k"] for m in cls)
        if len(cls) <= 12 and _apart(cls) and (len(cls) < 6 or _one_cluster(cls)) and \
                not any(ks <= frozenset(m["k"] for m in x["members"]) for x in out):
            add({"orient": "set", "members": sorted(cls, key=lambda m: (round(m["y"] / (0.3 * EMU)), m["x"]))})
    return out


def _pitch(ms: list) -> float:
    cs = [_centre(_srect(m)) for m in ms]
    if len(cs) < 2:
        return float(EMU)
    return max(1.0, min(math.hypot(a[0] - b[0], a[1] - b[1]) for i, a in enumerate(cs) for b in cs[i + 1:]))


def _partner(a: dict, b: dict, boxes: list | None = None) -> list | None:
    """b's members reordered to a's when every member of a has its own member of b close by (closer than half the
    spacing of a's members, in one consistent direction for rows, columns and grids); else None. A column beside a
    column (a row over a row) of the same length lines up across the series: it may sit further off, up to an inch
    from what the member already holds (boxes), so a phase, its heading and its words make one member."""
    ma, mb = a["members"], b["members"]
    if len(ma) != len(mb) or {m["k"] for m in ma} & {m["k"] for m in mb}:
        return None
    p = _pitch(ma)
    lim = 0.5 * p
    if a["orient"] == b["orient"] and a["orient"] in ("row", "col"):
        lim = max(lim, 1.0 * EMU)
    free = list(range(len(mb)))
    out = []
    for i, m in enumerate(ma):
        ra = boxes[i] if boxes else _srect(m)
        j = min(free, key=lambda i: (_gap(ra, _srect(mb[i])),
                                     math.dist(_centre(ra), _centre(_srect(mb[i])))))
        if _gap(ra, _srect(mb[j])) > lim:
            return None
        free.remove(j)
        out.append(mb[j])
    if a["orient"] in ("row", "col", "grid"):
        offs = [(_centre(_srect(q))[0] - _centre(_srect(m))[0], _centre(_srect(q))[1] - _centre(_srect(m))[1])
                for m, q in zip(ma, out)]
        mx = sorted(o[0] for o in offs)[len(offs) // 2]
        my = sorted(o[1] for o in offs)[len(offs) // 2]
        if any(math.hypot(o[0] - mx, o[1] - my) > 0.35 * p for o in offs):
            return None
    return out


def _footprints(slots: list, els: list, bb) -> dict:
    """k -> the rectangle a text slot stands for: the drawn shape it sits in (a hexagon, a gear, a card) when that
    shape is its own, else its own box."""
    shapes = [e["r"] for e in els if not e["text"] and e["kind"] not in ("line", "cxnSp", "table", "chart")
              and e.get("fill") and _area(e["r"]) <= 0.12 * _area(bb)]
    out = {}
    for s_ in slots:
        r = _srect(s_)
        c = _centre(r)
        best = None
        for q in shapes:
            if q[0] <= c[0] <= q[0] + q[2] and q[1] <= c[1] <= q[1] + q[3] and _area(q) >= _area(r) * 0.8 and \
                    (best is None or _area(q) < _area(best)):
                best = q
        out[s_["k"]] = best or r
    return out


def _numbered(ms: list) -> bool:
    """Three or more slots that read as consecutive numbers (01, 02, 03 or 1. 2. 3.)."""
    vals = []
    for m in ms:
        t = re.fullmatch(r"\s*0*(\d{1,2})\s*[.)]?\s*", m.get("text") or "")
        if not t:
            return False
        vals.append(int(t.group(1)))
    vals.sort()
    return len(vals) >= 3 and vals == list(range(vals[0], vals[0] + len(vals)))


def _pick_family(cands: list, bb, foot: dict | None = None) -> list:
    """The main repeated structure: each candidate with the series that pair with it member by member, scored by the
    room each member takes on the page (its words and the shapes they sit in, each counted once and capped, so one
    big panel does not outweigh a series), two-member and loose sets marked down. A team slide's four portraits beat
    its sixteen handle lines; six hexagons beat two side panels."""
    cap = 0.12 * _area(bb)
    foot = foot or {}
    best, best_key = [], None
    ordered = [c for c in cands if c["orient"] != "set"]
    hubs = []                                           # (ring keys, centre, radius) of each ring
    for o in cands:
        if o["orient"] == "ring":
            cs = [_centre(_srect(m)) for m in o["members"]]
            cx, cy = sum(c[0] for c in cs) / len(cs), sum(c[1] for c in cs) / len(cs)
            rad = sorted(math.dist(c, (cx, cy)) for c in cs)[len(cs) // 2]
            hubs.append(({m["k"] for m in o["members"]}, (cx, cy), rad))
    for c in cands:
        keys = {m["k"] for m in c["members"]}
        if c["orient"] == "set" and any(len(o["members"]) >= len(keys) and keys & {m["k"] for m in o["members"]}
                                        for o in ordered):
            continue                                    # a loose set reaching into an ordered series is not one
        if c["orient"] in ("row", "col") and any(
                len(rk) >= len(keys) and len(rk & keys) >= 2 and
                any(m["k"] not in rk and math.dist(_centre(_srect(m)), ctr) < 0.35 * rad for m in c["members"])
                for rk, ctr, rad in hubs):
            continue                                    # spokes and the hub of a wheel are not a row
        fam = [c]
        used = set(keys)
        others = sorted((x for x in cands if x is not c), key=lambda x: -sum(_area(_srect(m)) for m in x["members"]))
        boxes = [_srect(m) for m in c["members"]]
        for x in others:
            if used & {m["k"] for m in x["members"]}:
                continue
            got = _partner(c, x, boxes)
            if got is None:
                continue
            fam.append({"orient": x["orient"], "members": got})
            used |= {m["k"] for m in got}
            boxes = [_bbox([b_, _srect(m)]) for b_, m in zip(boxes, got)]
        n = len(c["members"])
        mine = [[foot.get(x["members"][i]["k"]) or _srect(x["members"][i]) for x in fam] for i in range(n)]
        shared = {}
        for rs in mine:
            for r in {tuple(r) for r in rs}:
                shared[r] = shared.get(r, 0) + 1
        score = 0.0
        for i, rs in enumerate(mine):                   # a shape behind several members is not one member's room
            own = {tuple(r) if shared[tuple(r)] == 1 else tuple(_srect(x["members"][i])) for r, x in zip(rs, fam)}
            score += min(cap, sum(_area(r) for r in own))
        if n == 2:
            score *= 0.55
        if c["orient"] == "set":
            score *= 0.9
        if _numbered(c["members"]):                     # badges numbered 1, 2, 3...: the members, counted for us
            score *= 2.5
        key = (round(score / EMU ** 2, 3), n, c["orient"] != "set", len(fam))
        if best_key is None or key > best_key:
            best, best_key = fam, key
    if best and best[0]["orient"] == "ring":            # one of several wheels side by side: a showcase, not a series
        mine = {m["k"] for m in best[0]["members"]}
        here = next((h for h in hubs if h[0] == mine), None)
        if here and any(not rk & mine and math.dist(ctr, here[1]) > here[2] + rad for rk, ctr, rad in hubs):
            return []
    return best


def _roles(fam: list, slots: list) -> dict:
    """k -> role for every slot: in the main family numbers, labels and bodies (as library_pick.fit assigns them);
    loose slots by size and sample text. A placeholder that says IMAGE or PHOTO is a picture wherever it sits."""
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
        if PIC_WORDS.match(s_["text"] or ""):
            out[s_["k"]] = "picture"
        if s_["k"] in out:
            continue
        room = s_["w"] * s_["h"] / EMU ** 2
        if LP.NUM.match(s_["text"]):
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
DIAGRAM_JOBS = {"cycle", "process", "timeline", "pyramid", "matrix", "venn", "agenda", "org", "kpi"}


def _chartlike(job: str, slots: list) -> bool:
    """A chart drawn as shapes (think-cell style): ticks, data labels and legend entries are part of the drawing, not
    anchors a slide fills. Charts are filed as chart styles, never as text layouts."""
    if job in CHART_CATS:
        return True
    if job in DIAGRAM_JOBS:
        return False
    small = [s_ for s_ in slots if len((s_.get("text") or "").strip()) <= 8 and re.search(r"\d", s_.get("text") or "")
             and (s_.get("size") or 14) <= 14]
    return len(small) >= 6 and len(small) >= 0.5 * max(1, len(slots))


def _prose(s_: dict) -> bool:
    """Words a slide writes (a heading, a comment, a takeaway), not a tick, a data label or a legend entry."""
    t = (s_.get("text") or "").strip()
    return len(t) > 24 or (s_.get("lines") or 1) >= 3 or ((s_.get("size") or 14) >= 16 and len(t) > 3 and
                                                         not re.search(r"\d", t))


def _is_box(r, slots: list) -> bool:
    """True when a drawn shape is just the box of a text slot (a filled label), not a mark of the chart."""
    tol = 0.02 * EMU
    return any(all(abs(a - b) <= tol for a, b in zip(r, _srect(s_))) for s_ in slots)


def _sticks_out(a, b) -> bool:
    """True when region a is a long rule (a title underline) that runs well past region b."""
    if not a[3]:
        return False
    r, q = a[0], b[0]
    if r[2] >= r[3]:
        inside = min(r[0] + r[2], q[0] + q[2]) - max(r[0], q[0])
        return inside < 0.85 * r[2]
    inside = min(r[1] + r[3], q[1] + q[3]) - max(r[1], q[1])
    return inside < 0.85 * r[3]


def _chart_regions(ex: dict, slots: list, bb) -> tuple[list, set, set]:
    """(regions, absorbed slot keys, callout slot keys) of a chart slide. A region is a real chart: a chart frame or a
    cluster of touching drawn shapes, grown by the ticks, data labels and legend entries that touch it (two chart
    frames side by side stay two charts). Words beside it (a comments panel, a heading over each of several charts)
    stay slots of their own; data callouts set larger than the chart's own labels stay anchored as figures."""
    frames = []
    for r in ex.get("frames") or []:                    # a chart drawn over another (bar of pie) is one chart
        hit = next((f for f in frames if _inter(f, r) > 0.3 * min(_area(f), _area(r))), None)
        if hit:
            hit[:] = _bbox([hit, r])
        else:
            frames.append(list(r))
    regs = [[r, True, False, False] for r in frames] + \
        [[list(e["r"]), False, False, min(e["r"][2], e["r"][3]) < 0.03 * EMU and max(e["r"][2], e["r"][3]) > EMU]
         for e in ex["els"] if not e["text"] and e["kind"] not in ("table", "chart") and not _is_box(e["r"], slots)]
    pad = 0.02 * EMU
    labels = [s_ for s_ in slots if not _prose(s_)]

    def merge(rs, near):
        changed = True
        while changed:
            changed = False
            for i in range(len(rs)):
                for j in range(i + 1, len(rs)):
                    if not (rs[i][1] and rs[j][1]) and _touch(rs[i][0], rs[j][0], near) and \
                            not _sticks_out(rs[i], rs[j]) and not _sticks_out(rs[j], rs[i]):
                        rs[i] = [list(_bbox([rs[i][0], rs[j][0]])), rs[i][1] or rs[j][1], rs[i][2] or rs[j][2], False]
                        del rs[j]
                        changed = True
                        break
                if changed:
                    break
        return rs
    for _ in range(8):
        regs = merge(regs, pad)
        grew = False
        for s_ in labels:                               # its labels join it, the one under its centre first
            r = _srect(s_)
            c = (*_centre(r), 0, 0)
            near = [g for g in regs if _touch(r, g[0], 0.08 * EMU)]
            if not near or any(g[0][0] <= r[0] and g[0][1] <= r[1] and g[0][0] + g[0][2] >= r[0] + r[2] and
                               g[0][1] + g[0][3] >= r[1] + r[3] for g in near):
                continue
            g = min(near, key=lambda g: (not _touch(c, g[0]), not g[1], _gap(r, g[0])))
            g[0] = list(_bbox([g[0], r]))
            g[2] = grew = True
            g[3] = False
        if not grew:
            break

    def big(g):
        return _area(g[0]) >= 0.03 * _area(bb) and min(g[0][2], g[0][3]) >= 0.4 * EMU
    bigs = [g for g in regs if big(g)]
    keys = [g for g in regs if not big(g) and g[2]]     # swatch and word: a legend entry (a bare rule is not)
    for g in keys:                                      # a legend just below or beside a chart is part of it
        if not bigs:
            break
        near = min(bigs, key=lambda h: _gap(g[0], h[0]))
        row = [h for h in keys if abs(_centre(h[0])[1] - _centre(g[0])[1]) <= 0.1 * EMU]
        span = _bbox([h[0] for h in row])               # a row of entries a little further off is its legend too
        legend = len(row) >= 3 and span[0] < near[0][0] + near[0][2] and near[0][0] < span[0] + span[2]
        if _gap(g[0], near[0]) <= 0.25 * EMU or (legend and _gap(span, near[0]) <= 0.6 * EMU):
            near[0] = list(_bbox([near[0], g[0]]))
    out = []
    for g in sorted(bigs, key=lambda g: -_area(g[0])):  # a chart drawn into another (bar of pie) is one chart
        hit = next((i for i, o in enumerate(out) if _inter(o, g[0]) > 0.25 * min(_area(o), _area(g[0]))), None)
        if hit is None:
            out.append(tuple(g[0]))
        else:
            out[hit] = _bbox([out[hit], g[0]])
    out.sort(key=lambda r: (r[0], r[1]))
    owner = {}
    for s_ in labels:
        r = _srect(s_)
        hit = [i for i, g in enumerate(out) if _touch(r, g, 0.2 * EMU)]
        if hit:
            c = _centre(r)
            owner[s_["k"]] = min(hit, key=lambda i: (not _touch((c[0], c[1], 0, 0), out[i]),
                                                     math.dist(c, _centre(out[i]))))
    if len(out) >= 2:                                   # one word label at the top of each chart: its heading
        tops = {}
        for s_ in labels:
            i = owner.get(s_["k"])
            if i is None or re.search(r"\d", s_.get("text") or ""):
                continue
            g = out[i]
            if s_["y"] + s_["h"] / 2 <= g[1] + 0.15 * g[3] and (i not in tops or s_["y"] < tops[i]["y"]):
                tops[i] = s_
        if len(tops) >= 2 and max(t["y"] for t in tops.values()) - min(t["y"] for t in tops.values()) <= 0.1 * EMU:
            for t in tops.values():
                owner.pop(t["k"], None)
    absorbed = set(owner)
    for k, i in owner.items():                          # the chart's box takes in its own labels
        out[i] = _bbox([out[i], _srect(next(s_ for s_ in labels if s_["k"] == k))])
    for i, g in enumerate(out):                         # a frame that reaches under a title stops short of it
        x0, y0, x1, y1 = g[0], g[1], g[0] + g[2], g[1] + g[3]
        for s_ in slots:
            if s_["k"] in absorbed or not _prose(s_):
                continue
            r = _srect(s_)
            if _inter((x0, y0, x1 - x0, y1 - y0), r) <= 0:
                continue
            cuts = [(r[1] + r[3] - y0, "t"), (y1 - r[1], "b"), (r[0] + r[2] - x0, "l"), (x1 - r[0], "r")]
            d, side = min(cuts)
            if d > 0.2 * ((y1 - y0) if side in "tb" else (x1 - x0)):
                continue
            if side == "t":
                y0 += d
            elif side == "b":
                y1 -= d
            elif side == "l":
                x0 += d
            else:
                x1 -= d
        out[i] = (x0, y0, x1 - x0, y1 - y0)
    callouts: set = set()
    nums = [s_ for s_ in slots if s_["k"] in absorbed and re.search(r"\d", s_.get("text") or "")]
    if len(nums) >= 4:
        sizes = [round(s_.get("size") or 14) for s_ in nums]
        mode = max(set(sizes), key=sizes.count)
        callouts = {s_["k"] for s_ in nums if (s_.get("size") or 14) >= mode + 2}
    return out, absorbed - callouts, callouts


def _text_bottom(s_: dict) -> float:
    """Where a text slot's words end on the page: below its box when they overflow it (more paragraphs or wrapped
    lines than the box holds)."""
    if len(s_.get("text") or "") < 40:                  # a label or a figure: as drawn
        return s_["y"] + s_["h"]
    try:
        from ..common import text_width_in
        from ..render import _font
        size = s_.get("size") or 14
        iw = (s_["w"] - s_["ins"][0] - s_["ins"][2]) / EMU
        avg = text_width_in(_SAMPLE, size, _font("body", False)) / len(_SAMPLE)
        per_line = max(1, int(iw * 0.95 / max(avg, 1e-4)))
        lines = max(s_.get("lines") or 1, math.ceil(len(s_.get("text") or "") / (per_line * 1.25)))
        need = lines * size * 1.2 / 72 * EMU + s_["ins"][1] + s_["ins"][3]
    except Exception as e:                              # noqa: BLE001 - no font metrics: the box as drawn
        swallowed(e, "forge.assets.registry.text_bottom")
        return s_["y"] + s_["h"]
    return s_["y"] + max(s_["h"], min(need, 2.0 * s_["h"]))


def _build_units(fam: list, slots: list, els: list, bb, W: int, H: int) -> tuple[list, list]:
    """(units, boxes): each member of the main family as one whole repeated element: its slots, then every shape and
    loose slot nearer to it than to any other member (its heading, its icon, its frame, every line of its text).
    Nothing when the members cannot be told apart cleanly: units that overlap, differ much in size, are slivers or
    leave the slide."""
    by_k = {s_["k"]: s_ for s_ in slots}
    n = len(fam[0]["members"]) if fam else 0
    if n < 2:
        return [], []
    units = [[x["members"][i]["k"] for x in fam] for i in range(n)]
    boxes = [list(_bbox([_srect(by_k[k]) for k in ks if k in by_k])) for ks in units]
    pitch = _pitch([{"x": b[0], "y": b[1], "w": b[2], "h": b[3]} for b in boxes])
    taken = {k for ks in units for k in ks}
    bba = _area(bb)
    cand = [e for e in els if e["k"] not in taken]
    for _ in range(2):
        cs = [_centre(b) for b in boxes]
        for e in cand:
            if e["k"] in taken:
                continue
            r = e["r"]
            if _area(r) > 0.25 * bba:
                continue
            hits = [i for i, b in enumerate(boxes) if _inter(r, b) > 0.2 * max(1.0, _area(r))]
            if len(hits) >= 2:
                continue                                # shared by members: a connector, a band behind them
            if max(r[2], r[3]) > 1.15 * pitch and not hits:
                continue
            gaps = [_gap(r, b) for b in boxes]
            i = min(range(n), key=lambda j: gaps[j])
            ec = _centre(r)
            if min(range(n), key=lambda j: math.dist(ec, cs[j])) != i and not hits:
                continue
            second = sorted(gaps)[1]
            if gaps[i] > 0.45 * pitch or (gaps[i] > 0 and second - gaps[i] < 0.15 * pitch):
                continue
            units[i].append(e["k"])
            taken.add(e["k"])
            boxes[i] = list(_bbox([boxes[i], r]))
    for i, ks in enumerate(units):                      # words that run past their box belong to the unit too
        for k in ks:
            if k in by_k:
                bot = _text_bottom(by_k[k])
                if bot > boxes[i][1] + boxes[i][3]:
                    boxes[i][3] = bot - boxes[i][1]
    rect = {e["k"]: e["r"] for e in els}
    areas = [_area(b) for b in boxes]
    if min(areas) < 0.01 * bba or max(areas) > (0.55 if n == 2 else 0.4) * bba or max(areas) > 3 * min(areas):
        return [], []
    for b in boxes:
        if min(b[2] / max(1, bb[2]), b[3] / max(1, bb[3])) < 0.05:
            return [], []
        if b[0] < -0.01 * W or b[1] < -0.01 * H or b[0] + b[2] > 1.01 * W or b[1] + b[3] > 1.01 * H:
            return [], []
    for i in range(n):
        for j in range(i + 1, n):
            if _inter(boxes[i], boxes[j]) > 0.06 * min(areas[i], areas[j]):
                return [], []                           # two members straddled
    for ks in units:
        words = [k for k in ks if k in by_k]
        shapes = [k for k in ks if k not in by_k and k in rect]
        if not words or (not shapes and len(words) < 2 and max((by_k[k].get("lines") or 1) for k in words) < 2):
            return [], []                               # a lone one-line label: a sliver, not a member
    return [sorted(set(ks)) for ks in units], [tuple(int(v) for v in b) for b in boxes]


def _frame_el(e: dict, W: int, H: int) -> bool:
    """A piece of the page frame rather than of the content: a rule or a title line across most of the slide, or a
    small footer line (date, page number) in the bottom strip."""
    r = e["r"]
    if min(r[2], r[3]) < 0.05 * EMU and (r[2] >= 0.6 * W or r[3] >= 0.6 * H):
        return True
    if e["text"] and r[2] >= 0.6 * W and r[1] + r[3] <= 0.3 * H and r[3] < 1.2 * EMU:
        return True                                     # the slide's title line
    return r[1] >= 0.92 * H and r[3] < 0.3 * EMU and r[2] < 0.3 * W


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


def _close(keys: set, els: list, bb, margin: float = 0.08 * EMU, near: float = 0.25 * EMU) -> set:
    """The keys grown into a whole structure: every shape that touches the box, and every shape that sits right
    above, below or beside it along most of its width or height (a roof and a base over a row of pillars, the
    headers and notes of a strip of dials), until nothing more joins."""
    rect = {e["k"]: e["r"] for e in els}
    keys = set(k for k in keys if k in rect)
    if not keys:
        return keys
    bba = _area(bb)
    for _ in range(16):
        box = _bbox([rect[k] for k in keys])
        grown = False
        for e in els:
            k, r = e["k"], e["r"]
            if k in keys or _area(r) > 0.5 * bba:
                continue
            join = _touch(r, box, margin)
            if not join:
                ox = min(r[0] + r[2], box[0] + box[2]) - max(r[0], box[0])
                oy = min(r[1] + r[3], box[1] + box[3]) - max(r[1], box[1])
                gy = max(r[1], box[1]) - min(r[1] + r[3], box[1] + box[3])
                gx = max(r[0], box[0]) - min(r[0] + r[2], box[0] + box[2])
                join = (gy <= near and ox >= 0.5 * max(1, min(r[2], box[2]))) or \
                    (gx <= near and oy >= 0.5 * max(1, min(r[3], box[3])))
            if join:
                keys.add(k)
                grown = True
        if not grown:
            break
    return keys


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
    if main["orient"] == "set":                         # scattered members: drawn as they are
        return n, n, ""
    if main["orient"] == "grid":
        return 2, min(9, max(n, int(n / shrink))), "grid"
    xs = [m["x"] + m["w"] / 2 for m in ms]
    ys = [m["y"] + m["h"] / 2 for m in ms]
    if main["orient"] == "ring" or (n >= 3 and _ringlike(xs, ys)):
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


MAP_WORDS = re.compile(r"(?<!road )(?<!mind )(?<!heat )(?<!journey )(?<!process )\bmaps?\b|\bcountr(y|ies)\b.*\bregions?\b|\blocal authorities\b", re.I)


def _freeform(slots: list, cands: list, meta: dict) -> bool:
    """A map or a free layout: no series to count. A map by its labels, or many tiny labels most of which sit in no
    row, column or grid of three or more (region names scattered over a drawing)."""
    blob = " ".join(str(meta.get(k) or "") for k in ("title", "subcategory", "descr"))
    if MAP_WORDS.search(blob) and len(slots) >= 6:
        return True
    tiny = [s_ for s_ in slots if s_["w"] * s_["h"] < 0.12 * EMU ** 2 and (s_.get("lines") or 1) <= 1]
    if len(tiny) < 12 or len(tiny) < 0.6 * len(slots):
        return False
    ordered = {m["k"] for x in cands if x["orient"] in ("row", "col", "grid", "ring") and len(x["members"]) >= 3
               for m in x["members"]}
    return sum(1 for s_ in tiny if s_["k"] in ordered) < 0.4 * len(tiny)


def _elements(item: str):
    """[(k, rect, kind, fill role, text?)] of an item's drawable top-level shapes, its pictures and its chart frames,
    or None."""
    from lxml import etree

    from .. import component as CP
    try:
        prs, slide, kept = CP._prepare(item)
    except Exception:                                   # noqa: BLE001 - unreadable: not filed as shapes
        return None
    W, H = CP._dims(prs)
    els = []
    ids: dict = {}                                      # cNvPr id of every kept shape and of every shape inside it -> k
    for k, el in kept:
        for c in el.iter(CP.pn("cNvPr")):
            if (c.get("id") or "").isdigit():
                ids.setdefault(int(c.get("id")), k)
    for k, el in kept:
        r = CP._rect(el)
        if r is None or CP._chrome(el, W, H):
            continue
        tag = CP.local(el)
        g = el.find(f"{CP.pn('spPr')}/{CP.a('prstGeom')}") if tag in ("sp", "cxnSp") else None
        kind = "table" if CP._is_table(el) else ("chart" if tag == "graphicFrame" and b"chart" in etree.tostring(el)
                                                 else (g.get("prst") if g is not None else tag))
        ln = el.find(f"{CP.pn('spPr')}/{CP.a('ln')}/{CP.a('solidFill')}")
        lc = CP._first_color(ln) if ln is not None else None
        xf = CP._xfrm(el)
        rot = int(xf.get("rot") or 0) if xf is not None else 0
        q = round(rot / 5400000) % 4
        if q in (1, 3) and abs(rot - round(rot / 5400000) * 5400000) <= 300000:
            r = (r[0] + (r[2] - r[3]) // 2, r[1] + (r[3] - r[2]) // 2, r[3], r[2])   # turned a quarter: as drawn
        lw = el.find(f"{CP.pn('spPr')}/{CP.a('ln')}")
        lw = int(lw.get("w") or 0) if lw is not None and lw.find(CP.a("noFill")) is None else 0
        if lw >= 0.05 * EMU:                            # a thick outline reaches past the shape's box
            r = (r[0] - lw // 2, r[1] - lw // 2, r[2] + lw, r[3] + lw)
        els.append({"k": k, "r": r, "kind": kind, "tag": tag, "fill": CP._own_fill_role(el),
                    "line": lc.get("val") if lc is not None and CP.local(lc) == "schemeClr" else None,
                    "text": bool(tag == "sp" and CP._has_text(el)),
                    "rot": rot, "cnv": _cnv(el, CP)})
    pics, pic_ids = [], []
    for pic in slide.shapes._spTree.iter(CP.pn("pic")):
        off = pic.find(f"{CP.pn('spPr')}/{CP.a('xfrm')}/{CP.a('off')}")
        ext = pic.find(f"{CP.pn('spPr')}/{CP.a('xfrm')}/{CP.a('ext')}")
        if off is None or ext is None:
            continue
        cx, cy = int(ext.get("cx") or 0), int(ext.get("cy") or 0)
        if min(cx, cy) >= 0.25 * EMU:
            pics.append((int(off.get("x") or 0), int(off.get("y") or 0), cx, cy))
            pic_ids.append(_cnv(pic, CP))
    frames, frame_ids = [], []                          # real charts: their frame is the chart's extent
    for gf in slide.shapes._spTree.iterchildren(CP.pn("graphicFrame")):
        if b"drawingml/2006/chart" not in etree.tostring(gf):
            continue
        r = CP._rect(gf)
        if r is not None and r[2] > 0 and r[3] > 0:
            frames.append(r)
            frame_ids.append(_cnv(gf, CP))
    return {"W": W, "H": H, "els": els, "pics": pics, "frames": frames, "ids": ids, "pic_ids": pic_ids,
            "frame_ids": frame_ids}


def _cnv(el, CP) -> int | None:
    """A shape's own cNvPr id (the first one in it: its own non-visual properties come before any child's)."""
    c = next(el.iter(CP.pn("cNvPr")), None)
    v = c.get("id") if c is not None else None
    return int(v) if v and v.isdigit() else None


def _anchor_rect(s_: dict, rot: int) -> tuple:
    """A text slot's box as it shows: a box turned a quarter is as tall as it was wide."""
    x, y, w, h = _srect(s_)
    q = round((rot or 0) / 5400000) % 4
    if q in (1, 3) and abs((rot or 0) - q * 5400000) <= 300000:
        cx, cy = x + w / 2, y + h / 2
        return cx - h / 2, cy - w / 2, h, w
    return x, y, w, h


def _find_parts(els: list, W: int, H: int, fam: list, units: list, by_k: dict, cands: list,
                frame: set | None = None) -> list:
    """Whole pieces split by empty gaps, and the main diagram grown to its whole structure, each checked by
    _sane_part. frame: keys of the page frame (labelled titles and footers), never inside a part. A labelled unit is
    kept whole: a part holds all of it or none of it."""
    body = [e for e in els if not _frame_el(e, W, H) and e["k"] not in (frame or set())]
    if len(body) < 4:
        return []
    pbb = _bbox([e["r"] for e in body])
    x0, y0 = max(pbb[0], 0), max(pbb[1], 0)            # what shows: the content on the slide
    pbb = (x0, y0, max(1, min(pbb[0] + pbb[2], W) - x0), max(1, min(pbb[1] + pbb[3], H) - y0))
    allk = {e["k"] for e in body}
    el_of = {e["k"]: e for e in body}
    seeds = []
    clusters = _xy_cut(body, W, H)
    if len(clusters) > 1:
        seeds += [({e["k"] for e in c}, "cut") for c in clusters]
    if fam or units:
        fk = {k for u in units for k in u} or {m["k"] for x in fam for m in x["members"]}
        seeds.append((fk, "diagram"))
    parts: list = []
    seen: set = set()
    for ks, why in seeds:
        ks = _close(ks & allk, body, pbb)
        key = frozenset(ks)
        if not ks or key in seen or ks == allk:
            continue
        seen.add(key)
        if frame is not None and any(0 < len(ks & set(u)) < len(set(u) & allk) for u in units):
            continue                                    # it would cut a labelled unit in two
        c = [el_of[k] for k in sorted(ks)]
        if _sane_part(c, body, pbb, by_k, cands, W, H):
            parts.append({"keep": sorted(ks), "why": why})
    return parts


def _slot_anchor(s_: dict, role: str, rot: int, bb, scale: float, grp: int = -1, ordv: int = -1,
                 axis: str = "") -> dict:
    """The anchor of one text slot, its capacity measured at the size the asset gets in the deck's body."""
    r = _anchor_rect(s_, rot)
    size = _clamp(s_["size"] * scale, 10.0, 44.0)
    cap = capacity(r[2] / EMU * scale, r[3] / EMU * scale, size, [q * scale for q in s_["ins"]], s_["geom"])
    return {"anchor_id": str(s_["k"]), "role": role,
            "x": (r[0] - bb[0]) / max(1, bb[2]), "y": (r[1] - bb[1]) / max(1, bb[3]),
            "w": r[2] / max(1, bb[2]), "h": r[3] / max(1, bb[3]), "z": s_["k"],
            "capacity_chars": cap[0], "capacity_lines": cap[1], "min_pt": 10.0,
            "max_pt": round(max(10.0, size), 1), "align": "", "grp": grp, "ord": ordv, "axis": axis}


def _box_anchor(aid: str, role: str, r, bb, z: int, ordv: int = -1) -> dict:
    return {"anchor_id": aid, "role": role, "x": (r[0] - bb[0]) / max(1, bb[2]),
            "y": (r[1] - bb[1]) / max(1, bb[3]), "w": r[2] / max(1, bb[2]), "h": r[3] / max(1, bb[3]),
            "z": z, "capacity_chars": 0, "capacity_lines": 0, "min_pt": 0 if role == "picture" else 10.0,
            "max_pt": 0, "align": "", "grp": -1, "ord": ordv, "axis": ""}


def _merge_touching(rects: list, pad: float) -> list:
    out = [list(r) for r in rects]
    changed = True
    while changed:
        changed = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                if _touch(out[i], out[j], pad):
                    out[i] = list(_bbox([out[i], out[j]]))
                    del out[j]
                    changed = True
                    break
            if changed:
                break
    return [tuple(r) for r in out]


def _analyse_labelled(item: str, meta: dict, lab: dict, st: dict | None, ex: dict) -> dict:
    """analyse() for an item with hand labels: kind, count and re-count range, anchors, units and the series come from
    the labels; detection only measures (boxes, capacities, parts). Brand shapes are left out entirely; decor,
    connectors and icons are structure, not slots; titles, subtitles and footers are the page frame."""
    W, H = ex["W"], ex["H"]
    idk = ex.get("ids") or {}
    role_id = {sh["id"]: sh["role"] for sh in lab["shapes"]}
    brand = {i for i, r in role_id.items() if r == "brand"}
    gone = {e["k"] for e in ex["els"] if e.get("cnv") in brand}
    els = [e for e in ex["els"] if e["k"] not in gone]
    pics = [(p, i) for p, i in zip(ex["pics"], ex.get("pic_ids") or [None] * len(ex["pics"])) if i not in brand]
    frames = [(f, i) for f, i in zip(ex["frames"], ex.get("frame_ids") or [None] * len(ex["frames"]))
              if role_id.get(i) not in ("brand", "decor", "icon", "connector")]
    slots = [s_ for s_ in ((st or {}).get("slots") or []) if s_["k"] not in gone]
    rank = {r: 2 for r in SLOT_ROLE} | {"decor": 1, "connector": 1, "icon": 1, "brand": 0}
    role_k: dict = {}                                   # k -> label role; in a kept group a slot role wins
    for sh in lab["shapes"]:
        k = idk.get(sh["id"])
        if k is None or k in gone or sh["role"] == "brand":
            continue
        if k not in role_k or rank[sh["role"]] > rank[role_k[k]]:
            role_k[k] = sh["role"]
    kind = lab["kind"]
    job = KIND_JOB.get(kind, kind)
    axis = LAYOUT_AXIS.get(lab["layout"], "")
    rects = [e["r"] for e in els] + [p for p, _ in pics] + [f for f, _ in frames]
    bb = _bbox(rects) if rects else (0, 0, W, H)
    # units: the labelled lists of cNvPr ids as element keys, in reading order
    units: list = []
    for u in lab["units"]:
        ks = []
        for i in u:
            k = idk.get(i)
            if k is not None and k not in gone and k not in ks and role_k.get(k) not in FRAME_ROLES:
                ks.append(k)
        units.append(ks)
    seen: dict = {}
    for u in units:
        for k in u:
            seen[k] = seen.get(k, 0) + 1
    units = [[k for k in u if seen[k] == 1] for u in units]     # a shape in every unit is shared structure
    if not units or any(not u for u in units):
        units = []                                      # a unit lost, or one kept group spread over two: none
    unit_of = {k: i for i, u in enumerate(units) for k in u}
    by_k = {s_["k"]: s_ for s_ in slots}
    # the series: one column per slot role every unit has exactly once (numbers, labels, bodies...)
    fam = []
    order = ["number", "label", "kpi_value", "body", "picture"]
    for r in order:
        col = []
        for u in units:
            hits = [by_k[k] for k in u if k in by_k and role_k.get(k) == r]
            if len(hits) != 1:
                col = []
                break
            col.append(hits[0])
        if col:
            fam.append({"orient": axis or "set", "members": col})
    if not fam and units and all(any(k in by_k for k in u) for u in units):
        fam = [{"orient": axis or "set", "members": [by_k[next(k for k in u if k in by_k)] for u in units]}]
    grp_of = {m["k"]: gi for gi, x in enumerate(fam) for m in x["members"]}
    det = _roles([], slots)                             # an unlabelled shape keeps its detected role
    rot_of = {e["k"]: e.get("rot") or 0 for e in ex["els"]}
    bx, by_, bw, bh = _body_box()
    scale = min(bw * EMU / max(1, bb[2]), bh * EMU / max(1, bb[3]), 1.6)
    anchors = []
    roles: dict = {}
    for s_ in slots:
        lr = role_k.get(s_["k"])
        role = det.get(s_["k"], "label") if lr is None else SLOT_ROLE.get(lr)
        if role is None:                                # decor, connector, icon: structure, not a slot
            continue
        if role in ("chart", "table"):
            continue                                    # boxed below
        roles[s_["k"]] = role
        i = unit_of.get(s_["k"], -1)
        anchors.append(_slot_anchor(s_, role, rot_of.get(s_["k"], 0), bb, scale, grp_of.get(s_["k"], -1) if i >= 0
                                    else -1, i, axis if i >= 0 else ""))
    slot_k = {s_["k"] for s_ in slots}
    for e in els:                                       # an empty picture frame drawn as a shape
        if e["k"] not in slot_k and role_k.get(e["k"]) == "picture":
            anchors.append(_box_anchor(str(e["k"]), "picture", e["r"], bb, e["k"], unit_of.get(e["k"], -1)))
    for i, (p, pid) in enumerate(pics):
        if role_id.get(pid) in (None, "picture"):
            anchors.append(_box_anchor(f"pic{i}", "picture", p, bb, -1, i))
    chart_r = [e["r"] for e in els if role_k.get(e["k"]) == "chart"] + [f for f, _ in frames]
    chart = kind in CHART_CATS or bool(chart_r)
    regions = _merge_touching(chart_r, 0.05 * EMU) if chart_r else []
    if chart and not regions:
        regions, _, _ = _chart_regions(dict(ex, els=els, frames=[]), slots, bb)
    for i, g in enumerate(regions):
        anchors.append(_box_anchor("chart" if i == 0 else f"chart{i}", "chart", g, bb, -1))
    for e in els:
        if e["kind"] == "table" or role_k.get(e["k"]) == "table":
            anchors.append(_box_anchor(str(e["k"]), "table", e["r"], bb, e["k"]))
    snap = lambda v, d: round(v / max(1, d) * 200) / 200   # noqa: E731
    shapes = [{"k": e["k"], "g": e["kind"], "box": [snap(e["r"][0] - bb[0], bb[2]), snap(e["r"][1] - bb[1], bb[3]),
                                                     snap(e["r"][2], bb[2]), snap(e["r"][3], bb[3])],
               "fill": e["fill"], "line": e["line"], "text": roles.get(e["k"]) if e["text"] else None, "z": z}
              for z, e in enumerate(els)]
    el_of = {e["k"]: e for e in els}
    unit_boxes = []
    for u in units:
        b = list(_bbox([el_of[k]["r"] for k in u if k in el_of] or [_srect(by_k[k]) for k in u if k in by_k]
                       or [bb]))
        for k in u:                                     # words that run past their box belong to the unit too
            if k in by_k:
                b[3] = max(b[3], _text_bottom(by_k[k]) - b[1])
        unit_boxes.append(tuple(int(v) for v in b))
    lo, hi = lab["count_range"]
    count = lab["count"]
    if hi > lo:
        rc_kind = "ring" if axis == "ring" else "grid" if axis == "grid" else \
            "stack" if kind in ("pyramid", "funnel") and axis == "col" else axis if axis in ("row", "col") else ""
    else:
        rc_kind = ""
    if not rc_kind:
        lo = hi = count
    recipe = {"W": W, "H": H, "bbox": list(bb), "shapes": shapes, "units": [sorted(u) for u in units],
              "family": [[m["k"] for m in x["members"]] for x in fam], "orient": fam[0]["orient"] if fam else axis,
              "pictures": [p for p, _ in pics], "labelled": True}
    frame = {k for k, r in role_k.items() if r in FRAME_ROLES}
    parts = [] if chart else _find_parts(els, W, H, fam, units, {k: v for k, v in by_k.items() if k not in frame},
                                         [], frame)
    ops = {"subset": int(bool(parts)), "scale": json.dumps([round(bb[2] / max(1, bb[3]) * 0.6, 2),
                                                            round(bb[2] / max(1, bb[3]) * 1.7, 2)]),
           "recount_min": lo, "recount_max": hi, "compose": 0, "picture_slots": len(pics), "recount_kind": rc_kind}
    return {"anchors": anchors, "recipe": recipe, "ops": ops, "parts": parts, "units": [sorted(u) for u in units],
            "unit_boxes": unit_boxes, "job": job, "kind": kind, "count": count, "bbox": bb, "els": els,
            "labelled": True, "numbered": lab["numbered"], "icons": lab["icons"]}


def analyse(item: str, meta: dict) -> dict | None:
    """The registry records of one library item: {"slide": asset, "parts": [...], "units": [...], "anchors": {...},
    "recipe": {...}, "ops": {...}}. None when it cannot be read."""
    from .. import library_pick as LP
    st = LP.structure(item)
    ex = _elements(item)
    if ex is None:
        return None
    lab = labels().get(item)
    if lab is not None:
        return _analyse_labelled(item, meta, lab, st, ex)
    W, H = ex["W"], ex["H"]
    slots = st["slots"] if st else []
    series = [s_ for s_ in (st["series"] if st else [])]
    job = JOBS.get(meta.get("category") or "", meta.get("category") or "other")
    rects = [e["r"] for e in ex["els"]] + list(ex["pics"]) + list(ex["frames"])
    bb = _bbox(rects) if rects else (0, 0, W, H)
    chart = job in CHART_CATS or bool(ex["frames"]) or _chartlike(job, slots)
    regions, absorbed, callouts = [], set(), set()
    if chart:
        regions, absorbed, callouts = _chart_regions(ex, slots, bb)
        if not regions:                                 # no drawing found: the old reading, one box over the shapes
            absorbed = {s_["k"] for s_ in slots if not ((s_.get("size") or 14) >= 16 and len(s_.get("text") or "") > 12)}
            regions = [_bbox([e["r"] for e in ex["els"] if not e["text"]] or [bb])]
    free = [s_ for s_ in slots if s_["k"] not in absorbed]
    cands = [] if chart else _candidates(series, free)
    fam = _pick_family(cands, bb, _footprints(free, ex["els"], bb)) if cands else []
    flat = chart or job in ("map", "cover", "quote") or _freeform(free, cands, meta)
    if flat:                                            # a map's region labels, a cover's lines: no series to count
        fam = []
    roles = _roles(fam, free)
    for k in callouts:
        roles[k] = "kpi_value"
    by_k = {s_["k"]: s_ for s_ in free}
    rot_of = {e["k"]: e.get("rot") or 0 for e in ex["els"]}
    # anchors, measured at the size the asset gets in the deck's body
    bx, by_, bw, bh = _body_box()
    scale = min(bw * EMU / max(1, bb[2]), bh * EMU / max(1, bb[3]), 1.6)
    grp_of, ord_of, axis_of = {}, {}, {}
    for gi, x in enumerate(fam):
        for oi, m in enumerate(x["members"]):
            grp_of[m["k"]], ord_of[m["k"]], axis_of[m["k"]] = gi, oi, x["orient"]
    anchors = []

    def box_anchor(aid, role, r, z, ordv=-1):
        anchors.append({"anchor_id": aid, "role": role, "x": (r[0] - bb[0]) / max(1, bb[2]),
                        "y": (r[1] - bb[1]) / max(1, bb[3]), "w": r[2] / max(1, bb[2]), "h": r[3] / max(1, bb[3]),
                        "z": z, "capacity_chars": 0, "capacity_lines": 0, "min_pt": 0 if role == "picture" else 10.0,
                        "max_pt": 0, "align": "", "grp": -1, "ord": ordv, "axis": ""})
    for s_ in free:
        r = _anchor_rect(s_, rot_of.get(s_["k"], 0))
        size = _clamp(s_["size"] * scale, 10.0, 44.0)
        cap = capacity(r[2] / EMU * scale, r[3] / EMU * scale, size, [q * scale for q in s_["ins"]], s_["geom"])
        anchors.append({"anchor_id": str(s_["k"]), "role": roles.get(s_["k"], "label"),
                        "x": (r[0] - bb[0]) / max(1, bb[2]), "y": (r[1] - bb[1]) / max(1, bb[3]),
                        "w": r[2] / max(1, bb[2]), "h": r[3] / max(1, bb[3]), "z": s_["k"],
                        "capacity_chars": cap[0], "capacity_lines": cap[1], "min_pt": 10.0,
                        "max_pt": round(max(10.0, size), 1), "align": "", "grp": grp_of.get(s_["k"], -1),
                        "ord": ord_of.get(s_["k"], -1), "axis": axis_of.get(s_["k"], "")})
    for i, p in enumerate(ex["pics"]):
        box_anchor(f"pic{i}", "picture", p, -1, i)
    for i, g in enumerate(regions):                     # one chart anchor over each real chart
        box_anchor("chart" if i == 0 else f"chart{i}", "chart", g, -1)
    for e in ex["els"]:
        if e["kind"] == "table" or (e["kind"] == "chart" and not chart):
            box_anchor(str(e["k"]), e["kind"], e["r"], e["k"])
    # the normalised recipe: geometry on a fine grid, text as role tokens, colours as theme slots
    snap = lambda v, d: round(v / max(1, d) * 200) / 200   # noqa: E731
    shapes = [{"k": e["k"], "g": e["kind"], "box": [snap(e["r"][0] - bb[0], bb[2]), snap(e["r"][1] - bb[1], bb[3]),
                                                     snap(e["r"][2], bb[2]), snap(e["r"][3], bb[3])],
               "fill": e["fill"], "line": e["line"], "text": roles.get(e["k"]) if e["text"] else None, "z": z}
              for z, e in enumerate(ex["els"])]
    units, unit_boxes = _build_units(fam, free, ex["els"], bb, W, H) if fam else ([], [])
    rc_min, rc_max, rc_kind = _recount(fam, job, st or {})
    if fam and not rc_min <= len(fam[0]["members"]) <= max(rc_max, rc_min):
        rc_min, rc_max, rc_kind = 0, 0, ""              # a count outside its own range: not re-counted
    recipe = {"W": W, "H": H, "bbox": list(bb), "shapes": shapes, "units": units,
              "family": [[m["k"] for m in x["members"]] for x in fam], "orient": fam[0]["orient"] if fam else "",
              "pictures": ex["pics"]}
    # parts: whole pieces split by empty gaps, and the main diagram grown to its whole structure
    parts = [] if chart else _find_parts(ex["els"], W, H, fam, units, by_k, cands)
    if chart and len(regions) >= 2:
        ar = sorted(_area(g) for g in regions)
        n_flat = len(regions) if ar[0] >= 0.66 * ar[-1] else 0
    else:
        n_flat = 0
    ops = {"subset": int(bool(parts)), "scale": json.dumps([round(bb[2] / max(1, bb[3]) * 0.6, 2),
                                                            round(bb[2] / max(1, bb[3]) * 1.7, 2)]),
           "recount_min": rc_min, "recount_max": rc_max, "compose": 0, "picture_slots": len(ex["pics"]),
           "recount_kind": rc_kind}
    count = len(fam[0]["members"]) if fam else (n_flat if flat else SG_count(meta))
    return {"anchors": anchors, "recipe": recipe, "ops": ops, "parts": parts, "units": units,
            "unit_boxes": unit_boxes, "job": job, "count": count, "bbox": bb, "els": ex["els"]}


def _area(r) -> float:
    return max(0.0, r[2]) * max(0.0, r[3])


def _inter(a, b) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _sane_part(c: list, els: list, bb, by_k: dict, cands: list | None = None, W: int | None = None,
               H: int | None = None) -> bool:
    """A part is a coherent piece a slide could use on its own: words and drawing together, a real share of the
    asset but not nearly all of it, no shape of the rest cut by its box, no repeated series sliced, on the slide,
    and not a band, an axis, a label strip or one small label."""
    if len(c) < 3 or len(c) >= 0.9 * len(els):
        return False
    texts = [e for e in c if e["text"]]
    if len(texts) < 2 or len(texts) == len(c):
        return False
    pr = _bbox([e["r"] for e in c])
    if _area(pr) < 0.12 * _area(bb) or _area(pr) > 0.6 * _area(bb):
        return False
    if pr[3] < 0.25 * bb[3] or pr[2] < 0.25 * bb[2]:   # a band, a strip or one row of a list
        return False
    if not 0.2 <= pr[2] / max(1, pr[3]) <= 5.0:
        return False
    if W and H and (pr[0] < -0.01 * W or pr[1] < -0.01 * H or pr[0] + pr[2] > 1.01 * W or pr[1] + pr[3] > 1.01 * H):
        return False                                    # runs off the slide: an ornament at the edge
    keys = {e["k"] for e in c}
    for e in els:                                       # a shape of the rest that the part's box cuts or covers
        if e["k"] in keys or _area(e["r"]) > 0.85 * _area(bb) or \
                (_area(e["r"]) > 0.5 * _area(bb) and e["kind"] in ("rect", "roundRect", "snip2SameRect")):
            continue                                    # the backdrop behind it all
        if _area(e["r"]) <= 0:
            if _touch(e["r"], pr, 0):
                return False
            continue
        if _inter(e["r"], pr) / _area(e["r"]) > 0.02:
            return False
    for x in cands or []:                               # a row, column, grid or ring cut in two
        if x["orient"] == "set":                        # a loose set may well span two pieces
            continue
        ks = [m["k"] for m in x["members"]]
        inside = sum(1 for k in ks if k in keys)
        if len(ks) >= 3 and 0 < inside < len(ks):
            return False
    rooms = [by_k[e["k"]]["w"] * by_k[e["k"]]["h"] / EMU ** 2 for e in texts if e["k"] in by_k]
    drawn = sum(_area(e["r"]) for e in c if not e["text"])
    if rooms and max(rooms) < 0.35 and all((by_k[e["k"]].get("lines") or 1) <= 1 for e in texts if e["k"] in by_k) \
            and drawn < 0.4 * _area(pr):               # only short one-line labels: an axis or a legend strip
        return False
    return True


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
            if old.get("algo") not in (None, I.ALGO) or old.get("schema") not in (None, str(SCHEMA_VERSION)) or \
                    (old.get("schema") is not None and old.get("labels", "") != label_sha()):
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
            con.execute("INSERT OR REPLACE INTO meta VALUES ('labels', ?)", (label_sha(),))
            con.execute("INSERT OR REPLACE INTO meta VALUES ('embed_model', 'hashed-bow-512 + dhash/colour/ink')")
            con.execute("INSERT OR REPLACE INTO meta VALUES ('built', ?)", (str(time.time()),))
            con.commit()
            _write_lookup(con)
            _key_path().write_text(json.dumps(_build_key()))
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
    lab = labels().get(item)
    if lab is not None and not lab["usable"]:
        return                                          # labelled unusable (blank, a cover, mostly a picture): not filed
    lic = {"built-in": "think-cell, meshpool only (NOTICE.md)", "house": "house kit, meshpool",
           "online": "online library skeleton, no original text, pictures or colours"}.get(
        meta.get("origin") or "", "user library, this user only")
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
    if a is not None and a.get("labelled"):
        job = a["job"]
    data = "data" if meta.get("category") in ("chart", "table") or job in ("chart", "table", "gantt") else "nodata"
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
    bb = a["bbox"]
    if level == "part" and (bb[0] < -0.02 * a["recipe"]["W"] or bb[1] < -0.02 * a["recipe"]["H"] or
                            bb[0] + bb[2] > 1.02 * a["recipe"]["W"] or bb[1] + bb[3] > 1.02 * a["recipe"]["H"]):
        base["quality"] = min(base["quality"], 1.0)     # a piece that runs off its slide: an edge ornament, not used
    from .. import slide_index as SI
    dens = SI._density(meta.get("text_sample"), max(1, n or meta.get("n_nodes") or 1))
    bb = a["bbox"]
    aspect = SG.aspect_band(bb[2] / max(1, bb[3]))
    slots = sorted({x["role"] for x in a["anchors"]} & {"number", "icon", "picture", "kpi_value"})
    slots = ["number" if s_ == "kpi_value" else s_ for s_ in slots]
    if a.get("labelled"):                               # the labels say whether each unit carries a number or icon
        slots = sorted(set(slots) | ({"number"} if a.get("numbered") else set()) | ({"icon"} if a.get("icons")
                                                                                    else set()))
    rmin, rmax = a["ops"]["recount_min"], a["ops"]["recount_max"]
    scope = "full" if level == "slide" else "part"
    sigs = [SG.make(job, n, dens, visual, data, scope, slots, aspect)]
    if a.get("labelled") and a.get("kind") and a["kind"] != job:   # a funnel is filed as a pyramid and as a funnel
        sigs.append(SG.make(a["kind"], n, dens, visual, data, scope, slots, aspect))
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
        geom = sorted((els[k]["kind"], round((els[k]["r"][0] - pb[0]) / max(1, pb[2]) * 100),
                       round((els[k]["r"][1] - pb[1]) / max(1, pb[3]) * 100), round(els[k]["r"][2] / max(1, pb[2]) * 100),
                       round(els[k]["r"][3] / max(1, pb[3]) * 100)) for k in keep if k in els)
        prow = dict(base, content_id=pid, struct_id=I.canon_id({"geom": geom}), level="part",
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
        ub = a["unit_boxes"][i] if i < len(a.get("unit_boxes") or []) else _bbox(rects)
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
    best_geom: dict = {}
    kept_hash: list = []
    recipes = {}
    for sid, blob in con.execute("SELECT struct_id, recipe_blob FROM recipes"):
        try:
            rec = json.loads(blob)
            recipes[sid] = I.canon_id(sorted([sh.get("g"), sh.get("box")] for sh in rec.get("shapes") or []))
        except (ValueError, TypeError):
            continue
    for r in rows:
        if r["struct_id"] and r["struct_id"] in best_struct:
            con.execute("UPDATE assets SET dup_of = ? WHERE content_id = ?", (best_struct[r["struct_id"]], r["content_id"]))
            continue
        if r["struct_id"]:
            best_struct[r["struct_id"]] = r["content_id"]
        g = recipes.get(r["struct_id"]) if r["level"] == "slide" else None
        if g:                                           # the same shapes in the same places, other words or colours
            if g in best_geom:
                con.execute("UPDATE assets SET dup_of = ? WHERE content_id = ?", (best_geom[g], r["content_id"]))
                continue
            best_geom[g] = r["content_id"]
        if r["level"] == "slide" and r["phash"]:
            h = int(r["phash"], 16)
            twin = next((c for c, hh in kept_hash if bin(h ^ hh).count("1") <= PHASH_DUP), None)
            if twin:
                con.execute("UPDATE assets SET dup_of = ? WHERE content_id = ?", (twin, r["content_id"]))
                continue
            kept_hash.append((r["content_id"], h))
    # the parts and units cut from a duplicate are duplicates too
    con.execute("UPDATE assets SET dup_of = parent WHERE dup_of IS NULL AND parent IN "
                "(SELECT content_id FROM assets WHERE dup_of IS NOT NULL)")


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
    tmp = p.with_name(f"{p.stem}.{os.getpid()}.{threading.get_ident()}.tmp")   # two processes building at once
    tmp.write_bytes(data)                                                      # each write their own
    os.replace(tmp, p)


# ------------------------------------------------------------------ reading
_BG: dict = {"thread": None}


def ready() -> bool:
    """The registry is built and current; never starts a build (a part of a slide only uses one already there)."""
    if not on():
        return False
    built = (root() / "lookup.msgpack").exists() or (root() / "lookup.json").exists()
    return built and _key_current()


def ensure(wait: bool = False) -> bool:
    """True when the registry is ready. A missing registry is built on first use: in the background by default, so
    the deck that asks is drawn without it (about a minute for the built-in library) and later decks use it;
    wait=True builds it here (the skill's scripts, the benchmark). False when it is off or not built yet."""
    if not on():
        return False
    built = (root() / "lookup.msgpack").exists() or (root() / "lookup.json").exists()
    if built and _key_current():
        return True

    def _run(here: bool = True) -> None:
        try:
            if here:
                build()
            else:                                          # never slides read in a second thread: apart.py says why
                register_paths()                           # first: a deck may ask as soon as the registry is written
                apart.run("from engines.forge.assets import registry as RG\nRG.build()\n")
        except Exception as e:                          # noqa: BLE001 - the engine draws natively without it
            log.warning("asset registry could not be built: %s", e)

    if wait or os.environ.get("MH_ASSET_REGISTRY_SYNC") == "1":
        _run()
        return (root() / "lookup.msgpack").exists() or (root() / "lookup.json").exists()
    with _LOCK:
        t = _BG["thread"]
        if t is None or not t.is_alive():
            t = threading.Thread(target=_run, args=(False,), name="asset-registry-build", daemon=True)
            _BG["thread"] = t
            t.start()
            log.info("asset registry: build started in the background (%s)",
                     "new labels or schema; the old registry serves meanwhile" if built else "first build")
    return built                                        # a stale registry still serves while it is rebuilt


def _key_path() -> Path:
    return root() / "build_key.json"


def _build_key() -> dict:
    """What a built registry depends on beyond the library files: the schema and the hand labels."""
    return {"schema": SCHEMA_VERSION, "labels": label_sha()}


def _key_current() -> bool:
    try:
        return json.loads(_key_path().read_text()) == _build_key()
    except (OSError, ValueError):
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
        # 0.0.49: the "same structure, other slots or aspect" step is a keyed lookup on the six-field prefix, not a
        # scan of every signature in the table
        by_prefix: dict = {}
        for k in table:
            by_prefix.setdefault(SG.prefix(k), []).append(k)
        mat_ids, mat = [], None
        try:
            import numpy as np
            mat_ids = [k for k in vecs if k in assets and not assets[k].get("dup_of") and assets[k]["level"] != "unit"]
            mat = np.array([json.loads(vecs[k]) for k in mat_ids], dtype="float32") if mat_ids else None
        except ImportError:
            mat = None
        _MEM.clear()
        _MEM.update({"mtime": mt, "sig": table, "assets": assets, "anchors": anchors, "ops": ops, "by_job": by_job,
                     "by_prefix": by_prefix, "vec_ids": mat_ids, "vec": mat})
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
        base = SG.prefix(sig)                           # the same structure, other slots or aspect: one keyed hit
        prefix = m.get("by_prefix")
        keys = prefix.get(base, []) if prefix is not None else [k for k in m["sig"] if k.startswith(base + "|")]
        for k in keys:
            if k == sig or k == base:
                continue
            for aid in m["sig"].get(k, []):
                if m["assets"].get(aid, {}).get("level") == "slide":
                    add(aid, 1, "whole", f"same structure and count ({k.split('|')[6]} slots)")
    if 2 in steps and q["count"]:
        # least change first (the skill's adaptation order): the nearest count re-counts the fewest units, so a 4 step
        # slide takes a 5 step layout before an 8 step one; the registry's own rank breaks ties (the list is sorted)
        near = sorted(m["by_job"].get((q["job"], "slide"), []),
                      key=lambda x: abs((m["assets"][x].get("count") or 0) - q["count"]))
        for aid in near:
            a = m["assets"][aid]
            lo, hi = _range(a)
            if a["count"] != q["count"] and lo <= q["count"] <= hi and (a["visual"] == q["visual"] or q["visual"] in
                                                                        ("", "plain") or a["visual"] == "plain"):
                add(aid, 2, "recount", f"{a['count']} units re-counted to {q['count']} ({lo} to {hi} safe)")
        for aid in near:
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
