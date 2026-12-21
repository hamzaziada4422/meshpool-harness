"""The slide hash table (Hamza, 9 Dec 2026): the same keyed lookup as the icon index, richer because slides carry more.
key = job | item count | density | visual | data slot, e.g. "cycle|4|light|loop|nodata". Built from labels.sqlite (rule and vision
labels) and the ingest record of any library; lookup() returns the item ids best first (golden, quality, style rank) so that a
contact sheet is only needed to break ties. build() writes <library>/library/slide_index.json."""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

JOBS = {"cycle": "cycle", "process_flow": "process", "timeline_roadmap": "timeline", "matrix_framework": "matrix",
        "pyramid_funnel": "pyramid", "venn_overlap": "venn", "text_layout": "text", "agenda_toc": "agenda", "chart": "chart",
        "table": "table"}
VISUALS = (("map", r"\bmaps?\b|globe"), ("arrows", r"arrow"), ("icons", r"icon|infographic"), ("loop", r"cycl|circ|loop|flywheel"),
           ("chevrons", r"chevron|process|phase|step"), ("bars", r"bar|balance|bridge|waterfall"), ("shapes", r"shape|cog|hexagon|octog|spider"),
           ("venn", r"venn|overlap"), ("quote", r"quote|bubble"))


def _count(sub: str, n_nodes: int) -> int:
    m = re.search(r"(\d+)$", sub or "")
    return int(m.group(1)) if m else 0


def _density(sample: str, n: int) -> str:
    per = len(sample or "") / max(n, 1)
    return "empty" if per < 8 else "light" if per < 25 else "medium" if per < 60 else "dense"


def key_of(row: dict) -> str:
    job = JOBS.get(row.get("category") or "", row.get("category") or "other")
    blob = " ".join(str(row.get(k) or "") for k in ("title", "descr", "subcategory")).lower()
    visual = next((v for v, rx in VISUALS if re.search(rx, blob)), "plain")
    data = "data" if row.get("category") in ("chart", "table") else "nodata"
    scope = "part" if row.get("scope") == "partial_slide" else "full"
    return f"{job}|{_count(row.get('subcategory'), row.get('n_nodes') or 0)}|{_density(row.get('text_sample'), row.get('n_nodes') or 1)}|{visual}|{data}|{scope}"


def build(lib_root: str | Path) -> dict:
    db = Path(lib_root) / "library" / "labels.sqlite"
    if not db.exists():
        return {}
    con = sqlite3.connect(str(db))
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT i.id, COALESCE(l.category, i.category) category, COALESCE(l.subcategory, i.subcategory) subcategory, "
                       "l.descr, l.quality, l.usable, i.scope, i.title, i.text_sample, i.n_nodes, i.presets, g.rank golden FROM ingested i "
                       "LEFT JOIN labels l ON l.id = i.id LEFT JOIN golden g ON g.id = i.id").fetchall()
    idx: dict = {}
    for r in rows:
        r = dict(r)
        if r.get("usable") == 0:
            continue
        idx.setdefault(key_of(r), []).append((r["golden"] is None, -(r.get("quality") or 0), r["id"]))
    out = {k: [x[2] for x in sorted(v)] for k, v in sorted(idx.items())}
    (Path(lib_root) / "library" / "slide_index.json").write_text(json.dumps(out, indent=1))
    return out


_BUCKETS: dict = {}                    # library path -> (index mtime, {(job, data): [(key fields, ids)]})


def _buckets(lib_root: str | Path) -> dict:
    """The index read once per library and kept in memory, bucketed by (job, data slot): a lookup is one dict hit on
    its bucket instead of a re-read of the file and a scan of every key (0.0.49). Re-read when the file changes."""
    p = Path(lib_root) / "library" / "slide_index.json"
    try:
        mt = p.stat().st_mtime_ns if p.exists() else None
    except OSError:
        mt = None
    hit = _BUCKETS.get(str(p))
    if hit is not None and mt is not None and hit[0] == mt:
        return hit[1]
    try:
        idx = json.loads(p.read_text()) if p.exists() else build(lib_root)
    except (OSError, ValueError):      # a read-only library (the shipped one) is never written: its index ships with it
        idx = {}
    out: dict = {}
    for k, ids in idx.items():
        f = k.split("|")
        if len(f) != 6:
            continue
        out.setdefault((f[0], f[4]), []).append((f, ids))
    if mt is None:
        try:
            mt = p.stat().st_mtime_ns
        except OSError:
            mt = None
    if mt is not None:
        _BUCKETS[str(p)] = (mt, out)
    return out


def lookup(lib_root: str | Path, job: str, count: int = 0, density: str = "", visual: str = "", data: str = "nodata",
           part: bool = False) -> list[str]:
    """Item ids for a page's job, best first. Exact count first, then the nearest count; density and visual narrow it when given.
    part=True puts the reusable shape groups (a component of a slide) before whole slides: the visual goes in part of a page."""
    scored = []
    for (j, n, d, v, dt, sc), ids in _buckets(lib_root).get((job, data), []):
        if not n.isdigit():
            continue
        s = (0 if (sc == "part") == part else 1, abs(int(n) - count) if count and int(n) else 3,
             0 if not density or d == density else 1, 0 if not visual or v == visual else 1)
        scored += [(s, i, x) for i, x in enumerate(ids)]
    return [x for _, _, x in sorted(scored)]
