"""Reproduce builds lost when the app's MCP pool stops an "idle" office server while its build still runs.

    python testkit/reaper_repro.py --app PATH/TO/app [--engine-s 120] [--idle-s 20] [--out DIR]

The client is the app's own MCP pool (meshpool_harness.agent.mcp.Server, MH_MCP_IDLE_S=idle-s) talking to the app's
own office server; only the engine is a stand-in (no model, no LibreOffice): it runs for --engine-s seconds and saves
a small .pptx, as `python -m meshpool_harness run` does. make_deck answers after about 30 s ("still building") and the
chat then makes no calls, as a chat waiting on a long build does. The run passes when the server is still the same
process at the end and the deck was delivered; it fails as on the Mac (Dec 10, 0.0.30) when the pool stopped the
server about idle-s after the call answered and the build died with it.

--app picks the code under test (a worktree at 0.0.30, or the current app), so the same run shows the fault and its fix.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve()


def fake_engine(argv: list[str]) -> int:
    """`python -m meshpool_harness run REQUEST --engine E --out OUT ...`, standing in for the engine."""
    out = Path(argv[argv.index("--out") + 1])
    secs = float(os.environ.get("REPRO_ENGINE_S", "120"))
    from pptx import Presentation
    t0 = time.time()
    while time.time() - t0 < secs:
        time.sleep(1)
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[0])
    s.shapes.title.text = "Tea market"
    f = out / "Tea_market.pptx"
    p.save(str(f))
    print(json.dumps({"status": "ok", "steps": [{"answer": "Built.", "artifacts": [str(f)]}]}), flush=True)
    return 0


def serve() -> None:
    """The office server, with new jobs running the stand-in engine."""
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.agent import office_mcp_server as S
    OJ._python_m = lambda: [sys.executable, str(HERE), "--fake-engine"]
    S.main()


def client(app: Path, out: Path, idle_s: float, engine_s: float) -> dict:
    from meshpool_harness.agent import mcp as M
    root = out / "project"
    root.mkdir(parents=True, exist_ok=True)
    spec = {"command": sys.executable, "args": [str(HERE), "--serve", "--app", str(app)],
            "env": {"REPRO_ENGINE_S": str(engine_s)}}
    s = M.Server("office", spec, out / "logs", [str(root)])
    t0 = time.time()
    s.start(timeout=120)
    first = s._entry.t.p.pid if s._entry and s._entry.t else 0
    txt = s.call("make_deck", {"request": "Use defaults. A three-slide deck on the tea market.", "brief_ok": True})
    answered = round(time.time() - t0, 1)
    seen = []                                      # the server process every 5 s while the chat stays quiet
    while time.time() - t0 < engine_s + 60:
        time.sleep(5)
        t = s._entry.t if s._entry else None
        pid = t.p.pid if t is not None and t.p.poll() is None else 0
        seen.append((round(time.time() - t0), pid))
        if list(root.rglob("*.pptx")):
            break
    delivered = [str(p.relative_to(root)) for p in root.rglob("*.pptx")]
    stopped_at = next((t for t, p in seen if p != first), None)   # stopping it once the deck is in is the pool's job
    incidents = []
    for inc in Path(os.environ["MESHPOOL_HOME"]).rglob("incidents.jsonl"):
        incidents += [json.loads(x) for x in inc.read_text().splitlines() if x.strip()]
    s.close()
    return {"app": str(app), "idle_s": idle_s, "engine_s": engine_s, "call_answered_s": answered,
            "call_said": str(txt[0] if isinstance(txt, (tuple, list)) else txt)[:160], "server_pid": first, "server_stopped_at_s": stopped_at,
            "delivered": delivered,
            "incidents": [{k: i.get(k) for k in ("ts", "code", "msg")} for i in incidents][-6:],
            "verdict": "kept" if delivered else "LOST"}


def main() -> int:
    if "--fake-engine" in sys.argv:
        return fake_engine(sys.argv)
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--idle-s", type=float, default=20.0)
    ap.add_argument("--engine-s", type=float, default=120.0)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    app = Path(a.app).resolve()
    sys.path.insert(0, str(app))
    os.chdir(str(app))
    if a.serve:
        serve()
        return 0
    out = Path(a.out or tempfile.mkdtemp(prefix="reaper-"))
    os.environ.setdefault("MESHPOOL_HOME", str(out / "home"))
    os.environ["MH_MCP_IDLE_S"] = str(a.idle_s)
    os.environ.setdefault("MH_ASK_AUTO", "1")
    rep = client(app, out, a.idle_s, a.engine_s)
    print(json.dumps(rep, indent=1))
    return 0 if rep["verdict"] == "kept" else 1


if __name__ == "__main__":
    sys.exit(main())
