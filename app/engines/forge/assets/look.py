"""Looking at the registry: thumbnails of library items and contact sheets with each asset's anchors drawn as coloured
boxes (and a part's own box), so a person can check what the registry read. Writes only to kb.cache_dir() or the
folder it is given."""
from __future__ import annotations

import json
from pathlib import Path

from .. import kb
from . import registry as RG

COLOURS = {"title": "#000000", "body": "#1f77b4", "label": "#2ca02c", "number": "#ff7f0e", "kpi_value": "#d62728",
           "kpi_label": "#9467bd", "picture": "#e377c2", "icon": "#17becf", "chart": "#8c564b", "table": "#bcbd22"}


def thumb_dir() -> Path:
    return kb.cache_dir() / "thumbs"


def thumbs(items: list[str], width: int = 480) -> dict[str, Path]:
    """{item: thumbnail} for library and house items, made with LibreOffice when missing."""
    from .. import component as CP
    from ..kb_ingest import thumbnails
    RG.register_paths()
    out, need = {}, []
    for it in items:
        t = thumb_dir() / f"{it}.webp"
        if t.is_file():
            out[it] = t
            continue
        p = CP._path(it)
        if p is not None:
            need.append(Path(p))
    if need:
        got = thumbnails(need, thumb_dir(), width=width)
        for p in need:
            stem = p.stem
            if stem in got:
                item = next((it for it in items if CP._path(it) == p), stem)
                if (thumb_dir() / f"{stem}.webp") != (thumb_dir() / f"{item}.webp") and got[stem].exists():
                    got[stem].rename(thumb_dir() / f"{item}.webp")
                out[item] = thumb_dir() / f"{item}.webp"
    return out


def tile(aid: str, w: int = 400):
    """One asset as an image: its item's thumbnail, the part's box, the anchors as coloured boxes, a caption."""
    from PIL import Image, ImageDraw
    a = RG.asset(aid)
    if not a:
        return None
    rec = RG.recipe(aid) or {}
    item = a.get("item")
    t = thumbs([item]).get(item) if item else None
    h = int(w * 0.5625)
    im = Image.new("RGB", (w, h + 34), "white")
    if t:
        th = Image.open(t).convert("RGB")
        th = th.resize((w, int(th.height * w / th.width)))
        h = th.height
        im = Image.new("RGB", (w, h + 34), "white")
        im.paste(th, (0, 0))
    d = ImageDraw.Draw(im)
    W, H = rec.get("W") or 1, rec.get("H") or 1
    sx, sy = w / W, h / H
    bb = json.loads(a["bbox"]) if a.get("bbox") else rec.get("bbox") or [0, 0, W, H]
    if a["level"] in ("part", "unit"):
        d.rectangle([bb[0] * sx, bb[1] * sy, (bb[0] + bb[2]) * sx, (bb[1] + bb[3]) * sy], outline="#ff00ff", width=3)
    for x in RG.anchors_of(aid):
        x0, y0 = (bb[0] + x["x"] * bb[2]) * sx, (bb[1] + x["y"] * bb[3]) * sy
        d.rectangle([x0, y0, x0 + x["w"] * bb[2] * sx, y0 + x["h"] * bb[3] * sy], outline=COLOURS.get(x["role"], "#444"),
                    width=2)
    cap = f"{aid[:8]} {a['level']} {a['job']} n={a['count']} {a.get('count_range') or ''}"
    d.text((4, h + 4), cap, fill="black")
    d.text((4, h + 18), (item or "")[-48:], fill="#666")
    return im


def sheet(aids: list[str], out: Path, cols: int = 6, w: int = 400) -> Path:
    from PIL import Image, ImageDraw
    tiles = [t for t in (tile(a, w) for a in aids) if t is not None]
    th = max((t.height for t in tiles), default=260)
    rows = max(1, (len(tiles) + cols - 1) // cols)
    im = Image.new("RGB", (cols * (w + 6), rows * (th + 6) + 24), "#dddddd")
    for i, t in enumerate(tiles):
        im.paste(t, ((i % cols) * (w + 6), (i // cols) * (th + 6) + 24))
    d = ImageDraw.Draw(im)
    d.text((6, 4), "anchors: " + ", ".join(f"{k}" for k in COLOURS) + "  (magenta: the part or unit)", fill="black")
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    return out
