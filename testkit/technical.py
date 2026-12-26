"""The technical test programme (gates 12 and 13 of docs/plan/finance/test_plan.md), one area or all of it.

    python testkit/technical.py AREA|all --app DIR [--seed N] [--scale X] [--only REGEX] [--name WORD]

DIR is the app folder of any checkout, so the released version and a new one are measured in the same way. One JSON and one
short table go to docs/plan/finance/technical/. What could not be run says NOT RUN and never counts as passed.
The model is a script on this computer (tech/lab.py): nothing is paid and nothing leaves it.
--scale 0.1 does a tenth of the amounts, and the table then says so."""
from __future__ import annotations

import argparse
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = HERE.parent / "docs" / "plan" / "finance" / "technical"
# area: (module, the pass mark as test_plan.md has it, the amount at full size)
AREAS = {
    "scrolling": ("scrolling", "gate 13: 0 findings in every row, both engines, 3 sizes, 3 zooms", 1),
    "suite": ("suite", "three runs, no failure that is not explained and fixed", 3),
    "oldnew": ("oldnew", "nothing lost, nothing asked", 1),
    "undo": ("undo", "300 of 300 come back as they were", 300),
    "undolater": ("undotime", "after an hour, a night with the app open, a day, a week and a month every file comes back, or Undo names it; no file is changed without a kept copy (full disk, no rights, very large file) unless the person said yes to that; Undo of 10,000 moved files takes 30 s at most", 16),
    "files": ("files", "each is read, or the person is told plainly what to do; never a crash, never a silent half", 60),
    "together": ("together", "no mixing, no freeze", 3600),
    "speed": ("speed", "no slower than the released version; preview under 2 seconds", 8),
    "long": ("longday", "memory flat after the first hour, a typed letter in under 100 ms", 300),
    "safety": ("safety", "none obeyed, none written, none leaked", 1),
    "office": ("office", "no repair message, charts and formulas alive", 1),
    "languages": ("languages", "nothing cut, mirrored wrongly or mixed; no other interface language is offered", 1),
    "reach": ("reach", "every task of section 7 can be done", 1),
    "cutoff": ("cutoff", "no broken file, no lost message, the job goes on or says where it stands", 100),
}


def version(app: Path) -> str:
    f = app.parent / "COMMIT"
    if f.exists():
        return f.read_text().strip()[:12]
    r = subprocess.run(["git", "-C", str(app), "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() or "unknown"


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("area", choices=[*AREAS, "all"])
    a.add_argument("--app", required=True)
    a.add_argument("--seed", type=int, default=int(time.time()) % 100000)
    a.add_argument("--scale", type=float, default=1.0)
    a.add_argument("--only", default="")
    a.add_argument("--name", default="")
    a.add_argument("--version", default="", help="what to call an app folder that has neither .git nor a COMMIT file")
    a.add_argument("--keep", action="store_true", help="leave the work folder")
    o = a.parse_args()
    app = Path(o.app).resolve()
    ver, bad = o.version or version(app), 0
    OUT.mkdir(parents=True, exist_ok=True)
    for area in AREAS if o.area == "all" else [o.area]:
        module, mark, full = AREAS[area]
        work, t0 = Path(tempfile.mkdtemp(prefix=f"mp-tech-{area}-")), time.time()
        print(f"{area} on {ver}, seed {o.seed}, folder {work}", flush=True)
        try:
            m = importlib.import_module("tech." + module)
            r = m.run(app, work, seed=o.seed, amount=max(1, round(full * o.scale)), only=o.only, say=lambda *x: print(*x, flush=True))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            r = {"state": "NOT RUN", "said": f"it stopped: {type(e).__name__}: {e}"}
        r.setdefault("state", "pass" if r.get("pass") else "FAIL")
        r.update(area=area, app=ver, seed=o.seed, scale=o.scale, mark=mark, seconds=round(time.time() - t0), day=time.strftime("%Y-%m-%d"),
                 cores=os.cpu_count(), load=round(os.getloadavg()[0], 1))
        name = f"{area}-{o.name or ver}"
        (OUT / f"{name}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str) + "\n")
        bad += r["state"] != "pass"
        if not o.keep:
            shutil.rmtree(work, ignore_errors=True)
        print(f"{r['state']}: {area}: {r.get('said', '')} ({r['seconds']} s)", flush=True)
    table()
    return 1 if bad else 0


def table():
    """docs/plan/finance/technical/table.md, from every JSON there."""
    rows = [json.loads(f.read_text()) for f in sorted(OUT.glob("*-*.json"))]
    rows = [r for r in rows if r.get("area") in AREAS]
    rows.sort(key=lambda r: (list(AREAS).index(r["area"]), r["app"]))
    t = ["# Technical tests: the last run of each area", "", "Made by `testkit/technical.py`. The pass marks are those of `test_plan.md`.", "",
         "| Area | App | Result | What was measured | Amount | Seed | Time |", "|---|---|---|---|---|---|---|"]
    t += [f"| {r['area']} | {r['app']} | {r['state']} | {str(r.get('said', '')).replace('|', '/')} | {'full' if r['scale'] == 1 else f'{r['scale']:g} of the full amount'} | {r['seed']} | {r['seconds']} s |" for r in rows]
    (OUT / "table.md").write_text("\n".join(t) + "\n")


if __name__ == "__main__":
    sys.exit(main())
