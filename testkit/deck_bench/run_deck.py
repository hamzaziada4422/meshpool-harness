"""One cold-prompt deck through engines.forge.engine.solve (the path a chat's "make a deck" takes).

Run with the installed app's Python and PYTHONPATH pointing at the code under test (the installed app's
Resources/app, or this checkout's app/). Model settings come from MESHPOOL_HOME (the app's own config).

    python3 -P run_deck.py KEY OUT_DIR BUDGET_USD

Writes OUT_DIR/run.json: wall time, models, calls, tokens, cost, review rounds, verdict, icons per slide, errors.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

PROMPTS = {
    "a": "deck on autodesk for our IC, should we own it",
    "b": "strategy deck: should a mid-size european grocer launch quick commerce",
    "c": "board update deck for a series B saas company, q3, revenue missed plan",
    "d": "product launch deck for a new AI note-taking app for doctors",
    "e": "training deck for new analysts on how to build a DCF",
    # the Ferrari CEO's rejection of the first Pirelli CIM (8 Dec 2026) is the acceptance test for corporate-decision decks
    "f": ("Should Ferrari acquire Pirelli? A board paper for Ferrari's CEO, at most 15 pages. Page one answers: acquire, "
          "partner or walk away, and why. Cover: the strategic case for owning Pirelli rather than buying from it "
          "(full acquisition against a minority stake, a joint venture and an expanded supply and development agreement); "
          "the effect on Ferrari's valuation, margins, multiple and shareholders, and whether any synergy pays for it; the "
          "customer question (Pirelli supplies Ferrari's competitors and the whole Formula 1 grid); the path to control "
          "(who sells: Sinochem, Camfin, the market; terms; Italian golden power and antitrust approvals; timing); price "
          "and financing (a standalone valuation that reconciles, a realistic control premium, the walk-away price, how "
          "Ferrari pays, effect on EPS and the balance sheet); real comparables and precedent transactions. Every number "
          "tied to a filing or a dated source."),
    "g": "board paper for a hospital group: should it build a new cancer centre or partner with an existing provider",
    "h": "Make a short explainer deck on the water cycle for a general audience.",
}


def icons_per_slide(pptx: Path) -> list[int]:
    from pptx import Presentation

    def walk(shapes):
        n = 0
        for s in shapes:
            if (s.name or "").startswith("ov_Icon"):
                n += 1
            if s.shape_type == 6:  # group
                n += walk(s.shapes)
        return n

    return [walk(sl.shapes) for sl in Presentation(str(pptx)).slides]


def main() -> int:
    key, out, budget = sys.argv[1], Path(sys.argv[2]).resolve(), float(sys.argv[3])
    (out / "work").mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MH_REVIEW", "1")
    from meshpool_harness.core import usage as U
    from engines.forge import engine as E
    import meshpool_harness as MH

    rec: dict = {"key": key, "prompt": PROMPTS[key], "code": os.environ.get("PYTHONPATH"),
                 "harness_version": MH.__version__, "MH_SYNTHESIS": os.environ.get("MH_SYNTHESIS", "(unset)")}
    task = U.start_task(chat=f"deckbench-{key}", budget_usd=budget, label=f"deckbench {key}")
    t0 = time.time()
    try:
        with U.bind(task, "deckbench"):
            res = E.solve(PROMPTS[key], workdir=str(out / "work"), task_id=f"deckbench-{key}")
        rec.update(ok=bool(res.get("ok")), answer=res.get("answer"), artifacts=res.get("artifacts"))
    except Exception as e:  # noqa: BLE001
        rec.update(ok=False, error=f"{type(e).__name__}: {e}", traceback=traceback.format_exc()[-3000:])
    rec["seconds"] = round(time.time() - t0)
    tot = task.totals()
    rec["spend_usd"] = round(task.spent(), 4)
    rec["calls"] = tot.get("calls")
    rec["tokens"] = {k: tot.get(k) for k in ("in", "cached", "cache_write", "out", "reasoning")}
    rec["cost_reported_usd"] = round(tot.get("cost") or 0.0, 4)
    rec["unpriced_calls"] = tot.get("unpriced_calls")
    rec["by_model"] = {m: {"calls": b.get("calls"), "cost": round(b.get("cost") or 0.0, 4), "in": b.get("in"), "out": b.get("out")}
                       for m, b in (tot.get("by_model") or {}).items()}
    rec["totals_raw"] = {k: v for k, v in tot.items() if k not in ("by_model", "by_source")}
    qa = next((out / "work").rglob("qa.json"), None)
    if qa:
        q = json.loads(qa.read_text())
        panel = q.get("panel") or {}
        deck = panel.get("deck") or {}
        rounds = deck.get("rounds") or []
        rec.update(review_rounds=len(rounds), status=panel.get("status"), verdict=panel.get("line"),
                   scores=[r.get("score") for r in rounds],
                   open_issues=(deck.get("final") or {}).get("open_issues") or [])
    decks = sorted((out / "work").rglob("*.pptx"), key=lambda p: p.stat().st_mtime)
    if decks:
        rec["deck_path"] = str(decks[-1])
        try:
            rec["icons_per_slide"] = icons_per_slide(decks[-1])
        except Exception as e:  # noqa: BLE001
            rec["icons_error"] = str(e)
    # what research found: the dossier (company identified, questions, facts, failures), copied next to the deck
    import shutil
    for f in (out / "work").rglob("dossier.*"):
        shutil.copy2(f, out / f.name)
    dj = out / "dossier.json"
    if dj.exists():
        try:
            d = json.loads(dj.read_text())
            rec["research"] = {
                "companies": [(c.get("name"), c.get("market_symbol"), c.get("guessed", False))
                              for c in (d.get("identity") or {}).get("companies") or []],
                "questions": len(d.get("questions") or []),
                "found": sum(1 for q in d.get("questions") or [] if q.get("facts")),
                "facts": len(d.get("facts") or []),
                "failures": [str(x)[:200] for x in (d.get("failures") or [])][:6]}
        except Exception as e:  # noqa: BLE001
            rec["research"] = {"error": str(e)}
    else:
        rec["research"] = {"dossier": "none written"}
    (out / "run.json").write_text(json.dumps(rec, indent=1, default=str))
    print(json.dumps({k: rec.get(k) for k in ("key", "ok", "error", "seconds", "spend_usd", "calls",
                                              "review_rounds", "verdict", "icons_per_slide", "research")}, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
