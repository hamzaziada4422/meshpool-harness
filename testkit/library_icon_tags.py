"""Compute search tags for the slide library's icons, with no model and no network.

    python testkit/library_icon_tags.py                      # dry run on the built-in library: prints counts and samples
    python testkit/library_icon_tags.py --write PATH        # update the icons.tags column of that labels.sqlite
    python testkit/library_icon_tags.py --db PATH           # read another labels.sqlite (default: the built-in one)

Tags come from app/engines/forge/icon_tags.py (name, words, folder meaning, keyword map, Lucide and Tabler synonyms).
It also counts the PNG and EMF icons, which meshpool keeps but does not draw. potrace is not run: when it is on the
PATH the script says so, and still only counts. A PNG is called simple when it has few colours and mostly one hue.
"""
from __future__ import annotations

import argparse
import colorsys
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
sys.path.insert(0, str(APP))
LIB = APP / "engines" / "forge" / "data" / "slide-library"

from engines.forge.icon_tags import tags_for  # noqa: E402


def compute(db: Path) -> list[tuple[str, str]]:
    """[(id, tags)] for every icon of the library at db, in id order."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT id, name, words, category FROM icons ORDER BY id").fetchall()
    finally:
        con.close()
    return [(i, " ".join(tags_for(n or "", w or "", c or ""))) for i, n, w, c in rows]


def write(db: Path, tags: list[tuple[str, str]]) -> int:
    con = sqlite3.connect(db)
    try:
        con.executemany("UPDATE icons SET tags = ? WHERE id = ?", [(t, i) for i, t in tags])
        con.commit()
    finally:
        con.close()
    return len(tags)


def png_is_simple(path: Path) -> bool:
    """Few colours and mostly one hue (greys count as one hue): a PNG that could become one-colour vector art."""
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    im.thumbnail((96, 96))
    px = [p for p in im.convert("RGBA").tobytes() and zip(*[iter(im.tobytes())] * 4) if p[3] > 40]
    if not px:
        return False
    q = {(r // 32, g // 32, b // 32) for r, g, b, _ in px}
    if len(q) > 6:
        return False
    hues = []
    for r, g, b, _ in px:
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s > 0.25 and v > 0.2:
            hues.append(h)
    if len(hues) < 0.1 * len(px):
        return True                                       # black, white and greys
    bins = [0] * 12
    for h in hues:
        bins[int(h * 12) % 12] += 1
    return max(bins[i] + bins[(i + 1) % 12] for i in range(12)) >= 0.9 * len(hues)


def raster_report(db: Path, root: Path) -> dict:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT kind, file FROM icons WHERE kind IN ('png','emf')").fetchall()
    finally:
        con.close()
    png = [root / f for k, f in rows if k == "png"]
    emf = [f for k, f in rows if k == "emf"]
    simple = 0
    for p in png:
        try:
            simple += png_is_simple(p)
        except Exception:                                  # noqa: BLE001 - an unreadable PNG is not simple
            pass
    return {"png": len(png), "emf": len(emf), "png_simple": simple, "potrace": bool(shutil.which("potrace"))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", default=str(LIB / "library" / "labels.sqlite"))
    ap.add_argument("--write", metavar="PATH", help="update icons.tags in this labels.sqlite")
    a = ap.parse_args(argv)
    db = Path(a.db)
    tags = compute(db)
    print(f"icons: {len(tags)}; with tags: {sum(1 for _, t in tags if t)}; "
          f"mean tags per icon: {sum(len(t.split()) for _, t in tags) / max(1, len(tags)):.1f}")
    rep = raster_report(db, db.parent.parent)
    print(f"PNG icons: {rep['png']}, simple one-colour: {rep['png_simple']}; EMF icons: {rep['emf']} (not read); "
          f"potrace {'found, not run' if rep['potrace'] else 'not installed, nothing converted'}")
    if a.write:
        n = write(Path(a.write), tags)
        print(f"wrote tags for {n} icons to {a.write}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
