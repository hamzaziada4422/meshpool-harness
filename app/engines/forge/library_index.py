"""The slide library's shape index: which templates can carry which structure, looked up by key (0.0.33).

The picker used to find a template for a slide by category and title words, then measure each candidate. That missed
most of the library: a five-step wheel is filed as a "shape" with no word "cycle" in its title, and every
item outside the searched categories was never tried. This module reads every item's structure once (its series of
text slots in a row, a column, a grid or a ring, and how many members each holds) and files it under keys such as

    ring|5      a round diagram of five places for words
    row|4       four slots side by side
    col|3       three slots stacked
    grid|4      a 2x2 grid

so `candidates("cycle", 5)` answers in a dictionary lookup, from every library the setup has (the user's own, a
shared one, the built-in one: `kb.roots()`), whatever their categories or titles say.

The index is cached in the library cache folder (kb.cache_dir()) under a signature of each library's catalogue
(path, size, modification time), so adding or editing a library rebuilds it on the next deck; nothing here is tied
to one machine, user or library. MH_LIBRARY_INDEX=0 turns it off (the picker then searches by category only).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

from . import kb

VERSION = 1
# a slide kind -> the structures that can show it, best first
# (text and agenda slides already search every text layout; a funnel or pyramid needs its tapering shape, which
# a column of slots does not prove, so those stay with the category search)
# 0.0.34: every kind asks the index, so a slide is offered every template in every library (think-cell, shape
# diagrams, the user's own) whose structure holds it, not only those whose category or title names the kind
SHAPES = {"cycle": ("ring",), "agenda": ("col",), "summary": ("col", "row"), "next_steps": ("row", "col"),
          "figures": ("row", "grid", "col"), "text": ("row", "col", "grid")}   # a cycle asks for rings only (a
# row of slots is a process, not a loop); process, timeline and matrix keep the category search, so a roadmap
# keeps its native band unless a timeline template is named one     # not a venn, pyramid or funnel: a ring or column of slots does not
                                                # prove overlap or a taper, so those keep the category search
# 0 keeps the old 40 candidates per slide from the shape index instead of every template in every library
CAP = 40 if os.environ.get("MH_LIBRARY_ALL", "1") == "0" else 100000
_LOCK = threading.Lock()
_MEM: dict = {}


def on() -> bool:
    return os.environ.get("MH_LIBRARY_INDEX", "1") != "0" and kb.available()


def _signature() -> str:
    """A digest of every library's catalogue files: a new item, a relabel or another library changes it."""
    h = hashlib.sha256(f"v{VERSION}|{os.environ.get('MH_LIBRARY_UNGROUP', '1')}".encode())
    for origin, r in kb.roots():
        h.update(f"|{origin}|{r}".encode())
        for p in sorted(Path(r).rglob("*.json"))[:64] + sorted(Path(r).rglob("*.db"))[:8]:
            try:
                st = p.stat()
            except OSError:
                continue
            h.update(f"|{p.name}|{st.st_size}|{st.st_mtime_ns}".encode())
    return h.hexdigest()[:24]


def keys_of(st: dict | None) -> list[str]:
    """The keys a structure (library_pick.structure) is filed under: one per series, "<orient>|<members>"."""
    out = []
    for s in (st or {}).get("series") or []:
        o, n = s.get("orient"), len(s.get("members") or [])
        if o and n >= 2:
            k = f"{o}|{n}"
            if k not in out:
                out.append(k)
    return out


HUGE = 15 * 1024 * 1024         # a slide's own XML: a hand-drawn picture of 22 to 30 MB, never one to put text in


def _huge(item_id: str) -> bool:
    """A slide whose drawing alone is larger than HUGE. Three of the library's took 250 to 800 MB each to read, and
    none could be used: the index was a process of 1.7 GB on every new computer."""
    import zipfile
    from . import component as CP
    try:
        with zipfile.ZipFile(CP._path(item_id)) as z:
            return any(i.file_size > HUGE for i in z.infolist() if i.filename.startswith("ppt/slides/slide"))
    except Exception:                                      # noqa: BLE001 - missing or damaged: structure() says so
        return False


def build(progress=None) -> dict:
    """Read every full-slide item of every library and file it by structure."""
    from . import library_pick as LP
    by: dict[str, list[str]] = {}
    items: dict[str, dict] = {}
    rows = kb.search(scope="full_slide", limit=1_000_000)
    held = set(LP._STRUCT)                                         # what a deck being built has in use stays
    for i, it in enumerate(rows):
        iid = it["id"]
        if it.get("usable") == 0 or _huge(iid):
            continue
        ks = keys_of(LP.structure(iid))
        for k in [k for k in LP._STRUCT if k not in held]:         # each holds its whole slide file
            del LP._STRUCT[k]
        if not ks:
            continue
        items[iid] = {"cat": it.get("category"), "quality": it.get("quality"), "keys": ks}
        for k in ks:
            by.setdefault(k, []).append(iid)
        if progress and i % 50 == 0:
            progress(i, len(rows))
    return {"version": VERSION, "by": by, "items": items}


def _path(sig: str) -> Path:
    return kb.cache_dir() / f"library-index-{sig}.json"


def _saved(sig: str) -> dict | None:
    """The index in the cache file, or None when there is none that can be used."""
    try:
        got = json.loads(_path(sig).read_text())
        return got if got.get("version") == VERSION else None
    except (OSError, ValueError):
        return None


def index() -> dict:
    """The index for the libraries this setup has: from memory, else the cache file, else built (and cached)."""
    if not on():
        return {"by": {}, "items": {}}
    sig = _signature()
    with _LOCK:
        got = _MEM.get(sig)
        if got is not None:
            return got
        got = _saved(sig)
        if got is None:
            got, p = build(), _path(sig)
            try:
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = p.with_suffix(".tmp")
                tmp.write_text(json.dumps(got))
                tmp.replace(p)
                for old in p.parent.glob("library-index-*.json"):   # an older signature's file is stale
                    if old != p:
                        old.unlink(missing_ok=True)
            except OSError:
                pass                                       # a read-only cache folder: kept in memory only
        _MEM.clear()
        _MEM[sig] = got
        return got


def warm() -> threading.Thread | None:
    """Read the libraries in the background, when they were not read before: a build calls this as it starts, so the index
    is ready by the time the first slide is drawn. On a new computer that first draw waited 46 s for it (0.0.52)."""
    try:
        if not on() or _signature() in _MEM:
            return None
    except Exception as e:                                 # noqa: BLE001 - the draw asks again and says what is wrong
        kb.log.info("slide library index not read ahead: %s", e)
        return None

    def run():
        from . import apart
        try:
            with _LOCK:                                    # a deck that asks meanwhile waits here for the same file
                sig = _signature()
                got = _saved(sig)
                if got is None:
                    apart.run("from engines.forge import library_index as LI\nLI.index()\n")
                    sig = _signature()                     # a download may have ended meanwhile
                    got = _saved(sig)
                if got is not None:                        # else the deck reads the slides itself, in its own thread
                    _MEM.clear()
                    _MEM[sig] = got
        except Exception as e:                             # noqa: BLE001
            kb.log.info("slide library index not read ahead: %s", e)
    t = threading.Thread(target=run, daemon=True, name="library-index")
    t.start()
    return t


def candidates(kind: str, n: int) -> list[str]:
    """Items that can carry a slide of this kind with n members, in the order of SHAPES (ring before row for a cycle),
    each once."""
    by = index().get("by") or {}
    out, seen = [], set()
    for o in SHAPES.get(kind, ()):
        for iid in by.get(f"{o}|{n}", []):
            if iid not in seen:
                seen.add(iid)
                out.append(iid)
    return out[:CAP]


# a slide type (company_skill keys) -> the structures to search for it, for the skill and the slide_layouts tool. Wider
# than SHAPES: a search only lists templates; the picker still measures any it draws against the native slide.
SEARCH = {"cycle": ("ring", "row"), "process": ("row", "col"), "timeline": ("row",), "agenda": ("col",),
          "exec_summary": ("col",), "two_column": ("row",), "kpi": ("row", "grid"), "matrix": ("grid",),
          "funnel": ("col",), "pyramid": ("col",), "text": ("col", "row"), "venn": ("ring",), "cards": ("row", "grid")}


def search(kind: str, n: int, limit: int = 8) -> list[dict]:
    """Templates that hold a slide of this kind with n parts: [{"id", "key", "category", "quality"}], best quality
    first, each once. One dictionary lookup per structure; nothing is measured here."""
    ix = index()
    by, items = ix.get("by") or {}, ix.get("items") or {}
    try:
        from .company_skill import SLIDE_TYPES
        cats = set((SLIDE_TYPES.get(kind) or {}).get("cats") or [])
    except Exception:                                  # noqa: BLE001
        cats = set()
    out, seen = [], set()
    for rank, o in enumerate(SEARCH.get(kind, ("row", "col"))):
        k = f"{o}|{int(n)}"
        for iid in by.get(k, []):
            if iid in seen:
                continue
            seen.add(iid)
            it = items.get(iid) or {}
            out.append({"id": iid, "key": k, "category": it.get("cat"), "quality": it.get("quality") or 0,
                        "_r": (rank, it.get("cat") not in cats, -(it.get("quality") or 0))})
    out.sort(key=lambda r: r["_r"])                    # the first structure, then its own category, then quality
    for r in out:
        r.pop("_r", None)
    return out[:limit]


def main(argv=None) -> int:
    """python -m engines.forge.library_index [kind n]: rebuild the index, or list the candidates for a kind and size."""
    import sys
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 2:
        for iid in candidates(args[0], int(args[1])):
            print(iid)
        return 0
    with _LOCK:
        _MEM.clear()
    got = build(progress=lambda i, t: print(f"{i}/{t}", file=sys.stderr))
    _path(_signature()).parent.mkdir(parents=True, exist_ok=True)
    _path(_signature()).write_text(json.dumps(got))
    print(json.dumps({k: len(v) for k, v in sorted(got["by"].items())}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
