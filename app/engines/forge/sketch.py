"""Sketch a slide before drawing it, then look for what the sketch needs.

Three steps for every content slide:

1. sketch: where things go. The body is split into zones (the exhibit, the notes beside or under it), each with a box
   in inches, from what the slide says (its structure, how many parts, whether it has a takeaway or notes).
2. needs: what each zone needs drawn: the exhibit's structure and part count, one icon noun per part when the structure
   takes icons, and the words each part carries.
3. search: every library (yours, the shared one, the built-in one, the online one) is searched for whole-slide layouts
   that hold the exhibit (kind, part count, icons, how plain it is), each checked for fit with the slide's own words,
   and the icon library for each noun.

plan(s) returns all three; draw(plan, path) draws the sketch as a wireframe PNG and sheet(plans, path) puts sketches
and what was found side by side, so a person can look at the thinking before the slide is built. library_pick reads
plan()["pick"] first when it chooses a layout. No library file, item id or name goes into a deck: the ids stay here.
"""
from __future__ import annotations

import os
from collections import Counter
import re
from functools import lru_cache
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

# the label kinds (assets/library_labels.jsonl and each library's library/library_labels.jsonl) that can hold each
# structure, best first
LABEL_KINDS = {
    "process": ("process", "timeline"),
    "timeline": ("timeline", "process", "gantt"),
    "cycle": ("cycle",),
    "funnel": ("funnel",),
    "pyramid": ("pyramid",),
    "matrix": ("matrix",),
    "venn": ("venn",),
    "agenda": ("agenda", "icon_list", "text"),
    "text": ("icon_list", "text", "comparison"),
    "summary": ("icon_list", "text"),
    "next_steps": ("process", "icon_list", "text"),
    "figures": ("kpi",),
}
ICON_KINDS = {"process", "cycle", "text", "summary", "next_steps", "agenda", "figures", "timeline"}
WANT = int(os.environ.get("MH_SKETCH_CANDIDATES", "5"))


def on() -> bool:
    return os.environ.get("MH_SKETCH", "1") != "0"


@lru_cache(maxsize=1)
def _labels() -> dict:
    from .assets import registry as RG
    return RG.labels()


def clear() -> None:
    _labels.cache_clear()


def _exhibit(s: dict):
    """(kind, units, side) for a slide the libraries can draw, else (native kind, [], side) for a chart, a table or
    a slide drawn by the engine."""
    from . import library_pick as LP
    side = {"takeaway": s.get("takeaway"), "bullets": s.get("bullets")}
    try:
        got = LP.units_of(s)
    except Exception as e:  # noqa: BLE001 - a sketch never breaks a deck
        swallowed(e, "forge.sketch.units")
        got = None
    if got:
        return got
    a = str(s.get("archetype") or "")
    pts = [x for x in s.get("points") or [] if isinstance(x, dict)]
    if a == "executive_summary" and pts:               # (claims drawn on chevrons by the engine) each point a part: its lead over its support
        return "summary", [{"head": LP._t(x.get("lead") or x.get("title")), "value": "", "prov": x.get("prov"),
                            "body": " ".join(LP._t(b) for b in x.get("bullets") or [] if LP._t(b)) or LP._t(x.get("text")),
                            "icon": x.get("icon") if isinstance(x.get("icon"), str) else None} for x in pts], \
            {"takeaway": None, "bullets": [m for m in s.get("metrics") or [] if isinstance(m, dict)][:3]}
    steps = [x for x in s.get("steps") or [] if isinstance(x, dict)]
    if a == "closing" and steps:
        return "next_steps", [{"head": LP._t(x.get("action") or x.get("title")), "value": "", "prov": x.get("prov"),
                               "body": LP._t(x.get("detail") or x.get("text") or x.get("owner")),
                               "icon": x.get("icon") if isinstance(x.get("icon"), str) else None} for x in steps], side
    parts = [p for p in s.get("parts") or [] if isinstance(p, dict)]
    if s.get("chart") or a in ("chart", "waterfall", "bar", "line") or any(p.get("type") == "chart" for p in parts):
        return "chart", [], side
    if s.get("table") or any(p.get("type") == "table" for p in parts):
        return "table", [], side
    return a or "text", [], side


def zones(kind: str, n: int, side: dict) -> list[dict]:
    """The sketch: the body split into named boxes (inches)."""
    from . import library_pick as LP
    from . import parts as P
    from . import render as R
    tk, bl, hd = side.get("takeaway"), side.get("bullets"), side.get("heading") or ""
    has_side = bool(LP._t(tk) or bl)
    full = P.regions("full", R.BODY_Y + 0.05, R.BODY_B)[0]
    wide = kind in ("process", "timeline", "next_steps") and n >= 5 or kind == "matrix"   # (two cells side by side)
    if not has_side:
        return [{"name": "exhibit", "box": LP._boxes(False, False, heading=hd)}]
    if wide:                                           # a long row reads across the page: the notes go under it
        ex = LP._boxes(True, True, tk, bl, hd)
        return [{"name": "exhibit", "box": ex},
                {"name": "notes", "box": (full[0], ex[1] + ex[3] + P.GAP, full[2], full[1] + full[3] - ex[1] - ex[3] - P.GAP)}]
    ex = LP._boxes(True, False, tk, bl, hd)
    return [{"name": "exhibit", "box": ex},
            {"name": "notes", "box": (ex[0] + ex[2] + P.GAP, ex[1], full[0] + full[2] - ex[0] - ex[2] - P.GAP, ex[3])}]


def needs(kind: str, units: list, side: dict) -> dict:
    """What the exhibit needs: its structure, part count, one icon noun per part when the structure takes icons, and
    the most words a part carries."""
    from . import library_pick as LP
    from . import render as R
    icons: list = []
    if kind in ICON_KINDS and units:
        # a date or a figure pictures nothing: the meaning is in the words under it
        rows = [(u.get("icon"), u.get("body"), u.get("head")) if kind == "timeline" or u.get("value") else
                (u.get("icon"), u.get("head"), u.get("body")) for u in units]
        names = R.icons_for_items(rows) or [None] * len(units)
        for r, name in zip(rows, names):
            icons.append({"noun": str(r[0] or r[1] or "")[:24], "icon": name})
    words = max((len(f"{u.get('head', '')} {u.get('body', '')}".split()) for u in units), default=0)
    notes = len(side.get("bullets") or []) + bool(LP._t(side.get("takeaway")))
    return {"kind": kind, "count": len(units), "icons": icons, "words": words, "notes": notes,
            "numbers": [u.get("value") for u in units if u.get("value")]}


def _score(lab: dict, kind: str, n: int, want_icons: bool, bodies: bool = True) -> float | None:
    kinds = LABEL_KINDS.get(kind, ())
    if lab.get("kind") not in kinds or not lab.get("usable"):
        return None
    c = lab.get("count") or 0
    if c != n:                                             # its parts are re-counted (library_fit.adapted): a row or a
        from .library_fit import span_of                   # column within the range its label names
        lo, hi = span_of(lab, c)
        if c < 2 or lab.get("layout") not in ("horizontal", "vertical", "free", "stacked") or not lo <= n <= hi:
            return None
    sc = 4.0 - 1.5 * kinds.index(lab["kind"])
    sc += 3.0 if c == n else 1.0
    roles = [x.get("role") for x in lab.get("shapes") or []]
    if want_icons:
        sc += 2.0 if lab.get("icons") or "icon" in roles else 0.0
        sc -= 1.0 if lab.get("numbered") else 0.0         # icons carry the order: no numbers as well
    loose = sum(1 for x in lab.get("shapes") or [] if x.get("role") == "decor" and x.get("unit") is None)
    if kind not in DRAWN and (roles.count("decor") > 3 * max(n, c) + 2 or loose > max(n, c) + 2):
        return None                                        # more ornament than content (a band of dots, a scatter)
    sc -= 0.4 * max(0, roles.count("decor") - max(n, c))           # plain first: lines and white space over filled shapes
    unit_roles = [{r.get("role") for r in lab.get("shapes") or [] if r.get("unit") == i} for i in range(c)]
    if not all(u & {"label", "body", "number", "kpi_value"} for u in unit_roles):
        return None                                        # every part has its own words on the page
    for i in range(c):                                     # a list inside each part (four bars under a heading):
        per = Counter(r.get("role") for r in lab.get("shapes") or []    # the slide's part has one name and one
                      if r.get("unit") == i and r.get("role") in ("label", "body"))   # line, so the bars would
        if per and max(per.values()) > 2:                  # stand empty
            return None
    with_body = sum("body" in u for u in unit_roles)
    if bodies:                                             # dense slides (the user, Dec 2026): a part's name and its
        sc += 1.5 if c and with_body == c else -3.0        # supporting line both on the page, not names alone
    sc -= 2.0 * ("picture" in roles)
    return sc


@lru_cache(maxsize=4096)
def plainness(item_id: str) -> float | None:
    """How plain a layout looks, from its thumbnail: the share of white pixels less the share of strongly filled
    ones (dark or saturated). 1.0 is a white page with thin lines; a full-bleed coloured background scores near 0.
    None when the item has no thumbnail yet."""
    from . import kb
    t = kb.thumbnail(item_id)
    if not t or not Path(t).exists():
        t = kb.cache_dir() / "thumbs" / f"{item_id}.webp"
        if not t.exists():
            return None
    try:
        from PIL import Image
        im = Image.open(t).convert("RGB").resize((96, 54))
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.sketch.plainness")
        return None
    px = list(im.getdata())
    white = sum(min(p) > 232 for p in px) / len(px)
    heavy = sum((max(p) - min(p) > 60) or max(p) < 110 for p in px) / len(px)
    return round(max(0.0, white - heavy), 3)


PLAIN_MIN = float(os.environ.get("MH_SKETCH_PLAIN_MIN", "0.7"))


DRAWN = ("venn", "funnel")      # kinds whose drawing is the exhibit: circles and narrowing bands are free forms by nature


@lru_cache(maxsize=4096)
def pictorial(item_id: str) -> int:
    """How many large drawn pictures a layout is built from: free-form shapes of many points over a square inch
    (birds, hands, a road, a 3-D block). Such a layout means its picture (birds are not a process) and is not offered.
    Small free-form shapes (icons) do not count, nor do the circles of a Venn diagram and the bands of a funnel."""
    import zipfile
    from . import component as CP
    p = CP._path(item_id)
    if p is None:
        return 0
    try:
        with zipfile.ZipFile(p) as z:
            xml = "".join(z.read(n).decode("utf8", "ignore") for n in z.namelist()
                          if re.match(r"ppt/slides/slide\d+\.xml$", n))
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.sketch.pictorial")
        return 0
    n = 0
    drawn = (_labels().get(item_id) or {}).get("kind") in DRAWN
    for sp in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
        if drawn or "<a:custGeom" not in sp:
            continue
        ext = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"', sp)
        pts = sp.count("<a:pt ")
        if ext and int(ext.group(1)) * int(ext.group(2)) >= 914400 ** 2 and pts >= 24:
            n += 1
    if re.search(r"<a:sp3d|<a:scene3d|<a:bevel", xml):
        n += 2
    loose = {sh.get("id") for sh in ((_labels().get(item_id) or {}).get("shapes") or [])
             if sh.get("role") == "decor" and sh.get("unit") is None}
    for sp in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S):
        ext = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"', sp)
        if not ext:
            continue
        w, h = int(ext.group(1)) / 914400, int(ext.group(2)) / 914400
        geo = re.search(r'prstGeom prst="(\w+)"', sp)
        if geo and geo.group(1) in ("pie", "arc", "blockArc", "chord") and max(w, h) < 0.6:
            n += 2                                         # Harvey balls: their fill levels are the template's sample data
            break
        sid = re.search(r'<p:cNvPr id="(\d+)"', sp)
        if not drawn and "<a:custGeom" in sp and sid and int(sid.group(1)) in loose and max(w, h) >= 0.5:
            n += 2                                         # a drawn symbol that belongs to no part (a zigzag between
            break                                          # two columns): the template's ornament, not ours
    return n


def search(kind: str, units: list, side: dict, box: tuple, want_icons: bool, used=()) -> list[dict]:
    """Whole-slide layouts from every library that hold this exhibit, best first, each checked for fit with the
    slide's own words: [{"item", "kind", "count", "score", "fits", "origin"}]."""
    from . import kb
    from . import library_fit as LF
    from . import library_pick as LP
    n = len(units)
    if not n:
        return []
    found = []
    for iid, lab in _labels().items():
        if iid in used or iid in LP.DENY:
            continue
        sc = _score(lab, kind, n, want_icons, any(u.get("body") for u in units))
        if sc is None:
            continue
        if pictorial(iid) >= 2:                        # birds, hands, roads and 3-D blocks mean their picture
            continue
        pl = plainness(iid)
        if pl is not None:                             # white space over filled boxes (the user, Dec 2026)
            if pl < PLAIN_MIN:
                continue
            sc += 4.0 * (pl - 0.75)
        found.append((sc, iid, lab))
    found.sort(key=lambda x: (-x[0], x[1]))
    out = []
    for sc, iid, lab in found[:90]:
        it = kb.item(iid)
        if LF.refused(it):
            continue
        try:
            f = LF.fitted(iid, kind, units, box, lab)
        except Exception as e:  # noqa: BLE001
            swallowed(e, "forge.sketch.fit")
            f = None
        out.append({"item": iid, "kind": lab["kind"], "count": lab.get("count"), "score": round(sc, 2),
                    "plain": plainness(iid),
                    "fits": bool(f), "origin": it.get("origin") or ""})
        if sum(x["fits"] for x in out) >= WANT:
            break
    out.sort(key=lambda x: (not x["fits"], -x["score"]))
    return out[:max(WANT, 8)]


def plan(s: dict, used=()) -> dict | None:
    """The sketch, needs and search for one slide spec, or None for a cover, divider or a slide with nothing to draw."""
    if not isinstance(s, dict) or s.get("archetype") in ("cover", "section_divider", "closing_title", "library"):
        return None
    kind, units, side = _exhibit(s)
    z = zones(kind, len(units), side)
    nd = needs(kind, units, side)
    found = search(kind, units, side, z[0]["box"], bool(nd["icons"]), used) if units else []
    pick = next((c["item"] for c in found if c["fits"]), None)
    return {"title": str(s.get("title") or ""), "zones": z, "needs": nd, "found": found, "pick": pick}


# ---- looking at it ---------------------------------------------------------------------------------------------

PX = 90                                     # pixels per inch in a sketch


def _font(sz: int):
    from PIL import ImageFont
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/Library/Fonts/Arial.ttf", "C:/Windows/Fonts/arial.ttf"):
        try:
            return ImageFont.truetype(f, sz)
        except Exception:  # noqa: BLE001, S112
            continue
    return ImageFont.load_default()


def _dashed(d, box, fill="#888"):
    x0, y0, x1, y1 = box
    for a, b, horiz in ((x0, x1, y0), (x0, x1, y1)):
        for x in range(int(a), int(b), 12):
            d.line([(x, horiz), (min(x + 6, b), horiz)], fill=fill, width=1)
    for a, b, vert in ((y0, y1, x0), (y0, y1, x1)):
        for y in range(int(a), int(b), 12):
            d.line([(vert, y), (vert, min(y + 6, b))], fill=fill, width=1)


def draw(p: dict, path: str | Path | None = None):
    """The sketch as a wireframe: the title, each zone dashed, the exhibit's structure drawn in plain lines with
    one circle per icon and its noun."""
    import math
    from PIL import Image, ImageDraw
    from . import render as R
    W, H = int(13.333 * PX), int(7.5 * PX)
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    f_t, f_s, f_x = _font(20), _font(13), _font(11)
    d.text((int(0.45 * PX), int(0.45 * PX)), p["title"][:95], fill="black", font=f_t)
    d.line([(int(0.45 * PX), int(R.BODY_Y * PX) - 8), (W - int(0.45 * PX), int(R.BODY_Y * PX) - 8)], fill="#999")
    nd = p["needs"]
    for z in p["zones"]:
        x, y, w, h = (v * PX for v in z["box"])
        _dashed(d, (x, y, x + w, y + h))
        if z["name"] == "notes":
            d.text((x + 8, y + 6), f"notes ({nd['notes']})", fill="#555", font=f_s)
            for i in range(min(5, max(1, nd["notes"]))):
                yy = y + 34 + i * 26
                d.line([(x + 10, yy), (x + w - 14, yy)], fill="#bbb", width=2)
            continue
        n = max(1, nd["count"])
        k = nd["kind"]
        lab = f"{k} x {nd['count']}" if nd["count"] else f"{k} (drawn by the engine)"
        d.text((x + 8, y + 6), lab, fill="#555", font=f_s)
        cx, cy = x + w / 2, y + h / 2 + 10
        ic = [i["noun"] for i in nd["icons"]]
        pts = []
        if k == "cycle":
            r = min(w, h) * 0.33
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline="#333", width=2)
            pts = [(cx + r * math.cos(-math.pi / 2 + 2 * math.pi * i / n), cy + r * math.sin(-math.pi / 2 + 2 * math.pi * i / n))
                   for i in range(n)]
        elif k in ("funnel", "pyramid"):
            for i in range(n):
                t = i / n
                a = (0.9 - 0.6 * t) if k == "funnel" else (0.3 + 0.6 * t)
                bw = w * a
                d.rectangle([cx - bw / 2, y + 34 + i * (h - 44) / n, cx + bw / 2, y + 30 + (i + 1) * (h - 44) / n],
                            outline="#333", width=2)
        elif k == "matrix":
            d.rectangle([x + 20, y + 30, x + w - 20, y + h - 10], outline="#333", width=2)
            d.line([(cx, y + 30), (cx, y + h - 10)], fill="#333", width=2)
            d.line([(x + 20, (y + 30 + y + h - 10) / 2), (x + w - 20, (y + 30 + y + h - 10) / 2)], fill="#333", width=2)
        elif k in ("chart", "table"):
            if k == "chart":
                for i in range(5):
                    bh = (h - 70) * (0.35 + 0.13 * i)
                    d.rectangle([x + 40 + i * (w - 80) / 5, y + h - 20 - bh, x + 40 + i * (w - 80) / 5 + (w - 80) / 8, y + h - 20],
                                outline="#333", width=2)
            else:
                for i in range(6):
                    d.line([(x + 20, y + 40 + i * (h - 60) / 5), (x + w - 20, y + 40 + i * (h - 60) / 5)], fill="#333", width=1)
        elif k in ("text", "summary", "agenda", "figures") and n <= 4 or k in ("process", "timeline", "next_steps"):
            cw = (w - 40) / n
            for i in range(n):
                bx = x + 20 + i * cw
                if k in ("process", "next_steps") and i < n - 1:
                    d.line([(bx + cw - 18, cy), (bx + cw - 4, cy)], fill="#333", width=2)
                d.line([(bx + 8, cy + 30), (bx + cw - 22, cy + 30)], fill="#333", width=2)
                pts.append((bx + (cw - 14) / 2, cy - 20))
                if k == "figures":
                    d.text((bx + 10, cy - 70), "00%", fill="#333", font=_font(26))
                d.text((bx + 8, cy + 40), "Head", fill="#333", font=f_x)
                for j in range(3):
                    d.line([(bx + 8, cy + 62 + j * 14), (bx + cw - 30, cy + 62 + j * 14)], fill="#ccc", width=2)
        else:
            ch = (h - 50) / n
            for i in range(n):
                by = y + 36 + i * ch
                pts.append((x + 40, by + ch / 2))
                d.line([(x + 70, by + ch / 2), (x + w - 20, by + ch / 2)], fill="#ccc", width=2)
        for i, (px, py) in enumerate(pts):
            if i < len(ic):
                d.ellipse([px - 16, py - 16, px + 16, py + 16], outline="#1f5fd6", width=2)
                d.text((px - 30, py + 18), str(ic[i])[:14], fill="#1f5fd6", font=f_x)
            else:
                d.ellipse([px - 6, py - 6, px + 6, py + 6], fill="#333")
    if path:
        im.save(str(path))
    return im


def sheet(plans: list[tuple[str, dict]], out: str | Path, thumbs: int = 3) -> Path:
    """Each slide's sketch, what it needs and the best layouts found (thumbnails) with the icons found, one row a
    slide, for a person to look at."""
    from PIL import Image, ImageDraw
    from .assets import look as LK
    from . import render as R
    sk_w, th_w = 600, 300
    rows = []
    from . import kb
    ids = [c["item"] for _, p in plans for c in p["found"][:thumbs]]
    tpaths = {i: kb.thumbnail(i) for i in ids}
    miss = [i for i, t in tpaths.items() if not t or not Path(t).exists()]
    try:
        tpaths.update(LK.thumbs(miss) if miss else {})
    except Exception as e:  # noqa: BLE001
        swallowed(e, "forge.sketch.thumbs")
    f, fb = _font(14), _font(16)
    for name, p in plans:
        sk = draw(p).resize((sk_w, int(sk_w * 7.5 / 13.333)))
        h = sk.height + 60
        row = Image.new("RGB", (sk_w + 20 + thumbs * (th_w + 16) + 260, h), "white")
        d = ImageDraw.Draw(row)
        d.text((0, 4), name, fill="black", font=fb)
        row.paste(sk, (0, 30))
        d.rectangle([0, 30, sk_w - 1, 30 + sk.height - 1], outline="#ccc")
        nd = p["needs"]
        x = sk_w + 20
        txt = [f"needs: {nd['kind']} x {nd['count']}", f"notes: {nd['notes']}", f"words per part: {nd['words']}"]
        d.multiline_text((x, 34), "\n".join(txt), fill="black", font=f, spacing=4)
        for j, ic in enumerate(nd["icons"][:8]):
            png = R._icon_png(ic["icon"], "1F5FD6") if ic.get("icon") else None
            yy = 110 + j * 30
            if png:
                row.paste(Image.open(png).convert("RGBA").resize((24, 24)), (x, yy), Image.open(png).convert("RGBA").resize((24, 24)))
            d.text((x + 32, yy + 4), f"{ic['noun'][:18]} -> {ic.get('icon') or 'none'}", fill="#333", font=_font(12))
        x += 250
        for c in p["found"][:thumbs]:
            t = tpaths.get(c["item"])
            if t and Path(t).exists():
                im = Image.open(t).convert("RGB")
                im = im.resize((th_w, int(im.height * th_w / im.width)))
                row.paste(im, (x, 30))
                d.rectangle([x, 30, x + th_w - 1, 30 + im.height - 1],
                            outline="#1f9d55" if c["item"] == p["pick"] else "#ccc", width=3 if c["item"] == p["pick"] else 1)
            d.text((x, 30 + int(th_w * 0.5625) + 4), f"{c['kind']} x {c['count']}  {'fits' if c['fits'] else 'no fit'}"
                   f"  {c['origin']}  plain {c.get('plain')}", fill="#1f9d55" if c["fits"] else "#b00", font=_font(12))
            x += th_w + 16
        if not p["found"]:
            d.text((x, 60), "nothing searched: drawn by the engine" if not nd["count"] else "no layout found", fill="#b00", font=f)
        rows.append(row)
    W = max(r.width for r in rows)
    out_im = Image.new("RGB", (W, sum(r.height for r in rows) + 10 * len(rows)), "white")
    y = 0
    for r in rows:
        out_im.paste(r, (0, y))
        y += r.height + 10
    out = Path(out)
    out_im.save(str(out))
    return out


def deck(slides: list[dict]) -> list[dict | None]:
    """plan() for every slide of a deck, a layout used once per deck."""
    used: set = set()
    out = []
    for s in slides:
        p = plan(s, used)
        if p and p["pick"]:
            used.add(p["pick"])
        out.append(p)
    return out


def _main(argv=None) -> int:  # pragma: no cover - a person's look at the sketches
    import argparse
    import json
    ap = argparse.ArgumentParser(description="Sketch each slide of a slides.json and show what the libraries hold for it")
    ap.add_argument("slides")
    ap.add_argument("out")
    a = ap.parse_args(argv)
    sl = json.loads(Path(a.slides).read_text())
    sl = sl if isinstance(sl, list) else sl["slides"]
    ps = deck(sl)
    sheet([(f"slide {i + 1}: {re.sub(r'_', ' ', str(s.get('archetype')))}", p) for i, (s, p) in enumerate(zip(sl, ps)) if p], a.out)
    print(json.dumps([{"slide": i + 1, "kind": p["needs"]["kind"], "n": p["needs"]["count"], "pick": bool(p["pick"]),
                       "found": len(p["found"]), "fits": sum(c["fits"] for c in p["found"])}
                      for i, p in enumerate(ps) if p]))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())


# ---- the nouns a sketch needs ----------------------------------------------------------------------------------

ITEM_KEYS = ("steps", "stages", "levels", "sets", "sections", "points", "items", "milestones", "cards", "pillars",
             "options", "rows")
TEXT_KEYS = ("title", "heading", "label", "lead", "action", "head", "name", "text", "detail", "body")
NOUNS_SYSTEM = """You plan the icons of a consulting deck. For every item listed, give one concrete noun that a simple line
icon can picture (a thing you can draw: truck, coins, shield, factory, handshake, magnifier, calendar, users, rocket,
target, balance, warehouse, phone, gauge, map, key, flag, lightbulb, chart, clipboard, gear, leaf, globe, bank, cart).
Never an abstract word (growth, strategy, value, synergy) or a word with two meanings (scale, spring, bar), never a brand, a logo or a company, and never the same noun
twice on one slide. Return JSON only: {"icons": {"<id>": "<noun>", ...}} with every id listed."""


def _lists(s: dict):
    for k in ITEM_KEYS:
        v = s.get(k)
        if isinstance(v, list) and len(v) >= 2 and all(isinstance(x, dict) for x in v):
            yield v
    blocks = [p for p in s.get("parts") or [] if isinstance(p, dict) and isinstance(p.get("heading"), str)
              and p["heading"].strip() and p.get("type") not in ("chart", "table")]
    if len(blocks) >= 2:                                   # text blocks side by side, a matrix's quadrants: each a
        yield blocks                                       # part with its own heading takes an icon beside it
    for p in s.get("parts") or []:
        if isinstance(p, dict) and p.get("type") in ("process", "stats", "timeline", "cards", "icon_list"):
            for k in ITEM_KEYS:
                v = p.get(k)
                if isinstance(v, list) and len(v) >= 2 and all(isinstance(x, dict) for x in v):
                    yield v


def missing_icons(slides: list) -> dict:
    """{id: (item dict, its words)} for every item of a list that takes icons and has no icon noun yet."""
    out = {}
    for i, s in enumerate(slides):
        if not isinstance(s, dict) or s.get("archetype") in ("cover", "section_divider", "chart", "table"):
            continue
        for j, lst in enumerate(_lists(s)):
            if all(isinstance(x.get("icon"), str) and x["icon"].strip() for x in lst):
                continue
            for k, x in enumerate(lst):
                words = " ".join(str(x.get(t)) for t in TEXT_KEYS if isinstance(x.get(t), str))[:160]
                out[f"s{i + 1}.{j}.{k}"] = (x, words, str(s.get("title") or "")[:120])
    return out


def name_icons(slides: list, ask) -> int:
    """One model call for the whole deck: a concrete noun for every list item that takes an icon and has none.
    ask(system, user) -> dict. Writes item["icon"]; returns how many were named. Never raises."""
    if os.environ.get("MH_SKETCH_NOUNS", "1") == "0":
        return 0
    miss = missing_icons(slides)
    if not miss:
        return 0
    by_slide: dict = {}
    for iid, (_, words, title) in miss.items():
        by_slide.setdefault(iid.split(".")[0], [title, []])[1].append(f"  {iid}: {words}")
    user = "\n".join(f"Slide \"{t}\":\n" + "\n".join(rows) for t, rows in by_slide.values())
    try:
        got = (ask(NOUNS_SYSTEM, user) or {}).get("icons") or {}
    except Exception as e:  # noqa: BLE001 - no nouns: the engine's own nearest icon
        swallowed(e, "forge.sketch.nouns")
        return 0
    n = 0
    for iid, noun in got.items():
        if iid in miss and isinstance(noun, str) and 0 < len(noun.split()) <= 2:
            miss[iid][0]["icon"] = noun.strip().lower()
            n += 1
    return n
