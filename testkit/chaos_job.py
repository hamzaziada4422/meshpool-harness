"""One long engine build with no model, run by testkit/engine_chaos.py through the app's own job runner
(meshpool_harness/agent/office_jobs.run) in place of `python -m meshpool_harness run`.

    python testkit/chaos_job.py deck|dcf OUT ROUNDS

deck: each round renders a plan with the slides engine (engines/forge/render), checks it with rendering
      (check_deck, LibreOffice draws every slide) and draws the slide pictures (review.render_pngs), as a build and its
      repair rounds do; the deck is saved under OUT.
dcf:  each round builds the DCF workbook (engines/sheets/scanned.build_dcf) and recalculates it in LibreOffice, as the
      rebuilds of a valuation do.
Like the real engine it starts with office_jobs.guard_from_env (it ends at its deadline or when its starter is gone) and
prints its result as JSON on its last line: the files in steps[-1].artifacts, and what each round met on its way."""
from __future__ import annotations

import json
import os
import random
import sys
import time
import traceback
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
os.chdir(str(APP))


def _deck_round(out: Path, i: int) -> str:
    from engines.forge import review
    from engines.forge.render import render
    from engines.forge.tools import check_deck
    plans = sorted((APP / "tests" / "fixtures" / "forge_kb_briefs").glob("*/slides.json"))
    plan = plans[i % len(plans)]
    tmp = out / f".round{i}.pptx"
    r = render(json.loads(plan.read_text()), str(tmp), carry=False, density="balanced")
    if r.get("errors"):
        raise RuntimeError(f"render errors: {r['errors'][:2]}")
    _, ok = check_deck(str(tmp), render=True)
    pngs = review.render_pngs(str(tmp), str(out / f".png{i}"), width_px=900)
    os.replace(tmp, out / "Board_update.pptx")
    return f"{plan.parent.name}: checks ok={ok}, {len(pngs or [])} pictures"


def _dcf_round(out: Path, i: int) -> str:
    sys.path.insert(0, str(APP / "tests"))
    import test_market_check as TM
    from engines.sheets import qa
    from engines.sheets import scanned as SN
    d = out / f".r{i}"
    d.mkdir(exist_ok=True)
    res = SN.build_dcf(TM._orwe_full(), d / "Oriental_Weavers_DCF.xlsx", market=dict(TM.MKT))
    wb = qa.recalc_values(res["path"])
    os.replace(res["path"], out / "Oriental_Weavers_DCF.xlsx")
    return f"built, {len(wb.sheetnames)} tabs"


def main(argv: list[str]) -> int:
    from meshpool_harness.agent.office_jobs import guard_from_env
    guard_from_env()
    kind, out, rounds = argv[1], Path(argv[2]), int(argv[3])
    out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
    step = _deck_round if kind == "deck" else _dcf_round
    from meshpool_harness import checkpoint as CP      # each round is a step: a resumed run skips the finished ones
    cp = CP.Checkpoint(out, fp=CP.fingerprint(kind, rounds))
    log, t0 = [], time.time()
    for i in range(rounds):
        kept = cp.get(f"round:{i}")
        if kept is not None:
            log.append(dict(kept, kept=True))
            continue
        t = time.time()
        try:
            detail = step(out, i)
            log.append({"round": i, "ok": True, "s": round(time.time() - t, 1), "detail": detail})
        except Exception as e:  # noqa: BLE001 - a round that fails is recorded; the build goes on as the engine does
            log.append({"round": i, "ok": False, "s": round(time.time() - t, 1),
                        "detail": f"{type(e).__name__}: {e}"[:400], "where": traceback.format_exc()[-600:]})
        cp.put(f"round:{i}", log[-1])
        time.sleep(random.uniform(0.2, 1.0))
    final = out / ("Board_update.pptx" if kind == "deck" else "Oriental_Weavers_DCF.xlsx")
    ok = final.is_file()
    print(json.dumps({"status": "ok" if ok else "failed", "kind": kind, "seconds": round(time.time() - t0, 1),
                      "rounds": log, "steps": [{"artifacts": [str(final)] if ok else []}]}), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
