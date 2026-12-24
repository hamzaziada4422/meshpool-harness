"""The client's own library pages come first: when the library the user gave holds a page of the kind a slide needs, the slide is
drawn from that page, whatever the built-in library holds.

A client's page rarely has the number of parts a slide has (their process page shows five steps, the slide has four) and is
often half a page high, so the general search (library_pick.py), which wants an exact count and a page filled edge to edge,
passed over it and the client saw none of their own pages. Here the page is re-counted and spread over the body area
(assets/adapt.py), and measured with the same checks for words that do not fit, overlaps and missing items. Only the checks
that compare its looks with the engine's own drawing (how full, how grey, which sizes) are left out: it is their house style.
"""
from __future__ import annotations

import re

from . import kb
from meshpool_harness.core.swallowed import swallowed

EMU = 914400
# what the page's own words (its title, mostly) must say; the category alone is a guess from its shapes
MEANS = {"process": r"process|step|phase|stage|flow|chevron|workflow|prozess|ablauf|schritt|processus|étape|proceso|مراحل|خطوات",
         "timeline": r"timeline|roadmap|milestone|history|schedule|zeitplan|meilenstein|calendrier|cronograma|جدول زمني",
         "funnel": r"funnel|trichter|entonnoir|embudo", "pyramid": r"pyramid", "cycle": r"cycl|circle|loop|flywheel|kreislauf",
         "matrix": r"matrix|swot|quadrant|2 ?x ?2", "agenda": r"agenda|contents|inhalt|sommaire|جدول الأعمال",
         "text": r"pillar|column|option|principle|priorit|theme|säule|pilier|pilar|ركائز",
         "figures": r"figure|kpi|number|metric|key fact|kennzahl|chiffre|cifras|أرقام",
         "next_steps": r"next step|action|decision|nächste schritte"}
NOT = {"text": r"team|people|agenda|two columns|table", "process": r"team|cycle|funnel", "timeline": r"process", "figures": r"chart|table"}
STACK = ("funnel", "pyramid")
EMPTY = re.compile(r"empty space|empty block")
SOFT = re.compile(r"empty space|empty block|more text in gray|in gray$|too pale|pt, (larger|smaller) than")   # looks, not faults


def is_own(it: dict | None) -> bool:
    return bool(it) and it.get("origin") in (kb.USER, kb.SHARED)


def own() -> list[dict]:
    """The items of the user's own library and of the one their company shares."""
    if not any(o in (kb.USER, kb.SHARED) for o, _ in kb.roots()):
        return []
    return [it for it in kb.search(scope="full_slide", limit=2000) if is_own(it)]


def _said(it: dict) -> str:
    return " ".join(str(it.get(k) or "") for k in ("title", "descr", "subcategory")).lower().replace("_", " ")


def parts_of(item: str, kind: str) -> tuple[list, str]:
    """(units, "row" | "col" | "stack" | "grid" | ""): the shapes of each repeated part of a page, in order. ([], "") when the
    parts cannot be told apart."""
    from . import library_pick as LP
    from .assets import adapt as AD
    st = LP.structure(item) or {}
    rects = AD.rects_of(item)
    want = {"matrix": ("grid",), "cycle": ("ring",), "funnel": ("col",), "pyramid": ("col",), "agenda": ("col",)}.get(kind, ("row", "col"))
    for orient in want:
        sers = [s for s in st.get("series") or [] if s["orient"] == orient and len(s["members"]) >= 2]
        if not sers:
            continue
        main = max(sers, key=lambda s: (len(s["members"]), sum(m["w"] * m["h"] for m in s["members"])))
        if orient in ("grid", "ring"):
            return [[m["k"]] for m in main["members"]], ""
        ax = 0 if orient == "row" else 1
        mid = [(m["x"] + m["w"] / 2, m["y"] + m["h"] / 2)[ax] for m in main["members"]]
        gaps = [b - a for a, b in zip(mid, mid[1:])]
        if min(gaps) < 0.7 * max(gaps):
            continue                                                   # unevenly placed: not one row of parts
        pitch = sum(gaps) / len(gaps)
        slots = {s["k"] for s in st["slots"]}
        units = [[] for _ in mid]
        for k, r in rects.items():
            size, c = r[2 + ax], r[ax] + r[2 + ax] / 2
            i = min(range(len(mid)), key=lambda j: abs(mid[j] - c))
            other = r[3 - ax] if ax == 0 else r[2]
            if size > 1.4 * pitch or (k not in slots and size < 0.02 * EMU and other < 0.02 * EMU):
                continue                                               # a rail or a band across the parts stays as it is
            if abs(mid[i] - c) <= 0.75 * pitch:
                units[i].append(k)
        slots_in = [len(slots & set(u)) for u in units]
        if min(slots_in) >= 1 and max(slots_in) == min(slots_in):
            return units, "stack" if kind in STACK else orient
    return [], ""


def fitting(kind: str, units: list, box: tuple, words: set, used=(), tried=()) -> tuple | None:
    """(item, fit, adapt) for the client's page that takes these units in this box, or None. used: pages already in the deck,
    taken again only when no other one fits (their two process pages look alike too)."""
    from . import library_pick as LP
    from .assets import adapt as AD
    best = None
    for it in own():
        iid, said = it["id"], _said(it)
        if iid in tried or iid in LP.DENY or it.get("usable") == 0 or not re.search(MEANS.get(kind, "$^"), said) \
                or re.search(NOT.get(kind, "$^"), said):
            continue
        try:
            got, order = parts_of(iid, kind)
            n = len(units)
            if not got or (len(got) != n and not (order and max(2, len(got) // 2) <= n <= len(got) + 2)):
                continue
            grid, asp, f, adapt = kind == "matrix", box[2] / max(0.1, box[3]), None, None
            if order:
                adapt = {"units": got, "kind": order, "n": n, "box_aspect": asp, "keep": None, "fill": True}
                pl = AD.plan(AD.rects_of(iid), got, order, n, asp, None, fill=True)
                st = AD.to_structure(LP.structure(iid), pl) if pl else None
                f = LP.fit(iid, units, box, grid, st=st, own=True) if st else None
            if not f and len(got) == n:
                adapt, f = None, LP.fit(iid, units, box, grid, own=True)
        except Exception as e:                                         # noqa: BLE001 - one unreadable page: the next
            swallowed(e, "forge.client_pages.fitting")
            continue
        if not f:
            continue
        key = (iid in used, len(got) != n, f["loose"], f["unused"], -len(words & LP._words(said)), iid)
        if best is None or key < best[0]:
            best = (key, iid, f, adapt)
    return best[1:] if best else None


def choose(s: dict, used=(), tried=()) -> dict | None:
    """The slide drawn from the client's own page, like library_pick.choose, or None when they gave no page of that kind."""
    from . import library_pick as LP
    if LP.RTL.search(" ".join(str(s.get(k) or "") for k in ("title", "subtitle"))) or not own():
        return None
    got = LP.units_of(s)
    if not got or not got[1] or not all(u["head"] or u["body"] for u in got[1]):
        return None
    kind, units, side = got
    has_side = bool(LP._t(side.get("takeaway")) or side.get("bullets"))
    words = LP._words(" ".join(str(s.get(k) or "") for k in ("title", "subtitle")))
    for below in ((True, False) if has_side else (False,)):
        hit = fitting(kind, units, LP._boxes(has_side, below, side.get("takeaway"), side.get("bullets"), side.get("heading") or ""), words, used, tried)
        if not hit:
            continue
        iid, f, adapt = hit
        lib = {k: v for k, v in s.items() if k not in LP.CONTENT_KEYS and k != "archetype"}
        lib.update({"archetype": "library", "item": iid, "slots": f["slots"], "nums": f["nums"], "own": True, "fallback": dict(s)})
        lib.update({"adapt": adapt} if adapt else {"even": f["even"]})
        if f.get("region"):
            lib["region"] = f["region"]
        if side.get("heading"):
            lib["heading"] = side["heading"]
        if LP._t(side.get("takeaway")):
            tk = side["takeaway"]
            lib["takeaway"] = tk if isinstance(tk, dict) else {"text": LP._t(tk)}
        if side.get("bullets"):
            lib["bullets"] = side["bullets"]
        if has_side and below:
            lib["text_place"] = "below"
        return lib
    return None


def part(kind: str, units: list, box: tuple, s: dict, used=()) -> tuple | None:
    """The client's page for one part of a slide, as library_pick.pick_part returns it."""
    from . import library_pick as LP
    hit = fitting(kind, units, box, LP._words(str(s.get("title") or "")), used)
    if not hit:
        return None
    iid, f, adapt = hit
    return iid, f["slots"], {"nums": f["nums"], "own": True, **({"adapt": adapt} if adapt else {"even": f["even"]})}


def faults(lib: dict, why: list[str]) -> list[str]:
    """libcheck's reasons against a page: for the client's own page, only the real faults. Its greys and type sizes are their style on
    their own template; on meshpool's plain page they are leftovers like any other."""
    from .client_frame import frame
    soft = SOFT if frame() else EMPTY
    return [w for w in why if not soft.search(w)] if lib.get("own") else why
