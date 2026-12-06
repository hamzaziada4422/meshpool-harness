"""Label every layout of a slide library cheaply: features and rule labels in code, vision only for what rules cannot
decide, and a golden set (L3 of the slide library brief).

1. Features, no model: the structure reader of library_pick.py (series, units, text slots, orientation, grid) and the
   ingest record (shape preset mix, area, text) give, per item: number of units, orientation, slot count and sizes,
   pictures, preset mix, area fill and the text sample. Stored in labels.sqlite, table features (dhash is the item's
   structure hash, vec a numeric vector, facts the readable features).
2. Rule labels: an item is put in a picker category only where the rule is certain (a row of three or more chevrons
   is a process; stacked trapezoids or triangles widening down are a pyramid, narrowing down a funnel; a two by two
   block is a matrix; two to four text blocks of one size side by side are text blocks). Every item gets a label:
   category, subcategory, a short description (12 words at most), quality 1 to 5, usable, style. An item the rules
   cannot place keeps its ingest category and is marked uncertain.
3. Vision, optional (--vision): the uncertain items, as 3x3 contact sheets of 256 px thumbnails, one sheet per call
   to the cheapest vision model. The estimated cost (sheets x price per call) is printed first and the step stops if
   it is higher than what is left of the budget (US$5 for the brief, logged in library/vision-spend.json). Results
   are cached by the item's content hash (library/vision-cache.json), so a rerun makes no call.
4. Golden set: the best item per structure (category, orientation, units), near duplicates (same structure hash)
   removed. Table golden.
5. Layout notes for the slide_layouts search: written into the library's own vault/ folder (engines/forge/vault.py).

    cd app && python ../testkit/library_label.py [--lib LIBRARY_FOLDER] [--vision] [--dry-run] [--json OUT]

The default library is the built-in one. Everything derived from it stays inside it.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

BUDGET_USD = 5.0
PRICE_PER_SHEET = 0.004          # cheapest vision model, one 768 px sheet and a short JSON answer, US$ (estimate)
PROCESS = {"chevron", "homePlate", "rightArrow", "notchedRightArrow", "pentagon", "stripedRightArrow"}
TIERS = {"trapezoid", "triangle", "flowChartMerge", "flowChartExtract"}
PICKER_CATS = ("pyramid_funnel", "cycle", "process_flow", "timeline_roadmap", "matrix_framework", "venn_overlap",
               "agenda_toc", "text_layout")
WORDS = {"process_flow": "process steps", "pyramid_funnel": "pyramid layers", "cycle": "cycle loop",
         "timeline_roadmap": "timeline milestones", "matrix_framework": "matrix quadrants",
         "venn_overlap": "venn overlap circles", "agenda_toc": "agenda contents", "text_layout": "text blocks",
         "chart": "chart", "table": "table", "gantt": "gantt schedule", "shape_basic": "shapes",
         "other": "diagram"}


def _units(st: dict) -> tuple[int, str]:
    """(units, orientation) of the longest series that has an aligned partner or holds words (not only numbers)."""
    best = (0, "")
    for s in st.get("series") or []:
        n = len(s["members"])
        if all(m["num"] for m in s["members"]):
            continue
        if n > best[0] or (n == best[0] and s["orient"] == "grid"):
            best = (n, s["orient"])
    return best


def features_of(iid: str, row: dict) -> dict:
    """The readable features of one item."""
    from engines.forge import library_pick as LP
    st = LP.structure(iid)
    presets = {}
    try:
        presets = json.loads(row.get("presets") or "{}")
    except ValueError:
        pass
    f = {"readable": bool(st), "presets": presets, "area_pct": row.get("area_pct") or 0.0,
         "aspect": round((row.get("w_in") or 0) / (row.get("h_in") or 1), 2), "text_sample": (row.get("text_sample")
                                                                                             or "")[:200]}
    if not st:
        return {**f, "units": 0, "orient": "", "slots": 0, "sizes": [], "pictures": 0, "numbered": False,
                "series": []}
    n, orient = _units(st)
    sizes = sorted({round(s["size"], 1) for s in st["slots"]})
    f.update({"units": n, "orient": orient, "slots": len(st["slots"]), "sizes": sizes, "pictures": st["pictures"],
              "numbered": any(all(m["num"] for m in s["members"]) for s in st["series"]),
              "series": sorted({f"{s['orient']}{len(s['members'])}" for s in st["series"]}),
              "slot_area_in2": round(sum(s["w"] * s["h"] for s in st["slots"]) / 914400 ** 2, 2)})
    if orient == "col":                                  # widening or narrowing down the page (pyramid or funnel)
        ser = max((s for s in st["series"] if s["orient"] == "col"), key=lambda s: len(s["members"]))
        ws = [m["w"] for m in ser["members"]]
        f["widening"] = all(b >= a for a, b in zip(ws, ws[1:])) and ws[-1] > ws[0] * 1.2
        f["narrowing"] = all(b <= a for a, b in zip(ws, ws[1:])) and ws[0] > ws[-1] * 1.2
    return f


def vector(f: dict) -> list[float]:
    p = f.get("presets") or {}
    tot = max(1, sum(p.values()))
    return [round(x, 4) for x in (
        f["units"] / 8, {"row": 1, "col": 2, "grid": 3}.get(f["orient"], 0) / 3, min(f["slots"], 30) / 30,
        min(f["pictures"], 5) / 5, (f["area_pct"] or 0) / 100, min(f["aspect"], 4) / 4, float(f["numbered"]),
        sum(v for k, v in p.items() if k in PROCESS) / tot, sum(v for k, v in p.items() if k in TIERS) / tot,
        p.get("ellipse", 0) / tot, p.get("rect", 0) / tot, sum(v for k, v in p.items() if "onnector" in k or k ==
                                                               "line") / tot)]


def rule_label(cat: str, f: dict, score: float, median: float) -> dict:
    """{category, subcategory, desc, quality, usable, style, certain} from the features alone."""
    p = f.get("presets") or {}
    n, orient = f["units"], f["orient"]
    new, certain = cat, cat in PICKER_CATS or cat in ("chart", "table", "gantt")
    if cat in ("shape_basic", "other") and f["readable"] and not f["pictures"]:   # re-tag only what no kind reads
        if orient == "row" and n >= 3 and sum(v for k, v in p.items() if k in PROCESS) >= n:
            new, certain = "process_flow", True
        elif orient == "col" and n >= 3 and sum(v for k, v in p.items() if k in TIERS) >= n and \
                (f.get("widening") or f.get("narrowing")):
            new, certain = "pyramid_funnel", True
        elif orient == "grid" and n == 4:
            new, certain = "matrix_framework", True
    usable = f["readable"] and not f["pictures"] and f["slots"] > 0
    if not usable:
        quality = 1 if not f["readable"] else 2
    else:
        quality = 3 + (1 if 2 <= n <= 7 else 0) + (1 if score >= median else 0)
        if f["slots"] > 3 * max(1, n) + 4:                 # many loose texts beside the units: busy, hard to fill
            quality -= 1
    word = WORDS.get(new, "diagram")
    if new == "pyramid_funnel":
        word = "funnel stages" if f.get("narrowing") else "pyramid layers"
    shape = {"row": "side by side", "col": "stacked", "grid": "in a grid"}.get(orient, "")
    desc = " ".join(x for x in (f"{n}-part" if n else "", word, shape, "numbered" if f["numbered"] else "") if x)
    style = [s for s, on in (("numbered", f["numbered"]), ("connectors", any("onnector" in k for k in p)),
                             ("circles", p.get("ellipse", 0) >= 3), ("arrows", any(k in PROCESS for k in p)))
             if on]
    return {"category": new, "subcategory": f"{orient}{n}" if n else "none", "desc": " ".join(desc.split()[:12]),
            "quality": max(1, min(5, quality)), "usable": usable, "style": style, "certain": certain}


def content_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:24]


def golden(rows: list[dict]) -> list[tuple[str, int]]:
    """The best usable item per structure (category, subcategory), near duplicates (same structure hash) removed."""
    best: dict = {}
    seen_hash = set()
    for r in sorted(rows, key=lambda r: (-r["quality"], -(r["score"] or 0), r["id"])):
        if not r["usable"] or r["quality"] < 4:
            continue
        h = (r.get("hash") or "").split(":")[0]
        if h and h in seen_hash:
            continue
        key = (r.get("label_cat", r["category"]), r["subcategory"])
        if key in best:
            continue
        best[key] = r["id"]
        if h:
            seen_hash.add(h)
    order = sorted(best.values(), key=lambda i: next((-r["quality"], -(r["score"] or 0), i) for r in rows
                                                       if r["id"] == i))
    return [(iid, k + 1) for k, iid in enumerate(order)]


def vision(lib: Path, todo: list[dict], dry: bool) -> dict:
    """Labels for the uncertain items from the cheapest vision model, 9 per contact sheet, cached by content hash.
    Returns {id: label}. Stops before any call when the estimate is above what is left of the budget."""
    cache_p = lib / "library" / "vision-cache.json"
    spend_p = lib / "library" / "vision-spend.json"
    cache = json.loads(cache_p.read_text()) if cache_p.is_file() else {}
    spend = json.loads(spend_p.read_text()) if spend_p.is_file() else {"usd": 0.0, "calls": 0}
    out, need = {}, []
    for r in todo:
        h = r["content"]
        if h in cache:
            out[r["id"]] = cache[h]
        else:
            need.append(r)
    sheets = -(-len(need) // 9)
    est = sheets * PRICE_PER_SHEET
    left = BUDGET_USD - spend["usd"]
    print(f"vision: {len(todo)} uncertain items, {len(todo) - len(need)} cached, {sheets} sheets to send, "
          f"estimated US${est:.3f}, budget left US${left:.2f}")
    if not need:
        return out
    if est > left:
        print("vision: the estimate is above the budget left; stopped before any call")
        return out
    key = os.environ.get("MH_VISION_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    if dry or not key:
        print("vision: no call made (" + ("dry run" if dry else "no API key: set MH_VISION_API_KEY") + ")")
        return out
    from engines.forge import kb_ingest
    import base64
    import tempfile
    import urllib.request
    from PIL import Image, ImageDraw
    tmp = Path(tempfile.mkdtemp(prefix="label_"))
    files = [lib / r["file"] for r in need]
    thumbs = kb_ingest.thumbnails(files, tmp, width=256)
    prompt = ("You see up to 9 numbered slide layouts. For each tile return one JSON object in a list: "
              '{"tile": n, "category": one of ' + json.dumps(list(WORDS)) + ', "subcategory": short, '
              '"desc": at most 12 words, "quality": 1-5, "usable": true or false, "style": [words]}. JSON only.')
    model = os.environ.get("MH_VISION_MODEL", "claude-haiku-5-5")
    for i in range(0, len(need), 9):
        chunk = need[i:i + 9]
        sheet = Image.new("RGB", (768, 432), "white")
        d = ImageDraw.Draw(sheet)
        for j, r in enumerate(chunk):
            t = thumbs.get(Path(r["file"]).stem)
            if t and Path(t).is_file():
                im = Image.open(t)
                im.thumbnail((254, 142))
                sheet.paste(im, ((j % 3) * 256 + 1, (j // 3) * 144 + 1))
            d.text(((j % 3) * 256 + 4, (j // 3) * 144 + 2), str(j + 1), fill="red")
        sp = tmp / f"sheet{i // 9}.png"
        sheet.save(sp)
        body = {"model": model, "max_tokens": 900, "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(sp.read_bytes()).decode()}},
            {"type": "text", "text": prompt}]}]}
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(),
                                     headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                              "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            res = json.loads(resp.read())
        spend["calls"] += 1
        spend["usd"] = round(spend["usd"] + PRICE_PER_SHEET, 4)
        txt = "".join(b.get("text", "") for b in res.get("content", []))
        m = re.search(r"\[.*\]", txt, re.S)
        for lab in json.loads(m.group(0)) if m else []:
            j = int(lab.get("tile", 0)) - 1
            if 0 <= j < len(chunk):
                cache[chunk[j]["content"]] = lab
                out[chunk[j]["id"]] = lab
        cache_p.write_text(json.dumps(cache, indent=1))
        spend_p.write_text(json.dumps(spend))
    return out


def layout_note(r: dict, f: dict) -> dict:
    """A layout record for the vault (engines/forge/vault.py): no sample text, numbers or names of the item."""
    arch = {"process_flow": "grid", "timeline_roadmap": "grid", "pyramid_funnel": "pyramid", "cycle": "cycle",
            "matrix_framework": "grid", "venn_overlap": "venn", "agenda_toc": "agenda", "text_layout": "grid",
            "chart": "column_trend", "table": "table_focus", "gantt": "gantt"}.get(r["category"], "")
    n = f["units"]
    return {"id": r["id"], "name": r["desc"] or WORDS.get(r["category"], "layout"),
            "use_when": (f"the slide has {n} parallel items: " if n else "") + WORDS.get(r["category"], "a diagram"),
            "structure": f"{n} units {f['orient'] or ''}".strip() + (", numbered" if f["numbered"] else ""),
            "slots": [], "forge_archetype": arch, "density": "low" if f["slots"] <= 6 else "medium"}


def run(lib: Path, use_vision: bool = False, dry: bool = False) -> dict:
    os.environ.setdefault("MESHPOOL_BUILTIN_KB", str(lib))
    db = lib / "library" / "labels.sqlite"
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT i.*, s.score FROM ingested i LEFT JOIN scores s ON s.id = i.id ORDER BY i.id")]
        cols = {r[1] for r in con.execute("PRAGMA table_info(features)")}
        if "facts" not in cols:
            con.execute("ALTER TABLE features ADD COLUMN facts TEXT")
    finally:
        con.commit()
        con.close()
    scores = sorted(r["score"] or 0 for r in rows)
    median = scores[len(scores) // 2] if scores else 0
    feats, labels = {}, {}
    for r in rows:
        f = features_of(r["id"], r)
        feats[r["id"]] = f
        labels[r["id"]] = rule_label(r["category"], f, r["score"] or 0, median)
    todo = [{"id": r["id"], "file": r["file"], "content": content_hash(lib / r["file"])} for r in rows
            if not labels[r["id"]]["certain"] and labels[r["id"]]["usable"]]
    got = vision(lib, todo, dry) if use_vision else {}
    for iid, lab in got.items():
        cur = labels[iid]
        cat = lab.get("category") if lab.get("category") in WORDS else cur["category"]
        cur.update({"category": cat, "desc": " ".join(str(lab.get("desc") or cur["desc"]).split()[:12]),
                    "quality": max(1, min(5, int(lab.get("quality") or cur["quality"]))),
                    "usable": bool(lab.get("usable", cur["usable"])) and cur["usable"], "source": "vision"})
    for r in rows:
        r.update({k: v for k, v in labels[r["id"]].items() if k != "category"}, label_cat=labels[r["id"]]["category"])
    gold = golden(rows)
    con = sqlite3.connect(db)
    try:
        con.execute("DELETE FROM features")
        con.execute("DELETE FROM labels")
        con.execute("DELETE FROM golden")
        for r in rows:
            f = feats[r["id"]]
            con.execute("INSERT INTO features(id, dhash, vec, facts) VALUES (?,?,?,?)",
                        (r["id"], (r.get("hash") or "0" * 16).split(":")[0][:16].ljust(16, "0"),
                         json.dumps(vector(f)), json.dumps(f)))
            lab = labels[r["id"]]
            con.execute("INSERT INTO labels VALUES (?,?,?,?,?,?,?,?)",
                        (r["id"], lab["category"], lab["subcategory"], lab["desc"], lab["quality"], int(lab["usable"]),
                         json.dumps(lab["style"]), lab.get("source") or "rules"))
        con.executemany("INSERT INTO golden VALUES (?,?)", gold)
        con.commit()
    finally:
        con.close()
    from engines.forge import vault
    notes = vault.build_private(root=lib, records=[layout_note(labels[r["id"]] | {"id": r["id"]}, feats[r["id"]])
                                                   for r in rows if labels[r["id"]]["usable"]])
    retag = [(r["id"], labels[r["id"]]["category"]) for r in rows]
    res = {"items": len(rows), "labels": len(labels), "features": len(feats), "golden": len(gold), "notes": notes,
           "uncertain": len(todo), "vision_labels": len(got),
           "usable": sum(1 for x in labels.values() if x["usable"]),
           "by_category": dict(collections.Counter(x["category"] for x in labels.values())),
           "retagged": retag}
    return res


def spot_check(lib: Path, n: int = 30) -> float:
    """Agreement of the stored labels with the deterministic features on n items picked by hash (a label's units
    and orientation, in its subcategory, against the features recomputed now)."""
    con = sqlite3.connect(lib / "library" / "labels.sqlite")
    try:
        rows = con.execute("SELECT l.id, l.subcategory, f.facts FROM labels l JOIN features f ON f.id = l.id").fetchall()
    finally:
        con.close()
    rows.sort(key=lambda r: hashlib.sha1(r[0].encode()).hexdigest())
    pick = rows[:n]
    ok = 0
    for iid, sub, facts in pick:
        f = json.loads(facts)
        now = features_of(iid, {"presets": json.dumps(f.get("presets") or {}), "area_pct": f.get("area_pct")})
        want = f"{now['orient']}{now['units']}" if now["units"] else "none"
        ok += int(want == sub)
    return round(ok / max(1, len(pick)), 3)


def main(argv=None) -> int:
    from engines.forge import kb
    ap = argparse.ArgumentParser()
    ap.add_argument("--lib", default=str(kb.BUILTIN_DIR))
    ap.add_argument("--vision", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    lib = Path(a.lib)
    con = sqlite3.connect(lib / "library" / "labels.sqlite")
    orig = dict(con.execute("SELECT id, category FROM ingested"))
    con.close()
    res = run(lib, a.vision, a.dry_run)
    res["retagged"] = [(i, orig.get(i), c) for i, c in res["retagged"] if orig.get(i) != c]
    res["spot_check_agreement"] = spot_check(lib)
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "retagged"}, indent=1))
    print(f"retagged {len(res['retagged'])}:", collections.Counter((o, c) for _, o, c in res["retagged"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
