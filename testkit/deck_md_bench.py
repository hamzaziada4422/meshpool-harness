"""MD bench: does every kind of deck reach the MD's sign-off through the app's own deck pipeline?

Runs varied deck requests (strategy, product launch, board update, training, pitch book) through
engines.forge.engine.solve, the path a chat's "make a deck" takes, with the review loop on (up to 10 rounds), and
records per deck: review rounds, the partner's and MD's final scores and verdicts, open issues at the cap, the
deterministic contradiction findings left, wall time and spend. A budget task (core/usage.py) stops the run past
--budget US$ in total.

    <app python> testkit/deck_md_bench.py --out RESULTS_DIR [--only strategy,launch] [--budget 20]

Needs a configured model (meshpool's own settings or MESHPOOL_BASE_URL / MESHPOOL_API_KEY / MH_MODEL). Writes
RESULTS_DIR/<name>/ (the deck, qa.json, review.json) and RESULTS_DIR/results.json + results.md.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "app"))

PROMPTS = {
    "strategy": "Make a 10-slide strategy deck for the CEO of a mid-size European grocery chain on whether to launch "
                "a quick-commerce delivery business in its three largest cities. Answer first, with the economics, "
                "the competitive picture, the risks and a recommendation with next steps.",
    "launch": "Build an 8-slide product launch deck for a B2B SaaS company launching an AI meeting-notes add-on to its "
              "existing collaboration suite: market need, target segments, pricing and packaging, go-to-market plan, "
              "launch timeline and success metrics.",
    "board": "Prepare a 9-slide quarterly board update for a Series B fintech: performance against plan (revenue, burn, "
             "runway, customers), product milestones, hiring, key risks and the decisions the board needs to take.",
    "training": "Create an 8-slide training deck for new account managers on running an effective quarterly business "
                "review with a client: purpose, preparation, structure of the meeting, handling objections, and a "
                "checklist.",
    "pitch": "Make a 10-slide pitch book for a sell-side mandate: a profile of Autodesk (ADSK), its trading comps "
             "against design and engineering software peers, and a valuation summary with a football field.",
}


def spent(task) -> float:
    try:
        return float(task.spent())
    except Exception:  # noqa: BLE001
        return 0.0


def run_one(name: str, prompt: str, out: Path, budget_left: float) -> dict:
    from meshpool_harness.core import usage as U
    from engines.forge import engine as E
    from engines.forge import consistency as K
    wd = out / name
    wd.mkdir(parents=True, exist_ok=True)
    task = U.start_task(chat=f"md-bench-{name}", budget_usd=max(0.5, budget_left), label=f"md-bench {name}")
    t0 = time.time()
    rec: dict = {"name": name, "prompt": prompt}
    try:
        with U.bind(task, "md-bench"):
            res = E.solve(prompt, workdir=str(wd), task_id=f"mdb-{name}")
        rec.update(ok=bool(res.get("ok")), answer=res.get("answer"), artifacts=res.get("artifacts"))
    except Exception as e:  # noqa: BLE001 - one deck failing is a result, not the end of the bench
        rec.update(ok=False, error=f"{type(e).__name__}: {e}")
    rec["seconds"] = round(time.time() - t0)
    rec["spend_usd"] = round(spent(task), 3)
    qa = next(wd.rglob("qa.json"), None)
    if qa:
        q = json.loads(qa.read_text())
        panel = q.get("panel") or {}
        deck = panel.get("deck") or {}
        rounds = deck.get("rounds") or []
        rec.update(review_rounds=len(rounds), status=panel.get("status"), line=panel.get("line"),
                   scores=[r.get("score") for r in rounds],
                   open_issues=(deck.get("final") or {}).get("open_issues") or [])
    sj = next(wd.rglob("slides.json"), None)
    if sj:
        slides = json.loads(sj.read_text())
        slides = slides.get("slides", slides) if isinstance(slides, dict) else slides
        rec["slides"] = len(slides)
        rec["contradictions_left"] = {str(k): v for k, v in K.check(slides).items()}
    return rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--budget", type=float, default=20.0)
    a = ap.parse_args(argv)
    out = Path(a.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MH_REVIEW", "1")
    names = [n for n in PROMPTS if not a.only or n in a.only.split(",")]
    results, total = [], 0.0
    for n in names:
        if total >= a.budget:
            results.append({"name": n, "skipped": f"budget of ${a.budget:.2f} reached"})
            continue
        r = run_one(n, PROMPTS[n], out, a.budget - total)
        total += r.get("spend_usd") or 0.0
        results.append(r)
        (out / "results.json").write_text(json.dumps({"total_usd": round(total, 2), "decks": results}, indent=1))
        print(f"{n}: {r.get('status')} after {r.get('review_rounds')} rounds, {r.get('line')}, "
              f"${r.get('spend_usd')}, {r.get('seconds')}s", flush=True)
    lines = ["| Deck | Rounds | Verdict | Open issues | Contradictions left | Time | Spend |", "|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['name']} | {r.get('review_rounds', '-')} | {r.get('line') or r.get('error') or r.get('skipped')}"
                     f" | {len(r.get('open_issues') or [])} | {sum(len(v) for v in (r.get('contradictions_left') or {}).values())}"
                     f" | {r.get('seconds', '-')}s | ${r.get('spend_usd', 0)} |")
    lines.append(f"\nTotal spend: ${total:.2f}")
    (out / "results.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
