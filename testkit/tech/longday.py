"""Long: one chat of 300 messages in one window that is never closed, with other chats, pages and previews in between.
The memory of the page and of the app, and how long a typed letter takes, at the start and at the end.

python testkit/technical.py long --app DIR [--scale 0.1]"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from .lab import HERE
from .scrolling import seed as heavy
from .together import memory


def run(app_dir: Path, work: Path, seed: int = 1, amount: int = 300, only: str = "", say=print) -> dict:
    app, _ = heavy(app_dir, work)
    amount, rows, extra = max(10, amount), [], []
    root = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")} | {"NODE_PATH": root}
    try:
        p = subprocess.Popen(["node", str(HERE.parent / "long_window.js"), str(app.port), str(app.model.port), str(work / "setup.json"), str(amount)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        for x in p.stdout:
            try:
                r = json.loads(x)
            except ValueError:
                extra.append(x.strip())
                continue
            if "round" in r:
                r["app MB"] = memory(app)
                rows.append(r)
            else:
                extra.append(r)
            say(r)
        p.wait()
    finally:
        app.close()
    if len(rows) < 2:
        return {"state": "NOT RUN", "said": f"it stopped: {extra[-3:]}"}
    a, z = rows[1 if len(rows) > 2 else 0], rows[-1]
    n = max(1, z["round"] - a["round"])
    bad = [str(x) for x in extra if x]
    grow_app, grow_page = (z["app MB"] - a["app MB"]) / n, (z["page MB"] - a["page MB"]) / n
    if max(r["a letter ms"] for r in rows) > 100:
        bad.append(f"a typed letter takes {max(r['a letter ms'] for r in rows)} ms")
    if grow_app > .5 and z["app MB"] > 1.2 * a["app MB"]:
        bad.append(f"the app grows by {grow_app:.2f} MB a message: {a['app MB']} to {z['app MB']} MB")
    if grow_page > .2 and z["page MB"] > 1.5 * a["page MB"]:
        bad.append(f"the page grows by {grow_page:.2f} MB a message: {a['page MB']} to {z['page MB']} MB")
    return {"said": f"{z['round']} messages: app {a['app MB']} to {z['app MB']} MB, page {a['page MB']} to {z['page MB']} MB, a letter {a['a letter ms']} to {z['a letter ms']} ms", "rows": rows, "faults": bad, "pass": not bad}
