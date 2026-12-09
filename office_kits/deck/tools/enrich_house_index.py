#!/usr/bin/env python3
"""Give house library items useful categories and search words.

usage: enrich_house_index.py HOUSE_INDEX.jsonl SOURCE_INDEX.jsonl --slides 1,2,4,... --archetypes archetypes.json

A neutralized house template has no real words, so the slide engine's keyword classifier files most of
its pieces under shape_basic. This copies each piece's category from the matching piece of the source
deck's index (same source slide, overlapping box), names the slide archetype it came from, and adds the
shape kinds it contains (chevron, arrow, rounded box, circle) to the searchable text. Client text from the
source index is never copied.
"""
import argparse, json

WORDS = {
    "chevron": "chevron arrow step", "homePlate": "pentagon chevron arrow step tag", "rightArrow": "arrow right",
    "leftArrow": "arrow left", "leftRightArrow": "double arrow back and forth", "upArrow": "arrow up",
    "downArrow": "arrow down", "upDownArrow": "double arrow", "bentArrow": "bent arrow", "uturnArrow": "u-turn arrow",
    "circularArrow": "circular arrow cycle", "curvedRightArrow": "curved arrow", "notchedRightArrow": "arrow",
    "stripedRightArrow": "arrow", "roundRect": "rounded box card panel", "rect": "box panel", "ellipse": "circle",
    "triangle": "triangle", "rtTriangle": "triangle corner", "line": "line divider", "straightConnector1": "connector line",
    "bentConnector3": "elbow connector", "hexagon": "hexagon", "donut": "ring", "pie": "pie", "blockArc": "arc gauge",
    "flowChartProcess": "flowchart box", "flowChartDecision": "diamond decision", "custGeom": "freeform",
    "snip2SameRect": "tab box", "round2SameRect": "tab box", "wedgeRectCallout": "callout", "star5": "star rating",
    "parallelogram": "parallelogram", "trapezoid": "trapezoid funnel", "plus": "plus", "mathPlus": "plus",
    "mathEqual": "equals", "leftBrace": "brace bracket", "rightBrace": "brace bracket", "leftBracket": "bracket",
}


def iou(a, b):
    ax, ay, aw, ah = a; bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx)); iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    i = ix * iy; u = aw * ah + bw * bh - i
    return i / u if u else 0


ap = argparse.ArgumentParser()
ap.add_argument("house"); ap.add_argument("source"); ap.add_argument("--slides", required=True); ap.add_argument("--archetypes")
a = ap.parse_args()
order = [int(x) for x in a.slides.split(",")]
arch = json.load(open(a.archetypes)) if a.archetypes else {}
H = [json.loads(l) for l in open(a.house)]
E = [json.loads(l) for l in open(a.source)]
out = []
for h in H:
    n = order[h["slide_no"] - 1]
    cands = [e for e in E if e["slide_no"] == n and e["scope"] == h["scope"]]
    best, sc = None, 0
    if h["scope"] == "full_slide":
        best, sc = (cands[0], 1) if cands else (None, 0)
    else:
        for e in cands:
            if e.get("bbox_in") and h.get("bbox_in"):
                s = iou(h["bbox_in"], e["bbox_in"])
                if s > sc:
                    best, sc = e, s
    if best is not None and sc > 0.6 and best["category"] not in ("shape_basic",):
        h["category"], h["subcategory"] = best["category"], best.get("subcategory", "")
    name = arch.get(str(h["slide_no"]), "")
    kinds = sorted({w for p in h.get("presets", {}) for w in WORDS.get(p, p).split()})
    h["title"] = (f"{name}: whole slide" if h["scope"] == "full_slide" else f"from {name}") if name else h.get("title", "")
    h["text_sample"] = " ".join([name, h["category"].replace("_", " "), h.get("subcategory", ""), " ".join(kinds)]).strip()
    out.append(h)
with open(a.house, "w") as f:
    for h in out:
        f.write(json.dumps(h) + "\n")
print(f"enriched {len(out)} items")
