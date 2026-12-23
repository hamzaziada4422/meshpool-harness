"""A built-in layout made to fit the slide: its parts re-counted, its cards grown to the body, or only the part of the
page that repeats.

A layout from the library that ships with meshpool was used only when it had exactly the slide's number of parts and the
body's own proportions, so a good row of four cards was never offered to a slide of five, nor to a page taller than the
row. client_pages.py already did this for the pages a client gives us; here the built-in layouts get the same, with
stricter limits: a client's page is their house style, a built-in one has to earn its place (libcheck.py).

The plan ({"units", "kind", "n", "box_aspect", "keep", "fill"}) goes into the slide as "adapt"; component._place carries
it out with the same assets/adapt.py that measured it here, so what was measured is what is drawn.
"""
from __future__ import annotations

import re

from meshpool_harness.core.swallowed import swallowed

EMU = 914400
SPREAD = 2                      # parts a layout gives up or gains when its label names no range of its own
WIDE_TEXT = 0.55                # a rail or band spans more of the row than this; a card does not


def span_of(lab: dict | None, m: int) -> tuple[int, int]:
    """The numbers of parts a layout of m parts takes: its label's range, never further than half or double."""
    lo, hi = ((lab or {}).get("count_range") or [m, m])[:2]
    if not lo or not hi or not lo <= m <= hi:
        lo, hi = m, m
    return max(2, (m + 1) // 2, min(lo, m - SPREAD)), min(2 * m, max(hi, m + SPREAD))


def _even(vals: list) -> bool:
    gaps = [b - a for a, b in zip(vals, vals[1:])]
    return bool(gaps) and min(gaps) > 0 and min(gaps) >= 0.7 * max(gaps)


def parts_of(item: str, count: int = 0) -> tuple[list, str]:
    """(units, "row" | "col"): the shapes of each repeated part of a layout, in order; ([], "") when the parts are not
    alike or not one even row or column. count: the parts its label names, tried first."""
    from . import library_pick as LP
    from .assets import adapt as AD
    st = LP.structure(item) or {}
    rects = AD.rects_of(item)
    slots = {s["k"] for s in st.get("slots") or []}
    sers = [s for s in st.get("series") or [] if s["orient"] in ("row", "col") and len(s["members"]) >= 2]
    sers.sort(key=lambda s: (len(s["members"]) != count, -len(s["members"]), -sum(m["w"] * m["h"] for m in s["members"])))
    for s in sers[:6]:
        ax = 0 if s["orient"] == "row" else 1
        mid = [(m["x"] + m["w"] / 2, m["y"] + m["h"] / 2)[ax] for m in s["members"]]
        if not _even(mid):
            continue
        pitch = (mid[-1] - mid[0]) / (len(mid) - 1)
        units: list = [[] for _ in mid]
        for k, r in rects.items():
            size, c = r[2 + ax], r[ax] + r[2 + ax] / 2
            i = min(range(len(mid)), key=lambda j: abs(mid[j] - c))
            if size <= 1.4 * pitch and abs(mid[i] - c) <= 0.75 * pitch:    # else a rail across the parts, or a side note
                units[i].append(k)
        words = [len(slots & set(u)) for u in units]
        shapes = [len(u) for u in units]
        if min(words) >= 1 and max(words) == min(words) and max(shapes) - min(shapes) <= 2:
            return units, s["orient"]
    return [], ""


def _keep(item: str, units: list, orient: str) -> list | None:
    """The shapes of the part of the page that repeats, when words beside it (a side note, a legend) belong to none of its
    parts; None when the whole page is the row."""
    from . import library_pick as LP
    from .assets import adapt as AD
    rects = AD.rects_of(item)
    inside = {k for u in units for k in u}
    loose = [s["k"] for s in (LP.structure(item) or {}).get("slots") or [] if s["k"] not in inside]
    if not loose:
        return None
    ax = 0 if orient == "row" else 1
    x0, y0, w, h = AD._bb([rects[k] for k in inside])
    keep = set(inside)
    for k, r in rects.items():
        if k in inside or k in loose:
            continue
        cx, cy = r[0] + r[2] / 2, r[1] + r[3] / 2
        if r[2 + ax] >= WIDE_TEXT * (w, h)[ax] and x0 <= cx <= x0 + w and y0 <= cy <= y0 + h:
            keep.add(k)                                    # a rail behind the parts stays
    return sorted(keep)


def refused(it: dict | None) -> bool:
    """A layout the library's own record turns down: marked unusable, or of quality 2 or lower. The sketch and the picker
    read this one rule: the sketch used to fill its list with layouts the picker then refused."""
    return not it or it.get("usable") == 0 or (it.get("quality") is not None and it["quality"] <= 2)


_FITS: dict = {}


def fitted(item: str, kind: str, units: list, box: tuple, lab: dict | None = None) -> tuple | None:
    """(fit, adapt or None) of a layout for these units in this box: as it is drawn when it holds exactly these parts and
    fills the body, else re-counted and grown (adapted). Remembered: every layout a slide turns down is asked for again
    when the next one is chosen."""
    from . import library_pick as LP
    from .component import _path, lib_floor
    p = _path(item)
    if p is None:                                          # not a file to adapt: as it is drawn, or not at all
        f = LP.fit(item, units, box, kind == "matrix")
        return (f, None) if f else None
    key = (str(p), p.stat().st_mtime_ns, kind, tuple((u.get("head"), u.get("value"), u.get("body")) for u in units), tuple(round(v, 3) for v in box),
           lib_floor())
    if key not in _FITS:
        if len(_FITS) > 20000:
            _FITS.clear()
        f = LP.fit(item, units, box, kind == "matrix")
        _FITS[key] = (f, None) if f else adapted(item, kind, units, box, lab)
    return _FITS[key]


def adapted(item: str, kind: str, units: list, box: tuple, lab: dict | None = None) -> tuple | None:
    """(fit, adapt) of a built-in layout re-counted and spread over the box for these units, or None."""
    from . import library_pick as LP
    from .assets import adapt as AD
    if kind in ("matrix", "venn", "cycle", "pyramid"):
        return None                                        # their parts carry a place: quadrants, circles, levels
    try:
        got, orient = parts_of(item, int((lab or {}).get("count") or 0))
        n = len(units)
        if not got:
            return None
        lo, hi = span_of(lab, len(got))
        if not lo <= n <= hi:
            return None
        if kind == "funnel":                               # its bands narrow from the first to the last: levels
            if orient != "col":
                return None
            orient = "stack"
        adapt = {"units": got, "kind": orient, "n": n, "box_aspect": round(box[2] / max(0.1, box[3]), 3),
                 "keep": _keep(item, got, orient), "fill": True}
        pl = AD.plan(AD.rects_of(item), got, orient, n, adapt["box_aspect"], adapt["keep"], fill=True)
        st = AD.to_structure(LP.structure(item), pl) if pl else None
        f = LP.fit(item, units, box, False, st=st) if st else None
    except Exception as e:                                 # noqa: BLE001 - one unreadable layout: the next
        swallowed(e, "forge.library_fit.adapted")
        return None
    return (f, adapt) if f else None


_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def _at(text: str) -> tuple[str, float] | None:
    """(what the date counts in, where it stands): "Q2 2027" -> ("month", ...), "Month 9" -> ("count", 9)."""
    t = str(text or "").lower()
    y = re.search(r"\b(?:19|20)\d{2}\b", t)
    q, h = re.search(r"\bq([1-4])\b", t), re.search(r"\bh([12])\b", t)
    mon = re.search(r"\b(" + "|".join(_MONTHS) + r")[a-z]*\b", t)
    d = re.match(r"\s*(\d{1,2})\b", t)
    if mon or q or h or y:
        m = _MONTHS.index(mon[1]) if mon else (int(q[1]) - 1) * 3 if q else (int(h[1]) - 1) * 6 if h else 0
        return "month", (int(y[0]) * 12 if y else 0) + m + ((int(d[1]) - 1) / 30 if mon and d and int(d[1]) <= 31 else 0)
    c = re.match(r"\s*(week|month|day|year|phase|stage|wave)\s*(\d+)", t)
    return (c[1], float(c[2])) if c else None


def evenly_dated(units: list) -> bool:
    """Whether dates set at equal distances would tell the truth. A library layout spaces its marks evenly, so months 0, 9,
    15 and 24 on it would show a false time scale: those stay on the engine's own timeline, which is drawn to scale."""
    at = [_at(u.get("head")) for u in units]
    if any(a is None for a in at) or len({a[0] for a in at if a}) != 1:
        return True                                        # not dates that can be measured ("Launch", "After launch")
    v = [a[1] for a in at if a]
    gaps = [b - a for a, b in zip(v, v[1:])]
    return not gaps or min(gaps) > 0 and max(gaps) - min(gaps) <= 0.15 * max(gaps)
