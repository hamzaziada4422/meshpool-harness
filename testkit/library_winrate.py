"""How often the slide library reaches a slide: for every slide of the frozen briefs (app/tests/fixtures/forge_kb_briefs)
plus 200 structural slides written by code from templates (no model), run the planner's library step
(library_pick.prefer) and record which kind applied, which library items were tried, which won (or "native") and
why each loser lost (library_pick.LAST). No model calls, no network, no LibreOffice.

    cd app && python ../testkit/library_winrate.py OUT.json [--only generated|briefs] [--limit N]

OUT.json holds one record per slide and a summary per kind: {"slides": [...], "kinds": {kind: {"slides", "tried",
"won", "pick_rate", "win_rate", "losses"}}, "items": {item: {"tried", "won", "reasons"}}}.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
FIX = APP / "tests" / "fixtures" / "forge_kb_briefs"

SRC = {"text": "Company accounts 2021-2025, team analysis"}
HEADS = ["Market scan", "Customer interviews", "Pricing test", "Pilot launch", "Scale-up", "Review", "Exit plan"]
BODIES = ["Size the five target markets on 2025 sales", "Speak to 40 buyers about price and service",
          "Test a 6% premium in 120 stores", "Launch in two regions with $6M of capex",
          "Add e-commerce once run-rate passes $20M", "Check margin and share against the plan",
          "Decide whether to build a plant by month 24"]
DATES = ["Q1 2027", "Q2 2027", "Q3 2027", "Q4 2027", "Q1 2028", "Q2 2028", "Q3 2028"]
LEVELS = ["Vision", "Strategy", "Capabilities", "Processes", "Systems", "People", "Data"]
STAGES = ["Leads", "Qualified", "Proposals", "Negotiation", "Won", "Renewed", "Expanded"]
CYCLE = ["Plan", "Build", "Measure", "Learn", "Adjust", "Scale", "Review"]
SETS = ["Strategic buyers", "Financial sponsors", "Management", "Lenders"]
SECTIONS = ["Situation", "Valuation", "Financing", "Risks", "Next steps", "Appendix", "Questions"]
PILLARS = ["Grow the core", "Cut the cost base", "Build digital sales", "Develop people"]
PILLAR_BULLETS = [["Win 3 points of share in modern trade", "Raise price 4% on the top 20 lines"],
                  ["Close two depots and save $14M a year", "Move procurement to one buyer per category"],
                  ["Reach 15% of sales online by 2028", "Launch the trade portal in Q2"],
                  ["Train 300 store managers", "Tie bonuses to margin, not volume"]]
MATRIX = [("Strengths", ["EBITDA margin of 21%", "Cash conversion above 85%"]),
          ("Weaknesses", ["Two customers are 38% of revenue", "Single plant in the south"]),
          ("Opportunities", ["Exports to Vietnam grow 14% a year", "Private label demand rising"]),
          ("Threats", ["Input costs up 9%", "New entrant with lower prices"])]


def _steps(n, heads=HEADS, bodies=BODIES):
    return [{"title": heads[i], "text": bodies[i]} for i in range(n)]


def generated() -> list[tuple[str, dict]]:
    """200 structural slides: process, timeline, pyramid, funnel, cycle, matrix, venn, agenda, text blocks and tables
    with 2 to 7 items, written from templates."""
    out = []
    for n in range(2, 8):
        for v in range(4):
            side = [{"type": "text", "lead": "Closing by September keeps the offer price",
                     "bullets": ["Lenders have indicated terms for $450M"]}] if v == 1 else []
            out.append((f"process_{n}_{v}", {"archetype": "grid", "layout": "main_side" if side else "full",
                                              "title": f"The plan runs in {n} steps over two years",
                                              "parts": [{"type": "process", "steps": _steps(n)}] + side,
                                              "source": SRC}))
            out.append((f"timeline_{n}_{v}", {"archetype": "grid", "layout": "main_side" if side else "full",
                                               "title": "The roadmap reaches full scale by 2028",
                                               "parts": [{"type": "process", "steps": _steps(n, DATES)}] + side,
                                               "source": SRC}))
            if v == 3:
                continue
            out.append((f"timeline_part_{n}_{v}", {
                "archetype": "grid", "layout": "full", "title": "Entry roadmap: four gates over two years",
                "parts": [{"type": "timeline", "heading": "Roadmap",
                           "milestones": [{"date": DATES[i], "label": BODIES[i]} for i in range(n)]}],
                "source": SRC}))
            if v < 3:
                out.append((f"pyramid_{n}_{v}", {"archetype": "pyramid", "title": "Each layer rests on the one below",
                                                  "levels": _steps(n, LEVELS), "source": SRC}))
                out.append((f"funnel_{n}_{v}", {"archetype": "funnel", "title": "The sales funnel loses most deals at "
                                                "proposal", "stages": [{"label": STAGES[i], "text": BODIES[i]}
                                                                       for i in range(n)], "source": SRC}))
                out.append((f"cycle_{n}_{v}", {"archetype": "cycle", "title": "A quarterly improvement cycle",
                                                "steps": _steps(n, CYCLE), "source": SRC}))
                out.append((f"agenda_{n}_{v}", {"archetype": "agenda", "title": ["Agenda", "Today", "Contents"][v],
                                                 "sections": [{"title": SECTIONS[i], "detail": BODIES[i]}
                                                              for i in range(n)]}))
        if n <= 4:
            for v in range(6):
                lay = {2: "halves", 3: "thirds", 4: "quarters"}[n]
                out.append((f"text_{n}_{v}", {"archetype": "grid", "layout": lay,
                                               "title": ["Three pillars carry the plan", "Key messages for the board",
                                                         "The options we looked at", "What we heard from customers",
                                                         "Where the savings come from", "Our priorities for 2027"][v],
                                               "parts": [{"type": "text", "lead": PILLARS[i],
                                                          "bullets": PILLAR_BULLETS[i]} for i in range(n)],
                                               "source": SRC}))
                if v >= 4:
                    continue
                out.append((f"venn_{n}_{v}", {"archetype": "venn", "title": "The buyer groups overlap on price",
                                               "sets": _steps(n, SETS),
                                               **({"overlap": {"title": "Fundable bids",
                                                               "text": "Price above $2.4B and committed debt"}}
                                                  if v else {}), "source": SRC}))
        for v in range(2):
            out.append((f"table_{n}_{v}", {"archetype": "table_focus", "title": "Vietnam grows fastest",
                                            "table": {"columns": ["Market", "Sales 2025 ($M)", "CAGR (%)"],
                                                      "rows": [[SETS[i % 4] + f" {i}", str(100 + 37 * i),
                                                                f"{4 + i * 1.3:.1f}"] for i in range(n)]},
                                            "takeaway": {"text": "Only one market grows above 10%"},
                                            "source": SRC}))
    for v in range(20):
        out.append((f"matrix_{v}", {"archetype": "grid", "layout": "quarters",
                                     "title": "SWOT of the target: strong margins, thin scale",
                                     "parts": [{"type": "text", "lead": h, "bullets": b} for h, b in MATRIX],
                                     "source": SRC}))
    return out[:200] if len(out) >= 200 else out


def briefs() -> list[tuple[str, list]]:
    sp = json.loads((FIX / "split.json").read_text())
    ids = sp["dev"] + sp["test"]
    decks = []
    for i in ids:
        for d in sorted(FIX.iterdir()):
            if d.is_dir() and d.name.split("_")[0] == str(i).split("_")[0]:
                decks.append((d.name, json.loads((d / "slides.json").read_text())))
    return decks


def kind_of(s: dict) -> str:
    from engines.forge import library_pick as LP
    got = LP.units_of(s) if isinstance(s, dict) else None
    if got:
        return got[0]
    if isinstance(s, dict) and s.get("archetype") in ("table_focus",):
        return "table"
    return "none"


def run_deck(name: str, slides: list) -> list[dict]:
    from engines.forge import library_pick as LP
    kinds = [kind_of(s) for s in slides]
    out_slides = LP.prefer([json.loads(json.dumps(s)) for s in slides])
    losses = list(LP.LAST)
    recs = []
    for i, (s, o, k) in enumerate(zip(slides, out_slides, kinds)):
        title = str(s.get("title") or "")
        lost = [{"item": it, "why": why} for t, it, why in losses if t == title]
        won = o.get("item") if isinstance(o, dict) and o.get("archetype") == "library" else None
        style = o.get("_table_style") if isinstance(o, dict) else None
        recs.append({"deck": name, "slide": i, "kind": k, "tried": [x["item"] for x in lost] + ([won] if won else []),
                     "won": won or (f"style:{style}" if style else "native"), "lost": lost})
    return recs


def _reason(w: str) -> str:
    import re
    w = re.sub(r"\(.*?\)", "", w.split(":")[0])
    return re.sub(r"\s+", " ", re.sub(r"[\d.]+\s*(?:pt)?", "N", w)).strip()[:60]


def summarize(recs: list[dict]) -> dict:
    kinds: dict = {}
    items: dict = {}
    for r in recs:
        k = kinds.setdefault(r["kind"], {"slides": 0, "tried": 0, "won": 0, "losses": collections.Counter()})
        k["slides"] += 1
        if r["tried"]:
            k["tried"] += 1
        if r["won"] != "native":
            k["won"] += 1
        for x in r["lost"]:
            for w in x["why"]:
                k["losses"][_reason(w)] += 1
            it = items.setdefault(x["item"], {"tried": 0, "won": 0, "reasons": collections.Counter()})
            it["tried"] += 1
            for w in x["why"]:
                it["reasons"][_reason(w)] += 1
        if r["won"] not in ("native",) and not str(r["won"]).startswith("style:"):
            it = items.setdefault(r["won"], {"tried": 0, "won": 0, "reasons": collections.Counter()})
            it["tried"] += 1
            it["won"] += 1
    for k in kinds.values():
        k["pick_rate"] = round(k["won"] / k["slides"], 3) if k["slides"] else 0.0
        k["win_rate"] = round(k["won"] / k["tried"], 3) if k["tried"] else None
        k["losses"] = dict(k["losses"].most_common(5))
    for it in items.values():
        it["reasons"] = dict(it["reasons"].most_common(3))
    tot = len(recs)
    drawn = sum(1 for r in recs if r["won"] != "native")
    tried = sum(1 for r in recs if r["tried"])
    return {"kinds": kinds, "items": items,
            "total": {"slides": tot, "from_library": drawn, "tried": tried,
                      "win_rate": round(drawn / tried, 3) if tried else None}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--only", choices=("generated", "briefs"))
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)
    t0 = time.time()
    recs = []
    if a.only != "generated":
        for name, slides in briefs():
            recs += run_deck(name, slides)
    if a.only != "briefs":
        gen = generated()[:a.limit or None]
        for name, s in gen:                                 # each structural slide alone: a deck of one
            recs += run_deck(f"gen:{name}", [s])
    res = {"slides": recs, **summarize(recs), "seconds": round(time.time() - t0, 1)}
    Path(a.out).write_text(json.dumps(res, indent=1, default=list))
    t = res["total"]
    print(f"{t['slides']} slides, {t['from_library']} from the library, {t['tried']} tried, win rate {t['win_rate']}")
    for k, v in sorted(res["kinds"].items()):
        print(f"  {k:<10} slides {v['slides']:>3}  picked {v['won']:>3}  tried {v['tried']:>3}  {v['losses']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
