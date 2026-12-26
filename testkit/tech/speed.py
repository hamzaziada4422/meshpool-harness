"""Speed: the released version and the new one side by side, in turns, on the same data: old, new, new, old and so on, so
that what else runs on the computer falls on both. The ratio counts, not the seconds.

python testkit/technical.py speed --app DIR --only OLD_APP_DIR"""
from __future__ import annotations

import json
import shutil
import statistics
from pathlib import Path

from .lab import App, Script
from .scrolling import node
from .scrolling import seed as heavy


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 8, only: str = "", say=print) -> dict:
    if not only:
        return {"state": "NOT RUN", "said": "give the app folder of the released version with --only"}
    sides = {"old": Path(only).resolve(), "new": Path(app_dir)}
    model, apps = Script(), {}
    first = work / "first"
    first.mkdir()
    app, _ = heavy(sides["old"], first)                   # one data folder, made by the old version, a copy for each
    app.stop()
    rows = {"old": [], "new": []}
    try:
        for k, d in sides.items():
            w = work / k
            shutil.copytree(first / "home", w / "home", symlinks=True)
            shutil.copy(first / "setup.json", w / "setup.json")
            apps[k] = App(d, w, model, start=False)
        for r in range(amount):
            for k in (("old", "new") if r % 2 == 0 else ("new", "old")):
                a = apps[k]
                up = a.start()
                code, text = node("speed_probe.js", a.port, model.port, a.work / "setup.json", limit=240)
                a.stop()
                try:
                    m = json.loads(text.strip().splitlines()[-1])
                except (ValueError, IndexError):
                    m = {"error": text[-200:]}
                m["first window"] = round(up * 1000) + (m.get("window drawn") or 0)
                rows[k].append(m)
                say(f"round {r + 1} {k}: {m}")
    finally:
        for a in apps.values():
            a.stop()
        model.close()
        app.close()
    table, bad = {}, []
    names = [n for n in rows["new"][0] if n not in ("error", "window drawn")]
    for n in names:
        o, w = ([x[n] for x in rows[k] if x.get(n) is not None] for k in ("old", "new"))
        if len(o) < amount * .6 or len(w) < amount * .6:
            table[n] = {"state": "NOT RUN", "old": o, "new": w}
            bad.append(f"NOT RUN {n}")
            continue
        mo, mw = statistics.median(o), statistics.median(w)
        pairs = [x[n] / y[n] for x, y in zip(rows["new"], rows["old"]) if x.get(n) and y.get(n)]
        table[n] = {"old ms": mo, "new ms": mw, "ratio": round(statistics.median(pairs), 2)}
        if table[n]["ratio"] > 1.1 and mw - mo > 30:
            bad.append(f"{n}: {mw:.0f} ms, was {mo:.0f} ms (x {table[n]['ratio']})")
        if n.startswith("preview") and mw > 2000:
            bad.append(f"{n}: {mw / 1000:.1f} s, the mark is under 2 s")
        if n.startswith("a letter typed") and mw > 100:
            bad.append(f"{n}: {mw:.0f} ms, the mark is under 100 ms")
        say(f"{n}: {table[n]}")
    return {"said": "; ".join(f"{n} {t['new ms']:.0f} ms (x {t['ratio']})" for n, t in table.items() if "ratio" in t), "table": table, "rounds": rows, "faults": bad, "pass": not bad}
