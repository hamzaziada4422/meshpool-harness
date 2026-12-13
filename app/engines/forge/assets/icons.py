"""Icons for decks: one set and style per deck, recoloured, cached once per variant.

    deck_set(words, style)   the one bundled set (and style) that serves a deck's meanings best
    get(query, set_name)     the icon as clean SVG in one colour, cached under kb.cache_dir()/icons (plus a PNG)
    normalize(svg)           strip what a slide does not need and make every colour currentColor
    one_set_ok(icon_ids)     the quality gate: every icon of a deck comes from one set

An icon id is "<set>:<name>", for example "lucide:wallet" or "phosphor-fill:bank". The sets, their licences and the
search come from engines/icons. Each (icon id, colour, size) is one file named by its content id, so the renderer
gets one media part per variant (render._embed_svg keys its parts by the bytes).
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
import threading
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from .. import kb
from . import ids as I

log = logging.getLogger("forge.assets.icons")
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
KEEP_NS = {SVG_NS, XLINK_NS}
KEEP_COLOURS = {"none", "transparent", "currentcolor", "inherit"}
DROP_TAGS = {"metadata", "script", "title", "desc", "foreignObject"}
SEE_SET = "see set"
_LOCK = threading.Lock()

ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)


# ------------------------------------------------------------------ normalize
def _num(v: str | None) -> float | None:
    m = re.match(r"\s*([0-9.]+)\s*(px)?\s*$", v or "")
    try:
        return float(m.group(1)) if m else None
    except ValueError:
        return None


def _colour(v: str) -> str:
    return v if v.strip().lower() in KEEP_COLOURS else "currentColor"


def _style(v: str) -> str:
    def sub(m):
        return f"{m.group(1)}:{_colour(m.group(2))}"
    return re.sub(r"\b(fill|stroke)\s*:\s*([^;\"]+?)\s*(?=;|$)", sub, v)


def _local(tag: str) -> tuple[str, str]:
    if tag.startswith("{"):
        ns, _, name = tag[1:].partition("}")
        return ns, name
    return SVG_NS, tag


def _normalize_tree(txt: str) -> str:
    root = ET.fromstring(txt)
    if _local(root.tag)[1] != "svg":
        raise ValueError("not an svg")
    used = set(re.findall(r"url\(\s*#([^)\s]+)\s*\)", txt)) | set(re.findall(r'href="#([^"]+)"', txt))

    def clean(el, in_mask: bool):
        for ch in list(el):
            if not isinstance(ch.tag, str):             # comments and processing instructions
                el.remove(ch)
                continue
            ns, name = _local(ch.tag)
            if ns not in KEEP_NS or name in DROP_TAGS:
                el.remove(ch)
                continue
            clean(ch, in_mask or name == "mask")
        for k in list(el.attrib):
            ns, name = _local(k)
            v = el.attrib[k]
            if ns not in KEEP_NS or name.lower().startswith("on"):
                del el.attrib[k]
            elif name == "id" and v not in used:
                del el.attrib[k]
            elif name in ("fill", "stroke") and not in_mask:
                el.attrib[k] = _colour(v)
            elif name == "style" and not in_mask:
                el.attrib[k] = _style(v)
            elif ns == XLINK_NS and name == "href" and not v.startswith("#"):
                del el.attrib[k]                        # no outside references
            elif name == "href" and not v.startswith("#"):
                del el.attrib[k]

    clean(root, False)
    w, h = _num(root.get("width")), _num(root.get("height"))
    if not root.get("viewBox") and w and h:
        root.set("viewBox", f"0 0 {w:g} {h:g}")
    root.attrib.pop("width", None)
    root.attrib.pop("height", None)
    if "fill" not in root.attrib and "fill:" not in (root.get("style") or ""):
        root.set("fill", "currentColor")                # the default fill is black, which would not recolour
    if not root.tag.startswith("{"):
        root.set("xmlns", SVG_NS)
    return ET.tostring(root, encoding="unicode", short_empty_elements=True)


def _normalize_text(txt: str) -> str:
    """The same steps with regular expressions, for SVG that the XML parser refuses."""
    txt = re.sub(r"<(metadata|script|title|desc)\b.*?</\1\s*>", "", txt, flags=re.S | re.I)
    txt = re.sub(r"<(metadata|script|title|desc)\b[^>]*/>", "", txt, flags=re.I)
    txt = re.sub(r"\son\w+\s*=\s*(\"[^\"]*\"|'[^']*')", "", txt)
    used = set(re.findall(r"url\(\s*#([^)\s]+)\s*\)", txt))
    txt = re.sub(r'\sid="([^"]*)"', lambda m: m.group(0) if m.group(1) in used else "", txt)
    txt = re.sub(r'\b(fill|stroke)="([^"]*)"', lambda m: f'{m.group(1)}="{_colour(m.group(2))}"', txt)
    txt = re.sub(r'style="([^"]*)"', lambda m: f'style="{_style(m.group(1))}"', txt)
    head = re.search(r"<svg\b[^>]*>", txt, flags=re.I)
    if head:
        tag = head.group(0)
        w = re.search(r'\swidth="([^"]*)"', tag)
        h = re.search(r'\sheight="([^"]*)"', tag)
        new = re.sub(r'\s(width|height)="[^"]*"', "", tag)
        if "viewBox" not in new and w and h and _num(w.group(1)) and _num(h.group(1)):
            new = new[:4] + f' viewBox="0 0 {_num(w.group(1)):g} {_num(h.group(1)):g}"' + new[4:]
        if " fill=" not in new:
            new = new[:4] + ' fill="currentColor"' + new[4:]
        if "xmlns=" not in new:
            new = new[:4] + f' xmlns="{SVG_NS}"' + new[4:]
        txt = txt[:head.start()] + new + txt[head.end():]
    return txt.strip()


def normalize(svg: str) -> str:
    """The icon made recolourable: every fill and stroke colour (none and transparent kept) becomes currentColor,
    width and height give way to the viewBox, and comments, metadata, scripts, event handlers, outside links and
    ids nothing refers to are removed. Ids that a clip path or gradient uses stay, so the drawing does not break."""
    txt = re.sub(r"<!--.*?-->", "", svg or "", flags=re.S)
    txt = re.sub(r"<\?xml[^>]*\?>", "", txt)
    txt = re.sub(r"<!DOCTYPE[^>]*(\[.*?\])?\s*>", "", txt, flags=re.S | re.I).strip()
    if not txt:
        return ""
    try:
        return _normalize_tree(txt)
    except (ET.ParseError, ValueError):
        return _normalize_text(txt)


def _hex(color_hex: str) -> str:
    """'currentColor', or the colour as '#RRGGBB' (accepts 'RRGGBB', '#RGB' and '#RRGGBB')."""
    c = (color_hex or "currentColor").strip()
    if c.lower() == "currentcolor":
        return "currentColor"
    c = c.lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{3}", c):
        c = "".join(ch * 2 for ch in c)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", c):
        raise ValueError(f"not a hex colour: {color_hex!r}")
    return "#" + c.upper()


def colour(svg: str, color_hex: str) -> str:
    """A normalised SVG drawn in one colour (PowerPoint does not resolve currentColor)."""
    c = _hex(color_hex)
    return svg if c == "currentColor" else svg.replace("currentColor", c)


# ------------------------------------------------------------------ sets and licences
def _IC():
    from engines import icons as IC
    return IC


@lru_cache(maxsize=1)
def _set_info() -> dict:
    try:
        return {s["set"]: s for s in _IC().sets()}
    except Exception:                                  # noqa: BLE001 - no icon library: nothing to look up
        return {}


def license_of(set_name: str) -> str:
    """The licence the set ships with (engines/icons SETS), or 'see set'."""
    return (_set_info().get(set_name) or {}).get("license") or SEE_SET


def _words(words) -> tuple[str, ...]:
    seen: dict = {}
    for w in words or []:
        t = re.sub(r"\s+", " ", str(w or "")).strip().lower()
        if t:
            seen.setdefault(t, None)
    return tuple(seen)


@lru_cache(maxsize=64)
def _deck_set(words: tuple, style: str | None) -> str:
    IC = _IC()
    if not words:
        return IC.search_sets(style)[0] if style else IC.DEFAULT_SET
    return IC.best_set(list(words), style=style)


def deck_set(words: list[str], style: str | None = None) -> str:
    """The one set for a whole deck: the set (each family's main style, or its `style` set: "outline", "filled",
    "duotone") whose best icons fit the deck's meanings best (engines.icons.best_set). The same words give the same
    set; repeats and case do not matter."""
    return _deck_set(_words(words), (style or None) and str(style).strip().lower())


# ------------------------------------------------------------------ get
def _resolve(query: str, set_name: str | None) -> tuple[str, str] | None:
    """(set, name) for an icon id ("tabler:coin"), an exact name in the set, or the best search hit."""
    IC = _IC()
    q = (query or "").strip()
    if not q:
        return None
    if ":" in q and set_name is None:
        s, n = q.split(":", 1)
        s = s.strip().lower()
        if s in IC.SETS:
            got = IC._lookup(n.strip().lower(), s)
            return (s, got) if got else None
    s = set_name.strip().lower() if set_name else None
    if s is not None and s not in IC.SETS:
        return None
    if s:
        exact = IC._lookup(q.lower().replace(" ", "-"), s)
        if exact:
            return s, exact
    hits = IC.search(q, set=s, limit=1)
    return (hits[0]["set"], hits[0]["name"]) if hits else None


def _write(p: Path, data: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.stem + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, p)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _png(svg: str, c: str, px: int) -> bytes | None:
    """The icon as a transparent PNG, drawn with Pillow (engines/icons/raster.py), or None when that fails."""
    try:
        from engines.icons.raster import png_bytes
        return png_bytes(svg, "000000" if c == "currentColor" else c.lstrip("#"), int(px))
    except Exception as e:                             # noqa: BLE001 - the SVG alone still works
        log.debug("icon png failed: %s", e)
        return None


def cache_dir() -> Path:
    return kb.cache_dir() / "icons"


def get(query: str, set_name: str | None = None, color_hex: str = "currentColor", px: int = 96) -> dict | None:
    """The icon for `query` (an icon id "<set>:<name>", a name, or words such as "supply chain"), in `set_name` when
    given. Returns {"icon_id", "set", "name", "svg", "path", "png", "license", "cached"} or None when nothing fits.
    `svg` is normalised and drawn in `color_hex` (currentColor keeps it recolourable); `path` is the cached SVG file
    and `png` a PNG of px square beside it (None when it cannot be drawn)."""
    got = _resolve(query, set_name)
    if not got:
        return None
    s, name = got
    raw = _IC().svg(name, s)
    if not raw:
        return None
    c = _hex(color_hex)
    px = max(8, min(int(px or 96), 2048))
    icon_id = f"{s}:{name}"
    key = I.canon_id([icon_id, c, px])
    folder = cache_dir() / key[:2]
    svg_p = folder / f"{key}.svg"
    png_p = folder / f"{key}.png"
    cached = svg_p.is_file()
    if cached:
        text = svg_p.read_text(encoding="utf-8")
    else:
        text = colour(normalize(raw), c)
        with _LOCK:
            _write(svg_p, text.encode("utf-8"))
            data = _png(text, c, px)
            if data:
                _write(png_p, data)
    return {"icon_id": icon_id, "set": s, "name": name, "svg": text, "path": svg_p,
            "png": png_p if png_p.is_file() else None, "license": license_of(s), "cached": cached}


def one_set_ok(icon_ids: list[str]) -> bool:
    """True when every icon id ("<set>:<name>") names the same set. An id without a set fails; no icons pass."""
    sets_ = set()
    for i in icon_ids or []:
        s, sep, n = str(i or "").partition(":")
        if not sep or not s or not n:
            return False
        sets_.add(s.strip().lower())
    return len(sets_) <= 1
