"""Live research bench: the pre-DCF research run against the real web, scored on held-out ground truth.

ground_truth.json (written before the research code was changed, never edited) lists, for seven listed companies in
six markets, the corporate events and growth drivers of the last three years that a sell-side analyst would expect a
DCF to reflect, each filed under one item of the growth-driver checklist. research_pack.run() is run for each company
with the app's own search, page reader and news (no recorded pages), and each fact is looked for:

  passed    in what the research hands the DCF and the model: answers.corporate_events, answers.value_drivers, the
            guidance anchors and, when the research has one, the growth-driver checklist's findings
  anywhere  in any fact the research pack saved (news headlines and pages that were read but not passed on included)

A fact is found when one finding matches every pattern in its `match` list. Recall is reported per company and per
checklist item. The web changes from run to run, so two runs of the same code differ by a fact or two; compare runs
made the same day.

    python3 testkit/research_bench/live/run.py                       # all seven
    python3 testkit/research_bench/live/run.py edita danone -v       # some, with each miss
    python3 testkit/research_bench/live/run.py --json out.json --out-dir /path/for/packs
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "app"))
TODAY = dt.date(2026, 12, 11)


def _blob(d) -> str:
    if isinstance(d, dict):
        return " ".join(_blob(v) for v in d.values())
    if isinstance(d, (list, tuple)):
        return " ".join(_blob(v) for v in d)
    return "" if d is None else str(d)


def findings(r: dict, pack_json: dict) -> dict:
    """The research's findings as plain texts: what is passed on, and everything saved."""
    ans = r.get("answers") or {}
    passed = [_blob(e) for e in ans.get("corporate_events") or []]
    passed += [_blob(d) for items in (ans.get("value_drivers") or {}).values() for d in items]
    passed += [_blob(g) for g in pack_json.get("guidance_anchors") or []]
    ck = r.get("checklist") or pack_json.get("checklist") or {}
    for item in (ck.get("items") if isinstance(ck, dict) else ck) or []:
        passed += [_blob(f) for f in item.get("findings") or []]
    anywhere = list(passed) + [_blob(f) for rows in (pack_json.get("sections") or {}).values() for f in rows]
    return {"passed": passed, "anywhere": anywhere}


def found(fact: dict, texts: list) -> str:
    for t in texts:
        if all(re.search(p, t, re.IGNORECASE) for p in fact["match"]):
            return t
    return ""


class Counted:
    """The app's research client, its tokens counted so a run reports what it spent."""
    def __init__(self, inner):
        self.inner, self.calls, self.tokens_in, self.tokens_out = inner, 0, 0, 0

    def chat(self, **kw):
        r = self.inner.chat(**kw)
        u = (r or {}).get("usage") or {}
        self.calls += 1
        self.tokens_in += int(u.get("prompt_tokens") or 0)
        self.tokens_out += int(u.get("completion_tokens") or 0)
        return r


def research_client():
    """The same model the app's research tool asks (office_mcp_server.research_pack), never another."""
    from engines.sheets import scanned as SN
    from meshpool_harness.core.models import reviewer_models
    c = SN._review_client()
    return (Counted(c), reviewer_models()) if c else (None, None)


def run_company(c: dict, out_dir: Path, deadline_s: float, client=None, models=None) -> dict:
    from engines.valuation import research_pack as RP
    od = out_dir / c["id"]
    t0 = time.time()
    r = RP.run(c["company"], ticker=c["ticker"], country=c["country"], currency=c["currency"], out_dir=str(od),
               today=TODAY, deadline_s=deadline_s, checklist_client=client, checklist_models=models)
    secs = time.time() - t0
    pack_json = json.loads((od / "research_pack.json").read_text(encoding="utf-8"))
    f = findings(r, pack_json)
    rows = []
    for x in c["facts"]:
        p, a = found(x, f["passed"]), found(x, f["anywhere"])
        rows.append({"id": x["id"], "item": x["item"], "passed": bool(p), "anywhere": bool(a), "what": x["what"],
                     "evidence": (p or a)[:240]})
    n = len(rows)
    return {"id": c["id"], "company": c["company"], "seconds": round(secs, 1), "n": n,
            "recall": round(100 * sum(x["passed"] for x in rows) / n, 1),
            "recall_anywhere": round(100 * sum(x["anywhere"] for x in rows) / n, 1),
            "passed_items": len(f["passed"]), "facts": rows, "out": str(od)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("companies", nargs="*", help="company ids (default: all)")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--json", default="")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--deadline", type=float, default=85.0, help="the research deadline the app's tool uses")
    ap.add_argument("--pause", type=float, default=0.0,
                    help="seconds between companies: the search providers rest 5 min, then 30, after a rate limit")
    ap.add_argument("--model", action="store_true", help="give the checklist the app's research model, as the tool does")
    a = ap.parse_args(argv)
    gt = json.loads((HERE / "ground_truth.json").read_text(encoding="utf-8"))
    cos = [c for c in gt["companies"] if not a.companies or c["id"] in a.companies]
    out_dir = Path(a.out_dir or tempfile.mkdtemp(prefix="live_bench_"))
    rows = []
    client, models = research_client() if a.model else (None, None)
    for i, c in enumerate(cos):
        if i and a.pause:
            time.sleep(a.pause)
        rows.append(run_company(c, out_dir, a.deadline, client, models))
        r = rows[-1]
        print(f"{r['id']:<14}{r['recall']:>8.1f}{r['recall_anywhere']:>10.1f}   {r['seconds']:>5.0f}s", flush=True)
        if a.verbose:
            for x in r["facts"]:
                mark = "ok  " if x["passed"] else ("seen" if x["anywhere"] else "MISS")
                print(f"    {mark} {x['item']:<13}{x['id']:<32}{x['evidence'][:110]!r}")
    items: dict = {}
    for r in rows:
        for x in r["facts"]:
            s = items.setdefault(x["item"], [0, 0, 0])
            s[0] += x["passed"]
            s[1] += x["anywhere"]
            s[2] += 1
    print("\nper checklist item (passed / seen anywhere / facts):")
    for k in gt["checklist"]:
        if k in items:
            p, an, n = items[k]
            print(f"  {k:<14}{p:>3} /{an:>3} /{n:>3}")
    tot = sum(r["n"] for r in rows)
    overall = {"recall": round(100 * sum(x["passed"] for r in rows for x in r["facts"]) / tot, 1) if tot else 0.0,
               "recall_anywhere": round(100 * sum(x["anywhere"] for r in rows for x in r["facts"]) / tot, 1) if tot else 0.0}
    print(f"OVERALL recall {overall['recall']:.1f} (seen anywhere {overall['recall_anywhere']:.1f}) over {tot} facts")
    if client:
        overall["model"] = {"calls": client.calls, "tokens_in": client.tokens_in, "tokens_out": client.tokens_out}
        print(f"research model: {client.calls} calls, {client.tokens_in} tokens in, {client.tokens_out} out")
    if a.json:
        Path(a.json).write_text(json.dumps({"companies": rows, "items": items, "overall": overall}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
