"""How varied is a deck's visual plan: compositions and chart kinds per 10 content slides, before and after the
visualization graph chooses them. Offline: for each frozen fixture brief (app/tests/fixtures/forge_kb_briefs) the
hand-written slides.json is "before"; "after" is the selector's choice for the same storyline (title, evidence facts,
archetype as the storyline planner would have written it), so the numbers compare plans, not drawings.

    python testkit/forge_vizgraph_eval.py [--json out.json]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from engines.forge import build as B  # noqa: E402
from engines.forge import vizgraph as VG  # noqa: E402

FIX = ROOT / "app" / "tests" / "fixtures" / "forge_kb_briefs"
NOT_BODY = ("cover", "section_divider", "agenda", "executive_summary", "closing", "next_steps", "end")


def _prov(node, acc):
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("prov", "title_prov") and isinstance(v, list):
                acc.update(x for x in v if isinstance(x, str))
            else:
                _prov(v, acc)
    elif isinstance(node, list):
        for v in node:
            _prov(v, acc)
    return acc


def storyline_of(slides: list) -> list:
    """What the storyline planner hands the selector: no chart data, no parts, only title, archetype and evidence."""
    out = []
    sec, k = 1, 0
    for i, s in enumerate(slides):
        k += 1
        if i and i % 3 == 0:
            sec += 1
        out.append({"node": s.get("node") or f"n{i + 1}", "title": s.get("title", ""), "archetype": s.get("archetype"),
                    "evidence": sorted(_prov(s, set())), "section_no": str(sec), "needs": ""})
    return out


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    rows, tot = [], {"b_pat": 0, "a_pat": 0, "b_kind": 0, "a_kind": 0, "n": 0}
    for d in sorted(FIX.iterdir()):
        if not (d / "slides.json").is_file():
            continue
        slides = json.loads((d / "slides.json").read_text())
        brief = (d / "brief.md").read_text()
        facts = B.facts_from_brief(brief)
        before = VG.deck_stats(slides)
        plan = storyline_of(slides)
        VG.assign(plan, facts, VG.constraints_for(None, False, brief), brief, stats={})
        fake = []
        for p in plan:
            v = p["_viz"]
            if v["form"] is None:
                fake.append({"archetype": p["archetype"], "layout": p.get("layout")})
                continue
            g = p.get("grid") or {}
            s = {"archetype": p["archetype"]}
            if g:
                s.update(layout=g["layout"], parts=[{"type": t, **({"chart": {"kind": v["kind"] or "column"}} if t == "chart" else {})}
                                                    for t in g["parts"]])
            elif v["kind"]:
                s["chart"] = {"kind": v["kind"]}
            if v["form"] and v["form"].startswith("layout:"):
                s["layout"] = v.get("layout")
            if v["form"] in ("table_heat",):
                s["table"] = {"heat_grid": {}}
            fake.append(s)
        after = VG.deck_stats(fake)
        rows.append({"deck": d.name, "before": {k: before[k] for k in ("content_slides", "patterns_per_10", "kinds_per_10", "top_share")},
                     "after": {k: after[k] for k in ("content_slides", "patterns_per_10", "kinds_per_10", "top_share")},
                     "after_patterns": after["pattern_list"], "after_kinds": after["kind_list"], "problems": VG.check_deck(
                         [dict(s, _viz={"pattern": p["_viz"]["pattern"]}) for s, p in zip(fake, plan)])})
        tot["b_pat"] += before["patterns_per_10"]
        tot["a_pat"] += after["patterns_per_10"]
        tot["b_kind"] += before["kinds_per_10"]
        tot["a_kind"] += after["kinds_per_10"]
        tot["n"] += 1
    n = max(1, tot["n"])
    print(f"{'deck':28} {'patterns/10':>14} {'kinds/10':>12} {'top share':>12}")
    for r in rows:
        print(f"{r['deck']:28} {r['before']['patterns_per_10']:>6} -> {r['after']['patterns_per_10']:<5} "
              f"{r['before']['kinds_per_10']:>5} -> {r['after']['kinds_per_10']:<4} {r['before']['top_share']:>5} -> {r['after']['top_share']:<5}")
    print(f"{'mean':28} {tot['b_pat'] / n:>6.1f} -> {tot['a_pat'] / n:<5.1f} {tot['b_kind'] / n:>5.1f} -> {tot['a_kind'] / n:<4.1f}")
    if "--json" in a:
        Path(a[a.index("--json") + 1]).write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
