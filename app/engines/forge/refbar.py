"""The quality bar: reference decks a deck is held against.

A reference is a deck (pptx or pdf) the user says "our decks must look like this". It is stored on this computer under
<meshpool home>/refbar/refs/<id>/ (the file, its rendered pages as small PNGs and a profile). Nothing leaves the
computer from here: when a deck is graded, review.py may show the configured model the rendered PAGE IMAGES of the
slide and its nearest reference pages, on the same path and under the same switch as the partner review (a model that
cannot read images is sent nothing).

With no reference of the user's the built-in bar is used: synthetic exemplar slides drawn by this engine
(refbar_default/, regenerated with `python -m engines.forge.refbar --rebuild-default`), never anyone's documents.

The profile is simple and explainable. For every body page it measures, on the rendered picture:
  fill        share of the body area that has content (the empty-page test: a slide of two numbers fails here)
  containers  share of the coloured area that is flat panels, header bands and tiles rather than text on the page
  elements    number of distinct filled blocks (panels, tiles, bars, badges)
  text        share of the body area that is lettering
  palette     the main colours; fonts (pptx files): the typefaces used
A bar is the band the reference pages sit in on each of the four numbers. A slide is graded by how far it falls
outside the band, in plain words ("the page is half empty", "nothing is in a panel or tile").

    P = profile_page(png)                       one page
    bar = bar_profile(pages)                    the band of a set of pages
    g = grade_page(P, bar)                      {"score": 0-100, "ok": bool, "problems": [...], "distance": ...}
    near = nearest(P, ref_pages, 3)             the closest reference pages (for the model's comparison)
"""
from __future__ import annotations

import json
import re
import shutil
import statistics
import uuid
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except Exception:  # noqa: BLE001 - a build without numpy cannot profile; the review then runs without a bar
    np = None

EXTS = (".pptx", ".pdf")
MAX_BYTES = 80_000_000
MAX_PAGES = 60
PAGE_W = 800                     # width of the stored reference page pictures
PROFILE_W = 480                  # width a page is measured at
TOP, BOTTOM = 0.17, 0.92         # the body of a page: under the title band, above the footer
GRID = (32, 16)                  # cells across and down the body for the fill measure
READY = 60                       # profile score a slide must reach
CONTAINER_FLOOR = 0.1            # a slide with less than this share of its colour in panels or tiles is never ready
FLOOR = 0.5                      # a slide filling less than this share of the lowest reference is never ready
MODEL_OK = 7                     # the model's score (1-10) a slide must reach when a model judged it
WEIGHTS = {"fill": 0.4, "containers": 0.3, "elements": 0.2, "text": 0.1}
METRICS = tuple(WEIGHTS)
DEFAULT_DIR = Path(__file__).with_name("refbar_default")   # synthetic exemplars drawn by forge, kept out of data/
NON_CONTENT = {"cover", "section_divider", "appendix_divider", "end", "toc", "contents", "agenda"}


# ------------------------------------------------------------------ one page
def _arr(img) -> "np.ndarray":
    im = img.convert("RGB")
    if im.width != PROFILE_W:
        im = im.resize((PROFILE_W, max(1, round(im.height * PROFILE_W / im.width))), Image.BILINEAR)
    return np.asarray(im, dtype=np.int16)


def _components(mask: "np.ndarray", min_cells: int) -> int:
    """Connected blocks (4-neighbour) of at least min_cells in a small boolean grid."""
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    n = 0
    for y in range(h):
        for x in range(w):
            if not mask[y, x] or seen[y, x]:
                continue
            stack, size = [(y, x)], 0
            seen[y, x] = True
            while stack:
                cy, cx = stack.pop()
                size += 1
                for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
            if size >= min_cells:
                n += 1
    return n


def _hex(c) -> str:
    return "%02X%02X%02X" % tuple(int(v) for v in c)


def profile_page(img) -> dict:
    """The profile of one rendered page (a PIL image or a path). Deterministic."""
    if np is None:
        raise RuntimeError("numpy is not available")
    if not hasattr(img, "convert"):
        img = Image.open(img)
    a = _arr(img)
    h, w, _ = a.shape
    y0, y1 = int(h * TOP), int(h * BOTTOM)
    body = a[y0:y1]
    bh, bw, _ = body.shape
    q = (body // 8).reshape(-1, 3)                                    # the background: the commonest colour
    keys = q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]
    vals, counts = np.unique(keys, return_counts=True)
    top = int(vals[counts.argmax()])
    bg = np.array([top // 1024, (top // 32) % 32, top % 32]) * 8 + 4
    diff = np.abs(body - bg).max(axis=2)
    ink = diff >= 8
    gx = np.abs(np.diff(body, axis=1)).max(axis=2)
    gy = np.abs(np.diff(body, axis=0)).max(axis=2)
    grad = np.zeros((bh, bw), dtype=np.int16)
    grad[:, 1:] = np.maximum(grad[:, 1:], gx)
    grad[1:, :] = np.maximum(grad[1:, :], gy)
    flat = ink & (grad <= 5)                                          # filled areas: panels, bands, tiles, bars
    textlike = ink & ~flat                                            # edges: lettering and thin lines
    cx, cy = GRID
    hs = np.array_split(np.arange(bh), cy)
    ws = np.array_split(np.arange(bw), cx)
    occ = 0
    cells = np.zeros((cy, cx), dtype=bool)
    for j, rows in enumerate(hs):
        for i, cols in enumerate(ws):
            if ink[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1].mean() > 0.03:
                cells[j, i] = True
                occ += 1
    gh, gw = 54, 96                                                   # blocks: flat areas on a coarse grid
    bs = np.array_split(np.arange(bh), gh)
    cs = np.array_split(np.arange(bw), gw)
    fg = np.zeros((gh, gw), dtype=bool)
    for j, rows in enumerate(bs):
        for i, cols in enumerate(cs):
            fg[j, i] = flat[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1].mean() > 0.6
    px = max(1, bh * bw)
    inkc = int(ink.sum())
    pal = ink & (np.abs(body - body.mean(axis=2, keepdims=True)).max(axis=2) > 18)       # coloured, not grey
    colours = []
    if pal.any():
        qq = (body[pal] // 24)
        k2 = qq[:, 0] * 100 + qq[:, 1] * 10 + qq[:, 2]
        v2, c2 = np.unique(k2, return_counts=True)
        for idx in c2.argsort()[::-1][:4]:
            sel = k2 == v2[idx]
            colours.append({"hex": _hex(np.median(body[pal][sel], axis=0)), "share": round(float(c2[idx]) / pal.sum(), 3)})
    return {"fill": round(occ / (cx * cy), 3),
            "containers": round(float(flat.sum()) / inkc, 3) if inkc > 200 else 0.0,
            "elements": _components(fg, 4),
            "text": round(float(textlike.sum()) / px, 4),
            "background": _hex(bg), "palette": colours}


# ------------------------------------------------------------------ a bar
def _q(vals: list[float], p: float) -> float:
    s = sorted(vals)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(len(s) - 1, int(k) + 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def bar_profile(pages: list[dict]) -> dict:
    """The band the pages sit in: per number the 15th and 85th percentile and the median, plus the commonest colours
    and fonts. Pages without body content (a cover, a divider: fill under 0.25) are left out of the band."""
    body = [p for p in pages if p.get("fill", 0) >= 0.25] or list(pages)
    if not body:
        raise ValueError("no pages to build a bar from")
    out = {"n": len(body), "pages_seen": len(pages)}
    for m in METRICS:
        v = [float(p[m]) for p in body]
        out[m] = {"lo": round(_q(v, 0.15), 4), "hi": round(_q(v, 0.85), 4), "median": round(statistics.median(v), 4)}
    pal: dict[str, float] = {}
    for p in body:
        for c in p.get("palette") or []:
            pal[c["hex"]] = pal.get(c["hex"], 0) + c["share"]
    tot = sum(pal.values()) or 1
    out["palette"] = [{"hex": k, "share": round(v / tot, 3)} for k, v in sorted(pal.items(), key=lambda kv: -kv[1])[:6]]
    fonts: dict[str, int] = {}
    for p in pages:
        for f in p.get("fonts") or []:
            fonts[f] = fonts.get(f, 0) + 1
    out["fonts"] = [f for f, _ in sorted(fonts.items(), key=lambda kv: -kv[1])[:4]]
    return out


def _band_score(v: float, b: dict, metric: str = "fill") -> float:
    """1.0 inside the band, falling to 0 at one band width (at least half the median) outside it. Only the bad side
    counts: more fill, more panels and more elements than the references is never a fault; less text never is."""
    lo, hi, med = b["lo"], b["hi"], b["median"]
    if lo <= v <= hi:
        return 1.0
    if metric == "text" and v < lo or metric != "text" and v > hi:
        return 1.0
    width = max(hi - lo, 0.5 * abs(med), 1e-3)
    d = (lo - v) if v < lo else (v - hi)
    return max(0.0, 1.0 - d / width)


WORDS = {   # what each shortfall is called, in the words a banker would use to a colleague
    "fill": ("The page is {pct} empty: the body does not run edge to edge under the title.",
             "Fill the body area: add the exhibit, the evidence and the takeaway, or merge this slide into its neighbour."),
    "containers": ("Nothing sits in a panel or tile: the content is printed on the page.",
                   "Put each block in a bordered panel with a filled header band, and show figures in framed tiles."),
    "elements": ("Too few visual elements for a page of this kind.",
                 "Add a chart, a row of KPI tiles or a process band beside the text."),
    "text": ("Too much text for the space.", "Cut to the points that carry the number; move the rest to a panel or the notes."),
}


SLACK = {"fill": 0.88, "containers": 0.6, "elements": 0.6}      # a slide may sit a little below the band's low edge
STRUCTURE = ("fill", "containers")                               # shortfalls here make a slide not ready by themselves


def _allowed(bar: dict) -> dict:
    out = {m: dict(bar[m]) for m in METRICS}
    for m, k in SLACK.items():
        out[m]["lo"] = round(out[m]["lo"] * k, 4)
    out["text"]["hi"] = round(out["text"]["hi"] * 1.15, 4)
    return out


def grade_page(prof: dict, bar: dict) -> dict:
    """Grade one page profile against a bar: {"score": 0-100, "ok", "problems": [...], "fixes": [...], "parts": {...}}.
    Not ready when the score is under READY, the page is nearly empty, almost nothing is in a panel or tile, or the
    page is clearly short on fill or containers (the structure the references share). Too few elements or too much
    text are named only when the slide is not ready for another reason or the score is low."""
    band = _allowed(bar)
    parts = {m: round(_band_score(float(prof[m]), band[m], m), 3) for m in METRICS}
    score = round(100 * sum(WEIGHTS[m] * parts[m] for m in METRICS))
    fill, _floor = float(prof["fill"]), band["fill"]["lo"]
    short = [m for m in METRICS if parts[m] < 0.7 and (float(prof[m]) > band[m]["hi"] if m == "text"
                                                         else float(prof[m]) < band[m]["lo"])]
    useless = fill < FLOOR * bar["fill"]["lo"]
    bare = float(prof["containers"]) < CONTAINER_FLOOR
    ok = score >= READY and not useless and not bare and not any(m in STRUCTURE for m in short)
    if bare and "containers" not in short:
        short.append("containers")
    if useless and "fill" not in short:
        short.append("fill")
    problems, fixes = [], []
    for m in METRICS:
        if m in short and (m in STRUCTURE or not ok or score < READY + 15):
            pr, fx = WORDS[m]
            problems.append(pr.format(pct=f"{round((1 - fill) * 100)}%"))
            fixes.append(fx)
    if not ok and not problems:
        problems.append("The slide is well short of the reference pages in density and structure.")
        fixes.append("Give it the structure of the reference pages: framed blocks, a real exhibit, a takeaway.")
    return {"score": score, "ok": ok, "problems": problems, "fixes": fixes, "parts": parts}


def distance(p: dict, q: dict) -> float:
    """How far apart two page profiles are (smaller is closer); fill, containers, elements and text, scaled."""
    return (abs(p["fill"] - q["fill"]) / 0.3 + abs(p["containers"] - q["containers"]) / 0.4
            + abs(p["elements"] - q["elements"]) / 8 + abs(p["text"] - q["text"]) / 0.08)


def nearest(prof: dict, ref_pages: list[dict], k: int = 3) -> list[dict]:
    """The k reference pages (dicts with a "profile" and whatever else the caller keeps, e.g. a "png" path) closest
    to prof. Pages with no body content are not offered."""
    cand = [r for r in ref_pages if (r.get("profile") or {}).get("fill", 0) >= 0.25]
    return sorted(cand, key=lambda r: distance(prof, r["profile"]))[:k]


# ------------------------------------------------------------------ rendering
def render_pages(path: str, out_dir: Path, width: int = PAGE_W, max_pages: int = MAX_PAGES) -> list[Path]:
    """PNG pages of a pptx (through LibreOffice) or pdf. Raises ValueError with a plain message."""
    import pypdfium2 as pdfium
    p = Path(path)
    out_dir.mkdir(parents=True, exist_ok=True)
    pdf = p
    if p.suffix.lower() == ".pptx":
        from .common import soffice_convert
        try:
            pdf = Path(soffice_convert(str(p), "pdf", str(out_dir)))
        except Exception as e:  # noqa: BLE001
            raise ValueError("That deck could not be drawn here, so it cannot be used as a reference.") from e
    from meshpool_harness import pdfium_lock as PL
    with PL.LOCK:                                   # PDFium is not thread-safe: the app-wide lock
        try:
            doc = pdfium.PdfDocument(str(pdf))
        except Exception as e:  # noqa: BLE001
            raise ValueError("That PDF is damaged or protected, so it cannot be used as a reference.") from e
        res = []
        try:
            for i in range(min(len(doc), max_pages)):
                pg = doc[i]
                try:
                    f = out_dir / f"p{i + 1:02d}.png"
                    PL.page_image(pg, scale=width / pg.get_width()).save(f, optimize=True)
                finally:
                    pg.close()
                res.append(f)
        finally:
            doc.close()
    return res


def pptx_fonts(path: str) -> list[str]:
    """Typefaces named in a pptx (theme and runs), commonest first. Empty for a pdf."""
    import zipfile
    if not str(path).lower().endswith(".pptx"):
        return []
    count: dict[str, int] = {}
    try:
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if re.match(r"ppt/(slides/slide|theme/theme)\d+\.xml$", n):
                    for f in re.findall(r'<a:latin typeface="([^"+][^"]*)"', z.read(n).decode("utf-8", "replace")):
                        count[f] = count.get(f, 0) + 1
    except (OSError, zipfile.BadZipFile):
        return []
    return [f for f, _ in sorted(count.items(), key=lambda kv: -kv[1])[:4]]


# ------------------------------------------------------------------ storage
def store_dir(create: bool = True) -> Path:
    from meshpool_harness import config as C
    d = C.home() / "refbar" / "refs"
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def _meta(d: Path) -> dict | None:
    try:
        return json.loads((d / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def add_reference(src: str, name: str | None = None) -> dict:
    """Keep a deck (pptx or pdf) as part of the bar. Stored under the meshpool home; returns its record."""
    if np is None:
        raise ValueError("This install cannot measure pages, so a reference cannot be added.")
    p = Path(src)
    if p.suffix.lower() not in EXTS:
        raise ValueError("A reference is a PowerPoint (.pptx) or PDF file.")
    if not p.is_file():
        raise ValueError("That file is gone.")
    if p.stat().st_size > MAX_BYTES:
        raise ValueError("That file is larger than 80 MB. Use a shorter extract.")
    rid = uuid.uuid4().hex[:10]
    d = store_dir() / rid
    try:
        d.mkdir(parents=True)
        shutil.copy2(p, d / ("source" + p.suffix.lower()))
        pages = render_pages(str(d / ("source" + p.suffix.lower())), d / "pages")
        for f in d.glob("pages/*.pdf"):
            f.unlink()
        profs = [profile_page(f) for f in pages]
        fonts = pptx_fonts(str(p))
        for pr in profs:
            pr["fonts"] = fonts
        rec = {"id": rid, "name": (name or p.stem)[:80], "kind": p.suffix.lower().lstrip("."), "pages": len(pages),
               "added": __import__("time").strftime("%Y-%m-%d"), "bar": bar_profile(profs)}
        (d / "profiles.json").write_text(json.dumps(profs), encoding="utf-8")
        (d / "meta.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
        return rec
    except BaseException:
        shutil.rmtree(d, ignore_errors=True)
        raise


def remove_reference(rid: str) -> bool:
    if not re.fullmatch(r"[0-9a-f]{10}", rid or ""):
        return False
    d = store_dir(create=False) / rid
    if d.is_dir():
        shutil.rmtree(d, ignore_errors=True)
        return True
    return False


def references() -> list[dict]:
    """The user's references, oldest first."""
    root = store_dir(create=False)
    if not root.is_dir():
        return []
    recs = [m for d in sorted(root.iterdir()) if d.is_dir() and (m := _meta(d))]
    return sorted(recs, key=lambda r: (r.get("added", ""), r["id"]))


def _pages_of(d: Path) -> list[dict]:
    try:
        profs = json.loads((d / "profiles.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    pngs = sorted((d / "pages").glob("p*.png"))
    return [{"profile": pr, "png": str(f), "n": i + 1} for i, (pr, f) in enumerate(zip(profs, pngs))]


def default_pages() -> list[dict]:
    return _pages_of(DEFAULT_DIR)


def active_bar() -> dict:
    """{"source": "user"|"default", "bar": band, "pages": [{"profile", "png", "n", "ref"}], "refs": [names]}.
    The user's references when there are any, else the built-in exemplars."""
    mine = references()
    pages = []
    for r in mine:
        for pg in _pages_of(store_dir(create=False) / r["id"]):
            pages.append(dict(pg, ref=r["name"]))
    src, names = "user", [r["name"] for r in mine]
    if not pages:
        pages, src, names = [dict(p, ref="built-in bar") for p in default_pages()], "default", ["built-in bar"]
    if not pages:
        return {"source": "none", "bar": None, "pages": [], "refs": []}
    return {"source": src, "bar": bar_profile([p["profile"] for p in pages]), "pages": pages, "refs": names}


# ------------------------------------------------------------------ the built-in exemplars
def _exemplars() -> list[dict]:
    """Synthetic slides in the engine's own grammar (invented figures for an invented company) that meet the bar:
    full body, framed blocks, real exhibits."""
    src = {"text": "Source: illustrative figures, company example"}
    stats = [{"value": "42%", "label": "Revenue from repeat clients"}, {"value": "3.1x", "label": "Return on programme spend"},
             {"value": "18 mo", "label": "Payback on the investment"}, {"value": "+6 pts", "label": "Margin gain vs peers"}]
    steps = [{"title": "Diagnose", "text": "Map margin by product and region"}, {"title": "Design", "text": "Set price corridors"},
             {"title": "Pilot", "text": "Two regions for one quarter"}, {"title": "Scale", "text": "Roll out nationally"}]
    chart = {"kind": "column", "categories": ["2021", "2022", "2023", "2024", "2025"],
             "series": [{"name": "Gross margin", "values": [31, 33, 34, 36, 38]}], "unit": "%", "decimals": 0}
    table = {"columns": ["Region", "Revenue", "Growth", "Margin"],
             "rows": [["North", "412", "9%", "38%"], ["South", "355", "6%", "34%"], ["East", "298", "11%", "36%"],
                      ["West", "276", "4%", "31%"]]}
    ms = [{"date": "Jan 2026", "label": "Diagnostic complete", "text": "Margin mapped for every product"},
          {"date": "Mar 2026", "label": "Corridors approved", "text": "Executive committee signs off"},
          {"date": "Jun 2026", "label": "Pilot starts", "text": "Two regions trade on the new rules"},
          {"date": "Jan 2027", "label": "National roll-out", "text": "All regions, incentives aligned"}]
    matrix = {"type": "matrix2x2", "heading": "Initiatives by impact and ease",
              "x_axis": {"label": "Ease of delivery", "low": "Hard", "high": "Easy"},
              "y_axis": {"label": "Margin impact", "low": "Low", "high": "High"},
              "quadrants": [{"title": "Plan carefully", "items": ["Contract renegotiation"]},
                            {"title": "Do now", "items": ["Discount governance", "Price corridors"], "highlight": True},
                            {"title": "Deprioritise", "items": ["New tiering model"]},
                            {"title": "Quick wins", "items": ["Invoice clean-up"]}]}
    callout = {"type": "callout", "lead": "So what", "text": "Price discipline is worth two to three points of margin by 2027."}
    text = {"type": "text", "heading": "Key insights", "lead": "Growth is real, but margin lags peers",
            "bullets": ["Revenue rose every year since 2021", "Discounts grew faster than list prices",
                        "Two regions carry most of the gap"]}
    harvey = {"type": "harvey", "heading": "Capability today", "criteria": ["Data", "Process", "Tools", "Skills"],
              "rows": [{"label": "Price setting", "scores": [75, 50, 25, 50]},
                       {"label": "Discount control", "scores": [25, 0, 25, 50]},
                       {"label": "Deal review", "scores": [100, 75, 50, 75]}]}
    g = lambda title, layout, look, parts: {"archetype": "grid", "layout": layout, "look": look, "source": src,  # noqa: E731
                                           "title": title, "parts": parts}
    return [
        g("Margin rose four points in four years and now leads the peer group", "main_stack", "boxed",
          [{"type": "chart", "heading": "Gross margin by year", "chart": chart}, {"type": "stats", "heading": "Headline figures", "items": stats}, callout]),
        g("Four figures summarise the programme's first year", "main_side", "boxed",
          [{"type": "chart", "heading": "Gross margin by year", "chart": chart}, {"type": "stats", "heading": "Returns", "items": stats}, text]),
        g("North leads on growth while discount control is the weakest capability", "halves", "bold",
          [{"type": "table", "heading": "Results by region, 2025", "table": table}, harvey]),
        g("The roll-out follows four steps across four regions", "halves_v", "boxed",
          [{"type": "process", "heading": "Approach", "steps": steps}, {"type": "timeline", "heading": "Milestones", "milestones": ms}]),
        g("Discount governance and price corridors are the moves to make now", "main_side", "boxed",
          [matrix, text]),
        g("Direct sales drove most of the growth and the plan fits one year", "quarters", "bold",
          [{"type": "chart", "heading": "Share of growth by channel", "chart": {"kind": "bar", "categories": ["Direct", "Partners", "Online", "Other"],
                                                                                  "series": [{"name": "Share", "values": [48, 27, 18, 7]}], "unit": "%", "decimals": 0}},
           {"type": "timeline", "heading": "Plan", "milestones": ms}, {"type": "process", "heading": "Approach", "steps": steps}, callout]),
        g("Every capability needs work before the roll-out", "side_main", "boxed",
          [{"type": "timeline", "heading": "Milestones", "milestones": ms}, harvey]),
        g("Four figures carry the case for acting this year", "thirds", "boxed",
          [{"type": "stats", "heading": "Today", "items": stats}, {"type": "chart", "heading": "Trend", "chart": chart}, text]),
    ]


def rebuild_default(out_dir: str | Path | None = None) -> dict:
    """Draw the built-in exemplars with the engine and store their pages and profiles (run by the maintainers, the
    result is shipped in refbar_default/). Returns {"pages": n, "errors": [...]}."""
    import tempfile
    from . import render as R
    out = Path(out_dir or DEFAULT_DIR)
    shutil.rmtree(out / "pages", ignore_errors=True)
    with tempfile.TemporaryDirectory() as tmp:
        pptx = Path(tmp) / "exemplars.pptx"
        r = R.render(_exemplars(), str(pptx), carry=False, density="balanced", fix_labels=False)
        pages = render_pages(str(pptx), out / "pages", width=PAGE_W)
        for f in (out / "pages").glob("*.pdf"):
            f.unlink()
    profs = [profile_page(f) for f in pages]
    (out / "profiles.json").write_text(json.dumps(profs), encoding="utf-8")
    (out / "README.txt").write_text("Synthetic exemplar slides drawn by engines/forge (refbar.py rebuild_default). "
                                    "Invented figures; no client material.\n", encoding="utf-8")
    return {"pages": len(pages), "errors": list((r or {}).get("errors") or [])}


if __name__ == "__main__":
    import sys
    if "--rebuild-default" in sys.argv:
        print(rebuild_default())
