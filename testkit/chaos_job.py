"""One long engine build with no model, run by testkit/engine_chaos.py through the app's own job runner
(meshpool_harness/agent/office_jobs.run) in place of `python -m meshpool_harness run`.

    python testkit/chaos_job.py deck|dcf|doc|data OUT ROUNDS

deck: each round renders a plan with the slides engine (engines/forge/render), checks it with rendering
      (check_deck, LibreOffice draws every slide) and draws the slide pictures (review.render_pngs), as a build and its
      repair rounds do; the deck is saved under OUT.
dcf:  each round builds the DCF workbook (engines/sheets/scanned.build_dcf) and recalculates it in LibreOffice, as the
      rebuilds of a valuation do.
doc:  each round writes a Word report (python-docx: headings, a table, paragraphs) and converts it to PDF in
      LibreOffice, as make_document and convert_document do.
data: each round loads a generated dataset with pandas, fits a trend and draws two charts (matplotlib, Agg), as an
      analysis step does.
Every round also stands in for the model calls a real build makes (heartbeat.call_start/call_end around a short wait),
so the job's pulse (heartbeat.py) looks like a real engine's. No model is ever called: the workbook's own model steps are
off and the endpoint is a closed port, whatever the computer is set up with. CHAOS_HANG_ROUND=k makes the first run (not a resumed
one) wait forever on a model call at round k: the runner's watch must end it and resume it.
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
# build_dcf asks a model for its assumptions when one can be reached: these runs made billed calls (Dec 2026)
os.environ.update(MESHPOOL_BASE_URL="http://127.0.0.1:9/v1", MESHPOOL_API_KEY="none", MH_VALUATION_ANALYST="0",
                  MH_VALUATION_SEGMENTS="0", MH_VALUATION_REVIEW="0")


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


def _doc_round(out: Path, i: int) -> str:
    from docx import Document
    from engines.forge.common import soffice_convert
    doc = Document()
    doc.add_heading(f"Quarterly review, part {i + 1}", 0)
    for k in range(12):
        doc.add_heading(f"Section {k + 1}", 1)
        doc.add_paragraph("Revenue grew on volume and price; margins held as input costs eased. " * 6)
    t = doc.add_table(rows=8, cols=5)
    for r in range(8):
        for c in range(5):
            t.cell(r, c).text = f"{(r + 1) * (c + 3) * 1.7:,.1f}"
    src = out / f".r{i}.docx"
    doc.save(src)
    pdf = soffice_convert(str(src), "pdf", str(out))
    os.replace(src, out / "Quarterly_review.docx")
    os.replace(pdf, out / "Quarterly_review.pdf")
    return "docx and pdf"


def _data_round(out: Path, i: int) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd
    rng = np.random.default_rng(i)
    df = pd.DataFrame({"month": pd.date_range("2022-01-01", periods=36, freq="MS"),
                       "sales": np.cumsum(rng.normal(100, 25, 36)) + 1000,
                       "region": rng.choice(["North", "South", "East", "West"], 36)})
    slope = np.polyfit(np.arange(36), df["sales"], 1)[0]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.plot(df["month"], df["sales"])
    ax.set_title(f"Sales trend ({slope:+.1f} a month)")
    fig.savefig(out / "sales_trend.png", dpi=120)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(6, 4))
    df.groupby("region")["sales"].mean().plot.bar(ax=ax)
    fig.savefig(out / "sales_by_region.png", dpi=120)
    plt.close(fig)
    df.to_csv(out / "sales.csv", index=False)
    return f"slope {slope:.1f}"


def _model_call(i: int) -> None:
    """A stand-in for one model call: in the job's pulse, a few seconds long; at CHAOS_HANG_ROUND, on the first run
    only, it never returns (the runner's watch must end it)."""
    from meshpool_harness import heartbeat as HB
    cid = HB.call_start("writer", "stand-in")
    hang = os.environ.get("CHAOS_HANG_ROUND", "")
    if hang and int(hang) == i and os.environ.get("MH_RESUME") != "1":
        time.sleep(3600)
    time.sleep(random.uniform(0.5, 3.0))
    HB.call_end(cid, usage={"prompt_tokens": 1000, "completion_tokens": 400})


def main(argv: list[str]) -> int:
    from meshpool_harness.agent.office_jobs import guard_from_env
    guard_from_env()
    kind, out, rounds = argv[1], Path(argv[2]), int(argv[3])
    out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
    step = {"deck": _deck_round, "dcf": _dcf_round, "doc": _doc_round, "data": _data_round}[kind]
    from meshpool_harness import checks as CK
    from meshpool_harness import checkpoint as CP      # each round is a step: a resumed run skips the finished ones
    cp = CP.Checkpoint(out, fp=CP.fingerprint(kind, rounds))
    log, t0 = [], time.time()
    for i in range(rounds):
        kept = cp.get(f"round:{i}")
        if kept is not None:
            log.append(dict(kept, kept=True))
            continue
        t = time.time()
        CK.stage(f"{kind.title()}: round {i + 1} of {rounds}")
        try:
            _model_call(i)
            detail = step(out, i)
            log.append({"round": i, "ok": True, "s": round(time.time() - t, 1), "detail": detail})
        except Exception as e:  # noqa: BLE001 - a round that fails is recorded; the build goes on as the engine does
            log.append({"round": i, "ok": False, "s": round(time.time() - t, 1),
                        "detail": f"{type(e).__name__}: {e}"[:400], "where": traceback.format_exc()[-600:]})
        if log[-1]["ok"]:                              # a failed round is not a finished step: a second run does it again
            cp.put(f"round:{i}", log[-1])
        time.sleep(random.uniform(0.2, 1.0))
    final = out / {"deck": "Board_update.pptx", "dcf": "Oriental_Weavers_DCF.xlsx", "doc": "Quarterly_review.docx",
                   "data": "sales_trend.png"}[kind]
    ok = final.is_file()
    why = "" if ok else next((r["detail"] for r in reversed(log) if not r.get("ok")), "")
    print(json.dumps({"status": "ok" if ok else "failed", "kind": kind, "seconds": round(time.time() - t0, 1),
                      "rounds": log, "steps": [{"ok": ok, "artifacts": [str(final)] if ok else [], "reason": why}]}),
          flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
