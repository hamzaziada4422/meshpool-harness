"""Measured checks on a picture the agent drew itself (PIL, matplotlib, an HTML screenshot): what can be told from the
pixels without reading the text.

Release report, Nov 2026: a slide drawn with Python as a PNG went through 15 rounds where the agent said "no gray
text" over pictures that plainly had gray text, after the user set "no gray text ever". A model looking at its own
picture is not a check. gray_text() is: it finds text set in a gray, from the pixels, and says where.

How: a pixel is gray when it is neutral (channels within 28 of each other) and mid-light (luminance 70 to 185). The
soft edge of black text is gray too, so a gray pixel next to a dark one (luminance under 60) does not count, and
neither do gray areas wider than a text stroke (a gray panel, a thick bar). Small black text drawn thin is gray all
through, so a place whose darkest ink (5th percentile) is near-black (luminance under 50) is not gray text. What is left is counted in 32-pixel cells;
a cell holds text when its gray pixels spread over at least 5 rows and 5 columns and are dense enough not to be a thin
line. Cells of text side by side make one finding, kept when it is at least two cells and wider than tall (a line of
text is; a gray ring or icon is not). Numpy and Pillow only; about 0.1 s for a 1920x1080 picture.
"""
from __future__ import annotations

from pathlib import Path

CELL = 32
MAX_SIDE = 2400                     # a larger picture is scaled down first: strokes stay a few pixels wide


def _load(path):
    import numpy as np
    from PIL import Image, ImageFilter
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im)
    im = im.convert("RGB")
    if max(im.size) > MAX_SIDE:
        k = MAX_SIDE / max(im.size)
        im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
    a = np.asarray(im).astype(np.int16)
    return a, im.size


def _masks(a):
    import numpy as np
    from PIL import Image, ImageFilter
    lum = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    chroma = a.max(axis=2) - a.min(axis=2)
    gray = (chroma <= 28) & (lum >= 70) & (lum <= 185)
    dark = lum < 60

    def img(m):
        return Image.fromarray((m * 255).astype("uint8"))

    def arr(i):
        return np.asarray(i) > 127
    near_dark = arr(img(dark).filter(ImageFilter.MaxFilter(3)))
    wide = arr(img(gray).filter(ImageFilter.MinFilter(7)).filter(ImageFilter.MaxFilter(9)))   # areas, not strokes
    return gray & ~near_dark & ~wide, lum


def gray_text(path) -> list[dict]:
    """Places in the picture where text is set in a gray: [{"x0", "y0", "x1", "y1"} as shares of the width and height,
    "cells": how many 32-pixel cells of text}], largest first. [] when there is none or the picture cannot be read."""
    try:
        import numpy as np
        a, (w, h) = _load(path)
        cand, lum = _masks(a)
    except Exception:  # noqa: BLE001 - not a picture Pillow reads: nothing measured
        return []
    rows_n, cols_n = (h + CELL - 1) // CELL, (w + CELL - 1) // CELL
    text = np.zeros((rows_n, cols_n), bool)
    for i in range(rows_n):
        for j in range(cols_n):
            c = cand[i * CELL:(i + 1) * CELL, j * CELL:(j + 1) * CELL]
            n = int(c.sum())
            if n < 14:
                continue
            ys, xs = c.any(axis=1).sum(), c.any(axis=0).sum()
            if ys >= 5 and xs >= 5 and n >= 1.6 * max(ys, xs):
                text[i, j] = True
    # cells of text that touch (8 ways) make one place; a lone cell is noise (an icon's edge, a stray mark)
    seen = np.zeros_like(text)
    out = []
    for i in range(rows_n):
        for j in range(cols_n):
            if not text[i, j] or seen[i, j]:
                continue
            stack, cells = [(i, j)], []
            seen[i, j] = True
            while stack:
                y, x = stack.pop()
                cells.append((y, x))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        yy, xx = y + dy, x + dx
                        if 0 <= yy < rows_n and 0 <= xx < cols_n and text[yy, xx] and not seen[yy, xx]:
                            seen[yy, xx] = True
                            stack.append((yy, xx))
            ys = [c[0] for c in cells]
            xs = [c[1] for c in cells]
            if len(cells) < 2 or (max(xs) - min(xs) + 1) < 1.8 * (max(ys) - min(ys) + 1):
                continue                     # text runs wider than tall; a ring or an icon drawn in gray does not
            box = lum[min(ys) * CELL:(max(ys) + 1) * CELL, min(xs) * CELL:(max(xs) + 1) * CELL]
            ink = box[box < 200]
            if ink.size and np.percentile(ink, 5) < 50:
                continue                     # its darkest ink is black: small black text drawn thin, not gray text
            out.append({"x0": round(min(xs) * CELL / w, 3), "y0": round(min(ys) * CELL / h, 3),
                        "x1": round(min(1.0, (max(xs) + 1) * CELL / w), 3),
                        "y1": round(min(1.0, (max(ys) + 1) * CELL / h), 3), "cells": len(cells)})
    return sorted(out, key=lambda r: -r["cells"])


def where(r: dict) -> str:
    """"top left", "middle", "bottom right" ... for a place gray_text() found."""
    cx, cy = (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2
    v = "top" if cy < 0.34 else "bottom" if cy > 0.66 else "middle"
    hz = "left" if cx < 0.34 else "right" if cx > 0.66 else ""
    return (v + " " + hz).strip() if hz or v != "middle" else "middle"


def gray_text_lines(path, limit: int = 4) -> list[str]:
    """The findings in plain words, for the look step."""
    got = gray_text(path)
    name = Path(str(path)).name
    return [f"{name}: text in gray at the {where(r)} (about {int(r['x0'] * 100)}% to {int(r['x1'] * 100)}% across, "
            f"{int(r['y0'] * 100)}% to {int(r['y1'] * 100)}% down)" for r in got[:limit]]
