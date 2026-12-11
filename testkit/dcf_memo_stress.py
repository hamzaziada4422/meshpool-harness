"""Release test for the two-deliverable request users really type: "make me a DCF and investment memorandum for X".

Hamza, Dec 11: "sometimes when I give it the prompt and I tell it make me an X company DCF and investment memorandum,
it ends up giving me nothing. It just keeps going forever and fails." Each case runs the real app with a real model
(DeepSeek only: every other model is refused by MH_MODEL_ALLOW), end to end through the chat agent, the way
testkit/deck_stress.py runs decks.

    python3 testkit/dcf_memo_stress.py --out DIR --base-url URL [--only us,egx] [--parallel 1] [--limit 1500]

Cases: a US-listed company, an Egyptian (EGX) company with no SEC filings, a company named with no file attached, and
the concurrent case: five chats at once using all four engines (DCF and memo, a deck, an analysis, a document).

PASS for a DCF-and-memo case: the turn ends inside the hard limit; the folder has the workbook and the memo; or, when
one part could not be finished, the other was delivered and the reply says plainly what was not finished and why.
Never an empty result, never a turn that runs past the limit.
"""
from __future__ import annotations

import argparse
import concurrent.futures as CF
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "testkit"))
import deck_matrix as DM  # noqa: E402
import deck_stress as DS  # noqa: E402

DEEPSEEK = "deepseek-v4.1-flash,deepseek-v4-flash"

CASES = [
    {"name": "us", "messages": ["Make me a DCF and an investment memorandum for Autodesk."]},
    {"name": "egx", "messages": ["Make me a DCF and investment memorandum for Oriental Weavers (EGX: ORWE)."]},
    {"name": "egx-name-only", "messages": ["dcf and investment memo for CI Capital"]},
    {"name": "us-name-only", "messages": ["make me a dcf and investment memorandum for duolingo"]},
    {"name": "five-chats", "parallel_chats": [
        "Make me a DCF and investment memorandum for Commercial International Bank Egypt.",
        "Make me a DCF and an investment memorandum for Etsy.",
        "Make a 6-slide deck on the outlook for Egyptian fintech.",
        "Analyse sales.csv: which region grew fastest, and chart the monthly trend.",
        "Write a two-page Word memo on the risks of a weaker Egyptian pound for importers."],
     "files": ["sales_csv"]},
]


def _deliverables(work: Path, t0: float) -> dict:
    got = {"xlsx": [], "memo": [], "pptx": [], "other": []}
    for p in work.rglob("*"):
        if not p.is_file() or any(x.startswith(".") for x in p.relative_to(work).parts) or p.stat().st_mtime < t0:
            continue
        s = p.suffix.lower()
        key = "xlsx" if s in (".xlsx", ".xlsm") else "memo" if s in (".docx", ".pdf") else "pptx" if s == ".pptx" \
            else "other"
        got[key].append(str(p.relative_to(work)))
    return got


def verdict(r: dict, limit: float) -> tuple[str, list[str]]:
    why = []
    if r.get("skipped") or r.get("create_error") or r.get("harness_error"):
        return "NOT RUN", [str(r.get("skipped") or r.get("create_error") or r.get("harness_error"))[:200]]
    turns = [t for t in r.get("turns") or [] if t]
    if not turns:
        return "FAIL", ["no turn recorded"]
    for t in turns:
        if t.get("timed_out") or float(t.get("seconds") or 0) > limit:
            why.append(f"turn ran {float(t.get('seconds') or 0):.0f} s (hard limit {limit:.0f} s)")
        for e in t.get("errors") or []:
            why.append("error shown: " + e[:160])
    got = r.get("got") or {}
    said = " ".join(" ".join(t.get("assistant") or []) for t in turns).lower()
    if r["name"] != "five-chats":
        if not got.get("xlsx") and not got.get("memo"):
            why.append("nothing delivered")
        for kind, label in (("xlsx", "the DCF workbook"), ("memo", "the memo")):
            if not got.get(kind) and not re.search(r"not (?:finished|built|made|ready|delivered)|could not|couldn't|"
                                                   r"did not|didn't|was not|wasn't|unable", said):
                why.append(f"{label} is missing and the reply does not say so")
    else:
        if len(got.get("xlsx") or []) < 2 or len(got.get("memo") or []) < 3 or not got.get("pptx"):
            why.append(f"five chats delivered {json.dumps({k: len(v) for k, v in got.items()})}")
    bad = [i for i in r.get("incidents") or [] if i.get("recovered") is not True]
    if bad:
        why.append("unrecovered incidents: " + "; ".join(f"{i['component']}/{i['code']}" for i in bad[:6]))
    return ("PASS" if not why else "FAIL"), why


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--base-url", required=True, help="the staging gateway, e.g. https://llm.stg.meshpool.ai/v1")
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--limit", type=float, default=1500, help="the hard limit for one turn, in seconds")
    ap.add_argument("--budget", type=float, default=5)
    ap.add_argument("--parallel", type=int, default=1)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    if not a.model.startswith("deepseek") or "economy" in a.model:
        sys.exit("DeepSeek models only for this test (and not the economy one)")
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["DECK_MATRIX_APP"] = str(DM.APP)
    os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
    a.config = (f"MESHPOOL_BASE_URL={a.base_url}\nMESHPOOL_API_KEY=proxy-injected\nMH_MODEL={a.model}\n"
                f"MH_MODEL_ALLOW={DEEPSEEK}\n")
    os.environ["MH_MODEL_ALLOW"] = DEEPSEEK
    todo = [c for c in CASES if not a.only or c["name"] in a.only.split(",")]
    s0 = DM.spend(a.base_url, a.model)
    print(f"spend at start: {s0}", flush=True)
    guard, lock = {}, threading.Lock()

    def one(c):
        with lock:
            s = DM.spend(a.base_url, a.model)
            if s is not None and s0 is not None and s - s0 > a.budget:
                guard["stop"] = f"budget: spent {s - s0:.2f} USD"
        t0 = time.time()
        case = dict(c, limit=a.limit)
        rec = DS.run_case(case, out, a, guard)
        rec["got"] = _deliverables(out / "runs" / c["name"] / "work", t0)
        rec["spend_after"] = DM.spend(a.base_url, a.model)
        (out / "raw").mkdir(exist_ok=True)
        (out / "raw" / f"{c['name']}.json").write_text(json.dumps(rec, indent=1, default=str, ensure_ascii=False))
        v, why = verdict(rec, a.limit)
        print(f"{c['name']}: {v} {time.time() - t0:.0f}s {why[:4]}", flush=True)
        return c["name"], v, why

    with CF.ThreadPoolExecutor(a.parallel) as ex:
        res = list(ex.map(one, todo))
    lines = ["| case | verdict | why |", "|---|---|---|"] + [f"| {n} | {v} | {'; '.join(w)[:400]} |" for n, v, w in res]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"spend at end (may lag): {DM.spend(a.base_url, a.model)} (start {s0})")


if __name__ == "__main__":
    main()
