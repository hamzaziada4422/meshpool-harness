"""Deck library audit: how much of each deck is drawn from a library asset, and why the rest is not.

For each frozen brief (renderer only: the slide JSON is fixed, so there are no model calls, no tokens and no cost) it
renders the deck, validates it (P0 to P21 with the LibreOffice render), and records per content slide whether it was
drawn from a library layout and, when not, the slide's signature and the reason each candidate failed. A native chart or
table in the colours of a library preset is not a library slide (it is recorded as "preset"): nothing on it was drawn from a
layout, and counting it made the share look good while no layout was used at all. A library-side pass counts every library
item the picker can never use and why.

    cd app && MH_ALLOW_SYSTEM_SOFFICE=1 MH_FETCH_LOGOS=0 python ../testkit/deck_library_audit.py OUT \
        [--set forge_kb_briefs:dev] [--set deck_library_briefs:all] [--no-png] [--no-validate]

OUT/summary.json holds the per deck records, the misses by signature and the library gaps. Decks and PNGs stay in OUT.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
sys.path.insert(0, str(APP))
sys.path.insert(0, str(ROOT / "testkit"))
FIXTURES = APP / "tests" / "fixtures"
NOT_CONTENT = {"cover", "closing", "divider", "next_steps"}


def briefs(spec: str) -> list[Path]:
    folder, _, split = spec.partition(":")
    base = FIXTURES / folder
    sp = json.loads((base / "split.json").read_text())
    if split in ("", "all"):
        ids = sp.get("all") or (sp.get("dev", []) + sp.get("test", []))
    else:
        ids = sp[split]
    return [base / i for i in ids if (base / i).is_dir()]


class Probe:
    """Wraps the planner and the chart and table stylers for one render: what prefer() returned, why layouts lost,
    which slides got a library chart preset or table preset."""

    def __init__(self):
        from engines.forge import library as L
        from engines.forge import library_pick as LP
        self.L, self.LP = L, LP
        self.planned: list = []
        self.lost: list = []
        self.charts: dict = collections.defaultdict(list)
        self.tables: dict = collections.defaultdict(list)      # slide part name -> style_table results
        self._prefer, self._style, self._table = LP.prefer, L.style_chart, L.style_table

    def __enter__(self):
        me = self

        def prefer(slides):
            out = me._prefer(slides)
            if not me.LP.TRIAL.get("depth"):
                me.planned = [dict(x) if isinstance(x, dict) else x for x in out]
                me.lost = list(me.LP.LAST)
            return out

        def style_chart(sl, gf, kind, n_series, only=None):
            ok = me._style(sl, gf, kind, n_series, only)
            me.charts[id(sl)].append(bool(ok))
            return ok

        def style_table(table_shape, n_rows, n_cols, header_rows=1):
            ok = me._table(table_shape, n_rows, n_cols, header_rows=header_rows)
            try:
                key = str(table_shape.part.partname)
            except AttributeError:
                key = str(id(table_shape))
            me.tables[key].append(bool(ok))
            return ok
        self.LP.prefer = prefer
        self.L.style_chart = style_chart
        self.L.style_table = style_table
        return self

    def __exit__(self, *a):
        self.LP.prefer, self.L.style_chart, self.L.style_table = self._prefer, self._style, self._table


def final_archs(pptx: Path) -> list[str]:
    from pptx import Presentation
    from pptx.oxml.ns import qn
    out = []
    for sl in Presentation(str(pptx)).slides:
        nm = sl._element.find(qn("p:cSld")).get("name") or ""
        m = re.search(r"arch:(\w+)", nm)
        out.append(m.group(1) if m else "")
    return out


def is_table_slide(s) -> bool:
    """A slide that draws a native table: archetype table_focus, or a table part."""
    return isinstance(s, dict) and (s.get("archetype") == "table_focus" or any(
        isinstance(p, dict) and (p.get("type") == "table" or isinstance(p.get("table"), dict))
        for p in s.get("parts") or []))


def classify(slide: dict, planned: dict, arch: str, lost: list, chart_hits: list, table_hits: list = ()) -> dict:
    """Why a content slide was or was not drawn from the library."""
    from engines.forge import library_pick as LP
    from engines.forge.assets import signature as SG
    d = SG.describe(slide)
    sig = SG.make(d["job"], d["count"], d["density"], d["visual"], d["data"], d["scope"], d["slots"], d["aspect"])
    rec = {"title": str(slide.get("title") or "")[:90], "archetype": slide.get("archetype"), "kind": d["kind"],
           "signature": sig, "final": arch}
    if isinstance(planned, dict) and planned.get("archetype") == "library" and arch == "library":
        return dict(rec, library=True, how="layout", item_hidden=True)
    if any(chart_hits):
        return dict(rec, library=False, preset="chart", why="a native chart in the colours of a library preset")
    if any(table_hits) and (is_table_slide(slide) or is_table_slide(planned)):
        return dict(rec, library=False, preset="table", why="a native table in the style of a library preset")
    if isinstance(planned, dict) and planned.get("archetype") == "library" and arch != "library":
        return dict(rec, library=False, why="the layout was picked but could not be drawn")
    got = None
    try:
        got = LP.units_of(slide)
    except Exception:                                       # noqa: BLE001
        got = None
    if slide.get("chart") or d["data"] == "data" and d["kind"] in ("chart",):
        return dict(rec, library=False, why="chart with no library preset for its kind")
    if not got:
        return dict(rec, library=False, why=f"the picker has no kind for {d['kind']}")
    kind, units, _ = got
    lo, hi = LP.SIZES.get(kind, (2, 8))
    if not lo <= len(units) <= hi:
        return dict(rec, library=False, why=f"{kind}: {len(units)} items is outside the picker's {lo} to {hi}")
    mine = [w for t, item, w in lost if t == str(slide.get("title") or "")]
    if mine:
        flat = sorted({x for w in mine for x in (w if isinstance(w, list) else [w])})
        return dict(rec, library=False, why="every fitting layout lost the check: " + "; ".join(flat)[:300],
                    tried=len(mine))
    return dict(rec, library=False, why=f"{kind}: no layout with exactly {len(units)} items that fits the body")


def library_gaps() -> dict:
    """Every library item the picker can never use, by the first gate that stops it: the gates of sketch.search and
    library_pick._choose_index, in their order."""
    from engines.forge import kb
    from engines.forge import library_fit as LF
    from engines.forge import library_pick as LP
    from engines.forge import sketch as SK
    labels = SK._labels()
    kinds = {k for v in SK.LABEL_KINDS.values() for k in v}
    reasons = collections.Counter()
    examples: dict = {}
    total = 0
    for it in kb.search(limit=100000):
        total += 1
        iid = it["id"]
        lab = labels.get(iid)
        why = None
        if iid in LP.DATA_GRIDS:
            continue
        if lab is None:
            why = "no label: its structure is not known"
        elif lab.get("kind") not in kinds:
            why = f"kind {lab.get('kind')}: no slide asks for it"
        elif not lab.get("usable"):
            why = "labelled unusable (its label says why)"
        elif iid in LP.DENY:
            why = "on the deny list"
        elif LF.refused(it):
            why = "quality 2 or lower in the library's record"
        elif SK.pictorial(iid) >= 2:
            why = "drawn as a picture (birds, a road, a 3-D block)"
        else:
            st = LP.structure(iid)
            if st is None:
                why = "cannot be read as shapes"
            elif st.get("pictures"):
                why = "holds a picture"
            elif not st.get("series"):
                why = "no series of repeat units"
        if why:
            reasons[why] += 1
            examples.setdefault(why, iid)
    return {"items": total, "never_usable": sum(reasons.values()), "reasons": dict(reasons.most_common()),
            "examples": examples}


def run_one(d: Path, out: Path, png: bool, validate: bool) -> dict:
    from engines.forge.render import render
    slides = json.loads((d / "slides.json").read_text())
    meta = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else {}
    out.mkdir(parents=True, exist_ok=True)
    pptx = out / "deck.pptx"
    t0 = time.time()
    with Probe() as pr:
        r = render(json.loads(json.dumps(slides)), str(pptx), carry=False, density=meta.get("density", "balanced"))
    t_build = time.time() - t0
    archs = final_archs(pptx)
    from pptx import Presentation
    ids = [id(s) for s in Presentation(str(pptx)).slides]   # python-pptx ids differ per load: map by order instead
    del ids
    order_hits = list(pr.charts.values())                    # one entry per slide that drew a chart, in draw order
    chart_slides = [i for i, s in enumerate(pr.planned) if isinstance(s, dict) and (
        s.get("chart") or any(isinstance(p, dict) and p.get("type") == "chart" for p in s.get("parts") or []))]
    hits_by_slide = {i: h for i, h in zip(chart_slides, order_hits)}
    tables_by_slide: dict = {}                               # by the slide part a table was drawn on (slideN.xml is
    for key, h in pr.tables.items():                         # the Nth slide: the audit renders with carry=False)
        m = re.search(r"slide(\d+)\.xml$", key)
        if m:
            tables_by_slide.setdefault(int(m.group(1)) - 1, []).extend(h)
    recs = []
    for i, s in enumerate(slides):
        if not isinstance(s, dict) or s.get("archetype") in NOT_CONTENT:
            continue
        planned = pr.planned[i] if i < len(pr.planned) else s
        recs.append(dict(classify(s, planned, archs[i] if i < len(archs) else "", pr.lost, hits_by_slide.get(i, []),
                                  tables_by_slide.get(i, [])), slide_no=i + 1))
    rec = {"id": d.name, "slides": len(slides), "content_slides": len(recs),
           "library_slides": sum(1 for x in recs if x["library"]), "build_s": round(t_build, 2),
           "render_errors": r.get("errors", []), "tokens": 0, "cost_usd": 0.0, "slides_detail": recs}
    rec["library_share"] = round(rec["library_slides"] / max(1, rec["content_slides"]), 3)
    if validate:
        import forge_kb_eval as FE
        q = FE.run_one(d, out / "qa", None, png)
        rec.update({k: q[k] for k in ("passed", "failed", "failures_by_rule", "p20_empty_share_max",
                                      "p20_empty_share_mean", "overflow_failures", "placeholders", "ooxml_clean")})
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--set", action="append", default=[])
    ap.add_argument("--no-png", action="store_true")
    ap.add_argument("--no-validate", action="store_true")
    a = ap.parse_args()
    sets = a.set or ["forge_kb_briefs:dev", "deck_library_briefs:all"]
    out = Path(a.out)
    recs = []
    for spec in sets:
        try:
            ds = briefs(spec)
        except FileNotFoundError:
            print(f"skip {spec}: no such fixture set", flush=True)
            continue
        for d in ds:
            rec = run_one(d, out / spec.split(":")[0] / d.name, not a.no_png, not a.no_validate)
            rec["set"] = spec
            recs.append(rec)
            print(f"{d.name:<34} library {rec['library_slides']:>2}/{rec['content_slides']:<2} "
                  f"fail {','.join(rec.get('failed') or []) or '-':<20} P20 {rec.get('p20_empty_share_max')} "
                  f"build {rec['build_s']}s", flush=True)
    misses = collections.Counter()
    whys: dict = collections.defaultdict(collections.Counter)
    for r in recs:
        for x in r["slides_detail"]:
            if not x["library"]:
                misses[x["signature"]] += 1
                whys[x["signature"]][x["why"]] += 1
    content = sum(r["content_slides"] for r in recs)
    lib = sum(r["library_slides"] for r in recs)
    agg = {"decks": len(recs), "content_slides": content, "library_slides": lib,
           "library_share": round(lib / max(1, content), 3),
           "decks_all_rules_pass": sum(1 for r in recs if "failed" in r and not r["failed"]),
           "fail_counts": dict(sum((collections.Counter(r.get("failures_by_rule") or {}) for r in recs),
                                   collections.Counter())),
           "p20_max_mean": round(sum(r.get("p20_empty_share_max") or 0 for r in recs) / max(1, len(recs)), 3),
           "p20_mean_mean": round(sum(r.get("p20_empty_share_mean") or 0 for r in recs) / max(1, len(recs)), 3),
           "build_s_total": round(sum(r["build_s"] for r in recs), 1), "tokens": 0, "cost_usd": 0.0}
    top = [{"signature": s, "slides": n, "why": dict(whys[s].most_common())} for s, n in misses.most_common()]
    reasons = collections.Counter()
    for r in recs:
        for x in r["slides_detail"]:
            if not x["library"]:
                reasons[re.sub(r"\d+", "N", x["why"].split(":")[0])] += 1
    summ = {"aggregate": agg, "misses": top, "miss_reasons": dict(reasons.most_common()), "library_gaps": library_gaps(),
            "decks": recs}
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summ, indent=1, default=str))
    print(json.dumps(agg))
    print(json.dumps(summ["miss_reasons"], indent=1))


if __name__ == "__main__":
    main()
