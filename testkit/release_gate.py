"""Release gate: real chats on the real app, several at once, each judged by what it produced.

    python3 testkit/release_gate.py --out DIR --set parallel [--parallel 5]
    python3 testkit/release_gate.py --out DIR --set client [--parallel 2]

"parallel": five chats at once, three decks (one of them a single slide) and two DCFs (USD and EGP), so the deck and
DCF engines and LibreOffice run side by side. "client": the client-style run, a CI Capital deck with the firm's logo
and one DCF of an Egyptian company. A deck passes when the .pptx opens with the slides asked for (and, for the logo
case, a picture on the title slide). A DCF passes when the workbook is a live model with no error values, its terminal
growth is argued with its sensitivity (M42 not failed) and the rubric finds no blocking miss. Everything app_stress
checks as well: no error shown, no stray files, no unrecovered incident, no lost office job, the turn ended in time.
"""
from __future__ import annotations

import argparse
import concurrent.futures as CF
import json
import os
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "testkit"))
sys.path.insert(0, str(REPO / "app"))
import app_stress as AS  # noqa: E402
import deck_matrix as DM  # noqa: E402


def chk_deck(slides: int | None = None, logo: bool = False):
    def f(work, t0, ans):
        fs = AS._newest(work, ".pptx", t0)
        if not fs:
            return ["no .pptx made"]
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        pr = Presentation(str(fs[0]))
        why = []
        if slides and len(pr.slides) != slides:
            why.append(f"{fs[0].name} has {len(pr.slides)} slides, {slides} asked for")
        if logo and not any(s.shape_type == MSO_SHAPE_TYPE.PICTURE or (s.is_placeholder and hasattr(s, "image"))
                            for s in pr.slides[0].shapes):
            why.append("no logo picture on the title slide")
        return why
    return f


def chk_dcf(work, t0, ans):
    why = AS.chk_model_xlsx(work, t0, ans)
    for tr in (work.parent / "home" / "runs").glob("sessions/*/transcript.jsonl"):
        if "Hermes agent, which is not available" in tr.read_text(encoding="utf-8", errors="replace"):
            why.append("the DCF did not run on Hermes, as it does in the app")
    from engines.valuation import dcf_md
    fs = AS._newest(work, ".xlsx", t0)
    fs = [f for f in fs if dcf_md.is_dcf(str(f))] or fs      # the DCF, not a financials workbook saved beside it
    if not fs:
        return why
    res = dcf_md.grade(str(fs[0]))
    if not res.get("applicable"):
        return why + [f"{fs[0].name} is not read as a DCF by the rubric"]
    tr = next((i for i in res["items"] if i.get("key") == "terminal_growth"), None)
    if not tr or tr["status"] == "fail":
        why.append(f"terminal growth: {(tr or {}).get('status')} {(tr or {}).get('detail', '')}"[:300])
    if res.get("blocking"):
        why += [f"blocking {i['id']}: {i.get('detail', '')}"[:200] for i in res["items"]
                if i["status"] == "fail" and i["severity"] == "blocking"]
    work.joinpath(".gate_rubric.json").write_text(json.dumps({"file": fs[0].name, "score": res.get("score"),
                                                              "blocking": res.get("blocking"), "passed": res.get("passed")}))
    return why


DECK_ALLOW = r"\.(pptx|pdf)$| logo\.(png|svg|jpe?g)$"         # company_logo saves the logo beside the deck
DCF_ALLOW = r"\.(xlsx|docx|pdf|md)$"
SETS = {
    "parallel": [
        {"name": "deck-one-slide", "messages": ["One slide that shows TAM, SAM and SOM for EV charging in Europe."],
         "check": chk_deck(1), "allow": DECK_ALLOW, "limit": 900},
        {"name": "deck-coffee", "messages": ["Make a 5-slide presentation about the history of coffee."],
         "check": chk_deck(5), "allow": DECK_ALLOW, "limit": 1800},
        {"name": "deck-autodesk", "messages": ["Deck on Autodesk for our investment committee: should we own the stock?"],
         "check": chk_deck(), "allow": DECK_ALLOW, "limit": 2400},
        {"name": "dcf-usd", "messages": ["Value Apple with a DCF in Excel."], "check": chk_dcf, "allow": DCF_ALLOW, "limit": 2400},
        {"name": "dcf-egp", "messages": ["Build a DCF of Eastern Company (EGX: EAST) in Excel, in Egyptian pounds."],
         "check": chk_dcf, "allow": DCF_ALLOW, "limit": 2400},
    ],
    "client": [
        {"name": "client-ci-capital-deck", "messages": ["Make a 6-slide deck introducing CI Capital to a new institutional "
                                                        "client, with the CI Capital logo on the title slide."],
         "check": chk_deck(6, logo=True), "allow": DECK_ALLOW, "limit": 2400},
        {"name": "client-dcf", "messages": ["Build a DCF of Juhayna Food Industries in Excel, in Egyptian pounds, ready to "
                                            "send to a client."], "check": chk_dcf, "allow": DCF_ALLOW, "limit": 2400},
    ],
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--set", choices=sorted(SETS), required=True)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--base-url", default="https://llm.meshpool.ai/v1")
    ap.add_argument("--model", default="deepseek-v4.1-flash")
    ap.add_argument("--limit", type=float, default=1800)
    ap.add_argument("--budget", type=float, default=15)
    ap.add_argument("--parallel", type=int, default=5)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("DECK_MATRIX_APP", str(DM.APP))   # set it to run an older release's app
    os.environ.setdefault("MH_ALLOW_SYSTEM_SOFFICE", "1")
    a.config = f"MESHPOOL_BASE_URL={a.base_url}\nMESHPOOL_API_KEY=proxy-injected\nMH_MODEL={a.model}\n"
    cases = [c for c in SETS[a.set] if not a.only or c["name"] in a.only.split(",")]
    hermes = Path(os.environ["DECK_MATRIX_APP"]) / "vendor" / "hermes" / "acp_adapter"
    if any(c["check"] is chk_dcf for c in cases) and not hermes.is_dir():
        sys.exit(f"DCFs run on the bundled Hermes in the app; it is not at {hermes.parent} (clone it as release.yml does)")
    s0 = DM.spend(a.base_url, a.model)
    guard, lock, results = {}, threading.Lock(), []

    def one(c):
        with lock:
            s = DM.spend(a.base_url, a.model)
            if s is not None and s0 is not None and s - s0 > a.budget:
                guard["stop"] = f"budget: spent {s - s0:.2f} USD"
        rec = AS.run_case(c, out, a, guard)
        v, why = AS.verdict(c, rec)
        rub = out / "runs" / c["name"] / "work" / ".gate_rubric.json"
        rec.update(verdict=v, why=why, rubric=json.loads(rub.read_text()) if rub.exists() else None)
        (out / "raw").mkdir(exist_ok=True)
        (out / "raw" / f"{c['name']}.json").write_text(json.dumps(rec, indent=1, default=str, ensure_ascii=False))
        print(f"{c['name']}: {v} {rec.get('seconds_total', 0):.0f}s {why[:4]} {rec['rubric'] or ''}", flush=True)
        with lock:
            results.append(rec)

    with CF.ThreadPoolExecutor(a.parallel) as ex:
        list(ex.map(one, cases))
    ok = sum(r["verdict"] == "PASS" for r in results)
    print(f"{ok}/{len(results)} passed; spend {DM.spend(a.base_url, a.model)} (start {s0})")
    sys.exit(0 if ok == len(results) else 1)


if __name__ == "__main__":
    main()
