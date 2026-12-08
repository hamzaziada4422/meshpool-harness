#!/usr/bin/env python3
"""The thin harness: a plain model with one tool (run_python), our libraries on the path, a short instruction set.

Used as the third arm of the revert-vs-fix comparison (trace/revert-vs-fix.md): the same task, the same model, the same
folder as the full app, but none of the app's loop, guards, routing or engines' pipelines. The model writes python-pptx /
openpyxl / python-docx code itself and may import our libraries (charts, slide library, icons) from the checkout.

    python testkit/thin_arm.py --task task.txt --work /tmp/arm-thin/out [--attach DIR] [--playbook FILE]
        [--max-turns 30] [--max-usd 0.8 --price-in 0.27 --price-out 1.08]

Reads MESHPOOL_BASE_URL, MESHPOOL_API_KEY and MH_MODEL (the same ones the app reads). Writes <work>/trace.jsonl and the
files the model makes. Stops at --max-turns or --max-usd (token usage x price per million tokens). Nothing is sent
anywhere but the model endpoint.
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

INSTRUCTIONS = """You make the file the user asks for, with python, and finish only when it exists and you have opened it.
You have one tool, run_python(code): it runs python3 in the working folder and returns stdout, stderr and the list of
files. python-pptx, openpyxl, python-docx, matplotlib and LibreOffice (soffice --headless) are installed. Our own
libraries are importable from the repo (sys.path already has it): engines.forge (decks, charts, icons, slide library),
engines.sheets (workbook checks), engines.valuation. Use them where they help; plain python-pptx/openpyxl is fine.
Method (do not skip): (1) research first and write facts.json with `from testkit.arms.thinlib import Facts` (repo on the
path): every number goes in with its source (document and page, or URL); (2) build the workbook from facts.json by one
script, a tab from a spec each, then `check_workbook` (it raises on an empty tab or an error cell: fix it before you
answer); (3) a deck or memo reads every number from facts.json or the workbook through facts.text(...), you never type a
figure into slide text yourself, and `check_deck_numbers` must pass; (4) render and look at the result.
Rules: every number has a source you name in the file; no placeholder text; Excel models use live formulas, recalculate
with LibreOffice and have no error cells; decks use full-sentence action titles, dense slides, one idea per slide;
open the result (render a deck to PDF/PNG, recalculate a workbook) and fix what is wrong before you answer. Say what the
file is and where it is, in two sentences."""

TOOL = {"type": "function", "function": {"name": "run_python", "description": "Run python3 code in the working folder.",
        "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}}}


def chat(base: str, key: str, body: dict) -> dict:
    """One model call; a 5xx or a dropped connection is tried again (the first comparison run died on a single 502)."""
    last = None
    for wait in (0, 3, 10, 30, 60):
        time.sleep(wait)
        req = urllib.request.Request(base.rstrip("/") + "/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            last = e
            if e.code < 500 and e.code != 429:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
    raise last


def thin(msgs: list, keep: int = 4, cap: int = 1500) -> list:
    """The history sent back each turn with all but the last `keep` tool results cut to `cap` characters: the full
    history re-sent every turn is what spent the whole budget in 40 turns (comparison run, 8 Dec 2026)."""
    tool_idx = [i for i, m in enumerate(msgs) if m.get("role") == "tool"]
    old = set(tool_idx[:-keep]) if keep else set(tool_idx)
    return [dict(m, content=str(m["content"])[:cap] + " ...[older output cut]") if i in old and len(str(m["content"])) > cap
            else m for i, m in enumerate(msgs)]


def run_python(code: str, work: Path, timeout: int = 300) -> str:
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO / "app"), os.environ.get("PYTHONPATH", "")]))
    try:
        p = subprocess.run([sys.executable, "-c", code], cwd=work, env=env, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout + ("\n[stderr]\n" + p.stderr if p.stderr else ""))[-3500:]
        rc = f"\n[exit {p.returncode}]"
    except subprocess.TimeoutExpired:
        out, rc = "", f"\n[timed out after {timeout}s]"
    files = sorted(str(f.relative_to(work)) for f in work.rglob("*") if f.is_file() and f.name != "trace.jsonl")
    return out + rc + "\nfiles: " + ", ".join(files[:60])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--attach")
    ap.add_argument("--playbook")
    ap.add_argument("--max-turns", type=int, default=30)
    ap.add_argument("--max-usd", type=float, default=0.8)
    ap.add_argument("--price-in", type=float, default=0.27)
    ap.add_argument("--price-out", type=float, default=1.08)
    a = ap.parse_args()
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    if a.attach:
        subprocess.run(["cp", "-R", str(a.attach) + "/.", str(work)], check=True)
    system = INSTRUCTIONS
    if a.playbook:
        system += "\n\nPlaybook (follow it):\n" + Path(a.playbook).read_text(encoding="utf-8")
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": Path(a.task).read_text(encoding="utf-8")}]
    base, key, model = os.environ["MESHPOOL_BASE_URL"], os.environ["MESHPOOL_API_KEY"], os.environ["MH_MODEL"]
    spent, t0, trace = 0.0, time.time(), (work / "trace.jsonl").open("a")
    for turn in range(a.max_turns):
        r = chat(base, key, {"model": model, "messages": thin(msgs), "tools": [TOOL], "max_tokens": 12000})
        u = r.get("usage") or {}
        spent += (u.get("prompt_tokens", 0) * a.price_in + u.get("completion_tokens", 0) * a.price_out) / 1e6
        m = r["choices"][0]["message"]
        msgs.append({k: v for k, v in m.items() if k in ("role", "content", "tool_calls")})
        trace.write(json.dumps({"turn": turn, "finish": r["choices"][0].get("finish_reason"), "usd": round(spent, 4),
                                "s": round(time.time() - t0, 1), "calls": [c["function"]["name"] for c in m.get("tool_calls") or []]}) + "\n")
        trace.flush()
        if not m.get("tool_calls"):
            print(m.get("content") or "")
            break
        for c in m["tool_calls"]:
            try:
                code = json.loads(c["function"]["arguments"]).get("code", "")
            except ValueError:
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": "arguments were cut off or not JSON; send shorter code"})
                continue
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": run_python(code, work)})
        if spent > a.max_usd:
            print(f"[thin_arm] stopped: spent ${spent:.2f} over the ${a.max_usd:.2f} cap", file=sys.stderr)
            break
    print(f"[thin_arm] {turn + 1} turns, ${spent:.3f}, {time.time() - t0:.0f}s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
