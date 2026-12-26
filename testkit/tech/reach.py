"""Reach and languages: reach_probe.js on the heavy data. --only names|contrast|narrow|keyboard for a part.

python testkit/technical.py reach|languages --app DIR"""
from __future__ import annotations

import json
from pathlib import Path

from .scrolling import finds, node, tests, verdict
from .scrolling import seed as heavy


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 1, only: str = "", say=print, parts: str = "names|contrast|narrow|keyboard", more=("test_polish_a11y",)) -> dict:
    app, _ = heavy(app_dir, work)
    try:
        code, text = node("reach_probe.js", app.port, app.model.port, work / "setup.json", work / "reach.json", env={"ONLY": only or parts}, limit=1200)
    finally:
        app.close()
    state, said = verdict(code, text)
    say(text)
    f = finds(text)
    t = [] if only else tests(app_dir, more)
    for r in t:
        say(f"{r['state']}: {r['what']}: {r['said']}")
        f += [f"{r['what']}: {r['said']}"] if r["state"] != "pass" else []
    return {"state": "NOT RUN" if state == "NOT RUN" else "pass" if not f and not only else "FAIL", "said": f"{said} views and steps" + "".join(f"; {r['what']} {r['state']}" for r in t), "faults": f,
            "rows": json.loads((work / "reach.json").read_text()) if (work / "reach.json").exists() else [], "tests": t}
