"""DCF MD bench: does the real app put out a DCF (workbook and deck) that an independent MD signs off?

Starts the app from this checkout (python -m meshpool_harness ui, the same server the desktop window wraps), opens one
cowork thread per company in its own folder, sends the request a user would type, approves what the agent asks, and
waits for it to finish. Then grades what it delivered:
  1. the DCF MD rubric (engines/valuation/dcf_md.py, docs/dcf/MD_RUBRIC.md) on the workbook and the deck;
  2. an independent MD reviewer: a fresh model call that never saw the build, given the MD persona, the written
     rubric, the workbook digest and the deck's text, scoring the workbook and the deck separately.
Spend is read from the app's own usage before and after; the run stops starting new companies past --budget.

    <python with the app's requirements> testkit/dcf_md_bench.py --out RESULTS_DIR [--only adsk,de] [--budget 15]

Needs a configured model (the app's settings, or MESHPOOL_BASE_URL / MESHPOOL_API_KEY / MH_MODEL). Writes
RESULTS_DIR/<company>/ (the files the agent made, transcript.json, rubric.txt, md_review.json) and
RESULTS_DIR/results.json + results.md. Never prints a key.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "app"
sys.path.insert(0, str(APP))
sys.path.insert(0, str(REPO / "testkit"))

COMPANIES = {
    "adsk": ("Autodesk", "ADSK", "United States"),
    "de": ("Deere & Company", "DE", "United States"),
    "orwe": ("Oriental Weavers", "ORWE.CA", "Egypt"),
    "nflx": ("Netflix", "NFLX", "United States"),
    "edita": ("Edita Food Industries", "EFID.CA", "Egypt"),
}
ASK = ("Build a proper DCF valuation of {name} ({ticker}) in Excel, the way an investment bank would for an MD: a "
       "revenue build from operating drivers, margin, D&A, capex and working-capital schedules, unlevered free cash "
       "flow, a sourced WACC build, terminal value by Gordon growth and by exit multiple with a cross-check, mid-year "
       "convention, the bridge to equity value per share, and sensitivity tables. Then make a 6-8 slide deck that "
       "presents it, with every number taken from the workbook.")


class App:
    def __init__(self, port: int, log: Path):
        self.base = f"http://127.0.0.1:{port}"
        env = dict(os.environ, MESHPOOL_PRINT_LAUNCH_URL="1", MH_ASK_AUTO="1")      # questions take the recommended option
        self.log = log
        self.proc = subprocess.Popen([sys.executable, "-m", "meshpool_harness", "ui", "--port", str(port),
                                      "--no-browser"], cwd=str(APP), env=env, stdout=log.open("w"),
                                     stderr=subprocess.STDOUT)
        from ui_token import token
        self.tok = token(self.base, log=str(log), wait=120)

    def call(self, path, body=None, timeout=120):
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-Meshpool-Token": self.tok, "Content-Type": "application/json"})
        try:
            return json.loads(urllib.request.urlopen(req, timeout=timeout).read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return {"_http": e.code, **json.loads(e.read() or b"{}")}
            except ValueError:
                return {"_http": e.code}

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(20)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def cost(u) -> float:
    """The total cost in a usage answer, wherever the app puts it."""
    if isinstance(u, dict):
        for k in ("cost_usd", "total_usd", "cost", "usd"):
            if isinstance(u.get(k), (int, float)):
                return float(u[k])
        for k in ("total", "totals", "all"):
            if k in u:
                c = cost(u[k])
                if c:
                    return c
    return 0.0


def run_thread(app: App, wd: Path, prompt: str, limit_s: int, cap_usd: float = 0.0, u0: float = 0.0) -> dict:
    v = app.call("/api/agent", {"workdir": str(wd), "harness": "meshpool-work", "kind": "cowork", "mode": "auto"})
    sid = v.get("id")
    if not sid:
        return {"error": f"thread not created: {v}"}
    time.sleep(2)
    app.call(f"/api/agent/{sid}/send", {"text": prompt})
    t0, v = time.time(), {}
    while time.time() - t0 < limit_s:
        v = app.call(f"/api/agent/{sid}?since=0", timeout=60)
        done = {e["id"] for e in v.get("events", []) if e.get("type") == "approval_done"}
        for e in v.get("events", []):
            if e.get("type") == "approval" and e.get("id") not in done:
                app.call(f"/api/agent/{sid}/answer", {"id": e["id"], "decision": "yes"})
        if v.get("state") == "idle" and any(e.get("type") == "turn_end" for e in v.get("events", [])):
            break
        if cap_usd and cost(app.call("/api/usage")) - u0 >= cap_usd:      # the cap holds inside the run, not after it
            app.call(f"/api/agent/{sid}/stop", {})
            v["capped"] = True
            break
        time.sleep(3)
    return {"id": sid, "seconds": round(time.time() - t0), "state": v.get("state"), "capped": bool(v.get("capped")), "events": v.get("events", [])}


def scrub(text: str) -> str:
    """No personal paths in committed results: the home folder becomes /Users/user (the repo's own test checks this)."""
    import re
    home = str(Path.home())
    text = text.replace(home, "/Users/user")
    return re.sub(r"/(?:Users|home)/(?!user\b)[A-Za-z0-9._-]+", "/Users/user", text)


def deck_text(pptx: Path) -> str:
    from engines.valuation.dcf_md import deck_text as DT
    return "\n\n".join(f"--- Slide {n} ---\n{t}" for n, t in DT(str(pptx)))


def md_review(xlsx: Path | None, pptx: Path | None, rubric_txt: str) -> dict:
    """The independent MD: fresh calls, the persona plus the written rubric, the workbook digest and the deck text."""
    from engines.review import personas as P
    from engines.sheets.review_digest import digest
    from meshpool_harness.core.client import LiveClient
    from meshpool_harness.core.models import reviewer_models
    rub = (APP / "docs" / "dcf" / "MD_RUBRIC.md").read_text(encoding="utf-8")
    client, model = LiveClient("dcf-md-bench"), reviewer_models(*[m for m in [os.environ.get("MH_REVIEW_MODEL")] if m])[0]
    out = {"model": model}
    lead = ("You review a DCF built by an analyst you have never worked with. Hold it to THE DCF RUBRIC below, item "
            "by item, and to your own standard: would you send this to a client today? Quote cells and slides.\n\n"
            f"THE DCF RUBRIC\n{rub}\n\nPROGRAM CHECKS ALREADY RUN (verify, do not just repeat)\n{rubric_txt}\n\n")
    if xlsx:
        out["workbook"] = P.review(client, "md", "workbook", lead + digest(str(xlsx), budget=30000), model,
                                   task_id="dcf-bench-wb")
    if pptx:
        out["deck"] = P.review(client, "md", "deck", lead + "THE DECK (text of every slide)\n" + deck_text(pptx),
                               model, task_id="dcf-bench-deck")
    return out


def newest(wd: Path, ext: str) -> Path | None:
    fs = [p for p in wd.rglob(f"*{ext}") if ".run" not in p.parts and not p.name.startswith("~")]
    return max(fs, key=lambda p: p.stat().st_mtime) if fs else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="adsk,de,orwe")
    ap.add_argument("--budget", type=float, default=15.0)
    ap.add_argument("--per-run", type=float, default=2.0, help="stop one company's run at this spend (US$)")
    ap.add_argument("--port", type=int, default=8796)
    ap.add_argument("--limit-min", type=int, default=45)
    ap.add_argument("--raw", action="store_true", help="arm A: hide the valuation engine tools (MH_DCF_RAW=1), the plain model with the Excel tools")
    ap.add_argument("--regrade", action="store_true", help="grade what is already in --out, without new runs")
    a = ap.parse_args(argv)
    if a.raw:
        os.environ["MH_DCF_RAW"] = "1"
    out = Path(a.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    keys = [k for k in a.only.split(",") if k in COMPANIES]
    from engines.valuation import dcf_md
    app = None if a.regrade else App(a.port, out / "app.log")
    results, spent = [], 0.0
    try:
        for k in keys:
            name, ticker, country = COMPANIES[k]
            wd = out / k
            wd.mkdir(exist_ok=True)
            if app is not None and any(wd.iterdir()):   # a fresh, empty folder per run: an earlier run's workbook in
                wd = wd / time.strftime("run-%H%M%S")    # it made the agent edit that one instead of building its own
                wd.mkdir()
            rec: dict = {"company": name, "ticker": ticker}
            if app is not None:
                if spent >= a.budget:
                    results.append({**rec, "skipped": f"budget of ${a.budget:.2f} reached"})
                    continue
                u0 = cost(app.call("/api/usage"))
                tr = run_thread(app, wd, ASK.format(name=name, ticker=ticker), a.limit_min * 60,
                               cap_usd=max(0.0, min(a.per_run, a.budget - spent)), u0=u0)
                u1 = cost(app.call("/api/usage"))
                rec.update(seconds=tr.get("seconds"), state=tr.get("state"), error=tr.get("error"),
                           build_usd=round(u1 - u0, 3))
                (wd / "transcript.json").write_text(scrub(json.dumps(tr.get("events", []), indent=1, default=str)))
                spent += max(0.0, u1 - u0)
            xlsx, pptx = newest(wd, ".xlsx"), newest(wd, ".pptx")
            rec.update(workbook=str(xlsx.relative_to(out)) if xlsx else None,
                       deck=str(pptx.relative_to(out)) if pptx else None)
            if xlsx:
                g = dcf_md.grade(str(xlsx), deck=str(pptx) if pptx else None)
                txt = dcf_md.report(g)
                (wd / "rubric.txt").write_text(scrub(txt))
                rec.update(rubric_score=g.get("score"), rubric_blocking=g.get("blocking"), rubric_passed=g.get("passed"),
                           rubric_failed=[f"{i['id']} {i['key']}" for i in g.get("items", []) if i["status"] == "fail"])
            else:
                txt = "no workbook was delivered"
            try:
                mr = md_review(xlsx, pptx, txt)
            except Exception as e:  # noqa: BLE001 - a reviewer that cannot run is a result, said plainly
                mr = {"error": f"{type(e).__name__}: {e}"}
            (wd / "md_review.json").write_text(scrub(json.dumps(mr, indent=1, default=str)))
            for t in ("workbook", "deck"):
                r = mr.get(t) or {}
                rec[f"md_{t}"] = {"overall": r.get("overall"), "verdict": r.get("verdict"), "status": r.get("status"), "error": r.get("error") or mr.get("error"),
                                  "blocking": [i.get("issue") for i in r.get("issues", [])
                                               if i.get("severity") == "blocking"][:6]}
            results.append(rec)
            (out / "results.json").write_text(scrub(json.dumps({"build_usd": round(spent, 2), "runs": results}, indent=1)))
            print(json.dumps(rec, default=str)[:600], flush=True)
    finally:
        if app is not None:
            app.close()
    lines = ["| Company | Rubric | Blocking failed | MD workbook | MD deck | Time | Build spend |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['company']} | {r.get('rubric_score', '-')} | {', '.join(r.get('rubric_failed') or []) or '-'}"
                     f" | {(r.get('md_workbook') or {}).get('overall')} {(r.get('md_workbook') or {}).get('verdict') or ''}"
                     f" | {(r.get('md_deck') or {}).get('overall')} {(r.get('md_deck') or {}).get('verdict') or ''}"
                     f" | {r.get('seconds', '-')}s | ${r.get('build_usd', 0)} |")
    lines.append(f"\nBuild spend (app usage): ${spent:.2f}; reviewer calls not included.")
    (out / "results.md").write_text(scrub("\n".join(lines) + "\n"))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
